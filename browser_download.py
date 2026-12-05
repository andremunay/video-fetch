"""Keep service-worker MP4 requests in the document that played them."""

import asyncio
from base64 import b64decode
from concurrent.futures import Future, wait
from contextlib import contextmanager, suppress
from contextvars import ContextVar, copy_context
from email.message import Message
import re
from threading import Thread


_run_resources = ContextVar("browser_download_resources", default=None)


@contextmanager
def browser_downloads():
    token = _run_resources.set({})
    try:
        yield
    finally:
        try:
            release_unused_browsers([])
        finally:
            _run_resources.reset(token)


def _sources(candidates):
    return {source.browser_mp4 for title in candidates for source in (title, *title.alternatives)
            if source.browser_mp4 is not None}


def release_unused_browsers(candidates):
    resources = _run_resources.get()
    if resources is not None:
        keep = _sources(candidates)
        for close, sources in list(resources.items()):
            if sources.isdisjoint(keep):
                close()
                del resources[close]


def discover_in_session(scan):
    resources = _run_resources.get()
    if resources is None:
        return asyncio.run(scan(None))

    result = Future()
    stopped = Future()

    async def run():
        stop = asyncio.wrap_future(stopped)

        async def retain(candidates):
            result.set_result(candidates)
            await stop

        task = asyncio.create_task(scan(retain))
        await asyncio.wait((task, stop), return_when=asyncio.FIRST_COMPLETED)
        if stop.done() and not result.done():
            task.cancel()
        return await task

    def worker():
        try:
            candidates = asyncio.run(run())
            if not result.done():
                result.set_result(candidates)
        except BaseException as error:
            if not result.done():
                result.set_exception(error)

    thread = Thread(target=copy_context().run, args=(worker,), name="Video Fetch browser", daemon=True)
    def close():
        if not stopped.done():
            stopped.set_result(None)
        while thread.is_alive():
            thread.join(timeout=0.1)

    try:
        thread.start()
        # Untimed condition waits can ignore console Ctrl+C on Windows.
        while not wait([result], timeout=0.1).done:
            pass
        candidates = result.result()
        if sources := _sources(candidates):
            resources[close] = sources
        return candidates
    finally:
        if close not in resources:
            close()


# Keep the reader in the player document and pull bounded blocks. No page
# binding can write local files, and a navigation invalidates the handle.
PLAYER = """(url) => {
    const controller = navigator.serviceWorker?.controller;
    if (!controller) throw Error('The player document no longer has its service worker.');
    const sources = [...new Set([...document.querySelectorAll('video')].map(v => v.currentSrc)
        .filter(src => src.split('#')[0] === url.split('#')[0]))];
    if (sources.length > 1) throw Error('The player has several videos at this address.');
    return {document, controller, url: sources[0] || url, label: sources.length ? document.title : ''};
}"""
OPEN = """async (player, [range, sampledURL]) => {
    if (document !== player.document || navigator.serviceWorker.controller !== player.controller)
        throw Error('The player document or its service worker changed.');
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 9000);
    try {
        const response = await fetch(sampledURL || player.url, {headers: {Range: range}, redirect: 'error',
                                          signal: controller.signal});
        return {reader: response.body?.getReader(), controller, status: response.status,
                range: response.headers.get('Content-Range'), length: response.headers.get('Content-Length'),
                type: response.headers.get('Content-Type'), pending: null};
    } finally { clearTimeout(timer); }
}"""
READ = """async (state, size) => {
    if (!state.pending?.length) {
        const {value, done} = await state.reader.read();
        if (done) return null;
        state.pending = value;
    }
    const block = state.pending.subarray(0, size);
    state.pending = state.pending.subarray(block.length);
    let text = '';
    for (let i = 0; i < block.length; i += 8192)
        text += String.fromCharCode(...block.subarray(i, i + 8192));
    return btoa(text);
}"""


class BrowserMP4:
    def __init__(self, frame, url):
        self.frame = frame
        self.url = url
        self.sampled_url = None
        self.loop = asyncio.get_running_loop()
        self.label = ""
        self.ambiguous = False
        self.open_lock = asyncio.Lock()
        self.player = asyncio.create_task(self.capture())
        self.title = asyncio.create_task(self.read_title())
        self.title.add_done_callback(lambda task: None if task.cancelled() else task.exception())

    async def capture(self):
        if self.frame is None:
            raise OSError("The originating player document could not be identified.")
        return await self.frame.evaluate_handle(PLAYER, self.url)

    async def read_title(self):
        player = await self.player
        self.label = await player.evaluate("p => p.label")

    async def request(self, requested):
        player = await asyncio.shield(self.player)
        def matches(response):
            request = response.request
            return (request.service_worker is None and request.resource_type == "fetch" and request.method == "GET"
                    and response.url.partition("#")[0] == self.url.partition("#")[0]
                    and request.frame == self.frame)
        async with self.open_lock:
            async with self.frame.page.expect_response(matches, timeout=9000) as observed:
                state = await player.evaluate_handle(OPEN, [requested, self.sampled_url])
            if (await observed.value).from_service_worker:
                return state
            try:
                await state.evaluate("s => s.controller.abort()")
            finally:
                await state.dispose()
            raise OSError("The original service worker did not provide the selected video.")

    def call(self, coroutine):
        try:
            future = asyncio.run_coroutine_threadsafe(coroutine, self.loop)
        except RuntimeError as error:
            coroutine.close()
            raise OSError("The player browser session has closed.") from error
        try:
            return future.result(timeout=10)
        except Exception as error:
            future.cancel()
            raise OSError("The player browser could not deliver the selected video.") from error

    @contextmanager
    def open(self, requested):
        if self.ambiguous:
            raise OSError("Several player documents served different possible videos at this address.")
        state = self.call(self.request(requested))
        try:
            metadata = self.call(state.evaluate("s => [s.status,s.range,s.length,s.type]"))
            yield BrowserResponse(self, state, requested, *metadata)
        finally:
            with suppress(OSError):
                self.call(state.evaluate("s => { s.controller.abort(); }"))
            with suppress(OSError):
                self.call(state.dispose())


class BrowserResponse:
    """The subset of HTTPResponse used by the selected-source relay."""

    chunked = False

    def __init__(self, source, state, requested, status, extent, length, mime):
        self.source = source
        self.state = state
        self.status = status
        self.headers = Message()
        self.headers["Content-Type"] = "video/mp4"
        if status not in (200, 206) or (mime or "").lower().partition(";")[0].strip() not in {
                "video/mp4", "application/octet-stream", "binary/octet-stream"}:
            raise OSError("The browser did not receive an MP4 response.")
        if status == 206:
            match = re.fullmatch(r"bytes (\d+)-(\d+)/(\d+)", extent or "")
            wanted = re.fullmatch(r"bytes=(\d*)-(\d*)", requested)
            if not match or not wanted or not any(wanted.groups()):
                raise OSError("The player returned an invalid byte range.")
            first, last, total = map(int, match.groups())
            if wanted[1]:
                start = int(wanted[1])
                end = min(int(wanted[2]), total - 1) if wanted[2] else total - 1
            else:
                start, end = max(0, total - int(wanted[2])), total - 1
            if (first, last) != (start, end) or last < first:
                raise OSError("The player returned an unexpected byte range.")
            self.headers["Content-Range"] = extent
            self.headers["Accept-Ranges"] = "bytes"
            length = last - first + 1
        self.remaining = None if length is None else int(length)
        if self.remaining is not None:
            if self.remaining <= 0:
                raise OSError("The browser returned an empty MP4.")
            self.headers["Content-Length"] = str(self.remaining)

    def read(self, size):
        if self.remaining == 0:
            return b""
        while True:
            data = self.source.call(self.state.evaluate(READ, size))
            if data is None:
                if self.remaining:
                    raise OSError("The browser transfer ended early.")
                return b""
            if data:
                break
        block = b64decode(data, validate=True)
        if self.remaining is not None:
            self.remaining -= len(block)
            if self.remaining < 0:
                raise OSError("The browser exceeded the requested range.")
        return block
