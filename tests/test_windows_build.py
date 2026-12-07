import hashlib
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile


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
        with TemporaryDirectory() as directory:
            root = Path(directory)
            for name in (script, "packaging/windows/AppxManifest.xml", allowlist, *handoff):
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
            sentinel = "harmless-build-env-fixture"
            env = {**os.environ, "VIDEO_FETCH_TEST_SENTINEL": sentinel}
            log = build / "ffbuild/config.log"
            log.write_text(f"VIDEO_FETCH_TEST_SENTINEL={sentinel}\n")

            output = root / "sources"
            command = [sys.executable, str(root / script), "--output", str(output)]
            subprocess.run([*command, "--cache", str(root / "cache"), "--ffmpeg-build", str(build)],
                           check=True, capture_output=True, env=env)
            subprocess.run([*command, "--verify-only"], check=True, capture_output=True)
            media = output / f"Video-Fetch-{release}-media-tools-sources.zip"
            private_member = "observed/ffbuild/config.log"
            with ZipFile(media) as archive:
                self.assertIn("observed/config_components.h", archive.namelist())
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
