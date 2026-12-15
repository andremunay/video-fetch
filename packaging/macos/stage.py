"""Assemble and sign Video Fetch.app from verified inputs. Run by scripts/build-macos-app.sh.

Usage: stage.py CACHE MEDIA_DIRECTORY OUTPUT_DIRECTORY IDENTITY

CACHE holds the pinned inputs from inputs.tsv, already checked by the build
script. MEDIA_DIRECTORY holds ffmpeg and ffprobe from scripts/build-macos-ffmpeg.sh.
IDENTITY is a Developer ID Application identity, or - for an ad hoc local build.
"""

import hashlib
from pathlib import Path
import plistlib
import shutil
import stat
import subprocess
import sys
import tarfile

PACKAGING = Path(__file__).resolve().parent
REPO = PACKAGING.parent.parent
PYTHON_VERSION = "3.14"
MEDIA = {
    "ffmpeg": "c7f01bf05ed515feca3cbb73b6fb14ce2ca251b8d2598aec7f589b8a6af293e4",
    "ffprobe": "07ab2d0139b3ddf11a7f9c72cfdfae867860b2461665c0a76b1fa3405a290a57",
}
NODE_SHA256 = "01664f317e265db40aafb46abcc7c3800fda6f315a07349219d9041da0722e8b"
# Shared with the Windows package, plus the macOS window and the yt-dlp entry point.
APP_FILES = (
    "browser_discovery.py", "browser_download.py", "browser_observer.js", "download_video.py",
    "hls_body.py", "http_transport.py", "mac_window.py", "output_name.py", "package_runtime.py", "platform_support.py",
    "playback.py", "process_output.py", "progress_events.py", "run_session.py", "site_pages.py", "video_fetch.py",
    "vimeo_player.py",
)
# Standard library folders the app never imports, as in the Windows runtime.
STDLIB_OMIT = ("ensurepip", "idlelib", "site-packages", "test", "turtledemo", "venv", f"config-{PYTHON_VERSION}-darwin")
SOURCE_RELEASE = "1.2.0.0-arm64"
# The inventory and every file it links to, at their checkout paths so its links resolve in
# Notices. scripts/stage-macos-sources.sh puts the same files in the media tools source archive.
NOTICE_FILES = ("docs/macos-dependencies.md", "docs/macos-build.md", "docs/ffmpeg-macos-configuration.txt",
                "scripts/build-macos-ffmpeg.sh", "packaging/macos/inputs.tsv",
                "packaging/macos/notices/LICENSE.zstd.txt", f"packaging/macos/sources/{SOURCE_RELEASE}/media-tools.tsv",
                f"packaging/macos/sources/{SOURCE_RELEASE}/SOURCE.txt")
MACHO_MAGIC = {b"\xcf\xfa\xed\xfe", b"\xca\xfe\xba\xbe", b"\xbe\xba\xfe\xca", b"\xce\xfa\xed\xfe"}


def inputs():
    lines = (PACKAGING / "inputs.tsv").read_text(encoding="utf-8").splitlines()
    header = lines[0].split("\t")
    return [dict(zip(header, line.split("\t"))) for line in lines[1:] if line]


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def verify(path, expected):
    actual = digest(path)
    if actual != expected:
        raise SystemExit(f"{path.name}: expected SHA-256 {expected}, got {actual}")


def run(*command, **options):
    print("+", " ".join(map(str, command)), flush=True)
    return subprocess.run(list(map(str, command)), check=True, **options)


def is_macho(path):
    if path.is_symlink() or not path.is_file():
        return False
    with path.open("rb") as stream:
        return stream.read(4) in MACHO_MAGIC


def machos(root):
    return sorted((path for path in root.rglob("*") if is_macho(path)), key=lambda p: (-len(p.parts), str(p)))


def thin(path):
    archs = subprocess.run(["lipo", "-archs", path], check=True, capture_output=True, text=True).stdout.split()
    if archs == ["arm64"]:
        return
    if "arm64" not in archs:
        raise SystemExit(f"{path} has no arm64 code: {archs}")
    temporary = path.with_name(path.name + ".thin")
    run("lipo", "-thin", "arm64", "-output", temporary, path)
    temporary.chmod(path.stat().st_mode)
    temporary.replace(path)


def minimum_macos(path):
    """Return the lowest macOS version a Mach-O declares, as a tuple."""
    output = subprocess.run(["otool", "-l", path], check=True, capture_output=True, text=True).stdout.splitlines()
    versions = []
    for index, line in enumerate(output):
        words = line.split()
        if words[:2] == ["cmd", "LC_BUILD_VERSION"]:
            for following in output[index:index + 6]:
                if following.split()[:1] == ["minos"]:
                    versions.append(following.split()[1])
        elif words[:2] == ["cmd", "LC_VERSION_MIN_MACOSX"]:
            for following in output[index:index + 4]:
                if following.split()[:1] == ["version"]:
                    versions.append(following.split()[1])
    if not versions:
        raise SystemExit(f"{path} declares no minimum macOS version")
    return max(tuple(map(int, version.split("."))) for version in versions)


def install_python(cache, resources):
    archive = cache / "cpython-3.14.11+20261211-aarch64-apple-darwin-install_only.tar.gz"
    extracted = resources.parent.parent.parent / "python-input"
    with tarfile.open(archive) as bundle:
        bundle.extractall(extracted, filter="tar")
    source = extracted / "python"
    target = resources / "python"
    (target / "bin").mkdir(parents=True)
    shutil.copy2(source / "bin" / f"python{PYTHON_VERSION}", target / "bin")
    library = target / "lib"
    library.mkdir()
    for item in (source / "lib").iterdir():
        if item.name in {"pkgconfig"}:
            continue
        if item.name == f"python{PYTHON_VERSION}":
            shutil.copytree(item, library / item.name, symlinks=True, ignore=shutil.ignore_patterns(
                "__pycache__", *STDLIB_OMIT, "_test*.so", "_ctypes_test*", "_xxtestfuzz*", "xxlimited*", "xxsubtype*"))
        elif item.is_dir():
            shutil.copytree(item, library / item.name, symlinks=True,
                            ignore=shutil.ignore_patterns("demos", "*.a", "pkgIndex.tcl.in"))
        else:
            shutil.copy2(item, library / item.name, follow_symlinks=False)
    (library / f"python{PYTHON_VERSION}" / "site-packages").mkdir()
    return source


def install_wheels(cache, python_input, resources):
    site = resources / "python" / "lib" / f"python{PYTHON_VERSION}" / "site-packages"
    wheels = [cache / row["name"] for row in inputs() if row["role"] == "wheel"]
    run(python_input / "bin" / "python3", "-I", "-m", "pip", "install", "--quiet", "--no-index", "--no-deps",
        "--no-compile", "--disable-pip-version-check", "--target", site, *wheels)
    for extra in (site / "bin", site / "greenlet" / "tests"):
        shutil.rmtree(extra, ignore_errors=True)
    for cache_dir in site.rglob("__pycache__"):
        shutil.rmtree(cache_dir)
    verify(site / "playwright" / "driver" / "node", NODE_SHA256)
    return site


def install_app(resources):
    app = resources / "app"
    app.mkdir()
    for name in APP_FILES:
        shutil.copy2(REPO / name, app / name)
    shutil.copy2(PACKAGING / "yt_dlp_main.py", app / "yt_dlp_main.py")
    bin_dir = resources / "bin"
    bin_dir.mkdir()
    shutil.copy2(PACKAGING / "yt-dlp", bin_dir / "yt-dlp")
    (bin_dir / "yt-dlp").chmod(0o755)
    return bin_dir


def install_media(media, bin_dir):
    for name, expected in MEDIA.items():
        verify(media / name, expected)
        shutil.copy2(media / name, bin_dir / name)
        (bin_dir / name).chmod(0o755)


def extract_members(archive, members, target, *, mode="r:*"):
    with tarfile.open(archive, mode) as bundle:
        for name, destination in members.items():
            stream = bundle.extractfile(name)
            if stream is None:
                raise SystemExit(f"{archive.name} has no file {name}")
            destination = target / destination
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(stream.read())


def stage_inventory(notices):
    """Copy the project license, the source offer and the dependency inventory with its linked files."""
    notices.mkdir()
    shutil.copyfile(REPO / "LICENSE", notices / "Video-Fetch-LICENSE.txt")
    shutil.copyfile(PACKAGING / "sources" / SOURCE_RELEASE / "SOURCE.txt", notices / "SOURCE.txt")
    for name in NOTICE_FILES:
        target = notices / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(REPO / name, target)


def stage_notices(cache, resources, site):
    notices = resources / "Notices"
    stage_inventory(notices)
    # CPython and the libraries python-build-standalone compiled into it.
    full = cache / "cpython-3.14.11+20261211-aarch64-apple-darwin-pgo+lto-full.tar.zst"
    with tarfile.open(full, "r:zst") as bundle:
        names = [member.name for member in bundle.getmembers()
                 if member.isfile() and (member.name.startswith("python/licenses/") or member.name == "python/PYTHON.json")]
    extract_members(full, {name: "python/" + name.removeprefix("python/").replace("licenses/", "")
                           for name in names}, notices)
    shutil.copyfile(resources / "python" / "lib" / f"python{PYTHON_VERSION}" / "LICENSE.txt",
                    notices / "python" / "LICENSE.txt")
    # Releases before 20261211 left licenses/LICENSE.zstd.txt out of the archive. 20261211 ships it for
    # zstd 1.6.0 with the same text as this copy of python/cpython-source-deps' zstd LICENSE, so this
    # writes identical bytes and keeps the notice if a later archive leaves it out again.
    shutil.copyfile(PACKAGING / "notices" / "LICENSE.zstd.txt", notices / "python" / "LICENSE.zstd.txt")
    # Python packages keep their dist-info licenses in place; Notices repeats them.
    for info in sorted(site.glob("*.dist-info")):
        for path in sorted(info.rglob("*")):
            if path.is_file() and (path.parent.name == "licenses" or "licenses" in path.relative_to(info).parts
                                   or path.name.upper().startswith(("LICENSE", "COPYING", "NOTICE"))):
                target = notices / "python-packages" / info.name / path.relative_to(info)
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(path, target)
        if not (notices / "python-packages" / info.name).exists():
            # pyobjc-core's wheel has no license file. Its METADATA names the MIT License; the
            # same PyObjC project license ships with pyobjc-framework-Cocoa.
            target = notices / "python-packages" / info.name / "METADATA"
            target.parent.mkdir(parents=True)
            shutil.copyfile(info / "METADATA", target)
    driver = site / "playwright" / "driver"
    for relative in ("LICENSE", "package/LICENSE", "package/NOTICE", "package/ThirdPartyNotices.txt"):
        target = notices / "playwright-driver" / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(driver / relative, target)
    extract_members(cache / "ffmpeg-9.1.tar.xz", {
        "ffmpeg-9.1/COPYING.LGPLv2.1": "ffmpeg/COPYING.LGPLv2.1", "ffmpeg-9.1/LICENSE.md": "ffmpeg/LICENSE.md",
        "ffmpeg-9.1/CREDITS": "ffmpeg/CREDITS"}, notices)
    extract_members(cache / "dav1d-1.5.5.tar.xz", {"dav1d-1.5.5/COPYING": "dav1d/COPYING"}, notices)


def write_bundle_files(contents, python_input):
    shutil.copyfile(PACKAGING / "Info.plist", contents / "Info.plist")
    (contents / "PkgInfo").write_bytes(b"APPL????")
    resources = contents / "Resources"
    run("iconutil", "-c", "icns", PACKAGING / "AppIcon.iconset", "-o", resources / "VideoFetch.icns")
    macos = contents / "MacOS"
    macos.mkdir()
    run("clang", "-arch", "arm64", "-mmacosx-version-min=13.5", "-O2", "-Wall", "-Werror",
        f"-I{python_input / 'include' / f'python{PYTHON_VERSION}'}", PACKAGING / "launcher.c",
        f"-L{python_input / 'lib'}", f"-lpython{PYTHON_VERSION}",
        "-Wl,-rpath,@executable_path/../Resources/python/lib", "-o", macos / "Video Fetch")


def check_architecture(bundle, minimum):
    declared = plistlib.loads((bundle / "Contents" / "Info.plist").read_bytes())["LSMinimumSystemVersion"]
    files = machos(bundle)
    highest = (0,)
    for path in files:
        thin(path)
        highest = max(highest, minimum_macos(path))
    for path in files:
        archs = subprocess.run(["lipo", "-archs", path], check=True, capture_output=True, text=True).stdout.split()
        if archs != ["arm64"]:
            raise SystemExit(f"{path} is {archs}, not arm64 only")
    found = ".".join(map(str, highest))
    if tuple(map(int, declared.split("."))) != highest or declared != minimum:
        raise SystemExit(f"Info.plist declares macOS {declared}; the bundled code requires {found}")
    print(f"{len(files)} Mach-O files, all arm64; highest declared minimum macOS {found}")
    return files


def sign(bundle, files, identity):
    """Sign every Mach-O inside out, then the bundle, under the hardened runtime."""
    timestamp = "--timestamp" if identity != "-" else "--timestamp=none"
    main = bundle / "Contents" / "MacOS" / "Video Fetch"
    # Ad hoc test builds keep the hardened runtime but cannot share a Team ID, so
    # the two programs that load the bundle's libraries skip library validation.
    adhoc = ["--entitlements", PACKAGING / "adhoc-library-validation.entitlements"] if identity == "-" else []
    for path in files:
        if path == main:
            continue
        options = []
        if path.name == "node" and path.parent.name == "driver":
            options = ["--entitlements", PACKAGING / "node.entitlements"]
        elif path.name == f"python{PYTHON_VERSION}" and path.parent.name == "bin":
            options = adhoc
        run("codesign", "--force", "--sign", identity, timestamp, "--options", "runtime", *options, path)
    run("codesign", "--force", "--sign", identity, timestamp, "--options", "runtime", *adhoc, bundle)
    run("codesign", "--verify", "--deep", "--strict", "--verbose=2", bundle)


def main():
    if len(sys.argv) != 5:
        raise SystemExit(__doc__)
    cache, media, output = (Path(argument).resolve() for argument in sys.argv[1:4])
    identity = sys.argv[4]
    bundle = output / "Video Fetch.app"
    if bundle.exists():
        raise SystemExit(f"{bundle} already exists; use a new output directory")
    contents = bundle / "Contents"
    resources = contents / "Resources"
    resources.mkdir(parents=True)
    python_input = install_python(cache, resources)
    site = install_wheels(cache, python_input, resources)
    bin_dir = install_app(resources)
    install_media(media, bin_dir)
    stage_notices(cache, resources, site)
    write_bundle_files(contents, python_input)
    for path in bundle.rglob("*"):
        if path.is_file() and not path.is_symlink():
            mode = path.stat().st_mode
            path.chmod(mode & ~(stat.S_IWGRP | stat.S_IWOTH))
    files = check_architecture(bundle, "13.5")
    sign(bundle, files, identity)
    shutil.rmtree(output / "python-input")


if __name__ == "__main__":
    main()
