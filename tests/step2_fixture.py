"""Generate a one-second HLS player for Windows launcher and browser checks."""

import argparse
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit
from uuid import uuid4


WATCH_HTML = b"""<!doctype html>
<title>Local player</title>
<iframe src="/frame" title="Local clip"></iframe>
<script>
addEventListener("message", event => {
    if (event.origin === location.origin) document.body.dataset.player = event.data;
});
</script>"""

PLAY_MASTER = br"""
async function playMaster(master) {
    const variant = (await master.text()).trim().split('\n').pop();
    const child = await fetch(new URL(variant, master.url));
    const lines = (await child.text()).trim().split('\n');
    const init = lines.find(line => line.startsWith('#EXT-X-MAP')).match(/URI="([^"]+)"/)[1];
    const part = lines.find(line => !line.startsWith('#'));
    const chunks = [];
    for (const name of [init, part]) {
        chunks.push(await (await fetch(new URL(name, child.url))).arrayBuffer());
    }
    const video = document.querySelector('video');
    video.src = URL.createObjectURL(new Blob(chunks, {type: 'video/mp4'}));
    await video.play();
}
"""

FRAME_HTML = b"""<!doctype html><title>Fixture clip</title>
<video muted playsinline></video><button aria-label="Play video">Play</button>
<script>""" + PLAY_MASTER + b"""
fetch('/on-load');
document.querySelector('button').onclick = async () => {
    const issued = await (await fetch('/play')).json();
    await playMaster(await fetch(issued));
    parent.postMessage('playing', location.origin);
};
</script>"""

AUTO_HTML = b"""<!doctype html><base href="./catalog/">
<video id="preview" muted playsinline loop></video>
<button aria-controls="preview" onclick="fetch('/unexpected-click')">Play</button>
<script>""" + PLAY_MASTER + b"""
fetch('/startup').then(playMaster).then(() => frameElement.dataset.player = 'playing');
fetch('/listing').then(r => r.json()).then(item => {
    const a = document.createElement('a');
    a.href = item.href;
    a.textContent = item.label;
    document.body.append(a);
});
</script>"""

MASTER = b"#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=120000,RESOLUTION=128x72\nlow/index.m3u8\n"


class PlayerServer(ThreadingHTTPServer):
    def __init__(self, directory, port=0, host="127.0.0.1"):
        self.directory = Path(directory)
        subprocess.run([
            "ffmpeg", "-nostdin", "-loglevel", "error", "-f", "lavfi", "-i",
            "testsrc2=size=128x72:rate=10", "-t", "1", "-c:v", "libx264",
            "-f", "hls", "-hls_segment_type", "fmp4", "-hls_time", "1", "index.m3u8",
        ], cwd=directory, check=True)
        self.master = "/stream/manifest?ticket=" + uuid4().hex
        self.requests = []
        super().__init__((host, port), PlayerHandler)
        self.origin = f"http://{host}:{self.server_port}"


class PlayerHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.server.requests.append(self.path)
        path = urlsplit(self.path).path
        if path == "/watch":
            mime, body = "text/html", WATCH_HTML
        elif path == "/auto":
            mime, body = "text/html", b'<iframe src="/auto-frame"></iframe>'
        elif path == "/auto-frame":
            mime, body = "text/html", AUTO_HTML
        elif path == "/startup":
            self.send_response(302)
            self.send_header("Location", self.server.master)
            self.end_headers()
            return
        elif path == "/listing":
            mime, body = "application/json", b'{"label":"Independent trailer","href":"trailer.m3u8"}'
        elif path == "/frame":
            mime, body = "text/html", FRAME_HTML
        elif path == "/on-load":
            mime, body = "text/plain", b"ready"
        elif path == "/play":
            mime, body = "application/json", json.dumps(self.server.master).encode()
        elif self.path == self.server.master:
            mime, body = "application/octet-stream", MASTER
        elif path.startswith("/stream/low/") and path.split("/")[-1] in {"index.m3u8", "init.mp4", "index0.m4s"}:
            name = path.split("/")[-1]
            mime = "application/vnd.apple.mpegurl" if name.endswith(".m3u8") else "video/mp4"
            body = (self.server.directory / name).read_bytes()
        elif path == "/no-media":
            mime, body = "text/html", b"<title>Empty player</title><button>Play</button>"
        else:
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, fmt, *args):
        print(fmt % args, flush=True)


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8766)
    parser.add_argument("--host", default="127.0.0.1",
                        help="address to bind and print, such as this PC's LAN address for a separate test PC")
    return parser.parse_args(argv)


def describe(server):
    origin = server.origin
    return [f"Player: {origin}/watch", f"Expected master: {origin}{server.master}",
            f"Expected page.dump SHA-256: {sha256(WATCH_HTML).hexdigest()}", f"No media: {origin}/no-media"]


if __name__ == "__main__":
    options = parse_args()
    with TemporaryDirectory() as directory, PlayerServer(directory, options.port, options.host) as server:
        print(*describe(server), sep="\n", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
