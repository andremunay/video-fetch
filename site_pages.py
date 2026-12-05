"""Identify individual public video pages and their published players."""

from html.parser import HTMLParser
import re
from urllib.parse import parse_qs, urlsplit


POST_PATHS = {
    "facebook.com": ("Facebook", r"/(?:reel/\d+|[\w.\-]+/videos/(?:[^/]+/)?\d+)"),
    "instagram.com": ("Instagram", r"/(?:p|reel|tv)/[A-Za-z0-9_-]+"),
    "x.com": ("X", r"/(?:\w+|i/web)/status/\d+"),
    "twitter.com": ("X", r"/(?:\w+|i/web)/status/\d+"),
    "tiktok.com": ("TikTok", r"/@[\w.-]+/video/\d+"),
    "reddit.com": ("Reddit", r"/(?:r/[\w]+/)?comments/[a-z0-9]+(?:/[\w%-]+)?"),
    "linkedin.com": ("LinkedIn", r"/posts/[\w%-]+-activity-\d+(?:-[\w-]+)?"),
    "bilibili.com": ("Bilibili", r"/video/(?:BV[A-Za-z0-9]+|av\d+)"),
    "dailymotion.com": ("Dailymotion", r"/video/[A-Za-z0-9]+(?:_[^/]+)?"),
    "vimeo.com": ("Vimeo", r"/\d+(?:/[a-fA-F0-9]+)?"),
    "player.vimeo.com": ("Vimeo", r"/video/\d+"),
}


def post_site(url):
    parts = urlsplit(url)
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
