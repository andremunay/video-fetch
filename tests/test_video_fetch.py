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
from urllib.error import HTTPError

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

    def test_player_config_groups_signed_quality_urls_and_excludes_preview(self):
        page = """<script>const player = {
            video_url: '/low.mp4/?sig=a%2Fb', video_alt_url2: '/high.mp4/?sig=c',
            preview_url: '/preview.mp4', video_url_text: '480p'
        };</script>"""
        candidates = video_fetch.discover(page, self.origin)
        urls = (self.origin + "/low.mp4/?sig=a%2Fb", self.origin + "/high.mp4/?sig=c")
        self.assertEqual(tuple(c.url for c in candidates), urls)
        self.assertEqual(candidates[0].players, (("", urls),))

    def test_kvs_encoded_source_falls_through_to_browser_and_relative_files_still_work(self):
        url = self.origin + "/watch"
        html = b"""<script>let p = {video_url: 'function/0/https://cdn.example/a.mp4/',
            video_alt_url2: 'function/0/https://cdn.example/b.mp4/'};
            p['video_alt_url'] = 'function/0/https://cdn.example/c.mp4/';</script>"""
        page = video_fetch.FetchedPage(url, Message(), html)
        with (patch.object(video_fetch, "fetch_with_deadline", return_value=page),
              patch.object(video_fetch, "browser_candidates", return_value=[
                  video_fetch.Candidate(self.origin + "/played", "MP4", "Feature")]) as browser):
            status, output = self.run_program(url)
        self.assertEqual(status, 0, output)
        browser.assert_called_once()
        self.assertNotIn("cdn.example", output)
        self.assertEqual(self.read_dump_path(output).read_bytes(), html)
        self.assertEqual(video_fetch.discover(html.decode().replace("function/0/https://cdn.example/a.mp4/",
                                                     "clips/a.mp4/"), url)[0].url, self.origin + "/clips/a.mp4/")

    def test_youtube_watch_fallback_preserves_html_and_passes_one_video_to_extractor(self):
        watch = "https://www.youtube.com/watch?v=abcdefghijk"
        body = b'<video src="blob:https://www.youtube.com/playback"></video>'
        page = video_fetch.FetchedPage(watch + "&list=playlist123", Message(), body)
        capture = StringIO()
        with (
            patch.object(video_fetch, "fetch_with_deadline", return_value=page),
            patch.object(video_fetch, "downloads_folder", return_value=self.downloads),
            patch.object(video_fetch, "browser_candidates") as browser,
            patch("download_video.shutil.which", side_effect=lambda name: name),
            patch("download_video.run_downloader", return_value=1) as downloader,
            contextlib.redirect_stdout(capture),
        ):
            self.assertEqual(video_fetch.run("https://youtu.be/abcdefghijk"), 1)
        browser.assert_not_called()
        args, = downloader.call_args.args
        self.assertEqual(args[-2:], ["--", watch])
        self.assertIn("--no-playlist", args)
        self.assertEqual(args[args.index("-f") + 1], "bv*+ba/b")
        self.assertEqual(self.read_dump_path(capture.getvalue()).read_bytes(), body)
        self.assertIn("yt-dlp exited with status 1", capture.getvalue())

    def test_watch_fallback_requires_a_youtube_watch_page_with_one_video_id(self):
        for url in ("https://www.youtube.com.example/watch?v=abcdefghijk", "https://youtube.com/playlist?list=a",
                    "https://youtube.com/watch?list=a", "https://youtube.com/watch?v=abc",
                    "https://youtube.com/watch?v=abcdefghijk&v=12345678901"):
            with self.subTest(url=url):
                self.assertIsNone(video_fetch.youtube_watch_url(url))

    def test_static_media_on_a_youtube_watch_page_takes_precedence(self):
        watch = "https://www.youtube.com/watch?v=abcdefghijk"
        page = video_fetch.FetchedPage(watch, Message(), PLAIN_HTML)
        with patch.object(video_fetch, "fetch_with_deadline", return_value=page):
            status, output = self.run_program(watch)
        self.assertEqual(status, 0)
        self.assertIn("[HLS]", output)
        self.assertNotIn("[YouTube]", output)

    def test_single_post_uses_site_extractor_before_incidental_media(self):
        posts = {
            "Facebook": "https://www.facebook.com/reel/123",
            "Instagram": "https://www.instagram.com/p/Abc_12/",
            "X": "https://x.com/i/status/123",
            "TikTok": "https://www.tiktok.com/@example/video/123",
            "LinkedIn": "https://www.linkedin.com/posts/example_my-post-activity-123-abcd",
            "Bilibili": "https://www.bilibili.com/video/BV1gi4y1V7Xx/?p=2",
            "Dailymotion": "https://www.dailymotion.com/video/x123",
        }
        for site, url in posts.items():
            with self.subTest(site=site):
                page = video_fetch.FetchedPage(url, Message(), PLAIN_HTML)
                with (patch.object(video_fetch, "fetch_with_deadline", return_value=page),
                      patch("download_video.discover_post_entries", side_effect=lambda candidate, site: [candidate])):
                    status, output = self.run_program(url)
                self.assertEqual(status, 0)
                self.assertEqual(self.listed_sources(output), [f"[Site video] {site} video: {url}"])
                self.assertEqual(self.read_dump_path(output).read_bytes(), PLAIN_HTML)

    def test_profiles_feeds_and_lookalikes_stay_in_normal_discovery(self):
        for url in ("https://vimeo.com/showcase/123", "https://www.reddit.com/r/aviation/",
                    "https://www.facebook.com/watch/?v=1&v=2", "https://www.instagram.com/user/",
                    "https://x.com.example/user/status/123", "https://www.tiktok.com/@example/live",
                    "https://www.linkedin.com/feed/", "https://www.dailymotion.com/playlist/x123"):
            with self.subTest(url=url):
                self.assertIsNone(video_fetch.post_site(url))

    def test_video_aliases_route_to_the_same_post_or_selected_attachment(self):
        cases = [
            ("https://mobile.x.com/user/status/123/video/2", "https://x.com/user/status/123"),
            ("https://mobile.twitter.com/user/status/123/video/2", "https://twitter.com/user/status/123"),
            ("https://m.facebook.com/reel/123", "https://m.facebook.com/reel/123"),
            ("https://www.bilibili.com/video/BV1gi4y1V7Xx/?p=2", "https://www.bilibili.com/video/BV1gi4y1V7Xx/"),
        ]
        for original, final in cases:
            with self.subTest(original=original):
                page = video_fetch.FetchedPage(final, Message(), PLAIN_HTML)
                with (patch.object(video_fetch, "fetch_with_deadline", return_value=page),
                      patch("download_video.discover_post_entries", side_effect=lambda c, site: [c]) as extractor):
                    status, output = self.run_program(original)
                self.assertEqual(status, 0, output)
                self.assertEqual(extractor.call_args.args[0].url, original.replace("mobile.", "").replace("//m.", "//"))
        for url in ("https://mobile.x.com/user/status/123/photo/2", "https://m.facebook.com/profile.php?id=123",
                    "https://old.reddit.com/r/test/", "https://vimeo.com/groups/example/videos",
                    "https://mobile.instagram.com/p/abc", "https://vimeo.com/channels/name"):
            self.assertIsNone(video_fetch.post_site(url))

    def test_post_redirect_to_same_site_login_keeps_input_identity_and_actual_dump(self):
        for original, login in (("https://m.facebook.com/reel/123", "https://www.facebook.com/login.php?next=x"),
                                ("https://www.instagram.com/p/A_B/", "https://www.instagram.com/accounts/login/")):
            with self.subTest(original=original):
                page = video_fetch.FetchedPage(login, Message(), b"<video src='/promo.mp4'></video>")
                with (patch.object(video_fetch, "fetch_with_deadline", return_value=page),
                      patch("download_video.discover_post_entries", side_effect=lambda c, site: [c]) as extractor):
                    status, output = self.run_program(original)
                self.assertEqual(status, 0, output)
                self.assertEqual(extractor.call_args.args[0].url, original.replace("//m.", "//"))
                self.assertNotIn("promo.mp4", output)
                self.assertEqual(self.read_dump_path(output).read_bytes(), page.body)
                self.assertEqual(video_fetch.post_target(original, "https://other.example/login.php"),
                                 "https://other.example/login.php")

    def test_reddit_embed_uses_only_the_requested_posts_master_and_preserves_original(self):
        url = "https://www.reddit.com/r/test/comments/abc/title/?share=1"
        embed_url = "https://embed.reddit.com/r/test/comments/abc/title/"
        original = video_fetch.FetchedPage(url, Message(), b"<title>Reddit</title>")
        embed = video_fetch.FetchedPage(embed_url, Message(), b"""
            <shreddit-player post-id="t3_def" src="https://v.redd.it/other/a.m3u8"></shreddit-player>
            <shreddit-player post-id="t3_abc" src="https://other.test/a.m3u8"></shreddit-player>
            <shreddit-player post-id="t3_abc" src="https://v.redd.it/media/master.m3u8?a=1&amp;b=2"></shreddit-player>
        """)
        with (patch.object(video_fetch, "downloads_folder", return_value=self.downloads),
              patch.object(video_fetch, "fetch_with_deadline", return_value=embed) as fetch_embed):
            candidates, folder = video_fetch.discover_page(url, original)
        fetch_embed.assert_called_once_with(embed_url)
        candidate, = candidates
        self.assertEqual(candidate.url, "https://v.redd.it/media/master.m3u8?a=1&b=2")
        self.assertEqual(candidate.playback.page, embed_url)
        self.assertEqual((folder / "page.dump").read_bytes(), original.body)

    def test_reddit_optional_embed_failures_route_the_original_post_to_extractor(self):
        body = b"<title>Saved post</title>"
        embed_url = "https://embed.reddit.com/r/test/comments/abc/title/"
        compressed = Message()
        compressed["Content-Encoding"] = "deflate"
        stream = BytesIO()
        denied = HTTPError(embed_url, 403, "Forbidden", Message(), stream)
        for alias, error in (("old", denied), ("new", TimeoutError("timeout")),
                             ("old", video_fetch.FetchedPage(embed_url, compressed, b"bad deflate"))):
            original = f"https://{alias}.reddit.com/r/test/comments/abc/title/"
            with self.subTest(alias=alias, error=error):
                page = video_fetch.FetchedPage(original, Message(), body)
                with (patch.object(video_fetch, "fetch_with_deadline", side_effect=[page, error]) as fetch,
                      patch("download_video.discover_post_entries", side_effect=lambda c, site: [c]) as extractor):
                    status, output = self.run_program(original)
                self.assertEqual(status, 0, output)
                self.assertEqual(fetch.call_args.args, (embed_url,))
                self.assertEqual(extractor.call_args.args[0].url, original.replace(f"//{alias}.", "//"))
                self.assertEqual(self.read_dump_path(output).read_bytes(), body)
        self.assertTrue(stream.closed)

    def test_vimeo_passes_the_advertised_player_for_the_same_video_with_its_hash(self):
        url = "https://vimeo.com/123"
        body = b"""
            <meta property="og:video:url" content="https://player.vimeo.com/video/321">
            <meta property="og:video:url" content="https://player.vimeo.com/video/123?h=abc&amp;a=1">
        """
        page = video_fetch.FetchedPage(url, Message(), body)
        with (patch.object(video_fetch, "fetch_with_deadline", return_value=page),
              patch("vimeo_player.discover_vimeo", return_value=None)):
            status, output = self.run_program(url)
        self.assertEqual(status, 0)
        self.assertEqual(self.listed_sources(output), [
            "[Site video] Vimeo video: https://player.vimeo.com/video/123?h=abc&a=1"])

    def test_vimeo_channel_and_group_videos_use_the_numeric_player_id(self):
        for path in ("channels/fixture/123", "groups/fixture/videos/123"):
            url = "https://vimeo.com/" + path
            page = video_fetch.FetchedPage(url, Message(), b'<meta property="og:video:url"'
                                         b' content="https://player.vimeo.com/video/123?h=keep">')
            with (patch.object(video_fetch, "fetch_with_deadline", return_value=page),
                  patch("vimeo_player.discover_vimeo", return_value=None) as browser):
                status, output = self.run_program(url)
            self.assertEqual(status, 0, output)
            self.assertEqual(browser.call_args.args[:2], (url, "123"))
            self.assertIn("player.vimeo.com/video/123?h=keep", output)

    def test_vimeo_config_uses_the_selected_videos_default_hls_master(self):
        from vimeo_player import config_master

        master = "https://cdn.example/playlist.m3u8?signature=a%2Fb"
        hls = {"default_cdn": "preferred", "cdns": {
            "other": {"url": "https://cdn.example/other.m3u8"},
            "preferred": {"url": master, "avc_url": "https://cdn.example/avc.m3u8"}}}
        config = {"video": {"id": 123}, "request": {"files": {"hls": hls}}}
        self.assertEqual(config_master(config, "123"), master)
        self.assertIsNone(config_master(config, "456"))
        hls["cdns"]["preferred"]["url"] = "file:///untrusted"
        self.assertIsNone(config_master(config, "123"))
        self.assertIsNone(config_master({"video": {"id": 123}}, "123"))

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
