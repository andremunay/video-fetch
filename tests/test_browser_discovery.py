"""Grouping and Windows browser integration for Step 2."""

import asyncio
import contextlib
from importlib.util import find_spec
from pathlib import Path
from shutil import which
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from unittest.mock import AsyncMock, Mock

from browser_discovery import BrowserDiscoveryError, MAX_MANIFEST_BYTES, ObservedMedia, discover_browser, inspect_response
from step2_fixture import PlayerServer
from video_fetch import Candidate


class GroupingTests(unittest.TestCase):
    def test_redirected_variants_audio_iframe_and_fragments_belong_to_master(self):
        media = ObservedMedia()
        origin = "https://media.example/"
        master = origin + "redirect/master?token=A"
        child = origin + "quality/low?token=B"
        media.redirects[origin + "start"] = master
        media.redirects[origin + "redirect/low"] = child
        media.add(Candidate(origin + "start", "HLS", "Main feature"))
        media.add(Candidate(origin + "other", "HLS", "Second title"))
        media.manifest(child, b'#EXTM3U\n#EXT-X-MAP:URI="../init.mp4"\npart.mp4\n')
        media.manifest(master, b'#EXTM3U\n#EXT-X-MEDIA:TYPE=AUDIO,GROUP-ID="au",URI="audio"\n'
                               b'#EXT-X-I-FRAME-STREAM-INF:BANDWIDTH=25,URI="thumbs"\n'
                               b'#EXT-X-STREAM-INF:BANDWIDTH=100,AUDIO="au"\nlow\n')
        for part in ("redirect/low", "redirect/audio", "redirect/thumbs", "init.mp4", "quality/part.mp4"):
            media.add(Candidate(origin + part, "MP4" if part.endswith(".mp4") else "HLS"))
        self.assertEqual(media.candidates(), [
            Candidate(master, "HLS master", "Main feature"), Candidate(origin + "other", "HLS", "Second title"),
        ])

    def test_large_binary_mp4_does_not_require_copying_body_and_html_is_ignored(self):
        for mime, expected in (("application/octet-stream", True), ("text/html", False)):
            with self.subTest(mime=mime):
                media = ObservedMedia()
                response = Mock(ok=True, url="https://media.example/movie.mp4",
                                headers={"content-length": str(MAX_MANIFEST_BYTES + 1), "content-type": mime})
                response.request.redirected_from = None
                response.body = AsyncMock()
                asyncio.run(inspect_response(response, media))
                self.assertEqual(bool(media.candidates()), expected)
                response.body.assert_not_awaited()


@unittest.skipUnless(find_spec("playwright") and which("ffmpeg"), "Requires Playwright Chromium and FFmpeg")
class BrowserPlayerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.assets = TemporaryDirectory()
        cls.addClassCleanup(cls.assets.cleanup)
        cls.server = PlayerServer(cls.assets.name)
        cls.addClassCleanup(cls.server.server_close)
        thread = Thread(target=cls.server.serve_forever, daemon=True)
        thread.start()
        cls.addClassCleanup(thread.join)
        cls.addClassCleanup(cls.server.shutdown)
        cls.origin = f"http://127.0.0.1:{cls.server.server_port}"

    def setUp(self):
        self.server.requests.clear()
        output = TemporaryDirectory()
        self.addCleanup(output.cleanup)
        self.rendered = Path(output.name) / "rendered.dump"

    def scan(self, path):
        from io import StringIO
        with contextlib.redirect_stdout(StringIO()):
            try:
                return discover_browser(self.origin + path, self.rendered, timeout=12)
            except BrowserDiscoveryError as error:
                if "Chromium is missing" in str(error):
                    self.skipTest(str(error))
                raise

    def test_play_returns_issued_master_after_real_embedded_video_starts(self):
        self.assertEqual(self.scan("/watch"), [Candidate(self.origin + self.server.master, "HLS master")])
        self.assertIn('data-player="playing"', self.rendered.read_text(encoding="utf-8"))
        self.assertEqual(
            [path for path in self.server.requests if path != "/favicon.ico"],
            ["/watch", "/frame", "/on-load", "/play", self.server.master, "/stream/low/index.m3u8",
             "/stream/low/init.mp4", "/stream/low/index0.m4s"],
        )

    def test_load_time_network_response_and_independent_rendered_frame_link(self):
        self.assertCountEqual(self.scan("/auto"), [
            Candidate(self.origin + self.server.master, "HLS master"),
            Candidate(self.origin + "/catalog/trailer.m3u8", "HLS", "Independent trailer"),
        ])
        self.assertIn("/startup", self.server.requests)
        self.assertNotIn("/unexpected-click", self.server.requests)
