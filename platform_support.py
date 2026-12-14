"""Operating-system services shared by the Windows and macOS windows.

The workflow and its worker protocol are the same on both systems. This module
holds what differs: how the worker's process tree is contained and stopped, how
a saved video opens and is shown in its folder, and how the system version
appears in the support summary.
"""

from collections import defaultdict
from contextlib import suppress
import os
from pathlib import Path
import platform
import signal
import subprocess
import sys
from threading import Event, Lock, Thread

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


SAMPLE_SECONDS = 0.5


class ProcessSession:
    """Stop a POSIX worker session together with every descendant, including detached ones.

    The worker leads its own session. yt-dlp, FFmpeg and the Playwright driver
    stay in its process group, but Playwright starts each browser in a new
    session of its own. If the driver exits first, the browser is re-parented
    to launchd and no longer descends from the worker. So the process table is
    sampled during the run, and every process group led by a descendant is
    recorded until none of its recorded members remains.

    Stopping the worker's group first keeps it from starting or reaping
    anything while its descendants are listed. Every listed process and each
    recorded group is then killed. close() returns False, and can be called
    again, when the processes could not be listed.
    """

    def __init__(self, process, *, interval=SAMPLE_SECONDS):
        self.group = process.pid
        self.lock = Lock()
        self.closed = False
        self.tracked = {}  # process group -> its members at the last listing
        self.stopping = Event()
        Thread(target=self.sample, args=(interval,), daemon=True).start()

    def sample(self, interval):
        while not self.stopping.wait(interval):
            try:
                table = process_table()
            except (OSError, subprocess.SubprocessError):
                continue
            with self.lock:
                if not self.closed:
                    self.record(table)

    def record(self, table):
        """Return the worker's descendants in table and update the recorded groups."""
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
        led = {pid for pid in found if groups[pid] == pid and pid != self.group}
        members = defaultdict(set)
        for pid, group in groups.items():
            if group in led or group in self.tracked:
                members[group].add(pid)
        # A recorded group stays recorded while one of its recorded members
        # remains in it, so a reused group number is never signalled.
        self.tracked = {group: members[group] for group in led | set(self.tracked)
                        if group in led or members[group] & self.tracked[group]}
        return found

    def close(self):
        with self.lock:
            if self.closed:
                return True
            with suppress(ProcessLookupError, PermissionError):
                os.killpg(self.group, signal.SIGSTOP)
            try:
                table = process_table()
            except (OSError, subprocess.SubprocessError):
                table = None
            found = self.record(table) if table is not None else set()
            for group in {self.group} | set(self.tracked):
                with suppress(ProcessLookupError, PermissionError):
                    os.killpg(group, signal.SIGKILL)
            for pid in found:
                with suppress(ProcessLookupError, PermissionError):
                    os.kill(pid, signal.SIGKILL)
            if table is None:
                return False  # Incomplete: another close() lists the processes again.
            self.closed = True
            self.stopping.set()
            return True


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


def windows_directory():
    """Return the Windows folder from the system, not from an environment variable."""
    import ctypes

    buffer = ctypes.create_unicode_buffer(260)
    length = ctypes.windll.kernel32.GetWindowsDirectoryW(buffer, len(buffer))
    if not 0 < length < len(buffer):
        raise OSError("The Windows folder could not be found.")
    return buffer.value


def reveal_path(path):
    """Show a saved video selected in File Explorer or Finder."""
    if WINDOWS:
        # Explorer reads its own command line. Windows paths cannot contain quotes.
        # Name it by full path so a file called explorer.exe in the working folder is never run.
        explorer = os.path.join(windows_directory(), "explorer.exe")
        subprocess.Popen(f'"{explorer}" /select,"{os.fspath(path)}"', executable=explorer)
        return
    if not MACOS:
        raise OSError("Showing files is supported on Windows and macOS.")
    result = subprocess.run(["/usr/bin/open", "-R", os.fspath(path)], stdin=subprocess.DEVNULL,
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
