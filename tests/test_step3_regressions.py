"""Step 3 regressions using short, generated media and real HTTP responses."""

from collections import Counter
import gzip
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.util import find_spec
import json
from pathlib import Path
import shutil
import socket
import subprocess
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import urlopen

from browser_discovery import BrowserDiscoveryError, discover_browser
from download_video import DownloadError, download, group_static_candidates, relayed
from hls_body import MAX_MANIFEST_BYTES
from playback import Playback
from step3_fixture import SEPARATE, generate
from video_fetch import Candidate, discover, fetch, select_candidate


HLS = "application/vnd.apple.mpegurl"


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
