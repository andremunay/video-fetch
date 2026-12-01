import json
import os
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import Mock

from download_video import downloader_line, run_downloader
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

    def test_unreadable_download_progress_does_not_stop_draining_stdout(self):
        command = "print('transfer\\t{}\\tbad'); print('x' * 70000); print('last diagnostic')"
        self.assertEqual(run_downloader([sys.executable, "-c", command]), 0)
        self.assertIn("unreadable progress", self.events[0]["message"])
        self.assertEqual(self.events[-1]["message"], "last diagnostic")

    def test_invalid_input_reports_its_stage(self):
        self.assertEqual(run("not a URL"), 1)
        self.assertEqual(self.events[-1]["stage"], "URL entry")
        self.assertEqual(self.events[-1]["kind"], "error")


@unittest.skipUnless(os.name == "nt", "Windows worker containment")
class WindowWorkerTests(unittest.TestCase):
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
