"""The macOS parts of the shared workflow. Most run on any system; process control needs POSIX."""

from importlib.util import find_spec
import json
import os
from pathlib import Path
import posixpath
import re
import runpy
import signal
import subprocess
import sys
from tempfile import TemporaryDirectory
from textwrap import dedent
from threading import Event, Thread
from time import monotonic, sleep
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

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

    def test_source_runs_on_macos_name_terminal_for_the_downloads_permission(self):
        # Terminal starts a source checkout's window, so macOS lists the permission under Terminal.
        source = run_session.next_action("output-folder", packaged=False, macos=True)
        self.assertIn("Downloads Folder under Terminal", source)
        self.assertNotIn("Video Fetch", source)
        self.assertIn("Downloads Folder under Video Fetch", run_session.next_action("output-folder", packaged=True,
                                                                                     macos=True))
        for packaged in (True, False):
            self.assertEqual(run_session.next_action("output-folder", packaged=packaged, macos=False),
                             run_session.NEXT_ACTIONS["output-folder"])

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


class StubWorker:
    """A run whose receive thread is still busy, as when the app quits during browser discovery."""

    remove_work_folder = run_session.RunWorker.remove_work_folder

    def __init__(self, scratch, finish_in=None, work_folder=None):
        self.scratch = scratch
        self.work_folder = work_folder
        self.stops = 0
        self.release = Event()
        self.receiver = Thread(target=self.receive, args=(finish_in,), daemon=True)
        self.receiver.start()

    def receive(self, finish_in):
        self.release.wait(finish_in)
        if finish_in is not None:
            self.scratch.cleanup()

    def stop(self):
        self.stops += 1
        return True


class CloseWorkerTests(unittest.TestCase):
    def test_closing_window_cleans_scratch_and_work_folder_when_the_receive_thread_does_not_finish(self):
        scratch = TemporaryDirectory(prefix="video-fetch-run-")
        (Path(scratch.name) / "chrome-profile").mkdir()
        downloads = TemporaryDirectory()
        self.addCleanup(downloads.cleanup)
        work = Path(downloads.name) / "Video Fetch" / ".video-fetch-closing"
        work.mkdir(parents=True)
        (work / "video.mp4.part").write_bytes(b"partial")
        worker = StubWorker(scratch, work_folder=work)
        self.addCleanup(worker.release.set)
        started = monotonic()
        run_session.close_worker(worker, timeout=0.2)
        self.assertLess(monotonic() - started, 2)
        self.assertEqual(worker.stops, 1)
        self.assertFalse(Path(scratch.name).exists())
        self.assertEqual(list((Path(downloads.name) / "Video Fetch").iterdir()), [])

    def test_a_stopped_worker_leaves_no_work_folder_and_only_work_folders_are_accepted(self):
        downloads = TemporaryDirectory()
        self.addCleanup(downloads.cleanup)
        output = Path(downloads.name) / "Video Fetch"
        work = output / ".video-fetch-stopped"
        script = Path(downloads.name) / "worker.py"
        script.write_text(dedent("""\
            import json, time
            from pathlib import Path
            folder = Path(json.loads(input()))
            folder.mkdir(parents=True)
            (folder / "video.mp4.part").write_bytes(b"partial")
            print(json.dumps({"kind": "folder", "message": "", "folder": str(folder)}), flush=True)
            time.sleep(30)
            """), encoding="utf-8")
        with patch.object(run_session, "__file__", str(script)):
            worker = run_session.RunWorker(str(work))
        self.addCleanup(worker.stop)
        self.assertEqual(worker.events.get(timeout=20)["kind"], "folder")
        self.assertTrue(work.is_dir())
        worker.stop()
        while worker.events.get(timeout=20)["kind"] != "exit":
            pass
        worker.receiver.join(10)
        self.assertEqual(list(output.iterdir()), [])
        for folder in (str(output), str(output / "video-fetch-x"), str(Path(downloads.name) / ".video-fetch-x"),
                       ".video-fetch-x", "Video Fetch/.video-fetch-x"):
            with self.subTest(folder=folder), self.assertRaises(ValueError):
                run_session.worker_event(json.dumps({"kind": "folder", "message": "", "folder": folder}))

    def test_closing_window_waits_for_the_receive_thread_cleanup(self):
        scratch = TemporaryDirectory(prefix="video-fetch-run-")
        worker = StubWorker(scratch, finish_in=0.1)
        with patch.object(scratch, "cleanup", wraps=scratch.cleanup) as cleanup:
            run_session.close_worker(worker, timeout=5)
        self.assertFalse(worker.receiver.is_alive())
        self.assertEqual(cleanup.call_count, 1)  # Only the receive thread's own cleanup ran.
        self.assertFalse(Path(scratch.name).exists())

    def test_worker_retries_incomplete_stops_and_reports_one_that_never_completes(self):
        for results, note in (([False, False, True], False), ([False] * 21, True)):
            with self.subTest(results=results):
                job = Mock()
                job.close.side_effect = results + [True] * 5
                with patch.object(platform_support, "contain", return_value=job):
                    worker = run_session.RunWorker("invalid")
                events = []
                while not events or events[-1]["kind"] != "exit":
                    events.append(worker.events.get(timeout=20))
                worker.receiver.join(10)
                self.assertGreaterEqual(job.close.call_count, len(results))
                confirmed = [event for event in events if "Could not confirm" in event.get("message", "")]
                self.assertEqual(bool(confirmed), note, events)
                self.assertFalse(Path(worker.scratch.name).exists())


@unittest.skipUnless(sys.platform == "darwin" and find_spec("AppKit"), "AppKit window")
class MacWindowUnitTests(unittest.TestCase):
    def test_closed_stops_the_run_and_removes_its_scratch_before_exit(self):
        import mac_window
        scratch = TemporaryDirectory(prefix="video-fetch-run-")
        worker = StubWorker(scratch)
        self.addCleanup(worker.release.set)
        timer = Mock()
        owner = SimpleNamespace(timer=timer, active=worker)
        with patch.object(run_session, "CLOSE_JOIN_SECONDS", 0.2), \
                patch.object(mac_window, "close_worker",
                             lambda item: run_session.close_worker(item, timeout=0.2)):
            mac_window.MacWindow.closed(owner)
            mac_window.MacWindow.closed(owner)  # applicationWillTerminate: after windowWillClose:
        timer.invalidate.assert_called_once_with()
        self.assertIsNone(owner.timer)
        self.assertIsNone(owner.active)
        self.assertEqual(worker.stops, 1)
        self.assertFalse(Path(scratch.name).exists())

    def test_announcements_post_on_the_shared_application_without_a_main_window(self):
        import mac_window
        application = Mock()
        application.mainWindow.return_value = None
        with patch.object(mac_window, "NSApplication", Mock(**{"sharedApplication.return_value": application})), \
                patch.object(mac_window.AppKit, "NSAccessibilityPostNotificationWithUserInfo") as post:
            mac_window.announce("Browser discovery")
        element, notification, info = post.call_args.args
        self.assertIs(element, application)
        self.assertEqual(notification, mac_window.AppKit.NSAccessibilityAnnouncementRequestedNotification)
        self.assertEqual(info[mac_window.AppKit.NSAccessibilityAnnouncementKey], "Browser discovery")
        # With the real application: the element is NSApplication itself, not PyObjC's NSApp proxy.
        shared = mac_window.NSApplication.sharedApplication()
        if shared.mainWindow() is None:
            with patch.object(mac_window.AppKit, "NSAccessibilityPostNotificationWithUserInfo") as post:
                mac_window.announce("Browser discovery")
            self.assertIs(post.call_args.args[0], shared)
            self.assertIsInstance(post.call_args.args[0], mac_window.NSApplication)

    def test_discovery_poll_lays_out_only_when_the_elapsed_seconds_change(self):
        import mac_window
        from queue import SimpleQueue

        class Label:
            def __init__(self):
                self.value = ""

            def set_text(self, text):
                changed, self.value = text != self.value, text
                return changed

        layouts = []
        owner = SimpleNamespace(active=SimpleNamespace(events=SimpleQueue()), discovering_since=monotonic(),
                                elapsed=Label(), layout=lambda: layouts.append(owner.elapsed.value))
        for _ in range(5):
            mac_window.MacWindow.poll(owner)  # Five 75 ms polls inside one second.
        self.assertEqual(layouts, ["Discovery · 0 s"])
        owner.discovering_since -= 1
        mac_window.MacWindow.poll(owner)
        mac_window.MacWindow.poll(owner)
        self.assertEqual(layouts, ["Discovery · 0 s", "Discovery · 1 s"])


def markdown_links(markdown):
    """Return the file part of each relative Markdown link target."""
    targets = re.findall(r"\]\(([^)\s]+)\)", markdown)
    return [target.partition("#")[0] for target in targets
            if not re.match(r"[a-z][a-z0-9+.-]*:", target, re.IGNORECASE) and not target.startswith("#")]


class MacNoticesTests(unittest.TestCase):
    REPO = Path(__file__).resolve().parents[1]

    def test_staged_inventory_links_resolve_in_notices_and_the_source_archive(self):
        stage = runpy.run_path(str(self.REPO / "packaging/macos/stage.py"))
        inventory = (self.REPO / "docs/macos-dependencies.md").read_text(encoding="utf-8")
        links = {posixpath.normpath(posixpath.join("docs", target)) for target in markdown_links(inventory)}
        self.assertTrue(links)
        # Every linked file is staged at its checkout path, beside the inventory.
        self.assertEqual(links, set(stage["NOTICE_FILES"]) - {"docs/macos-dependencies.md"})
        # The media tools source archive carries the same files at the same paths.
        script = (self.REPO / "scripts/stage-macos-sources.sh").read_text(encoding="utf-8")
        loop = re.search(r"^for path in (.*?); do$", script, re.MULTILINE | re.DOTALL).group(1)
        release = stage["SOURCE_RELEASE"]
        archived = {word.strip('"').replace("$list", f"packaging/macos/sources/{release}/media-tools.tsv")
                    .replace("$release", release) for word in loop.replace("\\\n", " ").split()}
        self.assertEqual(archived, set(stage["NOTICE_FILES"]) | {"LICENSE"})
        with TemporaryDirectory() as directory:
            notices = Path(directory) / "Notices"
            stage["stage_inventory"](notices)
            for name in stage["NOTICE_FILES"]:
                self.assertEqual((notices / name).read_bytes(), (self.REPO / name).read_bytes(), name)
            self.assertEqual((notices / "SOURCE.txt").read_bytes(),
                             (self.REPO / f"packaging/macos/sources/{release}/SOURCE.txt").read_bytes())
            for root in (self.REPO, notices):
                document = root / "docs/macos-dependencies.md"
                for target in markdown_links(inventory):
                    resolved = (document.parent / target).resolve()
                    with self.subTest(root=root.name, link=target):
                        self.assertTrue(resolved.is_file())
                        self.assertTrue(resolved.is_relative_to(root.resolve()))

    def test_every_staged_markdown_file_links_only_to_staged_files(self):
        stage = runpy.run_path(str(self.REPO / "packaging/macos/stage.py"))
        staged = set(stage["NOTICE_FILES"])
        for name in sorted(path for path in staged if path.endswith(".md")):
            text = (self.REPO / name).read_text(encoding="utf-8")
            for target in markdown_links(text):
                linked = posixpath.normpath(posixpath.join(posixpath.dirname(name), target))
                with self.subTest(document=name, link=target):
                    # Notices and the media tools source archive hold only NOTICE_FILES, so a link
                    # to anything else would be broken there.
                    self.assertIn(linked, staged)


TREE = r"""
import os, subprocess, sys, time
# A child in this process group, and a child that leaves for a new session, as Playwright's browsers do.
subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
subprocess.Popen([sys.executable, "-c", "import os, subprocess, sys, time; subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)']); time.sleep(60)"], start_new_session=True)
print("ready", flush=True)
time.sleep(60)
"""


# The worker starts a driver in its own group. The driver starts a browser that leads a new session
# and has a helper, as Playwright's browsers do. The worker prints the driver's and the browser's pid.
BROWSER = "import subprocess, sys, time; subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)']); time.sleep(60)"
DRIVER = ("import subprocess, sys, time; "
          f"p = subprocess.Popen([sys.executable, '-c', {BROWSER!r}], start_new_session=True); "
          "print(p.pid, flush=True); time.sleep(60)")
DRIVER_TREE = f"""
import subprocess, sys, time
driver = subprocess.Popen([sys.executable, "-c", {DRIVER!r}], stdout=subprocess.PIPE, text=True)
print(driver.pid, driver.stdout.readline().strip(), flush=True)
time.sleep(60)
"""


@unittest.skipIf(os.name == "nt", "POSIX process sessions")
class ProcessSessionTests(unittest.TestCase):
    def start_driver_tree(self):
        process = subprocess.Popen([sys.executable, "-c", DRIVER_TREE], stdout=subprocess.PIPE, text=True,
                                   **platform_support.worker_options())
        self.addCleanup(process.wait, 10)
        self.addCleanup(process.stdout.close)
        driver, browser = map(int, process.stdout.readline().split())
        session = platform_support.ProcessSession(process, interval=0.05)
        self.addCleanup(session.close)
        deadline = monotonic() + 10
        # The browser group is recorded with its leader and helper.
        while monotonic() < deadline and len(session.tracked.get(browser, ())) < 2:
            sleep(0.05)
        self.assertEqual(len(session.tracked.get(browser, ())), 2, session.tracked)
        return process, session, driver, browser

    def wait_until_stopped(self, pids):
        deadline = monotonic() + 5
        while monotonic() < deadline and alive(pids):
            sleep(0.1)
        self.assertEqual(alive(pids), set())

    def test_close_stops_a_browser_session_whose_driver_exited_first(self):
        process, session, driver, browser = self.start_driver_tree()
        members = set(session.tracked[browser])
        os.kill(driver, signal.SIGKILL)
        # launchd adopts the browser, so it no longer descends from the worker.
        deadline = monotonic() + 5
        while monotonic() < deadline and any(pid == browser and parent == driver
                                             for pid, parent, _ in platform_support.process_table()):
            sleep(0.05)
        self.assertNotIn(browser, descendants(platform_support.process_table(), process.pid))
        self.assertTrue(session.close())
        process.wait(timeout=10)
        self.wait_until_stopped(members)

    def test_close_signals_recorded_sessions_when_processes_cannot_be_listed_and_can_retry(self):
        process, session, driver, browser = self.start_driver_tree()
        members = set(session.tracked[browser])
        with patch.object(platform_support, "process_table", side_effect=OSError("ps failed")), \
                patch.object(platform_support.os, "killpg", wraps=os.killpg) as killpg:
            self.assertFalse(session.close())
        self.assertFalse(session.closed)
        self.assertIn((browser, signal.SIGKILL), [call.args for call in killpg.call_args_list])
        process.wait(timeout=10)
        self.wait_until_stopped(members)
        self.assertTrue(session.close())
        self.assertTrue(session.closed)
        self.assertTrue(session.close())  # Closing again does nothing.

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
