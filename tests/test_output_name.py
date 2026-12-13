from datetime import datetime
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import output_name
from output_name import (MAX_STEM_BYTES, MAX_STEM_CHARACTERS, claim_name, clean_file_name, fallback_name, file_title,
                         generic_label, generic_stem, url_stem)


STARTED = datetime(2026, 12, 13, 14, 5, 22)


class FileTitleOrderTests(unittest.TestCase):
    def test_each_source_is_used_only_when_every_earlier_one_is_missing(self):
        sources = {"extractor_title": "Extractor title", "chosen_label": "Chosen label", "page_title": "Page title",
                   "single_label": "Own label", "direct_file_name": "Disposition.mp4",
                   "direct_url": "https://example.com/files/From%20URL.mp4?token=1"}
        expected = ["Extractor title", "Chosen label", "Page title", "Own label", "Disposition", "From URL"]
        names = list(sources)
        for index, name in enumerate(names):
            with self.subTest(source=name):
                given = {key: sources[key] for key in names[index:]}
                self.assertEqual(file_title(started=STARTED, **given), expected[index])
        self.assertEqual(file_title(started=STARTED), "Video 2026-12-13 14-05-22")
        self.assertEqual(fallback_name(STARTED), "Video 2026-12-13 14-05-22")

    def test_generic_labels_and_file_stems_fall_through(self):
        self.assertEqual(file_title(started=STARTED, chosen_label="Media source", page_title="  ",
                                    single_label="Reddit video", direct_url="https://cdn.example/a/master.m3u8"),
                         "Video 2026-12-13 14-05-22")
        self.assertEqual(file_title(started=STARTED, single_label="YouTube watch page", page_title="Real page"),
                         "Real page")
        for url in ("https://example.com/video.mp4", "https://example.com/hls/index.m3u8", "https://example.com/",
                    "https://example.com/playlist.m3u8", "https://example.com/manifest", "https://example.com/stream.mp4",
                    "https://example.com/chunklist.m3u8", "https://example.com/media.mp4",
                    "https://example.com/prog_index.m3u8", "https://example.com/1234567.mp4",
                    "https://example.com/0f3a9c1e7b2d4a6f8e0c.mp4",
                    "https://example.com/3f2504e0-4f89-11d3-9a0c-0305e82c3301.mp4",
                    "https://example.com/aB3dE5fG7hJ9kL1mN2.mp4"):
            with self.subTest(url=url):
                self.assertEqual(file_title(started=STARTED, direct_url=url), "Video 2026-12-13 14-05-22")
        self.assertEqual(file_title(started=STARTED, direct_url="https://example.com/direct.mp4"), "direct")
        self.assertEqual(file_title(started=STARTED, direct_file_name="master.m3u8",
                                    direct_url="https://example.com/clips/Holiday_2024.mp4"), "Holiday_2024")
        self.assertEqual(file_title(started=STARTED, direct_file_name=r"..\..\evil/Trip.MP4"), "Trip")

    def test_the_extractor_title_is_used_even_if_it_looks_generic(self):
        self.assertEqual(file_title(started=STARTED, extractor_title="Video", page_title="Page"), "Video")

    def test_generic_detection(self):
        for label in ("", "video", "Media source", "Vimeo video", "X video", "youtube WATCH page", "Play"):
            self.assertTrue(generic_label(label), label)
        for label in ("Selected feature", "Big Buck Bunny - adaptive qualities", "A video"):
            self.assertFalse(generic_label(label), label)
        for stem in ("", "Index", "42", "deadbeefdeadbeef", "aB3dE5fG7hJ9kL1m"):
            self.assertTrue(generic_stem(stem), stem)
        for stem in ("direct", "deadbeef", "my_video_2024_final_cut", "Holiday-2024-Lisbon-Portugal"):
            self.assertFalse(generic_stem(stem), stem)
        self.assertEqual(url_stem("https://example.com/a/b%20c.tar.mp4?x=1#y"), "b c.tar")
        self.assertEqual(url_stem("https://example.com/a/no-extension"), "no-extension")


class CleanFileNameTests(unittest.TestCase):
    def test_characters_windows_or_macos_refuse_are_replaced(self):
        cases = {
            "AC/DC | Live\\Tour": "AC - DC - Live - Tour",
            "Title: The Sequel": "Title - The Sequel",
            "Ratio 16:9": "Ratio 16-9",
            "Ends with colon:": "Ends with colon",
            'He said "hi"': "He said 'hi'",
            "What? <b>Now</b>*": "What bNow - b",
            "Tabs\tand\nnew lines\r\nhere": "Tabs and new lines here",
            "Null\x00and\x07bell": "Nullandbell",
            "  spaced   out  ": "spaced out",
            "...dots...": "dots",
            "/ leading and trailing |": "leading and trailing",
            "\u202eRight-to-left override": "Right-to-left override",
            "e\u0301te\u0301": "\u00e9t\u00e9",
        }
        for title, expected in cases.items():
            with self.subTest(title=title):
                cleaned = clean_file_name(title)
                self.assertEqual(cleaned, expected)
                self.assertFalse(set(cleaned) & set('<>:"/\\|?*'))

    def test_reserved_windows_device_names_get_a_word_added(self):
        for title, expected in (("CON", "CON video"), ("nul", "nul video"), ("Com1", "Com1 video"),
                                ("LPT9 .backup", "LPT9 video.backup"), ("aux.tar", "aux video.tar"),
                                ("COM\u00b9", "COM\u00b9 video"), ("Console", "Console"), ("CON-air", "CON-air")):
            with self.subTest(title=title):
                self.assertEqual(clean_file_name(title), expected)

    def test_emoji_stay_whole_and_long_titles_are_capped(self):
        self.assertEqual(clean_file_name("Party \U0001f389\U0001f3ac time"), "Party \U0001f389\U0001f3ac time")
        family = "\U0001f468\u200d\U0001f469\u200d\U0001f467"
        for title in ("x" * 300, "\U0001f3ac" * 300, family * 100, "e\u0301" * 300, "Long title " * 30):
            with self.subTest(title=title[:12]):
                cleaned = clean_file_name(title)
                self.assertTrue(cleaned)
                self.assertLessEqual(len(cleaned), MAX_STEM_CHARACTERS)
                self.assertLessEqual(len(cleaned.encode("utf-8")), MAX_STEM_BYTES)
                self.assertEqual(cleaned, cleaned.strip(" ."))
        self.assertEqual(len(clean_file_name("x" * 300)), MAX_STEM_CHARACTERS)
        capped = clean_file_name(family * 100)
        self.assertEqual(capped, family * (len(capped) // len(family)))
        self.assertTrue(clean_file_name("a" * 119 + "x\u0301").endswith("a"))

    def test_blank_or_unusable_titles_use_the_fallback(self):
        for title in ("", "   ", "...", ". . .", "?*<>", "\x00\x01", "| / \\", None, 7):
            with self.subTest(title=title):
                self.assertEqual(clean_file_name(title), "")
                self.assertEqual(file_title(started=STARTED, extractor_title=title, page_title=title),
                                 "Video 2026-12-13 14-05-22")


class ClaimNameTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name)
        self.work = self.folder / ".video-fetch-test"
        self.work.mkdir()

    def video(self, data):
        path = self.work / "video.mp4"
        path.write_bytes(data)
        return path

    def test_a_clash_adds_a_number_and_never_replaces_a_file(self):
        first = claim_name(self.video(b"first"), self.folder, "Clip", ".mp4")
        second = claim_name(self.video(b"second"), self.folder, "Clip", ".mp4")
        (self.folder / "Clip (3).mp4").write_bytes(b"user's own file")
        fourth = claim_name(self.video(b"fourth"), self.folder, "Clip", ".mp4")
        self.assertEqual([first.name, second.name, fourth.name], ["Clip.mp4", "Clip (2).mp4", "Clip (4).mp4"])
        self.assertEqual([path.read_bytes() for path in (first, second, fourth)], [b"first", b"second", b"fourth"])
        self.assertEqual((self.folder / "Clip (3).mp4").read_bytes(), b"user's own file")
        self.assertEqual(list(self.work.iterdir()), [])

    def test_a_name_differing_only_in_letter_case_is_a_clash_where_the_volume_ignores_case(self):
        (self.folder / "clip.mp4").write_bytes(b"existing")
        if not (self.folder / "CLIP.MP4").exists():
            self.skipTest("This volume distinguishes letter case.")
        saved = claim_name(self.video(b"new"), self.folder, "Clip", ".mp4")
        self.assertEqual(saved.name, "Clip (2).mp4")
        self.assertEqual((self.folder / "clip.mp4").read_bytes(), b"existing")

    @unittest.skipIf(os.name == "nt", "POSIX hard links")
    def test_a_volume_without_hard_links_reserves_the_name_first(self):
        (self.folder / "Clip.mp4").write_bytes(b"existing")
        with patch.object(output_name.os, "link", side_effect=PermissionError("no links")):
            saved = claim_name(self.video(b"new"), self.folder, "Clip", ".mp4")
        self.assertEqual(saved.name, "Clip (2).mp4")
        self.assertEqual(saved.read_bytes(), b"new")
        self.assertEqual((self.folder / "Clip.mp4").read_bytes(), b"existing")


if __name__ == "__main__":
    unittest.main()
