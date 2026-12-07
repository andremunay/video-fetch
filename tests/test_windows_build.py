import hashlib
import json
import os
from pathlib import Path
import runpy
import shutil
import struct
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile
import zlib


@unittest.skipUnless(os.name == "nt", "requires Windows PowerShell")
class WindowsBuildTests(unittest.TestCase):
    def check_case(self, case):
        with TemporaryDirectory() as directory:
            script = Path(__file__).with_name("check-windows-build.ps1")
            environment = {k: v for k, v in os.environ.items() if k.upper() != "PSMODULEPATH"}
            subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
                            str(script), directory, case], check=True, env=environment)

    def test_changed_cache_pins_and_hash_mismatch(self):
        self.check_case("cache")

    def test_failed_signing_and_export(self):
        self.check_case("signing")

    def test_missing_component_test_package_is_signed_and_leaves_release_outputs(self):
        self.check_case("missing")


class SourceArchiveTests(unittest.TestCase):
    def test_staging_keeps_configure_log_private_and_rejects_legacy_archive(self):
        repo = Path(__file__).resolve().parents[1]
        script = Path("scripts/stage-windows-sources.py")
        handoff = runpy.run_path(str(repo / script))["HANDOFF"]
        release = "1.0.0.0-x64"
        pins = Path("packaging/windows/sources") / release
        allowlist = pins / "media-build-files.txt"
        tools = pins / "build-tools.tsv"
        with TemporaryDirectory() as directory:
            root = Path(directory)
            for name in (script, "packaging/windows/AppxManifest.xml", allowlist, tools, *handoff):
                target = root / name
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(repo / name, target)
            # Use local inputs so both release groups stage offline through the CLI.
            payload = b"source fixture"
            digest = hashlib.sha256(payload).hexdigest()
            for group in ("media-tools", "yt-dlp"):
                cache = root / "cache" / group
                cache.mkdir(parents=True)
                (cache / "fixture.src").write_bytes(payload)
                (root / pins / f"{group}.tsv").write_text(
                    f"sha256\tfilename\tsource\n{digest}\tfixture.src\thttps://example.invalid/fixture.src\n"
                )
            build = root / "ffmpeg-9.1"
            for name in (root / allowlist).read_text().splitlines():
                record = build / name
                record.parent.mkdir(parents=True, exist_ok=True)
                record.write_bytes(b"public build record")
            # The configured tree must hold the exact programs the release stages.
            media = {}
            for name in ("ffmpeg.exe", "ffprobe.exe"):
                program = f"release {name}".encode()
                (build / name).write_bytes(program)
                media[name] = hashlib.sha256(program).hexdigest()
            stage = root / "packaging/windows/stage.py"
            stage.write_text(f"MEDIA = {media!r}\n")
            sentinel = "harmless-build-env-fixture"
            env = {**os.environ, "VIDEO_FETCH_TEST_SENTINEL": sentinel}
            log = build / "ffbuild/config.log"
            log.write_text(f"VIDEO_FETCH_TEST_SENTINEL={sentinel}\n")

            output = root / "sources"
            command = [sys.executable, str(root / script), "--output", str(output)]
            stage_command = [*command, "--cache", str(root / "cache"), "--ffmpeg-build", str(build)]

            # Records from another build with the same filenames are refused before anything is written.
            (build / "ffprobe.exe").write_bytes(b"another build's ffprobe.exe")
            result = subprocess.run(stage_command, capture_output=True, text=True, env=env)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("ffprobe.exe: expected SHA-256 " + media["ffprobe.exe"], result.stderr)
            self.assertFalse(output.exists())
            (build / "ffprobe.exe").unlink()
            result = subprocess.run(stage_command, capture_output=True, text=True, env=env)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("ffprobe.exe is missing", result.stderr)
            (build / "ffprobe.exe").write_bytes(b"release ffprobe.exe")

            subprocess.run(stage_command, check=True, capture_output=True, env=env)
            subprocess.run([*command, "--verify-only"], check=True, capture_output=True)
            media = output / f"Video-Fetch-{release}-media-tools-sources.zip"
            private_member = "observed/ffbuild/config.log"
            with ZipFile(media) as archive:
                self.assertIn("observed/config_components.h", archive.namelist())
                # Host build tools are listed for download, not shipped.
                self.assertEqual(archive.read("BUILD-TOOLS.tsv").decode().splitlines(), (repo / tools).read_text().splitlines())
                self.assertFalse(any(name.endswith(".deb") for name in archive.namelist()))
                self.assertNotIn("observed/ffmpeg.exe", archive.namelist())
                self.assertIn("observed/ffmpeg_g.map", archive.namelist())
                self.assertIn("observed/ffbuild/bin2c_host.d", archive.namelist())
                self.assertNotIn(private_member, archive.namelist())
            for path in output.glob("*.zip"):
                with ZipFile(path) as archive:
                    for name in archive.namelist():
                        self.assertFalse(sentinel.encode() in archive.read(name), name)

            with ZipFile(media, "a") as archive:
                archive.write(log, private_member)
            result = subprocess.run([*command, "--verify-only"], capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("Unexpected or missing archive members", result.stderr)

    def test_substituted_build_script_fails_even_with_valid_zip_crc(self):
        repo = Path(__file__).resolve().parents[1]
        recipe = runpy.run_path(str(repo / "scripts/stage-windows-sources.py"))
        manifest = "sha256\tfilename\tsource\n"
        with TemporaryDirectory() as directory:
            path = Path(directory) / "media-tools.zip"
            with ZipFile(path, "w") as archive:
                archive.writestr("SOURCE-INPUTS.tsv", manifest)
                for name in recipe["HANDOFF"]:
                    if name == "scripts/build-store-ffmpeg.sh":
                        archive.writestr(name, "# substituted recipe\n")
                    else:
                        archive.write(repo / name, name)
            with ZipFile(path) as archive:
                self.assertIsNone(archive.testzip())
            with self.assertRaisesRegex(ValueError, "build-store-ffmpeg.sh differs from the release checkout"):
                recipe["verify"](path, manifest, [], [])


def pyinstaller_onefile(entries):
    """Build a minimal PyInstaller 2.1+ one-file executable holding the given files."""
    body, toc = b"", b""
    for name, (data, compress) in entries.items():
        stored = zlib.compress(data) if compress else data
        encoded = name.encode() + b"\0"
        size = 18 + len(encoded) + (-(18 + len(encoded)) % 16)
        toc += struct.pack("!IIIIBc", size, len(body), len(stored), len(data), compress, b"b")
        toc += encoded.ljust(size - 18, b"\0")
        body += stored
    length = len(body) + len(toc) + 88
    cookie = b"MEI\x0c\x0b\x0a\x0b\x0e" + struct.pack("!IIII", length, len(body), len(toc), 314)
    return b"MZ bootloader" + body + toc + cookie + b"python314.dll".ljust(64, b"\0")


class UniversalCrtInventoryTests(unittest.TestCase):
    def test_staging_requires_the_bundled_ucrt_to_match_the_inventory(self):
        repo = Path(__file__).resolve().parents[1]
        stage = runpy.run_path(str(repo / "packaging/windows/stage.py"))
        files = {"ucrtbase.dll": b"universal crt", "api-ms-win-crt-heap-l1-1-0.dll": b"forwarder",
                 "python314.dll": b"not part of the crt"}
        with TemporaryDirectory() as directory:
            packaging = Path(directory)
            shutil.copyfile(repo / "packaging/windows/AppxManifest.xml", packaging / "AppxManifest.xml")
            pins = packaging / "sources" / "1.0.0.0-x64"
            pins.mkdir(parents=True)
            inventory = pins / "yt-dlp-ucrt.tsv"
            rows = ["sha256\tbytes\tfilename"]
            for name in ("api-ms-win-crt-heap-l1-1-0.dll", "ucrtbase.dll"):
                rows.append(f"{hashlib.sha256(files[name]).hexdigest()}\t{len(files[name])}\t{name}")
            inventory.write_bytes(("\r\n".join(rows) + "\r\n").encode())
            executable = packaging / "yt-dlp.exe"
            executable.write_bytes(pyinstaller_onefile(
                {name: (data, name != "python314.dll") for name, data in files.items()}))
            stage["verify_ucrt"].__globals__["PACKAGING"] = packaging
            self.assertEqual(stage["bundled_files"](executable), files)
            stage["verify_ucrt"](executable)

            # A changed, added or missing runtime file stops the build.
            for changed in ({**files, "ucrtbase.dll": b"another crt"},
                            {**files, "api-ms-win-core-file-l1-1-0.dll": b"new forwarder"},
                            {name: data for name, data in files.items() if name != "ucrtbase.dll"}):
                executable.write_bytes(pyinstaller_onefile({name: (data, True) for name, data in changed.items()}))
                with self.assertRaisesRegex(ValueError, "Universal CRT files differ from yt-dlp-ucrt.tsv"):
                    stage["verify_ucrt"](executable)
            executable.write_bytes(b"MZ not an archive")
            with self.assertRaisesRegex(ValueError, "not a PyInstaller one-file executable"):
                stage["verify_ucrt"](executable)

    def test_pinned_yt_dlp_matches_the_inventory_when_cached(self):
        repo = Path(__file__).resolve().parents[1]
        stage = runpy.run_path(str(repo / "packaging/windows/stage.py"))
        pin = next(item for item in json.loads((repo / "packaging/windows/inputs.json").read_text())
                   if item["name"] == "yt-dlp.exe")
        cache = Path(os.environ.get("VIDEO_FETCH_INPUT_CACHE", Path(os.environ.get("LOCALAPPDATA", "")) / "VideoFetchBuild/inputs"))
        executable = cache / pin["sha256"] / "yt-dlp.exe"
        if not executable.is_file():
            self.skipTest(f"pinned yt-dlp.exe not cached at {executable}")
        stage["verify"](executable, pin["sha256"])
        stage["verify_ucrt"](executable)
