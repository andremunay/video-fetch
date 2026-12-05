"""Keep service-worker MP4 requests in the document that played them."""

import asyncio
from base64 import b64decode
from concurrent.futures import Future
from contextlib import ExitStack, contextmanager, suppress
from contextvars import ContextVar, copy_context
from email.message import Message
import re
from threading import Thread


_run_resources = ContextVar("browser_download_resources", default=None)


@contextmanager
def browser_downloads():
    with ExitStack() as resources:
        token = _run_resources.set(resources)
        try:
            yield
        finally:
            _run_resources.reset(token)


def discover_in_session(scan):
    resources = _run_resources.get()
    if resources is None:
        return asyncio.run(scan(None))

    result = Future()
    stopped = Future()

    async def run():
        async def retain(candidates):
            result.set_result(candidates)
            await asyncio.wrap_future(stopped)
        return await scan(retain)

    def worker():
        try:
            candidates = asyncio.run(run())
            if not result.done():
                result.set_result(candidates)
        except BaseException as error:
            if not result.done():
                result.set_exception(error)

    thread = Thread(target=copy_context().run, args=(worker,), name="Video Fetch browser", daemon=True)
    thread.start()
    resources.callback(thread.join)
    resources.callback(stopped.set_result, None)
    return result.result()


# Keep the reader in the player document and pull bounded blocks. No page
# binding can write local files, and a navigation invalidates the handle.
OPEN = """async (doc, [url, range]) => {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 9000);
    try {
        const response = await fetch(url, {headers: {Range: range}, redirect: 'error',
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
    def __init__(self, document, url):
        self.document = document
        self.url = url
        self.loop = asyncio.get_running_loop()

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
        state = self.call(self.document.evaluate_handle(OPEN, [self.url, requested]))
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
