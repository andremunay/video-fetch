import json
import os
from pathlib import Path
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
    def test_launcher_reports_tk_initialization_and_application_import_failures(self):
        repository = Path(__file__).resolve().parents[1]
        with TemporaryDirectory() as work:
            fixture = Path(work)
            # Tcl accepts this init script, but it omits the commands Tk
            # requires. Importing tkinter alone still succeeds.
            (fixture / "init.tcl").write_text("set fixture 1\n", encoding="utf-8")
            for name in ("Video Fetch.cmd", "launch_window.py"):
                shutil.copyfile(repository / name, fixture / name)
            for directory, env, diagnostic in (
                (repository, {"TCL_LIBRARY": work}, "TclError"),
                (fixture, {"PYTHONPATH": ""}, "No module named 'progress_window'"),
            ):
                with self.subTest(diagnostic=diagnostic):
                    result = subprocess.run(
                        ["cmd", "/d", "/c", "Video Fetch.cmd"], cwd=directory, input="\n", capture_output=True,
                        env={**os.environ, **env}, text=True, timeout=10,
                    )
                    self.assertEqual(result.returncode, 1)
                    self.assertIn(diagnostic, result.stdout)
                    self.assertIn("repair the Tcl/Tk component", result.stdout)

    def window(self):
        import tkinter as tk
        from progress_window import ProgressWindow

        root = tk.Tk()
        self.addCleanup(root.destroy)
        root.withdraw()
        return ProgressWindow(root)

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

    def test_bad_live_worker_is_stopped_and_controls_recover(self):
        for bad_line in ("not JSON", "[]", '{"kind":"html","message":"missing file path"}'):
            with self.subTest(line=bad_line):
                window = self.window()
                worker = self.fixture_worker(f"import time; input(); print({bad_line!r},flush=True); time.sleep(20)")
                with patch("progress_window.RunWorker", return_value=worker):
                    window.start()
                deadline = monotonic() + 5
                while window.active and monotonic() < deadline:
                    window.root.update()
                    sleep(0.01)
                self.assertIsNone(window.active)
                self.assertTrue(window.start_button.instate(["!disabled"]))
                self.assertTrue(window.url.instate(["!disabled"]))
                self.assertIn("Failed", window.status.get())
                history = window.history.get("1.0", "end")
                self.assertEqual(history.count("Could not read worker progress"), 1)
                self.assertEqual(history.count("Run incomplete."), 1)
                self.assertFalse(Path(worker.scratch.name).exists())

    def test_invalid_worker_event_shapes_never_reach_tk(self):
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
                      {"kind": "transfer", "stage": "Video", "finished": False}):
            if isinstance(event, dict) and event.get("kind") not in ("note", "exit"):
                event["message"] = ""
            with self.subTest(event=event), self.assertRaises(ValueError):
                worker_event(json.dumps(event))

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
                      {"kind": "success"}, {"kind": "error"}, {"kind": "cancelled"}, None):
            with self.subTest(event=event):
                window.show({"kind": "stage", "stage": "Browser discovery", "message": "Waiting"})
                window.elapsed.set("Discovery · 3 s")
                if event:
                    window.show({**event, "message": "next"})
                else:
                    window.active = Mock()
                    window.finish(7)
                self.assertIsNone(window.discovering_since)
                self.assertEqual(window.elapsed.get(), "")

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
                self.assertEqual(window.view.instate(["!disabled"]), published)
                if published:
                    self.assertEqual(window.html.read_bytes(), body)
                else:
                    self.assertIsNone(window.html)
                    self.assertFalse((Path(work) / "page.dump").exists())

    def test_window_keeps_transfer_boundaries_and_shows_success_only_after_exit(self):
        import tkinter as tk
        from progress_window import ProgressWindow

        root = tk.Tk()
        self.addCleanup(root.destroy)
        root.withdraw()
        window = ProgressWindow(root)
        window.active = Mock()
        for message, percent, finished in (("1,024 bytes received", None, False),
                                           ("2,048 bytes received", None, False), ("100%", 100, True)):
            window.show({"kind": "transfer", "message": message, "stage": "Media transfer",
                         "percent": percent, "finished": finished})
            self.assertEqual(window.detail.get(), message)
        window.show({"kind": "stage", "message": "Verifying", "stage": "FFmpeg verification"})
        window.show({"kind": "success", "message": "Saved video"})
        self.assertEqual(window.status.get(), "FFmpeg verification")
        window.finish(0)
        self.assertEqual(window.status.get(), "Verified · Download complete")
        self.assertEqual(window.history.get("1.0", "end").strip().splitlines(),
                         ["1,024 bytes received", "100%", "Verifying", "Saved video"])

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
        self.assertEqual(events[-1]["status"], 1)
        self.assertFalse(scratch.exists())
