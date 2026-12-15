"""Group media sources and run the installed yt-dlp downloader."""

from contextlib import ExitStack, contextmanager, suppress
import codecs
from collections import deque
from dataclasses import replace
from functools import lru_cache
from http.client import HTTPException
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO
import json
import os
from pathlib import Path
from queue import Empty, SimpleQueue
import re
from secrets import token_urlsafe
import shutil
import signal
import subprocess
import sys
from tempfile import SpooledTemporaryFile, TemporaryDirectory
from threading import Lock, Thread
from time import monotonic
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import HTTPCookieProcessor, HTTPRedirectHandler
import zlib

from browser_discovery import HLS_ATTRIBUTE, ObservedMedia, PlaylistVariables, is_audio_rendition
from http_transport import build_opener
from hls_body import BLOCK, MAX_MANIFEST_BYTES, manifest_body
from playback import Playback, header_referrer_policy, origin, referrer_for
import package_runtime
from process_output import output_lines
from progress_events import report
from site_pages import POST_EXTRACTORS, PostEntry, post_id, post_site
from video_fetch import (GENERIC_TYPES, HTML_TYPES, MEDIA_TYPES, REQUEST_TIMEOUT, RETRIEVAL_TIMEOUT, SNIFF_BYTES,
                         display_label, resolve_url, resource_url, sniff_media)


PLAYLIST_ATTRIBUTES = {"#EXT-X-MEDIA", "#EXT-X-I-FRAME-STREAM-INF", "#EXT-X-IMAGE-STREAM-INF", "#EXT-X-RENDITION-REPORT"}
MIME_HLS = "application/vnd.apple.mpegurl"
MIME_DASH = "application/dash+xml"


class DownloadError(Exception):
    def __init__(self, *args, failure="download-failed"):
        super().__init__(*args)
        self.failure = failure


class FilteredAdRedirect(Exception):
    pass


class ScopedRedirects(HTTPRedirectHandler):
    def __init__(self, playback, root, inherited, ad_filter=None):
        self.playback = playback
        self.root = root
        self.inherited = inherited
        self.ad_filter = ad_filter

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        target = resolve_url(req.full_url, newurl)
        if target is None:
            return None
        # Keep Range for byte-range playlists and downloads. Recalculate all
        # playback headers and cookies against the destination of each hop.
        keep = {name: value for name, value in req.header_items() if name.lower() == "range"}
        target = resource_url(target)
        if self.ad_filter is not None and self.ad_filter(target):
            fp.close()
            raise FilteredAdRedirect
        redirected = self.playback.request(self.root, target, method=req.get_method(), headers=keep,
                                           inherited=self.inherited)
        policy = header_referrer_policy(",".join(headers.get_all("Referrer-Policy", [])))
        policy = policy or getattr(req, "referrer_policy", self.playback.referrer_policy)
        redirected.referrer_policy = policy
        # Fetch applies the new policy to the referrer already sent on this
        # chain. A later redirect cannot recover a discarded path or query.
        referrer = referrer_for(req.get_header("Referer", ""), target, policy)
        if target in self.playback.observed:
            exact = redirected.get_header("Referer", "")
            if exact != referrer:
                # Respect an observed omission or origin-only header as well
                # as the reduction already imposed on this redirect chain.
                limited = referrer_for(referrer, target, "origin")
                referrer = limited if limited and origin(exact) == origin(referrer) else ""
        redirected.remove_header("Referer")
        if referrer:
            redirected.add_header("Referer", referrer)
        return redirected


def open_media(playback, root, url, *, method="GET", headers=None, inherited=None, ad_filter=None):
    opener = build_opener(ScopedRedirects(playback, root, inherited, ad_filter), HTTPCookieProcessor(playback.cookies))
    request = playback.request(root, url, method=method, headers=headers, inherited=inherited)
    return opener.open(request, timeout=REQUEST_TIMEOUT)


def group_static_candidates(candidates, playback, *, ad_filter=None):
    scopes = {}

    def scoped(candidate):
        context = candidate.playback or playback
        # A linked child can be probed with a different referrer or cookie
        # scope than its master. Only reuse captures made with matching context.
        key = context.scope()
        if key not in scopes:
            scopes[key] = replace(context, manifests=context.manifests.copy(),
                                  manifest_cookies=context.manifest_cookies.copy())
        return replace(candidate, playback=scopes[key])

    candidates = [scoped(candidate) for candidate in candidates]
    playlists = {candidate.url: candidate.playback for candidate in candidates if candidate.kind == "HLS"}
    media = ObservedMedia(ad_filter)
    for candidate in candidates:
        media.add(candidate)
    if not playlists or len(candidates) < 2:
        return media.candidates()

    def inspect(url, session):
        try:
            with open_media(session, url, url, ad_filter=ad_filter) as response:
                mime = response.headers.get_content_type()
                if mime in HTML_TYPES or MEDIA_TYPES.get(mime) == "MP4":
                    return None
                with manifest_body(response) as playlist:
                    body = playlist.read()
                if sniff_media(body[:SNIFF_BYTES], "") == "HLS":
                    return resource_url(response.url), body, session.cookies.hops
        except HTTPError as error:
            error.close()
        except (DownloadError, HTTPException, OSError, ValueError, zlib.error):
            pass
        return None

    report("note", "Checking HLS playlist links...")
    results = SimpleQueue()
    remaining = deque(playlists)
    parents = {}
    captured = {}
    active = 0
    deadline = monotonic() + RETRIEVAL_TIMEOUT

    def probe(url, session):
        try:
            result = inspect(url, session)
        except FilteredAdRedirect as error:
            result = error
        results.put((url, result, session))

    while (remaining or active) and monotonic() < deadline:
        if remaining and active < 8:
            url = remaining.popleft()
            context = playlists[url]
            parent = parents.get((id(context), url), context)
            Thread(target=probe, args=(url, parent.snapshot(probe=True)), daemon=True).start()
            active += 1
        wait = max(0, deadline - monotonic())
        if remaining and active < 8:
            # Give earlier declarations a chance to identify children before
            # consuming their GETs. Slow sources cannot starve later titles.
            wait = min(wait, 0.5)
        try:
            url, result, session = results.get(timeout=wait)
        except Empty:
            continue
        active -= 1
        if isinstance(result, FilteredAdRedirect):
            ad_filter.reject_root(url, playlists[url])
            media.failed.add(url)
        elif result:
            captured[url] = result
            final, body, _ = result
            family = ObservedMedia()
            family.manifest(final, body)
            for member in family.members:
                parents.setdefault((id(playlists[url]), member), session)
    for url, context in playlists.items():
        if url not in captured:
            continue
        final, body, hops = captured[url]
        context.manifests[url] = final, body
        context.manifest_cookies[url] = url, hops
        if final != url:
            media.redirect(url, final)
            # Bind the same captured body and effects at a redirected root. A
            # direct probe of the final URL has its own exact capture.
            context.manifests.setdefault(final, (final, body))
            context.manifest_cookies.setdefault(final, (url, hops))
        media.manifest(final, body)
    for context in scopes.values():
        media.rendition_context(context)
    return media.candidates()


class MediaRelay(ThreadingHTTPServer):
    """Give yt-dlp local URLs for the selected source and its playlist members."""

    def __init__(self, candidate):
        super().__init__(("127.0.0.1", 0), RelayHandler)
        self.browser_mp4 = candidate.browser_mp4
        self.root = candidate.url
        # A DASH master read from a page in this run. Its media URLs are absolute and signed,
        # so yt-dlp requests them from their CDN directly.
        self.dash = candidate.manifest if candidate.kind == "DASH" else None
        self.ad_filter = candidate.ad_filter
        self.root_blocked = False
        self.playback = (candidate.playback or Playback()).snapshot()
        self.manifests = self.playback.manifests.copy()
        self.probes = self.playback.manifest_cookies.copy()
        self.replayed_probes = set()
        self.prefix = "/" + token_urlsafe(24)
        self.paths = {}
        self.resources = {}
        self.lock = Lock()
        kind = "HLS" if candidate.kind.startswith("HLS") else candidate.kind
        self.source = self.register(self.root, kind)
        if self.browser_mp4:
            report("stage", "Reading the selected MP4 in the player's browser session", stage="Browser download")

    @contextmanager
    def open_source(self, url, kind, method, headers, inherited, root_filter):
        if self.browser_mp4 and url == self.root and kind == "MP4":
            with self.browser_mp4.open((headers or {}).get("Range", "bytes=0-")) as response:
                yield response, "video/mp4"
        else:
            with open_media(self.playback, self.root, url, method=method, headers=headers,
                            inherited=inherited, ad_filter=root_filter) as response:
                mime = response.headers.get_content_type() if "Content-Type" in response.headers else ""
                if kind == "MP4" and mime not in GENERIC_TYPES and mime not in MEDIA_TYPES:
                    raise DownloadError("The source did not return a media response.")
                yield response, mime

    def cached_playlist(self, url):
        with self.lock:
            cached = self.manifests.get(url)
            effects = self.probes.get(url)
            if cached and effects and effects[0] not in self.replayed_probes:
                probe, hops = effects
                if not self.playback.replay_probe(hops):
                    del self.manifests[url]
                    del self.probes[url]
                    return None
                self.replayed_probes.add(probe)
            return cached

    def register(self, url, kind=None, variables=None, inherited=None):
        suffix = {"HLS": ".m3u8", "MP4": ".mp4", "DASH": ".mpd"}.get(kind)
        if suffix is None:
            extension = re.search(r"\.[a-zA-Z0-9]{1,8}$", urlsplit(url).path)
            suffix = extension[0] if extension else ""
        scope_key = (inherited[0], tuple(sorted(inherited[1].items()))) if inherited else None
        key = (url, kind, tuple(sorted((variables or {}).items())), scope_key)
        with self.lock:
            path = self.paths.get(key)
            if path is None:
                path = f"{self.prefix}/{len(self.paths)}{suffix}"
                self.paths[key] = path
                self.resources[path] = (url, kind, variables, inherited)
        return f"http://127.0.0.1:{self.server_port}{path}"

    def playlist(self, final, body, parent, output, inherited=None):
        if sniff_media(body.read(SNIFF_BYTES), "") != "HLS":
            raise DownloadError("The response did not contain an HLS playlist.")
        body.seek(0)
        variables = PlaylistVariables(final, parent or {})
        variant_follows = False
        site = origin(final)
        context = self.playback.request_context(self.root, final, inherited)

        def member(value, kind, *, variant=False):
            url = resolve_url(final, value) if value else None
            if not url:
                raise DownloadError("The HLS playlist contains an unsupported or undefined media URL.")
            destination = origin(url)
            scope = (site, context) if site == destination else None
            if variant:
                sibling = self.playback.rendition_headers.get((final, destination))
                if sibling is not None:
                    scope = (destination, {**context, **sibling} if destination == site else sibling)
            return self.register(resource_url(url), kind, variables.values.copy() if kind == "HLS" else None, scope)

        def attribute(match):
            # Hexadecimal attributes (for example IV) may also use variables.
            quoted = match[2] is not None
            value = variables.expand(match[2] if quoted else match[0])
            if value is None:
                raise DownloadError("The HLS playlist contains an undefined attribute variable.")
            if not quoted:
                return value
            if match[1] == "URI":
                value = member(value, "HLS" if tag in PLAYLIST_ATTRIBUTES else None,
                               variant=is_audio_rendition(tag, attributes))
            prefix, _, _ = match[0].partition('"')
            return f'{prefix}"{value}"'

        for line in codecs.getreader("utf-8-sig")(body):
            # Bound each expansion while allowing every line of a selected VOD
            # to reuse its signed URL variables.
            variables.remaining = MAX_MANIFEST_BYTES
            content = line.rstrip("\r\n")
            ending = line[len(content):]
            line = content.strip()
            if line.startswith("#EXT-X-DEFINE:"):
                attributes = line.partition(":")[2]
                quoted = {match[1]: match[2] for match in HLS_ATTRIBUTE.finditer(attributes) if match[2] is not None}
                if not variables.define(quoted):
                    raise DownloadError("The HLS playlist contains an invalid variable definition.")
                continue
            if line and not line.startswith("#"):
                line = member(variables.expand(line), "HLS" if variant_follows else None, variant=variant_follows)
                variant_follows = False
            elif line.startswith("#EXT-X-") and ":" in line:
                tag, _, attributes = line.partition(":")
                if tag == "#EXT-X-STREAM-INF":
                    variant_follows = True
                line = tag + ":" + HLS_ATTRIBUTE.sub(attribute, attributes)
            output.write((line + ending).encode("utf-8"))


class RelayHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def do_HEAD(self):
        self.serve_media()

    def do_GET(self):
        self.serve_media()

    def serve_media(self):
        resource = self.server.resources.get(self.path)
        if resource is None:
            self.send_error(404)
            return
        url, kind, variables, inherited = resource
        if kind == "DASH":
            self.send_manifest(url)
            return
        headers = {"Range": self.headers["Range"]} if "Range" in self.headers and kind != "HLS" else None
        responded = False
        self.close_connection = True
        try:
            root_filter = self.server.ad_filter if url == self.server.root else None
            if root_filter and self.server.root_blocked:
                raise FilteredAdRedirect
            cached = self.server.cached_playlist(url) if kind == "HLS" else None
            if cached is not None:
                final, body = cached
                with BytesIO(body) as playlist:
                    self.send_playlist(final, playlist, variables, inherited)
                return
            with self.server.open_source(url, kind, self.command, headers, inherited, root_filter) as (response, mime):
                is_playlist = kind == "HLS" or MEDIA_TYPES.get(mime) == "HLS"
                if is_playlist and self.command == "GET":
                    with manifest_body(response, limit=None) as playlist:
                        self.send_playlist(resource_url(response.url), playlist, variables, inherited, store_as=url)
                    return
                self.send_response(response.status)
                self.send_header("Content-Type", MIME_HLS if is_playlist else "video/mp4" if kind == "MP4" else mime)
                chunked = response.headers.get("Content-Length") is None or response.chunked
                if not is_playlist:
                    if chunked:
                        self.send_header("Transfer-Encoding", "chunked")
                    else:
                        self.send_header("Content-Length", response.headers["Content-Length"])
                    for name in ("Content-Range", "Accept-Ranges", "Content-Encoding"):
                        if value := response.headers.get(name):
                            self.send_header(name, value)
                self.send_header("Connection", "close")
                self.end_headers()
                responded = True
                if self.command == "GET":
                    if chunked:
                        while block := response.read(BLOCK):
                            self.wfile.write(f"{len(block):x}\r\n".encode() + block + b"\r\n")
                        self.wfile.write(b"0\r\n\r\n")
                    else:
                        shutil.copyfileobj(response, self.wfile, length=BLOCK)
        except FilteredAdRedirect:
            self.server.root_blocked = True
            root_filter.reject_root(url, self.server.playback)
            self.send_error(403, "Filtered likely ad redirect")
        except HTTPError as error:
            error.close()
            if not responded:
                self.send_error(error.code if error.code >= 400 else 502)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass
        except (DownloadError, HTTPException, OSError, ValueError, zlib.error) as error:
            if not responded:
                self.send_error(502, explain=str(error))

    def send_manifest(self, url):
        body = self.server.dash
        if url != self.server.root or body is None:
            self.send_error(404)
            return
        self.close_connection = True
        self.send_response(200)
        self.send_header("Content-Type", MIME_DASH)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Connection", "close")
        self.end_headers()
        if self.command == "GET":
            try:
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                pass

    def send_playlist(self, final, body, variables, inherited, store_as=None):
        capture = None
        if store_as is not None:
            # yt-dlp may inspect a master more than once. A sole static
            # source reaches the relay without a prior discovery capture.
            if body.seek(0, 2) <= MAX_MANIFEST_BYTES:
                body.seek(0)
                capture = body.read()
            body.seek(0)
        with SpooledTemporaryFile(max_size=MAX_MANIFEST_BYTES) as output:
            self.server.playlist(final, body, variables, output, inherited)
            if capture is not None:
                self.server.manifests[store_as] = final, capture
            self.send_response(200)
            self.send_header("Content-Type", MIME_HLS)
            self.send_header("Content-Length", str(output.tell()))
            self.send_header("Connection", "close")
            self.end_headers()
            if self.command == "GET":
                output.seek(0)
                shutil.copyfileobj(output, self.wfile, length=BLOCK)

    def log_message(self, format, *args):
        pass


@contextmanager
def relayed(candidate):
    with MediaRelay(candidate) as relay:
        thread = Thread(target=relay.serve_forever, kwargs={"poll_interval": 0.1}, daemon=True)
        thread.start()
        try:
            yield relay.source
        finally:
            relay.shutdown()
            thread.join()


def downloader_line(line):
    fields = line.rstrip("\r\n").split("\t")
    if len(fields) == 3 and fields[0] == "transfer":
        info, progress = map(json.loads, fields[1:])
        if info.get("vcodec") == "none":
            label = "Audio transfer"
        elif info.get("acodec") == "none":
            label = "Video transfer"
        elif info.get("vcodec") and info.get("acodec"):
            label = "Video and audio transfer"
        else:
            label = "Media transfer"
        received = progress.get("downloaded_bytes", 0)
        exact = progress.get("total_bytes")
        total = exact or progress.get("total_bytes_estimate")
        percent = min(100, 100 * received / total) if total else None
        if percent is None:
            parts = [f"{received:,} bytes received"]
        else:
            parts = [f"{'' if exact else '≈'}{percent:.1f}%"]
        if speed := progress.get("speed"):
            parts.append(f"{speed / 1024:,.1f} KiB/s")
        if (eta := progress.get("eta")) is not None:
            minutes, seconds = divmod(int(eta), 60)
            parts.append(f"ETA {minutes}:{seconds:02}")
        if format_id := info.get("format_id"):
            label += f" ({format_id})"
        report("transfer", f"{label} — {' · '.join(parts)}", stage=label, percent=percent,
               finished=progress.get("status") == "finished")
    elif len(fields) == 2 and fields[0] == "postprocess":
        progress = json.loads(fields[1])
        if progress.get("postprocessor") == "Merger" and progress.get("status") == "started":
            report("stage", "Merging video and audio", stage="Merging video and audio")
    elif line.strip():
        report("note", line.rstrip())


# Video Fetch gives yt-dlp's generic extractor a DASH master on the relay on purpose, so for that
# download this warning only describes the intended path.
GENERIC_FALLBACK = "WARNING: [generic] Falling back on generic information extractor"


def run_downloader(args, *, site=None, generic_expected=False):
    flags = subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0
    with subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          creationflags=flags) as process:
        try:
            access_denied = False
            for line in output_lines(process, errors="replace"):
                if site and line.startswith("ERROR:") and any(marker in line.lower() for marker in (
                        "only works when logged-in", "account authentication is required", "login required",
                        "login is required", "you need to log in", "only available for registered users",
                        "redirected to the login page")):
                    access_denied = True
                if generic_expected and line.rstrip() == GENERIC_FALLBACK:
                    continue
                try:
                    downloader_line(line)
                except (ValueError, TypeError, AttributeError, OverflowError):
                    report("note", "yt-dlp sent an unreadable progress update.")
            if process.returncode and access_denied:
                raise DownloadError(f"{site} denied signed-out access to this video on this connection.")
            return process.returncode
        except KeyboardInterrupt:
            if process.poll() is None:
                try:
                    process.send_signal(signal.CTRL_BREAK_EVENT if flags else signal.SIGINT)
                    process.wait(timeout=2)
                except (OSError, subprocess.TimeoutExpired):
                    process.kill()
            raise


ON_DEMAND = "!is_live & live_status!=?is_live & live_status!=?is_upcoming"


def post_extractor_options(site, url):
    # Twitter's /video/N indexes the original attachments (including photos).
    # Its extractor handles that explicit selection before building a playlist.
    selected = site == "X" and re.search(r"/video/\d+/?$", urlsplit(url).path)
    return ["--use-extractors", POST_EXTRACTORS[site],
            "--no-playlist" if selected else "--yes-playlist"]


# Native post video IDs use ASCII numbers, letters, hyphens and underscores. An Internet Archive
# item with a single video is named by its identifier, such as gov.archives.arc.12171, and a file
# of an item with several is named item/path within the item, which can hold any printable text.
POST_ENTRY_ID = re.compile(r"[A-Za-z0-9_-]{1,256}")
ARCHIVE_ENTRY_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,99}(?:/[^\x00-\x1f\x7f]{1,512})?")
VK_VIDEO_ID = re.compile(r"-?\d+_\d+")


def entry_id_allowed(site, media_id):
    return bool(POST_ENTRY_ID.fullmatch(media_id)
                or site == "Internet Archive" and ARCHIVE_ENTRY_ID.fullmatch(media_id))


def discover_post_entries(candidate, site):
    executable = package_runtime.tool("yt-dlp")
    if not executable:
        raise DownloadError("Install yt-dlp and make sure it is on PATH.", failure="dependency-missing")
    # Only request the fields needed by the chooser. The actual download
    # extracts fresh formats from this post, including expiring CDN URLs.
    with TemporaryDirectory(prefix="video-fetch-") as work:
        entries = Path(work) / "entries.jsonl"
        args = [executable, "--ignore-config", "--no-update", "--no-plugin-dirs", *package_runtime.js_options(), "--quiet", "--no-colors",
                "--encoding", "utf-8", "--socket-timeout", str(REQUEST_TIMEOUT), "--compat-options", "no-certifi",
                "--simulate", "--no-check-formats", "--match-filter", ON_DEMAND, *post_extractor_options(site, candidate.url),
                "--print-to-file", "video:%(.{id,title,playlist_index,playlist_webpage_url})j", str(entries),
                "--", candidate.url]
        if status := run_downloader(args, site=site):
            raise DownloadError(f"yt-dlp exited with status {status} while listing this post's videos.")
        candidates = []
        if entries.exists():
            with entries.open(encoding="utf-8") as rows:
                for line in rows:
                    row = json.loads(line)
                    media_id = row.get("id")
                    index = row.get("playlist_index")
                    if index is not None:
                        parent = row.get("playlist_webpage_url")
                        if (not isinstance(parent, str) or post_site(parent) != site
                                or post_id(site, parent) != post_id(site, candidate.url)):
                            continue
                    # Only these identifiers can become part of a downloader filter, escaped as a pattern.
                    if (not isinstance(media_id, str) or not entry_id_allowed(site, media_id)
                            or (index is not None and (type(index) is not int or index < 1))):
                        raise DownloadError(f"The {site} extractor returned an invalid video identifier.")
                    label = display_label(row.get("title") or candidate.label)
                    if index is not None:
                        label = f"Video {index} — {label}"
                    candidates.append(replace(candidate, label=label, post_entry=PostEntry(media_id, index)))
        if not candidates:
            raise DownloadError(f"The {site} extractor found no on-demand videos on this post.", failure="no-media")
        if len(candidates) > 1 and any(c.post_entry.index is None for c in candidates):
            raise DownloadError(f"The {site} extractor returned several videos without attachment positions.")
        if site == "VK":
            # A wall post lists its videos in no fixed order, so a position could name another video
            # when the post is read again. Download the chosen video from its own page instead.
            candidates = [replace(c, url=f"https://vk.com/video{c.post_entry.id}", post_entry=PostEntry(c.post_entry.id, None))
                          if c.post_entry.index is not None and VK_VIDEO_ID.fullmatch(c.post_entry.id) else c
                          for c in candidates]
        return candidates


@lru_cache
def hls_probe_options(ffprobe):
    help_text = subprocess.run([ffprobe, "-hide_banner", "-h", "demuxer=hls"], stdin=subprocess.DEVNULL,
                               capture_output=True).stdout
    options = ["-f", "hls", "-allowed_extensions", "ALL"]
    # Newer HLS demuxers check both the suffix and its match with the actual
    # format. The relay already restricts requests to registered HTTP URLs.
    for option, value in (("-allowed_segment_extensions", "ALL"), ("-extension_picky", "0")):
        if option.encode() in help_text.split():
            options.extend((option, value))
    return options


def stream_metadata(ffprobe, url, kind):
    demuxer = ["-f", "mov"] if kind == "MP4" else hls_probe_options(ffprobe)
    probe = subprocess.run([ffprobe, "-v", "error", "-rw_timeout", str(REQUEST_TIMEOUT * 1_000_000),
                            "-protocol_whitelist", "http,tcp,crypto", *demuxer, "-show_streams", "-show_format",
                            "-of", "json", url], stdin=subprocess.DEVNULL, capture_output=True)
    if probe.returncode:
        return {}
    info = json.loads(probe.stdout)
    video = next((s for s in info["streams"] if s["codec_type"] == "video"
                  and not s.get("disposition", {}).get("attached_pic")), None)
    if video is None:
        return {}
    audio = next((s for s in info["streams"] if s["codec_type"] == "audio"), {})
    metadata = {"width": video.get("width"), "height": video.get("height"), "vcodec": video.get("codec_name"),
                "acodec": audio.get("codec_name", "none"), "audio_channels": audio.get("channels")}
    if kind == "MP4":
        if rate := info["format"].get("bit_rate"):
            metadata["tbr"] = int(rate) / 1000
    else:
        # For HLS, format.bit_rate can measure the playlist text alone.
        rates = [stream.get("bit_rate") for stream in (video, audio) if stream]
        if all(rate and str(rate).isdecimal() and int(rate) > 0 for rate in rates):
            metadata["tbr"] = sum(map(int, rates)) / 1000
    fps = video.get("avg_frame_rate", "").split("/")
    if len(fps) == 2 and int(fps[1]):
        metadata["fps"] = int(fps[0]) / int(fps[1])
    return metadata


def player_formats(candidate, stack, executable, ffprobe):
    formats = []
    for number, option in enumerate((candidate, *candidate.alternatives), 1):
        option = replace(option, playback=option.playback or candidate.playback)
        url = stack.enter_context(relayed(option))
        if option.kind.startswith("HLS"):
            probe = subprocess.run([executable, "--ignore-config", "--no-update", "--no-plugin-dirs", *package_runtime.js_options(), "--no-playlist",
                                    "--proxy", "", "--socket-timeout", str(REQUEST_TIMEOUT), "-J", "--", url],
                                   stdin=subprocess.DEVNULL, capture_output=True)
            if not probe.returncode:
                for item in json.loads(probe.stdout)["formats"]:
                    if not item.get("height") and item.get("vcodec") != "none":
                        metadata = stream_metadata(ffprobe, item["url"], "HLS")
                        item.update({k: v for k, v in metadata.items() if item.get(k) is None})
                    formats.append({**item, "format_id": f"{number}-{item['format_id']}"})
        else:
            # HTML source alternatives need not declare their dimensions.
            # Read container metadata through the same scoped relay as playback.
            if metadata := stream_metadata(ffprobe, url, "MP4"):
                formats.append({"url": url, "ext": "mp4", "format_id": f"{number}-mp4", **metadata})
    if not formats:
        raise DownloadError("None of the selected player's sources offered a playable format.")
    return {"id": "video", "title": candidate.label or "Video", "extractor": "Video Fetch", "formats": formats}


def download(candidate, folder):
    """Download the candidate into folder as video.<ext> and verify it.

    Return the selected format identifiers, the file's path and the title
    yt-dlp reported for it ("" if none).
    """
    name = "yt-dlp.exe" if os.name == "nt" else "yt-dlp"
    executable = package_runtime.tool(name)
    if not executable:
        raise DownloadError(f"Install {name} and make it available on PATH, then open Video Fetch again.", failure="dependency-missing")
    ffmpeg = package_runtime.tool("ffmpeg")
    ffprobe = package_runtime.tool("ffprobe")
    if not ffmpeg or not ffprobe:
        raise DownloadError("Install FFmpeg and make ffmpeg and ffprobe available on PATH, then open Video Fetch again.", failure="dependency-missing")

    # On Windows and macOS even direct downloads use the relay so every redirect
    # uses the same native certificate verifier as the initial page request.
    playback = candidate.playback
    path = urlsplit(candidate.url).path.lower()
    suffix = ".m3u8" if candidate.kind.startswith("HLS") else ".mp4"
    direct = (os.name != "nt" and sys.platform != "darwin" and candidate.browser_mp4 is None
              and candidate.ad_filter is None and not candidate.alternatives
              and suffix == ".mp4" and path.endswith(suffix)
              and (playback is None or not (playback.page or playback.observed or playback.cookies)))
    with TemporaryDirectory(prefix="video-fetch-") as work, ExitStack() as stack:
        result_path = Path(work) / "result.jsonl"
        js = package_runtime.js_options(require_node=candidate.kind == "YouTube")
        args = [executable, "--ignore-config", "--no-update", "--no-plugin-dirs", *js, "--abort-on-error",
                "--abort-on-unavailable-fragments", "--no-simulate", "--quiet", "--progress", "--newline",
                "--progress-template", "download:transfer\t%(info.{format_id,vcodec,acodec})j\t"
                "%(progress.{downloaded_bytes,total_bytes,total_bytes_estimate,speed,eta,status})j",
                "--progress-template", "postprocess:postprocess\t%(progress.{postprocessor,status})j",
                "--progress-delta", "0.5", "--no-colors", "--encoding", "utf-8", "--ffmpeg-location", ffmpeg,
                "--socket-timeout", str(REQUEST_TIMEOUT), "--retries", "2", "--fragment-retries", "2",
                "--no-hls-use-mpegts", "-f", "bv*+ba/b", "-P", str(folder), "-o", "video.%(ext)s",
                "--print-to-file", "after_move:%(.{format_id,filepath,title})j", str(result_path)]
        if candidate.post_entry is None:
            args.append("--no-playlist")
        if candidate.kind in {"Site video", "YouTube"}:
            # A post may contain recommendations and individual byte ranges.
            # Let the site's extractor identify complete formats for this title.
            match_filter = "live_status!=is_live & live_status!=is_upcoming"
            if candidate.kind == "Site video":
                # Most post extractors omit live_status for recorded media.
                match_filter = ON_DEMAND
                if entry := candidate.post_entry:
                    args.extend(post_extractor_options(post_site(candidate.url), candidate.url))
                    if entry.index is not None:
                        args.extend(["--playlist-items", str(entry.index)])
                    else:
                        match_filter += " & !playlist_index"
                    # Refuse a replacement title if the post changes between
                    # discovery and transfer, even when its position is reused.
                    match_filter += f" & id~='^{re.escape(entry.id)}$'"
                else:
                    match_filter += " & !playlist_index"
                    args.extend(["--playlist-end", "1"])
                args.extend(["--retry-sleep", "http:exp=1:8", "--retry-sleep", "fragment:exp=1:8"])
                if post_site(candidate.url) == "Bilibili":
                    # The DASH CDNs serve byte-range requests for the separate tracks.
                    args.extend(["--check-formats", "--http-chunk-size", "8M"])
                if playback and (referer := referrer_for(playback.page, candidate.url, playback.referrer_policy)):
                    args.extend(["--referer", referer])
            args.extend(["--compat-options", "no-certifi", "--match-filter", match_filter, "--", candidate.url])
        elif direct:
            args.extend(["--user-agent", (playback or Playback()).user_agent, "--", candidate.url])
        else:
            args.extend(["--proxy", ""])
            if candidate.kind == "DASH":
                # The relay serves only the master. Verify its CDN with the system's trust store.
                args.extend(["--compat-options", "no-certifi"])
            if candidate.alternatives:
                info = player_formats(candidate, stack, executable, ffprobe)
                info_path = Path(work) / "player.json"
                info_path.write_text(json.dumps(info), encoding="utf-8")
                args.extend(["--load-info-json", str(info_path)])
            else:
                args.extend(["--", stack.enter_context(relayed(candidate))])
        if candidate.kind == "Site video":
            status = run_downloader(args, site=post_site(candidate.url))
        else:
            status = run_downloader(args, generic_expected=candidate.kind == "DASH")
        if status:
            message = f"yt-dlp exited with status {status}."
            if candidate.kind == "YouTube" and package_runtime.MAC_APP:
                message += (" Check the extractor message above and check "
                            f"{package_runtime.MAC_DOWNLOAD_PAGE} for a newer Video Fetch.")
            elif candidate.kind == "YouTube" and package_runtime.ROOT:
                message += " Check the extractor message above and check the Microsoft Store for Video Fetch updates."
            elif candidate.kind == "YouTube":
                message += " Check the yt-dlp message above and make sure yt-dlp and Deno are up to date."
            elif candidate.kind == "Site video":
                message += f" See the {post_site(candidate.url)} extractor message above."
            raise DownloadError(message)
        if candidate.kind == "Site video" and not result_path.is_file():
            raise DownloadError("The site extractor returned no single on-demand video for this post.", failure="no-media")
        try:
            metadata = json.loads(result_path.read_text(encoding="utf-8"))
            formats = metadata["format_id"]
            video = Path(metadata["filepath"]).resolve(strict=True)
            if not isinstance(formats, str) or not formats or video.parent != folder.resolve() or not video.is_file():
                raise ValueError
            title = metadata.get("title")
            title = title if isinstance(title, str) else ""
        except (KeyError, TypeError, ValueError, OSError, AttributeError) as error:
            raise DownloadError("yt-dlp did not report a completed video in the download folder.") from error
    report("stage", "Verifying the saved video with FFmpeg", stage="FFmpeg verification")
    probe = subprocess.run([ffmpeg, "-nostdin", "-v", "error", "-xerror", "-abort_on", "empty_output",
                            "-protocol_whitelist", "file", "-i", str(video), "-map", "0:V:0",
                            "-frames:v", "1", "-f", "null", "-"],
                           stdin=subprocess.DEVNULL, capture_output=True)
    if probe.returncode:
        raise DownloadError("FFmpeg could not decode a video frame in the downloaded file.")
    return formats, video, title
