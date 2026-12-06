import json
import os
from pathlib import Path
from queue import SimpleQueue
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from textwrap import dedent
from time import monotonic, sleep
import unittest
from unittest.mock import Mock, patch

from download_video import DownloadError, downloader_line, run_downloader
from progress_events import event_sink
from video_fetch import run


class ProgressEventsTests(unittest.TestCase):
    def setUp(self):
        self.events = []
        token = event_sink.set(self.events.append)
        self.addCleanup(event_sink.reset, token)

    def test_progress_has_per_format_labels_and_uses_bytes_until_total_is_known(self):
        for video, audio, tag in (("h264", "aac", "Video and audio"), ("h264", "none", "Video"),
                                  ("none", "aac", "Audio"), (None, None, "Media")):
            with self.subTest(tag=tag):
                info = json.dumps({"vcodec": video, "acodec": audio, "format_id": "123"})
                downloader_line(f'transfer\t{info}\t{{"downloaded_bytes": 1234}}')
                self.assertEqual(self.events[-1]["stage"], f"{tag} transfer (123)")
                self.assertIsNone(self.events[-1]["percent"])
                self.assertIn("1,234 bytes received", self.events[-1]["message"])
                downloader_line(f'transfer\t{info}\t{{"downloaded_bytes":2,"total_bytes":8,"speed":1024,"eta":61}}')
                self.assertEqual(self.events[-1]["percent"], 25)
                self.assertIn("25.0% · 1.0 KiB/s · ETA 1:01", self.events[-1]["message"])

    def test_merger_emitted_only_when_the_merger_starts(self):
        for processor, state in (("MoveFiles", "started"), ("Merger", "started"), ("Merger", "finished")):
            downloader_line("postprocess\t" + json.dumps({"postprocessor": processor, "status": state}))
        self.assertEqual([event["stage"] for event in self.events], ["Merging video and audio"])

    def test_estimated_total_is_labeled_and_exact_total_takes_precedence(self):
        progress = {"downloaded_bytes": 100, "total_bytes_estimate": 400}
        for exact, percent, displayed in ((None, 25, "≈25.0%"), (200, 50, "— 50.0%")):
            progress["total_bytes"] = exact
            downloader_line("transfer\t{}\t" + json.dumps(progress))
            self.assertEqual(self.events[-1]["percent"], percent)
            self.assertIn(displayed, self.events[-1]["message"])

    def test_unreadable_download_progress_does_not_stop_draining_stdout(self):
        command = "print('transfer\\t{}\\tbad'); print('x' * 70000); print('last diagnostic')"
        self.assertEqual(run_downloader([sys.executable, "-c", command]), 0)
        self.assertIn("unreadable progress", self.events[0]["message"])
        self.assertEqual(self.events[-1]["message"], "last diagnostic")

    def test_site_denial_preserves_upstream_message_and_reports_the_site(self):
        command = "print('ERROR: [vimeo] Account authentication is required'); raise SystemExit(1)"
        with self.assertRaisesRegex(DownloadError, "Vimeo denied signed-out access"):
            run_downloader([sys.executable, "-c", command], site="Vimeo")
        self.assertIn("Account authentication is required", self.events[-1]["message"])

    def test_cdn_transfer_errors_preserve_the_diagnostic(self):
        for status in (401, 403):
            message = f"ERROR: unable to download video data: HTTP Error {status} from CDN"
            command = f"print({message!r}); raise SystemExit(1)"
            self.assertEqual(run_downloader([sys.executable, "-c", command], site="Instagram"), 1)
            self.assertEqual(self.events[-1]["message"], message)

    def test_invalid_input_reports_its_stage(self):
        self.assertEqual(run("not a URL"), 1)
        self.assertEqual(self.events[-1]["stage"], "URL entry")
        self.assertEqual(self.events[-1]["kind"], "error")

    def test_error_events_carry_stable_codes_and_unchanged_messages(self):
        from http.server import ThreadingHTTPServer
        import socket
        from threading import Thread
        import package_runtime
        import video_fetch
        from step1_fixture import FixtureHandler

        self.assertEqual(run("not a URL"), 1)
        self.assertEqual((self.events[-1]["code"], self.events[-1]["message"]),
                         ("invalid-url", "Input error: Enter a complete HTTP or HTTPS URL."))
        with socket.socket() as unused:
            unused.bind(("127.0.0.1", 0))
            port = unused.getsockname()[1]
        self.assertEqual(run(f"http://127.0.0.1:{port}/closed"), 1)
        self.assertEqual(self.events[-1]["code"], "network")
        self.assertTrue(self.events[-1]["message"].startswith("Page retrieval failed: "))
        with ThreadingHTTPServer(("127.0.0.1", 0), FixtureHandler) as server, TemporaryDirectory() as folder:
            Thread(target=server.serve_forever, daemon=True).start()
            self.addCleanup(server.shutdown)
            origin = f"http://127.0.0.1:{server.server_port}"
            self.assertEqual(run(origin + "/missing"), 1)
            self.assertEqual(self.events[-1]["code"], "http-error")
            self.assertEqual(self.events[-1]["message"],
                             f"Page retrieval failed: HTTP 404 returned for {origin}/missing")

            def missing(name):
                raise package_runtime.MissingComponent(
                    f"The packaged {name}.exe is missing. Repair or reinstall Video Fetch.")

            with patch.object(video_fetch, "create_run_folder", return_value=Path(folder)), \
                    patch.object(package_runtime, "tool", side_effect=missing):
                self.assertEqual(run(origin + "/direct.mp4"), 1)
            self.assertEqual(self.events[-1]["code"], "dependency-missing")
            self.assertIn("Repair or reinstall Video Fetch", self.events[-1]["message"])
            self.assertTrue(any(event.get("input") == "direct media" for event in self.events))

    def test_downloader_exits_with_final_diagnostic_while_descendant_holds_pipe(self):
        with TemporaryDirectory() as work:
            release = Path(work) / "release"
            descendant = dedent(f"""\
                from pathlib import Path
                from time import sleep, monotonic
                deadline = monotonic() + 8
                while Path({work!r}).exists() and not Path({str(release)!r}).exists() and monotonic() < deadline:
                    sleep(0.02)
                """)
            command = ("import subprocess, sys; "
                       f"subprocess.Popen([sys.executable, '-c', {descendant!r}], stdout=sys.stdout); "
                       "print('final diagnostic', end='', flush=True); sys.exit(7)")
            start = monotonic()
            try:
                self.assertEqual(run_downloader([sys.executable, "-c", command]), 7)
                self.assertLess(monotonic() - start, 5)
                self.assertEqual(self.events[-1]["message"], "final diagnostic")
            finally:
                release.touch()

    @unittest.skipUnless(os.name == "nt", "Windows console control event")
    def test_ctrl_c_cancels_browser_scan_and_joins_discovery_thread(self):
        script = dedent("""\
            import asyncio, ctypes, sys, threading, time
            from browser_download import browser_downloads, discover_in_session

            async def scan(retain):
                loop = asyncio.get_running_loop()
                def interrupt():
                    global started
                    started = time.monotonic()
                    print('Ctrl+C', ctypes.windll.kernel32.GenerateConsoleCtrlEvent(0, 0), flush=True)
                loop.call_later(0.2, interrupt)
                try:
                    await asyncio.sleep(30)
                finally:
                    print('Browser scan cleaned up', flush=True)
            try:
                with browser_downloads():
                    discover_in_session(scan)
            except KeyboardInterrupt:
                assert all(t.name != 'Video Fetch browser' for t in threading.enumerate())
                assert time.monotonic() - started < 3
                print('Joined browser thread', flush=True)
                sys.exit(1)
            """)
        start = subprocess.STARTUPINFO()
        start.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        result = subprocess.run([sys.executable, "-c", script], capture_output=True, timeout=20,
                                creationflags=subprocess.CREATE_NEW_CONSOLE, startupinfo=start)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn(b"Ctrl+C 1", result.stdout)
        self.assertIn(b"Browser scan cleaned up", result.stdout)
        self.assertIn(b"Joined browser thread", result.stdout)

    @unittest.skipUnless(os.name == "nt", "Windows console control event")
    def test_ctrl_c_with_temporarily_blocked_cli_output(self):
        # Deliver a real Ctrl+C in a private console while a progress line
        # exceeds the CLI's redirected stdout pipe. Then resume reading.
        script = dedent("""\
            import ctypes, sys, threading, time
            from pathlib import Path
            from download_video import run_downloader
            from progress_events import event_sink

            writing = threading.Event()
            def sink(event):
                writing.set()
                print(event["message"], flush=True)

            def interrupt():
                writing.wait()
                time.sleep(0.15)
                delivered = ctypes.windll.kernel32.GenerateConsoleCtrlEvent(0, 0)
                Path(sys.argv[1]).write_text(str(delivered))

            event_sink.set(sink)
            threading.Thread(target=interrupt, daemon=True).start()
            try:
                run_downloader([sys.executable, "-c", "import time; print('x' * 262144, flush=True); time.sleep(15)"])
            except KeyboardInterrupt:
                print("Download interrupted. Run incomplete.", flush=True)
                sys.exit(1)
            """)
        start = subprocess.STARTUPINFO()
        start.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        with TemporaryDirectory() as work:
            signal_sent = Path(work) / "signal"
            with subprocess.Popen([sys.executable, "-c", script, str(signal_sent)], stdout=subprocess.PIPE,
                                  stderr=subprocess.PIPE, creationflags=subprocess.CREATE_NEW_CONSOLE,
                                  startupinfo=start) as cli:
                try:
                    deadline = monotonic() + 8
                    while not signal_sent.exists() and monotonic() < deadline:
                        sleep(0.05)
                    self.assertTrue(signal_sent.exists())
                    output, errors = cli.communicate(timeout=6)
                    self.assertEqual(signal_sent.read_text(), "1")
                    self.assertEqual(errors, b"")
                    self.assertEqual(cli.returncode, 1)
                    self.assertIn(b"Download interrupted. Run incomplete.", output)
                finally:
                    cli.kill()


@unittest.skipUnless(os.name == "nt", "Windows worker containment")
class WindowWorkerTests(unittest.TestCase):
    def test_launcher_reports_window_startup_and_application_import_failures(self):
        repository = Path(__file__).resolve().parents[1]
        with TemporaryDirectory() as work:
            for name, module, diagnostic in (
                ("failing", "def create_window():\n    raise RuntimeError('fixture window failure')\n",
                 "RuntimeError: fixture window failure"),
                ("missing", None, "No module named 'progress_window'"),
            ):
                with self.subTest(diagnostic=diagnostic):
                    fixture = Path(work) / name
                    fixture.mkdir()
                    for copied in ("Video Fetch.cmd", "launch_window.py"):
                        shutil.copyfile(repository / copied, fixture / copied)
                    if module:
                        (fixture / "progress_window.py").write_text(module, encoding="utf-8")
                    # Explorer resolves the launcher in its own folder. Some shells disable that lookup.
                    env = {key: value for key, value in os.environ.items()
                           if key.upper() != "NODEFAULTCURRENTDIRECTORYINEXEPATH"}
                    result = subprocess.run(
                        ["cmd", "/d", "/c", "Video Fetch.cmd"], cwd=fixture, input="\n", capture_output=True,
                        env={**env, "PYTHONPATH": ""}, text=True, timeout=20,
                    )
                    self.assertEqual(result.returncode, 1)
                    self.assertIn(diagnostic, result.stdout)
                    self.assertIn("repair your Python installation", result.stdout)
                    self.assertNotIn("Tcl", result.stdout)

    def test_runtime_window_does_not_use_tkinter(self):
        code = ("import sys, progress_window, launch_window; "
                "print(sorted(name for name in sys.modules if name.split('.')[0] in {'tkinter', '_tkinter'}))")
        result = subprocess.run([sys.executable, "-c", code], cwd=Path(__file__).resolve().parents[1],
                                capture_output=True, text=True, timeout=20, check=True)
        self.assertEqual(result.stdout.strip(), "[]")

    def window(self, show=False):
        from progress_window import ProgressWindow

        window = ProgressWindow(show=False)
        if show:
            # Visible to UI Automation and focus, without taking the foreground.
            import win32_ui
            win32_ui.user32.ShowWindow(window.hwnd, win32_ui.SW_SHOWNOACTIVATE)
        self.addCleanup(window.destroy)
        self.addCleanup(lambda: self.assertEqual(window.callback_errors, []))
        return window

    def fixture_worker(self, script, url="fixture"):
        import progress_window

        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        path = Path(temporary.name) / "worker.py"
        path.write_text(dedent(script), encoding="utf-8")
        with patch.object(progress_window, "__file__", str(path)):
            worker = progress_window.RunWorker(url)
        self.addCleanup(worker.stop)
        return worker

    def events_to_exit(self, worker):
        events = []
        while not events or events[-1]["kind"] != "exit":
            events.append(worker.events.get(timeout=5))
        self.assertTrue(worker.events.empty())
        return events

    @staticmethod
    def editable(control):
        import win32_ui

        return not win32_ui.user32.GetWindowLongW(control.hwnd, -16) & win32_ui.ES_READONLY

    def test_bad_live_worker_is_stopped_and_controls_recover(self):
        for bad_line in ("not JSON", "[]", '{"kind":"html","message":"missing file path"}'):
            with self.subTest(line=bad_line):
                window = self.window()
                worker = self.fixture_worker(f"import time; input(); print({bad_line!r},flush=True); time.sleep(20)")
                with patch("progress_window.RunWorker", return_value=worker):
                    window.start()
                self.assertFalse(self.editable(window.url))
                deadline = monotonic() + 5
                while window.active and monotonic() < deadline:
                    window.pump()
                    sleep(0.01)
                self.assertIsNone(window.active)
                self.assertTrue(window.start_button.enabled())
                self.assertTrue(self.editable(window.url))
                self.assertIn("Failed", window.status.text())
                self.assertIn("Copy support summary and report the problem", window.status.text())
                history = window.history.text()
                self.assertEqual(history.count("Could not read worker progress"), 1)
                self.assertEqual(history.count("Run incomplete."), 1)
                self.assertFalse(Path(worker.scratch.name).exists())

    def test_invalid_worker_event_shapes_never_reach_the_window(self):
        from progress_window import worker_event

        for event in (None, 123, {}, {"kind": []}, {"kind": "exit", "status": 0},
                      {"kind": "note"}, {"kind": "note", "message": 7},
                      {"kind": "stage", "stage": []}, {"kind": "folder", "folder": None},
                      {"kind": "rendered", "path": 1}, {"kind": "success", "path": "bad\x00path"},
                      {"kind": "choices", "titles": []}, {"kind": "choices", "titles": ["ok", 3]},
                      {"kind": "stage", "stage": "\ud800"},
                      {"kind": "transfer", "stage": "Video", "percent": False, "finished": False},
                      {"kind": "transfer", "stage": "Video", "percent": 101, "finished": True},
                      {"kind": "transfer", "stage": "Video", "percent": None, "finished": "false"},
                      {"kind": "transfer", "stage": "Video", "finished": False},
                      {"kind": "error", "code": "not-a-code"}, {"kind": "error", "code": 7},
                      {"kind": "note", "code": "network"}, {"kind": "note", "input": "page"},
                      {"kind": "success", "path": "video.mp4", "formats": 7}):
            if isinstance(event, dict) and event.get("kind") not in ("note", "exit"):
                event["message"] = ""
            elif isinstance(event, dict) and event.get("kind") == "note" and len(event) > 1 and "message" not in event:
                event["message"] = "text"
            with self.subTest(event=event), self.assertRaises(ValueError):
                worker_event(json.dumps(event))
        for valid in ({"kind": "error", "message": "x", "code": "no-media"},
                      {"kind": "note", "message": "x", "input": "direct media"},
                      {"kind": "success", "message": "x", "path": "video.mp4", "formats": "450"}):
            self.assertEqual(worker_event(json.dumps(valid)), valid)

    def test_normal_worker_exit_releases_descendant_holding_scratch_and_stdout(self):
        descendant = ("from pathlib import Path; import tempfile,time; "
                      "locked=(Path(tempfile.gettempdir())/'locked').open('wb'); time.sleep(20)")
        worker = self.fixture_worker(f"""\
            import json, subprocess, sys, tempfile, time
            from pathlib import Path
            input()
            child = subprocess.Popen([sys.executable, "-c", {descendant!r}], stdout=sys.stdout)
            while not (Path(tempfile.gettempdir()) / "locked").exists():
                time.sleep(0.01)
            print(json.dumps({{"kind": "note", "message": "file locked"}}))
            sys.exit(7)
            """)
        events = self.events_to_exit(worker)
        self.assertEqual(events, [{"kind": "note", "message": "file locked"}, {"kind": "exit", "status": 7}])
        self.assertFalse(Path(worker.scratch.name).exists())

    def test_discovery_clock_clears_on_transition_and_unexpected_exit(self):
        window = self.window()
        for event in ({"kind": "choices", "titles": ["First", "Second"]},
                      {"kind": "stage", "stage": "Title selection"},
                      {"kind": "transfer", "stage": "Video transfer", "percent": 25, "finished": False},
                      {"kind": "success", "path": "video.mp4"}, {"kind": "error"}, {"kind": "cancelled"}, None):
            with self.subTest(event=event):
                window.show({"kind": "stage", "stage": "Browser discovery", "message": "Waiting"})
                window.elapsed.set_text("Discovery · 3 s")
                if event:
                    window.show({**event, "message": "next"})
                else:
                    window.active = Mock()
                    window.finish(7)
                self.assertIsNone(window.discovering_since)
                self.assertEqual(window.elapsed.text(), "")

    def test_cancel_at_dump_publication_boundaries(self):
        import video_fetch

        body = b"<html>complete HTML</html>"
        for published in (False, True):
            with self.subTest(published=published), TemporaryDirectory() as work:
                worker = self.fixture_worker(f"""\
                    import json, sys, time
                    from pathlib import Path
                    sys.path.insert(0, {str(Path(video_fetch.__file__).parent)!r})
                    import video_fetch
                    folder = Path(json.loads(input()))
                    video_fetch.create_run_folder = lambda: folder
                    write = Path.write_bytes

                    def partial_write(path, data):
                        write(path, data[:6])
                        print(json.dumps({{"kind": "note", "message": "partial"}}), flush=True)
                        time.sleep(20)

                    if not {published}:
                        Path.write_bytes = partial_write
                    video_fetch.save_dump({body!r})
                    print(json.dumps({{"kind": "note", "message": "published"}}), flush=True)
                    time.sleep(20)
                    """, url=work)
                window = self.window()
                window.active = worker
                window.folder = Path(work)
                event = worker.events.get(timeout=5)
                self.assertEqual(event["message"], "published" if published else "partial")
                window.interrupt()
                terminal, = self.events_to_exit(worker)
                window.finish(terminal["status"])
                self.assertEqual(window.view.enabled(), published)
                self.assertIn("Cancelled", window.status.text())
                if published:
                    self.assertEqual(window.html.read_bytes(), body)
                else:
                    self.assertIsNone(window.html)
                    self.assertFalse((Path(work) / "page.dump").exists())

    def test_window_keeps_transfer_boundaries_and_shows_success_only_after_exit(self):
        window = self.window()
        window.active = Mock()
        for message, percent, finished in (("1,024 bytes received", None, False),
                                           ("2,048 bytes received", None, False), ("100%", 100, True)):
            window.show({"kind": "transfer", "message": message, "stage": "Media transfer",
                         "percent": percent, "finished": finished})
            self.assertEqual(window.detail.text(), message)
        self.assertEqual(window.progress_value(), 100)
        window.show({"kind": "stage", "message": "Verifying", "stage": "FFmpeg verification"})
        window.show({"kind": "success", "message": "Saved video", "path": "video.mp4"})
        self.assertEqual(window.status.text(), "FFmpeg verification")
        self.assertFalse(window.open_video.enabled())
        window.finish(0)
        self.assertEqual(window.status.text(), "Verified · Download complete")
        self.assertEqual(window.history_lines(), ["1,024 bytes received", "100%", "Verifying", "Saved video"])

    def test_closing_job_terminates_the_grandchild(self):
        import _winapi
        from windows_job import WindowsJob

        code = ("import subprocess, sys; input(); "
                "child=subprocess.Popen([sys.executable,'-c','import time;time.sleep(60)']); "
                "print(child.pid,flush=True); child.wait()")
        with subprocess.Popen([sys.executable, "-c", code], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              text=True) as parent:
            self.addCleanup(parent.kill)
            job = WindowsJob(parent.pid)
            try:
                parent.stdin.write("go\n")
                parent.stdin.flush()
                child = _winapi.OpenProcess(0x100000, False, int(parent.stdout.readline()))
                try:
                    job.close()
                    parent.wait(timeout=5)
                    self.assertEqual(_winapi.WaitForSingleObject(child, 5000), _winapi.WAIT_OBJECT_0)
                finally:
                    _winapi.CloseHandle(child)
            finally:
                job.close()

    def test_worker_cleans_parent_owned_scratch_and_finishes_with_error_event(self):
        from progress_window import RunWorker

        worker = RunWorker("invalid")
        self.addCleanup(worker.stop)
        scratch = Path(worker.scratch.name)
        events = []
        while not events or events[-1]["kind"] != "exit":
            events.append(worker.events.get(timeout=10))
        self.assertEqual([event["kind"] for event in events], ["error", "exit"])
        self.assertEqual(events[0]["code"], "invalid-url")
        self.assertEqual(events[-1]["status"], 1)
        self.assertFalse(scratch.exists())


@unittest.skipUnless(os.name == "nt", "Windows window")
class FirstDownloadWindowTests(unittest.TestCase):
    TOKEN = "VF-DUMMY-TOKEN-8c41"

    def window(self, show=False):
        from progress_window import ProgressWindow

        window = ProgressWindow(show=False)
        if show:
            # Visible to UI Automation and focus, without taking the foreground.
            import win32_ui
            win32_ui.user32.ShowWindow(window.hwnd, win32_ui.SW_SHOWNOACTIVATE)
        self.addCleanup(window.destroy)
        self.addCleanup(lambda: self.assertEqual(window.callback_errors, []))
        window.active = Mock()
        return window

    def run_folder(self, *names):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        folder = Path(temporary.name)
        for name in names:
            (folder / name).write_bytes(b"<html>original</html>" if name.endswith(".dump") else b"video")
        return folder

    def test_each_failure_code_has_a_plain_next_action(self):
        from progress_events import ERROR_CODES
        from progress_window import NEXT_ACTIONS, next_action

        self.assertEqual(set(NEXT_ACTIONS), ERROR_CODES)
        expected = {
            "invalid-url": "Check that the link is complete and try again.",
            "browser-missing": "Install or repair Microsoft Edge or Google Chrome, then try again.",
            "no-media": "This page has no downloadable video. Choose View HTML to see what was saved.",
        }
        for code in ERROR_CODES:
            with self.subTest(code=code):
                action = next_action(code, packaged=True)
                self.assertTrue(action.endswith("."))
                if code in expected:
                    self.assertEqual(action, expected[code])
        self.assertEqual(next_action("dependency-missing", packaged=True),
                         "Repair or reinstall Video Fetch from Settings > Apps.")
        self.assertIn("Install the missing component", next_action("dependency-missing", packaged=False))
        self.assertEqual(next_action(None), NEXT_ACTIONS["unexpected"])
        for code in ("invalid-url", "network", "no-media", "browser-missing"):
            with self.subTest(window=code):
                window = self.window()
                window.show({"kind": "stage", "message": "", "stage": "Browser discovery"})
                window.show({"kind": "error", "message": "Something failed", "code": code})
                window.finish(1)
                self.assertEqual(window.status.text(), f"Failed · Browser discovery. {next_action(code)}")

    def test_open_video_and_folder_follow_only_a_verified_success(self):
        folder = self.run_folder("page.dump", "video.mp4")
        video = folder / "video.mp4"
        window = self.window()
        self.assertFalse(window.open_video.enabled())
        self.assertFalse(window.open.enabled())
        window.show({"kind": "html", "message": "Saved HTML", "path": str(folder / "page.dump")})
        window.show({"kind": "success", "message": f"Selected formats: 450\nSaved video: {video}", "path": str(video),
                     "formats": "450"})
        self.assertFalse(window.open_video.enabled())
        window.finish(0)
        self.assertTrue(window.open_video.enabled())
        self.assertTrue(window.open.enabled())
        self.assertEqual(window.location_label.text(), "Saved video")
        self.assertEqual(window.location.text(), str(video))
        self.assertTrue(window.location.visible())
        self.assertEqual(window.format.text(), "450")
        self.assertTrue(window.open_video.focused())
        with patch("os.startfile") as start:
            window.open_saved_video()
            window.open_folder()
        self.assertEqual(start.call_args_list, [((video,),), ((folder,),)])

        for status, events in ((1, [{"kind": "error", "message": "Download failed", "code": "download-failed"}]),
                               (7, [{"kind": "success", "message": "", "path": str(video)}])):
            with self.subTest(status=status):
                window = self.window()
                window.show({"kind": "html", "message": "Saved HTML", "path": str(folder / "page.dump")})
                for event in events:
                    window.show(event)
                window.finish(status)
                self.assertFalse(window.open_video.enabled())
                self.assertTrue(window.open.enabled())
                self.assertEqual(window.location_label.text(), "Run folder")
                self.assertEqual(window.location.text(), str(folder))

    def test_details_keep_the_original_html_after_discovery_failure(self):
        folder = self.run_folder("page.dump", "rendered.dump")
        window = self.window()
        self.assertFalse(window.view.visible())
        window.show({"kind": "folder", "message": "", "folder": str(folder)})
        window.show({"kind": "stage", "message": "", "stage": "Browser discovery"})
        window.show({"kind": "error", "message": "Browser discovery failed: No HLS or MP4 source found.",
                     "code": "no-media"})
        window.finish(1)
        self.assertTrue(window.details_open)
        self.assertEqual(window.details.text(), "Hide d&etails")
        self.assertTrue(window.view.visible() and window.view.enabled())
        self.assertTrue(window.rendered_view.visible() and window.rendered_view.enabled())
        self.assertEqual(window.html, folder / "page.dump")
        self.assertTrue(window.view.focused())
        with patch("subprocess.Popen") as popen:
            window.view_html(window.html)
        popen.assert_called_once_with(["notepad.exe", str(folder / "page.dump")])
        window.toggle_details()
        self.assertFalse(window.view.visible())
        self.assertEqual(window.details.text(), "Show d&etails")

    def test_support_summary_omits_tokens_paths_queries_and_the_profile(self):
        from progress_window import site_host, support_summary

        profile = os.environ.get("USERPROFILE", r"C:\Users\fixture")
        url = (f"http://{self.TOKEN}:secret@LocalHost.Example:8443/watch/{self.TOKEN}"
               f"?token={self.TOKEN}&cookie=session#{self.TOKEN}")
        self.assertEqual(site_host(url), "localhost.example")
        self.assertIsNone(site_host("not a URL"))
        text = support_summary(version="1.0.0.0", windows="10.0.26200", outcome="Failed",
                               stage="Video and audio transfer (137+251)", code="download-failed",
                               input_kind="page", host=site_host(url))
        self.assertEqual(text.splitlines(), [
            "Video Fetch support summary", "App version: 1.0.0.0", "Windows: 10.0.26200", "Outcome: Failed",
            "Failed stage: Video and audio transfer", "Error code: download-failed", "Input type: page",
            "Site host: localhost.example",
        ])

        folder = self.run_folder("page.dump")
        window = self.window()
        window.submitted = f"http://127.0.0.1:8765/no-video?token={self.TOKEN}"
        window.show({"kind": "html", "message": f"Saved HTML: {folder / 'page.dump'}", "path": str(folder / "page.dump")})
        window.show({"kind": "stage", "message": f"Fetching {window.submitted} {profile}", "stage": "Browser discovery"})
        window.show({"kind": "error", "message": f"Browser discovery failed for {window.submitted}", "code": "no-media"})
        window.finish(1)
        self.assertTrue(window.copy_summary.enabled())
        summary = window.support_text()
        for private in (self.TOKEN, "token", "no-video", "?", "8765", profile, str(folder), "page.dump",
                        os.environ.get("USERNAME", "fixture-user")):
            self.assertNotIn(private, summary)
        self.assertIn("Outcome: Failed", summary)
        self.assertIn("Failed stage: Browser discovery", summary)
        self.assertIn("Error code: no-media", summary)
        self.assertIn("Input type: page", summary)
        self.assertIn("Site host: 127.0.0.1", summary)
        self.assertRegex(summary, r"App version: source\b")
        self.assertRegex(summary, r"Windows: 10\.0\.\d+")

        invalid = self.window()
        invalid.submitted = f"not a link {self.TOKEN}"
        invalid.show({"kind": "error", "message": "Input error", "stage": "URL entry", "code": "invalid-url"})
        invalid.finish(1)
        self.assertIn("Input type: invalid", invalid.support_text())
        self.assertIn("Site host: Not available", invalid.support_text())
        self.assertNotIn(self.TOKEN, invalid.support_text())

    def test_packaged_version_comes_from_the_manifest_identity(self):
        import package_runtime
        from progress_window import app_version

        with TemporaryDirectory() as directory:
            root = Path(directory)
            shutil.copyfile(Path(__file__).resolve().parents[1] / "packaging/windows/AppxManifest.xml",
                            root / "AppxManifest.xml")
            with patch.object(package_runtime, "ROOT", root):
                self.assertEqual(app_version(), "1.0.0.0")
                (root / "AppxManifest.xml").write_text("<broken", encoding="utf-8")
                self.assertEqual(app_version(), "package (version unavailable)")

    def test_copy_support_summary_places_unicode_text_on_the_clipboard(self):
        import win32_ui

        window = self.window()
        window.copy_support_summary()  # Ignored before any run finishes.
        window.submitted = f"https://example.com/clip.mp4?token={self.TOKEN}"
        window.show({"kind": "note", "message": "Direct media", "input": "direct media"})
        window.show({"kind": "error", "message": "Download failed", "stage": "Media transfer (mp4)",
                     "code": "download-failed"})
        window.finish(1)
        try:
            previous = win32_ui.get_clipboard_text()
        except OSError:
            self.skipTest("The clipboard is in use by another application")
        try:
            window.copy_support_summary()
            copied = win32_ui.get_clipboard_text()
        finally:
            if previous is not None:
                win32_ui.set_clipboard_text(None, previous)
        self.assertEqual(copied, window.support_text())
        self.assertIn("Input type: direct media", copied)
        self.assertIn("Site host: example.com", copied)
        self.assertIn("Failed stage: Media transfer", copied)
        self.assertNotIn(self.TOKEN, copied)
        self.assertEqual(window.detail.text(), "Support summary copied")

    def test_keyboard_enter_tab_and_focus_follow_the_run(self):
        import win32_ui

        window = self.window(show=True)
        window.active = None

        def press(vk, char=None):
            focus = win32_ui.user32.GetFocus()
            win32_ui.user32.PostMessageW(focus, 0x0100, vk, 1)
            if char:
                win32_ui.user32.PostMessageW(focus, 0x0102, ord(char), 1)
            win32_ui.user32.PostMessageW(focus, 0x0101, vk, 0xC0000001)
            for _ in range(5):
                window.pump()

        window.url.focus()
        window.url.set_text("http://127.0.0.1:1/direct.mp4")
        worker = Mock(events=SimpleQueue())
        with patch("progress_window.RunWorker", return_value=worker) as run_worker:
            press(0x0D, "\r")
        run_worker.assert_called_once_with("http://127.0.0.1:1/direct.mp4")
        self.assertIs(window.active, worker)
        self.assertTrue(window.url.focused())
        self.assertTrue(window.cancel.enabled())

        window.show({"kind": "choices", "message": "Choose a title", "titles": ["Unused short", "Selected feature"]})
        self.assertTrue(window.choice.focused())
        self.assertTrue(window.choice_label.visible())
        press(0x28)  # Down arrow selects the second title.
        press(0x0D, "\r")
        worker.send.assert_called_once_with(1)
        self.assertFalse(window.choice.visible())
        self.assertTrue(window.cancel.focused())

        # Tab and Shift+Tab move through enabled controls without trapping in the log.
        window.history.focus()
        press(0x09)
        self.assertFalse(window.history.focused())
        self.assertTrue(win32_ui.user32.IsChild(window.hwnd, win32_ui.user32.GetFocus()))

    def test_retry_keys_continue_cancel_and_retained_rendered_preference(self):
        window = self.window(show=True)
        event = {"kind": "retry", "message": "A Play request was filtered", "allow_continue": True}

        def press(control, vk, char=None):
            import win32_ui
            win32_ui.user32.PostMessageW(control.hwnd, 0x0100, vk, 1)
            if char:
                win32_ui.user32.PostMessageW(control.hwnd, 0x0102, ord(char), 1)
            win32_ui.user32.PostMessageW(control.hwnd, 0x0101, vk, 0xC0000001)
            for _ in range(5):
                window.pump()

        for button, key, answer in [(window.retry, (0x0D, "\r"), True), (window.retry, (0x20, " "), True),
                                    (window.continue_titles, (0x0D, "\r"), "continue")]:
            with self.subTest(key=key, answer=answer):
                window.show(event)
                self.assertTrue(window.retry.focused())
                button.focus()
                press(button, *key)
                window.active.send.assert_called_once_with(answer)
                window.retry_unfiltered()
                window.active.send.assert_called_once()
                self.assertFalse(window.retry.visible())
                self.assertFalse(window.continue_titles.visible())
                window.active.reset_mock()
        window.show(event)
        window.interrupt()
        window.active.stop.assert_called_once()
        self.assertFalse(window.awaiting_retry)
        with TemporaryDirectory() as temp:
            window.folder = Path(temp)
            for name in ("page.dump", "rendered.dump", "rendered-retry.dump"):
                (window.folder / name).touch()
            window.finish(1)
            self.assertEqual(window.rendered.name, "rendered-retry.dump")
            self.assertEqual(window.html.name, "page.dump")
            self.assertFalse(window.continue_titles.visible())
            self.assertTrue(window.url.focused())


@unittest.skipUnless(os.name == "nt", "Windows UI Automation")
class AccessibilityTests(unittest.TestCase):
    """Read the window through native UI Automation, as Narrator does."""

    def test_named_controls_live_status_and_throttled_announcements(self):
        import threading
        import win32_ui
        from progress_window import ProgressWindow
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import uia_probe

        ready, failures = threading.Event(), []
        state = {}
        worker = Mock()
        worker.events = SimpleQueue()

        def interface():
            try:
                window = ProgressWindow(show=False, quit_on_close=True)
                win32_ui.user32.ShowWindow(window.hwnd, win32_ui.SW_SHOWNOACTIVATE)
                state["window"] = window
                window.url.set_text("http://127.0.0.1:1/choice")
                with patch("progress_window.RunWorker", return_value=worker):
                    window.start()
                ready.set()
                window.mainloop()
            except Exception as error:  # Report to the test thread.
                failures.append(error)
                ready.set()

        thread = threading.Thread(target=interface)
        thread.start()
        self.assertTrue(ready.wait(10))
        self.assertEqual(failures, [])
        window = state["window"]
        recorder = uia_probe.LiveRegionRecorder(os.getpid())
        automation = uia_probe.Automation()
        try:
            def rows():
                return automation.tree(window.hwnd)

            def wait_for(condition):
                deadline = monotonic() + 5
                while monotonic() < deadline:
                    if condition():
                        return True
                    sleep(0.05)
                return False

            listed = rows()
            by_name = {(row["ControlType"], row["Name"]): row for row in listed}
            url = by_name[("Edit", "Paste the link to a video page or video file")]
            self.assertTrue(url["IsKeyboardFocusable"])
            self.assertEqual(url["AccessKey"], "Alt+p")
            for name in ("Download", "Open video", "Open folder", "Copy support summary", "Show details", "Cancel"):
                self.assertIn(("Button", name), by_name)
            self.assertTrue(by_name[("Button", "Cancel")]["IsEnabled"])
            self.assertIn(("ProgressBar", "Download progress"), by_name)
            status, = [row for row in listed if row["ControlType"] == "Text" and row["Name"] == "Starting"]
            self.assertEqual(status["LiveSetting"], 1)
            self.assertNotIn("ComboBox", [row["ControlType"] for row in listed])

            worker.events.put({"kind": "stage", "message": "", "stage": "Title selection"})
            worker.events.put({"kind": "choices", "message": "Choose a title", "titles": ["Unused short", "Feature"]})
            self.assertTrue(wait_for(lambda: any(row["ControlType"] == "ComboBox" for row in rows())))
            combo, = [row for row in rows() if row["ControlType"] == "ComboBox"]
            self.assertEqual(combo["Name"], "Choose a title")
            self.assertTrue(combo["IsKeyboardFocusable"])
            self.assertIn(("Button", "Download title"), {(row["ControlType"], row["Name"]) for row in rows()})
            sleep(0.3)  # Let earlier announcements reach the recorder.
            before = len(recorder.events)
            worker.events.put({"kind": "stage", "message": "", "stage": "Preparing download"})
            for percent in range(0, 101):
                worker.events.put({"kind": "transfer", "message": f"{percent}%", "stage": "Video transfer (1)",
                                   "percent": percent, "finished": percent == 100})
            self.assertTrue(wait_for(lambda: window.detail.text() == "100%"))
            sleep(0.3)
            # Two stage changes and only the quarter steps of 101 progress updates.
            sources = [hwnd for hwnd, _, _ in recorder.events[before:]]
            self.assertEqual(sources.count(window.status.hwnd), 2)
            self.assertEqual(sources.count(window.detail.hwnd), 4)
            self.assertEqual(len(sources), 6)
        finally:
            recorder.stop()
            automation.close()
            win32_ui.user32.PostMessageW(window.hwnd, win32_ui.WM_CLOSE, 0, 0)
            thread.join(10)
