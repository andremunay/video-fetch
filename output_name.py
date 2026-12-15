"""Name a finished video after its title, safely on Windows and macOS, without replacing a file.

These helpers only compute names and claim one in the destination folder. The
run decides which title texts it has; file_title picks the first usable one.
"""

import ctypes
from datetime import datetime
import errno
from functools import cache
import os
from pathlib import Path
import re
import sys
import unicodedata
from urllib.parse import unquote, urlsplit


# Room for " (NNNN)" and the extension within the 255-unit file name limit of
# NTFS (UTF-16) and APFS (UTF-8 bytes).
MAX_STEM_CHARACTERS = 120
MAX_STEM_BYTES = 200
MAX_CLAIMS = 10_000
# Windows refuses these device names as a file name's first part, whatever follows.
RESERVED_NAMES = {"CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$",
                  *(f"{device}{number}" for device in ("COM", "LPT") for number in (*"123456789", "\u00b9", "\u00b2", "\u00b3"))}
# File stems that name a container or a playlist, not the video.
GENERIC_STEMS = {"video", "index", "master", "playlist", "manifest", "stream", "chunklist", "media", "prog_index"}
# Labels Video Fetch or a player gives a source when the page names no title.
GENERIC_LABELS = GENERIC_STEMS | {"media source", "youtube watch page", "untitled", "play", "watch", "download",
                                  "video file", "video player", "player"}
SITE_LABEL = re.compile(r"(?:reddit|vimeo|youtube|facebook|instagram|x|tiktok|linkedin|bilibili|dailymotion|pinterest"
                        r"|telegram|kick|threads|vk|internet archive|ok\.ru|rutube|bluesky|niconico) video")
# Separators and characters that Windows or macOS refuse, or that Finder shows as "/".
SEPARATORS = re.compile(r"\s*[/\\|]+\s*")
COLON = re.compile(r"\s*:+(?:\s+|$)")
JOINERS = {"\u200c", "\u200d"}  # Zero-width non-joiner and joiner.


def fallback_name(started: datetime) -> str:
    return f"Video {started:%Y-%m-%d %H-%M-%S}"


def _extends_previous(character):
    # Combining marks, variation selectors and emoji skin tones belong to the
    # character before them, so a cut never separates them from it.
    return (unicodedata.category(character) in {"Mn", "Mc", "Me"} or "\U0001f3fb" <= character <= "\U0001f3ff"
            or "\U000e0020" <= character <= "\U000e007f")


def _cap(text):
    cut = min(len(text), MAX_STEM_CHARACTERS)
    while cut and (len(text[:cut].encode("utf-8", "surrogatepass")) > MAX_STEM_BYTES
                   or (cut < len(text) and (_extends_previous(text[cut]) or text[cut - 1] in JOINERS))):
        cut -= 1
    return text[:cut]


def _trim(text):
    # Spaces and dots at either end are dropped or refused on Windows. A
    # separator left at an end by the replacements above means nothing.
    previous = None
    while text != previous:
        previous = text
        text = re.sub(r"^-\s+|\s+-$|^-$", "", text.strip(" ."))
    return text


def clean_file_name(text) -> str:
    """Return text as a file name stem valid on Windows and macOS, or "" if nothing usable remains."""
    if not isinstance(text, str):
        return ""
    text = unicodedata.normalize("NFC", text)
    # Drop control characters, unpaired surrogates and invisible formatting
    # such as direction overrides. Joiners stay for emoji sequences.
    text = "".join(character if unicodedata.category(character) not in {"Cc", "Cs", "Cf"} or character in JOINERS
                   else " " if character in "\t\n\r\x0b\x0c\x85" else ""
                   for character in text)
    text = SEPARATORS.sub(" - ", text)
    text = COLON.sub(" - ", text).replace(":", "-")
    text = text.replace('"', "'")
    text = re.sub(r"[<>?*]", "", text)
    text = _trim(" ".join(text.split()))
    text = _trim(_cap(text))
    if not text:
        return ""
    device, dot, rest = text.partition(".")
    if device.rstrip(" ").upper() in RESERVED_NAMES:
        text = _cap(f"{device.rstrip(' ')} video{dot}{rest}")
    return text


def generic_label(text) -> bool:
    """Return whether a label only says that a video exists."""
    words = " ".join(str(text or "").split()).casefold()
    return not words or words in GENERIC_LABELS or bool(SITE_LABEL.fullmatch(words))


def generic_stem(stem) -> bool:
    """Return whether a file stem from a URL or a download names a playlist or an identifier, not a title."""
    stem = (stem or "").strip()
    folded = stem.casefold()
    if not stem or folded in GENERIC_STEMS or stem.isdecimal():
        return True
    if len(stem) >= 16:
        if re.fullmatch(r"[0-9a-fA-F-]+", stem):
            return True  # A hash or a UUID.
        if re.fullmatch(r"[A-Za-z0-9]+", stem) and re.search(r"[0-9]", stem) and re.search(r"[A-Za-z]", stem):
            return True  # A random token such as a signed name.
    return False


def file_stem(name) -> str:
    """Return the last path component of a file name or URL path, without its extension."""
    base = re.split(r"[/\\]", name or "")[-1]
    stem, dot, extension = base.rpartition(".")
    return stem if dot and stem and re.fullmatch(r"[A-Za-z0-9]{1,8}", extension) else base


def url_stem(url) -> str:
    try:
        return file_stem(unquote(urlsplit(url or "").path))
    except ValueError:
        return ""


def file_title(*, started, extractor_title="", chosen_label="", page_title="", single_label="",
               direct_file_name="", direct_url="") -> str:
    """Return the cleaned stem for a finished video from the first usable title, in this order:

    the site extractor's title; the title the user chose among several; the
    page's title; the single title's own label; a direct file's
    Content-Disposition name, then its URL's file name; and finally the date.
    """
    if stem := clean_file_name(extractor_title):
        return stem
    for label in (chosen_label, page_title, single_label):
        if not generic_label(label) and (stem := clean_file_name(label)):
            return stem
    for name in (file_stem(direct_file_name), url_stem(direct_url)):
        if not generic_stem(name) and not generic_label(name) and (stem := clean_file_name(name)):
            return stem
    return fallback_name(started)


WINDOWS = os.name == "nt"
MACOS = sys.platform == "darwin"
RENAME_EXCL = 0x00000004  # <sys/stdio.h>: fail with EEXIST instead of replacing the destination.
# Errors with which renamex_np says this volume cannot rename exclusively.
RENAME_UNSUPPORTED = {errno.ENOTSUP, getattr(errno, "EOPNOTSUPP", errno.ENOTSUP), errno.EINVAL, errno.ENOSYS}


@cache
def _renamex_np():
    """Return macOS libc's renamex_np, or None where it is unavailable."""
    if not MACOS:
        return None
    try:
        function = ctypes.CDLL(None, use_errno=True).renamex_np
    except (OSError, AttributeError):
        return None
    function.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_uint]
    function.restype = ctypes.c_int
    return function


def _rename_exclusive(source, target) -> bool:
    """Rename source to target in one step unless target exists. Return False if the volume cannot."""
    rename = _renamex_np()
    if rename is None:
        return False
    if rename(os.fsencode(source), os.fsencode(target), RENAME_EXCL) == 0:
        return True
    error = ctypes.get_errno()
    if error == errno.EEXIST:
        raise FileExistsError(error, os.strerror(error), str(target))
    if error in RENAME_UNSUPPORTED:
        return False
    raise OSError(error, os.strerror(error), str(source), None, str(target))


def _claim(source, target):
    """Move source to target. Raise FileExistsError instead of replacing a file.

    The final name never appears before the whole video is there, so a run
    stopped at any moment leaves no empty or partial file under it.
    """
    if WINDOWS:
        os.rename(source, target)  # Fails if target exists, in any letter case.
        return
    # macOS renames without replacing in one step, on volumes with or without
    # hard links, such as exFAT.
    if _rename_exclusive(source, target):
        return
    # Elsewhere a hard link claims the name only if it is free. A volume with
    # neither fails here rather than risk replacing a file.
    os.link(source, target)
    Path(source).unlink()


def claim_name(source, folder, stem, extension) -> Path:
    """Move source into folder as stem + extension, adding " (2)", " (3)"... instead of replacing a file."""
    source, folder = Path(source), Path(folder)
    for number in range(1, MAX_CLAIMS + 1):
        suffix = "" if number == 1 else f" ({number})"
        target = folder / f"{stem}{suffix}{extension}"
        try:
            _claim(source, target)
        except FileExistsError:
            continue
        return target
    raise FileExistsError(f"Too many files named {stem}{extension} in {folder}.")
