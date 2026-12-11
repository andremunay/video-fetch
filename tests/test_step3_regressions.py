"""Step 3 regressions using short, generated media and real HTTP responses."""

import asyncio
from collections import Counter
from contextlib import redirect_stdout
from contextvars import copy_context
from email.message import Message
import gzip
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.util import find_spec
from io import StringIO
import json
from pathlib import Path
import shutil
import socket
import subprocess
from tempfile import TemporaryDirectory
from textwrap import dedent
from threading import Event, Thread
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

from browser_discovery import BrowserDiscoveryError, discover_browser
import download_video
from download_video import DownloadError, download, group_static_candidates, relayed, stream_metadata
from hls_body import MAX_MANIFEST_BYTES
from playback import Playback
from step3_fixture import SEPARATE, generate
import video_fetch
from video_fetch import Candidate, discover, discover_page, fetch, select_candidate


HLS = "application/vnd.apple.mpegurl"


def ffmpeg_cannot_write_encrypted_hls():
    """Return why the ffmpeg on PATH cannot write AES-128 HLS with -hls_key_info_file, or None if it can.

    That needs the hls muxer and the crypto output protocol. Builds limited to
    what the app plays, like the Mac app's LGPL ffmpeg, leave the muxer out.
    """
    try:
        muxers = subprocess.run(["ffmpeg", "-hide_banner", "-muxers"], capture_output=True, text=True,
                                stdin=subprocess.DEVNULL, timeout=30).stdout
        protocols = subprocess.run(["ffmpeg", "-hide_banner", "-protocols"], capture_output=True, text=True,
                                   stdin=subprocess.DEVNULL, timeout=30).stdout
    except (OSError, subprocess.SubprocessError) as error:
        return f"Could not list FFmpeg's capabilities: {error}"
    if not any(len(fields) > 1 and "E" in fields[0] and fields[1] == "hls"
               for fields in map(str.split, muxers.splitlines())):
        return "This FFmpeg has no hls muxer to write the encrypted fixture"
    _, _, outputs = protocols.partition("Output:")
    if "crypto" not in outputs.split():
        return "This FFmpeg has no crypto output protocol to encrypt the fixture"
    return None


class FixtureHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.server.requests.append((self.command, self.path, self.headers))
        route = self.server.routes.get(self.path)
        if route is None:
            self.send_error(404)
        elif callable(route):
            route(self)
        else:
            self.reply(*route)

    do_HEAD = do_POST = do_GET

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "X-CDN")
        self.end_headers()

    def reply(self, body, mime=HLS, *, headers=None, length=None):
        self.send_response(200)
        self.send_header("Content-Type", mime)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Content-Length", str(len(body) if length is None else length))
        for key, value in (headers or {}).items():
            self.send_header(key, value)
        self.end_headers()
        if self.command != "HEAD":
            try:
                self.wfile.write(body)
            except ConnectionError:
                pass

    def redirect(self, url):
        self.send_response(302)
        self.send_header("Location", url)
        self.end_headers()

    def log_message(self, *args):
        pass


@unittest.skipUnless(all(shutil.which(x) for x in ("yt-dlp", "ffmpeg", "ffprobe")), "Requires yt-dlp and FFmpeg")
class DownloadRegressions(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temporary = TemporaryDirectory()
        cls.addClassCleanup(temporary.cleanup)
        cls.assets = Path(temporary.name)
        generate(cls.assets, "low", "128x72", hls=False)
        generate(cls.assets, "high", "384x216", hls=False)
        generate(cls.assets, "picture", "320x180", audio=False)
        generate(cls.assets, "audio")
        generate(cls.assets, "combined", "320x180")

    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.folder = Path(directory.name)
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), FixtureHandler)
        self.server.routes = {}
        self.server.requests = []
        self.addCleanup(self.server.server_close)
        thread = Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(self.server.shutdown)
        self.origin = f"http://127.0.0.1:{self.server.server_port}"
        self.routes = self.server.routes
        for path in self.assets.glob("*/*"):
            self.routes["/" + path.relative_to(self.assets).as_posix()] = (
                path.read_bytes(), HLS if path.suffix == ".m3u8" else "video/mp4")

    def counts(self):
        return Counter(path for method, path, _ in self.server.requests if method != "HEAD")

    def candidate(self, path, kind="HLS"):
        return Candidate(self.origin + path, kind, playback=Playback(page=self.origin + "/watch"))

    def scan(self):
        if not find_spec("playwright"):
            self.skipTest("Requires Playwright Chromium")
        try:
            return discover_browser(self.origin + "/watch", self.folder / "rendered.dump", timeout=9)
        except BrowserDiscoveryError as error:
            if "Chromium is missing" in str(error):
                self.skipTest(str(error))
            raise

    def output(self, candidate, directory):
        folder = self.folder / directory
        folder.mkdir()
        formats, video = download(candidate, folder)
        info = subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,width,height",
                                        "-of", "json", str(video)])
        streams = json.loads(info)["streams"]
        picture = next(s for s in streams if s["codec_type"] == "video")
        return formats, (picture["width"], picture["height"]), any(s["codec_type"] == "audio" for s in streams)

    def test_mp4_looking_redirect_to_hls_exposes_all_renditions_to_ytdlp(self):
        generate(self.folder, "low-hls", "128x72")
        for path in (self.folder / "low-hls").iterdir():
            self.routes["/low-hls/" + path.name] = (path.read_bytes(), HLS if path.suffix == ".m3u8" else "video/mp4")
        self.routes["/movie.mp4"] = lambda h: h.redirect("/program/master")
        self.routes["/program/master"] = (b"#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=140000,RESOLUTION=128x72\n"
                                          b"/low-hls/index.m3u8\n#EXT-X-STREAM-INF:BANDWIDTH=450000,RESOLUTION=320x180\n"
                                          b"/combined/index.m3u8\n", HLS)
        candidate = self.candidate("/movie.mp4", "MP4")
        with relayed(candidate) as url:
            info = json.loads(subprocess.check_output([
                "yt-dlp", "--ignore-config", "--no-plugin-dirs", "--no-check-formats", "-J", "--", url]))
            self.assertEqual({f["format_id"] for f in info["formats"]}, {"140", "450"})
        self.assertEqual(self.output(candidate, "selected"), ("450", (320, 180), True))

    def test_post_attachment_choice_downloads_only_the_exact_entry(self):
        from progress_window import worker

        plugins = self.folder / "plugins"
        extractor_dir = plugins / "fixture" / "yt_dlp_plugins" / "extractor"
        extractor_dir.mkdir(parents=True)
        fixture = extractor_dir / "post.json"
        (extractor_dir / "fixture_post.py").write_text(dedent(r"""
            import json
            from pathlib import Path
            from yt_dlp.extractor.common import InfoExtractor

            class FixturePostIE(InfoExtractor):
                _VALID_URL = r'https://(?:x\.com|www\.instagram\.com)/.+'
                def _real_extract(self, url):
                    post = json.loads(Path(__file__).with_name("post.json").read_text(encoding="utf-8"))
                    if url.endswith("/video/2") and self.get_param("noplaylist"):
                        return post["entries"][1]
                    return post
            """), encoding="utf-8")
        for site, url, gui in (("X", "https://x.com/example/status/123", False),
                               ("Instagram", "https://www.instagram.com/p/Fix/", True),
                               ("X", "https://x.com/example/status/456", False),
                               ("X", "https://x.com/example/status/123/video/2", False)):
            changed = url.endswith("/456")
            explicit = url.endswith("/video/2")
            with self.subTest(url=url):
                entries = [
                    {"id": "101", "title": "Trailer", "url": self.origin + "/low/clip.mp4"},
                    {"id": "102", "title": "Feature", "url": self.origin + "/high/clip.mp4"},
                    {"id": "103", "title": "Live", "is_live": True, "url": self.origin + "/live.mp4"},
                    {"id": "104", "title": "Upcoming", "live_status": "is_upcoming", "url": self.origin + "/next.mp4"},
                ]
                metadata = {"_type": "playlist", "id": url.strip("/").split("/")[-1], "title": "Post",
                            "extractor": site, "webpage_url": url, "entries": entries}
                fixture.write_text(json.dumps(metadata), encoding="utf-8")
                run_downloader = download_video.run_downloader
                def extractor(args, **kwargs):
                    self.assertEqual(args[-2:], ["--", url])
                    # Substitute only the extractor response. Real yt-dlp
                    # performs listing, filtering, selection and transfer.
                    if changed and "--simulate" not in args:
                        entries[1].update(id="999", url=self.origin + "/replacement.mp4")
                        fixture.write_text(json.dumps(metadata), encoding="utf-8")
                    args = list(args)
                    args[args.index("--use-extractors") + 1] = "FixturePost"
                    return run_downloader([*args[:-2], "--plugin-dirs", str(plugins), *args[-2:]], **kwargs)
                page = video_fetch.FetchedPage(url, Message(), b"<video src='/promo.mp4'></video>")
                capture = StringIO()
                self.server.requests.clear()
                downloads = self.folder / (site + ("-attachment" if explicit else ""))
                with (patch.object(video_fetch, "downloads_folder", return_value=downloads),
                      patch.object(video_fetch, "fetch_with_deadline", return_value=page),
                      patch.object(download_video, "run_downloader", side_effect=extractor), redirect_stdout(capture)):
                    if gui:
                        with patch("sys.stdin", StringIO(json.dumps(url) + "\n1\n")):
                            status = copy_context().run(worker)
                    else:
                        with patch("builtins.input", side_effect=[url] if explicit else [url, "2"]):
                            status = video_fetch.main()
                log = capture.getvalue()
                if changed:
                    self.assertEqual(status, 1, log)
                    self.assertEqual(set(self.counts()), set())
                    self.assertIn("Run incomplete", log)
                    continue
                self.assertEqual(status, 0, log)
                if explicit:
                    self.assertIn("Automatically selected: Feature", log)
                    self.assertNotIn("Trailer", log)
                else:
                    self.assertIn("Trailer", log)
                self.assertIn("Feature", log)
                self.assertNotIn("Upcoming", log)
                self.assertNotIn("Video 3", log)
                self.assertNotIn("Video 4", log)
                self.assertEqual(set(self.counts()), {"/high/clip.mp4"})
                folder, = (downloads / "Video Fetch").iterdir()
                self.assertEqual((folder / "page.dump").read_bytes(), page.body)
                self.assertEqual((folder / "video.mp4").read_bytes(), (self.assets / "high/clip.mp4").read_bytes())

    def test_r1_chunked_mp4_and_hls_fail_or_retry_the_incomplete_payload(self):
        for kind, path, member in (("MP4", "/chunk.mp4", "/chunk.mp4"),
                                   ("HLS", "/combined/index.m3u8", "/combined/index0.m4s")):
            media = (self.assets / ("high/clip.mp4" if kind == "MP4" else "combined/index0.m4s")).read_bytes()
            # The incomplete prefix includes a whole playable movie or fragment.
            padding = 160_000
            media += padding.to_bytes(4, "big") + b"free" + bytes(padding - 8)
            for recover in (False, True):
                with self.subTest(kind=kind, recover=recover):
                    self.server.requests.clear()
                    def chunked(handler):
                        handler.send_response(200)
                        handler.send_header("Content-Type", "video/mp4")
                        handler.send_header("Transfer-Encoding", "chunked")
                        handler.end_headers()
                        good = recover and self.counts()[member] >= (3 if kind == "MP4" else 2)
                        block = media if good else media[:65_536]
                        try:
                            handler.wfile.write(f"{len(block):x}\r\n".encode() + block + b"\r\n")
                            if good:
                                handler.wfile.write(b"0\r\n\r\n")
                        except ConnectionError:
                            pass
                    self.routes[member] = chunked
                    candidate = self.candidate(path, kind)
                    if recover:
                        _, dimensions, _ = self.output(candidate, kind + "-retry")
                        self.assertEqual(dimensions, (384, 216) if kind == "MP4" else (320, 180))
                    else:
                        with self.assertRaisesRegex(DownloadError, "yt-dlp exited"):
                            self.output(candidate, kind + "-exhausted")
                    self.assertGreaterEqual(self.counts()[member], 2)

    def test_r4_truncated_identity_and_gzip_are_rejected_before_grouping_or_rewriting(self):
        low = b"#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=100\n/low.m3u8\n"
        vod = b"#EXTM3U\n#EXTINF:2,\nsegment.ts\n"
        for body, encoding, missing in ((low, "identity", 56), (vod, "identity", 15), (gzip.compress(low), "gzip", 9),
                                        (gzip.compress(vod)[:-4], "gzip", 0)):
            with self.subTest(encoding=encoding, missing=missing):
                self.routes["/cut.m3u8"] = lambda h: h.reply(body, headers={"Content-Encoding": encoding},
                                                             length=len(body) + missing)
                root, child = self.candidate("/cut.m3u8"), self.candidate("/low.m3u8")
                choices = group_static_candidates([root, child], root.playback)
                self.assertEqual([item.url for item in choices], [root.url, child.url])
                self.assertNotIn(root.url, root.playback.manifests)
                with relayed(choices[0]) as url, self.assertRaises(HTTPError) as caught:
                    urlopen(url)
                self.assertEqual(caught.exception.code, 502)
                caught.exception.close()

    def master(self):
        return (b"#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=100000,RESOLUTION=128x72\nlow.m3u8\n"
                b"#EXT-X-STREAM-INF:BANDWIDTH=500000,RESOLUTION=320x180\n../combined/index.m3u8\n")

    def test_probe_reuse_checks_selected_cookies_at_redirect_destination(self):
        self.routes["/child.m3u8"] = lambda h: h.redirect("/guard/child")
        def child(handler):
            segment = "feature.ts" if "selected=feature" in handler.headers.get("Cookie", "") else "preview.ts"
            handler.reply(f"#EXTM3U\n#EXTINF:2,\n/{segment}\n#EXT-X-ENDLIST\n".encode())
        self.routes["/guard/child"] = child
        self.routes["/feature.ts"] = (b"selected payload", "video/mp2t")
        self.routes["/master.m3u8"] = lambda h: h.reply(
            b"#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=100\n/child.m3u8\n",
            headers={"Set-Cookie": "selected=feature; Path=/guard"})
        # Probe the child independently before learning its parent. Its entry
        # receives the same cookies both times; only the final hop differs.
        choices = [self.candidate(path) for path in ("/child.m3u8", "/master.m3u8")]
        selected, = group_static_candidates(choices, choices[0].playback)
        with relayed(selected) as local:
            with urlopen(local) as master:
                member = master.read().decode().splitlines()[-1]
            with urlopen(member) as child_response:
                segment = child_response.read().decode().splitlines()[-2]
            with urlopen(segment) as payload:
                self.assertEqual(payload.read(), b"selected payload")
        self.assertEqual([h.get("Cookie") for _, p, h in self.server.requests if p == "/guard/child"],
                         [None, "selected=feature"])
        self.assertNotIn("/preview.ts", self.counts())

    def test_redirect_response_policy_reduces_referrer_across_the_remaining_chain(self):
        cdn = self.origin.replace("127.0.0.1", "localhost")
        page = self.origin + "/watch?private=42"
        def redirect(handler, destination, policy):
            handler.send_response(302)
            handler.send_header("Location", destination)
            handler.send_header("Referrer-Policy", policy)
            handler.end_headers()
        for policy, expected in (("unsafe-url, no-referrer, invalid", None), ("origin", self.origin + "/")):
            self.server.requests.clear()
            self.routes["/start.mp4"] = lambda h: redirect(h, cdn + "/hop", policy)
            self.routes["/hop"] = lambda h: redirect(h, self.origin + "/final.mp4", "unsafe-url")
            self.routes["/final.mp4"] = (b"mp4", "video/mp4")
            candidate = Candidate(self.origin + "/start.mp4", "MP4", playback=Playback(page=page, referrer_policy="unsafe-url"))
            with relayed(candidate) as local, urlopen(Request(local, headers={"Range": "bytes=0-2"})) as media:
                self.assertEqual(media.read(), b"mp4")
            self.assertEqual([h.get("Referer") for _, _, h in self.server.requests], [page, expected, expected])
            self.assertEqual([h.get("Range") for _, _, h in self.server.requests], ["bytes=0-2"] * 3)

    def test_slow_probe_does_not_starve_later_same_scope_playlists(self):
        available = Event()
        def slow(handler):
            if available.wait(3):
                handler.reply(b"#EXTM3U\n#EXT-X-ENDLIST\n")
            else:
                handler.send_error(504)
        def fast(handler):
            available.set()
            handler.reply(b"#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=100\n/child.m3u8\n")
        self.routes["/slow.m3u8"] = slow
        self.routes["/fast.m3u8"] = fast
        self.routes["/child.m3u8"] = (b"#EXTM3U\n#EXT-X-ENDLIST\n",)
        choices = [self.candidate(path) for path in ("/slow.m3u8", "/fast.m3u8", "/child.m3u8")]
        with patch("download_video.RETRIEVAL_TIMEOUT", 2):
            slow_title, fast_title = group_static_candidates(choices, choices[0].playback)
        self.assertIn(slow_title.url, slow_title.playback.manifests)
        self.assertEqual(fast_title.kind, "HLS master")

    def test_cold_and_cached_head_describe_rewritten_get(self):
        # Mixed endings and a UTF-8 BOM must work on memory and disk spools.
        playlist = b"\xef\xbb\xbf#EXTM3U\r\n#EXTINF:1,\rasset.ts\n#EXT-X-ENDLIST"
        for encoding in ("identity", "gzip"):
            self.server.requests.clear()
            wire = gzip.compress(playlist) if encoding == "gzip" else playlist
            def one_use(handler):
                if self.counts()[handler.path] > 1:
                    handler.send_error(403)
                else:
                    handler.reply(wire, headers={"Content-Encoding": encoding, "Accept-Ranges": "bytes"})
            self.routes["/cold.m3u8"] = one_use
            with relayed(self.candidate("/cold.m3u8")) as local:
                with urlopen(Request(local, method="HEAD")) as cold:
                    for field in ("Content-Length", "Content-Encoding", "Accept-Ranges", "Transfer-Encoding"):
                        self.assertIsNone(cold.headers.get(field))
                self.assertEqual(self.counts()["/cold.m3u8"], 0)
                with urlopen(local) as response:
                    body = response.read()
                    self.assertEqual(int(response.headers["Content-Length"]), len(body))
                    self.assertTrue(body.startswith(b"#EXTM3U\r\n#EXTINF:1,\rhttp"))
                    self.assertTrue(body.endswith(b"\n#EXT-X-ENDLIST"))
                with urlopen(Request(local, method="HEAD")) as cached:
                    self.assertEqual(cached.read(), b"")
                    self.assertEqual(int(cached.headers["Content-Length"]), len(body))
                    self.assertIsNone(cached.headers.get("Content-Encoding"))
            self.assertEqual(self.counts()["/cold.m3u8"], 1)

    def test_fetch_only_sources_retain_the_effective_frame_referrer_policy(self):
        cdn = self.origin.replace("127.0.0.1", "localhost")
        cases = {"watch": "no-referrer-when-downgrade", "private": "same-origin", "full": "unsafe-url",
                 "legacy-full": "always", "legacy-origin": "origin-when-crossorigin", "legacy-never": "never",
                 "legacy-default": "default"}
        for name, policy in cases.items():
            frames = "".join(f'<iframe src="/{other}?ticket=42"></iframe>' for other in cases if other != "watch")
            meta = f'<meta name="referrer" content="{policy}">' if name.startswith("legacy-") else ""
            dom = f'<a href="{cdn}/{name}-dom.mp4">{name}</a>'
            html = f'{meta}{dom}<script>fetch("/root-{name}")</script>' + (frames if name == "watch" else "")
            header = "no-referrer" if meta else policy
            self.routes["/" + name + ("" if name == "watch" else "?ticket=42")] = (
                lambda h, body=html.encode(), p=header: h.reply(body, "text/html", headers={"Referrer-Policy": p}))
            self.routes[f"/root-{name}"] = (f"#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=100\n{cdn}/child-{name}\n".encode(),)
            self.routes[f"/child-{name}"] = (b"#EXTM3U\n#EXT-X-ENDLIST\n",)
        choices = {urlsplit(c.url).path: c for c in self.scan()}
        for name, policy in cases.items():
            document = self.origin + "/" + name + ("" if name == "watch" else "?ticket=42")
            expected = (None if policy in {"never", "same-origin"} else self.origin + "/"
                        if policy in {"origin-when-crossorigin", "default"} else document)
            with self.subTest(name=name):
                candidate = choices["/root-" + name]
                with relayed(candidate) as local, urlopen(local) as root:
                    child = root.read().decode().splitlines()[-1]
                    with urlopen(child) as member:
                        member.read()
                self.assertEqual([h.get("Referer") for _, path, h in self.server.requests if path == "/child-" + name],
                                 [expected])
                dom = choices[f"/{name}-dom.mp4"]
                self.assertEqual(dom.playback.request(dom.url, dom.url).get_header("Referer"), expected)

    def test_equivalent_declarations_and_transient_frame_or_link(self):
        static = ('<video title="Feature"><source src="/lo.mp4"><source src="/hi.mp4"></video>'
                  '<script>p.setup({sources:["/hi.mp4","/lo.mp4"],title:"Feature"})</script>')
        candidates = discover(static, self.origin)
        selected, = group_static_candidates(candidates, Playback(page=self.origin))
        self.assertEqual({o.url for o in (selected, *selected.alternatives)}, {self.origin + "/lo.mp4", self.origin + "/hi.mp4"})
        single = '<video src="/same.mp4" title="A"></video><video src="/same.mp4" title="B"></video>'
        self.assertEqual([c.label for c in group_static_candidates(discover(single, self.origin), Playback())], ["A", "B"])
        self.routes["/watch"] = (b"""<body><a id="link" href="/temporary.mp4">Temporary</a>
            <iframe id="gone" src="/old-frame"></iframe><iframe id="next" src="/first-frame"></iframe>
            <video title="Main" preload="none"><source src="/shared.mp4"><source id="old" src="/old.mp4"></video>
            <video id="copy" title="Main" preload="none"><source src="/new.mp4"><source src="/shared.mp4"></video>
            <iframe src="/other-frame"></iframe>
            <script>setTimeout(() => { link.remove(); gone.remove(); next.src='/second-frame';
              old.src=['/new', 'mp4'].join('.'); }, 1500)</script>""", "text/html")
        for name in ("old-frame", "first-frame", "second-frame"):
            self.routes["/" + name] = (f'<a href="/{name}.mp4">{name}</a>'.encode(), "text/html")
        self.routes["/other-frame"] = (b'<video title="Main" preload="none"><source src="/shared.mp4"><source src="/new.mp4"></video>', "text/html")
        choices = self.scan()
        self.assertCountEqual([item.label for item in choices],
                              ["Temporary", "old-frame", "first-frame", "second-frame", "Main", "Main"])
        for item in (c for c in choices if c.label == "Main"):
            self.assertEqual({urlsplit(o.url).path for o in (item, *item.alternatives)}, {"/shared.mp4", "/new.mp4"})

    def test_delayed_essential_headers_survive_while_incidental_context_is_pending(self):
        from playwright.async_api import Request as BrowserRequest
        self.routes["/watch"] = (b'<script>fetch("/root", {headers:{"X-Playback":"feature"}}); fetch("/poster");</script>', "text/html")
        self.routes["/root"] = (b'#EXTM3U\n#EXT-X-SESSION-KEY:METHOD=AES-128,URI="/poster"\n#EXT-X-STREAM-INF:BANDWIDTH=100\n/child\n',)
        self.routes["/poster"] = (b"ancillary", "application/octet-stream")
        self.routes["/child"] = lambda h: h.reply(b"#EXTM3U\n#EXT-X-ENDLIST\n") if h.headers.get("X-Playback") == "feature" else h.send_error(403)
        original = BrowserRequest.all_headers
        waiting = []
        async def delayed(request):
            if request.url.endswith("/poster"):
                waiting.append(request.url)
                await asyncio.sleep(60)
            if request.url.endswith("/root"):
                await asyncio.sleep(2.3)
            return await original(request)
        with patch.object(BrowserRequest, "all_headers", delayed):
            selected, = self.scan()
        self.assertTrue(waiting)
        with relayed(selected) as local, urlopen(local) as root:
            child = root.read().decode().splitlines()[-1]
            with urlopen(child) as response:
                self.assertIn(b"#EXTM3U", response.read())

    def test_f1_config_playlist_titles_and_standalone_setup_alternatives(self):
        config = {"playlist": [{"title": "Feature", "sources": [{"file": "/high/clip.mp4"}]},
                               {"sources": [{"file": "/low/clip.mp4"}], "title": "Trailer"}]}
        page = f"<video data-setup='{json.dumps(config)}'></video>"
        choices = group_static_candidates(discover(page, self.origin), Playback(page=self.origin))
        self.assertEqual([c.label for c in choices], ["Feature", "Trailer"])
        with patch("builtins.input", return_value="2") as prompt:
            selected = select_candidate(choices)
        prompt.assert_called_once()
        self.assertEqual(self.output(selected, "trailer")[1:], ((128, 72), True))
        self.assertNotIn("/high/clip.mp4", self.counts())

        setup = """<script>player.setup({sources: ['/low/clip.mp4', /* best last */
            {src: `/high/clip.mp4`, type: 'video/mp4'}], title: 'Feature'})</script>"""
        choices = group_static_candidates(discover(setup, self.origin), Playback(page=self.origin))
        with patch("builtins.input", side_effect=AssertionError("Unexpected title prompt")):
            feature = select_candidate(choices)
        self.assertEqual(feature.label, "Feature")
        self.assertEqual(self.output(feature, "feature")[1:], ((384, 216), True))

    def test_f6_rendered_player_reorder_and_expansion_keep_distinct_overlapping_elements(self):
        self.routes["/watch"] = (b"""<body><script>
            function player(name, paths) {
                const video = document.createElement('video');
                video.title = name;
                video.preload = 'none';
                for (const path of paths) video.append(source(path));
                document.body.append(video);
                return video;
            }
            function source(path) {
                const s = document.createElement('source');
                s.src = '/' + path + '.mp4';
                return s;
            }
            const feature = player('Feature', ['low/clip','high/clip']);
            player('Trailer', ['low/clip','trailer']);
            setTimeout(() => {
                feature.prepend(feature.lastElementChild);
                feature.append(source('feature-extra'));
            }, 1200);
        </script>""", "text/html")
        choices = self.scan()
        options = {c.label: [urlsplit(x.url).path for x in (c, *c.alternatives)] for c in choices}
        self.assertEqual(len(choices), 2)
        self.assertEqual(options, {"Feature": ["/high/clip.mp4", "/low/clip.mp4", "/feature-extra.mp4"],
                                   "Trailer": ["/low/clip.mp4", "/trailer.mp4"]})

    def test_f2_only_selected_cached_manifest_chain_replays_cookie_sets_and_deletions(self):
        def response(handler, cookies, body=None, redirect=None):
            handler.send_response(302 if redirect else 200)
            if redirect:
                handler.send_header("Location", redirect)
            handler.send_header("Content-Type", HLS)
            for cookie in cookies:
                handler.send_header("Set-Cookie", cookie + "; Path=/combined")
            handler.end_headers()
            if body:
                handler.wfile.write(body)

        master = b"#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=400000,RESOLUTION=320x180\n/child.m3u8\n"
        child = self.routes["/combined/index.m3u8"][0]
        self.routes["/entry.m3u8"] = lambda h: response(h, ["retired=master"], redirect="/master")
        self.routes["/master"] = lambda h: response(h, ["feature=master"], master)
        self.routes["/child.m3u8"] = lambda h: response(h, ["part=hop"], redirect="/combined/index.m3u8")
        self.routes["/combined/index.m3u8"] = lambda h: (
            response(h, ["retired=; Max-Age=0", "stage=child"], child) if self.counts()[h.path] == 1 else h.send_error(403))
        self.routes["/unrelated.m3u8"] = lambda h: response(h, ["feature=other", "unrelated=yes"], b"#EXTM3U\n#EXT-X-ENDLIST\n")
        def guarded(handler, asset):
            cookies = set((handler.headers.get("Cookie") or "").split("; "))
            if cookies == {"feature=master", "part=hop", "stage=child"}:
                handler.reply(*asset)
            else:
                handler.send_error(403)
        for path in ("/combined/init.mp4", "/combined/index0.m4s"):
            asset = self.routes[path]
            self.routes[path] = lambda h, a=asset: guarded(h, a)
        for name, links in (("only", ["/entry.m3u8"]), ("linked", ["/entry.m3u8", "/child.m3u8", "/unrelated.m3u8"])):
            self.server.requests.clear()
            choices = group_static_candidates([self.candidate(path) for path in links], Playback(page=self.origin))
            self.assertEqual(self.output(choices[0], name)[1:], ((320, 180), True))
            self.assertEqual(self.counts()["/combined/index.m3u8"], 1)
            self.assertTrue(all(not h.get("Cookie") for _, path, h in self.server.requests
                                if path in {"/entry.m3u8", "/master", "/child.m3u8", "/unrelated.m3u8"}))

    def test_f3_rendered_frame_document_policy_and_exact_request_context(self):
        cdn = self.origin.replace("127.0.0.1", "localhost")
        self.routes["/watch"] = (b'<iframe src="/embed"></iframe><iframe src="/private"></iframe><iframe src="/meta"></iframe>',
                                 "text/html")
        self.routes["/embed"] = (f"""<video title="Feature" preload="none"><source src="/lo.mp4"><source src="/hi.mp4"></video>
            <a href="{cdn}/origin.mp4">CDN</a>""".encode(), "text/html")
        self.routes["/private"] = lambda h: h.reply(f'<a href="{cdn}/private.mp4">Private</a>'.encode(),
                                                    "text/html", headers={"Referrer-Policy": "no-referrer"})
        self.routes["/meta"] = (b"""<meta name="referrer" content="origin">
            <iframe srcdoc="<a href='/nested.mp4'>Nested</a>"></iframe>""", "text/html")
        def guard(path, referrer, asset):
            self.routes[path] = lambda h: h.reply(*asset) if h.headers.get("Referer") == referrer else h.send_error(403)
        guard("/lo.mp4", self.origin + "/embed", self.routes["/low/clip.mp4"])
        guard("/hi.mp4", self.origin + "/embed", self.routes["/high/clip.mp4"])
        guard("/origin.mp4", self.origin + "/", self.routes["/low/clip.mp4"])
        guard("/private.mp4", None, self.routes["/low/clip.mp4"])
        guard("/nested.mp4", self.origin + "/", self.routes["/low/clip.mp4"])
        choices = {c.label: c for c in self.scan()}
        self.assertFalse({"/lo.mp4", "/hi.mp4", "/origin.mp4", "/private.mp4"} & self.counts().keys())
        self.assertEqual(self.output(choices["Feature"], "embed")[1:], ((384, 216), True))
        for name in ("CDN", "Private", "Nested"):
            with relayed(choices[name]) as local, urlopen(local) as response:
                self.assertEqual(response.read(), self.routes["/low/clip.mp4"][0])
        exact = choices["Private"]
        exact.playback.remember(exact.url, {"Referer": self.origin + "/exact"})
        self.assertEqual(exact.playback.request(exact.url, exact.url).get_header("Referer"), self.origin + "/exact")

    def test_s1_static_response_and_element_policies_scope_playlist_redirects(self):
        page = "/watch?private=page-token"
        final = "/embed?private=final-token"
        self.routes[page] = lambda h: h.redirect(final)
        self.routes[final] = lambda h: h.reply(b"""
            <a href="/private.m3u8">Private</a>
            <a href="/allowed.m3u8" referrerpolicy="unsafe-url">Allowed</a>
            """, "text/html", headers={"Referrer-Policy": "origin, No-Referrer, future-policy"})
        cdn = self.origin.replace("127.0.0.1", "localhost")
        self.routes["/private.m3u8"] = lambda h: h.redirect(cdn + "/combined/index.m3u8")
        self.routes["/allowed.m3u8"] = (b"#EXTM3U\n#EXT-X-ENDLIST\n",)

        url = self.origin + page + "#position"
        with patch("video_fetch.downloads_folder", return_value=self.folder):
            choices, folder = discover_page(url, fetch(url))
        self.assertIn(b"/private.m3u8", (folder / "page.dump").read_bytes())
        private = next(candidate for candidate in choices if candidate.label == "Private")
        self.assertEqual(self.output(private, "private")[1:], ((320, 180), True))
        for path, expected in (("/private.m3u8", None), ("/combined/index.m3u8", None),
                               ("/combined/init.mp4", None), ("/combined/index0.m4s", None),
                               ("/allowed.m3u8", self.origin + final)):
            referrers = [headers.get("Referer") for _, req, headers in self.server.requests if req == path]
            self.assertGreater(len(referrers), 0, path)
            self.assertEqual(set(referrers), {expected}, path)

    def test_s1_static_meta_and_link_policies_preserve_redirected_player_alternatives(self):
        page = "/watch?private=token"
        self.routes[page] = lambda h: h.reply(b"""
            <meta name="referrer" content=" origin ">
            <meta name="referrer" content="unrecognized-policy">
            <video title="Feature"><source src="/feature.m3u8"><source src="/low/clip.mp4"></video>
            <a href="/combined/index.m3u8" referrerpolicy="unsafe-url" rel="noopener NoReferrer">Alias</a>
            <link href="/full.mp4" title="Full referrer" referrerpolicy="unsafe-url">
            """, "text/html", headers={"Referrer-Policy": "no-referrer"})
        self.routes["/feature.m3u8"] = lambda h: h.redirect("/combined/index.m3u8")
        self.routes["/full.mp4"] = self.routes["/low/clip.mp4"]

        url = self.origin + page
        with patch("video_fetch.downloads_folder", return_value=self.folder):
            choices, _ = discover_page(url, fetch(url))
        choices = {candidate.label: candidate for candidate in choices}
        self.assertEqual(self.output(choices["Feature"], "feature")[1:], ((320, 180), True))
        self.assertEqual(self.output(choices["Full referrer"], "full")[1:], ((128, 72), True))
        origin = self.origin + "/"
        for path, expected in (("/feature.m3u8", {origin}), ("/combined/index.m3u8", {origin, None}),
                               ("/low/clip.mp4", {origin}), ("/combined/index0.m4s", {origin}),
                               ("/full.mp4", {url})):
            referrers = {headers.get("Referer") for _, req, headers in self.server.requests if req == path}
            self.assertEqual(referrers, expected, path)

    def test_s1_static_child_link_capture_requires_the_selected_masters_policy(self):
        page = "/watch?private=token"
        self.routes[page] = (b"""
            <a href="/master.m3u8" referrerpolicy="unsafe-url" rel="noreferrer">Private</a>
            <a href="/child.m3u8" referrerpolicy="unsafe-url">Child</a>
            """, "text/html")
        self.routes["/master.m3u8"] = (
            b"#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=400000,RESOLUTION=320x180\n/child.m3u8\n",)
        private = self.routes["/combined/index.m3u8"][0]
        public = private.replace(b"init.mp4", b"wrong-init.mp4")
        self.routes["/child.m3u8"] = lambda h: h.redirect("/combined/index.m3u8")

        def child(handler):
            if handler.headers.get("Referer"):
                handler.reply(public, headers={"Set-Cookie": "visibility=public; Path=/combined"})
            else:
                handler.reply(private, headers={"Set-Cookie": "visibility=private; Path=/combined"})

        self.routes["/combined/index.m3u8"] = child

        url = self.origin + page
        with patch("video_fetch.downloads_folder", return_value=self.folder):
            (selected,), _ = discover_page(url, fetch(url))
        self.assertEqual(self.output(selected, "master")[1:], ((320, 180), True))
        for path in ("/child.m3u8", "/combined/index.m3u8"):
            self.assertEqual([headers.get("Referer") for method, req, headers in self.server.requests
                              if req == path and method == "GET"], [url, None], path)
        for path in ("/master.m3u8", "/combined/init.mp4", "/combined/index0.m4s"):
            self.assertEqual({headers.get("Referer") for _, req, headers in self.server.requests if req == path},
                             {None}, path)
        self.assertNotIn("/combined/wrong-init.mp4", self.counts())
        self.assertEqual({headers.get("Cookie") for _, req, headers in self.server.requests
                          if req == "/combined/index0.m4s"}, {"visibility=private"})

    def test_f4_f5_public_master_scopes_sibling_context_to_video_and_audio_on_each_destination(self):
        for case, destination in (("same", self.origin), ("cdn", self.origin.replace("127.0.0.1", "localhost"))):
            with self.subTest(case=case):
                master = SEPARATE.replace(b'URI="audio/', f'URI="{destination}/audio/'.encode())
                master = master.replace(b"picture/index", f"{destination}/picture/index".encode())
                low = f"#EXT-X-STREAM-INF:BANDWIDTH=90000,RESOLUTION=128x72\n{destination}/observed\n".encode()
                self.routes["/master"] = (master.replace(b"#EXTM3U\n", b"#EXTM3U\n" + low),)
                self.routes["/observed"] = (b"#EXTM3U\n#EXT-X-ENDLIST\n",)
                self.routes["/watch"] = (f"""<script>(async () => {{
                    await (await fetch('/master', {{headers: {{'X-Master': 'main'}}}})).text();
                    await (await fetch('{destination}/observed', {{headers: {{'X-CDN': 'ticket'}}}})).text();
                }})()</script>""".encode(), "text/html")
                for path in ("/picture/index.m3u8", "/audio/index.m3u8"):
                    asset = (self.assets / path[1:]).read_bytes()
                    self.routes[path] = lambda h, body=asset: h.reply(body) if (
                        h.headers.get("X-CDN") == "ticket"
                        and h.headers.get("X-Master") == ("main" if case == "same" else None)
                    ) else h.send_error(403)
                selected, = self.scan()
                self.assertEqual(self.output(selected, case)[1:], ((320, 180), True))

    def test_f7_opaque_fragment_suffixes_do_not_hide_the_best_hls_format(self):
        master = self.routes["/combined/index.m3u8"][0]
        for suffix in ("", ".bin"):
            with self.subTest(suffix=suffix):
                for original, name in (("init.mp4", "init"), ("index0.m4s", "payload")):
                    self.routes["/opaque/" + name + suffix] = self.routes["/combined/" + original]
                self.routes["/opaque/index.m3u8"] = (
                    master.replace(b"init.mp4", ("init" + suffix).encode()).replace(b"index0.m4s", ("payload" + suffix).encode()),)
                html = '<video><source src="/low/clip.mp4"><source src="/opaque/index.m3u8"></video>'
                selected, = group_static_candidates(discover(html, self.origin), Playback(page=self.origin))
                self.assertEqual(self.output(selected, "opaque" + suffix)[1:], ((320, 180), True))

    def test_f8_equal_dimensions_and_frame_rate_use_media_stream_bitrate(self):
        low = self.folder / "small.mp4"
        subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i", "color=size=320x180:rate=12",
                        "-i", str(self.assets / "low/clip.mp4"), "-map", "0:v", "-map", "1:a", "-c:v", "libx264",
                        "-c:a", "copy", "-t", "2", "-movflags", "+faststart", str(low)], check=True)
        self.routes["/small.mp4"] = (low.read_bytes(), "video/mp4")
        html = '<video><source src="/combined/index.m3u8"><source src="/small.mp4"></video>'
        selected, = group_static_candidates(discover(html, self.origin), Playback(page=self.origin))
        hls, mp4 = (stream_metadata(shutil.which("ffprobe"), item.url, item.kind) for item in (selected, *selected.alternatives))
        for field in ("width", "height", "fps"):
            self.assertEqual(hls[field], mp4[field])
        self.assertGreater(hls["tbr"], mp4["tbr"])
        format_id, dimensions, audio = self.output(selected, "higher-rate")
        self.assertEqual((dimensions, audio), ((320, 180), True))
        self.assertTrue(format_id.startswith("1-"), format_id)

    def test_r3_one_use_redirected_static_and_direct_master_select_best_last(self):
        self.routes["/entry.m3u8"] = lambda h: h.redirect("/final/master")
        self.routes["/final/low.m3u8"] = (b"#EXTM3U\n#EXT-X-ENDLIST\n",)
        for mode in ("static", "single", "direct"):
            self.server.requests.clear()
            def one_use(handler):
                if self.counts()["/final/master"] == 1:
                    handler.reply(self.master())
                else:
                    handler.send_error(403)
            self.routes["/final/master"] = one_use
            if mode != "direct":
                root = self.candidate("/entry.m3u8")
                choices = [root, self.candidate("/final/low.m3u8")] if mode == "static" else [root]
                selected, = group_static_candidates(choices, root.playback)
            else:
                selected = fetch(self.origin + "/entry.m3u8")
            _, dimensions, audio = self.output(selected, mode)
            self.assertEqual((dimensions, audio, self.counts()["/final/master"]), ((320, 180), True, 1))

    def test_r3_browser_post_master_preserves_context_and_relative_base(self):
        self.routes["/watch"] = (b"<script>fetch('/final/master', {method:'POST',headers:{'X-Player':'yes'}})"
                                 b".then(r=>r.text())</script>", "text/html")
        self.routes["/final/master"] = lambda h: h.reply(self.master()) if h.command == "POST" else h.send_error(403)
        asset = self.routes["/combined/index.m3u8"]
        def child(handler):
            if handler.headers.get("X-Player") == "yes":
                handler.reply(*asset)
            else:
                handler.send_error(403)
        self.routes["/combined/index.m3u8"] = child
        selected, = self.scan()
        _, dimensions, audio = self.output(selected, "post")
        self.assertEqual((dimensions, audio), ((320, 180), True))
        self.assertEqual([method for method, path, _ in self.server.requests if path == "/final/master"], ["POST"])

    def test_r8_long_signed_vod_is_bounded_during_discovery_and_complete_during_download(self):
        original = self.routes["/combined/index.m3u8"][0]
        signed = original.replace(b"index0.m4s", b"index0.m4s?ticket=tail%2B1")
        padding = b"# provider metadata\n" * (MAX_MANIFEST_BYTES // 19 + 1)
        expanded = signed.replace(b"#EXTM3U\n", b"#EXTM3U\n" + padding)
        self.assertGreater(len(expanded), MAX_MANIFEST_BYTES)
        self.routes["/combined/index0.m4s?ticket=tail%2B1"] = self.routes["/combined/index0.m4s"]
        for encoding in ("identity", "gzip"):
            body = gzip.compress(expanded) if encoding == "gzip" else expanded
            self.routes["/combined/index.m3u8?sig=A"] = lambda h: h.reply(body, headers={"Content-Encoding": encoding})
            root = self.candidate("/combined/index.m3u8?sig=A")
            candidate, _ = group_static_candidates([root, self.candidate("/low/clip.mp4", "MP4")], root.playback)
            self.assertNotIn(root.url, root.playback.manifests)
            with relayed(candidate) as url, urlopen(url) as response:
                self.assertTrue(response.read().endswith(b"#EXT-X-ENDLIST\n"))
            self.routes["/large-master.m3u8"] = (
                b"#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=500000,RESOLUTION=320x180\n/combined/index.m3u8?sig=A\n",)
            self.server.requests.clear()
            self.assertEqual(self.output(self.candidate("/large-master.m3u8"), encoding)[1:], ((320, 180), True))
            self.assertEqual(self.counts()["/combined/index0.m4s?ticket=tail%2B1"], 1)
            video, = (self.folder / encoding).glob("video.*")
            duration = subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                                                "-of", "csv=p=0", str(video)])
            self.assertAlmostEqual(float(duration), 2, delta=0.25)

    def test_r5_variable_audio_group_merges_same_streams_as_literal_master(self):
        literal = SEPARATE.replace(b'URI="audio/', b'URI="/audio/').replace(b"picture/index", b"/picture/index")
        variable = literal.replace(b"#EXTM3U\n", b'#EXTM3U\n#EXT-X-DEFINE:QUERYPARAM="group"\n'
                                                  b'#EXT-X-DEFINE:NAME="audio_id",VALUE="{$group}"\n')
        variable = variable.replace(b'GROUP-ID="sound"', b'GROUP-ID="{$group}"')
        variable = variable.replace(b'AUDIO="sound"', b'AUDIO="{$audio_id}"')
        self.routes["/split-master"] = (literal,)
        self.routes["/variable?group=sound"] = (variable,)
        for tag, path in (("literal", "/split-master"), ("variable", "/variable?group=sound")):
            formats, dimensions, audio = self.output(self.candidate(path), tag)
            self.assertEqual((dimensions, audio), ((320, 180), True))
            self.assertIn("sound-English", formats)
        for stream in ("v", "a"):
            def packets(tag):
                video, = (self.folder / tag).glob("video.*")
                return subprocess.check_output(["ffprobe", "-v", "error", "-select_streams", stream, "-show_packets",
                                                "-show_entries", "packet=data_hash", "-show_data_hash", "sha256",
                                                "-of", "csv=p=0", str(video)])
            self.assertEqual(packets("literal"), packets("variable"))

    def test_r2_one_player_offers_ranked_formats_and_separate_players_keep_their_identity(self):
        low, high = "/low/clip.mp4", "/high/clip.mp4"
        def player(*paths):
            return '<video title="Feature">' + "".join(f'<source src="{p}">' for p in paths) + "</video>"
        self.routes["/adaptive.m3u8"] = (self.master(),)
        self.routes["/low.m3u8"] = (b"#EXTM3U\n#EXT-X-ENDLIST\n",)
        for name, html, dimensions in (("mp4", player(low, high), (384, 216)),
                                      ("mixed", player(low, "/combined/index.m3u8"), (320, 180)),
                                      ("master", player("/adaptive.m3u8", low), (320, 180))):
            candidates = group_static_candidates(discover(html, self.origin), Playback(page=self.origin))
            with patch("builtins.input", side_effect=AssertionError("Unexpected title prompt")):
                selected = select_candidate(candidates)
            self.assertEqual(self.output(selected, name)[1:], (dimensions, True))
        distinct = group_static_candidates(discover(player(low) + player(high), self.origin), Playback(page=self.origin))
        self.assertEqual([c.url for c in distinct], [self.origin + low, self.origin + high])
        self.server.requests.clear()
        with patch("builtins.input", return_value="2") as prompt:
            selected = select_candidate(distinct)
        prompt.assert_called_once()
        self.assertEqual(self.output(selected, "second-title")[1:], ((384, 216), True))
        self.assertNotIn(low, self.counts())
        markup = json.dumps(player(low, high))
        self.routes["/watch"] = (f"<body><script>document.body.innerHTML = {markup}</script>".encode(), "text/html")
        rendered, = self.scan()
        self.assertEqual({rendered.url, *(c.url for c in rendered.alternatives)}, {self.origin + low, self.origin + high})

    def test_r7_initialization_only_fails_and_one_decoded_frame_succeeds(self):
        one = self.folder / "frame.mp4"
        subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i", "color=size=128x72",
                        "-frames:v", "1", "-c:v", "libx264", str(one)], check=True)
        self.routes["/one.mp4"] = (one.read_bytes(), "video/mp4")
        with self.assertRaisesRegex(DownloadError, "decode a video frame"):
            self.output(self.candidate("/picture/init.mp4", "MP4"), "empty")
        self.assertEqual(self.output(self.candidate("/one.mp4", "MP4"), "one")[1:], ((128, 72), False))

    def test_r6_only_sibling_renditions_on_the_selected_cdn_share_context(self):
        cdn = self.origin.replace("127.0.0.1", "localhost")
        third = ThreadingHTTPServer(("127.0.0.1", 0), FixtureHandler)
        self.addCleanup(third.server_close)
        third.requests = []
        third.routes = {"/redirected": self.routes["/combined/index0.m4s"]}
        thread = Thread(target=third.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(third.shutdown)
        for title in ("feature", "preview"):
            self.routes["/" + title + ".m3u8"] = ((
                "#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=100000,RESOLUTION=128x72\n" + cdn + "/" + title + "-low\n"
                "#EXT-X-STREAM-INF:BANDWIDTH=500000,RESOLUTION=320x180\n" + cdn + "/" + title + "-high\n").encode(),)
            self.routes["/" + title + "-low"] = (b"#EXTM3U\n#EXT-X-ENDLIST\n",)
        self.routes["/watch"] = (f"""<script>(async () => {{
            for (const title of ['feature', 'preview']) {{
                await (await fetch('/' + title + '.m3u8')).text();
                await (await fetch('{cdn}/' + title + '-low', {{headers: {{'X-CDN': title}}}})).text();
            }}
        }})()</script>""".encode(), "text/html")
        child = self.routes["/combined/index.m3u8"][0].replace(b'"init.mp4"', b'"/combined/init.mp4"')
        child = child.replace(b"index0.m4s", b"/segment-hop.m4s")
        def authorized(handler, action):
            if handler.headers.get("X-CDN") == "feature" and handler.headers.get("Origin") == self.origin:
                action(handler)
            else:
                handler.send_error(403)
        self.routes["/feature-high"] = lambda h: authorized(h, lambda r: r.reply(child))
        init = self.routes["/combined/init.mp4"]
        self.routes["/combined/init.mp4"] = lambda h: authorized(h, lambda r: r.reply(*init))
        self.routes["/segment-hop.m4s"] = lambda h: authorized(
            h, lambda r: r.redirect(f"http://127.0.0.1:{third.server_port}/redirected"))
        choices = self.scan()
        self.assertEqual({urlsplit(c.url).path for c in choices}, {"/feature.m3u8", "/preview.m3u8"})
        selected = next(c for c in choices if c.url.endswith("/feature.m3u8"))
        self.assertEqual(self.output(selected, "feature")[1:], ((320, 180), True))
        self.assertEqual([headers.get("X-CDN") for _, _, headers in third.requests], [None])
        self.assertEqual([headers.get("Origin") for _, _, headers in third.requests], [None])
        self.assertNotIn("/preview-high", self.counts())

    def test_r9_encrypted_vod_keeps_key_headers_on_the_exact_request(self):
        if reason := ffmpeg_cannot_write_encrypted_hls():
            self.skipTest(reason)
        key = bytes(range(16))
        key_file = self.folder / "key.bin"
        key_file.write_bytes(key)
        key_info = self.folder / "keyinfo"
        key_info.write_text(f"/key.bin\n{key_file}\n", encoding="utf-8")
        subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-i", str(self.assets / "low/clip.mp4"), "-c", "copy",
                        "-f", "hls", "-hls_key_info_file", str(key_info), "encrypted.m3u8"], cwd=self.folder, check=True)
        self.routes["/encrypted.m3u8"] = ((self.folder / "encrypted.m3u8").read_bytes(),)
        self.routes["/encrypted0.ts"] = ((self.folder / "encrypted0.ts").read_bytes(), "video/mp2t")
        def key_response(handler):
            if handler.headers.get("X-Key-Only") == "required":
                handler.reply(key, "application/octet-stream")
            else:
                handler.send_error(403)
        self.routes["/key.bin"] = key_response
        self.routes["/watch"] = (b"""<script>(async () => {
            await (await fetch('/encrypted.m3u8')).text();
            await (await fetch('/key.bin', {headers:{'X-Key-Only':'required'}})).arrayBuffer();
        })()</script>""", "text/html")
        selected, = self.scan()
        self.server.requests.clear()
        self.assertEqual(self.output(selected, "encrypted")[1:], ((128, 72), True))
        self.assertEqual([path for _, path, headers in self.server.requests if headers.get("X-Key-Only")], ["/key.bin"])

    def test_r10_real_ipv6_browser_cookie_works_on_the_selected_media_path(self):
        class IPv6Server(ThreadingHTTPServer):
            address_family = socket.AF_INET6
        try:
            server = IPv6Server(("::1", 0), FixtureHandler)
        except OSError as error:
            self.skipTest(f"Requires IPv6 loopback: {error}")
        self.addCleanup(server.server_close)
        server.requests = []
        html = b'<a href="/private/movie.mp4">Feature</a>'
        def media(handler):
            if handler.headers.get("Cookie") == "viewer=allowed":
                handler.reply(*self.routes["/low/clip.mp4"])
            else:
                handler.send_error(403)
        server.routes = {"/watch": lambda h: h.reply(html, "text/html", headers={"Set-Cookie": "viewer=allowed; Path=/private"}),
                         "/private/movie.mp4": media}
        thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(server.shutdown)
        self.origin = f"http://[::1]:{server.server_port}"
        selected, = self.scan()
        self.assertEqual(self.output(selected, "ipv6")[1:], ((128, 72), True))

    def test_r11_history_navigation_keeps_browser_agent_for_unrequested_dom_source(self):
        self.routes["/watch"] = (b"""<body><script>
            history.pushState({}, '', '/movie');
            history.replaceState({}, '', '/feature');
            document.body.innerHTML = '<a href="/protected.mp4">Feature</a>';
        </script></body>""", "text/html")
        def protected(handler):
            if handler.headers.get("User-Agent") == navigation_agent:
                handler.reply(*self.routes["/high/clip.mp4"])
            else:
                handler.send_error(403)
        self.routes["/protected.mp4"] = protected
        selected, = self.scan()
        navigation_agent = next(headers["User-Agent"] for _, path, headers in self.server.requests if path == "/watch")
        self.assertNotIn("/protected.mp4", self.counts())
        self.assertIn("Chrome/", navigation_agent)
        self.assertEqual(self.output(selected, "history")[1:], ((384, 216), True))
        selected.playback.remember(selected.url, {"User-Agent": "source-specific"})
        self.assertEqual(selected.playback.request(selected.url, selected.url).get_header("User-agent"), "source-specific")
