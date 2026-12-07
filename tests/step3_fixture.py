"""Serve short playable fixtures and log the requests used to download them."""

import argparse
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory
from time import sleep
from urllib.parse import urlsplit

from step2_fixture import WATCH_HTML


FRAME = b"""<!doctype html><title>Step 3 player</title>
<video muted playsinline></video><button aria-label="Play video">Play</button>
<script>
const media = path => fetch(path, {headers: {'X-Media-Ticket': 'ticket=step3'}});
document.querySelector('button').onclick = async () => {
    const entry = await (await fetch('/play')).json();
    const master = await media(entry);
    const variant = (await master.text()).split('\\n').find(line => line && !line.startsWith('#'));
    const child = await media(new URL(variant, master.url));
    const lines = (await child.text()).split('\\n');
    const init = lines.find(line => line.startsWith('#EXT-X-MAP')).match(/URI="([^"]+)"/)[1];
    const fragment = lines.find(line => line && !line.startsWith('#'));
    const chunks = [];
    for (const name of [init, fragment]) {
        chunks.push(await (await media(new URL(name, child.url))).arrayBuffer());
    }
    const video = document.querySelector('video');
    video.src = URL.createObjectURL(new Blob(chunks, {type: 'video/mp4'}));
    await video.play();
    parent.postMessage('playing', location.origin);
};
</script>"""

ADAPTIVE = b"""#EXTM3U
#EXT-X-STREAM-INF:BANDWIDTH=140000,RESOLUTION=128x72,CODECS="avc1.64000a,mp4a.40.2"
low/index.m3u8
#EXT-X-STREAM-INF:BANDWIDTH=450000,RESOLUTION=384x216,CODECS="avc1.64000d,mp4a.40.2"
top?signature=a%2Fb%2bc&selector=high
"""
SINGLE_VARIANT = b"\n".join(ADAPTIVE.splitlines()[:3]) + b"\n"

SEPARATE = b"""#EXTM3U
#EXT-X-MEDIA:TYPE=AUDIO,GROUP-ID="sound",NAME="English",LANGUAGE="en",DEFAULT=YES,AUTOSELECT=YES,URI="audio/index.m3u8"
#EXT-X-STREAM-INF:BANDWIDTH=520000,RESOLUTION=320x180,CODECS="avc1.64000d,mp4a.40.2",AUDIO="sound"
picture/index.m3u8
"""

CHOICE = (b'<!doctype html><title>Two titles</title><a href="/unused.mp4">Unused short</a>'
          b'<a href="/catalog/master.m3u8">Selected feature</a>'
          b'<a href="/catalog/low/index.m3u8">Feature rendition</a>')
SLOW = b'<!doctype html><title>Slow clip</title><video src="/slow.mp4"></video>'
BROKEN = b'<!doctype html><title>Invalid clip</title><a href="/invalid.mp4">Invalid clip</a>'
TRUNCATED = b'<!doctype html><title>Truncated response</title><video src="/truncated.mp4"></video>'


def generate(directory, name, resolution=None, *, audio=True, hls=True):
    destination = directory / name
    destination.mkdir()
    command = ["ffmpeg", "-nostdin", "-loglevel", "error"]
    codecs = []
    if resolution:
        command += ["-f", "lavfi", "-i", f"testsrc2=size={resolution}:rate=12"]
        codecs += ["-c:v", "libx264", "-pix_fmt", "yuv420p", "-threads", "1"]
    if audio:
        command += ["-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000"]
        codecs += ["-c:a", "aac", "-b:a", "64k"]
    command += [*codecs, "-t", "2"]
    if hls:
        command += ["-f", "hls", "-hls_segment_type", "fmp4", "-hls_time", "2", "index.m3u8"]
    else:
        command += ["-movflags", "+faststart", "clip.mp4"]
    subprocess.run(command, cwd=destination, check=True)


def alternate_host(host):
    """Return a second name for the same server: localhost on loopback, otherwise the same host."""
    return "localhost" if host == "127.0.0.1" else host


class Step3Server(ThreadingHTTPServer):
    def __init__(self, directory, port=0, host="127.0.0.1"):
        self.directory = Path(directory)
        generate(self.directory, "low", "128x72")
        generate(self.directory, "high", "384x216")
        generate(self.directory, "direct", "256x144", hls=False)
        generate(self.directory, "picture", "320x180", audio=False)
        generate(self.directory, "audio")
        super().__init__((host, port), Step3Handler)
        self.origin = f"http://{host}:{self.server_port}"
        self.mirror_host = alternate_host(host)
        self.server_address_host = host


class Step3Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.reply(send_body=True)

    def do_HEAD(self):
        self.reply(send_body=False)

    def reply(self, send_body):
        path = urlsplit(self.path).path
        host = self.headers.get("Host", "")
        cookies = self.headers.get("Cookie", "")
        referer = self.headers.get("Referer", "")
        ticket = self.headers.get("X-Media-Ticket", "")
        origin = self.server.origin
        if path.startswith("/stream/") and (
                cookies != "viewer=allowed" or referer != f"{origin}/frame" or ticket != "ticket=step3"
                or "Chrome/" not in self.headers.get("User-Agent", "")):
            self.send_error(403)
            return
        # The ticket must be stripped only when the mirror is a different origin from the server.
        cross_origin = self.server.mirror_host != self.server.server_address_host
        if path == "/mirror/packed.bin" and (host.rsplit(":", 1)[0] != self.server.mirror_host or cookies or
                                             (ticket and cross_origin) or
                                             self.path != "/mirror/packed.bin?sig=m%2F%2b&key=two"):
            self.send_error(403)
            return

        headers = []
        if path == "/watch":
            mime, body = "text/html", WATCH_HTML
        elif path == "/frame":
            mime, body = "text/html", FRAME
        elif path == "/play":
            mime, body = "application/json", json.dumps("/stream/start").encode()
            headers = [("Set-Cookie", "viewer=allowed; Path=/stream; HttpOnly"),
                       ("Set-Cookie", "excluded=unrelated; Path=/unrelated; HttpOnly")]
        elif path == "/stream/start":
            return self.redirect("/stream/manifest?token=opaque%2F%2b")
        elif self.path == "/stream/manifest?token=opaque%2F%2b":
            mime, body = "application/octet-stream", ADAPTIVE
        elif self.path == "/stream/top?signature=a%2Fb%2bc&selector=high":
            return self.redirect("/stream/high/index.m3u8?key=a%2Fb%2bc")
        elif path == "/stream/high/index.m3u8":
            if self.path != "/stream/high/index.m3u8?key=a%2Fb%2bc":
                return self.send_error(403)
            _, initialization = self.file("high", "init.mp4")
            _, fragment = self.file("high", "index0.m4s")
            body = (f'#EXTM3U\n#EXT-X-VERSION:7\n#EXT-X-TARGETDURATION:2\n'
                    f'#EXT-X-MAP:URI="packed.bin",BYTERANGE="{len(initialization)}@0"\n'
                    f'#EXTINF:2.0,\n#EXT-X-BYTERANGE:{len(fragment)}@{len(initialization)}\n'
                    f'packed.bin\n#EXT-X-ENDLIST\n').encode()
            mime = "application/vnd.apple.mpegurl"
        elif path == "/stream/high/packed.bin":
            child = f"http://{self.server.mirror_host}:{self.server.server_port}/mirror/packed.bin?sig=m%2F%2b&key=two"
            return self.redirect(child)
        elif path == "/mirror/packed.bin":
            return self.packed(send_body)
        elif path == "/separate":
            mime, body = "text/html", b'<!doctype html><video src="/split/master.m3u8"></video>'
        elif path == "/split/master.m3u8":
            mime, body = "application/vnd.apple.mpegurl", SEPARATE
        elif path == "/choice":
            mime, body = "text/html", CHOICE
            headers = [("Set-Cookie", "catalog=allowed; Path=/catalog; HttpOnly")]
        elif path.startswith("/catalog/") and (cookies != "catalog=allowed" or referer != f"{origin}/choice"):
            return self.send_error(403)
        elif path == "/catalog/master.m3u8":
            mime, body = "application/vnd.apple.mpegurl", SINGLE_VARIANT
        elif path == "/interrupt":
            mime, body = "text/html", SLOW
        elif path == "/invalid":
            mime, body = "text/html", BROKEN
        elif path == "/invalid.mp4":
            mime, body = "application/octet-stream", b"This is not a video."
        elif path == "/truncated":
            mime, body = "text/html", TRUNCATED
        elif path == "/slow.mp4":
            return self.slow(send_body)
        elif path == "/unknown.mp4":
            mime, body = self.file("direct", "clip.mp4")
            self.send_response(200)
            self.send_header("Content-Type", mime)
            self.end_headers()
            if send_body:
                try:
                    for start in range(0, len(body), 4096):
                        self.wfile.write(body[start:start + 4096])
                        sleep(0.15)
                except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                    pass
            return
        elif path in ("/direct.mp4", "/unused.mp4", "/truncated.mp4"):
            mime, body = self.file("direct", "clip.mp4")
        else:
            parts = path.split("/")
            if (len(parts) != 4 or parts[1] not in {"stream", "split", "catalog"} or
                    parts[2] not in {"low", "high", "picture", "audio"} or
                    not re.fullmatch(r"(?:index\.m3u8|init\.mp4|index\d+\.m4s)", parts[3]) or
                    not self.server.directory.joinpath(*parts[2:]).is_file()):
                return self.send_error(404)
            mime, body = self.file(*parts[2:])
        self.send_response(200)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(body) * (4 if path == "/truncated.mp4" else 1)))
        for name, value in headers:
            self.send_header(name, value)
        self.end_headers()
        if send_body:
            try:
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                pass

    def slow(self, send_body):
        body = (self.server.directory / "direct" / "clip.mp4").read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", "video/mp4")
        self.send_header("Content-Length", str(len(body) * 256))
        self.end_headers()
        if send_body:
            try:
                for index in range(256):
                    self.wfile.write(body)
                    if index == 3:
                        print(f"Slow payload started: {len(body) * 4} bytes", flush=True)
                    sleep(0.12)
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                pass

    def packed(self, send_body):
        _, initialization = self.file("high", "init.mp4")
        _, fragment = self.file("high", "index0.m4s")
        content = initialization + fragment
        match = re.fullmatch(r"bytes=(\d+)-(\d+)", self.headers.get("Range", ""))
        if not match:
            return self.send_error(416)
        start, end = map(int, match.groups())
        if (start, end) not in {(0, len(initialization) - 1), (len(initialization), len(content) - 1)}:
            return self.send_error(416)
        self.send_response(206)
        self.send_header("Content-Type", "video/mp4")
        self.send_header("Content-Range", f"bytes {start}-{end}/{len(content)}")
        self.send_header("Content-Length", str(end - start + 1))
        self.end_headers()
        if send_body:
            self.wfile.write(content[start:end + 1])

    def redirect(self, location):
        self.send_response(302)
        self.send_header("Location", location)
        self.end_headers()

    def file(self, directory, name):
        mime = "application/vnd.apple.mpegurl" if name.endswith(".m3u8") else "video/mp4"
        return mime, (self.server.directory / directory / name).read_bytes()

    def log_message(self, message, *args):
        if args and args[0] == self.requestline:
            context = {name: self.headers.get(name) for name in ("Host", "Referer", "Cookie", "X-Media-Ticket", "Range")}
            print(message % args, json.dumps(context), flush=True)


PATHS = ("/direct.mp4", "/watch", "/separate", "/choice", "/interrupt", "/invalid", "/truncated", "/unknown.mp4")


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=0)
    parser.add_argument("--host", default="127.0.0.1",
                        help="address to bind and print, such as this PC's LAN address for a separate test PC")
    return parser.parse_args(argv)


def describe(server):
    lines = [server.origin + path for path in PATHS]
    for name, html in (("/watch", WATCH_HTML), ("/choice", CHOICE), ("/interrupt", SLOW), ("/invalid", BROKEN),
                       ("/truncated", TRUNCATED)):
        lines.append(f"{name} page.dump SHA-256: {sha256(html).hexdigest()}")
    return lines + ["Ready"]


if __name__ == "__main__":
    options = parse_args()
    with TemporaryDirectory() as directory, Step3Server(directory, options.port, options.host) as server:
        print(*describe(server), sep="\n", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
