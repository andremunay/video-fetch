import contextlib
from email.message import Message
from hashlib import sha256
from http.server import ThreadingHTTPServer
from io import BytesIO, StringIO
from pathlib import Path
import re
import socket
from tempfile import TemporaryDirectory
from threading import Thread
import time
import unittest
from unittest.mock import AsyncMock, patch

from browser_discovery import BrowserDiscoveryError
from step1_fixture import BASED_HTML, EMPTY_HTML, GENERIC_HTML, PLAIN_HTML, FixtureHandler
import video_fetch


class LauncherProgramTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), FixtureHandler)
        cls.thread = Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.origin = f"http://127.0.0.1:{cls.server.server_port}"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join()

    def setUp(self):
        temporary_downloads = TemporaryDirectory()
        self.addCleanup(temporary_downloads.cleanup)
        self.downloads = Path(temporary_downloads.name)

    def run_program(self, url):
        capture = StringIO()
        with (
            patch("builtins.input", side_effect=(url, "1")),
            patch.object(video_fetch, "downloads_folder", return_value=self.downloads),
            patch("download_video.group_static_candidates", side_effect=lambda candidates, playback, **kwargs: candidates),
            patch("download_video.download", return_value=("test", self.downloads / "video.mp4")),
            contextlib.redirect_stdout(capture),
        ):
            status = video_fetch.main()
        return status, capture.getvalue()

    def listed_sources(self, output):
        return [re.sub(r"^\d+\. ", "", line.strip()) for line in output.splitlines()
                if re.match(r"^  (?:\d+\. )?\[", line)]

    def read_dump_path(self, output):
        path = Path(next(line.removeprefix("Saved HTML: ") for line in output.splitlines() if line.startswith("Saved HTML: ")))
        self.assertEqual(path.name, "page.dump")
        self.assertEqual(path.parent.parent, self.downloads / "Video Fetch")
        return path

    def test_redirect_gzip_original_bytes_first_http_base_and_deduplication(self):
        url = f"{self.origin}/start"
        status, output = self.run_program(url)
        first_dump = self.read_dump_path(output)
        self.assertEqual(status, 0)
        self.assertEqual(first_dump.read_bytes(), BASED_HTML)
        self.assertIn(f"Final URL: {self.origin}/pages/watch/index.html", output)
        self.assertEqual(
            self.listed_sources(output),
            [
                f"[HLS] Fixture adaptive playlist: {self.origin}/pages/media/streams/master.m3u8?token=a%2Fb&v=1",
                f"[MP4] Café clip: {self.origin}/pages/media/clip.mp4?download=1&mode=inline",
            ],
        )

        status, repeated = self.run_program(url)
        second_dump = self.read_dump_path(repeated)
        self.assertEqual(status, 0)
        self.assertNotEqual(first_dump.parent, second_dump.parent)
        expected_hash = sha256(BASED_HTML).digest()
        self.assertEqual(sha256(first_dump.read_bytes()).digest(), expected_hash)
        self.assertEqual(sha256(second_dump.read_bytes()).digest(), expected_hash)

    def test_deflate_page_without_base_uses_the_final_url(self):
        status, output = self.run_program(f"{self.origin}/pages/watch/plain.html")
        self.assertEqual(status, 0)
        self.assertEqual(self.read_dump_path(output).read_bytes(), PLAIN_HTML)
        self.assertIn(f"[HLS] master.m3u8: {self.origin}/pages/watch/streams/master.m3u8?token=a%2Fb&v=1", output)
        self.assertIn(f"[MP4] Fixture clip: {self.origin}/pages/clip.mp4?download=1", output)

    def test_no_video_preserves_html_including_html_served_at_mp4_url(self):
        for path in ("/no-video", "/lookalike.mp4"):
            with self.subTest(path=path), patch(
                "browser_discovery.discover_browser", side_effect=BrowserDiscoveryError("No media")
            ) as browser:
                status, output = self.run_program(self.origin + path)
                self.assertEqual(status, 1)
                browser.assert_called_once_with(self.origin + path, self.read_dump_path(output).with_name("rendered.dump"),
                                                ad_filter=unittest.mock.ANY)
                self.assertIn("Browser discovery failed: No media", output)
                self.assertIn("Static discovery found no HLS or MP4 sources", output)
                self.assertEqual(self.read_dump_path(output).read_bytes(), EMPTY_HTML)

    def test_failed_partial_dump_write_is_never_reported_as_saved(self):
        write = Path.write_bytes

        def disk_full(path, data):
            write(path, data[:6])
            raise OSError("disk full")

        with patch.object(Path, "write_bytes", disk_full):
            status, output = self.run_program(self.origin + "/start")
        self.assertEqual(status, 1)
        self.assertIn("Could not save page.dump: disk full", output)
        self.assertNotIn("Saved HTML:", output)
        folder, = (self.downloads / "Video Fetch").iterdir()
        self.assertEqual(list(folder.iterdir()), [])

    def test_empty_base_wins_and_printed_filename_excludes_terminal_escapes(self):
        status, output = self.run_program(f"{self.origin}/pages/edge.html")
        self.assertEqual(status, 0)
        self.assertIn(f"[MP4] clip.mp4: {self.origin}/pages/%1Bclip.mp4", output)
        self.assertNotIn("\x1b", output)

    def test_driver_errors_report_browser_stage_and_saved_original(self):
        try:
            from playwright import async_api
        except ImportError:
            self.skipTest("Requires the Playwright Python package")
        for error, message in ((async_api.Error(""), "Chromium closed without an error message."),
                               (Exception("Driver process exited early\ntransport closed"), "Driver process exited early")):
            with self.subTest(error=error), patch.object(async_api, "async_playwright") as factory:
                factory.return_value.start = AsyncMock(side_effect=error)
                status, output = self.run_program(self.origin + "/no-video")
                self.assertEqual(status, 1)
                self.assertIn("Browser discovery failed: " + message, output)
                dump = self.read_dump_path(output)
                self.assertIn(f"Original HTML: {dump}", output)
                self.assertEqual(dump.read_bytes(), EMPTY_HTML)

    def test_direct_hls_and_mp4_are_distinguished_without_an_html_dump(self):
        for path, kind in (
            ("/direct-hls?token=2", "HLS"), ("/direct.mp4?download=1", "MP4"),
            ("/manifest", "HLS"), ("/stream", "MP4"), ("/deflated-stream", "MP4"),
        ):
            with self.subTest(path=path):
                status, output = self.run_program(self.origin + path)
                self.assertEqual(status, 0)
                self.assertIn(f"Direct media ({kind}): {self.origin}{path}", output)
                run, = (self.downloads / "Video Fetch").iterdir()
                self.assertEqual(list(run.iterdir()), [])
                run.rmdir()

    def test_generic_html_at_media_url_preserves_full_decoded_body(self):
        for path in ("/generic.mp4", "/compressed.mp4"):
            with self.subTest(path=path):
                status, output = self.run_program(self.origin + path)
                self.assertEqual(status, 0)
                self.assertEqual(self.read_dump_path(output).read_bytes(), GENERIC_HTML)
                self.assertIn(f"[MP4] real.mp4: {self.origin}/real.mp4", output)

    def test_generic_direct_media_reads_only_a_bounded_prefix(self):
        class MediaResponse(BytesIO):
            url = "https://example.test/stream"
            headers = Message()
            headers["Content-Type"] = "application/octet-stream"

            def read(self, amount=-1):
                if not 0 < amount <= video_fetch.SNIFF_BYTES:
                    raise AssertionError(f"Unbounded direct media read: {amount}")
                if self.tell() + amount > video_fetch.SNIFF_BYTES:
                    raise AssertionError("Read past the direct media prefix")
                return super().read(amount)

        response = MediaResponse(b"\x00\x00\x00\x18ftypmp42" + bytes(video_fetch.SNIFF_BYTES * 8))
        with patch.object(video_fetch, "build_opener") as opener:
            opener.return_value.open.return_value = response
            result = video_fetch.fetch(response.url)
        self.assertEqual(result, video_fetch.Candidate(response.url, "MP4"))
        self.assertIsNone(video_fetch.sniff_media(b"\x00\x00\x00\x18ftypavif", response.url))

    def test_typed_source_records_and_comment_aware_assignments(self):
        status, output = self.run_program(self.origin + "/configured")
        self.assertEqual(status, 0)
        self.assertEqual(
            self.listed_sources(output),
            [
                f"[HLS] Configured: {self.origin}/manifest?id=12",
                f"[MP4] Configured: {self.origin}/asset?id=4",
                f"[MP4] js-asset: {self.origin}/js-asset",
                f"[HLS] js-manifest: {self.origin}/js-manifest",
                f"[MP4] movie.mp4: {self.origin}/movie.mp4",
                "[MP4] it's.mp4: https://cdn.example/it's.mp4?next=//path",
                f"[MP4] array.mp4: {self.origin}/array.mp4",
                f"[HLS] master.m3u8: {self.origin}/master.m3u8",
                f"[MP4] without-semicolon.mp4: {self.origin}/without-semicolon.mp4",
                f"[MP4] setter.mp4: {self.origin}/setter.mp4",
                f"[HLS] setter.m3u8: {self.origin}/relative/setter.m3u8",
            ],
        )

    def test_json_ld_video_object_content_urls(self):
        status, output = self.run_program(self.origin + "/structured")
        self.assertEqual(status, 0)
        self.assertEqual(
            self.listed_sources(output),
            [f"[MP4] film.mp4: {self.origin}/catalog/film.mp4", f"[HLS] playlist: {self.origin}/playlist?id=2"],
        )

    def test_international_and_ipv6_authorities_in_inputs_and_sources(self):
        for authority, expected in (
            ("例子.中国:8080", "xn--fsqu00a.xn--fiqs8s:8080"),
            ("[2001:db8::1]:8443", "[2001:db8::1]:8443"),
        ):
            with self.subTest(authority=authority):
                url = f"https://{authority}/watch"
                with patch.object(video_fetch, "fetch_with_deadline", side_effect=OSError("test")) as fetch:
                    self.run_program(url)
                fetch.assert_called_once_with(f"https://{expected}/watch")
                html = f'<source src="https://{authority}/movie.mp4">'
                self.assertEqual(video_fetch.discover(html, self.origin),
                                 [video_fetch.Candidate(f"https://{expected}/movie.mp4", "MP4")])

    def test_blank_invalid_unreachable_and_redirect_loop_have_readable_errors(self):
        for url in (" ", "file:///video.mp4", "http://127.0.0.1:invalid", "https://例子.中国:65536/watch"):
            with self.subTest(url=url):
                status, output = self.run_program(url)
                self.assertEqual(status, 1)
                self.assertIn("Input error: Enter a complete HTTP or HTTPS URL.", output)

        with socket.socket() as unused_port:
            unused_port.bind(("127.0.0.1", 0))
            url = f"http://127.0.0.1:{unused_port.getsockname()[1]}/unreachable"
            status, output = self.run_program(url)
        self.assertEqual(status, 1)
        self.assertIn("Page retrieval failed:", output)
        status, output = self.run_program(f"{self.origin}/loop")
        self.assertEqual(status, 1)
        self.assertIn("Page retrieval failed: HTTP 302", output)
        self.assertEqual(list(self.downloads.iterdir()), [])

    def test_retrieval_deadline_applies_while_waiting_for_response(self):
        with (
            patch.object(video_fetch, "fetch", side_effect=lambda url: time.sleep(0.2)),
            patch.object(video_fetch, "RETRIEVAL_TIMEOUT", 0.02),
        ):
            status, output = self.run_program(f"{self.origin}/start")
        self.assertEqual(status, 1)
        self.assertIn("The server did not finish responding within 0.02 seconds", output)
        self.assertEqual(list(self.downloads.iterdir()), [])

    def test_original_dump_exists_when_discover_starts(self):
        def discover_after_save(html, final_url):
            self.assertEqual(html.encode("cp1252"), BASED_HTML)
            self.assertEqual(final_url, f"{self.origin}/pages/watch/index.html")
            dump, = self.downloads.glob("Video Fetch/*/page.dump")
            self.assertEqual(dump.read_bytes(), BASED_HTML)
            return []

        def discovery_failure(html, final_url, *, playback, ad_filter):
            discover_after_save(html, final_url)
            self.assertEqual(playback.page, final_url)
            raise AssertionError("unknown status keyword in marked section")

        with patch.object(video_fetch, "discover", side_effect=discovery_failure):
            status, output = self.run_program(f"{self.origin}/start")
        self.assertEqual(status, 1)
        self.assertIn("Static discovery failed while reading the page: unknown status keyword in marked section", output)


if __name__ == "__main__":
    unittest.main()
