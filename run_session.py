"""The run shared by the Windows and macOS windows: the worker process and its event protocol.

The window starts this file with --worker in a separate process, sends the
link and any choices as JSON lines on its standard input and reads one JSON
event per line from its standard output. The helpers below turn a finished
run into next actions and a support summary that both windows show.
"""

from contextlib import redirect_stdout
import json
import os
from pathlib import Path
import plistlib
from queue import SimpleQueue
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Lock, Thread
from time import sleep
from urllib.parse import urlsplit
from xml.etree import ElementTree

import package_runtime
import platform_support
from process_output import output_lines
from progress_events import ERROR_CODES, event_sink, report
from video_fetch import candidate_label, is_work_folder, remove_work_folder, run


def worker():
    # The parent contains the process tree before sending the first command.
    # Only the structured event writer uses stdout, including when a dependency logs.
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
            report("error", f"The run stopped: {error}", code="unexpected")
            return 1


def worker_event(line):
    event = json.loads(line)

    def text(value):
        # Window text APIs stop at NUL and need encodable (non-surrogate) text.
        return isinstance(value, str) and "\x00" not in value and value.encode("utf-8")

    if not isinstance(event, dict) or not text(event.get("kind")):
        raise ValueError("Expected a worker event with a kind")
    kind = event["kind"]
    if kind not in {"folder", "stage", "note", "choices", "retry", "transfer", "success", "cancelled", "error"}:
        raise ValueError(f"Unknown worker event: {kind}")
    if event.get("message") != "" and not text(event.get("message")):
        raise ValueError("Expected a message")
    if ("stage" in event or kind in {"stage", "transfer"}) and not text(event.get("stage")):
        raise ValueError("Expected a stage")
    if "code" in event and (kind != "error" or not isinstance(event["code"], str) or event["code"] not in ERROR_CODES):
        raise ValueError("Unknown error code")
    if "input" in event and event["input"] not in {"direct media", "page"}:
        raise ValueError("Unknown input type")
    if "formats" in event and not text(event["formats"]):
        raise ValueError("Expected format text")
    if kind == "folder" and not (text(event.get("folder")) and is_work_folder(event["folder"])):
        raise ValueError("Expected a work folder")
    if kind == "success" and not text(event.get("path")):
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
        # The hidden folder in Downloads/Video Fetch the worker downloads into.
        # It is removed with the scratch folder once the process tree stops.
        self.work_folder = None
        self.scratch = TemporaryDirectory(prefix="video-fetch-run-")
        # Keep temporary downloader metadata and Chromium profiles under a
        # parent-owned directory, including when the worker cannot unwind.
        env = {**os.environ, **dict.fromkeys(("TMP", "TEMP", "TMPDIR"), self.scratch.name),
               "PYTHONIOENCODING": "utf-8"}
        # The Mac app's interpreter ignores Python settings from the user's environment.
        isolation = ["-E", "-s"] if package_runtime.MAC_APP else []
        try:
            self.process = subprocess.Popen([platform_support.worker_python(), "-B", "-u", *isolation,
                                             str(Path(__file__).resolve()), "--worker"], stdin=subprocess.PIPE,
                                            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, encoding="utf-8",
                                            env=env, **platform_support.worker_options())
        except OSError:
            self.scratch.cleanup()
            raise
        try:
            self.job = platform_support.contain(self.process)
        except OSError:
            self.process.kill()
            self.process.wait()
            self.process.stdin.close()
            self.process.stdout.close()
            self.scratch.cleanup()
            raise
        self.receiver = Thread(target=self.receive)
        self.receiver.start()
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
                    event = worker_event(line)
                    if event["kind"] == "folder":
                        self.work_folder = Path(event["folder"])
                    self.events.put(event)
        except (ValueError, OSError, RecursionError) as error:
            self.events.put({"kind": "error", "message": f"Could not read worker progress: {error}",
                             "code": "unexpected"})
            self.stop()
        finally:
            status = self.process.wait()
            # Listing the processes can fail for a moment. Each retry kills
            # every process session recorded during the run again.
            for attempt in range(21):
                if self.stop():
                    break
                if attempt == 20:
                    self.events.put({"kind": "note",
                                     "message": "Could not confirm that every process of the run stopped."})
                else:
                    sleep(0.1)
            with self.input_lock:
                try:
                    self.process.stdin.close()
                except BrokenPipeError:
                    pass
            # Stopping the tree may release the last child's file handle just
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
            if not self.remove_work_folder(attempts=21):
                self.events.put({"kind": "note", "message": f"Could not remove {self.work_folder}"})
            self.events.put({"kind": "exit", "status": status})

    def remove_work_folder(self, *, attempts=1):
        """Remove the worker's work folder, with any partial download. Return whether it is gone.

        A finished worker has already moved its video out and removed the
        folder. A stopped one leaves it for its parent.
        """
        folder = self.work_folder
        return folder is None or remove_work_folder(folder, attempts=attempts)

    def stop(self):
        """Stop the process tree. Return False if the tree could not be listed completely."""
        return self.job.close() is not False


# A window that closes waits this long for the worker's own cleanup.
CLOSE_JOIN_SECONDS = 5


def close_worker(worker, timeout=CLOSE_JOIN_SECONDS):
    """Stop a run whose window is closing and remove its scratch and work folders before returning.

    On macOS the application exits right after its window closes, without
    waiting for the background receive thread that would clean up.
    """
    worker.stop()
    worker.receiver.join(timeout)
    if worker.receiver.is_alive():
        try:
            worker.scratch.cleanup()
        except OSError:
            pass  # The receive thread retries while the process lives.
        worker.remove_work_folder()


POLL_MS = 75
UNKNOWN_TOTAL_ANNOUNCE_SECONDS = 10

# Plain next steps for each failure category. Package installs are repaired
# from Windows Settings; source checkouts install the named component.
NEXT_ACTIONS = {
    "invalid-url": "Check that the link is complete and try again.",
    "http-error": "The site did not return a usable page. Open the link in a web browser to check it, then try again.",
    "network": "Check your internet connection, then try again.",
    "no-media": "This page has no downloadable video Video Fetch can find.",
    "browser-missing": "Install or repair Microsoft Edge or Google Chrome, then try again.",
    "dependency-missing": "Repair or reinstall Video Fetch from Settings > Apps.",
    "download-failed": "Try again later. If it fails again, choose Copy support summary and report the problem.",
    "output-folder": "Check that your Downloads folder is available and has free space, then try again.",
    "unexpected": "Try again. If it fails again, choose Copy support summary and report the problem.",
}
# The Mac app tries Chrome first, is replaced from the download page, and
# needs the user's permission for the Downloads folder.
MAC_NEXT_ACTIONS = {
    **NEXT_ACTIONS,
    "browser-missing": "Install or repair Google Chrome or Microsoft Edge, then try again.",
    "dependency-missing": f"Download Video Fetch again from {package_runtime.MAC_DOWNLOAD_PAGE} "
                          "and replace the app in Applications.",
    "output-folder": "Check that your Downloads folder is available and has free space. If macOS blocked "
                     "access, open System Settings > Privacy & Security > Files & Folders, turn on Downloads "
                     "Folder under Video Fetch, then try again.",
}
SOURCE_DEPENDENCY_ACTION = "Install the missing component named in the activity list, then try again."
# From a source checkout Terminal starts the window, so macOS asks on Terminal's behalf.
MAC_SOURCE_OUTPUT_ACTION = ("Check that your Downloads folder is available and has free space. If macOS blocked "
                            "access, open System Settings > Privacy & Security > Files & Folders, turn on Downloads "
                            "Folder under Terminal, then try again.")
KNOWN_STAGES = {
    "URL entry", "Page retrieval", "Site discovery", "Static discovery", "Browser discovery",
    "Title selection", "Preparing download", "Browser download", "Merging video and audio", "FFmpeg verification",
    "Output folder",
}
TRANSFER_STAGE = re.compile(r"(Video and audio|Video|Audio|Media) transfer\b")


def next_action(code, *, packaged=None, macos=None):
    if packaged is None:
        packaged = package_runtime.ROOT is not None
    if macos is None:
        macos = platform_support.MACOS
    if code == "dependency-missing" and not packaged:
        return SOURCE_DEPENDENCY_ACTION
    if code == "output-folder" and macos and not packaged:
        return MAC_SOURCE_OUTPUT_ACTION
    actions = MAC_NEXT_ACTIONS if macos else NEXT_ACTIONS
    return actions.get(code, actions["unexpected"])


def site_host(url):
    """Return only the lowercase host name of a URL, or None."""
    try:
        host = urlsplit(url.strip()).hostname
        if host:
            host = host.encode("idna").decode("ascii").lower()
    except (ValueError, UnicodeError):
        return None
    if host and re.fullmatch(r"[a-z0-9.-]{1,253}|[0-9a-f:.]{2,45}", host):
        return host
    return None


def summary_stage(stage):
    if stage in KNOWN_STAGES:
        return stage
    if stage and (match := TRANSFER_STAGE.match(stage)):
        return match.group(0)
    return "Other" if stage else "None"


def support_summary(*, version, outcome, stage, code, input_kind, host, windows=None, macos=None, newline="\r\n"):
    """Build the support text only from structured, non-identifying fields."""
    failed = outcome in {"Failed", "Cancelled"}
    return newline.join((
        "Video Fetch support summary",
        f"App version: {version}",
        f"macOS: {macos}" if macos is not None else f"Windows: {windows}",
        f"Outcome: {outcome}",
        f"Failed stage: {summary_stage(stage) if failed else 'None'}",
        f"Error code: {code if code in ERROR_CODES else 'None'}",
        f"Input type: {input_kind}",
        f"Site host: {host or 'Not available'}",
    ))


def package_version():
    """Return the installed package's four-part version, or None outside a readable package."""
    if package_runtime.ROOT is None:
        return None
    try:
        if package_runtime.MAC_APP:
            with (package_runtime.ROOT.parent / "Info.plist").open("rb") as stream:
                version = plistlib.load(stream).get("CFBundleVersion")
        else:
            identity = ElementTree.parse(package_runtime.ROOT / "AppxManifest.xml").getroot().find(
                "{http://schemas.microsoft.com/appx/manifest/foundation/windows10}Identity")
            version = identity.get("Version") if identity is not None else None
        if isinstance(version, str) and re.fullmatch(r"\d+(\.\d+){3}", version):
            return version
    except (OSError, ElementTree.ParseError, plistlib.InvalidFileException, ValueError):
        pass
    return None


# The publisher's notice, as in LICENSE. The Windows SDK terms for the Microsoft runtime
# inside yt-dlp require a valid copyright notice on the program.
COPYRIGHT = "Copyright © 2026 andremunay"


def copyright_line():
    version = package_version()
    return f"Video Fetch {version} · {COPYRIGHT}" if version else f"Video Fetch · {COPYRIGHT}"


def app_version():
    if package_runtime.ROOT is not None:
        return package_version() or "package (version unavailable)"
    try:
        result = subprocess.run(["git", "describe", "--always", "--dirty", "--abbrev=12"], cwd=package_runtime.APP,
                                capture_output=True, text=True, timeout=3, stdin=subprocess.DEVNULL,
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        described = result.stdout.strip()
        if result.returncode == 0 and re.fullmatch(r"[\w.+-]{1,80}", described):
            return f"source {described}"
    except (OSError, subprocess.SubprocessError):
        pass
    return "source"


windows_build = platform_support.windows_build


if __name__ == "__main__":
    package_runtime.configure_environment()
    if sys.argv[1:] == ["--worker"]:
        sys.exit(worker())
    sys.exit("Usage: run_session.py --worker")
