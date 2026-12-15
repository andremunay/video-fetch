"""Identify individual public video pages and their published players."""

from dataclasses import dataclass
from html.parser import HTMLParser
import json
import re
from urllib.parse import parse_qs, urlsplit


# A video or clip page, or a wall post that can hold several videos.
VK_PATH = r"/(?:(?:video|clip)-?\d+_\d+|wall-?\d+_\d+)"
THREADS_PATH = r"/@[\w.]+/post/[\w-]+"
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
    # pin.it share links open /pin/<id>/sent/?invite_code=..., which the Pinterest extractor also accepts.
    "pinterest.com": ("Pinterest", r"/pin/(?:[\w-]+--)?\d+(?:/sent)?"),
    # A public channel's post. Usernames have 5 to 32 letters, digits and underscores.
    "t.me": ("Telegram", r"/[A-Za-z]\w{3,31}/\d+"),
    "kick.com": ("Kick", r"/[\w-]+/(?:clips/clip_[\w-]+|videos/[\da-f]{8}-(?:[\da-f]{4}-){3}[\da-f]{12})"),
    "vk.com": ("VK", VK_PATH),
    "m.vk.com": ("VK", VK_PATH),
    "vkvideo.ru": ("VK", r"/(?:video|clip)-?\d+_\d+"),
    "archive.org": ("Internet Archive", r"/details/[A-Za-z0-9][\w.-]*(?:/[^?#]+)?"),
    "ok.ru": ("OK.ru", r"/video/\d+(?:-\d+)?"),
    "rutube.ru": ("RUTUBE", r"/video/(?:private/)?[\da-z]{32}"),
    "bsky.app": ("Bluesky", r"/profile/[\w.:%-]+/post/\w+"),
    "nicovideo.jp": ("Niconico", r"/watch/(?:[a-z]{2})?\d+"),
    "threads.com": ("Threads", THREADS_PATH),
    "threads.net": ("Threads", THREADS_PATH),
}
THREADS_HOSTS = {"threads.com", "threads.net"}
# Without an HTML Accept header, Threads sends a page shell without the post's data.
THREADS_ACCEPT = "text/html,application/xhtml+xml;q=0.9,*/*;q=0.8"
# Regional Pinterest addresses, such as pinterest.co.uk, redirect to a country subdomain of pinterest.com.
PINTEREST_REGION = re.compile(r"[a-z]{2}\.pinterest\.com")

HOST_ALIASES = {
    "mobile.twitter.com": "twitter.com", "mobile.x.com": "x.com",
    "old.reddit.com": "reddit.com", "new.reddit.com": "reddit.com", "m.facebook.com": "facebook.com",
    # vk.com sends a signed-out wall post to m.vk.ru, which yt-dlp's wall extractor does not accept.
    "m.vk.ru": "m.vk.com",
}


@dataclass(frozen=True)
class PostEntry:
    id: str
    index: int | None


POST_EXTRACTORS = {"X": "twitter", "Instagram": "instagram", "Facebook": "facebook,facebook:reel",
                   "Reddit": "reddit", "Bilibili": "bilibili,BiliBiliBangumi", "Telegram": "telegram:embed",
                   "VK": "vk,vk:wallpost", "Bluesky": "Bluesky", "Internet Archive": "archive.org"}
VK_ID = re.compile(r"(?:video|clip|wall)(-?\d+_\d+)")


def post_id(site, url):
    parts = urlsplit(url)
    path = parts.path.strip("/").split("/")
    if site == "X":
        return parts.path.rsplit("/status/", 1)[1].split("/")[0]
    if site == "Reddit":
        return path[3] if path[0] == "r" else path[1]
    if site == "Facebook" and path == ["watch"]:
        return parse_qs(parts.query)["v"][0]
    if site == "VK":
        # A video or wall post opened over another page names it in z= or w=.
        query = parse_qs(parts.query)
        for text in (*query.get("z", []), *query.get("w", []), parts.path):
            if match := VK_ID.match(text.lstrip("/")):
                return match[1]
    if site == "Kick" and (clips := parse_qs(parts.query).get("clip")):
        return clips[0]
    if site == "Internet Archive" and len(path) > 1:
        return path[1]  # The item. A path below it names one of its files.
    if site == "Pinterest":
        return path[1].rpartition("--")[2]  # The pin, also when a share link adds /sent.
    return path[-1]


def extractor_url(url):
    """Return url as the site extractor accepts it: without a default port, and with an alias host replaced."""
    parts = urlsplit(url)
    netloc = parts.netloc
    try:
        if (parts.scheme.lower(), parts.port) in {("https", 443), ("http", 80)}:
            netloc = netloc.rsplit(":", 1)[0]
    except ValueError:
        pass
    netloc = HOST_ALIASES.get(netloc.lower(), netloc)
    return parts._replace(netloc=netloc).geturl() if netloc != parts.netloc else url


def routed_host(parts):
    host = parts.netloc.lower().removeprefix("www.")
    return "pinterest.com" if PINTEREST_REGION.fullmatch(host) else host


def threads_page(url):
    """Return whether url is on a Threads host, whose post pages need an HTML Accept header."""
    return routed_host(urlsplit(extractor_url(url))) in THREADS_HOSTS


def post_site(url):
    parts = urlsplit(extractor_url(url))
    host = routed_host(parts)
    path = parts.path.rstrip("/")
    query = parse_qs(parts.query, keep_blank_values=True)
    if host == "facebook.com" and path == "/watch":
        ids = query.get("v", [])
        if len(ids) == 1 and re.fullmatch(r"[0-9]+", ids[0]):
            return "Facebook"
    # A clip opened over its channel page.
    if host == "kick.com" and re.fullmatch(r"/[\w-]+", path, re.ASCII):
        clips = query.get("clip", [])
        if len(clips) == 1 and re.fullmatch(r"clip_[\w-]+", clips[0], re.ASCII):
            return "Kick"
    # A video (z=) or wall post (w=) opened over another VK page.
    if host in {"vk.com", "m.vk.com"} and re.fullmatch(r"/[\w.-]+", path, re.ASCII):
        for key, pattern in (("z", r"(?:video|clip)-?\d+_\d+(?:/\S*)?"), ("w", r"wall-?\d+_\d+")):
            values = query.get(key, [])
            if len(values) == 1 and re.fullmatch(pattern, values[0], re.ASCII):
                return "VK"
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
    if site == "Telegram" and post_site(final) == site and post_id(site, original) == post_id(site, final):
        # ?single selects one video of a post that holds several.
        if "single" in parse_qs(urlsplit(original).query, keep_blank_values=True):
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


THREADS_VIDEO = 2
THREADS_CAROUSEL = 8


class ThreadsData(HTMLParser):
    """Collect the text of each <script type="application/json"> block of a Threads page."""

    def __init__(self):
        super().__init__()
        self.blocks = []
        self.parts = None

    def handle_starttag(self, tag, attrs):
        kind = (dict(attrs).get("type") or "").partition(";")[0].strip().lower()
        if tag == "script" and kind == "application/json":
            self.parts = []

    def handle_data(self, data):
        if self.parts is not None:
            self.parts.append(data)

    def handle_endtag(self, tag):
        if tag == "script" and self.parts is not None:
            self.blocks.append("".join(self.parts))
            self.parts = None


def threads_blocks(html):
    parser = ThreadsData()
    try:
        parser.feed(html)
        parser.close()
    except (AssertionError, ValueError):
        pass
    return parser.blocks


def threads_code(url):
    """Return the post code in a Threads /@user/post/<code> address, or ""."""
    path = urlsplit(url).path.strip("/").split("/")
    return path[2] if len(path) >= 3 and path[1] == "post" else ""


def threads_post(blocks, code, source):
    """Return the post whose code is code, or None.

    The page also embeds replies and other posts, each with its own code, so
    the first video on the page is not necessarily this post's. It can also
    embed copies of the post without media data, so a copy is complete only
    when source(video) gives a usable source for one of its videos. Without a
    complete copy, return the first one found.
    """
    found = None
    for block in blocks:
        try:
            pending = [json.loads(block)]
        except (ValueError, RecursionError):
            continue
        while pending:
            node = pending.pop()
            if isinstance(node, list):
                pending.extend(reversed(node))
            elif isinstance(node, dict):
                if code and node.get("code") == code and "media_type" in node:
                    if threads_complete(node, source):
                        return node
                    found = found or node  # A copy without media data; keep looking for a fuller one.
                pending.extend(reversed(node.values()))
    return found


def threads_videos(post):
    """Return the post's videos: the post itself, or each video in its carousel."""
    if post.get("media_type") == THREADS_CAROUSEL:
        items = post.get("carousel_media")
        return [item for item in items if isinstance(item, dict) and item.get("media_type") == THREADS_VIDEO] \
            if isinstance(items, list) else []
    return [post] if post.get("media_type") == THREADS_VIDEO else []


def threads_complete(post, source):
    """Return whether source gives a usable source for at least one of the post's videos."""
    return any(source(item) is not None for item in threads_videos(post))
