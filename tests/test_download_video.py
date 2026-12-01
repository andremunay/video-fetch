import unittest
import zlib
from io import BytesIO
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import urlopen

from browser_discovery import ObservedMedia
from download_video import MediaRelay, hls_probe_options, relayed, stream_metadata
from hls_body import BLOCK, ManifestTooLarge, manifest_body
from playback import Playback
from video_fetch import Candidate


class PlaybackTests(unittest.TestCase):
    def test_f4_f5_audio_observation_supplies_sibling_evidence_without_overriding_exact_requests(self):
        master = "https://site.test/master"
        cdn = "https://media.test/"
        body = f"""#EXTM3U
#EXT-X-MEDIA:TYPE=AUDIO,GROUP-ID="sound",NAME="English",URI="{cdn}audio"
#EXT-X-SESSION-KEY:METHOD=AES-128,URI="{cdn}key"
#EXT-X-STREAM-INF:BANDWIDTH=200000,AUDIO="sound"
{cdn}high
#EXT-X-STREAM-INF:BANDWIDTH=100000,AUDIO="sound"
https://other.test/variant
""".encode()
        playback = Playback()
        playback.remember(cdn + "audio", {"X-CDN": "from audio"})
        media = ObservedMedia()
        media.manifest(master, body)
        media.playback_context(playback)
        with MediaRelay(Candidate(master, "HLS", playback=playback)) as relay:
            relay.playlist(master, BytesIO(body), {}, BytesIO())
            def headers(path):
                url, _, _, inherited = next(item for item in relay.resources.values() if item[0] == path)
                return relay.playback.request_context(master, url, inherited)
            self.assertEqual(headers(cdn + "high").get("x-cdn"), "from audio")
            self.assertNotIn("x-cdn", headers(cdn + "key"))
            self.assertNotIn("x-cdn", headers("https://other.test/variant"))
            playback.remember(cdn + "high", {"X-CDN": "exact"})
            self.assertEqual(headers(cdn + "high").get("x-cdn"), "exact")

    def test_r6_shared_rendition_is_ambiguous_evidence_for_a_different_variant(self):
        media = ObservedMedia()
        playback = Playback()
        shared = "https://media.test/shared.m3u8"
        playback.remember(shared, {"X-CDN": "second-player"})
        for title in ("first", "second"):
            master = f"https://site.test/{title}.m3u8"
            body = f"#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=100\n{shared}\n"
            body += f"#EXT-X-STREAM-INF:BANDWIDTH=500\nhttps://media.test/{title}-high.m3u8\n"
            media.manifest(master, body.encode())
        media.playback_context(playback)
        self.assertEqual(playback.rendition_headers, {})

    def test_r10_ipv6_host_cookie_matches_cookiejar_host_and_retains_constraints(self):
        playback = Playback()
        playback.browser_cookies([{"name": "viewer", "value": "ok", "domain": "[::1]", "path": "/private",
                                  "expires": -1, "secure": True}])
        for url, expected in (("https://[::1]:8123/private/clip.mp4", "viewer=ok"),
                              ("http://[::1]/private/clip.mp4", None), ("https://[::1]/public/clip.mp4", None),
                              ("https://[::2]/private/clip.mp4", None)):
            request = playback.request(url, url)
            playback.cookies.add_cookie_header(request)
            self.assertEqual(request.get_header("Cookie"), expected)

    def test_same_origin_headers_and_domain_path_secure_cookies(self):
        root = "https://cdn.example.test/stream/master.m3u8"
        playback = Playback(page="https://site.example.test/watch")
        playback.remember(root, {
            "Authorization": "Bearer example", "Media-Ticket": "played", "Cookie": "unsafe=raw",
            "Referer": "https://site.example.test/frame", "Range": "bytes=0-10", "Host": "old.example.test",
        })
        playback.browser_cookies([{
            "name": "access", "value": "fixture", "domain": "cdn.example.test", "path": "/stream",
            "expires": -1, "secure": True,
        }])

        def headers(url):
            request = playback.request(root, url)
            playback.cookies.add_cookie_header(request)
            return {key.lower(): value for key, value in request.header_items()}

        sibling = headers("https://cdn.example.test/stream/high.m3u8")
        self.assertEqual(sibling["authorization"], "Bearer example")
        self.assertEqual(sibling["media-ticket"], "played")
        self.assertEqual(sibling["cookie"], "access=fixture")
        self.assertEqual(sibling["referer"], "https://site.example.test/frame")
        self.assertNotIn("range", sibling)
        self.assertNotIn("host", sibling)
        self.assertNotIn("cookie", headers("https://cdn.example.test/other/clip.mp4"))
        foreign = headers("https://sub.cdn.example.test/stream/redirected.mp4")
        self.assertEqual(foreign["referer"], "https://site.example.test/")
        for name in ("authorization", "media-ticket", "cookie"):
            self.assertNotIn(name, foreign)
        self.assertNotIn("cookie", headers("http://cdn.example.test/stream/redirected.mp4"))


class RelayTests(unittest.TestCase):
    def test_f7_older_hls_demuxers_keep_their_supported_probe_options(self):
        with patch("download_video.subprocess.run") as run:
            run.return_value.stdout = b"HLS demuxer AVOptions:\n  -allowed_extensions <string>\n"
            self.assertEqual(hls_probe_options("older-ffprobe"), ["-f", "hls", "-allowed_extensions", "ALL"])

    def test_f8_playlist_size_is_ignored_when_a_stream_bitrate_is_unknown(self):
        info = b'{"streams":[{"codec_type":"video","bit_rate":"300000"},{"codec_type":"audio"}],"format":{"bit_rate":"250"}}'
        with patch("download_video.hls_probe_options", return_value=["-f", "hls"]), patch("download_video.subprocess.run") as run:
            run.return_value.stdout = info
            run.return_value.returncode = 0
            self.assertNotIn("tbr", stream_metadata("ffprobe", "http://fixture/media", "HLS"))

    def test_f9_raw_deflate_drains_buffered_output_and_rejects_incomplete_or_oversized_data(self):
        content = b"#EXTM3U\n" + b"x" * (BLOCK - 3)
        encoder = zlib.compressobj(wbits=-zlib.MAX_WBITS)
        wire = encoder.compress(content) + encoder.flush()
        def decode(data, limit):
            response = BytesIO(data)
            response.status = 200
            response.headers = {"Content-Encoding": "deflate", "Content-Length": str(len(data))}
            with manifest_body(response, limit=limit) as decoded:
                return decoded.read()
        self.assertEqual(decode(wire, len(content)), content)
        for malformed in (wire[:-1], wire + b"trailing"):
            with self.assertRaises(ValueError):
                decode(malformed, len(content))
        with self.assertRaises(ManifestTooLarge):
            decode(wire, len(content) - 1)

    def test_only_registered_run_paths_are_served(self):
        with relayed(Candidate("https://example.test/clip.mp4", "MP4")) as url, patch("download_video.open_media") as upstream:
            with self.assertRaises(HTTPError) as caught:
                urlopen(url + "?different=resource", timeout=2)
            self.assertEqual(caught.exception.code, 404)
            caught.exception.close()
            upstream.assert_not_called()

    def test_playlist_rewrite_keeps_signatures_variables_and_byte_ranges(self):
        root = "https://example.test/show/playlist?token=xyz"
        source = b"""#EXTM3U
#EXT-X-DEFINE:QUERYPARAM="token"
#EXT-X-MEDIA:TYPE=AUDIO,GROUP-ID="audio",NAME="Main",URI="audio.m3u8?sig=s%2F%2b&n=1"
#EXT-X-STREAM-INF:BANDWIDTH=200000,RESOLUTION=128x72,AUDIO="audio"
variants/{$token}.m3u8
"""
        with MediaRelay(Candidate(root, "HLS")) as relay:
            def render(url, body, variables):
                output = BytesIO()
                relay.playlist(url, BytesIO(body), variables, output)
                return output.getvalue().decode().splitlines()

            playlist = render(root, source, None)
            variants = {value[:2] for value in relay.resources.values()}
            self.assertIn(("https://example.test/show/audio.m3u8?sig=s%2F%2b&n=1", "HLS"), variants)
            target, kind, variables, _ = relay.resources[urlsplit(playlist[-1]).path]
            self.assertEqual((target, kind), ("https://example.test/show/variants/xyz.m3u8", "HLS"))
            child = b"""#EXTM3U
#EXT-X-DEFINE:IMPORT="token"
#EXT-X-MAP:URI="{$token}.bin",BYTERANGE="32@0"
#EXTINF:2,
#EXT-X-BYTERANGE:128@32
{$token}.bin
#EXT-X-ENDLIST
"""
            rendered = render(target, child, variables)
            self.assertEqual(rendered[1], f'#EXT-X-MAP:URI="{rendered[-2]}",BYTERANGE="32@0"')
            self.assertIn("#EXT-X-BYTERANGE:128@32", rendered)
            self.assertEqual(relay.resources[urlsplit(rendered[-2]).path][0], "https://example.test/show/variants/xyz.bin")
