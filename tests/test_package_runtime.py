from contextlib import asynccontextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock, patch

from browser_discovery import BrowserDiscoveryError, launch_browser
import package_runtime
from download_video import DownloadError, download
from video_fetch import Candidate


class PackageRuntimeTests(unittest.TestCase):
    def test_media_tools_and_javascript_use_the_package_even_with_other_tools_on_path(self):
        with TemporaryDirectory() as directory:
            root = Path(directory) / "Video Fetch"
            (root / "bin").mkdir(parents=True)
            with patch.object(package_runtime, "ROOT", root), patch("shutil.which") as search:
                for name in ("yt-dlp", "ffmpeg", "ffprobe"):
                    expected = root / "bin" / (name + ".exe")
                    with self.assertRaisesRegex(FileNotFoundError, "Repair or reinstall"):
                        package_runtime.tool(name)
                    expected.touch()
                    self.assertEqual(package_runtime.tool(name), str(expected))
                node = root / "runtime/Lib/site-packages/playwright/driver/node.exe"
                self.assertEqual(package_runtime.js_options(), ["--no-js-runtimes", "--js-runtimes", f"node:{node}"])
                with self.assertRaisesRegex(FileNotFoundError, "node.exe.*Repair or reinstall"):
                    download(Candidate("https://www.youtube.com/watch?v=fixture", "YouTube"), root)
                with patch("download_video.run_downloader", return_value=1) as downloader:
                    with self.assertRaisesRegex(DownloadError, "yt-dlp exited"):
                        download(Candidate("https://example.com/video.mp4", "MP4"), root)
                    self.assertTrue(downloader.called)
                node.parent.mkdir(parents=True)
                node.touch()
                self.assertEqual(package_runtime.js_options(require_node=True), package_runtime.js_options())
                search.assert_not_called()

    def test_source_keeps_existing_tool_lookup_and_js_defaults(self):
        with patch.object(package_runtime, "ROOT", None), patch("shutil.which", return_value="local") as search:
            self.assertEqual(package_runtime.tool("yt-dlp.exe"), "local")
            search.assert_called_once_with("yt-dlp.exe")
            self.assertEqual(package_runtime.js_options(), [])


class PackageBrowserTests(unittest.IsolatedAsyncioTestCase):
    api = SimpleNamespace(Error=RuntimeError, TimeoutError=TimeoutError)

    async def test_prefers_edge_and_retries_chrome_only_on_launch_failure(self):
        for unavailable, expected in ((False, ["msedge"]), (True, ["msedge", "chrome"])):
            with self.subTest(unavailable=unavailable), patch.object(package_runtime, "ROOT", Path("package")), \
                    patch("browser_discovery.monotonic", return_value=0):
                launched = object()
                chromium = Mock()
                chromium.launch = AsyncMock(side_effect=[RuntimeError(), launched] if unavailable else [launched])
                self.assertIs(await launch_browser(chromium, self.api, 30), launched)
                calls = chromium.launch.await_args_list
                self.assertEqual([call.kwargs["channel"] for call in calls], expected)
                self.assertTrue(all(call.kwargs["chromium_sandbox"] for call in calls))
                self.assertGreater(calls[0].kwargs["timeout"], 6000)

    async def test_missing_installed_browsers_give_a_recovery_action(self):
        chromium = Mock()
        chromium.launch = AsyncMock(side_effect=RuntimeError("unavailable"))
        with patch.object(package_runtime, "ROOT", Path("package")), \
                patch("browser_discovery.monotonic", return_value=0):
            with self.assertRaisesRegex(BrowserDiscoveryError,
                                        r"^Install or repair Microsoft Edge or Google Chrome, then retry\.$"):
                await launch_browser(chromium, self.api, 30)
            self.assertEqual(chromium.launch.await_count, 2)

    async def test_timeout_leaves_remaining_time_for_chrome_and_reports_a_slow_edge(self):
        chromium = Mock()
        chromium.launch = AsyncMock(side_effect=[TimeoutError(), RuntimeError("unavailable")])
        with patch.object(package_runtime, "ROOT", Path("package")), \
                patch("browser_discovery.monotonic", side_effect=[4, 17]):
            with self.assertRaisesRegex(BrowserDiscoveryError,
                                        r"^Timed out starting Microsoft Edge\. Retry after the browser finishes starting\.$"):
                await launch_browser(chromium, self.api, 30)
        edge, chrome = chromium.launch.await_args_list
        self.assertEqual((edge.kwargs["timeout"], chrome.kwargs["timeout"]), (13000, 13000))

    async def test_source_launch_keeps_playwright_defaults(self):
        chromium = Mock()
        chromium.launch = AsyncMock()
        with patch.object(package_runtime, "ROOT", None):
            await launch_browser(chromium, self.api, 30)
        chromium.launch.assert_awaited_once_with()


class VimeoLaunchTests(unittest.TestCase):
    def test_both_signed_out_channels_get_the_package_sandbox_option(self):
        try:
            from playwright.async_api import Error
        except ImportError:
            self.skipTest("requires Playwright")
        from vimeo_player import discover_vimeo
        launch = AsyncMock(side_effect=Error("unavailable"))

        @asynccontextmanager
        async def driver(api):
            yield SimpleNamespace(chromium=SimpleNamespace(launch=launch))

        for root in (None, Path("package")):
            with self.subTest(root=root), patch.object(package_runtime, "ROOT", root), \
                    patch("vimeo_player.playwright_driver", driver):
                launch.reset_mock()
                self.assertIsNone(discover_vimeo("https://vimeo.com/1", "1"))
                options = {"chromium_sandbox": True} if root else {}
                self.assertEqual([call.kwargs for call in launch.await_args_list],
                                 [dict(channel=name, headless=False, **options) for name in ("chrome", "msedge")])
