"""Threads posts: the post's own data, its DASH master through the relay, and the static fallback."""

from contextlib import asynccontextmanager, redirect_stdout
from importlib.util import find_spec
from io import StringIO
import json
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
from threading import Thread
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch
from urllib.request import urlopen

import download_video
import package_runtime
from saved_output import saved_files, saved_path
import site_pages
import threads_fixture
from threads_fixture import ACCEPT, CAROUSEL, MISSING, PROGRESSIVE, TEXT, VIDEO, master, page
import video_fetch
from video_fetch import Candidate


ORIGIN = "https://cdn.test"


def blocks(code, rendered=True):
    return site_pages.threads_blocks(page(ORIGIN, code, rendered).decode())


class PostDataTests(unittest.TestCase):
    def test_the_requested_code_is_chosen_never_the_first_video_on_the_page(self):
        post = site_pages.threads_post(blocks(VIDEO), VIDEO)
        self.assertEqual(post["code"], VIDEO)
        candidate, = video_fetch.threads_candidates(post, f"https://www.threads.com/@fixture/post/{VIDEO}?xmt=abc")
        self.assertEqual((candidate.kind, candidate.label, candidate.page_title), ("DASH", "Fixture post", "Fixture post"))
        self.assertEqual(candidate.url, f"https://www.threads.com/@fixture/post/{VIDEO}")
        self.assertIn(b'id="fixture-216v"', candidate.manifest)
        self.assertNotIn(b"decoy", candidate.manifest)
        # The decoy is the first video on the page and is found only by its own code.
        self.assertEqual(site_pages.threads_post(blocks(VIDEO), "DecoyVideo")["caption"]["text"], "Another post")

    def test_a_carousel_offers_one_title_per_video_and_other_posts_offer_none(self):
        url = f"https://www.threads.com/@fixture/post/{CAROUSEL}"
        titles = video_fetch.threads_candidates(site_pages.threads_post(blocks(CAROUSEL), CAROUSEL), url)
        self.assertEqual([(c.label, c.url) for c in titles], [
            ("Video 1 — Fixture carousel", url + "#video-1"), ("Video 2 — Fixture carousel", url + "#video-2")])
        self.assertEqual(video_fetch.threads_candidates(site_pages.threads_post(blocks(TEXT), TEXT), url), [])
        self.assertIsNone(site_pages.threads_post(blocks(MISSING), MISSING))
        self.assertIsNone(site_pages.threads_post(blocks(VIDEO), ""))

    def test_master_is_preferred_and_the_largest_progressive_mp4_is_used_without_one(self):
        post = site_pages.threads_post(blocks(PROGRESSIVE), PROGRESSIVE)
        candidate, = video_fetch.threads_candidates(post, "https://www.threads.com/@fixture/post/x")
        self.assertEqual((candidate.kind, candidate.url), ("MP4", f"{ORIGIN}/direct.mp4"))
        both = {"code": "x", "media_type": 2, "video_dash_manifest": master(ORIGIN, threads_fixture.LOW),
                "video_versions": [{"url": f"{ORIGIN}/v.mp4", "width": 720, "height": 1280}]}
        self.assertEqual(video_fetch.threads_source(both)[0], "DASH")
        # A master whose media addresses are relative cannot be served from the relay alone.
        relative = dict(both, video_dash_manifest=master("", threads_fixture.LOW).replace("<BaseURL>/", "<BaseURL>"))
        self.assertEqual(video_fetch.threads_source(relative), ("MP4", f"{ORIGIN}/v.mp4"))

    def test_post_code_comes_from_the_post_address(self):
        self.assertEqual(site_pages.threads_code("https://www.threads.com/@wikipedia/post/DclaKNLlGqi?xmt=a"),
                         "DclaKNLlGqi")
        self.assertEqual(site_pages.threads_code("https://www.threads.com/@wikipedia"), "")


class BrowserLaunchTests(unittest.TestCase):
    def test_visible_chrome_then_edge_with_the_package_sandbox_and_fallback_when_neither_opens(self):
        try:
            from playwright.async_api import Error
        except ImportError:
            self.skipTest("requires Playwright")
        launch = AsyncMock(side_effect=Error("unavailable"))

        @asynccontextmanager
        async def driver(api):
            yield SimpleNamespace(chromium=SimpleNamespace(launch=launch))

        html = page(ORIGIN, VIDEO, False).decode()
        for root in (None, Path("package")):
            with self.subTest(root=root), patch.object(package_runtime, "ROOT", root), \
                    patch("browser_discovery.playwright_driver", driver), \
                    patch.object(video_fetch, "report") as report:
                launch.reset_mock()
                candidate, = video_fetch.discover_threads(f"https://www.threads.com/@fixture/post/{VIDEO}", html)
                options = {"chromium_sandbox": True} if root else {}
                self.assertEqual([call.kwargs for call in launch.await_args_list],
                                 [dict(channel=name, headless=False, **options) for name in ("chrome", "msedge")])
                notes = [call.args[1] for call in report.call_args_list]
                self.assertIn("No installed Chrome or Edge browser could open the Threads post.", notes)
                self.assertIn("Using the Threads page without a browser; quality may be lower.", notes)
                self.assertNotIn(b"fixture-216v", candidate.manifest)


class RelayTests(unittest.TestCase):
    def test_the_relay_serves_the_master_in_memory_as_dash_at_an_mpd_path(self):
        body = master(ORIGIN, threads_fixture.LOW).encode()
        source = Candidate("https://www.threads.com/@fixture/post/x", "DASH", manifest=body)
        with patch("download_video.open_media") as upstream, download_video.relayed(source) as url:
            self.assertTrue(url.endswith(".mpd"))
            with urlopen(url, timeout=5) as response:
                self.assertEqual(response.headers.get_content_type(), "application/dash+xml")
                self.assertEqual(response.read(), body)
            upstream.assert_not_called()


@unittest.skipUnless(all(shutil.which(x) for x in ("yt-dlp", "ffmpeg", "ffprobe")) and find_spec("playwright"),
                     "Requires yt-dlp, FFmpeg and Playwright Chromium")
class ThreadsRunTests(unittest.TestCase):
    """Run Video Fetch on fixture post pages, with the fixture's address treated as a Threads post."""

    @classmethod
    def setUpClass(cls):
        directory = TemporaryDirectory()
        cls.addClassCleanup(directory.cleanup)
        from playwright.sync_api import Error, sync_playwright

        try:
            with sync_playwright() as playwright:
                playwright.chromium.launch().close()
        except Error as error:
            raise unittest.SkipTest(f"Requires Playwright Chromium: {str(error).splitlines()[0]}")
        cls.server = threads_fixture.ThreadsServer(directory.name)
        cls.addClassCleanup(cls.server.server_close)
        thread = Thread(target=cls.server.serve_forever, daemon=True)
        thread.start()
        cls.addClassCleanup(thread.join)
        cls.addClassCleanup(cls.server.shutdown)

    def setUp(self):
        downloads = TemporaryDirectory()
        self.addCleanup(downloads.cleanup)
        self.downloads = Path(downloads.name)
        self.server.page_requests.clear()

    def url(self, code):
        return f"{self.server.origin}/@fixture/post/{code}"

    def run_program(self, code, choices=(), launch=None):
        """Run the CLI on the fixture post. By default the test browser is Playwright's Chromium."""
        origin = self.server.origin

        async def chromium(browser_type, channel):
            return await browser_type.launch()

        def route(url):
            return "Threads" if url.startswith(origin + "/@") else site_pages.post_site(url)

        capture = StringIO()
        with (patch("builtins.input", side_effect=(self.url(code), *choices)),
              patch.object(video_fetch, "downloads_folder", return_value=self.downloads),
              patch.object(video_fetch, "post_site", side_effect=route),
              patch.object(video_fetch, "threads_page", side_effect=lambda url: url.startswith(origin + "/@")),
              patch.object(video_fetch, "launch_threads_browser", new=launch or chromium),
              redirect_stdout(capture)):
            status = video_fetch.main()
        return status, capture.getvalue()

    def probe(self, path):
        info = json.loads(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries",
                                                   "stream=codec_type,width,height", "-of", "json", str(path)]))
        picture = next(s for s in info["streams"] if s["codec_type"] == "video")
        return (picture["width"], picture["height"]), any(s["codec_type"] == "audio" for s in info["streams"])

    def assert_nothing_saved(self):
        self.assertEqual(saved_files(self.downloads), [])

    def test_a6_rendered_page_master_saves_the_posts_best_video_and_audio(self):
        status, output = self.run_program(VIDEO)
        self.assertEqual(status, 0, output)
        self.assertIn("Google Chrome opened the signed-out Threads post window.", output)
        self.assertNotIn("without a browser", output)
        self.assertIn("Selected formats: fixture-216v+fixture-a", output)
        self.assertNotIn("generic information extractor", output)
        saved = saved_path(output)
        self.assertEqual(saved.name, "Fixture post.mp4")
        self.assertEqual(self.probe(saved), ((384, 216), True))
        self.assertEqual(saved_files(self.downloads), ["Fixture post.mp4"])
        # The browser read the page; Video Fetch's own request asked for HTML.
        self.assertTrue(any("Video Fetch/" not in agent for _, agent, _ in self.server.page_requests))
        self.assertIn((f"/@fixture/post/{VIDEO}", "Video Fetch/1", ACCEPT), self.server.page_requests)

    def test_a6_carousel_offers_both_videos_and_saves_the_chosen_one(self):
        status, output = self.run_program(CAROUSEL, choices=("2",))
        self.assertEqual(status, 0, output)
        self.assertIn("Stream found (2 titles)", output)
        self.assertIn("1. [DASH] Video 1 — Fixture carousel", output)
        self.assertIn("2. [DASH] Video 2 — Fixture carousel", output)
        self.assertIn("Selected formats: fixture-72v+fixture-a", output)
        self.assertEqual(self.probe(saved_path(output)), ((128, 72), True))

    def test_a6_a_post_without_video_or_without_its_code_saves_nothing(self):
        for code in (TEXT, MISSING):
            with self.subTest(code=code):
                status, output = self.run_program(code)
                self.assertEqual(status, 1, output)
                self.assertIn("No downloadable title found.", output)
                self.assertNotIn("Downloading from", output)
                self.assert_nothing_saved()
        # Without the code in the rendered page, the static page was used as well.
        self.assertIn("Using the Threads page without a browser; quality may be lower.", output)

    def test_a9_without_a_browser_the_static_page_requested_as_html_saves_the_video(self):
        from playwright.async_api import Error

        launch = AsyncMock(side_effect=Error("Chromium distribution 'chrome' is not found"))
        status, output = self.run_program(VIDEO, launch=launch)
        self.assertEqual(status, 0, output)
        self.assertEqual([call.args[1] for call in launch.await_args_list], ["chrome", "msedge"])
        self.assertIn("Using the Threads page without a browser; quality may be lower.", output)
        self.assertIn("Selected formats: fixture-72v+fixture-a", output)
        self.assertEqual(self.probe(saved_path(output)), ((128, 72), True))
        self.assertEqual(self.server.page_requests, [(f"/@fixture/post/{VIDEO}", "Video Fetch/1", ACCEPT)])

    def test_only_threads_pages_are_requested_with_the_html_accept_header(self):
        with patch.object(video_fetch, "threads_page", return_value=False):
            result = video_fetch.fetch(self.url(VIDEO))
        self.assertNotIn(b"FixtureVideo", result.body)
        self.assertNotEqual(self.server.page_requests[-1][2], ACCEPT)
        self.assertTrue(site_pages.threads_page("https://www.threads.net/@a/post/b"))
        self.assertFalse(site_pages.threads_page("https://www.instagram.com/p/b/"))


if __name__ == "__main__":
    unittest.main()
