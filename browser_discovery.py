"""Observe scripted players using an isolated, short-lived Chromium session."""

import asyncio
from base64 import b64decode, b64encode
from collections import deque
from contextlib import AsyncExitStack, asynccontextmanager, contextmanager, suppress
from contextvars import ContextVar
from dataclasses import replace
from hashlib import sha256
import json
from itertools import chain, count
from pathlib import Path
import re
import sys
from time import monotonic
from urllib.parse import unquote, urlsplit

from browser_download import BrowserMP4, discover_in_session
from hls_body import MAX_MANIFEST_BYTES
import package_runtime
from progress_events import report
from playback import Playback, header_referrer_policy, meta_referrer_policy, origin
from video_fetch import (AD_FILENAME_STEMS, AD_MEDIA_EXTENSIONS, AD_PATH_COMPONENTS, Candidate, GENERIC_TYPES,
                         MEDIA_TYPES, SNIFF_BYTES, discover, display_label, http_url, resolve_url, resource_url, sniff_media)


DISCOVERY_TIMEOUT = 30
REQUEST_GRACE = 4
PLAY_RETRY = 1.2
MAX_PLAY_ATTEMPTS = 3
CONTROL_TIMEOUT_MS = 350
PLAY_NAME = re.compile(r"^play(?:\s+(?:video|movie|clip)(?:\s*:\s*\S.*)?|\s+now)?"
                       r"(?:\s+\((?:[a-z0-9]|space|enter)\))?$", re.I)
HLS_ATTRIBUTE = re.compile(r'(?:^|,)([A-Z0-9-]+)=(?:"([^"]*)"|[^,"]*)')
VARIABLE_REFERENCE = re.compile(r'\{\$([a-zA-Z0-9_-]+)\}')


def is_audio_rendition(tag, attributes):
    return tag == "#EXT-X-MEDIA" and any(match[1] == "TYPE" and match[0].partition("=")[2] == "AUDIO"
                                         for match in HLS_ATTRIBUTE.finditer(attributes))


class BrowserDiscoveryError(Exception):
    failure = "unexpected"

    def __init__(self, *args, failure=None):
        super().__init__(*args)
        if failure:
            self.failure = failure


class NoBrowserMedia(BrowserDiscoveryError):
    failure = "no-media"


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
    def __init__(self, ad_filter=None):
        self.ad_filter = ad_filter
        self.discovery_finished = False
        self.sources = {}
        self.confirmed = {}
        self.masters = set()
        self.members = set()
        self.segments = set()
        self.nonmedia = set()
        self.unrecognized_bodies = set()
        self.failed = set()
        self.redirects = {}
        self.redirect_finals = {}
        self.redirect_order = count()
        self.master_signatures = {}
        self.rendition_reports = {}
        self.parent_variables = {}
        self.importing_playlists = {}
        self.complete_manifests = {}
        self.variants = {}
        self.documents = {}
        self.request_sources = {}

    def excludes(self, url):
        return self.ad_filter is not None and self.ad_filter(url)

    def add(self, candidate, *, observed=False):
        url = resource_url(candidate.url)
        if observed:
            self.confirmed[url] = candidate.kind
            self.nonmedia.discard(url)
        previous = self.sources.get(url)
        if previous is None or (candidate.label and not previous.label):
            self.sources[url] = candidate

    def manifest(self, url, body, complete=True):
        url = resource_url(url)
        self.add(Candidate(url, "HLS"), observed=True)
        if complete:
            self.complete_manifests[url] = body
        if self.importing_playlists.get(url) == body:
            return
        self.importing_playlists.pop(url, None)
        self.master_signatures.pop(url, None)
        parsed = self._read_members(url, body, {})
        if parsed is None:
            return
        variables, children = parsed
        if children and complete:
            # A common entry may rotate tickets or select different titles.
            # Equal text alone cannot identify relative members or query variables.
            self.master_signatures[url] = (sha256(body).digest(), frozenset(children),
                                           frozenset(variables.values.items()))
        if not complete:
            self.rendition_reports.pop(url, None)
        if children and variables.values:
            for child in self._redirected_urls(children):
                self._bind_parent(child, url, variables.values)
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

    def _redirected_urls(self, urls):
        reached = set(urls)
        pending = list(reached)
        while pending:
            for target in self.redirects.get(pending.pop(), ()):
                if target not in reached:
                    reached.add(target)
                    pending.append(target)
        return reached

    def redirect(self, previous, target, final=None, *, successful=True):
        # Only successful chains supply display destinations. For playlist
        # membership, every observed hop can lead to another rendition URL.
        destinations = self.redirect_finals.setdefault(previous, {})
        if successful:
            destinations[final or target] = next(self.redirect_order)
        targets = self.redirects.setdefault(previous, set())
        if target in targets:
            return
        targets.add(target)
        if previous in self.members:
            destinations = self._redirected_urls([target])
            self.members.update(destinations)
            if previous in self.segments:
                self.segments.update(destinations)
            for master, values in self.parent_variables.get(previous, {}).items():
                for destination in destinations:
                    self._bind_parent(destination, master, values)

    def _read_members(self, url, body, parent):
        variables = PlaylistVariables(url, parent)
        # A later invalid definition can invalidate earlier member references.
        members = set()
        segments = set()
        variants = set()
        reports = set()
        ended = False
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
                if tag == "#EXT-X-ENDLIST":
                    ended = True
                if tag in {"#EXT-X-STREAM-INF", "#EXT-X-I-FRAME-STREAM-INF", "#EXT-X-IMAGE-STREAM-INF", "#EXT-X-MEDIA"}:
                    master = True
                if tag == "#EXT-X-STREAM-INF":
                    variant_follows = True
                    continue
                if tag not in {"#EXT-X-DEFINE", "#EXT-X-I-FRAME-STREAM-INF", "#EXT-X-IMAGE-STREAM-INF", "#EXT-X-MEDIA",
                               "#EXT-X-MAP", "#EXT-X-PART", "#EXT-X-RENDITION-REPORT", "#EXT-X-KEY", "#EXT-X-SESSION-KEY"}:
                    continue
                quoted = {match[1]: match[2] for match in HLS_ATTRIBUTE.finditer(attributes) if match[2] is not None}
                if tag == "#EXT-X-DEFINE":
                    if not variables.define(quoted):
                        return
                    continue
                relative = quoted.get("URI", "")
                segment = tag in {"#EXT-X-MAP", "#EXT-X-PART", "#EXT-X-KEY", "#EXT-X-SESSION-KEY"}
            relative = variables.expand(relative)
            member = resolve_url(url, relative) if relative else None
            if member:
                member = resource_url(member)
            if member and member != url:
                if line.startswith("#EXT-X-RENDITION-REPORT:"):
                    reports.add(member)
                    continue
                members.add(member)
                if segment:
                    segments.add(member)
                elif not line.startswith("#") or is_audio_rendition(tag, attributes):
                    variants.add(member)
        if master:
            self.masters.add(url)
            self.variants[url] = variants
        if ended and not master:
            self.rendition_reports[url] = reports
        else:
            self.rendition_reports.pop(url, None)
        self.members.update(self._redirected_urls(members))
        self.segments.update(self._redirected_urls(segments))
        return variables, members - segments if master else set()

    def playback_context(self, playback):
        # Include entry URLs so a captured, redirected child can resolve its
        # relative references from the final URL without requesting a new ticket.
        for url, body in self.complete_manifests.items():
            playback.manifests[url] = (url, body)
        for entry, destinations in self.redirect_finals.items():
            if destinations:
                final = max(destinations, key=destinations.get)
                if final in playback.manifests:
                    playback.manifests[entry] = playback.manifests[final]
        self.rendition_context(playback)

    def rendition_context(self, playback):
        observed_variants = {master: self._redirected_urls(variants) & playback.observed.keys()
                             for master, variants in self.variants.items()}
        owners = {}
        for master, variants in observed_variants.items():
            for url in variants:
                owners.setdefault(url, set()).add(master)
        for master, variants in observed_variants.items():
            # Only renditions owned by this master supply sibling evidence.
            # Drop conflicting fields and keep each destination separate.
            by_origin = {}
            for url in variants:
                if len(owners[url]) == 1:
                    by_origin.setdefault(origin(url), []).append(playback.observed[url])
            for site, contexts in by_origin.items():
                shared = dict(contexts[0])
                for context in contexts[1:]:
                    shared = {k: v for k, v in shared.items() if context.get(k) == v}
                playback.rendition_headers[master, site] = shared

    def candidates(self):
        peers = {}
        latest = {}
        for destinations in self.redirect_finals.values():
            by_signature = {}
            for url, order in destinations.items():
                if url in self.nonmedia:
                    continue
                signature = self.master_signatures.get(url)
                if signature is not None:
                    latest[url] = max(latest.get(url, -1), order)
                    first = by_signature.setdefault(signature, url)
                    if url != first:
                        peers.setdefault(first, set()).add(url)
                        peers.setdefault(url, set()).add(first)

        # An observed completed rendition can identify another completed peer.
        # Keep one playable representative, even when reports form a cycle.
        for url, reports in self.rendition_reports.items():
            for peer in self._redirected_urls(reports):
                if peer in self.rendition_reports:
                    peers.setdefault(url, set()).add(peer)
                    peers.setdefault(peer, set()).add(url)
        remaining = set(peers)
        hidden = set(self.members)
        aliases = {}
        while remaining:
            first = remaining.pop()
            group = {first}
            pending = [first]
            while pending:
                url = pending.pop()
                neighbors = peers[url] & remaining
                remaining.difference_update(neighbors)
                group.update(neighbors)
                pending.extend(neighbors)
            if group & self.members:
                hidden.update(group)
            else:
                current = min(group, key=lambda url: (-latest.get(url, -1), url))
                aliases.update(dict.fromkeys(group, current))
        roots = {}
        resolved = {}
        documents = [self.sources.values(), *self.documents.values()]
        for source in chain.from_iterable(documents):
            url = resource_url(source.url)
            if self.excludes(url) or self.ad_filter and self.ad_filter.rejected_root(url, source.playback):
                continue
            if url in self.redirect_finals:
                destinations = self.redirect_finals[url]
                confirmed = [target for target in destinations if target in self.confirmed and target not in self.nonmedia]
                if confirmed:
                    url = max(confirmed, key=destinations.get)
                elif url not in self.confirmed and not any(
                    target not in self.nonmedia and target not in self.unrecognized_bodies
                    and target not in self.failed and target not in hidden for target in destinations
                ):
                    continue
                # A successful generic transfer can be opaque to every reader.
                # Its rendered entry can issue a fresh ticket on the next visit.
            elif url in self.failed and url not in self.confirmed:
                continue
            url = aliases.get(url, url)
            resolved[resource_url(source.url)] = url
            if url in self.nonmedia or url in hidden or self.excludes(url):
                continue
            previous = roots.get(url)
            declared = previous.kind if previous else source.kind
            kind = "HLS master" if url in self.masters else self.confirmed.get(url, declared)
            label = (previous.label if previous else "") or source.label
            playback = (previous.playback if previous else None) or source.playback
            roots[url] = Candidate(url, kind, label, playback=playback, ad_filter=self.ad_filter)
        groups = {}
        equivalent = {}
        grouped = set()
        for document in documents:
            local = {resource_url(item.url): item for item in document}
            for label, player in (group for item in document for group in item.players):
                sources = {}
                for source in player:
                    source = resource_url(source)
                    url = resolved.get(source)
                    if url in roots:
                        sources.setdefault(url, local.get(source, roots[url]))
                options = [replace(roots[url], playback=source.playback) for url, source in sources.items()]
                if not options:
                    continue
                first = next((item for item in options if item.kind == "HLS master"), None)
                first = first or next((item for item in options if item.kind.startswith("HLS")), options[0])
                title = replace(first, label=label or first.label,
                                alternatives=tuple(item for item in options if item != first))
                signature = frozenset((item.url, item.playback.scope() if item.playback else None) for item in options)
                matches = equivalent.setdefault(signature, [])
                for titles, index in matches:
                    previous = titles[index]
                    if not previous.label or not title.label or previous.label == title.label:
                        if not previous.label:
                            titles[index] = replace(previous, label=title.label)
                        break
                else:
                    titles = groups.setdefault(options[0].url, [])
                    matches.append((titles, len(titles)))
                    titles.append(title)
                grouped.update(item.url for item in options)
        return [title for url, item in roots.items() for title in groups.get(url, [] if url in grouped else [item])]


def body_extent(status, content_range):
    """Return True for a full representation, False for a prefix, None for an unusable range."""
    if status != 206:
        return True
    match = re.fullmatch(r"bytes 0+-(\d{1,20})/(\d{1,20}|\*)", content_range.strip(), re.I | re.ASCII)
    if match:
        end, total = match.groups()
        if total == "*":
            return False
        if int(end) < int(total):
            return int(end) + 1 == int(total)
    return None


async def inspect_response(response, media, probe=None):
    if not response.ok and (response.status == 304 or 300 <= response.status < 400 and response.headers.get("location")):
        return  # A redirect or cache validation carries no terminal representation.
    try:
        url = resource_url(http_url(response.url))
    except ValueError:
        return
    request = response.request
    target = url
    previous = request.redirected_from
    while previous is not None:
        previous_url = resource_url(previous.url)
        media.redirect(previous_url, target, final=url, successful=response.ok)
        target = previous_url
        previous = previous.redirected_from
    if not response.ok:
        media.failed.add(url)
        return
    media.failed.discard(url)
    mime = response.headers.get("content-type", "").partition(";")[0].strip().lower()
    if url in media.segments or ((request.resource_type != "document" or mime in MEDIA_TYPES)
                                and media.excludes(url)):
        return
    complete = body_extent(response.status, response.headers.get("content-range", ""))
    length = response.headers.get("content-length", "").strip()
    empty = response.status in (204, 205) or re.fullmatch("0+", length)
    if complete and request.method != "HEAD" and empty:
        media.nonmedia.add(url)
        return
    kind = MEDIA_TYPES.get(mime)
    if complete is not None and not kind and mime not in GENERIC_TYPES:
        media.nonmedia.add(url)
    if kind == "MP4":
        if not urlsplit(url).path.lower().endswith((".m4s", ".cmfv", ".cmfa")):
            media.add(Candidate(url, kind), observed=True)
            return kind
        return
    if kind == "HLS":
        media.add(Candidate(url, kind), observed=True)
    elif mime not in GENERIC_TYPES and not urlsplit(url).path.lower().endswith(".m3u8"):
        return
    if request.method == "HEAD" or complete is None:
        return kind
    identity = response.headers.get("content-encoding", "").strip().lower() in {"", "identity"}
    declared_size = int(length) if length.isdecimal() else None
    if not response.from_service_worker and identity and (declared_size is None or declared_size <= MAX_MANIFEST_BYTES):
        await response.finished()
        size = (await request.sizes())["responseBodySize"]
        if 0 < size <= MAX_MANIFEST_BYTES or (size == 0 and declared_size is not None):
            body = await response.body()
            if declared_size is not None and len(body) != declared_size:
                return kind
            return inspect_body(media, url, body, complete=complete) or kind
    if mime in {"application/octet-stream", "binary/octet-stream"} and urlsplit(url).path.lower().endswith(".mp4"):
        media.add(Candidate(url, "MP4"), observed=True)
        return "MP4"
    # Window fetch/XHR and dedicated-worker responses are inspected at their original requests.
    # Chromium's native media requests have no such JavaScript response.
    if (probe and request.method == "GET" and request.resource_type == "media"
            and not response.from_service_worker):
        return inspect_sample(media, url, await probe(request)) or kind
    return kind


def inspect_body(media, url, body, *, complete=True):
    detected = sniff_media(body[:SNIFF_BYTES], "")
    if detected and media.excludes(url):
        return
    if complete and not detected:
        media.unrecognized_bodies.add(url)
    if detected == "HLS":
        if not complete:
            # A truncated final URI can name an entirely different resource.
            end = max(body.rfind(b"\n"), body.rfind(b"\r"))
            body = body[:end + 1]
        media.manifest(url, body, complete=complete)
        return "HLS master" if url in media.masters else "HLS"
    if detected == "MP4":
        media.add(Candidate(url, detected), observed=True)
    elif (not body and complete) or body[:SNIFF_BYTES].lstrip().startswith(b"<"):
        media.nonmedia.add(url)
    return detected


def inspect_sample(media, url, sample):
    if not sample or url in media.segments:
        return
    limit = MAX_MANIFEST_BYTES
    encoded = sample["data"]
    if len(encoded) > 4 * ((limit + 2) // 3):
        return
    data = b64decode(encoded, validate=True)
    if len(data) > limit:
        return
    return inspect_body(media, url, data, complete=sample["complete"])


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


async def observe_native(context, frame, media, samples, pending, browser_error, targets):
    """Tap an original, known-length native response without consuming the player's stream."""
    try:
        client = await context.new_cdp_session(frame)
        info = await client.send("Target.getTargetInfo")
        target = info["targetInfo"]["targetId"]
        if target in targets:
            await client.detach()
            return
        targets.add(target)
    except browser_error:
        return  # Same-process frames are already covered by their page's session.
    buffers = {"maxTotalBufferSize": SNIFF_BYTES * 4, "maxResourceBufferSize": SNIFF_BYTES}
    # A CDP reader must witness requestWillBeSent to open the original stream.
    # Keep readers ready before navigation and replace each claimed session.
    # Detaching a reader stops payload events for that request alone.
    readers = []
    paused = {}
    handoffs = {}

    async def detach(reader):
        with suppress(browser_error):
            await reader.detach()

    async def new_reader():
        reader = await context.new_cdp_session(frame)
        witnessed = set()
        def started(info):
            if info.get("type") == "Media":
                witnessed.add(info["requestId"])
        def finished(info):
            witnessed.discard(info["requestId"])
        reader.on("Network.requestWillBeSent", started)
        reader.on("Network.loadingFinished", finished)
        reader.on("Network.loadingFailed", finished)
        try:
            await reader.send("Network.enable", buffers)
        except browser_error:
            await detach(reader)
            raise
        return reader, witnessed

    async def prepare():
        try:
            readers.append(await new_reader())
        except browser_error:
            pass  # The frame may have navigated away.

    def schedule(coroutine):
        task = asyncio.create_task(coroutine)
        pending.add(task)
        task.add_done_callback(pending.discard)

    def take_handoff(interception):
        entry = handoffs.pop(interception, None)
        if entry:
            reader, timer, failed = entry
            timer.cancel()
            reader.remove_listener("Network.loadingFailed", failed)
            return reader

    def abandon(interception):
        reader = take_handoff(interception)
        if reader:
            schedule(detach(reader))

    async def inspect(event):
        request_id = event.get("networkId")
        interception = event["requestId"]
        url = resource_url(event["request"]["url"])
        if "responseStatusCode" in event or "responseErrorReason" in event:
            headers = paused.get(interception)
            if headers is not None and not headers.done():
                headers.set_result(event)
            else:
                await client.send("Fetch.continueRequest", {"requestId": event["requestId"]})
            return
        request_headers = {k.lower(): v for k, v in event["request"]["headers"].items()}
        reader = take_handoff(event.get("redirectedRequestId"))
        if (media.discovery_finished or not request_id or event["request"]["method"] != "GET" or url in media.segments
                or request_headers.get("range", "bytes=0-").lower().split("-")[0] != "bytes=0"):
            if reader:
                await detach(reader)
            await client.send("Fetch.continueRequest", {"requestId": event["requestId"]})
            return
        if reader is None:
            if readers:
                pair = next((item for item in readers if request_id in item[1]), readers[0])
                readers.remove(pair)
                reader, witnessed = pair
                schedule(prepare())
            else:
                try:
                    reader, witnessed = await new_reader()
                except browser_error:
                    await client.send("Fetch.continueRequest", {"requestId": interception})
                    return
            if request_id not in witnessed:
                # Network.enable cannot attach to an already-issued request.
                # Give its new reader the next requestWillBeSent by redirecting
                # the paused GET to itself before sending anything to the server.
                redirect_headers = [{"name": "Location", "value": event["request"]["url"]},
                                    {"name": "Cache-Control", "value": "no-store"}]
                if origin := request_headers.get("origin"):
                    redirect_headers.extend([{"name": "Access-Control-Allow-Origin", "value": origin},
                                             {"name": "Access-Control-Allow-Credentials", "value": "true"}])
                # The player can abandon the synthetic redirect. Release only
                # the unclaimed reader, including when no successor ever pauses.
                def failed(info):
                    if info["requestId"] == request_id:
                        abandon(interception)
                reader.on("Network.loadingFailed", failed)
                timer = asyncio.get_running_loop().call_later(REQUEST_GRACE, abandon, interception)
                handoffs[interception] = reader, timer, failed
                try:
                    await client.send("Fetch.fulfillRequest", {"requestId": interception, "responseCode": 307,
                                                              "responseHeaders": redirect_headers})
                except browser_error:
                    abandon(interception)
                    await client.send("Fetch.continueRequest", {"requestId": interception})
                return
        # Pace just this request until its separate reader has sampled the
        # signature. A fast local server can otherwise send the entire movie
        # through CDP before the first dataReceived callback runs.
        initial_request = event["requestId"]
        response = None
        result = None
        sample = None
        applied_rule = asyncio.get_running_loop().create_future()
        def request_info(info):
            if info["requestId"] == request_id and not applied_rule.done():
                applied_rule.set_result(info.get("appliedNetworkConditionsId"))
        reader.on("Network.requestWillBeSentExtraInfo", request_info)
        try:
            headers = paused[interception] = asyncio.get_running_loop().create_future()
            rules = await reader.send("Network.emulateNetworkConditionsByRule", {"offline": False,
                "matchedNetworkConditions": [{"urlPattern": url, "latency": 0,
                    "uploadThroughput": -1, "downloadThroughput": MAX_MANIFEST_BYTES // 3}]})
            await client.send("Fetch.continueRequest", {"requestId": initial_request, "interceptResponse": True})
            initial_request = None
            response = await asyncio.wait_for(headers, REQUEST_GRACE)
            if not response or not 200 <= response.get("responseStatusCode", 0) < 300:
                return
            fields = {item["name"].lower(): item["value"] for item in response["responseHeaders"]}
            size = fields.get("content-length", "")
            mime = fields.get("content-type", "").partition(";")[0].strip().lower()
            if (not size.isdecimal() or int(size) <= MAX_MANIFEST_BYTES
                    or fields.get("content-encoding", "").lower() not in {"", "identity"}
                    or mime not in GENERIC_TYPES
                    or (mime.endswith("octet-stream") and urlsplit(url).path.lower().endswith(".mp4"))
                    or body_extent(response["responseStatusCode"], fields.get("content-range", "")) is None):
                return
            # A cached response or a URL with pattern syntax may not use our
            # pacing rule. Only open a payload stream when Chromium confirms it.
            if await asyncio.wait_for(applied_rule, 0.2) not in rules["ruleIds"]:
                return
            result = asyncio.get_running_loop().create_future()
            samples.setdefault((url, request_headers.get("referer", "")), deque()).append(result)
            body_ready = asyncio.get_running_loop().create_future()
            prefix = bytearray()
            limit = SNIFF_BYTES
            def collect(packet):
                nonlocal limit
                if packet.get("requestId") != request_id or body_ready.done() or not packet.get("data"):
                    return
                packet_data = packet["data"]
                room = limit - len(prefix)
                data = b64decode(packet_data[:4 * ((room + 2) // 3)])[:room]
                if limit == SNIFF_BYTES:
                    if sniff_media(bytes(prefix + data), "") == "HLS":
                        limit = MAX_MANIFEST_BYTES
                        room = limit - len(prefix)
                        data = b64decode(packet_data[:4 * ((room + 2) // 3)])[:room]
                prefix.extend(data)
                if len(prefix) == limit or sniff_media(bytes(prefix[:12]), "") == "MP4":
                    body_ready.set_result(True)
            def finished(packet):
                if packet.get("requestId") == request_id and not body_ready.done():
                    body_ready.set_result(True)
            reader.on("Network.dataReceived", collect)
            reader.on("Network.loadingFinished", finished)
            reader.on("Network.loadingFailed", finished)
            initial = await reader.send("Network.streamResourceContent", {"requestId": request_id})
            collect({"requestId": request_id, "data": initial["bufferedData"]})
            await client.send("Fetch.continueResponse", {"requestId": response["requestId"]})
            response = None
            with suppress(asyncio.TimeoutError):
                await asyncio.wait_for(body_ready, REQUEST_GRACE)
            if prefix:
                sample = {"data": b64encode(prefix).decode("ascii"), "complete": False}
        except (browser_error, asyncio.TimeoutError):
            pass
        finally:
            paused.pop(interception, None)
            if result is not None and not result.done():
                result.set_result(sample)
            await detach(reader)
            with suppress(browser_error):
                if initial_request is not None:
                    await client.send("Fetch.continueRequest", {"requestId": initial_request})
                if response is not None:
                    await client.send("Fetch.continueRequest", {"requestId": response["requestId"]})

    async def paused_request(event):
        with suppress(browser_error):
            await inspect(event)

    await asyncio.gather(prepare(), prepare())
    client.on("Fetch.requestPaused", lambda event: schedule(paused_request(event)))
    with suppress(browser_error):
        await client.send("Fetch.enable", {"patterns": [{"resourceType": "Media", "requestStage": "Request"}]})


def decode_worker_body(result, size):
    if not 0 < size <= MAX_MANIFEST_BYTES:
        return None
    if result["base64Encoded"]:
        if len(result["body"]) != 4 * ((size + 2) // 3):
            return None
        body = b64decode(result["body"], validate=True)
        return body if len(body) == size else None
    # CDP has decoded the charset and may have consumed a BOM. dataLength
    # bounds original bytes, not their UTF-8 representation.
    if len(result["body"]) <= MAX_MANIFEST_BYTES:
        body = result["body"].encode()
        if len(body) <= MAX_MANIFEST_BYTES:
            return body
    return None


async def observe_workers(context, page, media, mark_worker, worker_mp4, observe_once, deadlines, pending,
                          browser_error, block_ad=None):
    # Dedicated workers have no Window binding. Chromium reports the decoded
    # length of each data chunk, including for compressed, single-use POSTs.
    client = await context.new_cdp_session(page)
    network = await context.browser.new_browser_cdp_session()
    command_ids = count(1)
    replies = {}
    parent_sessions = {}
    starting = {}
    launching = {}
    observed_requests = set()
    paused_requests = {}
    session_targets = {}
    target_types = {}
    target_urls = {}
    responses = {}
    worker_requests = {}
    originals = {}
    network_ids = {}
    redirect_chains = {}
    main_frame = (await client.send("Page.getFrameTree"))["frameTree"]["frame"]["id"] if block_ad else None
    initial_navigation = True

    def remember_request(request):
        if not media.discovery_finished and request.resource_type in {"fetch", "xhr", "media"}:
            url = resource_url(request.url)
            # The response may predate Network.enable on the worker session.
            # Only use the original Playwright handle if it is unambiguous.
            originals[url] = request if url not in originals else None

    context.on("request", remember_request)

    def schedule(coroutine):
        task = asyncio.create_task(coroutine)
        pending.add(task)
        task.add_done_callback(pending.discard)
        return task

    async def send(session, method, params, queued=None):
        command = next(command_ids)
        reply = asyncio.get_running_loop().create_future()
        replies[command] = reply
        try:
            envelope = {"sessionId": session, "message": json.dumps({"id": command, "method": method, "params": params})}
            if parent := parent_sessions.get(session):
                await send(parent, "Target.sendMessageToTarget", envelope)
            else:
                await client.send("Target.sendMessageToTarget", envelope)
            if queued is not None and not queued.done():
                queued.set_result(None)  # The browser holds the command for the target.
            return await asyncio.wait_for(reply, REQUEST_GRACE)
        except (browser_error, asyncio.TimeoutError):
            return None  # The worker may have terminated.
        finally:
            replies.pop(command, None)

    network_options = {"maxTotalBufferSize": MAX_MANIFEST_BYTES * 4, "maxResourceBufferSize": MAX_MANIFEST_BYTES}

    async def attach(target, queued=None):
        try:
            with suppress(browser_error, asyncio.TimeoutError):
                attached = await asyncio.wait_for(
                    client.send("Target.attachToTarget", {"targetId": target, "flatten": False}), REQUEST_GRACE,
                )
                session_targets[attached["sessionId"]] = target
                await send(attached["sessionId"], "Network.enable", network_options, queued)
        finally:
            if queued is not None and not queued.done():
                queued.set_result(None)

    def created(event):
        info = event["targetInfo"]
        target_types[info["targetId"]] = info["type"]
        target_urls[info["targetId"]] = info["url"]
        if block_ad and info["type"] in {"iframe", "service_worker"}:
            return  # The startup-paused session enables network observation.
        queued = None
        if info["type"] == "worker":
            # Playwright resumes a new dedicated worker as soon as its main
            # script arrives, before another CDP client can enable Network on
            # it. continue_request holds that script until this session's
            # Network.enable is queued, so it reaches the worker first.
            queued = asyncio.get_running_loop().create_future()
            launching[queued] = {info.get("parentId"), info.get("parentFrameId")} - {None}
            queued.add_done_callback(launching.pop)
        task = schedule(attach(info["targetId"], queued))
        starting[task] = info.get("parentFrameId") or info["targetId"]
        task.add_done_callback(starting.pop)

    async def attribute(session, url, kind, *, worker_get=None, resource_type=None):
        target = session_targets.get(session)
        dedicated = target_types.get(target) == "worker"
        script = target_urls.get(target) if dedicated else None
        if kind == "MP4" and worker_get is not None:
            # These bytes and fromServiceWorker came from the same CDP request.
            requested, document = worker_get
            if dedicated and not script:
                script = document
            worker_mp4(url, requested, script, originals.get(url), resource_type, document)
        if not kind or not dedicated:
            return
        if not script:
            location = await send(session, "Runtime.evaluate", {"expression": "location.href"})
            script = location and location["result"].get("value")
        mark_worker(script, url, kind)

    async def read(key, url, size, shared, complete, worker_get, resource_type):
        try:
            if url in media.segments or not 0 < size <= MAX_MANIFEST_BYTES:
                return
            session, request = key
            original = originals.get(url) if network_ids.get(url) == request else None
            if shared and original:
                response = await original.response()
                if response and originals.get(url) is original:
                    await attribute(session, url, await observe_once(response))
                    return
            params = {"requestId": request}
            result = (await send(session, "Network.getResponseBody", params) if session
                      else await client.send("Network.getResponseBody", params))
            if result:
                body = decode_worker_body(result, size)
                if body is None:
                    return
            elif original:
                response = await original.response()
                if response is None or originals.get(url) is not original:
                    return
                body = await response.body()
                if len(body) != size:
                    return
            else:
                return
            kind = inspect_body(media, url, body, complete=complete)
            await attribute(session, url, kind, worker_get=worker_get, resource_type=resource_type)
        except (browser_error, ValueError):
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
        if message["method"] == "Target.receivedMessageFromTarget":
            received(message["params"])
        elif message["method"] == "Target.attachedToTarget" and block_ad:
            watch_target(message["params"], parent=payload["sessionId"])
        elif message["method"] == "Runtime.bindingCalled" and message["params"]["name"] == "__videoFetchBlocked":
            if block_ad:
                block_ad(message["params"]["payload"])
        else:
            handle_network(payload["sessionId"], message["method"], message["params"])

    def handle_network(session, method, event):
        if media.discovery_finished:
            return
        request_id = event.get("requestId")
        key = (session, request_id)
        if method == "Network.requestWillBeSent":
            observed_requests.add(request_id)
            request = event["request"]
            worker_requests[key] = ((request["url"] + request.get("urlFragment", ""), event.get("documentURL", ""))
                                    if request["method"] == "GET" else None)
            if (event.get("type") != "Document" and
                    urlsplit(request["url"]).scheme in {"https", "http"} and request.get("referrerPolicy")):
                # Chromium supplies the effective policy at request time,
                # including fetch overrides and the originating iframe. Worker
                # requests may have a non-HTTP or ambiguous source document.
                source = (event.get("documentURL", ""), request["referrerPolicy"])
                media.request_sources.setdefault(resource_url(request["url"]), set()).add(source)
            if request_id in paused_requests:
                paused_requests[request_id].set()
        elif method in {"Network.loadingFailed", "Network.loadingFinished"}:
            observed_requests.discard(request_id)
            worker_requests.pop(key, None)
        if method == "Network.responseReceived":
            response = event["response"]
            try:
                url = resource_url(http_url(response["url"]))
            except ValueError:
                return
            mime = response["mimeType"].partition(";")[0].strip().lower()
            if (not 200 <= response["status"] < 300 or url in media.segments
                    or (event["type"] != "Document" or mime in MEDIA_TYPES) and media.excludes(url)):
                return
            dedicated = target_types.get(session_targets.get(session)) == "worker"
            if dedicated and mime == "video/mp4":
                if not urlsplit(url).path.lower().endswith((".m4s", ".cmfv", ".cmfa")):
                    media.add(Candidate(url, "MP4"), observed=True)
                    schedule(attribute(session, url, "MP4"))
                return
            plausible = mime in GENERIC_TYPES or MEDIA_TYPES.get(mime) == "HLS"
            if not plausible and not urlsplit(url).path.lower().endswith(".m3u8"):
                return
            headers = {name.lower(): value for name, value in response["headers"].items()}
            complete = body_extent(response["status"], headers.get("content-range", ""))
            if complete is None:
                if dedicated and MEDIA_TYPES.get(mime) == "HLS":
                    media.add(Candidate(url, "HLS"), observed=True)
                    schedule(attribute(session, url, "HLS"))
                return
            compressed = headers.get("content-encoding", "").strip().lower() not in {"", "identity"}
            synthetic = response.get("fromServiceWorker")
            if dedicated or (session and compressed) or (synthetic and event["type"] == "Media"):
                responses[key] = [url, 0, dedicated and not (compressed or synthetic), complete,
                                  worker_requests.get(key, ("", "")) if synthetic else None, event["type"].lower()]
                deadlines[key] = monotonic() + REQUEST_GRACE
        elif key in responses:
            if method == "Network.dataReceived":
                responses[key][1] += event["dataLength"]
            elif method in {"Network.loadingFailed", "Network.loadingFinished"}:
                url, size, shared, complete, worker_get, resource_type = responses.pop(key)
                if method == "Network.loadingFinished":
                    schedule(read(key, url, size, shared, complete, worker_get, resource_type))
                else:
                    deadlines.pop(key, None)

    async def continue_request(event):
        nonlocal initial_navigation
        # Playwright can resume a new worker before another CDP client attaches.
        # Hold its first fetch/XHR until chunk reporting is active. Continue the
        # original request without overriding its method, headers or body.
        request_id = event.get("networkId")
        url = resource_url(event["request"]["url"])
        if block_ad:
            # The browser target sees every network redirect, including those
            # for which Playwright never emits a terminal request/response.
            previous, explicit = redirect_chains.pop(event.get("redirectedRequestId"), ((), False))
            if event["resourceType"] == "Document" and event.get("frameId") == main_frame and initial_navigation:
                explicit = True
                initial_navigation = False
            if not explicit and block_ad(url, previous):
                media.failed.update(previous)
                with suppress(browser_error):
                    await network.send("Fetch.failRequest", {"requestId": event["requestId"], "errorReason": "BlockedByClient"})
                return
            if not media.discovery_finished:
                redirect_chains[event["requestId"]] = ((*previous, url), explicit)
        if not media.discovery_finished and event["resourceType"] == "Other":
            # A dedicated worker's main script (classic or module) is "Other"
            # and comes from its parent frame, or from its parent worker.
            # Until a worker answers it is not running, so its attach cannot
            # finish; release the script once observation is queued.
            launches = [queued for queued, parents in launching.items() if event.get("frameId") in parents]
            if launches:
                await asyncio.wait(launches, timeout=REQUEST_GRACE)
        if media.discovery_finished or event["resourceType"] not in {"Fetch", "XHR"}:
            with suppress(browser_error):
                await network.send("Fetch.continueRequest", {"requestId": event["requestId"]})
            return
        if url not in network_ids:
            network_ids[url] = request_id
        elif network_ids[url] != request_id:
            network_ids[url] = None
        if request_id not in observed_requests:
            waits = [task for task, frame in starting.items() if frame == event.get("frameId")]
            if waits:
                # Events from the page and browser CDP sessions may interleave.
                # Release observed page/worker requests as soon as their own
                # Network event arrives, even while a sibling is attaching.
                ready = paused_requests[request_id] = asyncio.Event()
                observed = asyncio.create_task(ready.wait())
                try:
                    attached = asyncio.gather(*waits, return_exceptions=True)
                    await asyncio.wait([observed, attached], return_when=asyncio.FIRST_COMPLETED)
                finally:
                    observed.cancel()
                    paused_requests.pop(request_id, None)
        with suppress(browser_error):
            await network.send("Fetch.continueRequest", {"requestId": event["requestId"]})

    client.on("Target.targetCreated", created)
    client.on("Target.targetInfoChanged", lambda event: target_urls.update({
        event["targetInfo"]["targetId"]: event["targetInfo"]["url"],
    }))
    client.on("Target.receivedMessageFromTarget", received)
    for method in ("requestWillBeSent", "responseReceived", "dataReceived", "loadingFailed", "loadingFinished"):
        client.on("Network." + method, lambda event, name=method: handle_network(None, "Network." + name, event))
    network.on("Fetch.requestPaused", lambda event: schedule(continue_request(event)))
    await client.send("Network.enable", network_options)
    await client.send("Target.setDiscoverTargets", {"discover": True, "filter": [
        {"type": "worker"}, {"type": "service_worker"}, {"type": "iframe"},
    ]})
    if block_ad:
        # Chromium can satisfy a controlled request inside a service worker
        # before it reaches Fetch interception. Install a capture listener at
        # worker startup. Let every eligible event reach its original handler.
        rules = [sorted(AD_PATH_COMPONENTS), sorted(AD_FILENAME_STEMS), sorted(AD_MEDIA_EXTENSIONS)]
        worker_filter = """([paths, stems, extensions]) => {
            self.addEventListener('fetch', event => {
                const url = new URL(event.request.url);
                if (!['http:', 'https:'].includes(url.protocol)) return;
                const parts = url.pathname.split('/').map(part =>
                    part.replace(/%([0-9a-f]{2})/gi, (_, hex) => String.fromCharCode(parseInt(hex, 16))).toLowerCase());
                const name = parts.at(-1), dot = name.lastIndexOf('.');
                if (!parts.some(part => paths.includes(part)) &&
                    !(dot >= 0 && stems.includes(name.slice(0, dot)) && extensions.includes(name.slice(dot + 1)))) return;
                event.stopImmediatePropagation();
                event.respondWith(Response.error());
                self.__videoFetchBlocked(url.href);
            }, true);
        }"""
        watch_workers = {"autoAttach": True, "flatten": False, "waitForDebuggerOnStart": True,
                         "filter": [{"type": "service_worker"}, {"type": "iframe"}]}

        async def install_worker_filter(session, target_type):
            if target_type == "iframe":
                # An out-of-process embed owns its service workers and any
                # nested frames. Subscribe before Chromium starts that frame.
                await asyncio.gather(send(session, "Target.setAutoAttach", watch_workers),
                                     send(session, "Network.enable", network_options))
                await send(session, "Runtime.runIfWaitingForDebugger", {})
                return
            # Evaluation runs as soon as the worker has a JS context. Queue it
            # before resuming the worker; waiting for its reply first deadlocks.
            await asyncio.gather(
                send(session, "Runtime.evaluate", {"expression": f"({worker_filter})({json.dumps(rules)})"}),
                send(session, "Runtime.enable", {}),
                send(session, "Runtime.addBinding", {"name": "__videoFetchBlocked"}),
                send(session, "Network.enable", network_options),
                send(session, "Runtime.runIfWaitingForDebugger", {}),
            )

        def watch_target(event, parent=None):
            if event["waitingForDebugger"]:
                session = event["sessionId"]
                parent_sessions[session] = parent
                session_targets[session] = event["targetInfo"]["targetId"]
                schedule(install_worker_filter(session, event["targetInfo"]["type"]))

        client.on("Target.attachedToTarget", watch_target)
        await client.send("Target.setAutoAttach", watch_workers)
    patterns = [{}] if block_ad else [{"resourceType": kind} for kind in ("Fetch", "XHR", "Other")]
    await network.send("Fetch.enable", {"patterns": patterns})


CONTROL_STATE = r"""(control, [native, masters, nextId]) => {
    const idle = v => v.paused && !v.ended && !masters.includes(v.currentSrc.split('#')[0]);
    let videos = native ? [control] : [];
    if (!native) {
        videos = (control.getAttribute('aria-controls') || '').split(/\s+/)
            .map(id => document.getElementById(id)).filter(node => node?.matches('video'));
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
    const activation = [identify(control, nextId), identify(player, nextId + 1)];
    window[Symbol.for('video-fetch.owners')].set(control, activation);
    return activation;
}"""


class PlayControls:
    def __init__(self):
        self.attempts = {}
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

    async def activate(self, page, browser_error):
        choices = []
        waiting = False
        for native in (False, True):
            for frame in page.frames:
                try:
                    controls = frame.locator("video[controls]") if native else frame.get_by_role(
                        "button", name=PLAY_NAME
                    ).or_(frame.get_by_title(PLAY_NAME)).or_(frame.get_by_label(PLAY_NAME).and_(frame.locator("[aria-label]")))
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
                        tries, retry_at = self.attempts.get(control_id, (0, 0))
                        if control_id in self.settled_controls or (native and player in self.settled_players):
                            continue
                        if tries < MAX_PLAY_ATTEMPTS:
                            if monotonic() >= retry_at:
                                choices.append((tries, frame, control, native, control_id, player))
                            else:
                                waiting = True
                    except browser_error:
                        continue
        # Give untried controls a turn before retrying an ineffective control.
        for tries, frame, control, native, control_id, player in sorted(choices, key=lambda item: item[0]):
            try:
                if native:
                    started = await control.evaluate("""video => {
                        if (!video.paused || video.ended) return false;
                        window[Symbol.for('video-fetch.play')](video);
                        return true;
                    }""", timeout=CONTROL_TIMEOUT_MS)
                    if not started:
                        continue
                    report("note", "Play activated on the video")
                else:
                    if await self.state(control, native, frame) != [control_id, player]:
                        continue
                    await control.click(timeout=CONTROL_TIMEOUT_MS)
                    report("note", "Play clicked")
            except browser_error:
                continue
            self.attempts[control_id] = (tries + 1, monotonic() + REQUEST_GRACE * (tries + 1))
            return True, True
        return False, waiting


driver_connected = ContextVar("video_fetch_driver_connected", default=None)


class DriverSpawn:
    """Observe only run-driver transports created by a participating startup task."""

    def __init__(self, spawn):
        self.spawn = spawn
        self.users = 0

    def __call__(self, factory, program, *args, **kwargs):
        connected = driver_connected.get()
        if not connected or "run-driver" not in args:
            return self.spawn(factory, program, *args, **kwargs)

        def protocol_factory():
            protocol = factory()
            notify = protocol.connection_made
            def connection_made(transport):
                notify(transport)
                connected(transport, protocol)
            protocol.connection_made = connection_made
            return protocol
        return self.spawn(protocol_factory, program, *args, **kwargs)


@contextmanager
def observe_driver_start(connected):
    loop = asyncio.get_running_loop()
    spawn = loop.subprocess_exec
    if not isinstance(spawn, DriverSpawn):
        loop.subprocess_exec = spawn = DriverSpawn(spawn)
    spawn.users += 1
    token = driver_connected.set(connected)
    try:
        yield
    finally:
        driver_connected.reset(token)
        spawn.users -= 1
        if not spawn.users:
            loop.subprocess_exec = spawn.spawn


@asynccontextmanager
async def playwright_driver(api):
    # The public manager acquires its client only after the driver handshake.
    # Own the process when asyncio connects its pipes, even if spawning has
    # yet to return or the handshake never answers.
    transport = process = playwright = None
    closing = False
    def connected(new_transport, protocol):
        nonlocal transport, process
        transport = new_transport
        process = asyncio.subprocess.Process(transport, protocol, asyncio.get_running_loop())
        if closing:
            transport.close()

    startup = None
    try:
        with observe_driver_start(connected):
            startup = asyncio.create_task(api.async_playwright().start())
            startup.add_done_callback(lambda task: None if task.cancelled() else task.exception())
            await asyncio.wait([startup])
            playwright = startup.result()
        yield playwright
    finally:
        closing = True
        if playwright:
            with suppress(asyncio.TimeoutError, api.Error):
                await asyncio.wait_for(playwright.stop(), 1)
        if transport:
            transport.close()
            with suppress(asyncio.TimeoutError):
                await asyncio.wait_for(process.wait(), 1)
        if startup and not startup.done():
            # Give a pending handshake a chance to observe the closed pipe.
            if transport:
                await asyncio.wait([startup], timeout=0.5)
            startup.cancel()
            await asyncio.wait([startup], timeout=0.5)


def installed_browsers():
    """Return the installed browser channels the package tries, in order."""
    channels = (("msedge", "Microsoft Edge"), ("chrome", "Google Chrome"))
    # Chrome is the more common browser on a Mac; Windows always includes Edge.
    return channels[::-1] if package_runtime.MAC_APP else channels


async def launch_browser(chromium, api, deadline):
    if package_runtime.ROOT:
        timed_out = []
        channels = installed_browsers()
        for index, (channel, name) in enumerate(channels):
            # A cold start can take several seconds. Share the remaining discovery
            # time, returning any unused budget of the first browser to the second.
            remaining = deadline - monotonic()
            if remaining <= 0:
                raise asyncio.TimeoutError
            budget_ms = remaining * 1000 / (len(channels) - index)
            try:
                browser = await chromium.launch(channel=channel, chromium_sandbox=True, timeout=budget_ms)
            except api.TimeoutError:
                timed_out.append(name)
                continue
            except api.Error:
                continue
            report("note", f"{name} opened")
            return browser
        if timed_out:
            message = f"Timed out starting {' and '.join(timed_out)}. Retry after the browser finishes starting."
        else:
            message = f"Install or repair {' or '.join(name for _, name in channels)}, then retry."
        raise BrowserDiscoveryError(f"{message} Choose View HTML to open the saved original page.",
                                    failure="unexpected" if timed_out else "browser-missing")

    try:
        browser = await chromium.launch()
    except api.Error as error:
        if "Executable doesn't exist" in str(error):
            raise BrowserDiscoveryError(
                f'Chromium is missing. Run "{sys.executable}" -m playwright install chromium --only-shell',
                failure="dependency-missing",
            ) from None
        raise
    report("note", "Chromium opened")
    return browser


async def browser_session(url, rendered_path, timeout, playwright_api, *, ad_filter=None, retain=None):
    media = ObservedMedia(ad_filter)
    driver = AsyncExitStack()
    browser = page = context = None
    pending = set()
    browser_sources = {}
    window_responses = {}
    window_mp4s = {}
    retained = []
    observations = {}
    media_requests = {}
    header_tasks = {}
    document_policies = {}
    request_deadlines = {}
    controls = PlayControls()
    play_failures = set()
    blocked_urls = set()
    sample_tokens = count(1)
    worker_owners = {}
    probe_slots = asyncio.Semaphore(2)
    native_samples = {}
    native_probes = {}
    native_targets = set()
    browser_error = playwright_api.Error
    observation_error = None
    reported_blocked_request = False
    rendered_html = None
    stage = "starting the Playwright driver"
    deadline = monotonic() + timeout

    def capture_headers(request):
        if request not in header_tasks:
            async def read():
                try:
                    return await request.all_headers()
                except browser_error:
                    return None
            header_tasks[request] = asyncio.create_task(read())
        return header_tasks[request]

    def remember_browser_mp4(url, frame, request_url, *, sampled=False):
        if not retain:
            return
        source = browser_sources.get(url)
        if source is None:
            source = browser_sources[url] = BrowserMP4(frame, request_url)
        if source.frame != frame or (sampled and source.sampled_url not in (None, request_url)):
            source.ambiguous = True
        if sampled:
            source.sampled_url = request_url

    def match_window_sample(key):
        transports = window_responses.get(key, set())
        if True in transports:
            frame, url, *_ = key
            for request_url in window_mp4s.get(key, ()):
                # Repeated indistinguishable responses can mix worker and network
                # bytes. Never replay such a sample against a guessed origin.
                remember_browser_mp4(url, frame if len(transports) == 1 else None, request_url, sampled=True)

    def player_body(source, url, activation, token=None, sample=None, request=None):
        response_url = http_url(url)
        url = resource_url(response_url)
        frame = source["frame"]
        if token is None:
            if media.discovery_finished or url in media.segments:
                return None
            token = next(sample_tokens)
            key = (frame, url, token)
            request_deadlines[key] = monotonic() + REQUEST_GRACE
            return token
        key = (frame, url, token)
        if request_deadlines.pop(key, None) is not None:
            kind = inspect_sample(media, url, sample)
            controls.mark_media(frame, url, kind, activation)
            if retain and kind == "MP4" and request:
                resource_type, method, requested, status, mime = request
                key = (frame, url, resource_type, method.upper(), resource_url(requested), status, mime)
                # Fetch/XHR preserve the entry fragment even when the wire URL omits it.
                replay_url = requested if resource_url(requested) == url else response_url
                window_mp4s.setdefault(key, set()).add(replay_url)
                match_window_sample(key)

    def worker_started(source, script, activation):
        owner = (source["frame"], tuple(activation) if activation else None)
        if script in worker_owners and worker_owners[script] != owner:
            owner = None  # Concurrent players can use the same worker script.
        worker_owners[script] = owner

    def mark_worker(script, url, kind):
        owner = worker_owners.get(script)
        if owner and owner[1]:
            frame, activation = owner
            controls.mark_media(frame, url, kind, activation)

    def worker_mp4(url, requested, script, original, resource_type, document):
        frame = None
        if requested:
            if script is not None:
                owner = worker_owners.get(script)
                frame = owner[0] if owner else None
            elif (original and original.method == "GET" and original.resource_type == resource_type
                  and original.service_worker is None):
                with suppress(browser_error):
                    if resource_url(original.frame.url) == resource_url(document):
                        frame = original.frame
        remember_browser_mp4(url, frame, requested or url, sampled=True)

    def typed_media(source, url, activation, mime):
        url = resource_url(url)
        if (url not in media.segments and not media.excludes(url)
                and not urlsplit(url).path.lower().endswith((".m4s", ".cmfv", ".cmfa"))):
            controls.mark_media(source["frame"], url, MEDIA_TYPES.get(mime), activation)

    async def probe(request):
        url = resource_url(request.url)
        headers = await request.all_headers()
        key = (url, headers.get("referer", ""))
        queue = native_samples.get(key)
        original = queue.popleft() if queue else None
        if not queue:
            native_samples.pop(key, None)
        sample = None
        if original is not None:
            sample = await original
            if sample:
                return sample
        async def fallback():
            async with probe_slots:
                if url not in media.segments:
                    return await probe_native_request(browser, request, observer, options)
        key = (request.frame, url, tuple(sorted((k, v) for k, v in headers.items() if k != "range")))
        if key not in native_probes:
            native_probes[key] = asyncio.create_task(fallback())
        try:
            return await native_probes[key] or sample
        except browser_error:
            return sample

    async def observe(response):
        nonlocal observation_error
        try:
            kind = await inspect_response(response, media, probe)
            if kind:
                if retain and kind == "MP4" and response.from_service_worker and response.request.method == "GET":
                    source = resource_url(response.url)
                    frame = response.request.frame
                    remember_browser_mp4(source, frame, response.request.url)
                capture_headers(response.request)
                controls.mark_media(response.request.frame, response.url, kind, None)
            return kind
        except browser_error:
            # Redirects, aborted requests and closed frames can have no body.
            pass
        except Exception as error:
            observation_error = str(error)
        finally:
            forget_request(response.request)

    def forget_request(request):
        request_deadlines.pop(request, None)

    def block_ad(url, aliases=()):
        nonlocal reported_blocked_request
        if not media.excludes(url):
            return False
        blocked_urls.update(aliases)
        blocked_urls.add(resource_url(url))
        if not reported_blocked_request:
            reported_blocked_request = True
            report("note", f"Blocked likely ad request: {urlsplit(url).path}")
        return True

    def on_request(request):
        plausible = request.resource_type in {"fetch", "xhr", "media"} or urlsplit(request.url).path.lower().endswith(".m3u8")
        if plausible and resource_url(request.url) not in media.nonmedia:
            request_deadlines[request] = monotonic() + REQUEST_GRACE

    def observe_once(response):
        request = response.request
        if request in observations:
            return observations[request]
        if (retain and response.ok and request.resource_type in {"fetch", "xhr"}
                and request.service_worker is None):
            entry = request
            while entry.redirected_from is not None:
                entry = entry.redirected_from
            mime = response.headers.get("content-type", "").partition(";")[0].strip().lower()
            key = (request.frame, resource_url(response.url), request.resource_type, entry.method.upper(),
                   resource_url(entry.url), response.status, mime)
            window_responses.setdefault(key, set()).add(request.method == "GET" and response.from_service_worker)
            match_window_sample(key)
        if request.resource_type == "document" and response.ok:
            document_policies[request.frame] = header_referrer_policy(response.headers.get("referrer-policy", ""))
        if request in request_deadlines or resource_url(response.url) in media.nonmedia:
            mime = response.headers.get("content-type", "").partition(";")[0].strip().lower()
            if mime in GENERIC_TYPES or mime in MEDIA_TYPES:
                request_deadlines[request] = monotonic() + REQUEST_GRACE
        if response.ok and request.method in {"GET", "POST"}:
            current = request
            while current is not None:
                media_requests[resource_url(current.url)] = current
                current = current.redirected_from
            mime = response.headers.get("content-type", "").partition(";")[0].strip().lower()
            if mime in MEDIA_TYPES or urlsplit(response.url).path.lower().endswith((".m3u8", ".mp4")):
                capture_headers(request)
        task = observations[request] = asyncio.create_task(observe(response))
        pending.add(task)
        task.add_done_callback(pending.discard)
        return task

    observer = Path(__file__).with_name("browser_observer.js").read_text(encoding="utf-8")
    options = {"sniffBytes": SNIFF_BYTES, "manifestBytes": MAX_MANIFEST_BYTES,
               "mediaTypes": sorted(GENERIC_TYPES | {mime for mime, kind in MEDIA_TYPES.items() if kind == "HLS"})}

    async def scan():
        nonlocal browser, page, context, rendered_html, stage
        playwright = await driver.enter_async_context(playwright_driver(playwright_api))
        stage = (f"launching {' or '.join(name for _, name in installed_browsers())}" if package_runtime.ROOT
                 else "launching Chromium")
        browser = await launch_browser(playwright.chromium, playwright_api, deadline)
        stage = "setting up browser observation"
        context = await browser.new_context()
        await context.expose_binding("__videoFetchBody", player_body)
        await context.expose_binding("__videoFetchWorker", worker_started)
        await context.expose_binding("__videoFetchTyped", typed_media)
        if ad_filter is not None:
            def failed_play_request(source, url, activation):
                play_failures.add((activation[0], activation[1], resource_url(url)))
            await context.expose_binding("__videoFetchFailed", failed_play_request)
        await context.add_init_script(script=f"({observer})({json.dumps(options)})")
        context.on("request", on_request)
        context.on("requestfailed", forget_request)
        def on_response(response):
            if not media.discovery_finished:
                observe_once(response)
        context.on("response", on_response)
        page = await context.new_page()
        blocker = block_ad if ad_filter is not None else None
        await observe_native(context, page, media, native_samples, pending, browser_error, native_targets)
        def frame_navigated(frame):
            if not media.discovery_finished and frame != page.main_frame:
                task = asyncio.create_task(observe_native(context, frame, media, native_samples, pending,
                                                          browser_error, native_targets))
                pending.add(task)
                task.add_done_callback(pending.discard)
        page.on("framenavigated", frame_navigated)
        await observe_workers(context, page, media, mark_worker, worker_mp4, observe_once, request_deadlines, pending,
                              browser_error, blocker)
        stage = "navigating to the video page"
        navigation = await page.goto(url, wait_until="commit", timeout=0)
        if navigation is not None:
            headers = await navigation.request.all_headers()
            playback.user_agent = headers.get("user-agent", playback.user_agent)
        stage = None
        report("note", "Waiting for a stream")
        # Let automatic playback issue its initial requests before activating Play.
        click_after = monotonic() + 1
        waiting_for_play = True
        settled_since = monotonic()
        last_candidates = []
        last_html = {}
        frame_policies = {}
        while True:
            documents_ready = True
            for frame in page.frames:
                try:
                    # document.baseURI also covers srcdoc/about:blank frames
                    # which inherit their parent's resolution base.
                    # readyState can be interactive while deferred player scripts
                    # are still loading. Keep scanning and activating Play meanwhile.
                    html, base, document_url, meta_policies, ready, generation, elements = await frame.evaluate("""() => {
                        const nodes = window[Symbol.for('video-fetch.declarations')] ||= {ids: new WeakMap(), next: 0};
                        const selector = 'video, source, a, link, iframe, embed, meta, script, [data-config], [data-setup]';
                        const elements = Array.from(document.querySelectorAll(selector))
                            .filter(node => !node.parentElement?.closest(selector))
                            .map(node => {
                                if (!nodes.ids.has(node)) nodes.ids.set(node, ++nodes.next);
                                return [nodes.ids.get(node), node.outerHTML];
                            });
                        return [document.documentElement.outerHTML, document.baseURI, document.URL,
                        Array.from(document.querySelectorAll('meta[name="referrer" i]'), m => m.content),
                        document.readyState === 'complete' ||
                            performance.getEntriesByType('navigation')[0]?.domContentLoadedEventEnd > 0,
                        performance.timeOrigin, elements];
                    }""")
                    documents_ready &= ready
                    if frame == page.main_frame and frame.url != "about:blank":
                        rendered_html = html
                    ancestor = frame
                    policy = document_policies.get(frame) or playback.referrer_policy
                    if document_url.startswith("about:") and frame.parent_frame:
                        policy = frame_policies.get(frame.parent_frame, playback.referrer_policy)
                    while document_url.startswith("about:") and ancestor.parent_frame:
                        ancestor = ancestor.parent_frame
                        document_url = ancestor.url
                    for value in meta_policies:
                        if meta := meta_referrer_policy(value):
                            policy = meta
                    frame_policies[frame] = policy
                    document = replace(playback, page=document_url, referrer_policy=policy)
                    for node, markup in elements:
                        key = (frame, generation, node)
                        snapshot = (markup, base, document_url, policy)
                        if snapshot != last_html.get(key):
                            last_html[key] = snapshot
                            declarations = discover(markup, frame.url, document_base=base, playback=document,
                                                    apply_meta_policy=False, ad_filter=ad_filter)
                            if declarations:
                                media.documents[key] = declarations
                            else:
                                media.documents.pop(key, None)
                except browser_error:
                    # A navigation can replace the document during this poll.
                    documents_ready = False
                    continue
                except (ValueError, AssertionError):
                    continue
            candidates = media.candidates()
            for member in media.confirmed.keys() | media.members:
                if member in media_requests:
                    capture_headers(media_requests[member])
            now = monotonic()
            if now >= click_after:
                clicked, waiting_for_play = await controls.activate(page, browser_error)
                if clicked:
                    report("note", "Waiting for a stream")
                    click_after = monotonic() + PLAY_RETRY
                    settled_since = monotonic()
            if candidates:
                if not documents_ready or candidates != last_candidates:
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

    playback = Playback()
    try:
        try:
            await asyncio.wait_for(scan(), timeout)
        except asyncio.TimeoutError:
            if stage:
                raise BrowserDiscoveryError(f"Timed out after {timeout:g} seconds while {stage}.") from None
            if not media.candidates():
                message = f"No HLS or MP4 source found within {timeout:g} seconds."
                if observation_error:
                    message += f" Could not inspect a response: {observation_error}"
                raise NoBrowserMedia(message) from None
        candidates = media.candidates()
        if not candidates:
            return candidates
        if ad_filter is not None:
            ad_filter.interrupted_play = any(
                control not in controls.settled_controls and player not in controls.settled_players
                and url in blocked_urls
                for control, player, url in play_failures
            )
        playback.page = page.url

        options = {option.url for item in candidates for option in (item, *item.alternatives)}
        for key in window_mp4s.keys() - window_responses.keys():
            _, url, _, method, *_ = key
            if method == "GET":
                remember_browser_mp4(url, None, url, sampled=True)
        variants = set().union(*media.variants.values())
        essential = media._redirected_urls(variants | options)
        relevant = media.confirmed.keys() | media.members | media.redirects.keys() | essential
        requests = {url: capture_headers(media_requests[url]) for url in relevant & media_requests.keys()}
        cookies = asyncio.create_task(context.cookies())
        pending.add(cookies)
        # Most requests have been captured during observation. Allow pending
        # roots/renditions to finish within the discovery budget; a stalled
        # segment or unrelated page request cannot hold those results.
        required = {cookies, *(requests[url] for url in essential & requests.keys())}
        titles = {browser_sources[url].title for url in options & browser_sources.keys()}
        await asyncio.wait(required | titles, timeout=max(0, min(REQUEST_GRACE, deadline - monotonic())))
        if any(not task.done() for task in required):
            await asyncio.wait(required, timeout=max(0, min(0.25, deadline + 0.25 - monotonic())))
        if cookies.done():
            with suppress(browser_error):
                playback.browser_cookies(cookies.result())
        else:
            report("note", "Chromium did not return playback cookies before the discovery deadline.")
        for url, task in requests.items():
            if task.done() and task.result() is not None:
                playback.remember(url, task.result())
            elif url in essential:
                report("note", f"Chromium could not capture playback headers for {url}. Reopen the page if access fails.")
        media.playback_context(playback)

        def with_context(item):
            context = item.playback
            if context is None:
                sources = media.request_sources.get(item.url, set())
                if len(sources) == 1:
                    document, policy = next(iter(sources))
                    context = replace(playback, page=document, referrer_policy=policy)
                else:
                    # An unassigned worker request has no proven frame policy.
                    # Replay exact observations without inventing a referrer.
                    context = replace(playback, page="", referrer_policy="no-referrer")
            browser_mp4 = browser_sources.get(item.url)
            label = display_label(browser_mp4.label) if browser_mp4 and not browser_mp4.ambiguous else ""
            return replace(item, playback=context or playback, browser_mp4=browser_mp4,
                           label=item.label or label,
                           alternatives=tuple(with_context(option) for option in item.alternatives))
        results = [with_context(item) for item in candidates]
        if options & browser_sources.keys():
            # Keep request filtering active while the chooser or yt-dlp owns
            # the session. Discovery has finished collecting its snapshots.
            media.discovery_finished = True
            context.remove_listener("request", on_request)
            retained = results
        return results
    finally:
        try:
            if page and page.url != "about:blank":
                with suppress(asyncio.TimeoutError, browser_error):
                    rendered_html = await asyncio.wait_for(page.content(), 1)
            if rendered_html is not None:
                save_rendered(rendered_html, rendered_path)
        finally:
            try:
                if retained:
                    await retain(retained)
            finally:
                player_tasks = {task for source in browser_sources.values() for task in (source.player, source.title)}
                for task in pending | set(header_tasks.values()) | player_tasks:
                    task.cancel()
                try:
                    if browser:
                        with suppress(asyncio.TimeoutError, browser_error):
                            await asyncio.wait_for(browser.close(), 1)
                finally:
                    await driver.aclose()


def save_rendered(html, path):
    # JavaScript strings may contain lone UTF-16 surrogates.
    data = re.sub(r"[\ud800-\udfff]", "\ufffd", html).encode("utf-8")
    temporary = path.with_name(path.name + ".tmp")
    try:
        temporary.write_bytes(data)
        temporary.replace(path)
    except OSError as error:
        report("note", f"Could not save {path.name}: {error}")
    else:
        report("rendered", f"Rendered HTML: {path}", path=str(path))
    finally:
        with suppress(OSError):
            temporary.unlink(missing_ok=True)


def discover_browser(url: str, rendered_path: Path, timeout=DISCOVERY_TIMEOUT, *, ad_filter=None) -> list[Candidate]:
    try:
        import playwright.async_api as playwright_api
    except ImportError as error:
        raise BrowserDiscoveryError(
            f'Install Playwright with "{sys.executable}" -m pip install playwright\n'
            f'Then run "{sys.executable}" -m playwright install chromium --only-shell',
            failure="dependency-missing",
        ) from error
    try:
        return discover_in_session(lambda retain: browser_session(
            url, rendered_path, timeout, playwright_api, ad_filter=ad_filter, retain=retain))
    except BrowserDiscoveryError:
        raise
    except Exception as error:
        # Driver startup/transport failures can also be plain Python exceptions.
        message = str(error).strip().splitlines()
        raise BrowserDiscoveryError(message[0] if message else "Chromium closed without an error message.") from error
