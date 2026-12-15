import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import posixpath
import re
import runpy
import shutil
import struct
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile
import zlib


REPO = Path(__file__).resolve().parents[1]


def release_name():
    from xml.etree import ElementTree
    identity = ElementTree.parse(REPO / "packaging/windows/AppxManifest.xml").find("{*}Identity")
    return identity.attrib["Version"], identity.attrib["ProcessorArchitecture"]


def relative_links(markdown):
    """Return the file part of each relative Markdown link target."""
    targets = re.findall(r"\]\(([^)\s]+)\)", markdown)
    return [target.partition("#")[0] for target in targets
            if not re.match(r"[a-z][a-z0-9+.-]*:", target, re.IGNORECASE) and not target.startswith("#")]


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
        release = "-".join(release_name())
        pins = Path("packaging/windows/sources") / release
        allowlist = pins / "media-build-files.txt"
        tools = pins / "build-tools.tsv"
        runtime = pins / "yt-dlp-microsoft-runtime.tsv"
        with TemporaryDirectory() as directory:
            root = Path(directory)
            for name in (script, "packaging/windows/AppxManifest.xml", allowlist, tools, runtime, *handoff):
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
            self.assertNotIn("Traceback", result.stderr)
            self.assertFalse(output.exists())
            (build / "ffprobe.exe").write_bytes(b"release ffprobe.exe")
            result = subprocess.run([*command, "--verify-only"], capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("media-tools-sources.zip is missing", result.stderr)
            self.assertNotIn("Traceback", result.stderr)
            # A damaged pin list names the file and line.
            pin_list = root / pins / "yt-dlp.tsv"
            good_pins = pin_list.read_bytes()
            row = f"{digest}\tfixture.src\thttps://example.invalid/fixture.src"
            for text, message in (("sha-256\tfilename\tsource\n", "yt-dlp.tsv: expected the tab-separated header"),
                                  (f"sha256\tfilename\tsource\n{digest}\n", "yt-dlp.tsv line 2: expected lowercase SHA-256"),
                                  (f"sha256\tfilename\tsource\n{row.replace(digest, digest.upper())}\n", "line 2: expected lowercase SHA-256"),
                                  (f"sha256\tfilename\tsource\n{row.replace('fixture.src', '../x.src', 1)}\n",
                                   "line 2: expected lowercase SHA-256, plain file name"),
                                  (f"sha256\tfilename\tsource\n{row.replace('fixture.src', 'SOURCE-INPUTS.tsv', 1)}\n",
                                   "line 2: expected lowercase SHA-256, plain file name"),
                                  (f"sha256\tfilename\tsource\n{row.replace('https:', 'http:')}\n", "HTTPS source"),
                                  *((f"sha256\tfilename\tsource\n{row.replace('fixture.src', name, 1)}\n",
                                     "line 2: expected lowercase SHA-256, plain file name")
                                    for name in ("source-inputs.tsv", "Docs", "observed", "fixture.src.")),
                                  (f"sha256\tfilename\tsource\n{row}\n\n{row.replace('fixture', 'FIXTURE', 1)}\n",
                                   "line 4: FIXTURE.src is listed twice")):
                pin_list.write_text(text)
                result = subprocess.run(stage_command, capture_output=True, text=True, env=env)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(message, result.stderr)
                self.assertNotIn("Traceback", result.stderr)
                # Both lists are checked before either archive is written.
                self.assertFalse(output.exists())
            pin_list.write_bytes(good_pins)

            subprocess.run(stage_command, check=True, capture_output=True, env=env)
            subprocess.run([*command, "--verify-only"], check=True, capture_output=True)
            media = output / f"Video-Fetch-{release}-media-tools-sources.zip"
            private_member = "observed/ffbuild/config.log"
            for path in output.glob("*.zip"):
                with ZipFile(path) as archive:
                    # Each ZIP carries the inventory, so the release lists it links to resolve at their
                    # checkout paths in both. Host build tools are listed for download, not shipped.
                    for record in (tools, runtime):
                        self.assertEqual(archive.read(record.as_posix()).decode().splitlines(),
                                         (repo / record).read_text().splitlines(), path.name)
                    self.assertFalse(any(name.endswith(".deb") for name in archive.namelist()))
            with ZipFile(media) as archive:
                self.assertIn("observed/config_components.h", archive.namelist())
                self.assertNotIn("observed/ffmpeg.exe", archive.namelist())
                self.assertIn("observed/ffmpeg_g.map", archive.namelist())
                self.assertIn("observed/ffbuild/bin2c_host.d", archive.namelist())
                self.assertNotIn(private_member, archive.namelist())
            for path in output.glob("*.zip"):
                with ZipFile(path) as archive:
                    for name in archive.namelist():
                        self.assertFalse(sentinel.encode() in archive.read(name), name)
                    # Every relative link in the archived inventory names another member.
                    inventory = archive.read("docs/windows-dependencies.md").decode()
                    for target in relative_links(inventory):
                        self.assertIn(posixpath.normpath(posixpath.join("docs", target)), archive.namelist(), target)

            with ZipFile(media, "a") as archive:
                archive.write(log, private_member)
            result = subprocess.run([*command, "--verify-only"], capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("Unexpected or missing archive members", result.stderr)
            self.assertNotIn("Traceback", result.stderr)
            media.write_bytes(b"not a zip")
            result = subprocess.run([*command, "--verify-only"], capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("File is not a zip file", result.stderr)
            self.assertNotIn("Traceback", result.stderr)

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
    for name, (data, compress, *kind) in entries.items():
        stored = zlib.compress(data) if compress else data
        encoded = name.encode() + b"\0"
        size = 18 + len(encoded) + (-(18 + len(encoded)) % 16)
        toc += struct.pack("!IIIIBc", size, len(body), len(stored), len(data), compress, (kind or [b"b"])[0])
        toc += encoded.ljust(size - 18, b"\0")
        body += stored
    length = len(body) + len(toc) + 88
    cookie = b"MEI\x0c\x0b\x0a\x0b\x0e" + struct.pack("!IIII", length, len(body), len(toc), 314)
    return b"MZ bootloader" + body + toc + cookie + b"python314.dll".ljust(64, b"\0")


class MicrosoftRuntimeInventoryTests(unittest.TestCase):
    def test_staging_requires_the_bundled_runtime_to_match_the_inventory(self):
        repo = Path(__file__).resolve().parents[1]
        stage = runpy.run_path(str(repo / "packaging/windows/stage.py"))
        check = stage["verify_microsoft_runtime"]
        files = {"ucrtbase.dll": b"universal crt", "api-ms-win-crt-heap-l1-1-0.dll": b"forwarder",
                 "VCRUNTIME140.dll": b"vc runtime", "python314.dll": b"not a microsoft runtime file"}
        listed = ("api-ms-win-crt-heap-l1-1-0.dll", "ucrtbase.dll", "VCRUNTIME140.dll")
        with TemporaryDirectory() as directory:
            packaging = Path(directory)
            shutil.copyfile(repo / "packaging/windows/AppxManifest.xml", packaging / "AppxManifest.xml")
            release = "-".join(release_name())
            pins = packaging / "sources" / release
            pins.mkdir(parents=True)
            inventory = pins / "yt-dlp-microsoft-runtime.tsv"
            rows = ["sha256\tbytes\tfilename"]
            for name in listed:
                rows.append(f"{hashlib.sha256(files[name]).hexdigest()}\t{len(files[name])}\t{name}")
            inventory.write_bytes(("\r\n".join(rows) + "\r\n").encode())
            executable = packaging / "yt-dlp.exe"
            executable.write_bytes(pyinstaller_onefile(
                {name: (data, name != "python314.dll") for name, data in files.items()}))
            check.__globals__["PACKAGING"] = packaging
            self.assertEqual(stage["bundled_files"](executable), files)
            check(executable)

            # A changed, added, nested or missing runtime file stops the build.
            for changed in ({**files, "ucrtbase.dll": b"another crt"},
                            {**files, "VCRUNTIME140.dll": b"another vc runtime"},
                            {**files, "VCRUNTIME140_1.dll": b"new vc runtime"},
                            {**files, "msvcp140.dll": b"c++ library"},
                            {**files, "api-ms-win-core-file-l1-1-0.dll": b"new forwarder"},
                            {**files, "curl_cffi.libs/api-ms-win-crt-private-l1-1-0.dll": b"nested forwarder"},
                            {**files, "sub\\UCRTBASE.dll": b"nested crt"},
                            {**files, "ucrtbased.dll": b"debug crt"},
                            {**files, "msvcr120.dll": b"older c runtime"},
                            {**files, "vcomp140.dll": b"openmp"},
                            {**files, "vccorlib140.dll": b"winrt library"},
                            {**files, "mfc140u.dll": b"mfc"},
                            {**files, "atl110.dll": b"atl"},
                            {**files, "vcamp140.dll": b"c++ amp"},
                            {**files, "libomp140.x86_64.dll": b"llvm openmp"},
                            {**files, "sub/ucrtbase.dll. ": b"trailing dot crt"},
                            {name: data for name, data in files.items() if name != "ucrtbase.dll"}):
                executable.write_bytes(pyinstaller_onefile({name: (data, True) for name, data in changed.items()}))
                with self.assertRaisesRegex(ValueError,
                                            "Microsoft runtime files differ from yt-dlp-microsoft-runtime.tsv"):
                    check(executable)
            # The error says which side each difference comes from.
            executable.write_bytes(pyinstaller_onefile(
                {name: (data, True) for name, data in {**files, "ucrtbase.dll": b"another crt",
                                                       "vcomp140.dll": b"openmp"}.items()}))
            with self.assertRaises(ValueError) as caught:
                check(executable)
            message = str(caught.exception)
            self.assertIn("unlisted ['vcomp140.dll'], missing []", message)
            self.assertIn(f"ucrtbase.dll is ('{hashlib.sha256(b'another crt').hexdigest()}', 11), listed as "
                          f"('{hashlib.sha256(files['ucrtbase.dll']).hexdigest()}', 13)", message)
            executable.write_bytes(b"MZ not an archive")
            with self.assertRaisesRegex(ValueError, "not a PyInstaller one-file executable"):
                check(executable)

            # A damaged list names the problem and its line instead of failing obscurely.
            executable.write_bytes(pyinstaller_onefile({name: (data, True) for name, data in files.items()}))
            for text, message in (("sha256,bytes,filename\r\n", "expected the tab-separated header"),
                                  ("", "expected the tab-separated header"),
                                  (rows[0] + "\r\n" + rows[1] + "\r\nshort\t1\tx.dll\r\n", "line 3: expected lowercase SHA-256"),
                                  (rows[0] + "\r\n" + rows[1].replace("\t", " ", 1) + "\r\n", "line 2: expected lowercase SHA-256"),
                                  (rows[0] + "\r\n" + rows[1].replace(f"\t{len(files[listed[0]])}\t", "\tmany\t")
                                   + "\r\n", "line 2: expected lowercase SHA-256"),
                                  (rows[0] + "\r\n" + rows[1].replace(rows[1][:64], rows[1][:64].upper())
                                   + "\r\n", "line 2: expected lowercase SHA-256"),
                                  (rows[0] + "\r\n" + rows[1].replace(f"\t{len(files[listed[0]])}\t", "\t²\t")
                                   + "\r\n", "line 2: expected lowercase SHA-256"),
                                  ("\r\n".join([*rows, rows[1]]) + "\r\n", "line 5: api-ms-win-crt-heap-l1-1-0.dll is listed twice")):
                inventory.write_bytes(text.encode())
                with self.assertRaisesRegex(ValueError, "yt-dlp-microsoft-runtime.tsv.*" + message):
                    check(executable)

            # A manifest version without release pins names the missing folder.
            inventory.unlink()
            with self.assertRaisesRegex(ValueError, f"yt-dlp-microsoft-runtime.tsv is missing; add the release pins for {release}"):
                check(executable)

            # A repeated archive entry could hide one copy, so it is refused.
            repeated = pyinstaller_onefile({"ucrtbase.dll": (b"listed", True), "ucrtbasX.dll": (b"hidden", True)})
            executable.write_bytes(repeated.replace(b"ucrtbasX.dll", b"ucrtbase.dll"))
            with self.assertRaisesRegex(ValueError, "malformed PyInstaller archive \\(ucrtbase.dll appears twice\\)"):
                stage["bundled_files"](executable)
            # Windows extracts these names to the same file as ucrtbase.dll.
            for alias in ("UCRTBASE.DLL", "ucrtbase.dll.", "ucrtbase.dll ", "Sub./ucrtbase.dll", "sub/UCRTBASE.dll"):
                first = "sub/ucrtbase.dll" if alias.lower().startswith("sub") else "ucrtbase.dll"
                executable.write_bytes(pyinstaller_onefile({first: (b"listed", True), alias: (b"hidden", True)}))
                with self.assertRaisesRegex(ValueError, "appears twice"):
                    stage["bundled_files"](executable)
            # Names Windows could resolve to another file are refused outright.
            for unsafe in ("ucrtbase.dll::$DATA", "UCRTBA~1.DLL", "sub//ucrtbase.dll", "./ucrtbase.dll",
                           "sub/../ucrtbase.dll", "sub\\. \\ucrtbase.dll", "ucrtbase.dll\0.txt",
                           "VCRUNTıME140.dll"):
                executable.write_bytes(pyinstaller_onefile({"ucrtbase.dll": (b"listed", True), unsafe: (b"hidden", True)}))
                with self.assertRaisesRegex(ValueError, "malformed PyInstaller archive \\(unsafe entry name"):
                    stage["bundled_files"](executable)

            # Damaged archives fail with a clear message instead of hanging or a low-level error.
            valid = pyinstaller_onefile({name: (data, True) for name, data in files.items()})
            toc = valid.index(b"ucrtbase.dll") - 18
            for damaged in (valid[:toc] + b"\0\0\0\0" + valid[toc + 4:],  # entry length 0
                            valid[:toc + 4] + b"\xff\xff\xff\xff" + valid[toc + 8:],  # data outside the archive
                            valid[:toc + 4] + b"\0\0\0\x01" + valid[toc + 8:],  # data that doesn't decompress
                            valid[valid.index(b"MEI\x0c"):]):  # archive truncated before its contents
                executable.write_bytes(damaged)
                with self.assertRaisesRegex(ValueError, "malformed PyInstaller archive"):
                    stage["bundled_files"](executable)

    def test_runtime_names_match_as_windows_extracts_them(self):
        repo = Path(__file__).resolve().parents[1]
        stage = runpy.run_path(str(repo / "packaging/windows/stage.py"))
        check = stage["verify_microsoft_runtime"]
        body = b"vc runtime"
        row = f"{hashlib.sha256(body).hexdigest()}\t{len(body)}\t"
        with TemporaryDirectory() as directory:
            packaging = Path(directory)
            shutil.copyfile(repo / "packaging/windows/AppxManifest.xml", packaging / "AppxManifest.xml")
            inventory = packaging / "sources" / "-".join(release_name()) / "yt-dlp-microsoft-runtime.tsv"
            inventory.parent.mkdir(parents=True)
            check.__globals__["PACKAGING"] = packaging
            executable = packaging / "yt-dlp.exe"
            executable.write_bytes(pyinstaller_onefile({"vcruntime140.dll": (body, True)}))
            inventory.write_bytes(f"sha256\tbytes\tfilename\r\n{row}VCRUNTIME140.dll\r\n\r\n".encode())
            check(executable)
            # Options, modules and scripts are never extracted, so their names are not file names.
            executable.write_bytes(pyinstaller_onefile({
                "vcruntime140.dll": (body, True), "W ignore::DeprecationWarning": (b"", False, b"o"),
                "pyi_rth~hook": (b"code", True, b"s"), "VCRUNTIME140.dll": (b"module", True, b"m")}))
            self.assertEqual(stage["bundled_files"](executable), {"vcruntime140.dll": body})
            check(executable)
            # A listed name the check can never select is reported on its line.
            for name in ("python314.dll", "sub\\vcruntime140_1.dll"):
                inventory.write_bytes(f"sha256\tbytes\tfilename\r\n{row}VCRUNTIME140.dll\r\n{row}{name}\r\n".encode())
                with self.assertRaisesRegex(ValueError, "line 3: .* is not a top-level Microsoft runtime DLL"):
                    check(executable)
            inventory.write_bytes(f"sha256\tbytes\tfilename\r\n{row}VCRUNTIME140.dll\r\n{row}vcruntime140.dll\r\n".encode())
            with self.assertRaisesRegex(ValueError, "line 3: vcruntime140.dll is listed twice"):
                check(executable)

    def test_pinned_yt_dlp_matches_the_inventory_when_cached(self):
        repo = Path(__file__).resolve().parents[1]
        stage = runpy.run_path(str(repo / "packaging/windows/stage.py"))
        pin = next(item for item in json.loads((repo / "packaging/windows/inputs.json").read_text())
                   if item["name"] == "yt-dlp.exe")
        cache = Path(os.environ.get("VIDEO_FETCH_INPUT_CACHE", Path(os.environ.get("LOCALAPPDATA", "")) / "VideoFetchBuild/inputs"))
        # The build caches inputs under their digest. Like the build, use an older flat cache entry
        # only when it holds the pinned file, since the cache can be shared across releases.
        executable = cache / pin["sha256"] / "yt-dlp.exe"
        if not executable.is_file():
            executable = cache / "yt-dlp.exe"
            if not executable.is_file() or hashlib.sha256(executable.read_bytes()).hexdigest() != pin["sha256"]:
                self.skipTest(f"pinned yt-dlp.exe not cached in {cache}; set VIDEO_FETCH_INPUT_CACHE")
        stage["verify"](executable, pin["sha256"])
        stage["verify_microsoft_runtime"](executable)

    def test_build_tool_list_matches_the_media_recipe(self):
        repo = Path(__file__).resolve().parents[1]
        recipe = (repo / "scripts/build-store-ffmpeg.sh").read_text()
        packages = recipe.split("<<'PACKAGES'\n", 1)[1].split("\nPACKAGES\n", 1)[0].splitlines()
        snapshot = "https://snapshot.ubuntu.com/ubuntu/20261205T000000Z/pool/"
        downloaded = {(digest, path.rsplit("/", 1)[-1], snapshot + path)
                      for digest, path in (line.split() for line in packages)}
        self.assertIn(snapshot, recipe)
        listed = (repo / "packaging/windows/sources" / "-".join(release_name()) / "build-tools.tsv").read_text().splitlines()
        self.assertEqual(listed[0], "sha256\tfilename\tsource")
        self.assertEqual({tuple(row.split("\t")) for row in listed[1:]}, downloaded)


class LogoAssetTests(unittest.TestCase):
    def test_manifest_logos_are_rendered_png_files_at_their_slot_sizes(self):
        from xml.etree import ElementTree
        manifest = ElementTree.parse(REPO / "packaging/windows/AppxManifest.xml").getroot()
        visual = manifest.find(".//{*}VisualElements")
        expected = {
            manifest.find("{*}Properties/{*}Logo").text: 50,
            visual.attrib["Square150x150Logo"]: 150,
            visual.attrib["Square44x44Logo"]: 44,
        }
        rendered = runpy.run_path(str(REPO / "scripts/render-logo.py"), run_name="render_logo")["OUTPUTS"]
        for logo, size in expected.items():
            path = REPO / "packaging/windows" / PurePosixPath(logo.replace("\\", "/"))
            data = path.read_bytes()
            self.assertEqual(data[:8], b"\x89PNG\r\n\x1a\n", logo)
            self.assertEqual(struct.unpack(">II", data[16:24]), (size, size), logo)
            chunks, offset = set(), 8
            while offset < len(data):
                length = struct.unpack(">I", data[offset:offset + 4])[0]
                chunks.add(data[offset + 4:offset + 8])
                offset += 12 + length
            self.assertEqual(chunks, {b"IHDR", b"IDAT", b"IEND"}, logo)
            self.assertIn((path.relative_to(REPO).as_posix(), size), rendered, logo)


class NoticesTests(unittest.TestCase):
    def test_notices_mirror_the_source_archive_paths_so_inventory_links_resolve(self):
        stage = runpy.run_path(str(REPO / "packaging/windows/stage.py"))
        stager = runpy.run_path(str(REPO / "scripts/stage-windows-sources.py"))
        version, architecture = release_name()
        pins = f"packaging/windows/sources/{version}-{architecture}"
        lists = [f"{pins}/build-tools.tsv", f"{pins}/yt-dlp-microsoft-runtime.tsv"]
        # The Notices folder and the source archives carry the same inventory files at the same paths.
        self.assertEqual(stage["NOTICE_FILES"], stager["HANDOFF"])
        inventory = (REPO / "docs/windows-dependencies.md").read_text(encoding="utf-8")
        links = relative_links(inventory)
        self.assertEqual({posixpath.normpath(posixpath.join("docs", target)) for target in links},
                         {*stager["HANDOFF"][1:], *lists})
        with TemporaryDirectory() as directory:
            notices = Path(directory) / "Notices"
            stage["stage_notices"](notices)
            staged = {path.relative_to(notices).as_posix() for path in notices.rglob("*") if path.is_file()}
            for name in (*stager["HANDOFF"], *lists):
                self.assertIn(name, staged)
                self.assertEqual((notices / name).read_bytes(), (REPO / name).read_bytes(), name)
            for name in ("SOURCE.txt", "Video-Fetch-LICENSE.txt", "README.txt", "MANIFEST.tsv"):
                self.assertIn(name, staged)
            self.assertEqual((notices / "SOURCE.txt").read_bytes(), (REPO / pins / "SOURCE.txt").read_bytes())
            # Nothing else is copied beside the extracted notice bundle.
            with ZipFile(REPO / "docs/windows-notices.zip") as bundle:
                extracted = {name for name in bundle.namelist() if not name.endswith("/")}
            self.assertEqual(staged - extracted, {"SOURCE.txt", "Video-Fetch-LICENSE.txt", *stager["HANDOFF"], *lists})
            # Each relative link resolves to a file inside Notices, as it does in the checkout.
            for root in (REPO, notices):
                document = root / "docs/windows-dependencies.md"
                for target in links:
                    resolved = (document.parent / target).resolve()
                    with self.subTest(root=root.name, link=target):
                        self.assertTrue(resolved.is_file())
                        self.assertTrue(resolved.is_relative_to(root.resolve()))
            # The paths the source directions name are in the folder they are read from.
            directions = (notices / "SOURCE.txt").read_text(encoding="ascii")
            for name in ("docs\\windows-dependencies.md", "MANIFEST.tsv", "texts\\", "Video-Fetch-LICENSE.txt"):
                with self.subTest(named=name):
                    self.assertIn(f" {name} ", directions)
                    self.assertTrue((notices / PurePosixPath(name.replace("\\", "/"))).exists())

    def test_source_directions_name_the_release_archives_support_route_and_rights(self):
        version, architecture = release_name()
        directions = (REPO / f"packaging/windows/sources/{version}-{architecture}/SOURCE.txt").read_bytes()
        # Plain ASCII reads the same in Notepad under any code page.
        text = directions.decode("ascii")
        script = (REPO / "scripts/stage-windows-sources.py").read_text(encoding="utf-8")
        self.assertIn('f"Video-Fetch-{release}-{group}-sources.zip"', script)
        for group in ("media-tools", "yt-dlp"):
            self.assertIn(f"Video-Fetch-{version}-{architecture}-{group}-sources.zip", text)
        self.assertIn(f"https://github.com/andremunay/video-fetch/releases/tag/v{version}", text)
        self.assertIn("https://github.com/andremunay/video-fetch/issues", text)
        self.assertIn(f"Video Fetch {version} for Windows {architecture}", text)
        for phrase in ("at no charge", "SHA-256", "GPL-3.0-or-later", "LGPL-2.1-or-later", "relinking",
                       "reverse engineering", "Microsoft Store, do not restrict these rights"):
            # Compare the wording regardless of line wrapping and line endings.
            self.assertIn(phrase, " ".join(text.split()))


class StoreLicenseTermsTests(unittest.TestCase):
    def test_pasted_terms_fit_partner_center_and_keep_the_component_rights(self):
        page = (REPO / "docs/store-license-terms.md").read_text(encoding="utf-8")
        terms, = re.findall(r"^## Terms to paste\n.*?^```text\n(.*?)^```$", page, re.MULTILINE | re.DOTALL)
        # Partner Center accepts up to 10,000 characters of plain text.
        self.assertLessEqual(len(terms), 10_000)
        flat = " ".join(terms.split())
        # The MIT License appears unchanged, apart from line wrapping.
        self.assertIn(" ".join((REPO / "LICENSE").read_text(encoding="utf-8").split()), flat)
        version, _ = release_name()
        for phrase in ("GNU General Public License, version 3 or later", "Nothing in these terms limits those rights",
                       "GNU Lesser General Public License, version 2.1 or later",
                       "relink ffmpeg.exe and ffprobe.exe with modified libraries",
                       "reverse engineer them to debug such modifications",
                       f"https://github.com/andremunay/video-fetch/releases/tag/v{version}",
                       "https://github.com/andremunay/video-fetch/issues",
                       "this section limits no right in any other component",
                       "apply instead of the Microsoft Store Standard Application License Terms"):
            self.assertIn(phrase, flat)
        # The Windows package no longer ships Tcl/Tk, so the terms must not list it.
        self.assertNotIn("Tcl/Tk", flat)
        # The maintainer notes record the pasted text's length without its final line break.
        self.assertIn(f"The text below is {len(terms.rstrip()):,} characters", page)
