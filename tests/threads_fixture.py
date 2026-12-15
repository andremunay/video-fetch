"""Serve short Threads-like post pages whose DASH masters point at the Step 3 fixture server's media.

Like Threads, a page embeds several posts' data in <script type="application/json">
blocks, each post with its own code. A browser gets a master with the larger
video; Video Fetch's own request gets a smaller master, and only when it asks
for HTML.
"""

import json

from step3_fixture import Step3Handler, Step3Server, generate


ACCEPT = "text/html,application/xhtml+xml;q=0.9,*/*;q=0.8"
VIDEO = "FixtureVideo"
CAROUSEL = "FixtureCarousel"
TEXT = "FixtureText"
MISSING = "FixtureMissing"
PROGRESSIVE = "FixtureProgressive"
# The rendered page holds only a copy of this post without its media; the static page holds the full post.
STUB = "FixtureStub"
# Representation IDs become yt-dlp's format IDs.
HIGH = ("fixture-216v", "high", 384, 216, 400_000)
LOW = ("fixture-72v", "low", 128, 72, 100_000)
DECOY = ("decoy-72v", "low", 128, 72, 900_000)


def master(origin, *videos):
    representations = "".join(
        f'<Representation id="{name}" mimeType="video/mp4" codecs="avc1.64000d" width="{width}" height="{height}" '
        f'bandwidth="{bandwidth}" frameRate="12"><BaseURL>{origin}/dash/{track}.mp4</BaseURL></Representation>'
        for name, track, width, height, bandwidth in videos)
    return ('<?xml version="1.0" encoding="UTF-8"?>\n<MPD xmlns="urn:mpeg:dash:schema:mpd:2011" type="static" '
            'mediaPresentationDuration="PT2S" minBufferTime="PT1S" '
            'profiles="urn:mpeg:dash:profile:isoff-on-demand:2011"><Period>'
            f'<AdaptationSet contentType="video">{representations}</AdaptationSet>'
            '<AdaptationSet contentType="audio"><Representation id="fixture-a" mimeType="audio/mp4" '
            f'codecs="mp4a.40.2" bandwidth="64000" audioSamplingRate="48000"><BaseURL>{origin}/dash/audio.mp4'
            '</BaseURL></Representation></AdaptationSet></Period></MPD>')


def video(code, manifest, **fields):
    return {"code": code, "media_type": 2, "has_audio": True, "video_dash_manifest": manifest, **fields}


def page(origin, code, rendered):
    """Return the page for code as a browser (rendered) or Video Fetch's request sees it."""
    best = (HIGH, LOW) if rendered else (LOW,)
    # Replies and other posts come before the requested one, with videos of their own.
    others = [video("DecoyVideo", master(origin, DECOY), caption={"text": "Another post"}),
              {"code": "DecoyImage", "media_type": 1, "caption": {"text": "A photo"}}]
    posts = {
        VIDEO: video(VIDEO, master(origin, *best), caption={"text": "Fixture post"}),
        CAROUSEL: {"code": CAROUSEL, "media_type": 8, "caption": {"text": "Fixture carousel"}, "carousel_media": [
            {"media_type": 2, "video_dash_manifest": master(origin, HIGH)},
            {"media_type": 1},
            {"media_type": 2, "video_dash_manifest": master(origin, LOW)}]},
        TEXT: {"code": TEXT, "media_type": 19, "caption": {"text": "Only words"}},
        PROGRESSIVE: {"code": PROGRESSIVE, "media_type": 2, "caption": {"text": "Progressive post"},
                      "video_versions": [{"type": 101, "width": 128, "height": 72, "url": f"{origin}/dash/low.mp4"},
                                         {"type": 102, "width": 256, "height": 144, "url": f"{origin}/direct.mp4"}]},
        STUB: {"code": STUB, "media_type": 2, "caption": {"text": "Stub post"}} if rendered
        else video(STUB, master(origin, LOW), caption={"text": "Stub post"}),
    }
    blocks = [{"require": [["ScheduledServerJS", {"__bbox": {"result": {"data": {"edges": [
        {"node": {"thread_items": [{"post": post}]}} for post in others]}}}}]]}]
    if code in posts:
        blocks.append({"data": {"post": {"thread_items": [{"post": posts[code]}]}}})
    scripts = "".join(f'<script type="application/json" data-sjs>{json.dumps(block)}</script>' for block in blocks)
    return (f'<!doctype html><html><head><meta property="og:title" content="Fixture (@fixture) on Threads">'
            f'<title>Threads</title></head><body><div id="root"></div>{scripts}</body></html>').encode()


class ThreadsServer(Step3Server):
    def __init__(self, directory, port=0, host="127.0.0.1"):
        super().__init__(directory, port, host)
        self.RequestHandlerClass = ThreadsHandler
        generate(self.directory, "dash_high", "384x216", audio=False, hls=False)
        generate(self.directory, "dash_low", "128x72", audio=False, hls=False)
        generate(self.directory, "dash_audio", None, hls=False)
        # (path, User-Agent, Accept) for each post page request.
        self.page_requests = []


class ThreadsHandler(Step3Handler):
    def reply(self, send_body):
        path = self.path.split("?", 1)[0]
        parts = path.strip("/").split("/")
        if len(parts) == 3 and parts[0] == "@fixture" and parts[1] == "post":
            agent = self.headers.get("User-Agent", "")
            accept = self.headers.get("Accept", "")
            self.server.page_requests.append((path, agent, accept))
            rendered = "Video Fetch/" not in agent
            if rendered or accept == ACCEPT:
                body = page(self.server.origin, parts[2], rendered)
            else:
                body = b"<!doctype html><title>Threads</title><div id='root'></div>"  # The shell without post data.
            return self.send(send_body, "text/html; charset=utf-8", body)
        # A short link onto a post, and a post address that redirects to a page off Threads.
        if len(parts) == 2 and parts[0] == "go":
            return self.redirect(f"/@fixture/post/{parts[1]}")
        if len(parts) == 3 and parts[0] == "@fixture" and parts[1] == "away":
            return self.redirect(f"/elsewhere/{parts[2]}")
        if len(parts) == 2 and parts[0] == "elsewhere":
            self.server.page_requests.append((path, self.headers.get("User-Agent", ""), self.headers.get("Accept", "")))
            return self.send(send_body, "text/html; charset=utf-8", b"<!doctype html><title>Elsewhere</title>")
        if len(parts) == 2 and parts[0] == "dash" and parts[1] in {"high.mp4", "low.mp4", "audio.mp4"}:
            body = (self.server.directory / f"dash_{parts[1][:-4]}" / "clip.mp4").read_bytes()
            return self.send(send_body, "audio/mp4" if parts[1] == "audio.mp4" else "video/mp4", body)
        return super().reply(send_body)

    def send(self, send_body, mime, body):
        self.send_response(200)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if send_body:
            try:
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                pass

    def log_message(self, message, *args):
        pass
