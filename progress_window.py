"""Responsive Windows front end for the shared Video Fetch workflow."""

from contextlib import redirect_stdout
import json
import os
from pathlib import Path
from queue import Empty, SimpleQueue
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Lock, Thread
from time import monotonic, sleep
import tkinter as tk
from tkinter import ttk
from tkinter.scrolledtext import ScrolledText

import package_runtime
from process_output import output_lines
from progress_events import event_sink, report
from video_fetch import candidate_label, run
from windows_job import WindowsJob


def worker():
    # The parent installs the job before sending the first command. Only the
    # structured event writer uses stdout, including when a dependency logs.
    wire = sys.stdout

    def send(event):
        print(json.dumps(event, ensure_ascii=True), file=wire, flush=True)

    def choose(candidates, *, confirm_single=False):
        if len(candidates) == 1 and not confirm_single:
            return candidates[0]
        titles = [f"{candidate_label(item)}  [{item.kind}]  {item.url}" for item in candidates]
        report("choices", "Choose a title", titles=titles)
        index = json.loads(sys.stdin.readline())
        return candidates[index] if isinstance(index, int) and 0 <= index < len(candidates) else None

    def retry_unfiltered(allow_continue=False):
        answer = json.loads(sys.stdin.readline())
        return "continue" if allow_continue and answer == "continue" else answer is True

    with redirect_stdout(sys.stderr):
        event_sink.set(send)
        try:
            return run(json.loads(sys.stdin.readline()), choose, retry_unfiltered)
        except Exception as error:
            report("error", f"The run stopped: {error}")
            return 1


def worker_event(line):
    event = json.loads(line)

    def text(value):
        # Tk must be able to encode each string passed to its commands.
        return isinstance(value, str) and "\x00" not in value and value.encode("utf-8")

    if not isinstance(event, dict) or not text(event.get("kind")):
        raise ValueError("Expected a worker event with a kind")
    kind = event["kind"]
    if kind not in {"folder", "html", "rendered", "stage", "note", "choices", "retry", "transfer",
                    "success", "cancelled", "error"}:
        raise ValueError(f"Unknown worker event: {kind}")
    if event.get("message") != "" and not text(event.get("message")):
        raise ValueError("Expected a message")
    if ("stage" in event or kind in {"stage", "transfer"}) and not text(event.get("stage")):
        raise ValueError("Expected a stage")
    if kind == "folder" and not text(event.get("folder")):
        raise ValueError("Expected a run folder")
    if kind in {"html", "rendered", "success"} and not text(event.get("path")):
        raise ValueError("Expected a file path")
    if kind == "choices":
        titles = event.get("titles")
        if not isinstance(titles, list) or not titles or not all(map(text, titles)):
            raise ValueError("Expected a list of titles")
    if kind == "transfer":
        percent = event.get("percent")
        if ("percent" not in event or type(event.get("finished")) is not bool or
                percent is not None and (type(percent) not in {int, float} or not 0 <= percent <= 100)):
            raise ValueError("Invalid transfer progress")
    return event


class RunWorker:
    def __init__(self, url):
        self.events = SimpleQueue()
        self.input_lock = Lock()
        self.scratch = TemporaryDirectory(prefix="video-fetch-run-")
        python = Path(sys.executable).with_name("python.exe")
        # Keep temporary downloader metadata and Chromium profiles under a
        # parent-owned directory, including when the worker cannot unwind.
        env = {**os.environ, **dict.fromkeys(("TMP", "TEMP", "TMPDIR"), self.scratch.name),
               "PYTHONIOENCODING": "utf-8"}
        try:
            self.process = subprocess.Popen([python, "-B", "-u", str(Path(__file__).resolve()), "--worker"], stdin=subprocess.PIPE,
                                            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, encoding="utf-8",
                                            env=env, creationflags=subprocess.CREATE_NO_WINDOW)
        except OSError:
            self.scratch.cleanup()
            raise
        try:
            self.job = WindowsJob(self.process.pid)
        except OSError:
            self.process.kill()
            self.process.wait()
            self.process.stdin.close()
            self.process.stdout.close()
            self.scratch.cleanup()
            raise
        Thread(target=self.receive).start()
        try:
            self.send(url)
        except OSError:
            self.stop()
            raise

    def send(self, value):
        with self.input_lock:
            if self.process.stdin.closed:
                raise BrokenPipeError("The worker has stopped")
            self.process.stdin.write(json.dumps(value) + "\n")
            self.process.stdin.flush()

    def receive(self):
        try:
            with self.process.stdout:
                for line in output_lines(self.process):
                    self.events.put(worker_event(line))
        except (ValueError, OSError, RecursionError) as error:
            self.events.put({"kind": "error", "message": f"Could not read worker progress: {error}"})
            self.stop()
        finally:
            status = self.process.wait()
            self.stop()
            with self.input_lock:
                try:
                    self.process.stdin.close()
                except BrokenPipeError:
                    pass
            # Job termination may release the last child's file handle just
            # after the worker exits. Retry on this background thread.
            for attempt in range(21):
                try:
                    self.scratch.cleanup()
                    break
                except OSError as error:
                    if attempt == 20:
                        self.events.put({"kind": "note", "message": f"Could not clean {self.scratch.name}: {error}"})
                    else:
                        sleep(0.1)
            self.events.put({"kind": "exit", "status": status})

    def stop(self):
        self.job.close()


class ProgressWindow:
    def __init__(self, root):
        self.root = root
        root.title("Video Fetch")
        root.geometry("800x530")
        root.minsize(520, 390)
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.rowconfigure(0, weight=1)
        root.columnconfigure(0, weight=1)
        panel = ttk.Frame(root, padding=14)
        panel.grid(sticky="nsew")
        panel.columnconfigure(0, weight=1)
        panel.rowconfigure(6, weight=1)
        ttk.Label(panel, text="Video page or direct media URL").grid(sticky="w")
        self.url = ttk.Entry(panel)
        self.url.grid(row=1, column=0, sticky="ew", pady=(4, 12))
        self.url.bind("<Return>", lambda _: self.start())
        self.start_button = ttk.Button(panel, text="Download", command=self.start)
        self.start_button.grid(row=1, column=1, padx=(8, 0), pady=(4, 12))
        self.status = tk.StringVar(value="Ready")
        ttk.Label(panel, textvariable=self.status, font=("Segoe UI", 13, "bold")).grid(
            row=2, column=0, sticky="w")
        self.elapsed = tk.StringVar()
        ttk.Label(panel, textvariable=self.elapsed).grid(row=2, column=1, sticky="e")
        self.progress = ttk.Progressbar(panel, maximum=100)
        self.progress.grid(row=3, column=0, columnspan=2, sticky="ew", pady=(7, 4))
        self.detail = tk.StringVar()
        ttk.Label(panel, textvariable=self.detail).grid(row=4, column=0, columnspan=2, sticky="w")
        self.selection = ttk.Frame(panel)
        self.selection.columnconfigure(0, weight=1)
        self.choice = ttk.Combobox(self.selection, state="readonly")
        self.choice.grid(row=0, column=0, sticky="ew")
        ttk.Button(self.selection, text="Download title", command=self.select).grid(row=0, column=1, padx=(8, 0))
        self.choice.bind("<Return>", lambda _: self.select())
        self.retry = ttk.Button(panel, text="Retry without filtering", command=self.retry_unfiltered)
        self.retry.bind("<Return>", self.retry_unfiltered)
        self.continue_titles = ttk.Button(panel, text="Continue with available titles",
                                          command=lambda: self.retry_unfiltered(answer="continue"))
        self.continue_titles.bind("<Return>", lambda event: self.retry_unfiltered(event, answer="continue"))
        self.awaiting_retry = False
        self.history = ScrolledText(panel, height=12, wrap="word", state="disabled", font=("Segoe UI", 10))
        self.history.grid(row=6, column=0, columnspan=2, sticky="nsew", pady=(8, 10))
        actions = ttk.Frame(panel)
        actions.grid(row=7, column=0, columnspan=2, sticky="ew")
        actions.columnconfigure(3, weight=1)
        self.view = ttk.Button(actions, text="View HTML", command=lambda: self.view_html(self.html), state="disabled")
        self.view.grid(row=0, column=0)
        self.rendered_view = ttk.Button(actions, text="View rendered HTML", state="disabled",
                                        command=lambda: self.view_html(self.rendered))
        self.rendered_view.grid(row=0, column=1, padx=(6, 0))
        self.open = ttk.Button(actions, text="Open folder", command=self.open_folder, state="disabled")
        self.open.grid(row=0, column=2, padx=6)
        if package_runtime.ROOT:
            ttk.Button(actions, text="Notices", command=self.open_notices).grid(row=0, column=3, sticky="w")
        self.cancel = ttk.Button(actions, text="Cancel", command=self.interrupt, state="disabled")
        self.cancel.grid(row=0, column=4)
        self.active = None
        self.folder = self.html = self.rendered = None
        self.discovering_since = None
        self.stage = "URL entry"
        self.outcome = None
        self.stopping = False
        self.last_transfer = None
        self.url.focus_set()

    def log(self, message):
        self.history.configure(state="normal")
        self.history.insert("end", message + "\n")
        self.history.see("end")
        self.history.configure(state="disabled")

    def start(self):
        if self.active:
            return
        self.history.configure(state="normal")
        self.history.delete("1.0", "end")
        self.history.configure(state="disabled")
        self.folder = self.html = self.rendered = self.last_transfer = self.outcome = None
        self.discovering_since = None
        self.elapsed.set("")
        self.detail.set("")
        self.progress["value"] = 0
        self.stopping = False
        self.stage = "URL entry"
        self.status.set("Starting")
        for button in (self.open, self.view, self.rendered_view):
            button.state(["disabled"])
        try:
            self.active = RunWorker(self.url.get())
        except OSError as error:
            self.status.set("Could not start the run")
            self.log(str(error))
            return
        self.url.state(["disabled"])
        self.start_button.state(["disabled"])
        self.cancel.state(["!disabled"])
        self.poll()

    def select(self):
        index = self.choice.current()
        if self.active and not self.stopping and index >= 0:
            try:
                self.active.send(index)
            except OSError as error:
                self.log(f"Could not send the choice: {error}")
            self.selection.grid_remove()

    def hide_retry(self):
        self.awaiting_retry = False
        self.retry.grid_remove()
        self.continue_titles.grid_remove()

    def retry_unfiltered(self, event=None, *, answer=True):
        if self.awaiting_retry and self.active and not self.stopping:
            self.hide_retry()
            try:
                self.active.send(answer)
            except OSError as error:
                self.log(f"Could not send the retry choice: {error}")
        return "break"

    def poll(self):
        for _ in range(100):
            try:
                event = self.active.events.get_nowait()
            except Empty:
                break
            if event["kind"] == "exit":
                self.finish(event["status"])
                return
            self.show(event)
        if self.discovering_since is not None:
            self.elapsed.set(f"Discovery · {int(monotonic() - self.discovering_since)} s")
        self.root.after(75, self.poll)

    def show(self, event):
        kind = event["kind"]
        message = event["message"]
        if kind == "folder":
            self.folder = Path(event["folder"])
            return
        if kind == "html":
            self.html = Path(event["path"])
            self.folder = self.html.parent
            self.view.state(["!disabled"])
        if kind == "rendered":
            self.rendered = Path(event["path"])
            self.rendered_view.state(["!disabled"])
        if stage := event.get("stage"):
            self.stage = stage
            if stage in {"Static discovery", "Browser discovery"}:
                if self.discovering_since is None:
                    self.discovering_since = monotonic()
            else:
                self.discovering_since = None
                self.elapsed.set("")
            self.status.set(stage)
        if kind == "transfer":
            self.progress["value"] = event["percent"] or 0
            self.detail.set(message)
            if self.last_transfer != self.stage or event["finished"]:
                self.log(message)
            self.last_transfer = self.stage
            return
        self.last_transfer = None
        if kind in {"choices", "retry", "error", "cancelled", "success"}:
            self.discovering_since = None
            self.elapsed.set("")
        if kind == "choices" and not self.stopping:
            self.choice.configure(values=event["titles"])
            self.choice.current(0)
            self.selection.grid(row=5, column=0, columnspan=2, sticky="ew", pady=(6, 0))
            self.choice.focus_set()
        if kind == "retry" and not self.stopping:
            self.status.set("Retry available")
            self.awaiting_retry = True
            if event.get("allow_continue"):
                self.continue_titles.grid(row=5, column=1, sticky="w", pady=(6, 0))
            self.retry.grid(row=5, column=0, sticky="w", pady=(6, 0))
            self.retry.focus_set()
        if kind in {"error", "cancelled", "success"}:
            self.outcome = kind
            self.cancel.state(["disabled"])
        if kind == "stage":
            self.detail.set("")
            self.progress["value"] = 0
        if message:
            self.log(message)

    def finish(self, code):
        self.active.stop()
        self.active = None
        self.selection.grid_remove()
        self.hide_retry()
        self.discovering_since = None
        self.elapsed.set("")
        self.url.state(["!disabled"])
        self.start_button.state(["!disabled"])
        self.cancel.state(["disabled"])
        self.detail.set("")
        if self.outcome == "success" and code == 0:
            self.status.set("Verified · Download complete")
            self.progress["value"] = 100
        else:
            cancelled = self.stopping or self.outcome == "cancelled"
            result = "Cancelled" if cancelled else "Failed"
            self.status.set(f"{result} · {self.stage}")
            self.log(f"{result} during {self.stage}. Run incomplete.")
            if self.outcome is None and not cancelled:
                self.log(f"The worker stopped with exit code {code}.")
            if self.folder and self.folder.is_dir():
                self.log(f"Run folder: {self.folder}")
                for path in sorted(self.folder.iterdir()):
                    if path.is_file():
                        self.log(f"Retained: {path}")
                        if path.name == "page.dump":
                            self.html = path
                            self.view.state(["!disabled"])
                        elif path.name == "rendered-retry.dump" or (path.name == "rendered.dump" and not self.rendered):
                            self.rendered = path
                            self.rendered_view.state(["!disabled"])
        if self.folder and self.folder.is_dir():
            self.open.state(["!disabled"])
        self.url.focus_set()

    def interrupt(self):
        if self.active and not self.stopping:
            self.stopping = True
            self.cancel.state(["disabled"])
            self.selection.grid_remove()
            self.hide_retry()
            self.active.stop()

    def close(self):
        if self.active:
            self.active.stop()
        self.root.destroy()

    def view_html(self, path):
        try:
            subprocess.Popen(["notepad.exe", str(path)])
        except OSError as error:
            self.log(f"Could not open HTML: {error}")

    def open_notices(self):
        try:
            os.startfile(package_runtime.ROOT / "Notices")
        except OSError as error:
            self.log(f"Could not open notices: {error}")

    def open_folder(self):
        try:
            os.startfile(self.folder)
        except OSError as error:
            self.log(f"Could not open folder: {error}")


def create_window():
    root = tk.Tk()
    ProgressWindow(root)
    return root


if __name__ == "__main__":
    package_runtime.configure_environment()
    if sys.argv[1:] == ["--worker"]:
        sys.exit(worker())
    create_window().mainloop()
