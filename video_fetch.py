"""Read the page in memory, discover its video and save the selected title under its name."""

import codecs
import ctypes
from dataclasses import dataclass, field, replace
from datetime import datetime
from email.message import Message
import gzip
from html.parser import HTMLParser
from http.client import HTTPException
import json
import os
from pathlib import Path
from queue import Empty, SimpleQueue
import re
import shutil
import stat
import sys
from tempfile import mkdtemp
from threading import Thread
from time import sleep, time
from urllib.error import HTTPError
from urllib.parse import parse_qs, quote, unquote, urljoin, urlsplit
from urllib.request import HTTPCookieProcessor, HTTPRedirectHandler, Request
from uuid import UUID
import zlib

from http_transport import build_opener
from playback import Playback, REFERRER_POLICIES, USER_AGENT, header_referrer_policy, meta_referrer_policy
from browser_download import BrowserMP4, browser_downloads, release_unused_browsers
from progress_events import failure_code, report
from hls_body import ManifestTooLarge, SNIFF_BYTES, manifest_body
from output_name import JOINERS, claim_name, file_title, generic_stem, url_stem
from site_pages import (POST_EXTRACTORS, THREADS_ACCEPT, PostEntry, PublishedPlayer, post_id, post_site, post_target,
                        threads_blocks, threads_code, threads_complete, threads_page, threads_post, threads_videos,
                        vimeo_video_id)


REQUEST_TIMEOUT = 10
RETRIEVAL_TIMEOUT = 30
HTML_TYPES = {"text/html", "application/xhtml+xml"}
GENERIC_TYPES = {"", "application/octet-stream", "binary/octet-stream", "text/plain"}
MEDIA_TYPES = {
    "application/mpegurl": "HLS",
    "application/vnd.apple.mpegurl": "HLS",
    "application/x-mpegurl": "HLS",
    "audio/mpegurl": "HLS",
    "audio/x-mpegurl": "HLS",
    "video/mp4": "MP4",
}
SCRIPT_TOKEN = re.compile(
    r'''//[^\r\n]* | /\*[\s\S]*?(?:\*/|\Z)
        | (?P<quote>["'`])(?:\\[\s\S]|(?!(?P=quote))[^\\])*(?P=quote)
        | [\w$]+ | [^\s]''',
    re.VERBOSE,
)
PLAYER_VIDEO_FIELD = re.compile(r"video_(?:url|alt_url[0-9]*)")
SCRIPT_ESCAPE = re.compile(r"\\(?:u([\da-fA-F]{4})|x([\da-fA-F]{2})|(.))")
META_TAG = re.compile(r"<meta\b[^>]*>", re.IGNORECASE)
AD_PATH_COMPONENTS = {"ads", "adverts", "preroll"}
AD_FILENAME_STEMS = {"ad", "preroll"}
AD_MEDIA_EXTENSIONS = {"mp4", "m3u8", "webm", "mpd", "m4s", "ts", "aac", "mp3", "m4a"}


def likely_ad_url(url):
    parts = urlsplit(url)
    if parts.scheme not in {"http", "https"}:
        return False
    components = [unquote(part).lower() for part in parts.path.split("/")]
    stem, _, extension = components[-1].rpartition(".")
    return (any(part in AD_PATH_COMPONENTS for part in components)
            or stem in AD_FILENAME_STEMS and extension in AD_MEDIA_EXTENSIONS)


class AdFilter:
    def __init__(self):
        self.matched = False
        self.browser_attempted = False
        self.interrupted_play = False
        self.rejected = set()

    def reject_root(self, url, playback):
        self.rejected.add((resource_url(url), playback.page, playback.referrer_policy))

    def rejected_root(self, url, playback):
        return playback is not None and (resource_url(url), playback.page, playback.referrer_policy) in self.rejected

    def __call__(self, url):
        if likely_ad_url(url):
            self.matched = True
            return True
        return False


@dataclass(frozen=True)
class Candidate:
    url: str
    kind: str
    label: str = ""
    playback: Playback | None = field(default=None, compare=False, repr=False)
    players: tuple = field(default=(), compare=False, repr=False)
    alternatives: tuple = field(default=(), repr=False)
    ad_filter: AdFilter | None = field(default=None, compare=False, repr=False)
    browser_mp4: BrowserMP4 | None = field(default=None, compare=False, repr=False)
    post_entry: PostEntry | None = None
    # Title of the rendered page a browser found this source on, and the
    # Content-Disposition file name of a direct media response. Both name the file.
    page_title: str = field(default="", compare=False, repr=False)
    file_name: str = field(default="", compare=False, repr=False)
    # The DASH master of a "DASH" source, read from its page in memory during this run.
    manifest: bytes | None = field(default=None, compare=False, repr=False)


@dataclass(frozen=True)
class FetchedPage:
    url: str
    headers: Message
    body: bytes
    playback: Playback | None = None


def http_url(value: str) -> str:
    """Validate the URL and encode characters that cannot be sent as written."""
    try:
        if any(ord(character) < 32 or ord(character) == 127 for character in value):
            raise ValueError
        parts = urlsplit(value)
        if parts.scheme not in {"http", "https"} or not parts.hostname:
            raise ValueError
        if any(character.isspace() for character in parts.netloc) or parts.username is not None:
            raise ValueError
        port = parts.port  # Validates an explicit port before rebuilding the authority.
        if parts.netloc.startswith("["):
            bracketed, _, suffix = parts.netloc.partition("]")
            if suffix and not suffix.startswith(":"):
                raise ValueError
            authority = bracketed + "]"
        else:
            authority = parts.hostname.encode("idna").decode("ascii")
        if port is not None:
            authority += f":{port}"
        return parts._replace(
            netloc=authority,
            path=quote(parts.path, safe="/%:@!$&'()*+,;="),
            query=quote(parts.query, safe="/%?:@!$&'()*+,;=[]"),
            fragment=quote(parts.fragment, safe="/%?:@!$&'()*+,;=[]"),
        ).geturl()
    except ValueError:
        raise ValueError("Enter a complete HTTP or HTTPS URL.") from None


def media_kind(url: str, content_type: str = "") -> str | None:
    mime = content_type.split(";", 1)[0].strip().lower()
    if mime in MEDIA_TYPES:
        return MEDIA_TYPES[mime]
    path = unquote(urlsplit(url).path).rstrip("/").lower()
    if path.endswith(".m3u8"):
        return "HLS"
    if path.endswith(".mp4"):
        return "MP4"
    return None


def youtube_watch_url(url: str) -> str | None:
    parts = urlsplit(url)
    if parts.netloc.lower() not in {"youtube.com", "www.youtube.com", "m.youtube.com"} or parts.path != "/watch":
        return None
    ids = parse_qs(parts.query, keep_blank_values=True).get("v", [])
    if len(ids) == 1 and re.fullmatch(r"[A-Za-z0-9_-]{11}", ids[0]):
        return f"https://www.youtube.com/watch?v={ids[0]}"
    return None


class HTTPRedirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        newurl = http_url(newurl)
        request = super().redirect_request(req, fp, code, msg, headers, newurl)
        if request is not None:
            # Ask for HTML at each Threads address the page redirects to, and only there.
            for fields in (request.headers, request.unredirected_hdrs):
                fields.pop("Accept", None)
            if threads_page(newurl):
                request.add_header("Accept", THREADS_ACCEPT)
        return request


def fetch(url: str) -> Candidate | FetchedPage:
    playback = Playback()
    headers = {"Accept-Encoding": "gzip, deflate", "User-Agent": USER_AGENT}
    if threads_page(url):
        headers["Accept"] = THREADS_ACCEPT  # Only for Threads, so other sites' responses don't change.
    request = Request(url, headers=headers)
    with build_opener(HTTPRedirects(), HTTPCookieProcessor(playback.cookies)).open(request, timeout=REQUEST_TIMEOUT) as response:
        final_url = response.url
        # An explicit HTML response takes precedence over a media-looking URL.
        mime = response.headers.get_content_type() if "Content-Type" in response.headers else ""
        kind = MEDIA_TYPES.get(mime)
        prefix = b""
        if mime in GENERIC_TYPES:
            prefix = response.read(SNIFF_BYTES)
            encoding = ",".join(response.headers.get_all("Content-Encoding", []))
            decoded = decode_content(prefix, encoding, prefix_only=True)
            kind = sniff_media(decoded, final_url)
        if kind:
            if kind == "HLS":
                try:
                    with manifest_body(response, prefix=prefix) as playlist:
                        body = playlist.read()
                    if sniff_media(body[:SNIFF_BYTES], "") != "HLS":
                        raise ValueError("The response did not contain an HLS playlist.")
                    final_url = resource_url(final_url)
                    playback.manifests[final_url] = (final_url, body)
                except ManifestTooLarge:
                    pass  # Stream the selected playlist through the relay after discovery.
            return Candidate(final_url, kind, playback=playback, file_name=disposition_name(response.headers))
        if mime not in HTML_TYPES and mime not in GENERIC_TYPES:
            raise ValueError(f"Unsupported response type: {mime}.")
        body = prefix + response.read()
        if response.status == 206:
            raise ValueError("The server returned only part of the page.")
        playback.page = final_url
        return FetchedPage(final_url, response.headers, body, playback)


def fetch_with_deadline(url: str) -> Candidate | FetchedPage:
    results = SimpleQueue()

    def retrieve():
        try:
            results.put(fetch(url))
        except Exception as error:
            results.put(error)

    # A socket timeout alone permits a server to keep the window waiting by
    # sending small pieces of the response before each socket timeout expires.
    Thread(target=retrieve, daemon=True).start()
    try:
        result = results.get(timeout=RETRIEVAL_TIMEOUT)
    except Empty:
        raise TimeoutError(f"The server did not finish responding within {RETRIEVAL_TIMEOUT} seconds.") from None
    if isinstance(result, Exception):
        raise result
    return result


def sniff_media(prefix: bytes, url: str) -> str | None:
    # Other ISO base media files (e.g. AVIF images) also start with an ftyp box.
    brand = prefix[8:12]
    if prefix[4:8] == b"ftyp" and (
        brand in {b"isom", b"mp41", b"mp42", b"avc1", b"dash", b"M4V ", b"MSNV"}
        or re.fullmatch(rb"iso[0-9]", brand)
    ):
        return "MP4"
    text = prefix.removeprefix(codecs.BOM_UTF8).lstrip()
    if re.match(rb"#EXTM3U(?:\r|\n|$)", text):
        return "HLS"
    if text.startswith(b"<") or prefix.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        return None
    return media_kind(url)


def decode_content(body: bytes, encoding: str, *, prefix_only: bool = False) -> bytes:
    def inflate(window_bits):
        if prefix_only:
            return zlib.decompressobj(window_bits).decompress(body, SNIFF_BYTES)
        return zlib.decompress(body, window_bits)

    for coding in reversed(encoding.lower().split(",")):
        coding = coding.strip()
        if coding in {"gzip", "x-gzip"}:
            body = inflate(16 + zlib.MAX_WBITS) if prefix_only else gzip.decompress(body)
        elif coding == "deflate":
            try:
                body = inflate(zlib.MAX_WBITS)
            except zlib.error:
                body = inflate(-zlib.MAX_WBITS)
        elif coding and coding != "identity":
            raise ValueError(f"Unsupported HTTP content encoding: {coding}.")
    return body


def downloads_folder() -> Path:
    if os.name != "nt":
        return Path.home() / "Downloads"

    folder_id = UUID("374DE290-123F-4565-9164-39C4925E467B")  # Windows Downloads
    guid = (ctypes.c_byte * 16).from_buffer_copy(folder_id.bytes_le)
    path = ctypes.c_wchar_p()
    shell = ctypes.windll.shell32
    ole = ctypes.windll.ole32
    ole.CoInitializeEx.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
    ole.CoInitializeEx.restype = ctypes.c_long
    shell.SHGetKnownFolderPath.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_void_p, ctypes.POINTER(ctypes.c_wchar_p)]
    shell.SHGetKnownFolderPath.restype = ctypes.c_long
    ole.CoTaskMemFree.argtypes = [ctypes.c_void_p]
    ole.CoTaskMemFree.restype = None
    dont_verify = 0x00004000  # Resolve the configured location even if it does not exist yet.
    initialized = ole.CoInitializeEx(None, 2) >= 0  # COINIT_APARTMENTTHREADED
    try:
        if shell.SHGetKnownFolderPath(guid, dont_verify, None, ctypes.byref(path)) != 0 or not path.value:
            raise OSError("Windows could not locate your Downloads folder.")
        return Path(path.value)
    finally:
        ole.CoTaskMemFree(path)
        if initialized:
            ole.CoUninitialize()


def disposition_name(headers) -> str:
    try:
        name = headers.get_filename()
    except (TypeError, ValueError, LookupError):
        return ""
    return name if isinstance(name, str) else ""


OUTPUT_FOLDER = "Video Fetch"
WORK_PREFIX = ".video-fetch-"
# The run that owns a work folder holds an exclusive lock on this file inside
# it until the run ends. The system drops the lock when that process exits.
WORK_LOCK = ".video-fetch.lock"
# Cleanup also leaves newer folders alone, including one whose run has not locked it yet.
STALE_WORK_SECONDS = 24 * 60 * 60
# This process's work folders and their held lock files.
held_work_locks = {}


def output_folder() -> Path:
    return downloads_folder() / OUTPUT_FOLDER


def is_work_folder(path) -> bool:
    """Return whether path names a run's hidden work folder inside a Video Fetch folder."""
    path = Path(path)
    return path.is_absolute() and path.name.startswith(WORK_PREFIX) and path.parent.name == OUTPUT_FOLDER


def lock_file(descriptor) -> bool:
    """Take an exclusive lock on an open file without waiting. Return whether this descriptor holds it."""
    try:
        if os.name == "nt":
            import msvcrt
            os.lseek(descriptor, 0, os.SEEK_SET)
            msvcrt.locking(descriptor, msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        return False  # Held elsewhere, or a volume without locks.
    return True


def release_lock(descriptor, locked=True):
    """Unlock and close a lock file. Windows refuses to delete it while it is open."""
    try:
        if locked and os.name == "nt":
            import msvcrt
            os.lseek(descriptor, 0, os.SEEK_SET)
            msvcrt.locking(descriptor, msvcrt.LK_UNLCK, 1)
    except OSError:
        pass  # Closing releases it too.
    finally:
        os.close(descriptor)


def delete_work_folder(folder):
    """Delete a work folder's contents, then its lock marker, then the folder.

    The marker goes last: while a file such as a partial download is still open
    on Windows, the marker stays, so a later run's stale cleanup can finish.
    A path that is now a link or junction is left alone, so nothing it points to is deleted.
    """
    try:
        status = os.lstat(folder)
    except OSError:
        return
    if not stat.S_ISDIR(status.st_mode) or getattr(status, "st_file_attributes", 0) & 0x400:  # Reparse point
        return
    try:
        entries = list(os.scandir(folder))
    except OSError:
        return
    for entry in entries:
        if entry.name == WORK_LOCK:
            continue
        try:
            if entry.is_dir(follow_symlinks=False):
                shutil.rmtree(entry.path, ignore_errors=True)
            else:
                os.unlink(entry.path)
        except OSError:
            pass
    try:
        if any(entry.name != WORK_LOCK for entry in os.scandir(folder)):
            return
        if os.path.lexists(os.path.join(folder, WORK_LOCK)):
            os.unlink(os.path.join(folder, WORK_LOCK))
        os.rmdir(folder)
    except OSError:
        pass


def remove_work_folder(folder, *, attempts=1):
    """Delete a run's work folder and anything yt-dlp left in it. Return whether it is gone."""
    if (descriptor := held_work_locks.pop(os.fspath(folder), None)) is not None:
        release_lock(descriptor)
    for attempt in range(attempts):
        delete_work_folder(folder)
        if not os.path.lexists(folder):
            return True
        if attempt + 1 < attempts:
            # A stopped downloader can release its last file handle a moment later.
            sleep(0.1)
    return False


def abandoned_work_folder(path) -> bool:
    """Return whether path is a run's work folder whose run has stopped.

    Only a folder with the run's lock file counts, and only while no process
    holds its lock. Any other folder, including one a person named with the
    same prefix, is left alone.
    """
    try:
        descriptor = os.open(os.path.join(path, WORK_LOCK), os.O_RDWR | getattr(os, "O_NOFOLLOW", 0))
    except OSError:
        return False
    locked = lock_file(descriptor)
    release_lock(descriptor, locked)
    return locked


def remove_stale_work_folders(output):
    """Delete work folders that an earlier run left behind when it could not clean up."""
    try:
        entries = list(os.scandir(output))
    except OSError:
        return
    for entry in entries:
        try:
            if (entry.name.startswith(WORK_PREFIX) and entry.is_dir(follow_symlinks=False)
                    and time() - entry.stat(follow_symlinks=False).st_mtime > STALE_WORK_SECONDS
                    and abandoned_work_folder(entry.path)):
                delete_work_folder(entry.path)
        except OSError:
            continue


def create_work_folder() -> Path:
    """Create the run's hidden work folder in Downloads/Video Fetch, on the same volume as the saved video.

    The folder holds this run's lock until remove_work_folder, or until the
    process exits, so another run's cleanup leaves it alone meanwhile.
    """
    output = output_folder()
    output.mkdir(parents=True, exist_ok=True)
    remove_stale_work_folders(output)
    folder = Path(mkdtemp(prefix=WORK_PREFIX, dir=output))
    try:
        descriptor = os.open(folder / WORK_LOCK, os.O_RDWR | os.O_CREAT | os.O_EXCL, 0o600)
    except OSError:
        shutil.rmtree(folder, ignore_errors=True)
        raise
    # The descriptor is not inherited by the downloader or browser. Without the
    # lock the marker goes, so stale cleanup never treats this folder as abandoned.
    if lock_file(descriptor):
        held_work_locks[os.fspath(folder)] = descriptor
    else:
        os.close(descriptor)
        try:
            os.unlink(folder / WORK_LOCK)
        except OSError:
            shutil.rmtree(folder, ignore_errors=True)
            raise
    if os.name == "nt":
        # The dot hides it in Finder. File Explorer needs the attribute.
        ctypes.windll.kernel32.SetFileAttributesW(str(folder), 0x2)  # FILE_ATTRIBUTE_HIDDEN
    # The window removes this folder if the worker stops before it can.
    report("folder", folder=str(folder))
    return folder


@dataclass(eq=False)
class ScriptContainer:
    opener: str
    key: str
    owner: "ScriptContainer | None"
    playlist_item: bool
    source_array: bool
    fields: dict = field(default_factory=dict)


def script_sources(script: str):
    escapes = {"n": "\n", "r": "\r", "t": "\t", "b": "\b", "f": "\f", "v": "\v", "0": "\0"}

    def decode_escape(match):
        unicode_hex, byte_hex, character = match.groups()
        if unicode_hex or byte_hex:
            return chr(int(unicode_hex or byte_hex, 16))
        return escapes.get(character, character)

    # Keep quoted strings intact so comment delimiters inside URLs are literal.
    tokens = [match for match in SCRIPT_TOKEN.finditer(script) if not match[0].startswith(("//", "/*"))]
    # A source list describes alternatives for its owning object. Each object
    # directly inside a playlist starts a new title, even on one video element.
    stack = []
    found = []
    for index, match in enumerate(tokens):
        token = match[0]
        parent = stack[-1] if stack else None
        if token in {"{", "["}:
            key = tokens[index - 2][0].strip("\"'") if index >= 2 and tokens[index - 1][0] == ":" else ""
            playlist_item = bool(token == "{" and parent and parent.opener == "[" and parent.key == "playlist")
            owner = parent
            if parent and not parent.playlist_item:
                owner = parent.owner
            source_array = parent.source_array if parent else True
            if token == "[" and key:
                source_array = key in {"sources", "src", "file", "url"}
                if source_array and owner is None:
                    owner = parent
            stack.append(ScriptContainer(token, key, None if playlist_item else owner, playlist_item, source_array))
        elif token in {"}", "]"} and parent and (parent.opener, token) in {("{", "}"), ("[", "]")}:
            stack.pop()
            record = parent.fields
            for key in ("src", "file", "url"):
                if key in record:
                    found.append((record[key], record.get("type", ""), parent.owner or parent))
            # KVS stores one title's quality alternatives in the same object.
            for key, url in record.items():
                if PLAYER_VIDEO_FIELD.fullmatch(key):
                    found.append((url, "", parent.owner or parent))
        elif index >= 2 and match["quote"]:
            if token[0] == "`" and "${" in token:
                continue
            operator = tokens[index - 1][0]
            name = tokens[index - 2][0]
            next_match = tokens[index + 1] if index + 1 < len(tokens) else None
            following = next_match[0] if next_match else ""
            value = SCRIPT_ESCAPE.sub(decode_escape, token[1:-1])
            if value.strip().lower() in {".mp4", ".m3u8"}:
                continue
            # KVS can store this instruction in an object or assign it to a
            # variable. Its embedded address is not a relative media path.
            if re.match(r"function/\d+/https?://", value.strip(), re.I):
                continue
            if operator == ":" and parent and parent.opener == "{" and following in {",", "}"}:
                key = name.strip("\"'")
                if key in {"src", "file", "url", "type", "title"} or PLAYER_VIDEO_FIELD.fullmatch(key):
                    parent.fields[key] = value
            elif operator == "=" and (name.isidentifier() or name == "]"):
                if following in {"", ";", ",", "}", ")"} or (
                    following.isidentifier() and re.search(r"[\r\n]", script[match.end():next_match.start()])
                ):
                    found.append((value, "", None))
            elif (parent and parent.opener == "[" and parent.source_array
                  and operator in {"[", ","} and following in {",", "]"}):
                found.append((value, "", parent.owner))
            elif operator == "(" and name in {"loadSource", "setSrc", "src"} and following == ")":
                found.append((value, "", None))
            elif operator == "," and following == ")" and index >= 5:
                call = [part[0] for part in tokens[index - 5:index - 2]]
                attribute = tokens[index - 2]
                if call == [".", "setAttribute", "("] and attribute["quote"] and name[1:-1].lower() == "src":
                    found.append((value, "", None))
    return found


def json_ld_sources(script: str):
    try:
        pending = [json.loads(script)]
    except (ValueError, RecursionError):
        return
    while pending:
        node = pending.pop()
        if isinstance(node, list):
            pending.extend(reversed(node))
        elif isinstance(node, dict):
            types = node.get("@type", [])
            if isinstance(types, str):
                types = [types]
            video_types = ("VideoObject", "https://schema.org/VideoObject", "http://schema.org/VideoObject")
            if isinstance(types, list) and any(kind in video_types for kind in types):
                url = node.get("contentUrl")
                mime = node.get("encodingFormat")
                if isinstance(url, str):
                    yield url, mime if isinstance(mime, str) else ""
            pending.extend(value for key, value in reversed(node.items()) if key != "@context")


class MediaMarkup(HTMLParser):
    def __init__(self):
        super().__init__()
        self.bases = []
        self.sources = []
        self.charsets = []
        self.anchor = None
        self.anchor_text = []
        self.video_label = ""
        self.player = None
        self.players = []
        self.script_type = None
        self.source_policies = {}
        self.anchor_policy = ""
        self.document_policy = ""

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        label = attributes.get("aria-label") or attributes.get("title") or ""
        policy = (attributes.get("referrerpolicy") or "").strip().lower()
        if tag in {"a", "link"} and "noreferrer" in (attributes.get("rel") or "").lower().split():
            policy = "no-referrer"
        if tag == "base" and "href" in attributes:
            self.bases.append(attributes["href"] or "")
        if tag == "a":
            self.finish_anchor()
            self.anchor = (attributes.get("href"), attributes.get("type") or "", label)
            self.anchor_policy = policy
        if tag == "video":
            self.video_label = label
            self.player = []
            self.players.append((label, self.player))
        if tag in {"video", "source", "iframe", "embed"}:
            if tag == "source" and not label:
                label = self.video_label
            if tag in {"video", "source"} and self.player is not None:
                self.player.append(len(self.sources))
            if tag == "iframe":
                self.source_policies[len(self.sources)] = policy
            self.sources.append((attributes.get("src"), attributes.get("type") or "", label))
        if tag == "link":
            self.source_policies[len(self.sources)] = policy
            self.sources.append((attributes.get("href"), attributes.get("type") or "", label))
        if tag == "meta":
            self.read_meta(attributes)
        if tag == "script":
            self.script_type = (attributes.get("type") or "").partition(";")[0].strip().lower()
        for name in ("data-setup", "data-config"):
            if attributes.get(name):
                self.add_script_urls(attributes[name], label, player=self.player if tag == "video" else None)

    def read_meta(self, attributes):
        content = attributes.get("content") or ""
        if (attributes.get("name") or "").lower() == "referrer":
            if policy := meta_referrer_policy(content):
                self.document_policy = policy
        key = (attributes.get("property") or attributes.get("name") or "").lower()
        if key in {"og:video", "og:video:url", "og:video:secure_url", "twitter:player:stream"}:
            self.sources.append((content, "", ""))
        if attributes.get("charset"):
            self.charsets.append(attributes["charset"])
        if (attributes.get("http-equiv") or "").lower() == "content-type":
            header = Message()
            header["Content-Type"] = content
            self.charsets.append(header.get_content_charset())

    def handle_data(self, data):
        if self.script_type == "application/ld+json":
            for url, mime in json_ld_sources(data):
                self.sources.append((url, mime, ""))
        elif self.script_type is not None:
            self.add_script_urls(data, "")
        elif self.anchor:
            self.anchor_text.append(data)

    def handle_endtag(self, tag):
        if tag == "a":
            self.finish_anchor()
        if tag == "script":
            self.script_type = None
        if tag == "video":
            self.video_label = ""
            self.player = None

    def finish_anchor(self):
        if self.anchor:
            url, mime, label = self.anchor
            if self.anchor_policy in REFERRER_POLICIES:
                self.source_policies[len(self.sources)] = self.anchor_policy
            self.sources.append((url, mime, label or "".join(self.anchor_text)))
            self.anchor = None
            self.anchor_text.clear()

    def add_script_urls(self, script, label, player=None):
        entries = {}
        for url, mime, entry in script_sources(script):
            title = (entry.fields.get("title") if entry else "") or label
            group = player
            if entry is not None and (player is None or entry.playlist_item):
                if entry not in entries:
                    entries[entry] = []
                    self.players.append((title, entries[entry]))
                group = entries[entry]
            if group is not None:
                group.append(len(self.sources))
            self.sources.append((url, mime, title))


class PageTitle(HTMLParser):
    """Read a document's title: og:title or twitter:title, else the first <title> text."""

    def __init__(self):
        super().__init__()
        self.meta = {}
        self.parts = None
        self.text = None
        self.foreign = 0

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        if tag == "meta":
            key = (attributes.get("property") or attributes.get("name") or "").lower()
            if key in {"og:title", "twitter:title"} and key not in self.meta:
                self.meta[key] = attributes.get("content") or ""
        elif tag in {"svg", "math"}:
            self.foreign += 1  # Their <title> elements describe a drawing, not the page.
        elif tag == "title" and not self.foreign and self.text is None:
            self.parts = []

    def handle_startendtag(self, tag, attrs):
        if tag == "meta":
            self.handle_starttag(tag, attrs)

    def handle_data(self, data):
        if self.parts is not None:
            self.parts.append(data)

    def handle_endtag(self, tag):
        if tag in {"svg", "math"} and self.foreign:
            self.foreign -= 1
        elif tag == "title" and self.parts is not None:
            self.text, self.parts = "".join(self.parts), None

    def title(self):
        for value in (self.meta.get("og:title"), self.meta.get("twitter:title"),
                      self.text if self.text is not None else "".join(self.parts or ())):
            if label := display_label(value or "", keep_joiners=True):
                return label
        return ""


def page_title(html: str) -> str:
    """Return the title a page gives itself, or "" if it has none."""
    parser = PageTitle()
    try:
        parser.feed(html)
        parser.close()
    except (AssertionError, ValueError):
        pass
    return parser.title()


def decode_html(body: bytes, charset: str | None) -> str:
    for bom, encoding in ((codecs.BOM_UTF8, "utf-8-sig"), (codecs.BOM_UTF16_LE, "utf-16"), (codecs.BOM_UTF16_BE, "utf-16")):
        if body.startswith(bom):
            return body.decode(encoding, errors="replace")
    prescan = MediaMarkup()
    for match in META_TAG.finditer(body[:1024].decode("latin-1")):
        prescan.feed(match[0])
    for encoding in (charset, *prescan.charsets):
        if encoding:
            try:
                codec = codecs.lookup(encoding).name
                if codec in {"iso8859-1", "ascii"}:
                    codec = "cp1252"
                return body.decode(codec, errors="replace")
            except (LookupError, ValueError):
                continue
    try:
        return body.decode("utf-8")
    except UnicodeDecodeError:
        return body.decode("cp1252", errors="replace")


def resolve_url(base: str, reference: str) -> str | None:
    try:
        reference = reference.strip()
        relative = urlsplit(reference)
        joined = urlsplit(urljoin(base, reference))
        base_parts = urlsplit(base)
        if (relative.path and not relative.path.startswith("/") and not relative.netloc
                and relative.scheme in {"", base_parts.scheme}
                and ("//" in relative.path or "//" in base_parts.path)):
            path = base_parts.path.rpartition("/")[0] + "/" + relative.path
            # urljoin discards empty components of relative paths. Chromium
            # preserves each one, including when ".." removes an empty segment.
            segments = []
            for segment in path.split("/")[1:]:
                if segment == "..":
                    if segments:
                        segments.pop()
                elif segment != ".":
                    segments.append(segment)
            if path.endswith(("/.", "/..")):
                segments.append("")
            joined = joined._replace(path="/" + "/".join(segments))
        return http_url(joined.geturl())
    except ValueError:
        return None


def resource_url(url: str) -> str:
    """Use the request path and authority Chromium sends on the wire."""
    url = url.partition("#")[0]
    parts = urlsplit(url)
    host = parts.netloc
    if (parts.scheme == "http" and parts.port == 80) or (parts.scheme == "https" and parts.port == 443):
        host = parts.netloc.rsplit(":", 1)[0]  # Retain brackets around IPv6 literals.
    if parts.scheme in {"http", "https"} and host:
        authority = "//" + host + ("" if parts.path else "/")
        path, query_mark, query = url.replace("//" + parts.netloc, authority, 1).partition("?")
        # Special-scheme URLs escape apostrophes in the query when Chromium
        # sends them. Preserve the other bytes and parameter order of signed URLs.
        return path + query_mark + query.replace("'", "%27")
    return url


def display_label(label: str, *, keep_joiners: bool = False) -> str:
    return "".join(character for character in " ".join(label.split())
                   if character.isprintable() or (keep_joiners and character in JOINERS))


def discover(html: str, final_url: str, *, document_base: str | None = None, playback=None,
             apply_meta_policy: bool = True, ad_filter=None) -> list[Candidate]:
    markup = MediaMarkup()
    markup.feed(html)
    markup.close()
    markup.finish_anchor()
    if playback and apply_meta_policy and markup.document_policy:
        playback = replace(playback, referrer_policy=markup.document_policy)
    base_url = final_url
    for reference in markup.bases:
        base = resolve_url(final_url, reference)
        if base:
            base_url = base
            break

    candidates = {}
    urls = {}
    for index, (reference, mime, label) in enumerate(markup.sources):
        if not reference or not (url := resolve_url(document_base or base_url, reference)):
            continue
        if kind := media_kind(url, mime):
            url = resource_url(url)
            context = playback
            if playback and markup.source_policies.get(index) in REFERRER_POLICIES:
                context = replace(playback, referrer_policy=markup.source_policies[index])
            if ad_filter is not None and (ad_filter(url) or ad_filter.rejected_root(url, context)):
                continue
            urls[index] = url
            previous = candidates.get(url)
            label = display_label(label)
            if previous is None or (not previous.label and label):
                candidates[url] = Candidate(url, kind, label, playback=context, ad_filter=ad_filter)
    for label, player in markup.players:
        group = tuple(dict.fromkeys(urls[index] for index in player if index in urls))
        if group:
            first = candidates[group[0]]
            candidates[group[0]] = replace(first, players=(*first.players, (display_label(label), group)))
    return list(candidates.values())


def prompt_retry_unfiltered(allow_continue=False):
    choices = {"r": True, "q": False}
    prompt = "Retry without filtering (R), or cancel (Q): "
    if allow_continue:
        choices["c"] = "continue"
        prompt = "Retry without filtering (R), continue with the available titles (C), or cancel (Q): "
    while True:
        try:
            choice = input(prompt).strip().lower()
        except EOFError:
            return False
        if choice in choices:
            return choices[choice]
        print(prompt.rstrip(": "))


def browser_candidates(url, ad_filter, retry_unfiltered):
    from browser_discovery import BrowserDiscoveryError, NoBrowserMedia, discover_browser

    candidates = []
    try:
        if not ad_filter.browser_attempted:
            ad_filter.browser_attempted = True
            try:
                candidates = discover_browser(url, ad_filter=ad_filter)
            except NoBrowserMedia as error:
                if not ad_filter.matched:
                    raise
                report("note", str(error))
            else:
                if not ad_filter.interrupted_play:
                    return candidates
        if candidates:
            report("retry", "A Play request was filtered. Retry without filtering or continue with the available titles.",
                   allow_continue=True)
            decision = retry_unfiltered(allow_continue=True)
            if decision == "continue":
                return candidates
        else:
            report("retry", "No video was found after filtering likely ads. Retrying will allow those requests.")
            decision = retry_unfiltered()
        if not decision:
            report("cancelled", "Download cancelled.")
            return None
        release_unused_browsers([])
        report("stage", "Checking the player in Chromium with filtering disabled...", stage="Browser discovery")
        return discover_browser(url)
    except (BrowserDiscoveryError, OSError) as error:
        report("error", f"Browser discovery failed: {error}", code=failure_code(error, "unexpected"))
        return None


THREADS_FALLBACK = "Using the Threads page without a browser; quality may be lower."
# Threads gives a browser that names itself Chrome a larger master than it gives
# Video Fetch's own request, a headless browser or Edge. Try Chrome first.
THREADS_BROWSERS = (("chrome", "Google Chrome"), ("msedge", "Microsoft Edge"))
DASH_BASE_URL = re.compile(r"<BaseURL[^>]*>\s*([^<\s]*)\s*</BaseURL>")
# Segment addresses in a master, which resolve against the relay's address unless they are absolute.
DASH_SEGMENT_URL = re.compile(r"""\b(?:media|initialization|sourceURL)\s*=\s*(?:"([^"]*)"|'([^']*)')""")
# The text of each application/json script and whether the document has finished loading.
THREADS_PAGE_DATA = """() => [document.readyState === 'complete',
    Array.from(document.querySelectorAll('script[type="application/json"]'), script => script.textContent)]"""


def threads_source(item):
    """Return ("DASH", master) or ("MP4", url) for one Threads video; the progressive MP4 only without a master."""
    manifest = item.get("video_dash_manifest")
    if isinstance(manifest, str) and "<MPD" in manifest[:4096]:
        # The relay serves only the master, so each address in it must name its CDN.
        bases = DASH_BASE_URL.findall(manifest)
        segments = ["".join(value) for value in DASH_SEGMENT_URL.findall(manifest)]
        if bases and all(absolute_http_url(url) for url in (*bases, *segments)):
            return "DASH", manifest.encode("utf-8")
    versions = [version for version in item.get("video_versions") or ()
                if isinstance(version, dict) and isinstance(version.get("url"), str)]

    def area(version):
        try:
            return int(version.get("width") or 0) * int(version.get("height") or 0)
        except (TypeError, ValueError):
            return 0
    if versions:
        try:
            return "MP4", http_url(max(versions, key=area)["url"])
        except ValueError:
            pass
    return None


def absolute_http_url(url):
    parts = urlsplit(url)
    return parts.scheme.lower() in {"http", "https"} and bool(parts.netloc)


def threads_candidates(post, url):
    """Return one title per video in the Threads post, labeled with its caption."""
    caption = post.get("caption")
    caption = display_label(caption["text"]) if isinstance(caption, dict) and isinstance(caption.get("text"), str) \
        else ""
    page = urlsplit(url)._replace(query="", fragment="").geturl()
    items = threads_videos(post)
    candidates = []
    for index, item in enumerate(items, 1):
        if (source := threads_source(item)) is None:
            continue
        label = caption or "Threads video"
        if len(items) > 1:
            label = f"Video {index} — {label}"
        kind, value = source
        if kind == "DASH":
            address = page if len(items) == 1 else f"{page}#video-{index}"
            candidates.append(Candidate(address, "DASH", label, manifest=value, page_title=caption))
        else:
            candidates.append(Candidate(value, "MP4", label, playback=Playback(page=page), page_title=caption))
    return candidates


async def launch_threads_browser(chromium, channel):
    """Open an installed browser in a visible signed-out window, as the Vimeo player does."""
    import package_runtime

    options = {"chromium_sandbox": True} if package_runtime.ROOT else {}
    return await chromium.launch(channel=channel, headless=False, **options)


def rendered_threads_post(url, code):
    """Return the post as Chrome or Edge renders its page, or None. The browser only reads the page."""
    import asyncio
    from contextlib import suppress

    try:
        import playwright.async_api as api
    except ImportError:
        return None
    from browser_discovery import DISCOVERY_TIMEOUT, playwright_driver

    async def read():
        async with playwright_driver(api) as driver:
            for channel, name in THREADS_BROWSERS:
                try:
                    browser = await launch_threads_browser(driver.chromium, channel)
                except api.Error:
                    continue
                report("note", f"{name} opened the signed-out Threads post window.")
                break
            else:
                report("note", "No installed Chrome or Edge browser could open the Threads post.")
                return None
            try:
                page = await browser.new_page()
                await page.goto(url, wait_until="commit")
                while True:
                    try:
                        loaded, blocks = await page.evaluate(THREADS_PAGE_DATA)
                    except api.Error:
                        if page.is_closed() or not browser.is_connected():
                            report("note", "The Threads post window was closed.")
                            return None
                        loaded, blocks = False, []  # The document was replaced while it was read.
                    post = threads_post(blocks, code, threads_source)
                    # A copy of the post without its media can come before the full one while the page loads.
                    if post is not None and (loaded or threads_complete(post, threads_source)):
                        return post
                    if loaded:
                        report("note", "The rendered Threads page has no data for this post.")
                        return None
                    await asyncio.sleep(0.25)
            finally:
                with suppress(asyncio.TimeoutError, api.Error):
                    await asyncio.wait_for(browser.close(), 1)

    try:
        return asyncio.run(asyncio.wait_for(read(), DISCOVERY_TIMEOUT))
    except asyncio.TimeoutError:
        report("note", f"The browser did not supply the Threads post within {DISCOVERY_TIMEOUT} seconds.")
    except (api.Error, OSError, ValueError) as error:
        report("note", f"The browser could not read the Threads post: {display_label(str(error))[:200]}")
    return None


def discover_threads(url, html):
    """Return the post's titles, from the rendered page when a browser opens, else from the static page html."""
    code = threads_code(url)
    report("stage", "Opening the Threads post in a signed-out browser window.", stage="Browser discovery")
    post = rendered_threads_post(url, code)
    candidates = threads_candidates(post, url) if post is not None else []
    if not candidates:
        # The rendered page may hold only a copy of the post without its media; the static page may not.
        report("note", THREADS_FALLBACK)
        if (static := threads_post(threads_blocks(html), code, threads_source)) is not None:
            post = static
        if post is None:
            report("note", "The Threads page has no data for this post.")
            return []
        candidates = threads_candidates(post, url)
    if not candidates:
        report("note", "This Threads post has no video.")
    return candidates


def page_playback(page):
    context = page.playback or Playback()
    policy = header_referrer_policy(",".join(page.headers.get_all("Referrer-Policy", [])))
    return replace(context, page=page.url, referrer_policy=policy or context.referrer_policy)


def site_video(site, page, html, *, target=None):
    target = target or page.url
    parts = urlsplit(target)
    playback = None
    if site == "Reddit":
        video_id = post_id(site, target)
        player = PublishedPlayer(site, video_id)
        player.feed(html)
        source_page = page
        if not player.url:
            embed_url = parts._replace(scheme="https", netloc="embed.reddit.com", query="", fragment="").geturl()
            report("note", "Checking Reddit's public embedded player for this post.")
            try:
                embed = fetch_with_deadline(embed_url)
                if isinstance(embed, FetchedPage) and urlsplit(embed.url).netloc == "embed.reddit.com":
                    body = decode_content(embed.body, ",".join(embed.headers.get_all("Content-Encoding", [])))
                    player = PublishedPlayer(site, video_id)
                    player.feed(decode_html(body, embed.headers.get_content_charset()))
                    source_page = embed
            except HTTPError as error:
                error.close()
                report("note", f"Reddit's embed returned HTTP {error.code}. Checking the post with yt-dlp.")
            except (OSError, HTTPException, EOFError, zlib.error, AssertionError, ValueError) as error:
                report("note", f"Could not read Reddit's embed ({error}). Checking the post with yt-dlp.")
        if player.url:
            return Candidate(player.url, "HLS", "Reddit video", playback=page_playback(source_page))
    elif site == "Vimeo":
        from vimeo_player import discover_vimeo

        embedded = parts.netloc.lower() == "player.vimeo.com"
        video_id = vimeo_video_id(target)
        if source := discover_vimeo(target, video_id):
            return source
        if not embedded:
            player = PublishedPlayer(site, video_id)
            player.feed(html)
            if player.url:
                target = player.url
                playback = page_playback(page)
    return Candidate(target, "Site video", f"{site} video", playback=playback)


def discover_page(url, result, retry_unfiltered=prompt_retry_unfiltered):
    """Return the page's titles and its own title, or None. The page stays in memory; nothing is saved."""
    from download_video import DownloadError, discover_post_entries, group_static_candidates

    try:
        body = decode_content(result.body, ",".join(result.headers.get_all("Content-Encoding", [])))
    except (OSError, EOFError, ValueError, zlib.error) as error:
        report("error", f"HTTP content decoding failed: {error}", code="http-error")
        return None
    try:
        html = decode_html(body, result.headers.get_content_charset())
    except (AssertionError, ValueError) as error:
        report("error", f"Could not read the page: {display_label(str(error))}", code="unexpected")
        return None
    title = page_title(html)
    target = post_target(url, result.url)
    if site := post_site(target):
        report("stage", f"Looking up the video identified by this {site} page.", stage="Site discovery")
        if site == "Threads":
            return discover_threads(target, html), title
        try:
            source = site_video(site, result, html, target=target)
            candidates = (discover_post_entries(source, site)
                          if source.kind == "Site video" and site in POST_EXTRACTORS else [source])
            return candidates, title
        except HTTPError as error:
            error.close()
            report("error", f"{site} player returned HTTP {error.code}.", code="http-error")
        except (DownloadError, OSError, HTTPException, EOFError, zlib.error, ValueError, AssertionError) as error:
            default = "network" if isinstance(error, (OSError, HTTPException)) else "unexpected"
            report("error", f"Could not read the {site} player: {error}", code=failure_code(error, default))
        return None

    report("stage", "Inspecting the page for media", stage="Static discovery")
    ad_filter = AdFilter()
    try:
        playback = page_playback(result)
        candidates = discover(html, result.url, playback=playback, ad_filter=ad_filter)
    except (AssertionError, ValueError) as error:
        report("error", f"Static discovery failed while reading the page: {display_label(str(error))}",
               code="unexpected")
        return None
    if candidates:
        candidates = group_static_candidates(candidates, playback, ad_filter=ad_filter)
    if candidates:
        if ad_filter.matched:
            report("note", "Filtered likely ads from the static sources")
        report("note", "Static candidates:")
    elif watch_url := youtube_watch_url(result.url):
        report("note", "No static media source found. Using yt-dlp's YouTube extractor for this video.")
        candidates = [Candidate(watch_url, "YouTube", "YouTube watch page")]
    else:
        reason = "no eligible sources after filtering likely ads" if ad_filter.matched else "no HLS or MP4 sources"
        report("stage", f"Static discovery found {reason}. Checking the player in Chromium...",
               stage="Browser discovery")
        candidates = browser_candidates(url, ad_filter, retry_unfiltered)
        if candidates is None:
            return None
        report("note", "Browser candidates:")
    return candidates, title


def candidate_label(candidate):
    filename = unquote(urlsplit(candidate.url).path.rsplit("/", 1)[-1])
    return candidate.label or display_label(filename) or "Media source"


def chosen_title(candidate) -> str:
    """Return the title text the chooser showed for candidate, for naming its video.

    An unlabeled title is listed by its file name. Its stem names the video
    unless it only names a playlist or an identifier.
    """
    if candidate.label:
        return candidate.label
    stem = url_stem(candidate.url)
    return "" if generic_stem(stem) else stem


def select_candidate(candidates, *, confirm_single=False):
    numbered = confirm_single or len(candidates) > 1
    for index, candidate in enumerate(candidates, 1):
        label = candidate_label(candidate)
        number = f"{index}. " if numbered else ""
        print(f"  {number}[{candidate.kind}] {label}: {candidate.url}")
    if not numbered:
        return candidates[0] if candidates else None
    while True:
        try:
            choice = input(f"Choose a title (1-{len(candidates)}, or Q to cancel): ").strip().lower()
        except EOFError:
            return None
        if choice == "q":
            return None
        if choice.isascii() and choice.isdecimal() and len(choice) <= len(str(len(candidates))):
            index = int(choice) - 1
            if 0 <= index < len(candidates):
                return candidates[index]
        print("Enter one of the listed numbers, or Q to cancel.")


@browser_downloads()
def run(url, choose=select_candidate, retry_unfiltered=prompt_retry_unfiltered) -> int:
    started = datetime.now()
    try:
        url = http_url(url.strip())
    except ValueError:
        report("error", "Input error: Enter a complete HTTP or HTTPS URL.", stage="URL entry", code="invalid-url")
        return 1

    report("stage", f"Fetching {url}", stage="Page retrieval")
    try:
        result = fetch_with_deadline(url)
    except HTTPError as error:
        error.close()
        report("error", f"Page retrieval failed: HTTP {error.code} returned for {error.url}", code="http-error")
        return 1
    except zlib.error as error:
        report("error", f"HTTP content decoding failed: {error}", code="http-error")
        return 1
    except (OSError, HTTPException, ValueError) as error:
        # A ValueError here means the server answered with something other
        # than a usable page or media response.
        report("error", f"Page retrieval failed: {error}", code="http-error" if isinstance(error, ValueError) else "network")
        return 1

    if isinstance(result, Candidate):
        report("note", f"Final URL: {result.url}")
        report("note", f"Direct media ({result.kind}): {result.url}", input="direct media")
    else:
        report("note", f"Final URL: {result.url}", input="page")
    try:
        folder = create_work_folder()
    except OSError as error:
        report("error", f"Could not create the download folder: {error}", stage="Output folder", code="output-folder")
        return 1
    try:
        return download_title(url, result, folder, started, choose, retry_unfiltered)
    finally:
        # Only the finished video stays. Partial downloads go with the work folder.
        remove_work_folder(folder, attempts=20)


def download_title(url, result, folder, started, choose, retry_unfiltered) -> int:
    from download_video import DownloadError, download

    title = ""
    candidates = []
    if isinstance(result, Candidate):
        selected = result
    else:
        discovery = discover_page(url, result, retry_unfiltered)
        if discovery is None:
            return 1
        candidates, title = discovery
    confirm_single = False
    while True:
        if not isinstance(result, Candidate):
            if not candidates:
                report("error", "No downloadable title found.", code="no-media")
                return 1
            report("stage", f"Stream found ({len(candidates)} title{'s' if len(candidates) != 1 else ''})",
                   stage="Title selection")
            selected = choose(candidates, confirm_single=True) if confirm_single else choose(candidates)
            if selected is None:
                report("cancelled", "Download cancelled.")
                return 1
            selection = "Automatically selected" if len(candidates) == 1 and not confirm_single else "Selected title"
            report("note", f"{selection}: {candidate_label(selected)}")
        report("stage", f"Downloading from {selected.url}", stage="Preparing download")
        try:
            formats, video, extractor_title = download(selected, folder)
            break
        except KeyboardInterrupt:
            report("cancelled", "\nDownload interrupted. Run incomplete.")
            return 1
        except (DownloadError, OSError) as error:
            ad_filter = selected.ad_filter
            if not ad_filter or not any(ad_filter.rejected_root(option.url, option.playback)
                                        for option in (selected, *selected.alternatives)):
                report("error", f"Download failed: {error}\nRun incomplete.", code=failure_code(error, "download-failed"))
                return 1
        report("note", "The selected source redirected to a likely ad.")
        remaining = []
        for item in candidates:
            options = [option for option in (item, *item.alternatives)
                       if not ad_filter.rejected_root(option.url, option.playback)]
            if options:
                remaining.append(replace(options[0], label=item.label, alternatives=tuple(options[1:])))
        confirm_single = len(candidates) > 1 or confirm_single
        candidates = remaining
        release_unused_browsers(candidates)
        if not candidates:
            report("stage", "Checking the player for another source...", stage="Browser discovery")
            candidates = browser_candidates(url, ad_filter, retry_unfiltered)
            if candidates is None:
                return 1
    chose = len(candidates) > 1 or confirm_single
    direct = isinstance(result, Candidate)
    stem = file_title(
        started=started,
        extractor_title=extractor_title if selected.kind in {"Site video", "YouTube"} else "",
        # Among several titles, an unlabeled one is known by the file name the chooser showed.
        # A single title the user only confirmed keeps the page title, as when it is chosen automatically.
        chosen_label=(chosen_title(selected) if len(candidates) > 1 else selected.label) if chose else "",
        page_title=selected.page_title or title,
        single_label="" if chose else selected.label,
        direct_file_name=result.file_name if direct else "",
        # Last, the media file's own name: Holiday.mp4, but not master.m3u8. A post's URL names no file.
        direct_url=result.url if direct else "" if selected.kind in {"Site video", "YouTube"} else selected.url,
    )
    if video.suffix and stem.lower().endswith(video.suffix.lower()) and len(stem) > len(video.suffix):
        # A title that is a file name, as Internet Archive gives, already ends in the saved extension.
        stem = stem[:-len(video.suffix)].rstrip(" .") or stem
    try:
        saved = claim_name(video, folder.parent, stem, video.suffix)
    except OSError as error:
        report("error", f"Could not save the video in {folder.parent}: {error}\nRun incomplete.",
               stage="Output folder", code="output-folder")
        return 1
    report("success", f"Selected formats: {display_label(formats)}\nSaved video: {saved}", path=str(saved))
    return 0


def main() -> int:
    print("Video Fetch")
    try:
        url = input("Paste a video page or direct media URL and press Enter: ")
    except EOFError:
        url = ""
    return run(url)


if __name__ == "__main__":
    sys.stdout.reconfigure(errors="backslashreplace")
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print("\nVideo Fetch was cancelled.")
        sys.exit(1)
