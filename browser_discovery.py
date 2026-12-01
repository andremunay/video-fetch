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
from urllib.parse import unquote, urlsplit

from video_fetch import (Candidate, GENERIC_TYPES, MEDIA_TYPES, SNIFF_BYTES, discover, http_url,
                         resolve_url, resource_url, sniff_media)


DISCOVERY_TIMEOUT = 30
MAX_MANIFEST_BYTES = 2 * 1024 * 1024
REQUEST_GRACE = 4
PLAY_RETRY = 1.2
CONTROL_TIMEOUT_MS = 350
PLAY_NAME = re.compile(r"^play(?:\s+(?:video|movie|clip|now))?$", re.I)
HLS_ATTRIBUTE = re.compile(r'(?:^|,)([A-Z0-9-]+)=(?:"([^"]*)"|[^,"]*)')
VARIABLE_REFERENCE = re.compile(r'\{\$([a-zA-Z0-9_-]+)\}')


class BrowserDiscoveryError(Exception):
    pass


class PlaylistVariables:
    def __init__(self, url, parent):
        self.values = {}
        self.parent = parent
        self.imports = False
        self.query = {}
        for pair in urlsplit(url).query.split("&"):
            name, equals, value = pair.partition("=")
            if equals:
                # HLS uses URI percent-decoding, so '+' stays literal. For
                # repeated parameters the first associated value suffices.
                self.query.setdefault(unquote(name), value)
        # Bound the cumulative cost of substituting repeated values in one manifest.
        self.remaining = MAX_MANIFEST_BYTES

    def define(self, attributes):
        declarations = [attributes[key] for key in ("NAME", "QUERYPARAM", "IMPORT") if key in attributes]
        if len(declarations) != 1:
            return False
        name = declarations[0]
        if name in self.values or not re.fullmatch(r"[a-zA-Z0-9_-]+", name):
            return False
        if "QUERYPARAM" in attributes:
            if name not in self.query:
                return False
            try:
                value = unquote(self.query[name], errors="strict")
            except UnicodeDecodeError:
                return False
            if any(char in value for char in '"\r\n'):
                return False
        elif "NAME" in attributes:
            if "VALUE" not in attributes:
                return False
            value = self.expand(attributes["VALUE"])
        else:
            self.imports = True
            value = self.parent.get(name)
        self.values[name] = value
        return True

    def _replace(self, match):
        value = self.values.get(match[1])
        if value is None or len(value) > self.remaining:
            raise ValueError
        self.remaining -= len(value)
        return value

    def expand(self, text):
        if "{$" not in text:
            return text
        try:
            return VARIABLE_REFERENCE.sub(self._replace, text)
        except ValueError:
            return None


class ObservedMedia:
    def __init__(self):
        self.sources = {}
        self.masters = set()
        self.members = set()
        self.segments = set()
        self.redirects = {}
        self.parent_variables = {}
        self.importing_playlists = {}

    def add(self, candidate):
        url = resource_url(candidate.url)
        previous = self.sources.get(url)
        if previous is None or (candidate.label and not previous.label):
            self.sources[url] = candidate

    def manifest(self, url, body):
        url = resource_url(url)
        self.add(Candidate(url, "HLS"))
        if self.importing_playlists.get(url) == body:
            return
        self.importing_playlists.pop(url, None)
        parsed = self._read_members(url, body, {})
        if parsed is None:
            return
        variables, children = parsed
        if children and variables.values:
            for child in children:
                self._bind_parent(self.redirects.get(child, child), url, variables.values)
        elif variables.imports and url not in self.masters:
            # Either playlist may arrive first. Only importing media playlists
            # need their bounded body again when a referencing master appears.
            self.importing_playlists[url] = body
            for values in self.parent_variables.get(url, {}).values():
                self._read_members(url, body, values)

    def _bind_parent(self, child, master, values):
        parents = self.parent_variables.setdefault(child, {})
        if parents.get(master) != values:
            parents[master] = values
            if child in self.importing_playlists:
                self._read_members(child, self.importing_playlists[child], values)

    def redirect(self, previous, final):
        self.redirects[previous] = final
        for master, values in self.parent_variables.get(previous, {}).items():
            self._bind_parent(final, master, values)

    def _read_members(self, url, body, parent):
        variables = PlaylistVariables(url, parent)
        # A later invalid definition can invalidate earlier member references.
        members = set()
        segments = set()
        master = False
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
                    master = True
                if tag == "#EXT-X-STREAM-INF":
                    variant_follows = True
                    continue
                if tag not in {"#EXT-X-DEFINE", "#EXT-X-I-FRAME-STREAM-INF", "#EXT-X-MEDIA",
                               "#EXT-X-MAP", "#EXT-X-PART"}:
                    continue
                quoted = {match[1]: match[2] for match in HLS_ATTRIBUTE.finditer(attributes) if match[2] is not None}
                if tag == "#EXT-X-DEFINE":
                    if not variables.define(quoted):
                        return
                    continue
                relative = quoted.get("URI", "")
                segment = tag in {"#EXT-X-MAP", "#EXT-X-PART"}
            relative = variables.expand(relative)
            member = resolve_url(url, relative) if relative else None
            if member:
                member = resource_url(member)
            if member and member != url:
                members.add(member)
                if segment:
                    segments.add(member)
                    segments.add(self.redirects.get(member, member))
        if master:
            self.masters.add(url)
        self.members.update(members)
        self.segments.update(segments)
        return variables, members - segments if master else set()

    def candidates(self):
        members = {self.redirects.get(url, url) for url in self.members}
        roots = {}
        for url, source in self.sources.items():
            url = self.redirects.get(url, url)
            if url in members:
                continue
            if url not in roots or (source.label and not roots[url].label):
                roots[url] = Candidate(url, "HLS master" if url in self.masters else source.kind, source.label)
        return list(roots.values())


async def inspect_response(response, media, probe=None):
    if not response.ok:
        return
    try:
        url = resource_url(http_url(response.url))
    except ValueError:
        return
    request = response.request
    segment = url in media.segments
    previous = request.redirected_from
    while previous is not None:
        previous_url = resource_url(previous.url)
        media.redirect(previous_url, url)
        segment |= previous_url in media.segments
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
    # Window fetch/XHR and dedicated-worker responses are inspected at their original requests.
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
    url = resource_url(http_url(request.url))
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
            if resource_url(route.request.url) != url or route.request.method != "GET":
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


async def observe_workers(context, page, media, mark_worker, deadlines, pending, browser_error):
    # Dedicated workers have no Window binding. Chromium reports the decoded
    # length of each data chunk, including for compressed, single-use POSTs.
    client = await context.new_cdp_session(page)
    network = await context.browser.new_browser_cdp_session()
    command_ids = count(1)
    replies = {}
    starting = set()
    responses = {}

    def schedule(coroutine):
        task = asyncio.create_task(coroutine)
        pending.add(task)
        task.add_done_callback(pending.discard)
        return task

    async def send(session, method, params):
        command = next(command_ids)
        reply = asyncio.get_running_loop().create_future()
        replies[command] = reply
        try:
            await client.send("Target.sendMessageToTarget", {
                "sessionId": session, "message": json.dumps({"id": command, "method": method, "params": params}),
            })
            return await asyncio.wait_for(reply, REQUEST_GRACE)
        except (browser_error, asyncio.TimeoutError):
            return None  # The worker may have terminated.
        finally:
            replies.pop(command, None)

    async def attach(target):
        with suppress(browser_error, asyncio.TimeoutError):
            attached = await asyncio.wait_for(
                client.send("Target.attachToTarget", {"targetId": target, "flatten": False}), REQUEST_GRACE,
            )
            await send(attached["sessionId"], "Network.enable", {
                "maxTotalBufferSize": MAX_MANIFEST_BYTES * 4, "maxResourceBufferSize": MAX_MANIFEST_BYTES,
            })

    def created(event):
        task = schedule(attach(event["targetInfo"]["targetId"]))
        starting.add(task)
        task.add_done_callback(starting.discard)

    async def read(key, url, size):
        try:
            if url in media.segments or not 0 < size <= MAX_MANIFEST_BYTES:
                return
            session, request = key
            result = await send(session, "Network.getResponseBody", {"requestId": request})
            if result:
                body = b64decode(result["body"]) if result["base64Encoded"] else result["body"].encode()
                if len(body) <= MAX_MANIFEST_BYTES:
                    mark_worker(url, inspect_body(media, url, body))
        except ValueError:
            pass
        finally:
            deadlines.pop(key, None)

    def received(payload):
        message = json.loads(payload["message"])
        if "id" in message:
            reply = replies.get(message["id"])
            if reply is not None and not reply.done():
                reply.set_result(message.get("result"))
            return
        method, event = message["method"], message["params"]
        key = (payload["sessionId"], event.get("requestId"))
        if method == "Network.responseReceived":
            response = event["response"]
            try:
                url = resource_url(http_url(response["url"]))
            except ValueError:
                return
            mime = response["mimeType"].partition(";")[0].strip().lower()
            if not 200 <= response["status"] < 300 or url in media.segments:
                return
            plausible = mime in GENERIC_TYPES or MEDIA_TYPES.get(mime) == "HLS"
            if not plausible and not urlsplit(url).path.lower().endswith(".m3u8"):
                return
            headers = {name.lower(): value for name, value in response["headers"].items()}
            if headers.get("content-encoding", "").strip().lower() not in {"", "identity"}:
                responses[key] = [url, 0]
                deadlines[key] = monotonic() + REQUEST_GRACE
        elif key in responses:
            if method == "Network.dataReceived":
                responses[key][1] += event["dataLength"]
            elif method in {"Network.loadingFailed", "Network.loadingFinished"}:
                url, size = responses.pop(key)
                if method == "Network.loadingFinished":
                    schedule(read(key, url, size))
                else:
                    deadlines.pop(key, None)

    async def continue_request(event):
        # Playwright can resume a new worker before another CDP client attaches.
        # Hold its first fetch/XHR until chunk reporting is active. Continue the
        # original request without overriding its method, headers or body.
        if starting:
            await asyncio.gather(*list(starting))
        with suppress(browser_error):
            await network.send("Fetch.continueRequest", {"requestId": event["requestId"]})

    client.on("Target.targetCreated", created)
    client.on("Target.receivedMessageFromTarget", received)
    network.on("Fetch.requestPaused", lambda event: schedule(continue_request(event)))
    await client.send("Target.setDiscoverTargets", {"discover": True, "filter": [{"type": "worker"}]})
    await network.send("Fetch.enable", {
        "patterns": [{"resourceType": kind, "requestStage": "Request"} for kind in ("Fetch", "XHR")],
    })


CONTROL_STATE = """(control, [native, masters, nextId]) => {
    const idle = v => v.paused && !v.ended && !masters.includes(v.currentSrc.split('#')[0]);
    let videos = native ? [control] : [];
    if (!native) {
        const target = document.getElementById(control.getAttribute('aria-controls'));
        if (target?.matches('video')) videos = [target];
        for (let p = control.parentElement; !videos.length && p && p !== document.body; p = p.parentElement)
            videos = [...p.querySelectorAll('video')];
        if (!videos.length && control.parentElement === document.body)
            videos = [...document.body.querySelectorAll(':scope > video')];
    }
    // A separate preview can fetch a master before this button mounts its video.
    if (videos.length && !videos.some(idle)) return null;
    // Keep identity across locator reordering without changing rendered HTML.
    const ids = window[Symbol.for('video-fetch.controls')] ||= new WeakMap();
    const identify = (node, id) => {
        if (!ids.has(node)) ids.set(node, id);
        return ids.get(node);
    };
    const player = videos.length === 1 ? videos[0] : control;
    return [identify(control, nextId), identify(player, nextId + 1)];
}"""


class PlayControls:
    def __init__(self):
        self.attempts = {}
        self.active_controls = {}
        self.settled_controls = set()
        self.settled_players = set()
        self.automatic_masters = {}
        self.element_ids = count(1, 2)

    def mark_media(self, frame, url, kind, activation):
        if kind and activation is not None:
            control, video = activation
            self.settled_controls.add(control)
            self.settled_players.add(video)
        elif kind == "HLS master":
            self.automatic_masters.setdefault(frame, set()).add(resource_url(url))

    async def state(self, control, native, frame):
        options = [native, list(self.automatic_masters.get(frame, ())), next(self.element_ids)]
        return await control.evaluate(CONTROL_STATE, options, timeout=CONTROL_TIMEOUT_MS)

    async def activate(self, page, browser_error, have_candidates):
        choices = []
        for native in (False, True):
            for frame in page.frames:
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
                        state = await self.state(control, native, frame)
                        if state is None:
                            continue
                        control_id, player = state
                        tries = self.attempts.get(control_id, 0)
                        if control_id in self.settled_controls or (native and player in self.settled_players):
                            continue
                        if not have_candidates or tries < 3:
                            choices.append((tries, frame, control, native, control_id, player))
                    except browser_error:
                        continue
        # Give untried controls a turn before retrying an ineffective control.
        for _, frame, control, native, control_id, player in sorted(choices, key=lambda item: item[0]):
            previous = self.active_controls.get(frame)
            self.active_controls[frame] = (control_id, player)
            try:
                if native:
                    started = await control.evaluate("""video => {
                        if (!video.paused || video.ended) return false;
                        video.play().catch(() => {});
                        return true;
                    }""", timeout=CONTROL_TIMEOUT_MS)
                    if not started:
                        self.active_controls[frame] = previous
                        continue
                else:
                    if await self.state(control, native, frame) != [control_id, player]:
                        self.active_controls[frame] = previous
                        continue
                    await control.click(timeout=CONTROL_TIMEOUT_MS)
            except browser_error:
                self.active_controls[frame] = previous
                continue
            self.attempts[control_id] = self.attempts.get(control_id, 0) + 1
            return True
        return False


async def browser_session(url, rendered_path, timeout, playwright_api):
    media = ObservedMedia()
    playwright = browser = page = None
    pending = set()
    request_deadlines = {}
    controls = PlayControls()
    request_controls = {}
    fetch_owners = {}
    sample_tokens = count(1)
    probe_slots = asyncio.Semaphore(2)
    browser_error = playwright_api.Error
    observation_error = None
    rendered_html = None

    def player_body(source, url, token=None, sample=None):
        url = resource_url(http_url(url))
        frame = source["frame"]
        if token is None:
            if url in media.segments:
                return None
            token = next(sample_tokens)
            key = (frame, url, token)
            request_deadlines[key] = monotonic() + REQUEST_GRACE
            request_controls[key] = fetch_owners.get(url, {}).get(frame, controls.active_controls.get(frame))
            return token
        key = (frame, url, token)
        if request_deadlines.pop(key, None) is not None:
            controls.mark_media(frame, url, inspect_sample(media, url, sample), request_controls.pop(key, None))

    def mark_worker(url, kind):
        if kind:
            for frame, activation in fetch_owners.get(url, {}).items():
                controls.mark_media(frame, url, kind, activation)

    async def probe(request):
        async with probe_slots:
            if resource_url(request.url) not in media.segments:
                return await probe_native_request(browser, request, observer, options)

    async def observe(response):
        nonlocal observation_error
        try:
            kind = await inspect_response(response, media, probe)
            if kind:
                controls.mark_media(response.request.frame, response.url, kind, request_controls.get(response.request))
        except browser_error:
            # Redirects, aborted requests and closed frames can have no body.
            pass
        except Exception as error:
            observation_error = str(error)
        finally:
            forget_request(response.request)

    def forget_request(request):
        request_deadlines.pop(request, None)
        request_controls.pop(request, None)

    def on_request(request):
        with suppress(browser_error):
            frame = request.frame
            activation = controls.active_controls.get(frame)
            if request.resource_type in {"fetch", "xhr"}:
                fetch_owners.setdefault(resource_url(request.url), {})[frame] = activation
            if activation is not None:
                request_controls[request] = activation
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
        context.on("requestfailed", forget_request)
        context.on("response", on_response)
        page = await context.new_page()
        await observe_workers(context, page, media, mark_worker, request_deadlines, pending, browser_error)
        await page.goto(url, wait_until="commit", timeout=0)
        # Let automatic playback issue its initial requests before activating Play.
        click_after = monotonic() + 1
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
                waiting_for_play = await controls.activate(page, browser_error, bool(candidates))
                if waiting_for_play:
                    click_after = monotonic() + PLAY_RETRY
                    settled_since = monotonic()
            if candidates:
                if candidates != last_candidates:
                    settled_since = monotonic()
                now = monotonic()
                awaiting_media = any(deadline > now for deadline in request_deadlines.values())
                # A preload can finish before its page mounts the feature's Play
                # control. Allow the same startup grace as a pending media request
                # until an activation yields media. Each in-flight request also
                # gets its own grace, bounded by the scan's overall timeout.
                settle_for = 1 if controls.settled_players else REQUEST_GRACE
                if not waiting_for_play and not awaiting_media and now - settled_since >= settle_for:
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
