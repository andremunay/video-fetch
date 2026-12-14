"""Paths shared by the packaged window and worker: the Windows MSIX and the macOS app.

Both run from an unpacked build as well. A source checkout uses the tools on PATH.
"""

import os
from pathlib import Path
import shutil
import sys


APP = Path(__file__).resolve().parent
ROOT = APP.parent if APP.name == "app" and (APP.parent / "AppxManifest.xml").is_file() else None
# Video Fetch.app/Contents/Resources/app holds the code; Resources is the package root.
MAC_APP = (ROOT is None and APP.name == "app" and APP.parent.name == "Resources"
           and (APP.parent.parent / "Info.plist").is_file())
if MAC_APP:
    ROOT = APP.parent
MAC_DOWNLOAD_PAGE = "andremunay.com/video-fetch"


class MissingComponent(FileNotFoundError):
    failure = "dependency-missing"


def reinstall_text():
    if MAC_APP:
        return f"Download Video Fetch again from {MAC_DOWNLOAD_PAGE} and replace the app in Applications."
    return "Repair or reinstall Video Fetch."


def tool(name):
    if ROOT is None:
        return shutil.which(name)
    name = name.removesuffix(".exe")
    executable = ROOT / "bin" / (name if MAC_APP else name + ".exe")
    if not executable.is_file():
        raise MissingComponent(f"The packaged {executable.name} is missing. {reinstall_text()}")
    return str(executable)


def bundled_node():
    if MAC_APP:
        version = f"python{sys.version_info.major}.{sys.version_info.minor}"
        return ROOT / "python" / "lib" / version / "site-packages" / "playwright" / "driver" / "node"
    return ROOT / "runtime" / "Lib" / "site-packages" / "playwright" / "driver" / "node.exe"


def js_options(*, require_node=False):
    if ROOT is None:
        return []
    node = bundled_node()
    if require_node and not node.is_file():
        raise MissingComponent(f"The packaged {node.name} is missing. {reinstall_text()}")
    return ["--no-js-runtimes", "--js-runtimes", f"node:{node}"]


def configure_environment():
    if MAC_APP:
        os.environ["PLAYWRIGHT_NODEJS_PATH"] = str(bundled_node())
    elif ROOT is not None:
        tcl = ROOT / "runtime" / "tcl"
        os.environ.update(TCL_LIBRARY=str(tcl / "tcl8.6"), TK_LIBRARY=str(tcl / "tk8.6"),
                          PLAYWRIGHT_NODEJS_PATH=str(bundled_node()))
