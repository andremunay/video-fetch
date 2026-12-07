"""Stage or verify the versioned corresponding-source ZIPs from their release pins."""

import argparse
import hashlib
import re
import runpy
import subprocess
from pathlib import Path
from tempfile import NamedTemporaryFile
from xml.etree import ElementTree
from zipfile import BadZipFile, ZipFile
import zlib


REPO = Path(__file__).resolve().parents[1]
PACKAGING = REPO / "packaging/windows"
HANDOFF = ("docs/windows-dependencies.md", "docs/windows-notices.zip",
           "docs/ffmpeg-configuration.txt", "scripts/build-store-ffmpeg.sh")


def check(stream, expected, name):
    actual = hashlib.file_digest(stream, "sha256").hexdigest()
    if actual != expected:
        raise ValueError(f"{name}: expected SHA-256 {expected}, got {actual}")


def acquire(cache, row):
    path = cache / row["filename"]
    if path.is_file():
        with path.open("rb") as source:
            check(source, row["sha256"], path)
        return path
    cache.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=cache, delete=False) as partial:
        temporary = Path(partial.name)
    try:
        subprocess.run(["curl", "--fail", "--location", "--retry", "3", "--output",
                        str(temporary), row["source"]], check=True)
        with temporary.open("rb") as source:
            check(source, row["sha256"], path)
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)
    return path


def check_build_tree(build):
    """Accept build records only from the tree that produced the release's media tools."""
    for name, digest in runpy.run_path(str(PACKAGING / "stage.py"))["MEDIA"].items():
        path = build / name
        if not path.is_file():
            raise ValueError(f"{path} is missing; pass the configured ffmpeg-9.1 directory of the release build")
        with path.open("rb") as source:
            check(source, digest, path)


# Top-level names the stager itself writes in each archive.
RESERVED = {"source-inputs.tsv", "observed", *(name.split("/", 1)[0] for name in HANDOFF), "packaging"}


def read_pins(group, manifest):
    lines = manifest.splitlines()
    if not lines or lines[0] != "sha256\tfilename\tsource":
        raise ValueError(f"{group}.tsv: expected the tab-separated header sha256, filename, source")
    rows, names = [], set()
    for number, line in enumerate(lines[1:], start=2):
        if not line.strip():
            continue
        fields = line.split("\t")
        # Inputs sit at the top of the ZIP, beside the manifest and the release folders, so a name
        # must not become one of those when Windows ignores case.
        if (len(fields) != 3 or re.fullmatch("[0-9a-f]{64}", fields[0]) is None
                or re.fullmatch(r"[A-Za-z0-9_+-][A-Za-z0-9_.+-]*[A-Za-z0-9_+-]", fields[1]) is None
                or fields[1].lower() in RESERVED or not fields[2].startswith("https://")):
            raise ValueError(f"{group}.tsv line {number}: expected lowercase SHA-256, plain file name and HTTPS source")
        if fields[1].lower() in names:
            raise ValueError(f"{group}.tsv line {number}: {fields[1]} is listed twice")
        names.add(fields[1].lower())
        rows.append(dict(zip(("sha256", "filename", "source"), fields)))
    return rows


def verify(path, manifest, rows, observed, records=()):
    with ZipFile(path) as archive:
        expected = ["SOURCE-INPUTS.tsv", *(r["filename"] for r in rows), *HANDOFF, *records,
                    *("observed/" + name for name in observed)]
        if sorted(archive.namelist()) != sorted(expected):
            raise ValueError(f"Unexpected or missing archive members in {path}")
        if archive.read("SOURCE-INPUTS.tsv").decode().splitlines() != manifest.splitlines():
            raise ValueError(f"Source manifest differs from the release pins in {path}")
        for row in rows:
            with archive.open(row["filename"]) as source:
                check(source, row["sha256"], row["filename"])
        for name in (*HANDOFF, *records):
            actual = archive.read(name)
            reference = (REPO / name).read_bytes()
            # Git may check out the inventory, configuration and release lists with CRLF on Windows.
            if name.endswith((".md", ".txt", ".tsv")):
                actual = actual.replace(b"\r\n", b"\n")
                reference = reference.replace(b"\r\n", b"\n")
            if actual != reference:
                raise ValueError(f"{name} differs from the release checkout")
        # Generated headers, dependencies and maps can vary. Reading checks each ZIP CRC.
        for name in observed:
            archive.read("observed/" + name)
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path, help="directory for the two source archives")
    parser.add_argument("--cache", type=Path, help="input cache containing media-tools/ and yt-dlp/")
    parser.add_argument("--ffmpeg-build", type=Path, help="configured ffmpeg-9.1 directory from the pinned build")
    parser.add_argument("--verify-only", action="store_true", help="check existing ZIPs against the release pins")
    args = parser.parse_args()
    if not args.verify_only and (args.ffmpeg_build is None or args.cache is None):
        parser.error("staging requires --cache and --ffmpeg-build")
    identity = ElementTree.parse(PACKAGING / "AppxManifest.xml").find("{*}Identity")
    release = f"{identity.attrib['Version']}-{identity.attrib['ProcessorArchitecture']}"
    try:
        stage_or_verify(args, release, PACKAGING / "sources" / release)
    # Report damaged archives, failed downloads and missing files without a traceback.
    # Unsupported compression raises NotImplementedError and an encrypted member RuntimeError.
    except (ValueError, BadZipFile, zlib.error, EOFError, OSError, subprocess.CalledProcessError,
            NotImplementedError, RuntimeError) as error:
        parser.exit(1, f"{parser.prog}: error: {error}\n")


def stage_or_verify(args, release, pins):
    if not args.verify_only:
        check_build_tree(args.ffmpeg_build)
    # Both archives carry the inventory, so both carry the release lists it links to, at their
    # checkout paths. Host-only build tools are listed with their download URLs, not redistributed.
    records = [(pins / name).relative_to(REPO).as_posix()
               for name in ("build-tools.tsv", "yt-dlp-microsoft-runtime.tsv")]
    # Read both pin lists first so a damaged one stops the run before either archive is written.
    groups = {}
    for group in ("media-tools", "yt-dlp"):
        manifest = (pins / f"{group}.tsv").read_text(encoding="utf-8")
        groups[group] = manifest, read_pins(group, manifest)
    for group, (manifest, rows) in groups.items():
        media = group == "media-tools"
        observed = (pins / "media-build-files.txt").read_text().splitlines() if media else []
        path = args.output / f"Video-Fetch-{release}-{group}-sources.zip"
        if args.verify_only:
            if not path.is_file():
                raise ValueError(f"{path} is missing")
            digest = verify(path, manifest, rows, observed, records)
        else:
            args.output.mkdir(parents=True, exist_ok=True)
            with NamedTemporaryFile(dir=args.output, suffix=".part", delete=False) as partial:
                temporary = Path(partial.name)
            try:
                with ZipFile(temporary, "w") as archive:
                    archive.writestr("SOURCE-INPUTS.tsv", manifest)
                    for row in rows:
                        archive.write(acquire(args.cache / group, row), row["filename"])
                    for name in (*HANDOFF, *records):
                        archive.write(REPO / name, name)
                    for name in observed:
                        archive.write(args.ffmpeg_build / name, "observed/" + name)
                digest = verify(temporary, manifest, rows, observed, records)
                temporary.replace(path)
            finally:
                temporary.unlink(missing_ok=True)
        print(f"{path.name}: {len(rows)} pinned inputs verified, {len(observed)} build records, SHA-256 {digest}")


if __name__ == "__main__":
    main()
