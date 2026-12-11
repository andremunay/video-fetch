"""The macOS parts of the shared workflow. Most run on any system; process control needs POSIX."""

import os
from pathlib import Path
import signal
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic, sleep
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import browser_discovery
import http_transport
import package_runtime
import platform_support
import run_session


class MacLayoutTests(unittest.TestCase):
    def test_app_bundle_uses_its_own_tools_node_and_mac_recovery_text(self):
        with TemporaryDirectory() as directory:
            root = Path(directory) / "Video Fetch.app" / "Contents" / "Resources"
            (root / "bin").mkdir(parents=True)
            with patch.object(package_runtime, "ROOT", root), patch.object(package_runtime, "MAC_APP", True), \
                    patch("shutil.which") as search:
                with self.assertRaisesRegex(FileNotFoundError, r"packaged ffmpeg is missing\. Download Video Fetch "
                                            r"again from andremunay\.com/video-fetch"):
                    package_runtime.tool("ffmpeg.exe")
                (root / "bin" / "ffmpeg").touch()
                self.assertEqual(package_runtime.tool("ffmpeg"), str(root / "bin" / "ffmpeg"))
                version = f"python{sys.version_info.major}.{sys.version_info.minor}"
                node = root / "python" / "lib" / version / "site-packages" / "playwright" / "driver" / "node"
                self.assertEqual(package_runtime.js_options()[-1], f"node:{node}")
                with self.assertRaisesRegex(FileNotFoundError, "packaged node is missing"):
                    package_runtime.js_options(require_node=True)
                with patch.dict(os.environ, {}, clear=False):
                    package_runtime.configure_environment()
                    self.assertEqual(os.environ["PLAYWRIGHT_NODEJS_PATH"], str(node))
                search.assert_not_called()

    def test_the_mac_package_tries_chrome_before_edge_and_windows_keeps_edge_first(self):
        with patch.object(package_runtime, "MAC_APP", True):
            self.assertEqual([name for name, _ in browser_discovery.installed_browsers()], ["chrome", "msedge"])
        with patch.object(package_runtime, "MAC_APP", False):
            self.assertEqual([name for name, _ in browser_discovery.installed_browsers()], ["msedge", "chrome"])

    def test_https_uses_the_system_trust_store_on_windows_and_macos(self):
        for system, expected in (("darwin", True), ("win32", True), ("linux", False)):
            # Replace only the module's view of sys, so ssl keeps the real platform.
            with patch.object(http_transport, "sys", SimpleNamespace(platform=system)):
                handlers = http_transport.build_opener().handlers
                self.assertEqual(any(isinstance(item, http_transport.NativeHTTPSHandler) for item in handlers),
                                 expected, system)


class MacMessagesTests(unittest.TestCase):
    def test_mac_next_actions_name_mac_recovery_and_windows_text_is_unchanged(self):
        self.assertEqual(run_session.next_action("browser-missing", packaged=True, macos=True),
                         "Install or repair Google Chrome or Microsoft Edge, then try again.")
        self.assertIn("andremunay.com/video-fetch",
                      run_session.next_action("dependency-missing", packaged=True, macos=True))
        self.assertIn("Files & Folders", run_session.next_action("output-folder", packaged=True, macos=True))
        self.assertEqual(run_session.next_action("no-media", packaged=True, macos=True),
                         run_session.NEXT_ACTIONS["no-media"])
        for code, text in run_session.NEXT_ACTIONS.items():
            self.assertEqual(run_session.next_action(code, packaged=True, macos=False), text)
        self.assertEqual(run_session.next_action("dependency-missing", packaged=False, macos=True),
                         run_session.SOURCE_DEPENDENCY_ACTION)

    def test_mac_support_summary_reports_the_macos_version_with_plain_newlines(self):
        text = run_session.support_summary(version="1.1.0.0", outcome="Failed", stage="Browser discovery",
                                           code="no-media", input_kind="page", host="example.com",
                                           macos="27.2.1", newline="\n")
        self.assertEqual(text.splitlines()[:3], ["Video Fetch support summary", "App version: 1.1.0.0",
                                                 "macOS: 27.2.1"])
        self.assertNotIn("\r", text)
        self.assertNotIn("Windows", text)

    def test_system_field_names_the_running_system(self):
        label, version = platform_support.system_field()
        self.assertEqual(label, "macOS" if sys.platform == "darwin" else "Windows")
        self.assertTrue(version)


TREE = r"""
import os, subprocess, sys, time
# A child in this process group, and a child that leaves for a new session, as Playwright's browsers do.
subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
subprocess.Popen([sys.executable, "-c", "import os, subprocess, sys, time; subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)']); time.sleep(60)"], start_new_session=True)
print("ready", flush=True)
time.sleep(60)
"""


@unittest.skipIf(os.name == "nt", "POSIX process sessions")
class ProcessSessionTests(unittest.TestCase):
    def test_close_stops_the_worker_its_group_and_detached_sessions(self):
        process = subprocess.Popen([sys.executable, "-c", TREE], stdout=subprocess.PIPE, text=True,
                                   **platform_support.worker_options())
        self.addCleanup(process.wait)
        self.assertEqual(process.stdout.readline().strip(), "ready")
        deadline = monotonic() + 10
        while monotonic() < deadline:
            table = platform_support.process_table()
            tree = descendants(table, process.pid)
            if len(tree) >= 4:
                break
            sleep(0.1)
        self.assertGreaterEqual(len(tree), 4, tree)
        self.assertGreater(len({group for pid, _, group in table if pid in tree}), 1)
        self.assertNotEqual(os.getpgid(0), process.pid)
        platform_support.contain(process).close()
        process.wait(timeout=10)
        self.assertEqual(process.returncode, -signal.SIGKILL)
        deadline = monotonic() + 5
        while monotonic() < deadline and alive(tree):
            sleep(0.1)
        self.assertEqual(alive(tree), set())


def descendants(table, root):
    children = {}
    for pid, parent, _ in table:
        children.setdefault(parent, []).append(pid)
    found, pending = {root}, [root]
    while pending:
        for child in children.get(pending.pop(), []):
            found.add(child)
            pending.append(child)
    return found


def alive(pids):
    living = set()
    for pid in pids:
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            continue
        except PermissionError:
            pass
        # A killed child stays a zombie until its parent reaps it; zombies have no running code.
        state = subprocess.run(["/bin/ps", "-o", "stat=", "-p", str(pid)], capture_output=True, text=True).stdout
        if state.strip() and not state.strip().startswith("Z"):
            living.add(pid)
    return living


if __name__ == "__main__":
    unittest.main()
