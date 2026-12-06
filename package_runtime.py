"""Paths shared by the MSIX window and worker, including in an unpacked build."""

import os
from pathlib import Path
import shutil


APP = Path(__file__).resolve().parent
ROOT = APP.parent if APP.name == "app" and (APP.parent / "AppxManifest.xml").is_file() else None


class MissingComponent(FileNotFoundError):
    failure = "dependency-missing"


def tool(name):
    if ROOT is None:
        return shutil.which(name)
    executable = ROOT / "bin" / (name.removesuffix(".exe") + ".exe")
    if not executable.is_file():
        raise MissingComponent(f"The packaged {executable.name} is missing. Repair or reinstall Video Fetch.")
    return str(executable)


def bundled_node():
    return ROOT / "runtime" / "Lib" / "site-packages" / "playwright" / "driver" / "node.exe"


def js_options(*, require_node=False):
    if ROOT is None:
        return []
    node = bundled_node()
    if require_node and not node.is_file():
        raise MissingComponent("The packaged node.exe is missing. Repair or reinstall Video Fetch.")
    return ["--no-js-runtimes", "--js-runtimes", f"node:{node}"]


def configure_environment():
    if ROOT is not None:
        tcl = ROOT / "runtime" / "tcl"
        os.environ.update(TCL_LIBRARY=str(tcl / "tcl8.6"), TK_LIBRARY=str(tcl / "tk8.6"),
                          PLAYWRIGHT_NODEJS_PATH=str(bundled_node()))
