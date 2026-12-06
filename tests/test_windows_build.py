import os
from pathlib import Path
import runpy
import subprocess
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


class SourceArchiveTests(unittest.TestCase):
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
