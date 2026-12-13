"""Build the MSIX payload from verified inputs with the extracted PSF interpreter."""

import hashlib
import json
from pathlib import Path
import re
import shutil
import struct
import sys
from xml.etree import ElementTree
from zipfile import ZipFile
import zlib


PACKAGING = Path(__file__).resolve().parent
REPO = PACKAGING.parent.parent
MEDIA = {
    "ffmpeg.exe": "b040072ce9cf17735fa348661e2ca8ec7b21cc536e74c581976faf13839b21cd",
    "ffprobe.exe": "8ffec3fd1e67ce3d98e0b70e882a2f7f549293b87fa932ed83c2ca2564ff782f",
}
NODE_SHA256 = "f5109dc868ec38703ad8f305e0aceece717cb60d4889873f434017af4e96cccb"
NOTICES_SHA256 = "94729b090ada08bd0b02b625c1057d25a06ec475c4f164a95887e81e64aa133f"
APP_FILES = (
    "browser_discovery.py", "browser_download.py", "browser_observer.js", "download_video.py",
    "hls_body.py", "http_transport.py", "output_name.py", "package_runtime.py", "platform_support.py", "playback.py",
    "process_output.py", "progress_events.py", "progress_window.py", "run_session.py", "site_pages.py",
    "video_fetch.py", "vimeo_player.py", "win32_ui.py", "windows_job.py",
)


def verify(path, expected):
    with path.open("rb") as stream:
        actual = hashlib.file_digest(stream, "sha256").hexdigest()
    if actual != expected:
        raise ValueError(f"{path.name}: expected SHA-256 {expected}, got {actual}")


def windows_name(name):
    """Return the path Windows would write for an archive name: case-folded, with trailing dots and spaces dropped."""
    return "/".join(part.rstrip(". ") for part in name.replace("\\", "/").lower().split("/"))


# PyInstaller table-of-contents types for runtime options, modules, packages and scripts.
NOT_EXTRACTED = (b"o", b"m", b"M", b"s")


def bundled_files(path):
    """Read the files a PyInstaller one-file executable extracts (archive format 2.1 and later)."""
    data = path.read_bytes()
    cookie = data.rfind(b"MEI\x0c\x0b\x0a\x0b\x0e")
    if cookie < 0:
        raise ValueError(f"{path.name} is not a PyInstaller one-file executable")
    try:
        # The cookie is the magic, archive length, table offset and length, Python version and a 64-byte DLL name.
        length, toc, toc_length = struct.unpack("!III", data[cookie + 8:cookie + 20])
        start = cookie + 88 - length
        entries, extracted, offset, end = {}, set(), start + toc, start + toc + toc_length
        if start < 0 or end > cookie:
            raise ValueError("table of contents outside the archive")
        while offset < end:
            size, position, stored, _, compressed, kind = struct.unpack("!IIIIBc", data[offset:offset + 18])
            if size < 18 or offset + size > end or start + position + stored > start + toc:
                raise ValueError("entry outside the table of contents")
            name = data[offset + 18:offset + size].rstrip(b"\0").decode()
            body = data[start + position:start + position + stored]
            offset += size
            # Runtime options, modules and scripts are read in place, never extracted as files.
            if kind in NOT_EXTRACTED:
                continue
            # Refuse names that the bootloader or Windows could resolve to another file: a NUL ends the
            # name early, non-ASCII letters fold case differently, and streams, short names and empty,
            # current or parent folder segments alias other paths.
            parts = name.replace("\\", "/").split("/")
            if (not name.isascii() or any(mark in name for mark in ("\0", ":", "~"))
                    or any(part.rstrip(". ") == "" for part in parts)):
                raise ValueError(f"unsafe entry name {name!r}")
            # A repeated name, as Windows would extract it, could hide one copy from the inventory check.
            if windows_name(name) in extracted:
                raise ValueError(f"{name} appears twice")
            extracted.add(windows_name(name))
            entries[name] = zlib.decompress(body) if compressed else body
    except (struct.error, zlib.error, UnicodeDecodeError, ValueError) as error:
        raise ValueError(f"{path.name}: malformed PyInstaller archive ({error})") from None
    return entries


RUNTIME_LIST = "yt-dlp-microsoft-runtime.tsv"
BUILD_TOOLS = "build-tools.tsv"
SOURCE_DIRECTIONS = "SOURCE.txt"
# The inventory and the files it links to. Notices keeps their checkout paths, as the source
# archives do, so the inventory's relative links resolve in all three places.
NOTICE_FILES = ("docs/windows-dependencies.md", "docs/windows-notices.zip",
                "docs/ffmpeg-configuration.txt", "scripts/build-store-ffmpeg.sh")


def release_file(name):
    identity = ElementTree.parse(PACKAGING / "AppxManifest.xml").find("{*}Identity")
    release = f"{identity.attrib['Version']}-{identity.attrib['ProcessorArchitecture']}"
    path = PACKAGING / "sources" / release / name
    if not path.is_file():
        raise ValueError(f"{path} is missing; add the release pins for {release}")
    return path


def runtime_inventory():
    return release_file(RUNTIME_LIST)


def stage_notices(notices):
    """Write the component notices, project license, source directions and linked inventory files."""
    archive = REPO / "docs" / "windows-notices.zip"
    verify(archive, NOTICES_SHA256)
    with ZipFile(archive) as bundle:
        bundle.extractall(notices)
    shutil.copyfile(REPO / "LICENSE", notices / "Video-Fetch-LICENSE.txt")
    shutil.copyfile(release_file(SOURCE_DIRECTIONS), notices / SOURCE_DIRECTIONS)
    lists = [release_file(name).relative_to(REPO).as_posix() for name in (BUILD_TOOLS, RUNTIME_LIST)]
    for name in (*NOTICE_FILES, *lists):
        target = notices / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(REPO / name, target)


# Microsoft's Universal CRT, Visual C++, C++ AMP, OpenMP, MFC and ATL redistributable families, including debug builds.
MICROSOFT_RUNTIME_PREFIXES = ("ucrtbase", "api-ms-win-", "vcruntime", "msvcp", "msvcr", "concrt",
                              "vcomp", "vccorlib", "vcamp", "libomp", "mfc", "atl")


def is_microsoft_runtime(name):
    # Match by file name so a copy in an archive subdirectory cannot bypass the inventory.
    base = windows_name(name).rsplit("/", 1)[-1]
    return base.endswith(".dll") and base.startswith(MICROSOFT_RUNTIME_PREFIXES)


def read_runtime_inventory():
    lines = runtime_inventory().read_text(encoding="utf-8").splitlines()
    if not lines or lines[0] != "sha256\tbytes\tfilename":
        raise ValueError(f"{RUNTIME_LIST}: expected the tab-separated header sha256, bytes, filename")
    expected = {}
    for number, row in enumerate(lines[1:], start=2):
        if not row.strip():
            continue
        fields = row.split("\t")
        if (len(fields) != 3 or re.fullmatch("[0-9a-f]{64}", fields[0]) is None
                or re.fullmatch("[0-9]+", fields[1]) is None or not fields[2]):
            raise ValueError(f"{RUNTIME_LIST} line {number}: expected lowercase SHA-256, byte count and file name")
        # Only top-level files the runtime check selects can ever match a bundled file.
        if re.fullmatch(r"[A-Za-z0-9_.-]+", fields[2]) is None or not is_microsoft_runtime(fields[2]):
            raise ValueError(f"{RUNTIME_LIST} line {number}: {fields[2]} is not a top-level Microsoft runtime DLL")
        # Names are compared as Windows extracts them, so case and trailing dots don't matter.
        if windows_name(fields[2]) in expected:
            raise ValueError(f"{RUNTIME_LIST} line {number}: {fields[2]} is listed twice")
        expected[windows_name(fields[2])] = (fields[0], int(fields[1]))
    return expected


def verify_microsoft_runtime(yt_dlp):
    """Match the Microsoft runtime DLLs inside yt-dlp to the release's redistribution inventory."""
    expected = read_runtime_inventory()
    bundled = {windows_name(name): (hashlib.sha256(body).hexdigest(), len(body))
               for name, body in bundled_files(yt_dlp).items() if is_microsoft_runtime(name)}
    if bundled != expected:
        unlisted = sorted(bundled.keys() - expected.keys())
        missing = sorted(expected.keys() - bundled.keys())
        changed = [f"{name} is {bundled[name]}, listed as {expected[name]}"
                   for name in sorted(bundled.keys() & expected.keys()) if bundled[name] != expected[name]]
        raise ValueError(f"{yt_dlp.name}: Microsoft runtime files differ from {RUNTIME_LIST}: "
                         f"unlisted {unlisted}, missing {missing}, changed {changed}")


def stage_runtime(image, runtime, inputs):
    runtime.mkdir()
    for name in ("python.exe", "pythonw.exe", "python3.dll", "python314.dll",
                 "vcruntime140.dll", "vcruntime140_1.dll", "LICENSE.txt"):
        shutil.copyfile(image / name, runtime / name)

    def skip(directory, names):
        omitted = {"__pycache__"}
        if Path(directory) == image / "Lib":
            omitted.update({"ensurepip", "site-packages", "idlelib", "venv", "turtledemo", "test"})
        return omitted

    shutil.copytree(image / "Lib", runtime / "Lib", ignore=skip)
    (runtime / "DLLs").mkdir()
    for path in (image / "DLLs").iterdir():
        if path.suffix in (".dll", ".pyd") and not path.name.startswith(("_test", "_ctypes_test")):
            shutil.copyfile(path, runtime / "DLLs" / path.name)
    for name in ("tcl8", "tcl8.6", "tk8.6", "dde1.4", "reg1.3"):
        shutil.copytree(image / "tcl" / name, runtime / "tcl" / name, ignore=shutil.ignore_patterns("demos"))

    packages = runtime / "Lib" / "site-packages"
    for name, path in inputs.items():
        if name.endswith(".whl"):
            with ZipFile(path) as wheel:
                for member in wheel.namelist():
                    if not (member.split("/", 1)[0].endswith(".data") or member.startswith("greenlet/tests/")):
                        wheel.extract(member, packages)
    verify(packages / "playwright" / "driver" / "node.exe", NODE_SHA256)
    (runtime / "python314._pth").write_text("..\\app\nLib\nDLLs\nLib\\site-packages\n", encoding="ascii")


def stage(layout, cache, media):
    pins = json.loads((PACKAGING / "inputs.json").read_text())
    inputs = {item["name"]: cache / item["sha256"] / item["name"] for item in pins}
    # Check the downloader's bundled Microsoft runtime before writing any of the layout.
    verify_microsoft_runtime(inputs["yt-dlp.exe"])
    for name in (BUILD_TOOLS, SOURCE_DIRECTIONS):
        release_file(name)
    stage_runtime(Path(sys.executable).parent, layout / "runtime", inputs)
    (layout / "bin").mkdir()
    for name, digest in MEDIA.items():
        destination = layout / "bin" / name
        shutil.copyfile(media / name, destination)
        verify(destination, digest)
    shutil.copyfile(inputs["yt-dlp.exe"], layout / "bin" / "yt-dlp.exe")
    (layout / "app").mkdir()
    for name in APP_FILES:
        shutil.copyfile(REPO / name, layout / "app" / name)
    shutil.copyfile(PACKAGING / "AppxManifest.xml", layout / "AppxManifest.xml")
    shutil.copytree(PACKAGING / "Assets", layout / "Assets")
    stage_notices(layout / "Notices")


if __name__ == "__main__":
    stage(*map(Path, sys.argv[1:]))
