from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import AsyncMock, Mock, patch

from browser_discovery import BrowserDiscoveryError, launch_browser
import package_runtime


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
                search.assert_not_called()

    def test_source_keeps_existing_tool_lookup_and_js_defaults(self):
        with patch.object(package_runtime, "ROOT", None), patch("shutil.which", return_value="local") as search:
            self.assertEqual(package_runtime.tool("yt-dlp.exe"), "local")
            search.assert_called_once_with("yt-dlp.exe")
            self.assertEqual(package_runtime.js_options(), [])


class PackageBrowserTests(unittest.IsolatedAsyncioTestCase):
    async def test_prefers_edge_and_retries_chrome_only_on_launch_failure(self):
        for unavailable, expected in ((False, ["msedge"]), (True, ["msedge", "chrome"])):
            with self.subTest(unavailable=unavailable), patch.object(package_runtime, "ROOT", Path("package")):
                launched = object()
                chromium = Mock()
                chromium.launch = AsyncMock(side_effect=[RuntimeError(), launched] if unavailable else [launched])
                self.assertIs(await launch_browser(chromium, RuntimeError, 30), launched)
                self.assertEqual([call.kwargs["channel"] for call in chromium.launch.await_args_list], expected)

    async def test_missing_installed_browsers_give_recovery_and_original_dump_action(self):
        chromium = Mock()
        chromium.launch = AsyncMock(side_effect=RuntimeError("unavailable"))
        with patch.object(package_runtime, "ROOT", Path("package")):
            with self.assertRaisesRegex(BrowserDiscoveryError, "Install or repair Microsoft Edge or Google Chrome.*View HTML"):
                await launch_browser(chromium, RuntimeError, 30)
            self.assertEqual(chromium.launch.await_count, 2)
