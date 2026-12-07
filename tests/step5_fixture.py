"""Serve the ad filtering, title choice and retry cases for the Windows launcher."""

import argparse
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

from step3_fixture import alternate_host, generate


WATCH = b"""<!doctype html>
<title>Feature with a pre-roll</title>
<a href="/AD.mp4">Static pre-roll</a>
<iframe src="/frame"></iframe>
"""
RECOVERY = WATCH.replace(b"/frame", b"/frame?requires-gate=1")
BROWSER_REDIRECT = WATCH.replace(b"/frame", b"/frame?redirect-ad=1")
MASTER = b"""#EXTM3U
#EXT-X-STREAM-INF:BANDWIDTH=140000,RESOLUTION=128x72,CODECS="avc1.64000a,mp4a.40.2"
low/index.m3u8
#EXT-X-STREAM-INF:BANDWIDTH=450000,RESOLUTION=384x216,CODECS="avc1.64000d,mp4a.40.2"
high/index.m3u8
"""
FRAME = rb"""<!doctype html><title>Fixture player</title>
<video muted playsinline></video><button aria-label="Play video">Play</button>
<script>
const settings = new URLSearchParams(location.search);
const needsGate = settings.has('requires-gate');
if (settings.has('redirect-ad')) {
    const link = document.createElement('a');
    link.href = ['/start', 'mp4'].join('.');
    link.textContent = 'Redirected ad';
    document.body.append(link);
    fetch(link.href).catch(() => {});
}
if (!needsGate) {
    fetch('/AdVeRtS/browser.mp4').then(
        () => fetch('/ad-attempt?loaded'),
        () => fetch('/ad-attempt?blocked'));
}
document.querySelector('button').onclick = async () => {
    await fetch('/play');
    if (needsGate) await fetch('/preroll/enable');
    const master = await fetch('/feature/manifest?ticket=step5');
    const link = document.createElement('a');
    link.href = master.url;
    link.type = 'application/vnd.apple.mpegurl';
    link.textContent = 'Main feature';
    document.body.append(link);
    const path = text => text.split('\n').find(line => line && !line.startsWith('#'));
    const child = await fetch(new URL(path(await master.text()), master.url));
    const playlist = await child.text();
    const init = playlist.match(/#EXT-X-MAP:URI="([^"]+)"/)[1];
    const parts = [];
    for (const resource of [init, path(playlist)]) {
        parts.push(await (await fetch(new URL(resource, child.url))).arrayBuffer());
    }
    const video = document.querySelector('video');
    video.src = URL.createObjectURL(new Blob(parts, {type: 'video/mp4'}));
    await video.play();
    parent.document.documentElement.dataset.player = 'playing';
};
</script>"""


class Step5Server(ThreadingHTTPServer):
    def __init__(self, directory, port=0, host="127.0.0.1"):
        self.directory = Path(directory)
        generate(self.directory, "low", "128x72")
        generate(self.directory, "high", "384x216")
        generate(self.directory, "direct", "256x144", hls=False)
        super().__init__((host, port), Step5Handler)
        self.origin = f"http://{host}:{self.server_port}"
        self.media_origin = f"http://{alternate_host(host)}:{self.server_port}"
        self.choice = (f'<!doctype html><title>Two titles</title>'
                       f'<a href="{self.media_origin}/external.mp4">Third-party clip</a>'
                       f'<a href="/catalog/road-trip.mp4?topic=ads">Road trip</a>'
                       f'<a href="/ads/master.m3u8">Static ad playlist</a>').encode()
        self.requests = []
        self.quiet = False


class Step5Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.reply(send_body=True)

    def do_HEAD(self):
        self.reply(send_body=False)

    def reply(self, send_body):
        host = self.headers.get("Host")
        path = urlsplit(self.path).path
        self.server.requests.append((self.command, host, self.path))
        if not self.server.quiet:
            print(f"{self.command} {host}{self.path}", flush=True)

        if path in {"/watch", "/recover", "/choice", "/redirect-choice", "/browser-redirect", "/frame"}:
            mime = "text/html"
            body = {"/watch": WATCH, "/recover": RECOVERY, "/choice": self.server.choice,
                    "/redirect-choice": self.server.choice.replace(b"/ads/master.m3u8", b"/go.m3u8"),
                    "/browser-redirect": BROWSER_REDIRECT,
                    "/frame": FRAME}[path]
        elif path in {"/go.m3u8", "/start.mp4"}:
            self.send_response(302)
            target = "/ads/master.m3u8" if path == "/go.m3u8" else "/AdVeRtS/browser.mp4"
            self.send_header("Location", target)
            self.end_headers()
            return
        elif path in {"/play", "/ad-attempt", "/preroll/enable"}:
            mime, body = "text/plain", b"OK"
        elif path in {"/feature/manifest", "/ads/master.m3u8"}:
            mime, body = "application/octet-stream", MASTER
        elif path in {"/AD.mp4", "/AdVeRtS/browser.mp4", "/external.mp4", "/catalog/road-trip.mp4"}:
            mime, body = "video/mp4", (self.server.directory / "direct" / "clip.mp4").read_bytes()
        elif path.startswith("/feature/"):
            _, _, tier, name = path.split("/")
            if tier not in {"low", "high"} or name not in {"index.m3u8", "init.mp4", "index0.m4s"}:
                return self.send_error(404)
            mime = "application/vnd.apple.mpegurl" if name.endswith(".m3u8") else "video/mp4"
            body = (self.server.directory / tier / name).read_bytes()
        else:
            return self.send_error(404)
        self.send_response(200)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if send_body:
            try:
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                pass

    def log_message(self, *args):
        pass


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=0)
    parser.add_argument("--host", default="127.0.0.1",
                        help="address to bind and print, such as this PC's LAN address for a separate test PC")
    return parser.parse_args(argv)


def describe(server):
    return [f"{server.origin}{path}  page.dump SHA-256 {sha256(body).hexdigest()}"
            for path, body in (("/watch", WATCH), ("/choice", server.choice), ("/recover", RECOVERY))]


if __name__ == "__main__":
    args = parse_args()
    with TemporaryDirectory() as directory, Step5Server(directory, args.port, args.host) as server:
        print(*describe(server), sep="\n", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
