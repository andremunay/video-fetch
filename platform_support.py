"""Operating-system services shared by the Windows and macOS windows.

The workflow and its worker protocol are the same on both systems. This module
holds what differs: how the worker's process tree is contained and stopped, how
saved files open, and how the system version appears in the support summary.
"""

from collections import defaultdict
from contextlib import suppress
import os
from pathlib import Path
import platform
import signal
import subprocess
import sys
from threading import Lock

WINDOWS = os.name == "nt"
MACOS = sys.platform == "darwin"


def worker_python():
    """Return the interpreter for the background worker."""
    if WINDOWS:
        # The window runs under pythonw.exe. The worker needs the console
        # interpreter so its standard streams are the parent's pipes.
        return Path(sys.executable).with_name("python.exe")
    return Path(sys.executable)


def worker_options():
    """Return the Popen options that put the worker in its own process tree."""
    if WINDOWS:
        return {"creationflags": subprocess.CREATE_NO_WINDOW}
    # A new session makes the worker the leader of its own process group, so
    # stopping it cannot reach the window or anything the user started.
    return {"start_new_session": True}


def contain(process):
    """Return an object whose close() stops the worker and every process it started."""
    if WINDOWS:
        from windows_job import WindowsJob
        return WindowsJob(process.pid)
    return ProcessSession(process)


def process_table():
    """Return (pid, parent pid, process group) for every process the user can see."""
    result = subprocess.run(["/bin/ps", "-A", "-o", "pid=,ppid=,pgid="], stdin=subprocess.DEVNULL,
                            capture_output=True, text=True, timeout=10)
    rows = []
    for line in result.stdout.splitlines():
        fields = line.split()
        if len(fields) == 3 and all(field.isdecimal() for field in fields):
            rows.append(tuple(map(int, fields)))
    return rows


class ProcessSession:
    """Stop a POSIX worker session together with every descendant, including detached ones.

    The worker leads its own session. yt-dlp, FFmpeg and the Playwright driver
    stay in its process group, but Playwright starts each browser in a new
    session of its own. Stopping the worker's group first keeps it from starting
    or reaping anything while its descendants are listed. Every listed process,
    and each process group led by one of them, is then killed.
    """

    def __init__(self, process):
        self.group = process.pid
        self.lock = Lock()
        self.closed = False

    def close(self):
        with self.lock:
            if self.closed:
                return
            self.closed = True
        with suppress(ProcessLookupError, PermissionError):
            os.killpg(self.group, signal.SIGSTOP)
        try:
            table = process_table()
        except (OSError, subprocess.SubprocessError):
            table = []
        children = defaultdict(list)
        groups = {}
        for pid, parent, group in table:
            children[parent].append(pid)
            groups[pid] = group
        found = {pid for pid, group in groups.items() if group == self.group}
        pending = list(found)
        while pending:
            for child in children[pending.pop()]:
                if child not in found:
                    found.add(child)
                    pending.append(child)
        # Only groups led by a descendant: those cannot contain unrelated processes.
        led = {groups[pid] for pid in found if groups[pid] == pid}
        for group in {self.group} | led:
            with suppress(ProcessLookupError, PermissionError):
                os.killpg(group, signal.SIGKILL)
        for pid in found:
            with suppress(ProcessLookupError, PermissionError):
                os.kill(pid, signal.SIGKILL)


def open_path(path):
    """Open a saved video or folder with the user's default application."""
    if WINDOWS:
        os.startfile(path)
        return
    if not MACOS:
        raise OSError("Opening files is supported on Windows and macOS.")
    result = subprocess.run(["/usr/bin/open", os.fspath(path)], stdin=subprocess.DEVNULL,
                            capture_output=True, text=True, timeout=30)
    if result.returncode:
        raise OSError(result.stderr.strip() or f"open exited with status {result.returncode}")


def view_text(path):
    """Show a saved HTML dump as plain text."""
    if WINDOWS:
        subprocess.Popen(["notepad.exe", str(path)])
        return
    if not MACOS:
        raise OSError("Viewing files is supported on Windows and macOS.")
    # TextEdit shows page.dump as text; a browser would run the page's scripts.
    result = subprocess.run(["/usr/bin/open", "-e", os.fspath(path)], stdin=subprocess.DEVNULL,
                            capture_output=True, text=True, timeout=30)
    if result.returncode:
        raise OSError(result.stderr.strip() or f"open exited with status {result.returncode}")


def windows_build():
    try:
        version = sys.getwindowsversion()
        return f"{version.major}.{version.minor}.{version.build}"
    except AttributeError:
        return "Not Windows"


def macos_version():
    version = platform.mac_ver()[0]
    return version if version and all(part.isdecimal() for part in version.split(".")) else "Not macOS"


def system_field():
    """Return the support summary's system line as (label, version)."""
    return ("macOS", macos_version()) if MACOS else ("Windows", windows_build())
