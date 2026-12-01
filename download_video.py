"""Group media sources and run the installed yt-dlp downloader."""

from contextlib import contextmanager, nullcontext
from dataclasses import replace
from http.client import HTTPException
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
from queue import Empty, SimpleQueue
import re
from secrets import token_urlsafe
import shutil
import signal
import subprocess
from tempfile import TemporaryDirectory
from threading import Lock, Thread
from time import monotonic
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import HTTPCookieProcessor, HTTPRedirectHandler, build_opener
import zlib

from browser_discovery import HLS_ATTRIBUTE, MAX_MANIFEST_BYTES, ObservedMedia, PlaylistVariables
from playback import Playback
from video_fetch import (GENERIC_TYPES, HTML_TYPES, MEDIA_TYPES, REQUEST_TIMEOUT, RETRIEVAL_TIMEOUT, SNIFF_BYTES,
                         resolve_url, resource_url, sniff_media)


PLAYLIST_ATTRIBUTES = {"#EXT-X-MEDIA", "#EXT-X-I-FRAME-STREAM-INF", "#EXT-X-IMAGE-STREAM-INF", "#EXT-X-RENDITION-REPORT"}
URI_ATTRIBUTE = re.compile(r'(^|,)URI="([^"]*)"')
MIME_HLS = "application/vnd.apple.mpegurl"


class DownloadError(Exception):
    pass


class ScopedRedirects(HTTPRedirectHandler):
    def __init__(self, playback, root):
        self.playback = playback
        self.root = root

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        target = resolve_url(req.full_url, newurl)
        if target is None:
            return None
        # Keep Range for byte-range playlists and downloads. Recalculate all
        # playback headers and cookies against the destination of each hop.
        keep = {name: value for name, value in req.header_items() if name.lower() == "range"}
        return self.playback.request(self.root, resource_url(target), method=req.get_method(), headers=keep)


def open_media(playback, root, url, *, method="GET", headers=None):
    opener = build_opener(ScopedRedirects(playback, root), HTTPCookieProcessor(playback.cookies))
    return opener.open(playback.request(root, url, method=method, headers=headers), timeout=REQUEST_TIMEOUT)


def read_manifest(response):
    encoding = response.headers.get("Content-Encoding", "identity").strip().lower()
    if encoding in {"", "identity"}:
        data = response.read(SNIFF_BYTES)
        if sniff_media(data, "") != "HLS":
            raise DownloadError("The response did not contain an HLS playlist.")
        data += response.read(MAX_MANIFEST_BYTES + 1 - len(data))
    elif encoding in {"gzip", "x-gzip", "deflate"}:
        data = response.read(MAX_MANIFEST_BYTES + 1)
        windows = (16 + zlib.MAX_WBITS,) if encoding != "deflate" else (zlib.MAX_WBITS, -zlib.MAX_WBITS)
        for bits in windows:
            try:
                decoder = zlib.decompressobj(bits)
                data = decoder.decompress(data, MAX_MANIFEST_BYTES + 1)
                if not decoder.eof:
                    raise DownloadError("The HLS playlist exceeded the size limit or ended early.")
                break
            except zlib.error:
                if bits == windows[-1]:
                    raise
    else:
        raise DownloadError(f"Unsupported HLS content encoding: {encoding}.")
    if len(data) > MAX_MANIFEST_BYTES:
        raise DownloadError("The HLS playlist exceeded the size limit.")
    if sniff_media(data, "") != "HLS":
        raise DownloadError("The response did not contain an HLS playlist.")
    return data


def group_static_candidates(candidates, playback):
    playlists = [candidate.url for candidate in candidates if candidate.kind == "HLS"]
    if len(candidates) < 2 or not playlists:
        return [replace(candidate, playback=playback) for candidate in candidates]

    def inspect(url):
        session = playback.snapshot()
        try:
            with open_media(session, url, url) as response:
                mime = response.headers.get_content_type()
                if mime in HTML_TYPES or MEDIA_TYPES.get(mime) == "MP4":
                    return None
                return resource_url(response.url), read_manifest(response), session
        except HTTPError as error:
            error.close()
        except (DownloadError, HTTPException, OSError, ValueError, zlib.error):
            pass
        return None

    print("Checking HLS playlist links...", flush=True)
    jobs = SimpleQueue()
    results = SimpleQueue()
    for url in playlists:
        jobs.put(url)
    deadline = monotonic() + RETRIEVAL_TIMEOUT

    def probe_playlists():
        while monotonic() < deadline:
            try:
                url = jobs.get_nowait()
            except Empty:
                return
            results.put((url, inspect(url)))

    # Playlist metadata can be checked in parallel. If a server keeps a
    # response open, finish discovery with the evidence available so far.
    for _ in range(min(len(playlists), 8)):
        Thread(target=probe_playlists, daemon=True).start()

    media = ObservedMedia()
    sessions = {}
    for candidate in candidates:
        media.add(candidate)
    for _ in playlists:
        try:
            url, result = results.get(timeout=max(0, deadline - monotonic()))
        except Empty:
            break
        if result:
            final, body, session = result
            sessions[final] = session
            if final != url:
                media.redirect(url, final)
            media.manifest(final, body)
    return [replace(candidate, playback=sessions.get(candidate.url, playback)) for candidate in media.candidates()]


class MediaRelay(ThreadingHTTPServer):
    """Give yt-dlp local URLs for the selected source and its playlist members."""

    def __init__(self, candidate):
        super().__init__(("127.0.0.1", 0), RelayHandler)
        self.root = candidate.url
        self.playback = candidate.playback or Playback()
        self.prefix = "/" + token_urlsafe(24)
        self.paths = {}
        self.resources = {}
        self.lock = Lock()
        kind = "HLS" if candidate.kind.startswith("HLS") else candidate.kind
        self.source = self.register(self.root, kind)

    def register(self, url, kind=None, variables=None):
        suffix = {"HLS": ".m3u8", "MP4": ".mp4"}.get(kind)
        if suffix is None:
            extension = re.search(r"\.[a-zA-Z0-9]{1,8}$", urlsplit(url).path)
            suffix = extension[0] if extension else ""
        key = (url, kind, tuple(sorted((variables or {}).items())))
        with self.lock:
            path = self.paths.get(key)
            if path is None:
                path = f"{self.prefix}/{len(self.paths)}{suffix}"
                self.paths[key] = path
                self.resources[path] = (url, kind, variables)
        return f"http://127.0.0.1:{self.server_port}{path}"

    def playlist(self, final, body, parent):
        variables = PlaylistVariables(final, parent or {})
        lines = []
        variant_follows = False

        def member(value, kind):
            value = variables.expand(value)
            url = resolve_url(final, value) if value else None
            if not url:
                raise DownloadError("The HLS playlist contains an unsupported or undefined media URL.")
            return self.register(resource_url(url), kind, variables.values.copy() if kind == "HLS" else None)

        for line in body.decode("utf-8-sig").splitlines():
            line = line.strip()
            if line.startswith("#EXT-X-DEFINE:"):
                quoted = {match[1]: match[2] for match in HLS_ATTRIBUTE.finditer(line.partition(":")[2]) if match[2] is not None}
                if not variables.define(quoted):
                    raise DownloadError("The HLS playlist contains an invalid variable definition.")
                continue
            if line.startswith("#EXT-X-STREAM-INF:"):
                variant_follows = True
            elif line and not line.startswith("#"):
                line = member(line, "HLS" if variant_follows else None)
                variant_follows = False
            elif line.startswith("#EXT-X-") and ":" in line:
                tag, _, attributes = line.partition(":")
                kind = "HLS" if tag in PLAYLIST_ATTRIBUTES else None
                line = tag + ":" + URI_ATTRIBUTE.sub(lambda match: f'{match[1]}URI="{member(match[2], kind)}"', attributes)
            lines.append(line)
        return ("\n".join(lines) + "\n").encode("utf-8")


class RelayHandler(BaseHTTPRequestHandler):
    def do_HEAD(self):
        self.serve_media()

    def do_GET(self):
        self.serve_media()

    def serve_media(self):
        resource = self.server.resources.get(self.path)
        if resource is None:
            self.send_error(404)
            return
        url, kind, variables = resource
        headers = {"Range": self.headers["Range"]} if "Range" in self.headers and kind != "HLS" else None
        responded = False
        try:
            with open_media(self.server.playback, self.server.root, url, method=self.command, headers=headers) as response:
                mime = response.headers.get_content_type() if "Content-Type" in response.headers else ""
                is_playlist = kind == "HLS" or MEDIA_TYPES.get(mime) == "HLS"
                data = None
                if is_playlist and self.command == "GET":
                    if response.status != 200:
                        raise DownloadError("The server returned only part of the HLS playlist.")
                    data = self.server.playlist(resource_url(response.url), read_manifest(response), variables)
                if kind == "MP4" and mime not in GENERIC_TYPES and MEDIA_TYPES.get(mime) != "MP4":
                    raise DownloadError("The source did not return an MP4 response.")
                self.send_response(response.status)
                self.send_header("Content-Type", MIME_HLS if is_playlist else "video/mp4" if kind == "MP4" else mime)
                if data is None:
                    for name in ("Content-Length", "Content-Range", "Accept-Ranges", "Content-Encoding"):
                        if value := response.headers.get(name):
                            self.send_header(name, value)
                else:
                    self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                responded = True
                if self.command == "GET":
                    if data is not None:
                        self.wfile.write(data)
                    else:
                        shutil.copyfileobj(response, self.wfile, length=64 * 1024)
        except HTTPError as error:
            error.close()
            if not responded:
                self.send_error(error.code if error.code >= 400 else 502)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass
        except (DownloadError, HTTPException, OSError, ValueError, zlib.error) as error:
            if not responded:
                self.send_error(502, explain=str(error))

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


def run_downloader(args):
    flags = subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0
    with subprocess.Popen(args, stdin=subprocess.DEVNULL, creationflags=flags) as process:
        try:
            # Windows delivers Ctrl+C to Python between waits. An unbounded
            # wait can defer the interrupt until after the transfer finishes.
            while True:
                try:
                    return process.wait(timeout=0.25)
                except subprocess.TimeoutExpired:
                    pass
        except KeyboardInterrupt:
            try:
                process.send_signal(signal.CTRL_BREAK_EVENT if flags else signal.SIGINT)
                process.wait(timeout=2)
            except (OSError, subprocess.TimeoutExpired):
                process.kill()
                process.wait()
            raise


def download(candidate, folder):
    executable = shutil.which("yt-dlp.exe" if os.name == "nt" else "yt-dlp")
    if not executable:
        raise DownloadError("Install yt-dlp.exe and make it available on PATH, then open Video Fetch again.")
    ffmpeg = shutil.which("ffmpeg")
    ffprobe = shutil.which("ffprobe")
    if not ffmpeg or not ffprobe:
        raise DownloadError("Install FFmpeg and make ffmpeg and ffprobe available on PATH, then open Video Fetch again.")

    # Send ordinary direct links straight to yt-dlp. Page and player context
    # needs per-request scope across redirects, variants, keys and segments.
    playback = candidate.playback
    path = urlsplit(candidate.url).path.lower()
    suffix = ".m3u8" if candidate.kind.startswith("HLS") else ".mp4"
    direct = path.endswith(suffix) and (playback is None or not (playback.page or playback.observed or playback.cookies))
    source = nullcontext(candidate.url) if direct else relayed(candidate)
    with TemporaryDirectory(prefix="video-fetch-") as work, source as url:
        report = Path(work) / "result.jsonl"
        args = [executable, "--ignore-config", "--no-update", "--no-plugin-dirs", "--no-playlist", "--abort-on-error",
                "--abort-on-unavailable-fragments", "--no-simulate", "--quiet", "--progress", "--newline",
                "--progress-template", "download:Downloading %(progress._percent_str)s at %(progress._speed_str)s",
                "--progress-delta", "0.5", "--no-colors", "--encoding", "utf-8", "--ffmpeg-location", ffmpeg,
                "--socket-timeout", str(REQUEST_TIMEOUT), "--retries", "2", "--fragment-retries", "2",
                "--no-hls-use-mpegts", "-f", "bv*+ba/b", "-P", str(folder), "-o", "video.%(ext)s",
                "--print-to-file", "after_move:%(.{format_id,filepath})j", str(report)]
        if direct:
            args.extend(["--user-agent", (playback or Playback()).user_agent])
        else:
            args.extend(["--proxy", ""])
        status = run_downloader([*args, "--", url])
        if status:
            raise DownloadError(f"yt-dlp exited with status {status}.")
        try:
            metadata = json.loads(report.read_text(encoding="utf-8"))
            formats = metadata["format_id"]
            video = Path(metadata["filepath"]).resolve(strict=True)
            if not isinstance(formats, str) or not formats or video.parent != folder.resolve() or not video.is_file():
                raise ValueError
        except (KeyError, TypeError, ValueError, OSError) as error:
            raise DownloadError("yt-dlp did not report a completed video in the run folder.") from error
    probe = subprocess.run([ffprobe, "-v", "error", "-protocol_whitelist", "file", "-select_streams", "v:0",
                            "-show_entries", "stream=codec_type", "-of", "default=noprint_wrappers=1:nokey=1", str(video)],
                           stdin=subprocess.DEVNULL, capture_output=True)
    if probe.returncode or probe.stdout.strip() != b"video":
        raise DownloadError("FFprobe could not verify a video stream in the downloaded file.")
    return formats, video
