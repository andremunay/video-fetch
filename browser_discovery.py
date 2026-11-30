"""Observe scripted players using an isolated, short-lived Chromium session."""

import asyncio
from base64 import b64decode
from contextlib import suppress
import json
from itertools import count
from pathlib import Path
import re
import sys
from time import monotonic
from urllib.parse import urlsplit

from video_fetch import Candidate, GENERIC_TYPES, MEDIA_TYPES, SNIFF_BYTES, discover, http_url, resolve_url, sniff_media


DISCOVERY_TIMEOUT = 30
MAX_MANIFEST_BYTES = 2 * 1024 * 1024
REQUEST_GRACE = 4
PLAY_RETRY = 1.2
CONTROL_TIMEOUT_MS = 350
PLAY_NAME = re.compile(r"^play(?:\s+(?:video|movie|clip|now))?$", re.I)
URI_ATTRIBUTE = re.compile(r'(?:^|,)URI="([^"]+)"')


class BrowserDiscoveryError(Exception):
    pass


class ObservedMedia:
    def __init__(self):
        self.sources = {}
        self.masters = set()
        self.members = set()
        self.segments = set()
        self.redirects = {}

    def add(self, candidate):
        previous = self.sources.get(candidate.url)
        if previous is None or (candidate.label and not previous.label):
            self.sources[candidate.url] = candidate

    def manifest(self, url, body):
        self.add(Candidate(url, "HLS"))
        variant_follows = False
        for line in body.decode("utf-8-sig", errors="replace").splitlines():
            line = line.strip()
            if not line:
                continue
            if not line.startswith("#"):
                relative = line
                segment = not variant_follows
                variant_follows = False
            else:
                tag, _, attributes = line.partition(":")
                if tag in {"#EXT-X-STREAM-INF", "#EXT-X-I-FRAME-STREAM-INF", "#EXT-X-MEDIA"}:
                    self.masters.add(url)
                if tag == "#EXT-X-STREAM-INF":
                    variant_follows = True
                    continue
                if tag not in {"#EXT-X-I-FRAME-STREAM-INF", "#EXT-X-MEDIA", "#EXT-X-MAP", "#EXT-X-PART"}:
                    continue
                match = URI_ATTRIBUTE.search(attributes)
                if not match:
                    continue
                relative = match[1]
                segment = tag in {"#EXT-X-MAP", "#EXT-X-PART"}
            member = resolve_url(url, relative)
            if member and member != url:
                self.members.add(member)
                if segment:
                    self.segments.add(member)
                    self.segments.add(self.redirects.get(member, member))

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


async def inspect_response(response, media, probe=None):
    if not response.ok:
        return
    try:
        url = http_url(response.url)
    except ValueError:
        return
    request = response.request
    segment = url in media.segments
    previous = request.redirected_from
    while previous is not None:
        media.redirects[previous.url] = url
        segment |= previous.url in media.segments
        previous = previous.redirected_from
    if segment:
        media.segments.add(url)
        return
    mime = response.headers.get("content-type", "").partition(";")[0].strip().lower()
    kind = MEDIA_TYPES.get(mime)
    if kind == "MP4":
        if not urlsplit(url).path.lower().endswith((".m4s", ".cmfv", ".cmfa")):
            media.add(Candidate(url, kind))
            return kind
        return
    if kind == "HLS":
        media.add(Candidate(url, kind))
    elif mime not in GENERIC_TYPES and not urlsplit(url).path.lower().endswith(".m3u8"):
        return
    length = response.headers.get("content-length", "")
    identity = response.headers.get("content-encoding", "").strip().lower() in {"", "identity"}
    declared_size = int(length) if length.isdecimal() else None
    if not response.from_service_worker and identity and (declared_size is None or declared_size <= MAX_MANIFEST_BYTES):
        await response.finished()
        size = (await request.sizes())["responseBodySize"]
        if 0 < size <= MAX_MANIFEST_BYTES or (size == 0 and declared_size is not None):
            return inspect_body(media, url, await response.body()) or kind
    if mime in {"application/octet-stream", "binary/octet-stream"} and urlsplit(url).path.lower().endswith(".mp4"):
        media.add(Candidate(url, "MP4"))
        return "MP4"
    # Page fetch/XHR responses are sampled at their original byte stream.
    # Chromium's native media requests have no such JavaScript response.
    if probe and request.method == "GET" and (request.resource_type not in {"fetch", "xhr"} or request.service_worker):
        return inspect_sample(media, url, await probe(request)) or kind
    return kind


def inspect_body(media, url, body):
    detected = sniff_media(body[:SNIFF_BYTES], "")
    if detected == "HLS":
        media.manifest(url, body)
        return "HLS master" if url in media.masters else "HLS"
    if detected == "MP4":
        media.add(Candidate(url, detected))
    return detected


def inspect_sample(media, url, sample):
    if not sample or url in media.segments:
        return
    limit = MAX_MANIFEST_BYTES if sample["complete"] else SNIFF_BYTES
    encoded = sample["data"]
    if len(encoded) > 4 * ((limit + 2) // 3):
        return
    data = b64decode(encoded, validate=True)
    if len(data) > limit:
        return
    if not sample["complete"] and sniff_media(data, "") == "HLS":
        media.add(Candidate(url, "HLS"))
        return "HLS"
    return inspect_body(media, url, data)


async def probe_native_request(browser, request, observer, options):
    url = http_url(request.url)
    headers = {k: v for k, v in (await request.all_headers()).items() if k not in {
        "host", "connection", "range", "content-length", "transfer-encoding", "if-range",
        "if-modified-since", "if-none-match", "proxy-authorization", "proxy-connection",
    } and not k.startswith((":", "sec-"))}
    headers["range"] = f"bytes=0-{MAX_MANIFEST_BYTES}"
    # Use an isolated blank page at the media origin. Chromium handles
    # content decoding and BYOB reads even for a cross-origin native player.
    # Only this exact GET reaches the network. Redirects fail inside fetch.
    isolated = await browser.new_context(extra_http_headers=headers, service_workers="block")
    try:
        async def allow_probe(route):
            if route.request.url != url or route.request.method != "GET":
                await route.abort()
            elif route.request.is_navigation_request():
                await route.fulfill(content_type="text/html", body="<title></title>")
            elif route.request.resource_type == "fetch":
                await route.continue_()
            else:
                await route.abort()
        await isolated.route("**/*", allow_probe)
        tab = await isolated.new_page()
        await tab.goto(url, wait_until="commit")
        return await tab.evaluate(observer, {**options, "probeUrl": url})
    finally:
        await isolated.close()


async def click_play(page, browser_error, settled_frames, automatic_masters):
    for native in (False, True):
        for frame in page.frames:
            if frame in settled_frames:
                continue
            masters = list(automatic_masters.get(frame, ()))
            try:
                controls = frame.locator("video[controls]") if native else frame.get_by_role(
                    "button", name=PLAY_NAME
                ).or_(frame.locator('[title="Play" i], [aria-label="Play" i]'))
                controls = await controls.all()
            except browser_error:
                continue
            for control in controls:
                try:
                    if not await control.is_visible():
                        continue
                    if native:
                        started = await control.evaluate("""(video, masters) => {
                            if (!video.paused || video.ended || masters.includes(video.currentSrc)) return false;
                            video.play().catch(() => {});
                            return true;
                        }""", masters, timeout=CONTROL_TIMEOUT_MS)
                        if not started:
                            continue
                    else:
                        # A custom control can keep its Play label while toggling
                        # a video. Check the nearest player before clicking again.
                        eligible = await control.evaluate("""(button, masters) => {
                            const idle = v => v.paused && !v.ended && !masters.includes(v.currentSrc);
                            const target = document.getElementById(button.getAttribute('aria-controls'));
                            if (target?.matches('video')) return idle(target);
                            for (let parent = button.parentElement; parent && parent !== document.body; parent = parent.parentElement) {
                                const videos = [...parent.querySelectorAll('video')];
                                if (videos.length) return videos.some(idle);
                            }
                            if (button.parentElement === document.body) {
                                const siblings = [...document.body.querySelectorAll(':scope > video')];
                                if (siblings.length) return siblings.some(idle);
                            }
                            return !masters.length;
                        }""", masters, timeout=CONTROL_TIMEOUT_MS)
                        if not eligible:
                            continue
                        await control.click(timeout=CONTROL_TIMEOUT_MS)
                    return frame
                except browser_error:
                    # An overlay or detached node must not hide the next control.
                    continue
    return None


async def browser_session(url, rendered_path, timeout, playwright_api):
    media = ObservedMedia()
    playwright = browser = page = None
    pending = set()
    request_deadlines = {}
    automatic_masters = {}
    latest_media = {}
    sample_tokens = count(1)
    probe_slots = asyncio.Semaphore(2)
    browser_error = playwright_api.Error
    observation_error = None
    rendered_html = None

    def mark_media(frame, url, kind):
        if kind:
            latest_media[frame] = monotonic()
            if kind == "HLS master":
                automatic_masters.setdefault(frame, set()).add(url)

    def player_body(source, url, token=None, sample=None):
        url = http_url(url)
        if token is None:
            if url in media.segments:
                return None
            token = next(sample_tokens)
            request_deadlines[(source["frame"], url, token)] = monotonic() + REQUEST_GRACE
            return token
        if request_deadlines.pop((source["frame"], url, token), None) is not None:
            mark_media(source["frame"], url, inspect_sample(media, url, sample))

    async def probe(request):
        async with probe_slots:
            if request.url not in media.segments:
                return await probe_native_request(browser, request, observer, options)

    async def observe(response):
        nonlocal observation_error
        try:
            kind = await inspect_response(response, media, probe)
            if kind:
                mark_media(response.request.frame, response.url, kind)
        except browser_error:
            # Redirects, aborted requests and closed frames can have no body.
            pass
        except Exception as error:
            observation_error = str(error)
        finally:
            request_deadlines.pop(response.request, None)

    def on_request(request):
        if request.resource_type in {"fetch", "xhr", "media"} or urlsplit(request.url).path.lower().endswith(".m3u8"):
            request_deadlines[request] = monotonic() + REQUEST_GRACE

    def on_response(response):
        if response.request in request_deadlines:
            request_deadlines[response.request] = monotonic() + REQUEST_GRACE
        task = asyncio.create_task(observe(response))
        pending.add(task)
        task.add_done_callback(pending.discard)

    observer = Path(__file__).with_name("browser_observer.js").read_text(encoding="utf-8")
    options = {"sniffBytes": SNIFF_BYTES, "manifestBytes": MAX_MANIFEST_BYTES,
               "mediaTypes": sorted(GENERIC_TYPES | {mime for mime, kind in MEDIA_TYPES.items() if kind == "HLS"})}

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
        await context.expose_binding("__videoFetchBody", player_body)
        await context.add_init_script(script=f"({observer})({json.dumps(options)})")
        context.on("request", on_request)
        context.on("requestfailed", lambda request: request_deadlines.pop(request, None))
        context.on("response", on_response)
        page = await context.new_page()
        await page.goto(url, wait_until="commit", timeout=0)
        # Let automatic playback issue its initial requests before activating Play.
        click_after = monotonic() + 1
        attempts = {}
        last_attempt = {}
        waiting_for_play = True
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
            now = monotonic()
            if now >= click_after:
                settled_frames = {
                    frame for frame, when in last_attempt.items()
                    if latest_media.get(frame, 0) >= when or (candidates and attempts[frame] >= 3)
                }
                frame = await click_play(page, browser_error, settled_frames, automatic_masters)
                waiting_for_play = frame is not None
                if frame is not None:
                    attempts[frame] = attempts.get(frame, 0) + 1
                    last_attempt[frame] = now
                    click_after = monotonic() + PLAY_RETRY
                    settled_since = monotonic()
            if candidates:
                if candidates != last_candidates:
                    settled_since = monotonic()
                settled = monotonic() - settled_since
                awaiting_media = any(deadline > monotonic() for deadline in request_deadlines.values())
                if not waiting_for_play and settled >= 1 and (not awaiting_media or settled >= REQUEST_GRACE):
                    return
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
                # JavaScript strings may contain lone UTF-16 surrogates.
                data = re.sub(r"[\ud800-\udfff]", "\ufffd", rendered_html).encode("utf-8")
                temporary = rendered_path.with_name(rendered_path.name + ".tmp")
                try:
                    temporary.write_bytes(data)
                    temporary.replace(rendered_path)
                except OSError as error:
                    print(f"Could not save rendered.dump: {error}")
                else:
                    print(f"Rendered HTML: {rendered_path}")
                finally:
                    with suppress(OSError):
                        temporary.unlink(missing_ok=True)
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
