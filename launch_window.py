"""Let the Explorer launcher know when its window has initialized."""

from pathlib import Path
import subprocess
import sys


def launch():
    pythonw = Path(sys.executable).with_name("pythonw.exe")
    process = subprocess.Popen([pythonw, __file__, "--window"], stdout=subprocess.PIPE,
                               stderr=subprocess.DEVNULL, encoding="utf-8")
    with process.stdout:
        for line in process.stdout:
            if line == "READY\n":
                return 0
            print(line.rstrip())
    return process.wait() or 1


def window():
    with sys.stdout as startup:
        startup.reconfigure(encoding="utf-8", errors="backslashreplace")
        try:
            from progress_window import create_window
            root = create_window()
        except Exception as error:
            print(f"{type(error).__name__}: {error}", file=startup)
            return 1
        print("READY", file=startup)
    root.mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(window() if sys.argv[1:] == ["--window"] else launch())
