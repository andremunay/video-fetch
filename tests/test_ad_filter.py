import contextlib
from io import StringIO
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from unittest.mock import patch

import browser_discovery
from saved_output import fake_download, saved_files
from step5_fixture import Step5Server
import video_fetch


class AdRulesTests(unittest.TestCase):
    def test_matches_only_exact_decoded_path_components_and_media_stems(self):
        for path in ("/ADS/clip.mp4", "/x/%61dverts/gate", "/preroll/enable", "/AD.MP4", "/PreRoll.M3u8"):
            with self.subTest(path=path):
                self.assertTrue(video_fetch.likely_ad_url(f"https://media.example{path}"))
        for url in (
            "https://ads.example/clip.mp4", "https://media.example/road-trip.mp4?topic=ads",
            "https://media.example/adventures/ad-preview.mp4", "https://media.example/ad.js",
            "https://media.example/clip.mp4#preroll",
        ):
            with self.subTest(url=url):
                self.assertFalse(video_fetch.likely_ad_url(url))

    def test_filtering_first_source_preserves_the_players_alternatives_and_label(self):
        html = ("""<video title="Ad-free highlights"><source src="/ad.mp4">"""
                """<source src="/road-trip.mp4"><source src="/show.m3u8"></video>""")
        origin = "https://example.test"
        ad_filter = video_fetch.AdFilter()
        first, second = video_fetch.discover(html, origin, ad_filter=ad_filter)
        self.assertTrue(ad_filter.matched)
        self.assertEqual(first.players, (("Ad-free highlights", (first.url, second.url)),))
        self.assertEqual((first.url, second.url), (origin + "/road-trip.mp4", origin + "/show.m3u8"))


@unittest.skipUnless(shutil.which("ffmpeg"), "Requires FFmpeg")
class AdFilterWorkflowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        media = TemporaryDirectory()
        cls.addClassCleanup(media.cleanup)
        cls.server = Step5Server(media.name)
        cls.addClassCleanup(cls.server.server_close)
        cls.server.quiet = True
        server_thread = Thread(target=cls.server.serve_forever, daemon=True)
        server_thread.start()
        cls.addClassCleanup(server_thread.join)
        cls.addClassCleanup(cls.server.shutdown)

    def setUp(self):
        self.server.requests.clear()
        downloads = TemporaryDirectory()
        self.addCleanup(downloads.cleanup)
        self.downloads = Path(downloads.name)

    def run_fixture(self, path, *answers):
        output = StringIO()
        source = self.server.origin + path
        discover = browser_discovery.discover_browser
        with patch("builtins.input", side_effect=(source, *answers)), contextlib.redirect_stdout(output), \
                patch.object(video_fetch, "downloads_folder", return_value=self.downloads), \
                patch.object(browser_discovery, "discover_browser", side_effect=lambda url, **kwargs:
                             discover(url, timeout=12, **kwargs)), \
                patch("download_video.download", side_effect=fake_download("fixture")) as download:
            status = video_fetch.main()
        result = output.getvalue()
        if "Install Playwright with" in result or "Chromium is missing" in result:
            self.skipTest("Requires Playwright and Chromium")
        # Downloads/Video Fetch holds the saved video, or nothing after a failure.
        return status, result, saved_files(self.downloads), download

    def assert_work_folder(self, folder):
        self.assertEqual(folder.parent, self.downloads / "Video Fetch")
        self.assertTrue(folder.name.startswith(video_fetch.WORK_PREFIX))
        self.assertFalse(folder.exists())

    def test_early_frame_ad_is_blocked_and_play_discovers_sole_feature_master(self):
        status, output, saved, download = self.run_fixture("/watch")
        self.assertEqual(status, 0, output)
        # The rendered page's title names the file.
        self.assertEqual(saved, ["Feature with a pre-roll.mp4"])
        chosen, target = download.call_args.args
        self.assert_work_folder(target)
        self.assertEqual(chosen.page_title, "Feature with a pre-roll")
        self.assertEqual(chosen.url, self.server.origin + "/feature/manifest?ticket=step5")
        self.assertEqual(chosen.kind, "HLS master")
        self.assertIn("Stream found (1 title)", output)
        paths = [path for _, _, path in self.server.requests]
        self.assertIn("/ad-attempt?blocked", paths)
        self.assertNotIn("/AdVeRtS/browser.mp4", paths)
        self.assertNotIn("/AD.mp4", paths)
        self.assertLess(paths.index("/play"), paths.index("/feature/manifest?ticket=step5"))

    def test_choice_keeps_unrelated_cross_origin_and_partial_word_urls(self):
        status, output, saved, download = self.run_fixture("/choice", "1")
        self.assertEqual(status, 0, output)
        self.assertEqual(saved, ["Third-party clip.mp4"])
        self.assertIn("Stream found (2 titles)", output)
        self.assertIn("Third-party clip", output)
        self.assertIn("Road trip", output)
        self.assertEqual(download.call_args.args[0].url, self.server.media_origin + "/external.mp4")
        self.assertEqual([path for _, _, path in self.server.requests], ["/choice"])

    def test_static_playlist_probe_does_not_follow_an_ad_redirect(self):
        status, output, saved, download = self.run_fixture("/redirect-choice", "2")
        self.assertEqual(status, 0, output)
        self.assertEqual(saved, ["Road trip.mp4"])
        self.assertIn("Stream found (2 titles)", output)
        self.assertNotIn("Static ad playlist", output)
        self.assertEqual(download.call_args.args[0].url, self.server.origin + "/catalog/road-trip.mp4?topic=ads")
        self.assertEqual([path for _, _, path in self.server.requests], ["/redirect-choice", "/go.m3u8"])

    def test_browser_does_not_offer_the_entry_url_of_a_blocked_ad_redirect(self):
        status, output, saved, _ = self.run_fixture("/browser-redirect")
        self.assertEqual(status, 0, output)
        self.assertEqual(saved, ["Feature with a pre-roll.mp4"])
        self.assertIn("Stream found (1 title)", output)
        self.assertIn("Automatically selected: Main feature", output)
        paths = [path for _, _, path in self.server.requests]
        self.assertIn("/start.mp4", paths)
        self.assertNotIn("/AdVeRtS/browser.mp4", paths)

    def test_direct_ad_looking_url_is_an_explicit_user_choice(self):
        status, output, saved, download = self.run_fixture("/AD.mp4")
        self.assertEqual(status, 0, output)
        self.assertEqual(download.call_args.args[0].url, self.server.origin + "/AD.mp4")
        self.assertEqual(saved, ["AD.mp4"])

    def test_declining_retry_saves_nothing_without_fetching_gate(self):
        status, output, saved, download = self.run_fixture("/recover", "q")
        self.assertEqual(status, 1, output)
        self.assertIn("No video was found after filtering likely ads", output)
        self.assertIn("Download cancelled", output)
        self.assertEqual(saved, [])
        self.assertNotIn("/preroll/enable", [path for _, _, path in self.server.requests])
        download.assert_not_called()

    def test_retry_opens_fresh_browser_and_plays_with_filtering_disabled(self):
        status, output, saved, download = self.run_fixture("/recover", "r", "1")
        self.assertEqual(status, 0, output)
        self.assertEqual(output.count("Chromium opened"), 2)
        self.assertIn("Stream found (2 titles)", output)
        self.assertIn("Static pre-roll", output)
        chosen, target = download.call_args.args
        self.assert_work_folder(target)
        self.assertEqual(saved, [f"{chosen.label}.mp4"])
        self.assertEqual(chosen.url, self.server.origin + "/feature/manifest?ticket=step5")
        paths = [path for _, _, path in self.server.requests]
        self.assertEqual(paths.count("/recover"), 3)  # Static fetch and two Chromium sessions.
        self.assertEqual(paths.count("/preroll/enable"), 1)
        self.assertLess(paths.index("/preroll/enable"), paths.index("/feature/manifest?ticket=step5"))
