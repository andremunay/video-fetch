"""Start with `python tests/step1_fixture.py` for a launcher smoke test."""

import argparse
import gzip
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import zlib


BASED_HTML = """<!doctype html>
<html><head><meta charset="windows-1252">
<base href="data:text/plain,skip">
<base href="../media/">
<base href="/ignored/">
</head><body>
<a href="streams/master.m3u8?token=a%2Fb&amp;v=1">Fixture <strong>adaptive playlist</strong></a>
<video aria-label="Café clip"><source src="clip.mp4?download=1&amp;mode=inline" type="video/mp4"></video>
<script>const player = {file: 'streams\\/master.m3u8?token=a%2Fb\\u0026v=1'};</script>
</body></html>
""".replace("\n", "\r\n").encode("cp1252")

PLAIN_HTML = b"""<!doctype html><html><body>
<script>const player = {file: "streams\\/master.m3u8?token=a%2Fb\\u0026v=1"};</script>
<video title="Fixture clip"><source src="../clip.mp4?download=1"></video>
</body></html>
"""

EMPTY_HTML = b"<!doctype html><html><body><p>No video here.</p></body></html>\n"
EDGE_HTML = b'<base href=""><base href="/ignored/"><video src="%1Bclip.mp4"></video>'
MALFORMED_HTML = b'<!doctype html><html><body><![unknown]></body></html>\n'
GENERIC_HTML = b"\xef\xbb\xbf  <html>\r\n" + b" " * 12000 + b'<video src="/real.mp4"></video>\r\n</html>'
PLAYER_HTML = br"""<video title="Configured" data-setup='{"sources":[
    {"src":"/manifest?id=12","type":"application/vnd.apple.mpegurl","label":"demo.mp4"},
    {"src":"/untyped"},{"type":"video/mp4","src":"/asset?id=4"}]}'></video>
<script>
    const player = {sources: [{type: 'video/mp4', src: '/js-asset', title: '/other.mp4'},
                              {file: '/js-manifest', type: 'application/x-mpegURL'}]};
    const metadata = {titles: ['trailer.mp4', 'preview.m3u8']};
    const hasSuffix = path.endsWith('.mp4');
    // let ignored = '/comment.m3u8'; it's just a comment
    /* it's here */ let video='/movie.mp4';
    const escaped = 'https://cdn.example/it\'s.mp4?next=//path';
    /* const ghost = '/comment.mp4'; */
    const options = {sources: ['array.mp4']};
    hls.loadSource('/master.m3u8');
    const standalone = '/without-semicolon.mp4'
    play(standalone);
    video.setAttribute('src', '/setter.mp4');
    source . setAttribute (
        "SRC", 'relative/setter.m3u8'
    )
    video.setAttribute('title', '/ignored-title.mp4');
</script>"""
JSON_LD_HTML = b"""<base href="/catalog/">
<script type="application/ld+json">{"unfinished":</script>
<script type="application/ld+json">{"@context":"https://schema.org","@graph":[
    {"@type":"VideoObject","name":"demo.mp4","contentUrl":"film.mp4"},
    {"@type":["MediaObject","VideoObject"],"encodingFormat":"application/vnd.apple.mpegurl",
     "contentUrl":"/playlist?id=2"},
    {"@type":"ImageObject","contentUrl":"/unrelated.mp4","url":"/metadata.mp4"}
]}</script>"""


class FixtureHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        path = self.path.split("?", 1)[0]
        if path == "/start":
            self.redirect("/pages/watch/index.html")
        elif path == "/pages/watch/index.html":
            self.respond(gzip.compress(BASED_HTML), "text/html", "gzip")
        elif path == "/pages/watch/plain.html":
            self.respond(zlib.compress(PLAIN_HTML), "text/html; charset=utf-8", "deflate")
        elif path in {"/no-video", "/lookalike.mp4"}:
            self.respond(EMPTY_HTML, "text/html")
        elif path == "/pages/edge.html":
            self.respond(EDGE_HTML, "text/html")
        elif path == "/malformed":
            self.respond(MALFORMED_HTML, "text/html")
        elif path == "/direct-hls":
            self.respond(b"#EXTM3U\n#EXT-X-ENDLIST\n", "application/vnd.apple.mpegurl")
        elif path == "/direct.mp4":
            self.respond(b"\x00\x00\x00\x18ftypmp42", "application/octet-stream")
        elif path == "/manifest":
            self.respond(gzip.compress(b"#EXTM3U\r\n#EXT-X-ENDLIST\r\n"), "text/plain", "gzip")
        elif path == "/stream":
            self.respond(b"\x00\x00\x00\x18ftypmp42", "application/octet-stream")
        elif path == "/deflated-stream":
            compressor = zlib.compressobj(wbits=-zlib.MAX_WBITS)
            body = compressor.compress(b"\x00\x00\x00\x18ftypisom" + bytes(65536)) + compressor.flush()
            self.respond(body, "application/octet-stream", "deflate")
        elif path == "/generic.mp4":
            self.respond(GENERIC_HTML, "application/octet-stream")
        elif path == "/compressed.mp4":
            self.respond(zlib.compress(gzip.compress(GENERIC_HTML)), "text/plain", "gzip, deflate")
        elif path == "/configured":
            self.respond(PLAYER_HTML, "text/html")
        elif path == "/structured":
            self.respond(JSON_LD_HTML, "text/html")
        elif path == "/loop":
            self.redirect("/loop")
        else:
            self.send_error(404)

    def redirect(self, path):
        self.send_response(302)
        self.send_header("Location", path)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def respond(self, body, content_type, content_encoding=None):
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        if content_encoding:
            self.send_header("Content-Encoding", content_encoding)
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format, *args):
        pass


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765)
    options = parser.parse_args()
    with ThreadingHTTPServer(("127.0.0.1", options.port), FixtureHandler) as server:
        origin = f"http://127.0.0.1:{server.server_port}"
        print(f"Redirecting HTML: {origin}/start")
        print(f"Expected dump SHA-256: {sha256(BASED_HTML).hexdigest()}")
        print(f"Expected HLS: {origin}/pages/media/streams/master.m3u8?token=a%2Fb&v=1")
        print(f"Expected MP4: {origin}/pages/media/clip.mp4?download=1&mode=inline")
        print(f"HTML without base: {origin}/pages/watch/plain.html")
        print(f"No video: {origin}/no-video")
        print(f"Direct media: {origin}/direct-hls and {origin}/direct.mp4", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
