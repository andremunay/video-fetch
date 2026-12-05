"""Identify individual public video pages and their published players."""

from dataclasses import dataclass
from html.parser import HTMLParser
import re
from urllib.parse import parse_qs, urlsplit


POST_PATHS = {
    "facebook.com": ("Facebook", r"/(?:reel/\d+|[\w.\-]+/videos/(?:[^/]+/)?\d+)"),
    "instagram.com": ("Instagram", r"/(?:p|reel|tv)/[A-Za-z0-9_-]+"),
    "x.com": ("X", r"/(?:\w+|i/web)/status/\d+(?:/video/[1-9]\d*)?"),
    "twitter.com": ("X", r"/(?:\w+|i/web)/status/\d+(?:/video/[1-9]\d*)?"),
    "tiktok.com": ("TikTok", r"/@[\w.-]+/video/\d+"),
    "reddit.com": ("Reddit", r"/(?:r/[\w]+/)?comments/[a-z0-9]+(?:/[\w%-]+)?"),
    "linkedin.com": ("LinkedIn", r"/posts/[\w%-]+-activity-\d+(?:-[\w-]+)?"),
    "bilibili.com": ("Bilibili", r"/video/(?:BV[A-Za-z0-9]+|av\d+)"),
    "dailymotion.com": ("Dailymotion", r"/video/[A-Za-z0-9]+(?:_[^/]+)?"),
    "vimeo.com": ("Vimeo", r"/(?:\d+(?:/[a-fA-F0-9]+)?|channels/[\w-]+/\d+|groups/[\w-]+/videos/\d+)"),
    "player.vimeo.com": ("Vimeo", r"/video/\d+"),
}

HOST_ALIASES = {
    "mobile.twitter.com": "twitter.com", "mobile.x.com": "x.com",
    "old.reddit.com": "reddit.com", "new.reddit.com": "reddit.com", "m.facebook.com": "facebook.com",
}


@dataclass(frozen=True)
class PostEntry:
    id: str
    index: int | None


POST_EXTRACTORS = {"X": "twitter", "Instagram": "instagram", "Facebook": "facebook,facebook:reel",
                   "Reddit": "reddit", "Bilibili": "bilibili,BiliBiliBangumi"}


def post_id(site, url):
    parts = urlsplit(url)
    path = parts.path.strip("/").split("/")
    if site == "X":
        return parts.path.rsplit("/status/", 1)[1].split("/")[0]
    if site == "Reddit":
        return path[3] if path[0] == "r" else path[1]
    if site == "Facebook" and path == ["watch"]:
        return parse_qs(parts.query)["v"][0]
    return path[-1]


def extractor_url(url):
    parts = urlsplit(url)
    host = HOST_ALIASES.get(parts.netloc.lower())
    return parts._replace(netloc=host).geturl() if host else url


def post_site(url):
    parts = urlsplit(extractor_url(url))
    host = parts.netloc.lower().removeprefix("www.")
    path = parts.path.rstrip("/")
    if host == "facebook.com" and path == "/watch":
        ids = parse_qs(parts.query, keep_blank_values=True).get("v", [])
        if len(ids) == 1 and re.fullmatch(r"[0-9]+", ids[0]):
            return "Facebook"
    if host in POST_PATHS:
        name, pattern = POST_PATHS[host]
        if re.fullmatch(pattern, path, re.ASCII):
            return name
    return None


def post_target(original, final):
    site = post_site(original)
    parts = urlsplit(extractor_url(final))
    host = parts.netloc.lower().removeprefix("www.")
    path = parts.path.rstrip("/")
    if site == "Facebook" and host == "facebook.com" and path in {"/login", "/login.php"}:
        return extractor_url(original)
    if site == "Instagram" and host == "instagram.com" and path == "/accounts/login":
        return extractor_url(original)
    if site == "X" and post_site(final) == site:
        attachment = re.search(r"/status/(\d+)/video/\d+/?$", urlsplit(original).path)
        if attachment and re.search(rf"/status/{attachment[1]}(?:/|$)", path):
            return extractor_url(original)
    if site == "Bilibili" and post_site(final) == site and post_id(site, original) == post_id(site, final):
        part = parse_qs(urlsplit(original).query).get("p", [])
        if len(part) == 1 and re.fullmatch("[1-9][0-9]*", part[0]):
            return extractor_url(original)
    return extractor_url(final)


def vimeo_video_id(url):
    parts = urlsplit(url)
    segments = parts.path.strip("/").split("/")
    return segments[0] if segments[0].isdigit() else segments[-1]


class PublishedPlayer(HTMLParser):
    """Read the player belonging to this post, ignoring embeds for other titles."""

    def __init__(self, site, video_id):
        super().__init__()
        self.site = site
        self.video_id = video_id
        self.url = None

    def handle_starttag(self, tag, attrs):
        if self.url:
            return
        fields = dict(attrs)
        if self.site == "Reddit" and tag == "shreddit-player" and fields.get("post-id") == "t3_" + self.video_id:
            value = fields.get("src") or ""
            parts = urlsplit(value)
            if (parts.scheme == "https" and parts.netloc == "v.redd.it"
                    and parts.path.lower().endswith(".m3u8")):
                self.url = value
        if self.site == "Vimeo" and tag == "meta" and fields.get("property") in {"og:video:url", "og:video:secure_url"}:
            value = fields.get("content") or ""
            parts = urlsplit(value)
            if (parts.scheme == "https" and parts.netloc == "player.vimeo.com"
                    and parts.path == "/video/" + self.video_id):
                self.url = value
