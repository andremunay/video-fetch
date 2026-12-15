"""Step 15 site routes: which pasted pages go to a site's own extractor, and which titles they offer."""

from contextlib import redirect_stdout
from email.message import Message
from io import StringIO
import json
from pathlib import Path
import re
import shutil
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from download_video import DownloadError, discover_post_entries, download
from saved_output import saved_files, saved_path
from site_pages import POST_EXTRACTORS, extractor_url, post_id, post_site, post_target, threads_page
import video_fetch
from video_fetch import Candidate


# (page a user would paste, site, the id that names its post)
ROUTED = [
    ("https://www.pinterest.com/pin/142567144448951872/", "Pinterest", "142567144448951872"),
    ("https://uk.pinterest.com/pin/142567144448951872/", "Pinterest", "142567144448951872"),
    ("https://pinterest.com/pin/kitchen-ideas--142567144448951872", "Pinterest", "142567144448951872"),
    ("https://t.me/telegram/340", "Telegram", "340"),
    ("https://t.me/TelegramTips/244?single", "Telegram", "244"),
    ("https://kick.com/kick/clips/clip_01KZ3F4V8R89TM23G2N0FYRN9V", "Kick", "clip_01KZ3F4V8R89TM23G2N0FYRN9V"),
    ("https://kick.com:443/kick/clips/clip_01KZ3F4V8R89TM23G2N0FYRN9V", "Kick", "clip_01KZ3F4V8R89TM23G2N0FYRN9V"),
    ("https://kick.com/destiny?clip=clip_01H9SKET879NE7N9RJRRDS98J3", "Kick", "clip_01H9SKET879NE7N9RJRRDS98J3"),
    ("https://kick.com/xqc/videos/8dd97a8d-e17f-48fb-8bc3-565f88dbc9ea", "Kick",
     "8dd97a8d-e17f-48fb-8bc3-565f88dbc9ea"),
    ("https://vkvideo.ru/video-22822305_456241864", "VK", "-22822305_456241864"),
    ("https://vk.com/video-22822305_456241864", "VK", "-22822305_456241864"),
    ("https://m.vk.com/video-22822305_456241864", "VK", "-22822305_456241864"),
    ("https://vk.com/clip-220754053_456242564", "VK", "-220754053_456242564"),
    ("https://vk.com/videos-77521?z=video-77521_162222515%2Fclub77521", "VK", "-77521_162222515"),
    ("https://vk.com/wall-23538238_35", "VK", "-23538238_35"),
    ("https://m.vk.ru/wall-22822305_15", "VK", "-22822305_15"),
    ("https://vk.com/bs.official?w=wall-23538238_35", "VK", "-23538238_35"),
    ("https://archive.org/details/Election_Ads", "Internet Archive", "Election_Ads"),
    ("https://www.archive.org/details/Election_Ads/Commercial-Nixon1960ElectionAd.mpg", "Internet Archive",
     "Election_Ads"),
    ("https://ok.ru/video/1346475657801", "OK.ru", "1346475657801"),
    ("https://www.ok.ru/video/1346475657801", "OK.ru", "1346475657801"),
    ("https://rutube.ru/video/12bf0cd07ebc998f4c47840d2c18c2c9/", "RUTUBE", "12bf0cd07ebc998f4c47840d2c18c2c9"),
    ("https://bsky.app/profile/wikipedia.org/post/3mu5g557znk2s", "Bluesky", "3mu5g557znk2s"),
    ("https://www.nicovideo.jp/watch/sm9", "Niconico", "sm9"),
    ("https://www.threads.com/@wikipedia/post/DclaKNLlGqi", "Threads", "DclaKNLlGqi"),
    ("https://www.threads.net/@wikipedia/post/DclaKNLlGqi/", "Threads", "DclaKNLlGqi"),
    ("https://www.threads.com/@wikipedia/post/DctZ8NJD63x?xmt=AQF0", "Threads", "DctZ8NJD63x"),
]
# Live streams, channels, profiles, playlists, searches, stories and lookalike hosts stay with the general flow.
UNROUTED = [
    "https://www.pinterest.com/nasa/", "https://www.pinterest.com/search/pins/?q=nasa",
    "https://pinterest.com.example/pin/142567144448951872/", "https://pin.it/4ux4a5Q",
    "https://t.me/telegram", "https://t.me/s/telegram/340", "https://t.me/c/1234567890/5",
    "https://telegram.me/telegram/340",
    "https://kick.com/xqc", "https://kick.com/xqc/clips", "https://kick.com/xqc/videos",
    "https://kick.com/xqc?clip=other",
    "https://vk.com/video", "https://vk.com/club22822305", "https://vk.com/video/@vk",
    "https://vkvideo.ru/@vk", "https://vk.cc/abc", "https://m.vkvideo.ru/video-22822305_456241864",
    "https://www.snapchat.com/spotlight/W7_EDlXWTBiXAEEniNoMPwAAYeG9xcGd0ZWd3AZ14BVv0AZ14BQkrAAAAAQ",
    "https://www.snapchat.com/@nasa", "https://www.snapchat.com/add/nasa",
    "https://archive.org/details/@nasa", "https://archive.org/search?query=films", "https://archive.org/",
    "https://ok.ru/live/123", "https://ok.ru/video/c123", "https://m.ok.ru/video/1346475657801",
    "https://ok.ru/group/123",
    "https://rutube.ru/live/video/c58f502c7bb34a8fcdd976b221fca292/", "https://rutube.ru/channel/23704195/",
    "https://rutube.ru/plst/123/",
    "https://bsky.app/profile/wikipedia.org", "https://bsky.app/search?q=video",
    "https://live.nicovideo.jp/watch/lv123", "https://www.nicovideo.jp/user/123", "https://www.nicovideo.jp/tag/a",
    "https://www.threads.com/@wikipedia", "https://www.threads.com/share/Dl0ZVu2wP/",
    "https://www.threads.com/search?q=video", "https://www.instagram.com.threads.com/@a/post/b",
]


class RouteTests(unittest.TestCase):
    def test_a1_post_pages_route_to_their_site_and_post(self):
        for url, site, ident in ROUTED:
            with self.subTest(url=url):
                self.assertEqual(post_site(url), site)
                self.assertEqual(post_id(site, extractor_url(url)), ident)

    def test_a1_live_channel_profile_playlist_and_search_pages_are_not_routed(self):
        for url in UNROUTED:
            with self.subTest(url=url):
                self.assertIsNone(post_site(url))

    def test_aliases_follow_observed_redirects_and_drop_default_ports(self):
        self.assertEqual(extractor_url("https://m.vk.ru/wall-22822305_15"), "https://m.vk.com/wall-22822305_15")
        self.assertEqual(extractor_url("https://kick.com:443/kick/clips/clip_1"), "https://kick.com/kick/clips/clip_1")
        self.assertEqual(extractor_url("https://kick.com:8443/kick/clips/clip_1"),
                         "https://kick.com:8443/kick/clips/clip_1")
        self.assertIsNone(post_site("https://kick.com:8443/kick/clips/clip_1"))

    def test_selection_survives_short_links_and_share_redirects(self):
        # pin.it, vk.cc and Threads /share/ links are routed by the page they redirect to.
        sent = "https://www.pinterest.com/pin/142567144448951872/sent/?invite_code=a"
        target = post_target("https://pin.it/x", sent)
        self.assertEqual((target, post_site(target), post_id("Pinterest", target)),
                         (sent, "Pinterest", "142567144448951872"))
        target = post_target("https://pin.it/x", "https://pinterest.com/pin/kitchen-ideas--142567144448951872/sent/")
        self.assertEqual((post_site(target), post_id("Pinterest", target)), ("Pinterest", "142567144448951872"))
        self.assertIsNone(post_site("https://www.pinterest.com/pin/142567144448951872/sent/other"))
        final = "https://www.pinterest.com/pin/142567144448951872/"
        self.assertEqual(post_site(post_target("https://pin.it/4ux4a5Q", final)), "Pinterest")
        final = "https://vkvideo.ru/video-22822305_456241864"
        self.assertEqual(post_site(post_target("https://vk.cc/abc", final)), "VK")
        final = "https://www.threads.com/@wikipedia/post/DctZ8NJD63x?xmt=AQF0abc"
        target = post_target("https://www.threads.com/share/Dl0ZVu2wP/", final)
        self.assertEqual((target, post_site(target), post_id("Threads", target)), (final, "Threads", "DctZ8NJD63x"))
        # One video of a multi-video Telegram post stays selected; another post does not inherit it.
        self.assertEqual(post_target("https://t.me/TelegramTips/244?single", "https://t.me/TelegramTips/244"),
                         "https://t.me/TelegramTips/244?single")
        self.assertEqual(post_target("https://t.me/TelegramTips/244?single", "https://t.me/TelegramTips/245"),
                         "https://t.me/TelegramTips/245")
        self.assertEqual(post_target("https://m.vk.ru/wall-22822305_15", "https://m.vk.ru/wall-22822305_15"),
                         "https://m.vk.com/wall-22822305_15")

    def test_only_threads_pages_get_the_html_accept_header(self):
        for url in ("https://www.threads.com/@a/post/b", "https://threads.net/@a/post/b",
                    "https://www.threads.com/share/Dl0ZVu2wP/"):
            self.assertTrue(threads_page(url), url)
        for url in ("https://www.instagram.com/p/b/", "https://threads.com.example/@a/post/b", "https://bsky.app/"):
            self.assertFalse(threads_page(url), url)

    @unittest.skipUnless(shutil.which("yt-dlp"), "Requires yt-dlp")
    def test_post_extractors_are_names_yt_dlp_knows(self):
        listing = subprocess.run(["yt-dlp", "--ignore-config", "--encoding", "utf-8", "--list-extractors"],
                                 capture_output=True, check=True).stdout
        # --use-extractors matches names regardless of case.
        names = set(listing.decode("utf-8", "replace").casefold().split())
        for site, extractors in POST_EXTRACTORS.items():
            for name in extractors.split(","):
                self.assertIn(name.casefold(), names, site)


# discover_post_entries' yt-dlp rows for https://t.me/TelegramTips/244 and
# https://archive.org/details/Election_Ads (December 14, 2026, yt-dlp 2026.11.23), titles shortened.
TELEGRAM_ROWS = [
    {"id": "244", "title": "Move Chats From Other Apps  You can bring your chat history", "playlist_index": 1,
     "playlist_webpage_url": "https://t.me/TelegramTips/244"},
    {"id": "245", "title": "Move Chats From Other Apps  You can bring your chat history", "playlist_index": 2,
     "playlist_webpage_url": "https://t.me/TelegramTips/244"},
]
ARCHIVE_ROWS = [
    {"id": "Election_Ads/Commercial-JFK1960ElectionAdCampaignJingle.mpg",
     "title": "Commercial-JFK1960ElectionAdCampaignJingle.mpg", "playlist_index": 1,
     "playlist_webpage_url": "https://archive.org/details/Election_Ads"},
    {"id": "Election_Ads/Commercial-JFK1960ElectionAdTheGreatIssue.avi",
     "title": "Commercial-JFK1960ElectionAdTheGreatIssue.avi", "playlist_index": 4,
     "playlist_webpage_url": "https://archive.org/details/Election_Ads"},
]


def recorded(rows):
    def run(args, **kwargs):
        path = Path(args[args.index("--print-to-file") + 2])
        path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
        return 0
    return run


class EntryTests(unittest.TestCase):
    def entries(self, site, url, rows):
        with patch("download_video.package_runtime.tool", return_value="yt-dlp"), \
                patch("download_video.run_downloader", side_effect=recorded(rows)) as downloader:
            titles = discover_post_entries(Candidate(url, "Site video", f"{site} post"), site)
        args = downloader.call_args.args[0]
        return titles, args

    def test_a3_a_multi_video_telegram_post_offers_a_title_choice(self):
        titles, args = self.entries("Telegram", "https://t.me/TelegramTips/244", TELEGRAM_ROWS)
        self.assertEqual(args[args.index("--use-extractors") + 1], "telegram:embed")
        self.assertIn("--yes-playlist", args)
        self.assertEqual([(t.label, t.post_entry.id, t.post_entry.index) for t in titles], [
            ("Video 1 — Move Chats From Other Apps You can bring your chat history", "244", 1),
            ("Video 2 — Move Chats From Other Apps You can bring your chat history", "245", 2)])

    def test_a3_internet_archive_lists_one_title_per_film_and_filters_by_the_escaped_file_id(self):
        url = "https://archive.org/details/Election_Ads"
        titles, args = self.entries("Internet Archive", url, ARCHIVE_ROWS)
        self.assertEqual(args[args.index("--use-extractors") + 1], "archive.org")
        self.assertEqual([t.label for t in titles], ["Video 1 — Commercial-JFK1960ElectionAdCampaignJingle.mpg",
                                                     "Video 4 — Commercial-JFK1960ElectionAdTheGreatIssue.avi"])
        with TemporaryDirectory() as folder, \
                patch("download_video.package_runtime.tool", side_effect=lambda name: name), \
                patch("download_video.run_downloader", return_value=1) as downloader:
            with self.assertRaisesRegex(DownloadError, "yt-dlp exited"):
                download(titles[1], Path(folder))
        args = downloader.call_args.args[0]
        self.assertEqual(args[args.index("--playlist-items") + 1], "4")
        selector = args[args.index("--match-filter") + 1]
        pattern = re.search(r"id~='(.*)'$", selector)[1]
        self.assertEqual(pattern, "^Election_Ads/Commercial\\-JFK1960ElectionAdTheGreatIssue\\.avi$")
        self.assertTrue(re.fullmatch(pattern, titles[1].post_entry.id))
        self.assertFalse(re.fullmatch(pattern, "Election_Ads/Commercial-JFK1960ElectionAdTheGreatIssueXavi"))

    def test_a_single_video_internet_archive_item_is_named_by_its_bare_identifier(self):
        # yt-dlp's row for https://archive.org/details/gov.archives.arc.12171, which holds one film.
        url = "https://archive.org/details/gov.archives.arc.12171"
        titles, _ = self.entries("Internet Archive", url, [{"id": "gov.archives.arc.12171", "title": "Film"}])
        self.assertEqual([(t.label, t.post_entry.id, t.post_entry.index) for t in titles],
                         [("Film", "gov.archives.arc.12171", None)])
        with TemporaryDirectory() as folder, \
                patch("download_video.package_runtime.tool", side_effect=lambda name: name), \
                patch("download_video.run_downloader", return_value=1) as downloader:
            with self.assertRaisesRegex(DownloadError, "yt-dlp exited"):
                download(titles[0], Path(folder))
        args = downloader.call_args.args[0]
        self.assertNotIn("--playlist-items", args)
        selector = args[args.index("--match-filter") + 1]
        self.assertTrue(selector.endswith(" & !playlist_index & id~='^gov\\.archives\\.arc\\.12171$'"), selector)

    def test_identifiers_outside_each_sites_form_are_refused(self):
        for site, ident in (("Telegram", "Election_Ads/clip.mpg"), ("Internet Archive", "item/\nclip"),
                            ("Internet Archive", "/clip.mpg"), ("Internet Archive", ".item"),
                            ("Telegram", "gov.archives.arc.12171"), ("VK", "-1_2' & id~='.*")):
            with self.subTest(site=site, ident=ident), self.assertRaisesRegex(DownloadError, "invalid video"):
                self.entries(site, "https://archive.org/details/a", [{"id": ident, "title": "x"}])

    def test_a_vk_wall_post_title_downloads_the_chosen_video_by_its_own_page(self):
        url = "https://vk.com/wall-23538238_35"
        rows = [{"id": "-23538238_456239018", "title": "Clip", "playlist_index": 1, "playlist_webpage_url": url},
                {"id": "-23538238_456239019", "title": "Clip", "playlist_index": 2, "playlist_webpage_url": url}]
        titles, args = self.entries("VK", url, rows)
        self.assertEqual(args[args.index("--use-extractors") + 1], "vk,vk:wallpost")
        self.assertEqual([(t.label, t.url, t.post_entry.index) for t in titles], [
            ("Video 1 — Clip", "https://vk.com/video-23538238_456239018", None),
            ("Video 2 — Clip", "https://vk.com/video-23538238_456239019", None)])
        self.assertEqual(post_site(titles[0].url), "VK")


class ProgramTests(unittest.TestCase):
    """Paste each new site's sample into the CLI, with only the page and the downloader replaced."""

    def setUp(self):
        downloads = TemporaryDirectory()
        self.addCleanup(downloads.cleanup)
        self.downloads = Path(downloads.name)

    def run_program(self, url, title, extension=".mp4"):
        def downloaded(candidate, folder):
            video = Path(folder) / f"video{extension}"
            video.write_bytes(b"video")
            return "test", video, title

        page = video_fetch.FetchedPage(url, Message(), b"<!doctype html><video src='/promo.mp4'></video>")
        capture = StringIO()
        with (patch("builtins.input", side_effect=(url, "1")),
              patch.object(video_fetch, "downloads_folder", return_value=self.downloads),
              patch.object(video_fetch, "fetch_with_deadline", return_value=page),
              patch("download_video.discover_post_entries", side_effect=lambda candidate, site: [candidate]),
              patch("download_video.download", side_effect=downloaded) as download,
              redirect_stdout(capture)):
            status = video_fetch.main()
        return status, capture.getvalue(), download

    def test_a4_each_routed_site_hands_its_post_to_the_site_extractor(self):
        for url, site, _ in ROUTED:
            if site == "Threads":
                continue
            with self.subTest(url=url):
                status, output, download = self.run_program(url, "Sample")
                self.assertEqual(status, 0, output)
                self.assertIn(f"Looking up the video identified by this {site} page.", output)
                candidate = download.call_args.args[0]
                self.assertEqual((candidate.kind, candidate.url), ("Site video", extractor_url(url)))

    def test_a_file_name_title_is_not_given_its_extension_twice(self):
        url = "https://archive.org/details/Election_Ads/Commercial-Nixon1960ElectionAd.mpg"
        status, output, _ = self.run_program(url, "Commercial-Nixon1960ElectionAd.mpg", ".mpg")
        self.assertEqual(status, 0, output)
        self.assertEqual(saved_path(output).name, "Commercial-Nixon1960ElectionAd.mpg")
        self.assertEqual(saved_files(self.downloads), ["Commercial-Nixon1960ElectionAd.mpg"])


if __name__ == "__main__":
    unittest.main()
