"""Observe scripted players using an isolated, short-lived Chromium session."""

import asyncio
from contextlib import suppress
from pathlib import Path
import re
import sys
from time import monotonic
from urllib.parse import urlsplit

from video_fetch import Candidate, GENERIC_TYPES, MEDIA_TYPES, SNIFF_BYTES, discover, http_url, resolve_url, sniff_media


DISCOVERY_TIMEOUT = 30
MAX_MANIFEST_BYTES = 2 * 1024 * 1024
PLAY_NAME = re.compile(r"^play(?:\s+(?:video|movie|clip|now))?$", re.I)
URI_ATTRIBUTE = re.compile(r'(?:^|,)URI="([^"]+)"')


class BrowserDiscoveryError(Exception):
    pass


class ObservedMedia:
    def __init__(self):
        self.sources = {}
        self.masters = set()
        self.members = set()
        self.redirects = {}

    def add(self, candidate):
        previous = self.sources.get(candidate.url)
        if previous is None or (candidate.label and not previous.label):
            self.sources[candidate.url] = candidate

    def manifest(self, url, body):
        self.add(Candidate(url, "HLS"))
        for line in body.decode("utf-8-sig", errors="replace").splitlines():
            line = line.strip()
            if not line:
                continue
            if not line.startswith("#"):
                relative = line
            else:
                tag, _, attributes = line.partition(":")
                if tag in {"#EXT-X-STREAM-INF", "#EXT-X-I-FRAME-STREAM-INF", "#EXT-X-MEDIA"}:
                    self.masters.add(url)
                if tag not in {"#EXT-X-I-FRAME-STREAM-INF", "#EXT-X-MEDIA", "#EXT-X-MAP", "#EXT-X-PART"}:
                    continue
                match = URI_ATTRIBUTE.search(attributes)
                if not match:
                    continue
                relative = match[1]
            member = resolve_url(url, relative)
            if member and member != url:
                self.members.add(member)

    def candidates(self):
        members = {self.redirects.get(url, url) for url in self.members}
        roots = {}
        for source in self.sources.values():
            url = self.redirects.get(source.url, source.url)
            if url in members:
                continue
            if url not in roots or (source.label and not roots[url].label):
                roots[url] = Candidate(url, "HLS master" if url in self.masters else source.kind, source.label)
        return list(roots.values())


async def inspect_response(response, media):
    if not response.ok:
        return
    try:
        url = http_url(response.url)
    except ValueError:
        return
    request = response.request
    previous = request.redirected_from
    while previous is not None:
        media.redirects[previous.url] = url
        previous = previous.redirected_from
    mime = response.headers.get("content-type", "").partition(";")[0].strip().lower()
    kind = MEDIA_TYPES.get(mime)
    if kind == "MP4":
        if not urlsplit(url).path.lower().endswith((".m4s", ".cmfv", ".cmfa")):
            media.add(Candidate(url, kind))
        return
    if kind == "HLS":
        media.add(Candidate(url, kind))
    elif mime not in GENERIC_TYPES and not urlsplit(url).path.lower().endswith(".m3u8"):
        return
    # Ask Chromium for completed manifest-sized bodies only. The player may
    # fetch full movies with the same generic MIME type as its playlists.
    length = response.headers.get("content-length", "")
    large = length.isdecimal() and int(length) > MAX_MANIFEST_BYTES
    if not large:
        await response.finished()
        sizes = await request.sizes()
        large = sizes["responseBodySize"] > MAX_MANIFEST_BYTES
    if large:
        if mime in {"application/octet-stream", "binary/octet-stream"} and urlsplit(url).path.lower().endswith(".mp4"):
            media.add(Candidate(url, "MP4"))
        return
    body = await response.body()
    kind = sniff_media(body[:SNIFF_BYTES], "")
    if kind == "HLS":
        media.manifest(url, body)
    elif kind == "MP4":
        media.add(Candidate(url, kind))


async def click_play(page, browser_error):
    for frame in page.frames:
        buttons = frame.get_by_role("button", name=PLAY_NAME).or_(
            frame.locator('[title="Play" i], [aria-label="Play" i]')
        )
        try:
            for button in await buttons.all():
                if await button.is_visible() and await button.is_enabled():
                    await button.click(timeout=500)
                    return True
        except browser_error:
            # A player may replace a control or detach its frame while loading.
            continue
    for frame in page.frames:
        try:
            for video in await frame.locator("video[controls]").all():
                if await video.is_visible():
                    await video.evaluate("video => { video.play().catch(() => {}); }")
                    return True
        except browser_error:
            continue
    return False


async def browser_session(url, rendered_path, timeout, playwright_api):
    media = ObservedMedia()
    playwright = browser = page = None
    pending = set()
    browser_error = playwright_api.Error
    observation_error = None
    rendered_html = None

    async def observe(response):
        nonlocal observation_error
        try:
            await inspect_response(response, media)
        except browser_error:
            # Redirects, aborted requests and closed frames can have no body.
            pass
        except Exception as error:
            observation_error = str(error)

    def on_response(response):
        task = asyncio.create_task(observe(response))
        pending.add(task)
        task.add_done_callback(pending.discard)

    async def scan():
        nonlocal playwright, browser, page, rendered_html
        playwright = await playwright_api.async_playwright().start()
        try:
            browser = await playwright.chromium.launch()
        except browser_error as error:
            if "Executable doesn't exist" in str(error):
                raise BrowserDiscoveryError(
                    f'Chromium is missing. Run "{sys.executable}" -m playwright install chromium --only-shell'
                ) from None
            raise
        context = await browser.new_context()
        context.on("response", on_response)
        page = await context.new_page()
        await page.goto(url, wait_until="commit", timeout=0)
        # Let automatic playback issue its initial requests before activating Play.
        click_after = monotonic() + 1
        clicked = False
        settled_since = monotonic()
        last_candidates = []
        last_html = {}
        while True:
            for frame in page.frames:
                try:
                    # document.baseURI also covers srcdoc/about:blank frames
                    # which inherit their parent's resolution base.
                    html, base = await frame.evaluate("() => [document.documentElement.outerHTML, document.baseURI]")
                    if frame == page.main_frame and frame.url != "about:blank":
                        rendered_html = html
                    if (html, base) == last_html.get(frame):
                        continue
                    last_html[frame] = (html, base)
                    for candidate in discover(html, frame.url, document_base=base):
                        media.add(candidate)
                except (browser_error, ValueError, AssertionError):
                    continue
            candidates = media.candidates()
            if candidates:
                if candidates != last_candidates:
                    settled_since = monotonic()
                if monotonic() - settled_since >= 1 and not pending:
                    return
            elif not clicked and monotonic() >= click_after:
                clicked = await click_play(page, browser_error)
            last_candidates = candidates
            await asyncio.sleep(0.2)

    try:
        try:
            await asyncio.wait_for(scan(), timeout)
        except asyncio.TimeoutError:
            if not media.candidates():
                message = f"No HLS or MP4 source found within {timeout:g} seconds."
                if observation_error:
                    message += f" Could not inspect a response: {observation_error}"
                raise BrowserDiscoveryError(message) from None
        except browser_error as error:
            raise BrowserDiscoveryError(str(error).splitlines()[0]) from None
        return media.candidates()
    finally:
        for task in pending:
            task.cancel()
        try:
            if page and page.url != "about:blank":
                with suppress(asyncio.TimeoutError, browser_error):
                    rendered_html = await asyncio.wait_for(page.content(), 1)
            if rendered_html is not None:
                rendered_path.write_bytes(rendered_html.encode("utf-8"))
        finally:
            if browser:
                with suppress(asyncio.TimeoutError, browser_error):
                    await asyncio.wait_for(browser.close(), 1)
            if playwright:
                with suppress(asyncio.TimeoutError, browser_error):
                    await asyncio.wait_for(playwright.stop(), 1)


def discover_browser(url: str, rendered_path: Path, timeout=DISCOVERY_TIMEOUT) -> list[Candidate]:
    try:
        import playwright.async_api as playwright_api
    except ImportError as error:
        raise BrowserDiscoveryError(
            f'Install Playwright with "{sys.executable}" -m pip install playwright\n'
            f'Then run "{sys.executable}" -m playwright install chromium --only-shell'
        ) from error
    return asyncio.run(browser_session(url, rendered_path, timeout, playwright_api))
