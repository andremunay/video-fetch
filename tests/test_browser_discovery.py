"""Grouping and Windows browser integration for Step 2."""

import asyncio
from base64 import b64decode, b64encode
import contextlib
import gzip
from importlib.util import find_spec
from io import StringIO
import json
import sys
from pathlib import Path
from shutil import which
from tempfile import TemporaryDirectory
from threading import Event, Thread
from time import monotonic, sleep
import unittest
from unittest.mock import AsyncMock, Mock, patch

from browser_discovery import BrowserDiscoveryError, MAX_MANIFEST_BYTES, ObservedMedia, discover_browser, inspect_response
from step2_fixture import MASTER, PlayerHandler, PlayerServer
from video_fetch import Candidate, SNIFF_BYTES
import browser_discovery
import video_fetch


class GroupingTests(unittest.TestCase):
    def test_image_stream_is_a_master_member_in_either_observation_order(self):
        origin = "https://media.example/"
        master, entry, image, trailer = [origin + name for name in ("master", "images", "signed", "trailer")]
        for master_first in (True, False):
            with self.subTest(master_first=master_first):
                media = ObservedMedia()
                media.manifest(trailer, b"#EXTM3U\n#EXTINF:1,\ntrailer.ts\n")
                body = (b'#EXTM3U\n#EXT-X-DEFINE:NAME="tiles",VALUE="images"\n'
                        b'#EXT-X-IMAGE-STREAM-INF:BANDWIDTH=15000,URI="{$tiles}"\n')
                if master_first:
                    media.manifest(master, body)
                media.redirect(entry, image)
                media.manifest(image, b"#EXTM3U\n#EXT-X-IMAGES-ONLY\n#EXTINF:2,\ntile.jpg\n")
                if not master_first:
                    media.manifest(master, body)
                self.assertCountEqual(media.candidates(), [Candidate(master, "HLS master"), Candidate(trailer, "HLS")])

    def test_hls_relative_paths_preserve_empty_segments(self):
        base = "https://example.test/folder/root"
        media = ObservedMedia()
        media.manifest(base, b'#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=1\ncatalog//./low.m3u8#at\n'
                             b'#EXT-X-MEDIA:TYPE=AUDIO,URI="catalog//tmp/../audio?sig=A#b"\n')
        child = "https://example.test/folder/catalog//low.m3u8"
        media.manifest(child, b'#EXTM3U\n#EXT-X-MAP:URI="init//file.mp4"\nchunk//1.mp4\n')
        single = child.replace("catalog//", "catalog/")
        media.add(Candidate(single, "HLS"))
        self.assertEqual(media.candidates(), [Candidate(base, "HLS master"), Candidate(single, "HLS")])
        self.assertEqual(media.segments, {child.rpartition("/")[0] + "/" + name
                                          for name in ("init//file.mp4", "chunk//1.mp4")})
        self.assertIn(child.replace("low.m3u8", "audio?sig=A"), media.members)
        for reference, expected in (("//cdn.test/v//q", "https://cdn.test/v//q"),
                                    ("?sig=B#t", base + "?sig=B#t"),
                                    ("https:clip.m3u8", "https://example.test/folder/clip.m3u8")):
            self.assertEqual(video_fetch.resolve_url(base, reference), expected)

    def test_master_rotation_requires_common_entry_and_equal_effective_manifest(self):
        media = ObservedMedia()
        origin = "https://example.test"
        body = b"#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=1\nlow\n"
        paths = ("/m?sig=1", "/m?sig=2", "/m?sig=other", "/other/m", "/m?title=2")
        for i, path in enumerate(paths):
            if i != 2:
                media.redirect(origin + "/entry", origin + path)
            media.manifest(origin + path, body.replace(b"low", b"different") if i == 4 else body)
        self.assertCountEqual(media.candidates(), [Candidate(origin + path, "HLS master") for path in paths[1:]])
        media = ObservedMedia()
        for path in paths[:2]:
            media.redirect(origin + "/entry", origin + path)
            media.manifest(origin + path, body.replace(b"#EXT-X-STREAM", b'#EXT-X-DEFINE:QUERYPARAM="sig"\n#EXT-X-STREAM')
                           .replace(b"low", b"low?sig={$sig}"))
        self.assertEqual(len(media.candidates()), 2)

    def test_completed_rendition_reports_keep_one_peer_until_a_master_arrives(self):
        origin = "https://example.test/"
        for order in (("high", "low"), ("low", "high")):
            for reciprocal in (True, False):
                media = ObservedMedia()
                vod = b"#EXTM3U\n#EXTINF:1,\nclip.ts\n#EXT-X-ENDLIST\n"
                media.manifest(origin + "trailer", vod)
                for name in order:
                    other = "high" if name == "low" else "low"
                    report = f'#EXT-X-RENDITION-REPORT:URI="{other}",LAST-MSN=1\n'.encode()
                    media.manifest(origin + name, vod + (report if reciprocal or name == "low" else b""))
                self.assertCountEqual(media.candidates(), [Candidate(origin + "high", "HLS"), Candidate(origin + "trailer", "HLS")])
                media.manifest(origin + "master", b"#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=1\nlow\n")
                self.assertCountEqual(media.candidates(), [Candidate(origin + "master", "HLS master"), Candidate(origin + "trailer", "HLS")])

    def test_empty_path_variant_matches_browser_root_with_exact_signed_query(self):
        media = ObservedMedia()
        master = "https://media.test/show"
        child = "https://variants.test"
        query = "?token=a%2Fb+c&k=1&k=2"
        media.manifest(master, f"#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=1\n{child}:443{query}#play\n".encode())
        for authority, token in ((child, query), (child + ":8443", query), (child, "?token=a/b+c&k=1&k=2")):
            media.add(Candidate(authority + "/" + token, "HLS"))
        self.assertEqual(media.candidates(), [
            Candidate(master, "HLS master"), Candidate(child + ":8443/" + query, "HLS"),
            Candidate(child + "/?token=a/b+c&k=1&k=2", "HLS"),
        ])

    def test_default_ports_group_rendered_labels_master_members_and_redirects(self):
        for scheme, default, other in (("http", 80, 443), ("https", 443, 80)):
            with self.subTest(scheme=scheme):
                origin = f"{scheme}://[::1]"
                explicit = f"{origin}:{default}"
                master = origin + "/master.m3u8"
                path = "/clip%2Fname.mp4?sig=a%2Fb+z"
                media = ObservedMedia()
                media.manifest(master, f"#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=1\n{explicit}{path}\n".encode())
                media.add(Candidate(origin + "/redirected", "HLS"))
                media.redirect(origin + path, origin + "/redirected")
                html = (f'<a href="{explicit}/master.m3u8#play">Feature</a>'
                        f'<a href="{origin}:{other}{path}">Other title</a>'
                        f'<a href="{origin}{path}&amp;v=2">Other edition</a>')
                for candidate in video_fetch.discover(html, origin):
                    media.add(candidate)
                self.assertEqual(media.candidates(), [
                    Candidate(master, "HLS master", "Feature"),
                    Candidate(f"{origin}:{other}{path}", "MP4", "Other title"),
                    Candidate(origin + path + "&v=2", "MP4", "Other edition"),
                ])

    def test_query_apostrophes_group_labels_and_variants_in_either_order(self):
        base = "https://example.test/"
        path = "that's.mp4?k=a'b+%2f&k=second"
        requested = path.replace("a'b", "a%27b")
        distinct = [requested.replace("%2f", "/"), requested.replace("+", "%20"),
                    requested.replace("k=a%27b+%2f&k=second", "k=second&k=a%27b+%2f")]
        for rendered_first in (False, True):
            with self.subTest(rendered_first=rendered_first):
                media = ObservedMedia()
                labeled = Candidate(base + path, "MP4", "Trailer")
                def observe():
                    media.add(Candidate(base + requested, "MP4"), observed=True)
                if rendered_first:
                    media.add(labeled)
                    observe()
                else:
                    observe()
                    media.add(labeled)
                self.assertEqual(media.candidates(), [Candidate(base + requested, "MP4", "Trailer")])
                for other in distinct:
                    media.add(Candidate(base + other, "MP4"))
                media.manifest(base + "master", f"#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=1\n{path}\n".encode())
                self.assertCountEqual(media.candidates(), [Candidate(base + "master", "HLS master"),
                                                           *(Candidate(base + other, "MP4") for other in distinct)])

    def test_local_playlist_variables_in_member_uris(self):
        media = ObservedMedia()
        origin = "https://media.example/"
        master = origin + "master"
        child = origin + "low/index.m3u8"
        media.manifest(master, b'#EXTM3U\n#EXT-X-DEFINE:NAME="level",VALUE="low"\n'
                               b'#EXT-X-DEFINE:VALUE="en,US%2Fcc",NAME="language"\n'
                               b'#EXT-X-MEDIA:TYPE=AUDIO,URI="audio?lang={$language}"\n'
                               b'#EXT-X-I-FRAME-STREAM-INF:BANDWIDTH=1,URI="{$level}/frames"\n'
                               b'#EXT-X-STREAM-INF:BANDWIDTH=1\n{$level}/index.m3u8\n')
        media.manifest(child, b'#EXTM3U\n#EXT-X-DEFINE:NAME="file",VALUE="clip 1"\n'
                              b'#EXT-X-MAP:URI="{$file}-init.mp4"\n#EXT-X-PART:URI="{$file}-part.mp4"\n'
                              b'#EXTINF:1,\n{$file}.mp4\n')
        for path in ("audio?lang=en,US%2Fcc", "low/frames", "low/clip%201-init.mp4",
                     "low/clip%201-part.mp4", "low/clip%201.mp4", "trailer.mp4"):
            media.add(Candidate(origin + path, "MP4" if path.endswith(".mp4") else "HLS"))
        self.assertEqual(media.candidates(), [Candidate(master, "HLS master"), Candidate(origin + "trailer.mp4", "MP4")])

    def test_import_uses_only_referencing_master_in_either_observation_order(self):
        origin = "https://media.example/"
        master, child = origin + "master", origin + "final/child"
        master_body = (b'#EXTM3U\n#EXT-X-DEFINE:NAME="folder",VALUE="assets"\n'
                       b'#EXT-X-STREAM-INF:BANDWIDTH=1\nhttps://media.example:443/start\n')
        child_body = (b'#EXTM3U\n#EXT-X-DEFINE:IMPORT="folder"\n'
                      b'#EXT-X-MAP:URI="{$folder}/init.mp4"\n')
        for order in (("master", "redirect", "child"), ("child", "redirect", "master"),
                      ("child", "master", "redirect")):
            with self.subTest(order=order):
                media = ObservedMedia()
                for folder in ("assets", "unrelated"):
                    media.add(Candidate(origin + "final/" + folder + "/init.mp4", "MP4"))
                other = origin + "trailer"
                media.manifest(other, master_body.replace(b"assets", b"unrelated").replace(b"/start", b"/teaser"))
                for event in order:
                    if event == "master":
                        media.manifest(master, master_body)
                    elif event == "redirect":
                        media.redirect(origin + "start", child)
                    else:
                        media.manifest(child, child_body)
                self.assertCountEqual(media.candidates(), [
                    Candidate(master, "HLS master"), Candidate(other, "HLS master"),
                    Candidate(origin + "final/unrelated/init.mp4", "MP4"),
                ])
                self.assertIn(origin + "final/assets/init.mp4", media.segments)

    def test_import_cannot_combine_variables_from_different_parents(self):
        media = ObservedMedia()
        origin = "https://media.example/"
        for name in ("folder", "file"):
            body = (f'#EXTM3U\n#EXT-X-DEFINE:NAME="{name}",VALUE="assets"\n'
                    '#EXT-X-MEDIA:TYPE=AUDIO,URI="child"\n')
            media.manifest(origin + name, body.encode())
        media.manifest(origin + "child", b'#EXTM3U\n#EXT-X-DEFINE:IMPORT="folder"\n#EXT-X-DEFINE:IMPORT="file"\n'
                       b'#EXT-X-MAP:URI="{$folder}/{$file}.mp4"\n#EXTINF:1,\n{$folder}/full.mp4\n')
        self.assertEqual(media.segments, {origin + "assets/full.mp4"})

    def test_rotating_redirects_group_signed_renditions_and_imported_segments(self):
        origin = "https://media.test/"
        master, entry, relay = [origin + name for name in ("master", "variant", "relay")]
        signed = [origin + "variant.m3u8?sig=" + token for token in ("1", "2", "other")]
        master_body = (b'#EXTM3U\n#EXT-X-DEFINE:NAME="prefix",VALUE="init"\n'
                       b'#EXT-X-STREAM-INF:BANDWIDTH=1\nvariant\n')
        child_body = (b'#EXTM3U\n#EXT-X-DEFINE:IMPORT="prefix"\n#EXT-X-DEFINE:QUERYPARAM="sig"\n'
                      b'#EXT-X-MAP:URI="{$prefix}.mp4?sig={$sig}"\n')
        for order in ("master-first", "master-last"):
            with self.subTest(order=order):
                media = ObservedMedia()
                if order == "master-first":
                    media.manifest(master, master_body)
                for url in signed:
                    media.manifest(url, child_body)
                    media.add(Candidate(url.replace("variant.m3u8", "init.mp4"), "MP4"))
                # Requests observed at different times can create a cycle.
                media.redirect(relay, signed[0])
                media.redirect(entry, relay)
                media.redirect(relay, entry)
                media.redirect(relay, signed[1])
                if order == "master-last":
                    media.manifest(master, master_body)
                self.assertCountEqual(media.candidates(), [
                    Candidate(master, "HLS master"), Candidate(signed[2], "HLS"),
                    Candidate(origin + "init.mp4?sig=other", "MP4"),
                ])
                self.assertEqual(media.segments, {origin + "init.mp4?sig=1", origin + "init.mp4?sig=2"})

    def test_imports_obey_substitution_budget_and_invalid_declarations(self):
        origin = "https://media.example/"
        master = (b'#EXTM3U\n#EXT-X-DEFINE:NAME="x",VALUE="abcdefgh"\n'
                  b'#EXT-X-STREAM-INF:BANDWIDTH=1\nchild\n')
        child = b'#EXTM3U\n#EXT-X-DEFINE:IMPORT="x"\n' + b'{$x}' * 9 + b'\nordinary\n'
        with patch.object(browser_discovery, "MAX_MANIFEST_BYTES", 64):
            for body, expected in ((child, {origin + "ordinary"}), (child + b'#EXT-X-DEFINE:IMPORT="x"\n', set())):
                with self.subTest(body=body):
                    media = ObservedMedia()
                    media.manifest(origin + "child", body)
                    media.manifest(origin + "master", master)
                    self.assertEqual(media.segments, expected)

    def test_unresolved_variables_do_not_create_member_urls(self):
        media = ObservedMedia()
        origin = "https://media.example/"
        media.manifest(origin + "first", b'#EXTM3U\n#EXT-X-DEFINE:NAME="level",VALUE="low"\n')
        media.manifest(origin + "second", b'#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=1\n{$level}/child\n'
                                          b'#EXT-X-DEFINE:NAME="level",VALUE="other"\n')
        self.assertEqual(media.members, set())

    def test_queryparam_uses_percent_decoded_value_and_preserves_literal_plus(self):
        media = ObservedMedia()
        origin = "https://media.example/"
        master = origin + "master?level=low%2Fhd+sd&level=other"
        media.manifest(master, b'#EXTM3U\n#EXT-X-DEFINE:QUERYPARAM="level"\n'
                               b'#EXT-X-STREAM-INF:BANDWIDTH=1\n{$level}/child\n')
        for path in ("low/hd+sd/child", "other/child"):
            media.add(Candidate(origin + path, "HLS"))
        self.assertEqual(media.candidates(), [Candidate(master, "HLS master"), Candidate(origin + "other/child", "HLS")])

    def test_missing_or_invalid_queryparam_does_not_create_member_urls(self):
        for query in ("another=low", "level", "level=lo%22w", "level=lo%0Dw", "level=lo%0Aw"):
            with self.subTest(query=query):
                media = ObservedMedia()
                media.manifest("https://media.example/master?" + query, b'#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=1\nfirst\n'
                               b'#EXT-X-DEFINE:QUERYPARAM="level"\n'
                               b'#EXT-X-STREAM-INF:BANDWIDTH=1\n{$level}/child\n')
                self.assertEqual(media.members, set())

    def test_duplicate_variable_declaration_does_not_group_members(self):
        media = ObservedMedia()
        media.manifest("https://media.example/master?level=low", b'#EXTM3U\n#EXT-X-DEFINE:QUERYPARAM="level"\n'
                       b'#EXT-X-STREAM-INF:BANDWIDTH=1\n{$level}/child\n#EXT-X-DEFINE:NAME="level",VALUE="other"\n')
        self.assertEqual(media.members, set())

    def test_substitution_stays_bounded_for_repeated_references(self):
        with patch.object(browser_discovery, "MAX_MANIFEST_BYTES", 64):
            for definition in (b'NAME="x",VALUE="abcdefgh"', b'QUERYPARAM="x"'):
                with self.subTest(definition=definition):
                    media = ObservedMedia()
                    media.manifest("https://media.example/master?x=abcdefgh", b'#EXTM3U\n#EXT-X-DEFINE:' + definition
                                   + b'\n#EXT-X-STREAM-INF:BANDWIDTH=1\n' + b'{$x}' * 9
                                   + b'\n#EXT-X-STREAM-INF:BANDWIDTH=1\nordinary\n')
                    self.assertEqual(media.members, {"https://media.example/ordinary"})

    def test_redirected_variants_audio_iframe_and_fragments_belong_to_master(self):
        media = ObservedMedia()
        origin = "https://media.example/"
        master = origin + "redirect/master?token=A"
        child = origin + "quality/low?token=B"
        media.redirect(origin + "start", master)
        media.redirect(origin + "redirect/low", child)
        media.add(Candidate(origin + "start#t=2", "HLS", "Main feature"))
        media.add(Candidate(origin + "other", "HLS", "Second title"))
        media.manifest(child, b'#EXTM3U\n#EXT-X-MAP:URI="../init.mp4#map"\npart.mp4\n')
        media.manifest(master, b'#EXTM3U\n#EXT-X-MEDIA:TYPE=AUDIO,GROUP-ID="au",URI="audio"\n'
                               b'#EXT-X-I-FRAME-STREAM-INF:BANDWIDTH=25,URI="thumbs"\n'
                               b'#EXT-X-STREAM-INF:BANDWIDTH=100,AUDIO="au"\nlow#rendition\n')
        for part in ("redirect/low", "redirect/audio", "redirect/thumbs", "init.mp4", "quality/part.mp4"):
            media.add(Candidate(origin + part, "MP4" if part.endswith(".mp4") else "HLS"))
        self.assertEqual(media.candidates(), [
            Candidate(master, "HLS master", "Main feature"), Candidate(origin + "other", "HLS", "Second title"),
        ])

    def test_large_binary_mp4_does_not_require_copying_body_and_html_is_ignored(self):
        for mime, expected in (("application/octet-stream", True), ("text/html", False)):
            with self.subTest(mime=mime):
                media = ObservedMedia()
                response = Mock(ok=True, url="https://media.example/movie.mp4",
                                headers={"content-length": str(MAX_MANIFEST_BYTES + 1), "content-type": mime})
                response.request.redirected_from = None
                response.body = AsyncMock()
                asyncio.run(inspect_response(response, media))
                self.assertEqual(bool(media.candidates()), expected)
                response.body.assert_not_awaited()

    def test_only_successful_rotating_destinations_compete_for_rendered_label(self):
        entry = "https://media.test/clip.mp4"
        missing = entry + "?missing"
        for valid, failures_first in ((entry, True), (entry, False), (entry + "?ok", True), (entry + "?ok", False)):
            media = ObservedMedia()
            def terminal(url, ok):
                response = Mock(url=url, ok=ok, status=200 if ok else 404, headers={"content-type": "video/mp4"})
                response.request.redirected_from = None if url == entry else Mock(url=entry, redirected_from=None)
                asyncio.run(inspect_response(response, media))
            if failures_first:
                terminal(missing, False)
            media.add(Candidate(entry, "MP4", "Full movie"))
            terminal(valid, True)
            if not failures_first:
                terminal(missing, False)
            self.assertEqual(media.candidates(), [Candidate(valid, "MP4", "Full movie")])

    def test_generic_redirect_fallback_requires_uninspected_success(self):
        entry, final = "https://media.test/clip.mp4", "https://media.test/ticket"
        for method, opaque, body, expected in (("GET", True, b"", False), ("GET", False, b'{"error":1}', False),
                                               ("HEAD", True, b"", True), ("GET", True, b"opaque", True)):
            for rendered_first in (True, False):
                with self.subTest(method=method, opaque=opaque, body=body, rendered_first=rendered_first):
                    media = ObservedMedia()
                    link = Candidate(entry, "MP4", "Full movie")
                    if rendered_first:
                        media.add(link)
                    response = Mock(url=final, ok=True, status=200, from_service_worker=opaque,
                                    headers={"content-type": "application/octet-stream", "content-length": str(len(body))})
                    response.request.method = method
                    response.request.redirected_from = Mock(url=entry, redirected_from=None)
                    response.finished = AsyncMock()
                    response.request.sizes = AsyncMock(return_value={"responseBodySize": len(body)})
                    response.body = AsyncMock(return_value=body)
                    asyncio.run(inspect_response(response, media))
                    if not rendered_first:
                        media.add(link)
                    self.assertEqual(media.candidates(), [link] if expected else [])

    def test_worker_raw_body_requires_exact_size_and_decoded_text_is_bounded(self):
        decode = browser_discovery.decode_worker_body
        raw = {"body": b64encode(b"abc").decode(), "base64Encoded": True}
        self.assertEqual(decode(raw, 3), b"abc")
        self.assertIsNone(decode(raw, 2))
        self.assertIsNone(decode(raw, 4))
        text = {"body": "café", "base64Encoded": False}
        self.assertEqual(decode(text, 4), b"caf\xc3\xa9")
        self.assertIsNone(decode(text, MAX_MANIFEST_BYTES + 1))
        with patch.object(browser_discovery, "MAX_MANIFEST_BYTES", 4):
            self.assertIsNone(decode(text, 4))

    def test_small_identity_ranges_only_inspect_prefix_and_preserve_typed_media(self):
        prefix = b"\x00\x00\x00\x18ftypisom".ljust(100, b"\0")
        tail = b"<?xpacket".ljust(100, b"\0")
        url = "https://media.test/feature"
        def receive(media, body, span, mime="application/octet-stream"):
            response = Mock(url=url, ok=True, status=206, from_service_worker=False,
                            headers={"content-type": mime, "content-length": str(len(body)), "content-range": span})
            response.request.redirected_from = None
            response.finished = AsyncMock()
            response.request.sizes = AsyncMock(return_value={"responseBodySize": len(body)})
            response.body = AsyncMock(return_value=body)
            asyncio.run(inspect_response(response, media))
            return response.body.await_count
        for prefix_first in (True, False):
            media = ObservedMedia()
            ranges = [(prefix, "bytes 0-99/5000", 1), (tail, "bytes 4900-4999/5000", 0)]
            for body, span, reads in ranges if prefix_first else reversed(ranges):
                self.assertEqual(receive(media, body, span), reads)
            self.assertEqual(media.candidates(), [Candidate(url, "MP4")])
        for span in ("", "bytes */5000", "bytes 0-100/20"):
            media = ObservedMedia()
            self.assertEqual(receive(media, prefix, span), 0)
            self.assertEqual(media.candidates(), [])
            self.assertEqual(receive(media, tail, span, "video/mp4"), 0)
            self.assertEqual(media.candidates(), [Candidate(url, "MP4")])
        body = b"#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=1\n/independent"
        for total, child_hidden in ((str(len(body)), True), ("*", False), ("5000", False)):
            media = ObservedMedia()
            media.add(Candidate("https://media.test/independent", "HLS"))
            receive(media, body, f"bytes 0-{len(body)-1}/{total}")
            self.assertEqual("https://media.test/independent" in media.members, child_hidden)

    def test_known_segments_skip_body_but_child_playlist_is_parsed(self):
        media = ObservedMedia()
        master = "https://media.example/master"
        media.manifest(master, b"#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=1\nchild\n")
        def response(name, body):
            item = Mock(ok=True, from_service_worker=False, url="https://media.example/" + name, headers={
                "content-type": "application/octet-stream", "content-length": str(len(body)),
            })
            item.request.redirected_from = None
            item.finished = AsyncMock()
            item.request.sizes = AsyncMock(return_value={"responseBodySize": len(body)})
            item.body = AsyncMock(return_value=body)
            return item
        child = response("child", b'#EXTM3U\n#EXT-X-MAP:URI="init"\npart.ts\n')
        asyncio.run(inspect_response(child, media))
        child.body.assert_awaited_once()
        for name in ("part.ts", "init"):
            segment = response(name, b"\0\0\0\x18ftypisom")
            asyncio.run(inspect_response(segment, media))
            segment.finished.assert_not_awaited()
            segment.body.assert_not_awaited()
        trailer = response("trailer", b"\0\0\0\x18ftypisom")
        asyncio.run(inspect_response(trailer, media))
        self.assertEqual(media.candidates(), [Candidate(master, "HLS master"), Candidate(trailer.url, "MP4")])


class NativeHandoffTests(unittest.IsolatedAsyncioTestCase):
    async def test_abandoned_readers_detach_while_claimed_handoff_finishes(self):
        from collections import defaultdict
        sessions = []
        active, resume = asyncio.Event(), asyncio.Event()
        media, samples, pending = ObservedMedia(), {}, set()
        url = "https://media.test/clip"
        prefix = b"\0\0\0\x18ftypisom"

        class Session:
            def __init__(self):
                self.listeners = defaultdict(list)
                self.detached = asyncio.Event()
                self.detach_count = 0
                sessions.append(self)

            def on(self, name, handler):
                self.listeners[name].append(handler)

            def remove_listener(self, name, handler):
                self.listeners[name].remove(handler)

            def emit(self, name, event):
                for handler in list(self.listeners[name]):
                    handler(event)

            async def detach(self):
                self.detach_count += 1
                self.detached.set()

            async def send(self, method, params=None):
                if method == "Target.getTargetInfo":
                    return {"targetInfo": {"targetId": "page"}}
                if method == "Fetch.fulfillRequest" and params["requestId"] == "rejected":
                    raise RuntimeError("interception already cancelled")
                if method == "Network.emulateNetworkConditionsByRule":
                    active.set()
                    await resume.wait()
                    self.emit("Network.requestWillBeSentExtraInfo",
                              {"requestId": "net-successor", "appliedNetworkConditionsId": "pace"})
                    return {"ruleIds": ["pace"]}
                if method == "Fetch.continueRequest" and params.get("interceptResponse"):
                    pause(params["requestId"], responseStatusCode=200, responseHeaders=[
                        {"name": "Content-Length", "value": str(MAX_MANIFEST_BYTES + 1)}])
                if method == "Network.streamResourceContent":
                    return {"bufferedData": b64encode(prefix).decode()}

        def pause(name, *, headers=None, **event):
            before = set(pending)
            sessions[0].emit("Fetch.requestPaused", {"requestId": name, "networkId": "net-" + name,
                             "request": {"method": "GET", "url": url, "headers": headers or {}}, **event})
            task, = pending - before
            return task

        async def handoff(name):
            # A claimed reader has the extra listener for its synthetic redirect.
            before = {s for s in sessions if len(s.listeners["Network.loadingFailed"]) == 2}
            await pause(name)
            after = {s for s in sessions if len(s.listeners["Network.loadingFailed"]) == 2}
            reader, = after - before
            return reader

        context = Mock(new_cdp_session=AsyncMock(side_effect=lambda frame: Session()))
        loop = asyncio.get_running_loop()
        call_later = loop.call_later
        expiries = {}
        def capture_expiry(delay, callback, *args, **kwargs):
            if len(args) == 1 and isinstance(args[0], str):
                self.assertEqual(delay, browser_discovery.REQUEST_GRACE)
                expiries[args[0]] = callback
                return asyncio.Handle(callback, args, loop)
            return call_later(delay, callback, *args, **kwargs)
        with patch.object(loop, "call_later", capture_expiry):
            await browser_discovery.observe_native(context, object(), media, samples, pending, RuntimeError, set())
            kept = await handoff("keep")
            successor = pause("successor", redirectedRequestId="keep")
            await asyncio.wait_for(active.wait(), 5)
            expired = [await handoff("abandoned-" + str(i)) for i in range(3)]
            ineligible = await handoff("skip")
            await pause("tail", redirectedRequestId="skip", headers={"Range": "bytes=100-"})
            failed = await handoff("fail")
            failed.emit("Network.loadingFailed", {"requestId": "net-fail"})
            await pause("rejected")
            # Deliver outstanding expiries, including a stale notification for
            # the reader now held by the active successor.
            for interception, callback in expiries.items():
                callback(interception)
            await asyncio.wait_for(asyncio.gather(*(s.detached.wait() for s in [*expired, ineligible, failed])), 5)
            self.assertFalse(kept.detached.is_set())
            resume.set()
            await successor
            self.assertEqual(await samples[(url, "")].popleft(), {"data": b64encode(prefix).decode(), "complete": False})
            # Six abandoned readers and one successful handoff detached once.
            # The two prepared readers stay available.
            self.assertEqual(sum(s.detach_count for s in sessions), 7)
            self.assertEqual(sum(not s.detached.is_set() for s in sessions[1:]), 2)


class RegressionHandler(PlayerHandler):
    def do_GET(self):
        route = self.server.routes.get(self.path)
        if route is None:
            return super().do_GET()
        self.server.requests.append(self.path)
        if callable(route):
            return route(self)
        mime, body = route
        self.reply(mime, body)

    do_POST = do_GET

    def reply(self, mime, body, **headers):
        self.send_response(200)
        for key, value in {"Content-Type": mime, "Content-Length": str(len(body)), **headers}.items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(body)


@unittest.skipUnless(sys.platform == "win32" and find_spec("playwright"), "Requires Windows and Playwright")
class DriverOwnershipTests(unittest.TestCase):
    def test_late_spawn_is_reaped_and_an_unrelated_driver_survives(self):
        from playwright import async_api
        async def check():
            loop = asyncio.get_running_loop()
            spawn = loop.subprocess_exec
            entered, release = asyncio.Event(), asyncio.Event()
            late = None
            async def delay_driver(factory, program, *args, **kwargs):
                nonlocal late
                if "run-driver" not in args or program == sys.executable:
                    return await spawn(factory, program, *args, **kwargs)
                async def launch():
                    await release.wait()
                    return await spawn(factory, program, *args, **kwargs)
                late = asyncio.create_task(launch())
                entered.set()
                await asyncio.wait([late])
                return late.result()
            # Hold a real driver spawn below the observer. Its protocol will
            # connect only after its cancelled startup has left the scan.
            with patch.object(loop, "subprocess_exec", delay_driver):
                scan = asyncio.create_task(browser_discovery.browser_session(
                    "http://127.0.0.1/", Path("unused.dump"), 10, async_api))
                await asyncio.wait_for(entered.wait(), 2)
                unrelated = await asyncio.create_subprocess_exec(sys.executable, "-c",
                    "import sys; sys.stdin.read()", "run-driver", stdin=asyncio.subprocess.PIPE)
                try:
                    scan.cancel()
                    with self.assertRaises(asyncio.CancelledError):
                        await scan
                    self.assertIs(loop.subprocess_exec, delay_driver)
                    release.set()
                    transport, protocol = await asyncio.wait_for(late, 2)
                    process = asyncio.subprocess.Process(transport, protocol, loop)
                    try:
                        await asyncio.wait_for(process.wait(), 2)
                        self.assertIsNone(unrelated.returncode)
                    finally:
                        transport.close()
                finally:
                    unrelated.stdin.close()
                    await asyncio.wait_for(unrelated.wait(), 2)
        asyncio.run(check())

    def test_cancel_or_timeout_during_stalled_handshake_terminates_real_driver(self):
        import ctypes
        from ctypes import wintypes
        from playwright import async_api
        windows = ctypes.WinDLL("kernel32", use_last_error=True)
        windows.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
        windows.OpenProcess.restype = wintypes.HANDLE
        windows.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
        windows.CloseHandle.argtypes = (wintypes.HANDLE,)

        async def check(cancel):
            spawn = asyncio.create_subprocess_exec
            started = asyncio.Event()
            expire = asyncio.Event()
            budget = 60
            wait_for = asyncio.wait_for
            handle = None
            async def controlled_deadline(awaitable, timeout):
                if cancel or timeout != budget:
                    return await wait_for(awaitable, timeout)
                scan = asyncio.create_task(awaitable)
                try:
                    await expire.wait()
                    return await wait_for(scan, 0)
                finally:
                    if not scan.done():
                        scan.cancel()
                        await asyncio.gather(scan, return_exceptions=True)
            async def withhold_handshake(*args, **kwargs):
                nonlocal handle
                proc = await spawn(*args, **kwargs)
                if "run-driver" in args:
                    # Hold the initialization message at the pipe. The real
                    # Playwright process remains alive, waiting for commands.
                    proc.stdin.write = lambda data: None
                    handle = windows.OpenProcess(0x00100000, False, proc.pid)
                    started.set()
                return proc
            with patch.object(asyncio, "create_subprocess_exec", withhold_handshake), \
                 patch.object(asyncio, "wait_for", controlled_deadline):
                task = asyncio.create_task(browser_discovery.browser_session(
                    "http://127.0.0.1/", Path("unused.dump"), budget, async_api))
                try:
                    await wait_for(started.wait(), 30)
                    self.assertTrue(handle)
                    self.assertEqual(windows.WaitForSingleObject(handle, 0), 258)
                    if cancel:
                        task.cancel()
                        with self.assertRaises(asyncio.CancelledError):
                            await task
                    else:
                        expire.set()
                        with self.assertRaisesRegex(BrowserDiscoveryError, "starting the Playwright driver"):
                            await task
                    self.assertEqual(windows.WaitForSingleObject(handle, 0), 0)
                finally:
                    if not task.done():
                        task.cancel()
                        await asyncio.gather(task, return_exceptions=True)
                    if handle:
                        windows.CloseHandle(handle)
        for cancel in (True, False):
            with self.subTest(cancel=cancel):
                asyncio.run(check(cancel))


@unittest.skipUnless(find_spec("playwright") and which("ffmpeg"), "Requires Playwright Chromium and FFmpeg")
class BrowserPlayerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.assets = TemporaryDirectory()
        cls.addClassCleanup(cls.assets.cleanup)
        cls.server = PlayerServer(cls.assets.name)
        assets = Path(cls.assets.name)
        cls.movie = ((assets / "init.mp4").read_bytes() + (assets / "index0.m4s").read_bytes()
                     + (MAX_MANIFEST_BYTES + 8).to_bytes(4) + b"free" + bytes(MAX_MANIFEST_BYTES))
        cls.server.RequestHandlerClass = RegressionHandler
        cls.addClassCleanup(cls.server.server_close)
        thread = Thread(target=cls.server.serve_forever, daemon=True)
        thread.start()
        cls.addClassCleanup(thread.join)
        cls.addClassCleanup(cls.server.shutdown)
        cls.origin = f"http://127.0.0.1:{cls.server.server_port}"

    def setUp(self):
        self.server.requests.clear()
        self.server.routes = {}
        output = TemporaryDirectory()
        self.addCleanup(output.cleanup)
        self.rendered = Path(output.name) / "rendered.dump"

    def scan(self, path, timeout=12):
        with contextlib.redirect_stdout(StringIO()):
            try:
                return discover_browser(self.origin + path, self.rendered, timeout=timeout)
            except BrowserDiscoveryError as error:
                if "Chromium is missing" in str(error):
                    self.skipTest(str(error))
                raise

    def test_play_returns_issued_master_after_real_embedded_video_starts(self):
        self.assertEqual(self.scan("/watch"), [Candidate(self.origin + self.server.master, "HLS master")])
        self.assertIn('data-player="playing"', self.rendered.read_text(encoding="utf-8"))
        self.assertEqual(
            [path for path in self.server.requests if path != "/favicon.ico"],
            ["/watch", "/frame", "/on-load", "/play", self.server.master, "/stream/low/index.m3u8",
             "/stream/low/init.mp4", "/stream/low/index0.m4s"],
        )

    def test_play_keyboard_hint_and_video_titles_with_custom_label_fallback(self):
        # Sample title credit: Big Buck Bunny © 2008 Blender Foundation, CC BY 3.0 (docs/product.md).
        self.page("""<button>Play (k)</button><button>Play video: Big Buck Bunny</button>
            <div title="Play (K)">Start</div><div aria-label="Play video: Short film">Start</div>
            <button>Play settings</button><script>
            document.querySelectorAll('button,div').forEach((control, i) => {
                control.onclick = () => fetch('/item' + i);
            });</script>""")
        for i in range(5):
            self.server.routes[f"/item{i}"] = ("application/octet-stream", MASTER)
        self.assertCountEqual(self.scan("/case", timeout=16), [Candidate(self.origin + f"/item{i}", "HLS master")
                                                               for i in range(4)])
        self.assertEqual([self.server.requests.count(f"/item{i}") for i in range(5)], [1, 1, 1, 1, 0])

    def test_rendered_redirect_candidates_require_media_at_destination(self):
        self.page("""<body><script>
            for (const name of ['blocked', 'empty', 'direct-404', 'redirect-404', 'valid', 'unrequested']) {
                const a = document.createElement('a');
                a.href = '/' + name + '.m3u8'; a.textContent = name; document.body.append(a);
                if (name !== 'unrequested') fetch(a.href);
            }
            </script></body>""")
        for name in ("blocked", "empty", "valid", "redirect-404"):
            def redirect(handler, target="/" + name):
                handler.send_response(302)
                handler.send_header("Location", target)
                handler.end_headers()
            self.server.routes[f"/{name}.m3u8"] = redirect
        self.server.routes["/blocked"] = ("text/html", b"<h1>Denied</h1>")
        self.server.routes["/empty"] = ("application/octet-stream", b"")
        self.server.routes["/direct-404.m3u8"] = self.server.routes["/redirect-404"] = lambda h: h.send_error(404)
        self.server.routes["/valid"] = ("application/octet-stream", MASTER)
        self.assertCountEqual(self.scan("/case"), [Candidate(self.origin + "/valid", "HLS master", "valid"),
                                                   Candidate(self.origin + "/unrequested.m3u8", "HLS", "unrequested")])

    def test_service_worker_prefetch_keeps_opaque_redirect_entry_and_label(self):
        self.page("""<body><script>
            navigator.serviceWorker.onmessage = () => {
                const a = document.createElement('a');
                a.href = '/dl/clip.mp4'; a.textContent = 'Full feature'; document.body.append(a);
            };
            navigator.serviceWorker.register('/sw.js').then(() => navigator.serviceWorker.ready)
                .then(registration => registration.active.postMessage('prefetch'));
            </script></body>""")
        self.server.routes["/sw.js"] = ("text/javascript", b"""
            onmessage = e => e.waitUntil(fetch('/dl/clip.mp4').then(r => r.blob()).then(() => e.source.postMessage('ready')));
            """)
        def redirect(handler):
            handler.send_response(302)
            handler.send_header("Location", "/signed?ticket=once")
            handler.end_headers()
        self.server.routes["/dl/clip.mp4"] = redirect
        self.server.routes["/signed?ticket=once"] = ("application/octet-stream", self.movie)
        self.assertEqual(self.scan("/case"), [Candidate(self.origin + "/dl/clip.mp4", "MP4", "Full feature")])
        self.assertEqual(self.server.requests.count("/signed?ticket=once"), 1)

    def test_load_time_network_response_and_independent_rendered_frame_link(self):
        self.assertCountEqual(self.scan("/auto"), [
            Candidate(self.origin + self.server.master, "HLS master"),
            Candidate(self.origin + "/catalog/trailer.m3u8", "HLS", "Independent trailer"),
        ])
        self.assertIn("/startup", self.server.requests)
        self.assertIn('data-player="playing"', self.rendered.read_text(encoding="utf-8"))
        self.assertNotIn("/unexpected-click", self.server.requests)

    def page(self, html, path="/case"):
        self.server.routes[path] = ("text/html; charset=utf-8", html.encode("utf-8"))

    def test_unmounted_feature_and_multitarget_control_beside_playing_trailer(self):
        self.page("""<main><section><video id="trailer" muted autoplay loop></video></section>
            <section><button aria-controls="captions  trailer" onclick="fetch('/wrong')">Play</button></section>
            <section><button onclick="fetch('/startup')">Play video</button></section>
            <div id="captions"></div></main><script>
            document.querySelector('video').src = '/trailer';</script>""")
        self.server.routes["/trailer"] = ("video/mp4", self.movie)
        self.assertCountEqual(self.scan("/case"), [Candidate(self.origin + "/trailer", "MP4"),
                                                   Candidate(self.origin + self.server.master, "HLS master")])
        self.assertNotIn("/wrong", self.server.requests)
        self.assertEqual(self.server.requests.count("/startup"), 1)

        self.server.requests.clear()
        self.page("""<main><video muted autoplay loop></video>
            <button onclick="fetch('/startup')">Play movie</button></main><script>
            document.querySelector('video').src = '/trailer';</script>""")
        self.assertCountEqual(self.scan("/case"), [Candidate(self.origin + "/trailer", "MP4"),
                                                   Candidate(self.origin + self.server.master, "HLS master")])
        self.assertEqual(self.server.requests.count("/startup"), 1)

    def test_independent_preview_between_ineffective_click_and_retry(self):
        self.page("""<button>Play</button><script>
            let tries = 0;
            document.querySelector('button').onclick = () => {
                fetch('/attempt');
                if (++tries === 2) fetch('/startup');
            };
            setTimeout(() => fetch('/preview'), 1700);
            </script>""")
        self.server.routes["/attempt"] = ("text/plain", b"ok")
        self.server.routes["/preview"] = ("application/octet-stream", MASTER)
        self.assertCountEqual(self.scan("/case"), [Candidate(self.origin + "/preview", "HLS master"),
                                                   Candidate(self.origin + self.server.master, "HLS master")])
        self.assertEqual(self.server.requests.count("/attempt"), 2)

    def test_outside_subscriber_to_play_warmup_cannot_settle_the_feature(self):
        self.page("""<button>Play</button><script>
            let warmup;
            const outside = setInterval(() => {
                if (warmup) { clearInterval(outside); warmup.then(() => fetch('/preview')); }
            }, 25);
            document.querySelector('button').onclick = () => {
                if (!warmup) warmup = fetch('/warmup');
                else fetch('/startup');
            };
        </script>""")
        def warmup(handler):
            sleep(0.3)
            handler.reply("text/plain", b"ready")
        self.server.routes["/warmup"] = warmup
        self.server.routes["/preview"] = ("application/octet-stream", MASTER)
        self.assertCountEqual(self.scan("/case"), [Candidate(self.origin + "/preview", "HLS master"),
                                                   Candidate(self.origin + self.server.master, "HLS master")])
        self.assertEqual([self.server.requests.count(path) for path in ("/preview", "/warmup", "/startup")], [1, 1, 1])

    def test_removed_control_cannot_claim_late_automatic_master(self):
        self.page("""<button onclick="this.remove()">Play</button><script>
            setTimeout(() => fetch('/preview'), 5500);
            setTimeout(() => {
                const button = document.createElement('button');
                button.textContent = 'Play video';
                button.onclick = () => fetch('/startup');
                document.body.append(button);
            }, 7300);
            </script>""")
        self.server.routes["/preview"] = ("application/octet-stream", MASTER)
        self.assertCountEqual(self.scan("/case", timeout=14), [Candidate(self.origin + "/preview", "HLS master"),
                                                              Candidate(self.origin + self.server.master, "HLS master")])

    def test_preexisting_readiness_subscribers_cannot_claim_play_warmup(self):
        self.server.routes["/warmup"] = ("text/plain", b"ready")
        self.server.routes["/preview"] = ("application/octet-stream", MASTER)
        for subscriber in ("ready.then(() => fetch('/preview'))",
                           "(async () => { await ready; await fetch('/preview'); })()"):
            with self.subTest(subscriber=subscriber):
                self.server.requests.clear()
                self.page("""<button>Play</button><script>
                    let signal, tried = false;
                    const ready = new Promise(resolve => signal = resolve);
                    SUBSCRIBE;
                    document.querySelector('button').onclick = () => {
                        if (!tried) { tried = true; fetch('/warmup').then(signal); }
                        else fetch('/startup');
                    };
                </script>""".replace("SUBSCRIBE", subscriber))
                self.assertCountEqual(self.scan("/case"), [Candidate(self.origin + "/preview", "HLS master"),
                                                           Candidate(self.origin + self.server.master, "HLS master")])
                self.assertEqual([self.server.requests.count(p) for p in ("/preview", "/warmup", "/startup")], [1, 1, 1])

    def test_delayed_canvas_start_finishes_before_any_toggle_or_discovery_deadline(self):
        self.page("""<canvas></canvas><button>Play</button><script>
            let timer;
            document.querySelector('button').onclick = () => {
                fetch('/attempt');
                if (timer) clearTimeout(timer);
                else timer = setTimeout(() => fetch('/startup'), 2300);
            };</script>""")
        self.server.routes["/attempt"] = ("text/plain", b"ok")
        start = monotonic()
        self.assertEqual(self.scan("/case", timeout=15), [Candidate(self.origin + self.server.master, "HLS master")])
        self.assertLess(monotonic() - start, 12)
        self.assertEqual(self.server.requests.count("/attempt"), 1)

    def test_no_media_control_has_finite_retries(self):
        self.page("""<button onclick="fetch('/attempt')">Play</button>""")
        self.server.routes["/attempt"] = ("text/plain", b"ok")
        with (patch.object(browser_discovery, "REQUEST_GRACE", 0.2), patch.object(browser_discovery, "PLAY_RETRY", 0.1),
              self.assertRaisesRegex(BrowserDiscoveryError, "No HLS or MP4")):
            self.scan("/case", timeout=6)
        self.assertEqual(self.server.requests.count("/attempt"), browser_discovery.MAX_PLAY_ATTEMPTS)

    def test_compressed_generic_iframe_navigation_is_never_replayed(self):
        seen = []
        def status(handler):
            seen.append((handler.headers.get("Cookie"), handler.headers.get("Range")))
            handler.reply("text/plain", gzip.compress(b"ok"), **{"Content-Encoding": "gzip"})
        self.server.routes["/status"] = status
        self.page("""<iframe></iframe><script>document.cookie = 'ticket=issued';
            document.querySelector('iframe').src = '/status'; fetch('/startup');</script>""")
        self.assertEqual(self.scan("/case"), [Candidate(self.origin + self.server.master, "HLS master")])
        self.assertEqual(seen, [("ticket=issued", None)])

    def test_oversize_decoded_manifest_groups_only_complete_member_lines(self):
        prefix = b"#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=1\nchild\n#"
        tail = b"\n#EXT-X-STREAM-INF:BANDWIDTH=2\nindependent"
        master = prefix + b"x" * (MAX_MANIFEST_BYTES - len(prefix) - len(tail)) + tail + b"-rendition\n"
        self.server.routes["/large-master"] = lambda handler: handler.reply(
            "application/octet-stream", gzip.compress(master), **{"Content-Encoding": "gzip"})
        for path in ("/child", "/independent"):
            self.server.routes[path] = ("application/octet-stream", b"#EXTM3U\n#EXTINF:1,\npart.ts\n")
        self.page("""<script>fetch('/large-master'); fetch('/child'); fetch('/independent');</script>""")
        self.assertCountEqual(self.scan("/case"), [Candidate(self.origin + "/large-master", "HLS master"),
                                                   Candidate(self.origin + "/independent", "HLS")])
        self.page("""<body><script>
            const xhr = new XMLHttpRequest(); xhr.open('GET', '/large-master');
            xhr.onload = () => { document.body.dataset.bytes = xhr.responseText.length; };
            xhr.send(); fetch('/child'); fetch('/independent');</script>""")
        self.assertCountEqual(self.scan("/case"), [Candidate(self.origin + "/large-master", "HLS master"),
                                                   Candidate(self.origin + "/independent", "HLS")])
        self.assertIn(f'data-bytes="{len(master)}"', self.rendered.read_text(encoding="utf-8"))

    def test_partial_manifest_uri_across_page_worker_and_native_body_readers(self):
        partial = b"#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=1\n/independent"
        def serve(handler):
            body = partial
            start = 0
            if handler.path == "/large-tail":
                start, body = 100, partial + b"\n#" + bytes(MAX_MANIFEST_BYTES)
            payload = gzip.compress(body)
            headers = {"Content-Type": "text/plain", "Content-Encoding": "gzip"}
            if handler.path == "/native":
                # The native player asks for identity coding. Its bounded probe
                # receives only the initial range when streaming is unavailable.
                headers = {"Content-Type": "application/octet-stream"}
                if handler.headers.get("Range") == "bytes=0-":
                    with contextlib.suppress(ConnectionError):
                        handler.reply(headers["Content-Type"], partial + b"-full\n#" + bytes(MAX_MANIFEST_BYTES))
                    return
                payload = body
            handler.send_response(206)
            for name, value in {**headers, "Content-Length": str(len(payload)), "Access-Control-Allow-Origin": "*",
                                "Content-Range": f"bytes {start}-{start+len(body)-1}/*"}.items():
                handler.send_header(name, value)
            handler.end_headers()
            with contextlib.suppress(ConnectionError):
                handler.wfile.write(payload)
        paths = ("/fetch", "/arraybuffer", "/blob", "/text", "/worker", "/native")
        for path in (*paths, "/large-tail", "/cors-hidden"):
            self.server.routes[path] = serve
        self.server.routes["/independent"] = ("application/vnd.apple.mpegurl", b"#EXTM3U\n")
        self.server.routes["/worker.js"] = ("text/javascript", b"fetch('/worker').then(r => r.text());")
        self.page("""<video muted autoplay></video><script>
            fetch('/fetch'); fetch('/independent'); fetch(OTHER + '/cors-hidden');
            new Worker('/worker.js'); document.querySelector('video').src='/native';
            for (const type of ['arraybuffer','blob','text','large-tail']) {
                const x = new XMLHttpRequest(); x.open('GET','/' + type);
                x.responseType = type === 'large-tail' ? 'text' : type;
                x.onload = () => { if (type === 'large-tail') document.body.dataset.size = x.responseText.length; };
                x.send();
            }</script>""".replace("OTHER", json.dumps(self.origin.replace("127.0.0.1", "localhost"))))
        from playwright.async_api import CDPSession, Error
        send = CDPSession.send
        async def without_native_stream(session, method, params=None, **options):
            if method == "Network.streamResourceContent":
                raise Error("Native response stream unavailable")
            return await send(session, method, params, **options)
        with patch.object(CDPSession, "send", without_native_stream):
            candidates = self.scan("/case")
        self.assertCountEqual(candidates, [*(Candidate(self.origin + path, "HLS master") for path in paths),
                                           Candidate(self.origin + "/independent", "HLS")])
        self.assertIn(f'data-size="{len(partial) + 2 + MAX_MANIFEST_BYTES}"', self.rendered.read_text(encoding="utf-8"))

    def test_worker_start_does_not_hold_concurrent_page_request(self):
        self.page("""<body><script>
            new Worker('/busy.js').onmessage = async () => {
                try {
                    const response = await fetch('/feature', {signal: AbortSignal.timeout(450)});
                    document.body.dataset.feature = (await response.text()).trim().split('\\n').pop();
                } catch { await fetch('/trailer'); }
            };</script>""")
        self.server.routes["/busy.js"] = ("text/javascript", b"postMessage('ready'); fetch('/worker-master');")
        for path in ("/feature", "/worker-master"):
            self.server.routes[path] = lambda h: h.reply(
                "application/octet-stream", gzip.compress(MASTER), **{"Content-Encoding": "gzip"})
        self.server.routes["/trailer"] = ("video/mp4", b"trailer")
        from playwright.async_api import CDPSession
        send = CDPSession.send
        async def delay_attach(session, method, params=None, **options):
            if method == "Target.attachToTarget":
                await asyncio.sleep(1.2)
            return await send(session, method, params, **options)
        with patch.object(CDPSession, "send", delay_attach):
            self.assertCountEqual(self.scan("/case"), [Candidate(self.origin + "/feature", "HLS master"),
                                                       Candidate(self.origin + "/worker-master", "HLS master")])
        self.assertEqual(self.server.requests.count("/worker-master"), 1)
        self.assertNotIn("/trailer", self.server.requests)
        self.assertIn('data-feature="low/index.m3u8"', self.rendered.read_text(encoding="utf-8"))

    def test_worker_compressed_text_masters_preserve_bom_and_transcoded_member_uri(self):
        self.page("""<script>new Worker('/worker.js');</script>""")
        self.server.routes["/worker.js"] = ("text/javascript", b"""
            Promise.all(['/bom', '/latin', '/child', '/caf%C3%A9'].map(url => fetch(url).then(r => r.arrayBuffer())));
            """)
        def master(handler):
            if handler.path == "/bom":
                charset, body = "utf-8", b"\xef\xbb\xbf#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=1\nchild\n"
            else:
                charset, body = "windows-1252", b"#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=2\ncaf\xe9\n"
            handler.reply(f"text/plain; charset={charset}", gzip.compress(body), **{"Content-Encoding": "gzip"})
        self.server.routes["/bom"] = self.server.routes["/latin"] = master
        self.server.routes["/child"] = self.server.routes["/caf%C3%A9"] = ("application/vnd.apple.mpegurl", b"#EXTM3U\n")
        self.assertCountEqual(self.scan("/case"), [Candidate(self.origin + path, "HLS master") for path in ("/bom", "/latin")])
        self.assertIn("/caf%C3%A9", self.server.requests)

    def test_new_worker_waits_for_a_slow_observer_before_its_first_fetch(self):
        # Playwright resumes a new dedicated worker at once. When this observer's CDP
        # round trips are slow, as on a busy Mac, the worker's first fetch must still wait
        # until its Network domain is enabled, or only the child playlists are found.
        from playwright.async_api import CDPSession
        send = CDPSession.send

        async def slow_attach(session, method, params=None):
            if method == "Target.attachToTarget":
                await asyncio.sleep(1)
            return await send(session, method, params)

        # Only the worker's own CDP session sees a response its service worker makes up.
        self.page("""<body><script>
            navigator.serviceWorker.register('/sw.js').then(() => navigator.serviceWorker.ready).then(async () => {
                if (!navigator.serviceWorker.controller) await new Promise(r => navigator.serviceWorker.oncontrollerchange=r);
                new Worker('/worker.js').onmessage = e => document.body.dataset.child = e.data;
            });</script>""")
        self.server.routes["/sw.js"] = ("text/javascript", br"""
            onactivate = e => e.waitUntil(clients.claim());
            onfetch = e => {
                if (new URL(e.request.url).pathname === '/master') e.respondWith(new Response(
                    '#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=1\nchild\n', {headers: {'Content-Type': 'text/plain'}}));
            };""")
        self.server.routes["/worker.js"] = ("text/javascript", b"""
            fetch('/master').then(r => r.text()).then(t => fetch(t.trim().split('\\n').pop()))
                .then(r => r.text()).then(t => postMessage(t.trim()));
            """)
        self.server.routes["/child"] = ("application/vnd.apple.mpegurl", b"#EXTM3U\n#EXTINF:1,\npart.ts\n")
        with patch.object(CDPSession, "send", slow_attach):
            self.assertEqual(self.scan("/case"), [Candidate(self.origin + "/master", "HLS master")])
        self.assertNotIn("/master", self.server.requests)
        self.assertIn('data-child="#EXTM3U', self.rendered.read_text(encoding="utf-8"))

    def test_service_worker_original_compressed_and_synthetic_native_masters(self):
        for single_use in (False, True):
            with self.subTest(single_use=single_use):
                self.server.requests.clear()
                self.page("""<body><video muted autoplay></video><script>
                    navigator.serviceWorker.onmessage = async event => {
                        document.body.dataset.child = await (await fetch(event.data)).text().then(t => t.trim().split('\\n').pop());
                        document.querySelector('video').src = '/synthetic';
                        await fetch('/synthetic-child');
                    };
                    navigator.serviceWorker.register('/sw.js').then(() => navigator.serviceWorker.ready).then(async () => {
                        if (!navigator.serviceWorker.controller) await new Promise(r => navigator.serviceWorker.oncontrollerchange=r);
                        navigator.serviceWorker.controller.postMessage('play');
                    });</script>""")
                self.server.routes["/sw.js"] = ("text/javascript", br"""
                    onactivate = e => e.waitUntil(clients.claim());
                    onmessage = e => e.waitUntil(fetch('/once').then(r => r.text())
                        .then(t => e.source.postMessage(t.trim().split('\n').pop())));
                    onfetch = e => {
                        if (new URL(e.request.url).pathname === '/synthetic') e.respondWith(new Response(
                            '#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=1\nsynthetic-child\n',
                            {headers: {'Content-Type':'application/vnd.apple.mpegurl'}}));
                    };""")
                def once(handler):
                    if single_use and self.server.requests.count("/once") > 1:
                        return handler.send_error(410)
                    handler.reply("application/octet-stream", gzip.compress(
                        b"#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=10\n/child\n"), **{"Content-Encoding": "gzip"})
                self.server.routes["/once"] = once
                for path in ("/child", "/synthetic-child"):
                    self.server.routes[path] = ("application/octet-stream", b"#EXTM3U\n#EXTINF:1,\npart.ts\n")
                self.assertCountEqual(self.scan("/case"), [Candidate(self.origin + "/once", "HLS master"),
                                                           Candidate(self.origin + "/synthetic", "HLS master")])
                self.assertNotIn("/synthetic", self.server.requests)
                self.assertEqual(self.server.requests.count("/once"), 1)
                self.assertIn('data-child="part.ts"', self.rendered.read_text(encoding="utf-8"))

    def test_service_worker_identity_responses_reach_dedicated_worker_fetch_and_xhr(self):
        self.page("""<body><script>
            navigator.serviceWorker.register('/sw.js').then(() => navigator.serviceWorker.ready).then(async () => {
                if (!navigator.serviceWorker.controller) await new Promise(r => navigator.serviceWorker.oncontrollerchange=r);
                new Worker('/worker.js').onmessage = e => document.body.dataset.results = e.data;
            });</script>""")
        self.server.routes["/sw.js"] = ("text/javascript", br"""
            onactivate = e => e.waitUntil(clients.claim());
            onfetch = e => {
                const path = new URL(e.request.url).pathname;
                const bodies = {
                    '/master': '#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=1\nchild\n',
                    '/child': '#EXTM3U\n#EXTINF:1,\npart.ts\n',
                    '/movie': new Uint8Array([0,0,0,24,102,116,121,112,105,115,111,109]),
                };
                if (path in bodies) e.respondWith(new Response(bodies[path], {headers: {
                    'Content-Type': path === '/child' ? 'application/vnd.apple.mpegurl' : 'application/octet-stream',
                }}));
            };""")
        self.server.routes["/worker.js"] = ("text/javascript", br"""
            (async () => {
                const master = await (await fetch('/master')).text();
                const child = await (await fetch(master.trim().split('\n').pop())).text();
                const xhr = new XMLHttpRequest(); xhr.open('GET','/movie'); xhr.responseType = 'arraybuffer';
                xhr.onload = () => postMessage(child.trim().split('\n').pop() + ':' + xhr.response.byteLength);
                xhr.send();
            })();""")
        copies = []
        inspect = browser_discovery.inspect_body
        def measure(media, url, body, **options):
            copies.append((url, len(body)))
            return inspect(media, url, body, **options)
        with patch.object(browser_discovery, "inspect_body", measure):
            self.assertCountEqual(self.scan("/case"), [Candidate(self.origin + "/master", "HLS master"),
                                                       Candidate(self.origin + "/movie", "MP4")])
        for path in ("/master", "/child", "/movie"):
            self.assertNotIn(path, self.server.requests)
            self.assertEqual(sum(url == self.origin + path for url, size in copies), 1)
        self.assertIn('data-results="part.ts:12"', self.rendered.read_text(encoding="utf-8"))

    def test_play_owned_worker_keeps_playing_after_typed_mp4_or_identity_manifest(self):
        clip = self.movie[:-(MAX_MANIFEST_BYTES + 8)]
        embedded = b64encode(clip).decode()
        for mime, body, expected in (("application/octet-stream", MASTER, "HLS master"),
                                     ("video/mp4", gzip.compress(clip), "MP4")):
            self.server.requests.clear()
            self.page("""<button>Play</button><video muted loop></video><script>
                const video = document.querySelector('video');
                document.querySelector('button').onclick = () => {
                    fetch('/attempt');
                    if (!video.paused) { video.pause(); document.body.dataset.playing = 'no'; return; }
                    new Worker('/worker.js').onmessage = async e => {
                        video.src = URL.createObjectURL(new Blob([e.data], {type: 'video/mp4'}));
                        await video.play(); document.body.dataset.playing = 'yes';
                    };
                };</script>""")
            self.server.routes["/attempt"] = ("text/plain", b"ready")
            headers = {"Content-Encoding": "gzip"} if expected == "MP4" else {}
            self.server.routes["/feature"] = lambda h: h.reply(mime, body, **headers)
            self.server.routes["/worker.js"] = ("text/javascript", f"""
                fetch('/feature').then(r => r.arrayBuffer()).then(bytes => postMessage(
                    {("bytes" if expected == "MP4" else f"Uint8Array.from(atob('{embedded}'), c => c.charCodeAt(0))")}));
                """.encode())
            from playwright.async_api import Response
            read_body = Response.body
            async def guarded(response):
                if expected == "MP4" and response.url.endswith("/feature"):
                    self.fail("Typed MP4 required a body copy")
                return await read_body(response)
            with patch.object(Response, "body", guarded):
                self.assertEqual(self.scan("/case"), [Candidate(self.origin + "/feature", expected)])
            self.assertEqual(self.server.requests.count("/attempt"), 1)
            self.assertEqual(self.server.requests.count("/feature"), 1)
            self.assertIn('data-playing="yes"', self.rendered.read_text(encoding="utf-8"))

    def test_rendered_media_fragment_and_network_request_report_one_labeled_resource(self):
        self.page("""<body><script>
            const link = document.createElement('a');
            link.setAttribute("href", "/movie.mp4?sig=a'b+%2F#t=0.1");
            link.textContent = 'Main feature';
            document.body.append(link);
            fetch(link.href);
            fetch('/movie.mp4?edition=extended');
        </script></body>""")
        signed = "/movie.mp4?sig=a%27b+%2F"
        for path in (signed, "/movie.mp4?edition=extended"):
            self.server.routes[path] = ("video/mp4", self.movie)
        self.assertCountEqual(self.scan("/case"), [
            Candidate(self.origin + signed, "MP4", "Main feature"),
            Candidate(self.origin + "/movie.mp4?edition=extended", "MP4"),
        ])
        self.assertIn(signed, self.server.requests)

    def test_late_master_groups_imported_initialization_mp4_from_redirected_child(self):
        self.page("""<button onclick="playMovie()">Play</button><script>
            async function playMovie() {
                for (const path of ['/low/assets/init.mp4', '/variant', '/feature']) {
                    await (await fetch(path)).arrayBuffer();
                }
            }
        </script>""")
        def redirect(handler):
            handler.send_response(302)
            handler.send_header("Location", "/low/child")
            handler.end_headers()
        self.server.routes["/variant"] = redirect
        self.server.routes["/low/assets/init.mp4"] = ("video/mp4", (Path(self.assets.name) / "init.mp4").read_bytes())
        self.server.routes["/low/child"] = ("application/octet-stream",
            b'#EXTM3U\n#EXT-X-DEFINE:IMPORT="folder"\n#EXT-X-MAP:URI="{$folder}/init.mp4"\n')
        self.server.routes["/feature"] = ("application/octet-stream",
            b'#EXTM3U\n#EXT-X-DEFINE:NAME="folder",VALUE="assets"\n#EXT-X-STREAM-INF:BANDWIDTH=1\nvariant\n')
        self.assertEqual(self.scan("/case"), [Candidate(self.origin + "/feature", "HLS master")])
        self.assertEqual([p for p in self.server.requests if p != "/favicon.ico"],
                         ["/case", "/low/assets/init.mp4", "/variant", "/low/child", "/feature"])

    def test_queryparam_in_redirected_master_groups_child(self):
        self.page("""<button onclick="playMovie()">Play</button><script>
            async function playMovie() {
                const response = await fetch('/start?level=other');
                const level = new URL(response.url).searchParams.get('level');
                const variant = (await response.text()).trim().split('\\n').pop().replace('{$level}', level);
                await fetch(new URL(variant, response.url));
            }
        </script>""")
        def redirect(handler):
            handler.send_response(302)
            handler.send_header("Location", "/master?level=low")
            handler.end_headers()
        self.server.routes["/start?level=other"] = redirect
        self.server.routes["/master?level=low"] = ("application/octet-stream",
            b'#EXTM3U\n#EXT-X-DEFINE:QUERYPARAM="level"\n#EXT-X-STREAM-INF:BANDWIDTH=1\n{$level}/child\n')
        self.server.routes["/low/child"] = ("application/octet-stream", b"#EXTM3U\n#EXTINF:1,\npart.ts\n")
        self.assertEqual(self.scan("/case"), [Candidate(self.origin + "/master?level=low", "HLS master")])
        self.assertIn("/low/child", self.server.requests)

    def test_trailer_preview_and_covered_button_leave_feature_playable(self):
        self.page("""<script>
            addEventListener('DOMContentLoaded', () => {
                const a = document.createElement('a');
                a.href = '/catalog/' + 'trailer.m3u8'; a.textContent = 'Trailer';
                document.body.append(a);
            });
        </script>
        <iframe src="/preview"></iframe>
        <div style="position:relative; width:max-content"><button>Play</button>
        <div style="position:absolute;inset:0"></div></div>
        <button onclick="fetch('/startup')">Play video</button>""")
        self.page("<script>fetch('/preview-file')</script>", "/preview")
        self.server.routes["/preview-file"] = ("video/mp4", b"Preview")
        self.assertCountEqual(self.scan("/case"), [
            Candidate(self.origin + self.server.master, "HLS master"),
            Candidate(self.origin + "/catalog/trailer.m3u8", "HLS", "Trailer"),
            Candidate(self.origin + "/preview-file", "MP4"),
        ])
        self.assertEqual(self.server.requests.count("/startup"), 1)

    def test_detached_first_control_leaves_frame_reachable(self):
        self.page("""<button>Play</button><iframe src="/feature"></iframe>""")
        self.page("""<button onclick="fetch('/startup')">Play video</button>""", "/feature")
        from playwright.async_api import Locator
        visible = Locator.is_visible
        removed = []
        async def detach_first(locator):
            result = await visible(locator)
            if result and not removed:
                await locator.evaluate("button => button.remove()")
                removed.append(True)
            return result
        with patch.object(Locator, "is_visible", detach_first):
            self.assertEqual(self.scan("/case", timeout=7), [Candidate(self.origin + self.server.master, "HLS master")])
        self.assertEqual(removed, [True])

    def test_automatic_preview_master_shares_frame_with_idle_feature_player(self):
        self.page("""<section><video></video></section><section><video id="feature"></video>
            <button aria-controls="feature" onclick="fetch('/startup')">Play video</button></section>
            <script>fetch('/ad')</script>""")
        self.server.routes["/ad"] = ("application/octet-stream", b"#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=1\nad-child\n")
        self.assertCountEqual(self.scan("/case"), [
            Candidate(self.origin + "/ad", "HLS master"), Candidate(self.origin + self.server.master, "HLS master"),
        ])
        self.assertEqual(self.server.requests.count("/startup"), 1)

    def test_prefetched_master_leaves_unmounted_feature_playable(self):
        self.page("""<button>Play video</button><script>
            fetch('/ad');
            document.querySelector('button').onclick = async () => {
                document.body.append(document.createElement('video'));
                const feature = await fetch('/feature');
                document.body.dataset.feature = (await feature.text()).split('\\n')[0];
            };
        </script>""")
        for name in ("ad", "feature"):
            self.server.routes["/" + name] = (
                "application/octet-stream", f"#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=1\n{name}-child\n".encode(),
            )
        self.assertCountEqual(self.scan("/case"), [
            Candidate(self.origin + "/ad", "HLS master"), Candidate(self.origin + "/feature", "HLS master"),
        ])
        self.assertEqual([p for p in self.server.requests if p != "/favicon.ico"], ["/case", "/ad", "/feature"])
        self.assertIn('data-feature="#EXTM3U"', self.rendered.read_text(encoding="utf-8"))

    def test_preview_before_play_control_mounts_reveals_feature(self):
        self.page("""<body><script>
            fetch('/preview');
            setTimeout(() => {
                const button = document.createElement('button');
                button.textContent = 'Play video';
                button.onclick = async () => fetch(await (await fetch('/play')).json());
                document.body.append(button);
            }, 2300);
        </script>""")
        self.server.routes["/preview"] = ("video/mp4", b"preview")
        candidates = self.scan("/case", timeout=8)
        self.assertEqual([p for p in self.server.requests if p != "/favicon.ico"],
                         ["/case", "/preview", "/play", self.server.master])
        self.assertCountEqual(candidates, [Candidate(self.origin + "/preview", "MP4"),
                                           Candidate(self.origin + self.server.master, "HLS master")])

    def test_deferred_frame_script_mounts_play_after_preview_settles(self):
        self.page("""<script>fetch('/preview')</script><iframe src="/feature-frame"></iframe>""")
        self.page('<script defer src="/player.js"></script><main></main>', "/feature-frame")
        self.server.routes["/preview"] = ("video/mp4", b"preview")
        def player_script(handler):
            sleep(6)
            with contextlib.suppress(ConnectionError):
                handler.reply("application/javascript", b"""
                    const button = document.createElement('button');
                    button.textContent = 'Play video';
                    button.onclick = async () => fetch(await (await fetch('/play')).json());
                    document.querySelector('main').append(button);""")
        self.server.routes["/player.js"] = player_script
        candidates = self.scan("/case", timeout=12)
        self.assertCountEqual(candidates, [Candidate(self.origin + "/preview", "MP4"),
                                           Candidate(self.origin + self.server.master, "HLS master")])
        self.assertEqual(self.server.requests.count("/play"), 1)
        self.assertEqual(self.server.requests.count(self.server.master), 1)

    def test_available_play_runs_during_startup_and_slow_image_does_not_hold_results(self):
        self.page("""<button onclick="fetch('/active')">Play video</button>
            <script defer src="/startup.js"></script><img src="/thumbnail">""")
        played, finished = Event(), Event()
        def active(handler):
            played.set()
            handler.reply("application/vnd.apple.mpegurl", MASTER)
        def startup(handler):
            played.wait(12)
            handler.reply("application/javascript", b"")
        def thumbnail(handler):
            finished.wait(15)
            with contextlib.suppress(ConnectionError):
                handler.reply("image/png", b"")
        self.server.routes.update({"/active": active, "/startup.js": startup, "/thumbnail": thumbnail})
        start = monotonic()
        try:
            self.assertEqual(self.scan("/case", timeout=12), [Candidate(self.origin + "/active", "HLS master")])
            self.assertLess(monotonic() - start, 9)
            self.assertEqual(self.server.requests.count("/active"), 1)
        finally:
            finished.set()

    def test_repeated_variant_fetches_redirect_to_different_signed_playlists(self):
        self.page(r"""<script>
            (async () => {
                const master = await (await fetch('/master')).text();
                const variant = master.trim().split('\n').pop();
                await fetch(variant);
                await fetch(variant);
                await fetch('/variant.m3u8?sig=independent');
            })();
        </script>""")
        self.server.routes["/master"] = ("application/octet-stream", b"#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=1\n/variant\n")
        def variant(handler):
            handler.send_response(302)
            handler.send_header("Location", "/variant.m3u8?sig=" + str(self.server.requests.count("/variant")))
            handler.end_headers()
        self.server.routes["/variant"] = variant
        for token in ("1", "2", "independent"):
            self.server.routes["/variant.m3u8?sig=" + token] = ("application/vnd.apple.mpegurl", b"#EXTM3U\npart.ts\n")
        candidates = self.scan("/case")
        self.assertEqual([p for p in self.server.requests if p != "/favicon.ico"], [
            "/case", "/master", "/variant", "/variant.m3u8?sig=1", "/variant", "/variant.m3u8?sig=2",
            "/variant.m3u8?sig=independent",
        ])
        self.assertCountEqual(candidates, [Candidate(self.origin + "/master", "HLS master"),
                                           Candidate(self.origin + "/variant.m3u8?sig=independent", "HLS")])

    def test_defined_variant_requested_by_player_groups_under_master(self):
        self.page("""<script>
            (async () => {
                const master = await (await fetch('/master')).text();
                const level = master.match(/#EXT-X-DEFINE:NAME="level",VALUE="([^"]+)"/)[1];
                const variant = master.trim().split('\\n').pop().replace('{$level}', level);
                await fetch(variant);
                await fetch('/trailer');
            })();
        </script>""")
        self.server.routes["/master"] = ("application/octet-stream", b'#EXTM3U\n#EXT-X-DEFINE:NAME="level",VALUE="low"\n'
                                         b'#EXT-X-STREAM-INF:BANDWIDTH=1\n{$level}/index.m3u8\n')
        self.server.routes["/low/index.m3u8"] = ("application/vnd.apple.mpegurl", b"#EXTM3U\n#EXTINF:1,\npart.ts\n")
        self.server.routes["/trailer"] = ("video/mp4", b"trailer")
        candidates = self.scan("/case", timeout=8)
        self.assertEqual([p for p in self.server.requests if p != "/favicon.ico"],
                         ["/case", "/master", "/low/index.m3u8", "/trailer"])
        self.assertCountEqual(candidates, [Candidate(self.origin + "/master", "HLS master"),
                                           Candidate(self.origin + "/trailer", "MP4")])

    def test_two_play_controls_in_one_frame_request_both_titles_once(self):
        self.page("""<main><video></video><section><button>Play</button></section>
            <section><button>Play video</button></section></main><script>
            const [preview, feature] = document.querySelectorAll('button');
            preview.onclick = () => fetch('/preview');
            feature.onclick = async () => fetch(await (await fetch('/play')).json());
            </script>""")
        self.server.routes["/preview"] = ("application/octet-stream",
                                          b"#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=10\npreview-child\n")
        self.assertCountEqual(self.scan("/case"), [
            Candidate(self.origin + "/preview", "HLS master"),
            Candidate(self.origin + self.server.master, "HLS master"),
        ])
        self.assertEqual([path for path in self.server.requests if path != "/favicon.ico"],
                         ["/case", "/preview", "/play", self.server.master])

    def test_play_worker_samples_single_use_compressed_master_and_bounds_binary(self):
        self.page("""<button>Play</button><script>
            document.querySelector('button').onclick = async () => {
                const url = await (await fetch('/play')).json();
                const worker = new Worker('/worker.js#' + encodeURIComponent(url));
                worker.onmessage = e => document.body.dataset.worker = e.data;
            };
        </script>""")
        self.server.routes["/worker.js"] = ("text/javascript", br"""
            (async () => {
                const url = decodeURIComponent(location.hash.slice(1));
                const master = await fetch(url, {method: 'POST', body: 'issued-ticket'});
                const child = (await master.text()).trim().split('\n').pop();
                const variant = await fetch(new URL(child, master.url));
                const text = await variant.text();
                const binary = await (await fetch('/large')).arrayBuffer();
                const init = text.match(/#EXT-X-MAP:URI="([^"]+)"/)[1];
                await (await fetch(new URL(init, variant.url))).arrayBuffer();
                postMessage(text.startsWith('#EXTM3U') && binary.byteLength);
            })();
        """)
        posted = []
        def signed_master(handler):
            posted.append((handler.command, handler.rfile.read(int(handler.headers.get("Content-Length", 0)))))
            if len(posted) > 1:
                return handler.send_error(403)
            handler.reply("application/octet-stream", gzip.compress(MASTER), **{"Content-Encoding": "gzip"})
        self.server.routes[self.server.master] = signed_master
        large = bytes(MAX_MANIFEST_BYTES + 1024)
        self.server.routes["/large"] = lambda handler: handler.reply(
            "application/octet-stream", gzip.compress(large), **{"Content-Encoding": "gzip"})
        self.server.routes["/stream/low/init.mp4"] = lambda handler: handler.reply(
            "application/octet-stream", gzip.compress(self.movie), **{"Content-Encoding": "gzip"})
        copied = {}
        inspect = browser_discovery.inspect_body
        def measure(media, url, body, **options):
            copied[url] = len(body)
            return inspect(media, url, body, **options)
        from playwright.async_api import CDPSession, Response
        worker_urls = {}
        body_requests = []
        send = CDPSession.send
        async def track_worker_reads(session, method, params=None, **options):
            if method == "Target.setDiscoverTargets":
                def track(payload):
                    message = json.loads(payload["message"])
                    if message.get("method") == "Network.responseReceived":
                        event = message["params"]
                        worker_urls[event["requestId"]] = event["response"]["url"]
                session.on("Target.receivedMessageFromTarget", track)
            elif method == "Target.sendMessageToTarget":
                message = json.loads(params["message"])
                if message["method"] == "Network.getResponseBody":
                    body_requests.append(worker_urls[message["params"]["requestId"]])
            return await send(session, method, params, **options)
        read_body = Response.body
        async def bounded_body(response):
            if response.url.endswith("/large"):
                self.fail("Copied an oversized decoded worker response")
            return await read_body(response)
        with (patch.object(Response, "body", bounded_body), patch.object(browser_discovery, "inspect_body", measure),
              patch.object(CDPSession, "send", track_worker_reads)):
            candidates = self.scan("/case", timeout=8)
        self.assertEqual(candidates, [Candidate(self.origin + self.server.master, "HLS master")])
        self.assertEqual(body_requests, [self.origin + self.server.master])
        self.assertEqual(copied[self.origin + self.server.master], len(MASTER))
        self.assertNotIn(self.origin + "/large", copied)
        self.assertNotIn(self.origin + "/stream/low/init.mp4", copied)
        self.assertIn("/stream/low/init.mp4", self.server.requests)
        self.assertEqual(posted, [("POST", b"issued-ticket")])
        self.assertEqual(self.server.requests.count("/large"), 1)
        self.assertIn(f'data-worker="{len(large)}"', self.rendered.read_text(encoding="utf-8"))

    def test_cross_origin_frame_blob_worker_fetches_issued_master_at_startup(self):
        frame_origin = self.origin.replace("127.0.0.1", "localhost")
        self.page(f'<iframe src="{frame_origin}/worker-frame"></iframe>')
        self.page("""<button>Play</button><script>
            document.querySelector('button').onclick = async () => {
                const url = new URL(await (await fetch('/play')).json(), location.href);
                const script = 'fetch(' + JSON.stringify(url.href) + ').then(r => r.text())';
                new Worker(URL.createObjectURL(new Blob([script], {type: 'text/javascript'})));
            };
        </script>""", "/worker-frame")
        self.server.routes[self.server.master] = lambda handler: handler.reply(
            "application/octet-stream", gzip.compress(MASTER), **{"Content-Encoding": "gzip"})
        self.assertEqual(self.scan("/case"), [Candidate(frame_origin + self.server.master, "HLS master")])
        self.assertEqual(self.server.requests.count("/play"), 1)
        self.assertEqual(self.server.requests.count(self.server.master), 1)

    def test_failed_native_play_attempt_leaves_sibling_reachable(self):
        self.page("""<video controls></video><video controls></video><script>
            const [first, second] = document.querySelectorAll('video');
            first.play = () => { throw new Error('Player detached'); };
            second.play = async () => { await fetch('/startup'); };
        </script>""")
        self.assertEqual(self.scan("/case", timeout=7), [Candidate(self.origin + self.server.master, "HLS master")])

    def test_late_handler_retries_then_stops_after_feature_starts(self):
        self.page("""<button>Play</button><script>
            const button = document.querySelector('button');
            button.addEventListener('click', () => fetch('/attempt'));
            setTimeout(() => button.onclick = () => fetch('/startup'), 1800);
        </script>""")
        self.server.routes["/attempt"] = ("text/plain", b"ok")
        self.assertEqual(self.scan("/case"), [Candidate(self.origin + self.server.master, "HLS master")])
        self.assertGreaterEqual(self.server.requests.count("/attempt"), 2)
        self.assertEqual(self.server.requests.count("/startup"), 1)

    def test_issued_master_with_late_headers_groups_immediate_child(self):
        self.page("""<script>fetch('/slow-master'); fetch('/child');</script>""")
        self.server.routes["/child"] = ("application/octet-stream", b"#EXTM3U\n#EXTINF:1,\npart.ts\n")
        def slow(handler):
            sleep(2.6)
            handler.reply("application/octet-stream", b"#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=1\nchild\n")
        self.server.routes["/slow-master"] = slow
        self.assertEqual(self.scan("/case"), [Candidate(self.origin + "/slow-master", "HLS master")])

    def test_master_request_started_late_gets_its_own_header_grace(self):
        self.page("""<script>
            fetch('/child').then(response => response.text())
                .then(() => setTimeout(() => fetch('/slow-master'), 3200));
        </script>""")
        self.server.routes["/child"] = ("application/octet-stream", b"#EXTM3U\n#EXTINF:1,\npart.ts\n")
        def slow(handler):
            sleep(1.6)
            handler.reply("application/octet-stream", b"#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=1\nchild\n")
        self.server.routes["/slow-master"] = slow
        self.assertEqual(self.scan("/case", timeout=12), [Candidate(self.origin + "/slow-master", "HLS master")])
        self.assertEqual([path for path in self.server.requests if path != "/favicon.ico"],
                         ["/case", "/child", "/slow-master"])

    def test_repeated_slow_json_responses_do_not_hold_settled_media(self):
        self.page("""<script>fetch('/startup'); fetch('/pulse');
            setInterval(() => fetch('/pulse'), 650);</script>""")
        def pulse(handler):
            sleep(1)
            with contextlib.suppress(ConnectionError):
                handler.reply("application/json", b'{"status":"ok"}')
        self.server.routes["/pulse"] = pulse
        start = monotonic()
        self.assertEqual(self.scan("/case", timeout=15), [Candidate(self.origin + self.server.master, "HLS master")])
        self.assertLess(monotonic() - start, 12)
        self.assertGreaterEqual(self.server.requests.count("/pulse"), 3)

    def test_unfinished_generic_body_does_not_delay_master_to_discovery_timeout(self):
        self.page("""<script>fetch('/unfinished'); fetch('/startup');</script>""")
        release = Event()
        self.addCleanup(release.set)
        def unfinished(handler):
            handler.send_response(200)
            handler.send_header("Content-Type", "application/octet-stream")
            handler.end_headers()
            handler.wfile.write(b"pending")
            handler.wfile.flush()
            release.wait(15)
        self.server.routes["/unfinished"] = unfinished
        start = monotonic()
        self.assertEqual(self.scan("/case", timeout=12), [Candidate(self.origin + self.server.master, "HLS master")])
        self.assertLess(monotonic() - start, 9)

    def test_single_use_blob_mp4_inspects_only_prefix_and_preserves_playback(self):
        seen = []
        def single_use(handler):
            seen.append((handler.headers.get("Cookie"), handler.headers.get("X-Player"), handler.headers.get("Range")))
            if len(seen) != 1 or seen[-1][:2] != ("ticket=issued", "yes"):
                return handler.send_error(403)
            handler.reply("application/octet-stream", self.movie)
        self.server.routes["/play?id=42"] = single_use
        self.page("""<video muted playsinline></video><button>Play video</button><script>
            document.cookie='ticket=issued';
            document.querySelector('button').onclick=async () => {
                const response=await fetch('/play?id=42',{headers:{'X-Player':'yes'}});
                const video=document.querySelector('video');
                video.src=URL.createObjectURL(new Blob([await response.blob()], {type:'video/mp4'}));
                await video.play(); document.body.dataset.playing='yes';
            }
        </script>""")
        lengths = []
        original = browser_discovery.inspect_body
        def measure(media, url, body, **options):
            if url.endswith("/play?id=42"):
                lengths.append(len(body))
            return original(media, url, body, **options)
        with patch.object(browser_discovery, "inspect_body", measure):
            self.assertEqual(self.scan("/case"), [Candidate(self.origin + "/play?id=42", "MP4")])
        self.assertEqual(seen, [("ticket=issued", "yes", None)])
        self.assertEqual(len(lengths), 1)
        self.assertLessEqual(lengths[0], SNIFF_BYTES)
        self.assertIn('data-playing="yes"', self.rendered.read_text(encoding="utf-8"))

    def test_compressed_post_and_large_decoded_binary_never_copy_whole_responses(self):
        self.page("""<script>
            fetch('/signed', {method:'POST'}).then(r=>r.text());
            fetch('/large').then(r=>r.arrayBuffer());
        </script>""")
        calls = []
        def manifest(handler):
            calls.append(handler.command)
            handler.reply("application/octet-stream", gzip.compress(MASTER), **{"Content-Encoding": "gzip"})
        self.server.routes["/signed"] = manifest
        huge = b"padding" * 380826
        self.server.routes["/large"] = lambda handler: handler.reply(
            "application/octet-stream", gzip.compress(huge), **{"Content-Encoding": "gzip"})
        from playwright.async_api import Response
        with patch.object(Response, "body", AsyncMock(side_effect=AssertionError("Unbounded response.body()"))) as body:
            self.assertEqual(self.scan("/case"), [Candidate(self.origin + "/signed", "HLS master")])
        body.assert_not_awaited()
        self.assertEqual(calls, ["POST"])
        self.assertEqual(self.server.requests.count("/large"), 1)

    def test_unknown_length_compressed_xhr_post_preserves_original_request(self):
        self.page("""<script>
            const xhr = new XMLHttpRequest();
            xhr.open('POST', '/single'); xhr.send('ticket');
        </script>""")
        posted = []
        def compressed(handler):
            posted.append((handler.command, handler.rfile.read(int(handler.headers["Content-Length"]))))
            handler.send_response(200)
            handler.send_header("Content-Type", "application/octet-stream")
            handler.send_header("Content-Encoding", "gzip")
            handler.end_headers()
            handler.wfile.write(gzip.compress(MASTER))
        self.server.routes["/single"] = compressed
        self.assertEqual(self.scan("/case"), [Candidate(self.origin + "/single", "HLS master")])
        self.assertEqual(posted, [("POST", b"ticket")])

    def test_reused_xhr_preserves_compressed_master_and_player_responses(self):
        master = b"#EXTM3U\n#" + b"x" * SNIFF_BYTES + b"\n#EXT-X-STREAM-INF:BANDWIDTH=1\nnext\n"
        child = b"#EXTM3U\n#EXTINF:1,\npart.ts\n"
        self.server.routes["/first"] = lambda handler: handler.reply(
            "application/octet-stream", gzip.compress(master), **{"Content-Encoding": "gzip"})
        self.server.routes["/next"] = ("application/octet-stream", child)
        for response_type in ("", "text", "arraybuffer", "blob"):
            with self.subTest(response_type=response_type):
                self.server.requests.clear()
                self.page("""<body><script>
                    const xhr = new XMLHttpRequest();
                    if (xhr.constructor !== XMLHttpRequest || !(xhr instanceof XMLHttpRequest)) throw Error('XHR identity');
                    const responses = [];
                    xhr.onload = () => {
                        let body = xhr.response;
                        if (body instanceof ArrayBuffer) {
                            body = new TextDecoder().decode(structuredClone(body, {transfer: [body]}));
                        }
                        responses.push(body instanceof Blob ? body.text() : body);
                        if (responses.length === 1) request('/next');
                        else Promise.all(responses).then(texts => {
                            document.body.dataset.playlists = texts.map(s => s.trim().split('\\n').pop()).join(',');
                        });
                    };
                    function request(url) {
                        xhr.open('GET', url);
                        xhr.responseType = %s;
                        xhr.send();
                    }
                    request('/first');
                </script>""" % json.dumps(response_type))
                candidates = self.scan("/case")
                self.assertEqual([p for p in self.server.requests if p != "/favicon.ico"], ["/case", "/first", "/next"])
                self.assertIn('data-playlists="next,part.ts"', self.rendered.read_text(encoding="utf-8"))
                self.assertEqual(candidates, [Candidate(self.origin + "/first", "HLS master")])

    def test_large_decoded_xhr_samples_only_binary_prefixes(self):
        compressed = gzip.compress(self.movie)
        for kind in ("text", "arraybuffer", "blob"):
            self.server.routes["/" + kind] = lambda handler: handler.reply(
                "application/octet-stream", compressed, **{"Content-Encoding": "gzip"})
        self.page("""<body><script>
            const types = ['text', 'arraybuffer', 'blob'];
            const xhr = new XMLHttpRequest();
            function next() {
                if (!types.length) { document.body.dataset.done = 'yes'; return; }
                const type = types.shift();
                xhr.open('GET', '/' + type);
                xhr.responseType = type;
                xhr.send();
            }
            xhr.onload = next;
            next();
        </script>""")
        samples = []
        inspect = browser_discovery.inspect_sample
        def measure(media, url, sample):
            if sample:
                samples.append((url, len(b64decode(sample["data"])), sample["complete"]))
            return inspect(media, url, sample)
        with patch.object(browser_discovery, "inspect_sample", measure):
            candidates = self.scan("/case")
        urls = [self.origin + "/" + kind for kind in ("arraybuffer", "blob")]
        self.assertCountEqual(candidates, [Candidate(url, "MP4") for url in urls])
        self.assertCountEqual(samples, [(url, SNIFF_BYTES, False) for url in urls])
        self.assertEqual([p for p in self.server.requests if p != "/favicon.ico"],
                         ["/case", "/text", "/arraybuffer", "/blob"])
        self.assertIn('data-done="yes"', self.rendered.read_text(encoding="utf-8"))

    def test_single_use_native_extensionless_mp4_plays_from_the_original_response(self):
        seen = []
        def native(handler):
            seen.append((handler.headers.get("Range"), handler.headers.get("Cookie"), handler.headers.get("Referer")))
            if len(seen) > 1 or seen[-1][1:] != ("ticket=native", self.origin + "/case"):
                return handler.send_error(403)
            with contextlib.suppress(ConnectionError):
                handler.reply("application/octet-stream", self.movie)
        self.server.routes["/play?id=42"] = native
        self.page("""<video muted playsinline autoplay onplaying="document.body.dataset.playing='yes'"></video><script>
            document.cookie = 'ticket=native';
            document.querySelector('video').src = '/play?id=42';
        </script>""")
        lengths = []
        inspect = browser_discovery.inspect_body
        def measure(media, url, body, **options):
            lengths.append(len(body))
            return inspect(media, url, body, **options)
        from playwright.async_api import CDPSession
        packets = []
        send = CDPSession.send
        async def observe_packets(session, method, params=None, **options):
            if method == "Network.streamResourceContent":
                session.on("Network.dataReceived", lambda event: packets.append(event["dataLength"])
                           if event.get("data") else None)
            return await send(session, method, params, **options)
        with patch.object(browser_discovery, "inspect_body", measure), patch.object(CDPSession, "send", observe_packets):
            self.assertEqual(self.scan("/case"), [Candidate(self.origin + "/play?id=42", "MP4")])
        self.assertEqual(seen, [("bytes=0-", "ticket=native", self.origin + "/case")])
        self.assertEqual(len(lengths), 1)
        self.assertLessEqual(lengths[0], SNIFF_BYTES)
        self.assertGreater(sum(packets), 0)
        self.assertLess(sum(packets), MAX_MANIFEST_BYTES)
        self.assertIn('data-playing="yes"', self.rendered.read_text(encoding="utf-8"))

    def test_reused_native_source_and_ignored_range_nonmedia_do_not_generate_probes(self):
        seen = []
        def serve(handler):
            seen.append((handler.path, handler.headers.get("Range")))
            with contextlib.suppress(ConnectionError):
                handler.reply("application/octet-stream", self.movie if handler.path == "/movie" else bytes(len(self.movie)),
                              **{"Cache-Control": "no-store"})
        self.server.routes["/movie"] = self.server.routes["/binary"] = serve
        self.page("""<video muted autoplay></video><video muted autoplay></video><script>
            const [movie, other] = document.querySelectorAll('video');
            movie.onplaying = () => {
                if (!document.body.dataset.reloaded) { document.body.dataset.reloaded = 'yes'; movie.load(); }
                else other.src = '/binary';
            };
            movie.src = '/movie';
        </script>""")
        self.assertEqual(self.scan("/case"), [Candidate(self.origin + "/movie", "MP4")])
        self.assertEqual(seen, [("/movie", "bytes=0-"), ("/movie", "bytes=0-"), ("/binary", "bytes=0-")])

    def test_concurrent_native_samples_release_playback_and_stop_cdp_payloads_independently(self):
        playing = Event()
        observed = []
        pad = 512 * 1024
        movie = self.movie[:28] + (pad + 8).to_bytes(4) + b"free" + bytes(pad) + self.movie[28:]
        def serve(handler):
            if self.server.requests.count(handler.path) > 1:
                return handler.send_error(403)
            if handler.path == "/slow":
                observed.append(playing.wait(3))
                sleep(0.3)
            with contextlib.suppress(ConnectionError):
                handler.reply("application/octet-stream", movie)
        def started(handler):
            playing.set()
            handler.reply("text/plain", b"ok")
        self.server.routes["/slow"] = self.server.routes["/feature"] = serve
        self.server.routes["/playing"] = started
        self.page("""<video muted autoplay></video><video muted autoplay></video><script>
            const [slow, feature] = document.querySelectorAll('video');
            slow.src='/slow'; feature.onplaying = () => fetch('/playing'); feature.src='/feature';
        </script>""")
        from playwright.async_api import CDPSession
        send = CDPSession.send
        packet_sizes = {}
        async def count_packets(session, method, params=None, **options):
            if method == "Network.streamResourceContent":
                request = params["requestId"]
                sizes = packet_sizes[request] = []
                session.on("Network.dataReceived", lambda e: sizes.append(e["dataLength"])
                           if e["requestId"] == request and e.get("data") else None)
            return await send(session, method, params, **options)
        with patch.object(CDPSession, "send", count_packets):
            self.assertCountEqual(self.scan("/case"), [Candidate(self.origin + path, "MP4") for path in ("/slow", "/feature")])
        self.assertEqual(observed, [True])
        self.assertEqual([self.server.requests.count(path) for path in ("/slow", "/feature")], [1, 1])
        self.assertEqual(len(packet_sizes), 2)
        for sizes in packet_sizes.values():
            self.assertGreater(sum(sizes), 0)
            self.assertLess(sum(sizes), MAX_MANIFEST_BYTES)

    def test_single_use_native_bursts_sample_each_original_and_release_playback(self):
        from playwright.async_api import CDPSession
        send = CDPSession.send
        traffic = {}
        async def observe_packets(session, method, params=None, **options):
            if method == "Network.streamResourceContent":
                request_id = params["requestId"]
                traffic[request_id] = 0
                def count(event):
                    if event["requestId"] == request_id:
                        traffic[request_id] += len(event.get("data", ""))
                session.on("Network.dataReceived", count)
                result = await send(session, method, params, **options)
                traffic[request_id] += len(result["bufferedData"])
                return result
            return await send(session, method, params, **options)

        for media_flags in ([True] * 6, [False, False, True]):
            with self.subTest(media_flags=media_flags):
                self.server.requests.clear()
                traffic.clear()
                paths = [f"/original{i}" for i in range(len(media_flags))]
                media_origin = self.origin if all(media_flags) else self.origin.replace("127.0.0.1", "localhost")
                def single_use(handler):
                    if self.server.requests.count(handler.path) != 1:
                        return handler.send_error(403)
                    movie = self.movie if media_flags[paths.index(handler.path)] else bytes(len(self.movie))
                    with contextlib.suppress(ConnectionError):
                        handler.reply("application/octet-stream", movie, **{"Access-Control-Allow-Origin": self.origin})
                for path in paths:
                    self.server.routes[path] = single_use
                self.page("""<body><script>
                    for (const path of PATHS) {
                        const v = document.createElement('video');
                        v.autoplay = v.muted = true;
                        v.crossOrigin = 'anonymous';
                        v.onplaying = () => document.body.dataset['p' + path.slice(-1)] = 'yes';
                        document.body.append(v); v.src = path;
                    }
                </script></body>""".replace("PATHS", json.dumps([media_origin + p for p in paths])))
                with patch.object(CDPSession, "send", observe_packets):
                    self.assertCountEqual(self.scan("/case"), [Candidate(media_origin + p, "MP4")
                                          for p, playable in zip(paths, media_flags) if playable])
                self.assertEqual([self.server.requests.count(p) for p in paths], [1] * len(paths))
                self.assertEqual(len(traffic), len(paths))
                for size in traffic.values():
                    self.assertGreater(size, 0)
                    self.assertLess(size, MAX_MANIFEST_BYTES)
                html = self.rendered.read_text(encoding="utf-8")
                for i, playable in enumerate(media_flags):
                    if playable:
                        self.assertIn(f'data-p{i}="yes"', html)

    def test_native_single_use_long_master_groups_member_past_signature(self):
        self.page("""<video muted autoplay></video><script>
            document.querySelector('video').src='/original'; fetch('/child');
        </script>""")
        body = b'#EXTM3U\n' + b'#padding\n' * 1200 + b'#EXT-X-STREAM-INF:BANDWIDTH=1\nchild\n' + b'#pad\n' * 430000
        def serve(handler):
            if self.server.requests.count(handler.path) != 1:
                return handler.send_error(403)
            with contextlib.suppress(ConnectionError):
                handler.reply("application/octet-stream", body)
        self.server.routes["/original"] = serve
        self.server.routes["/child"] = ("application/octet-stream", b"#EXTM3U\n#EXTINF:1,\ns.ts\n")
        self.assertEqual(self.scan("/case"), [Candidate(self.origin + "/original", "HLS master")])
        self.assertEqual(self.server.requests.count("/original"), 1)

    def test_native_probe_does_not_follow_redirect_with_original_credentials(self):
        self.page("""<video muted autoplay></video><script>
            document.cookie = 'ticket=private';
            document.querySelector('video').src='/native'; fetch('/startup');
        </script>""")
        reached = []
        def native(handler):
            if handler.headers.get("Range") == f"bytes=0-{MAX_MANIFEST_BYTES}":
                reached.append(handler.headers.get("Cookie"))
                handler.send_response(302)
                handler.send_header("Location", self.origin.replace("127.0.0.1", "localhost") + "/unexpected")
                handler.end_headers()
                return
            with contextlib.suppress(ConnectionError):
                handler.reply("application/octet-stream", bytes(MAX_MANIFEST_BYTES + 1))
        self.server.routes["/native"] = native
        self.server.routes["/unexpected"] = ("text/plain", b"redirected")
        from playwright.async_api import CDPSession, Error
        send = CDPSession.send
        async def without_stream(session, method, params=None, **options):
            if method == "Network.streamResourceContent":
                raise Error("Native response stream unavailable")
            return await send(session, method, params, **options)
        with patch.object(CDPSession, "send", without_stream):
            self.assertEqual(self.scan("/case"), [Candidate(self.origin + self.server.master, "HLS master")])
        self.assertEqual(reached, ["ticket=private"])
        self.assertNotIn("/unexpected", self.server.requests)

    def test_rendered_unicode_surrogate_and_original_bytes(self):
        self.page(r"""<p>雪🎬</p><script>document.querySelector('p').append('\ud800');
            fetch('/startup');</script>""")
        expected = self.server.routes["/case"][1]
        with patch("builtins.input", return_value=self.origin + "/case"), patch.object(
            video_fetch, "downloads_folder", return_value=self.rendered.parent
        ), patch("download_video.download", return_value=("test", self.rendered.parent / "video.mp4")) as downloader, \
                contextlib.redirect_stdout(StringIO()):
            self.assertEqual(video_fetch.main(), 0)
        dump, = self.rendered.parent.glob("Video Fetch/*/page.dump")
        selected, folder = downloader.call_args.args
        self.assertEqual(selected, Candidate(self.origin + self.server.master, "HLS master"))
        self.assertEqual(folder, dump.parent)
        self.assertEqual(dump.read_bytes(), expected)
        self.assertIn("雪🎬�", dump.with_name("rendered.dump").read_text(encoding="utf-8"))

    def test_dump_failure_preserves_candidates_and_no_media_timeout(self):
        self.page("<script>fetch('/startup');</script>")
        for path, expected in (("/case", 0), ("/no-media", 1)):
            with self.subTest(path=path):
                def save_in_directory(body):
                    dump = self.rendered.parent / "page.dump"
                    dump.write_bytes(body)
                    self.rendered.mkdir(exist_ok=True)
                    return dump
                output = StringIO()
                async def after_ready(controls, page, browser_error):
                    self.assertEqual(await page.title(), "Empty player")
                    raise asyncio.TimeoutError
                ready_deadline = (patch.object(browser_discovery.PlayControls, "activate", after_ready)
                                  if expected else contextlib.nullcontext())
                with patch("builtins.input", return_value=self.origin + path), patch.object(
                    video_fetch, "save_dump", side_effect=save_in_directory
                ), patch("download_video.download", return_value=("test", self.rendered.parent / "video.mp4")), \
                        patch.object(browser_discovery, "discover_browser", side_effect=lambda url, dest, **kwargs:
                    discover_browser(url, dest, timeout=15, **kwargs)), ready_deadline, contextlib.redirect_stdout(output):
                    self.assertEqual(video_fetch.main(), expected)
                self.assertIn("Could not save rendered.dump:", output.getvalue())
                self.assertNotIn("Rendered HTML:", output.getvalue())
                self.assertIn("Saved HTML:", output.getvalue())
                if expected:
                    self.assertIn("No HLS or MP4 source found within 15 seconds", output.getvalue())
                else:
                    self.assertIn(self.origin + self.server.master, output.getvalue())

    def test_real_no_media_timeout_still_saves_rendered_page(self):
        with self.assertRaisesRegex(BrowserDiscoveryError, "No HLS or MP4 source found within 8 seconds"):
            self.scan("/no-media", timeout=8)
        self.assertIn("Empty player", self.rendered.read_text(encoding="utf-8"))

    def test_pre_navigation_deadlines_report_stage_and_original_dump_at_entry_point(self):
        from playwright.async_api import Browser, BrowserType, Page
        self.page("<p>Waiting for the player</p>")
        cases = ((None, BrowserType, "launch", "launching Chromium"),
                 (Path("package"), BrowserType, "launch", "launching Microsoft Edge or Google Chrome"),
                 (None, Browser, "new_context", "setting up browser observation"),
                 (None, Page, "goto", "navigating to the video page"))
        for root, target, method, stage in cases:
            with self.subTest(stage=stage):
                output = StringIO()
                with patch("builtins.input", return_value=self.origin + "/case"), contextlib.redirect_stdout(output), \
                     patch.object(video_fetch, "downloads_folder", return_value=self.rendered.parent), \
                     patch.object(browser_discovery.package_runtime, "ROOT", root), \
                     patch.object(target, method, AsyncMock(side_effect=asyncio.TimeoutError)):
                    self.assertEqual(video_fetch.main(), 1)
                self.assertIn(stage, output.getvalue())
                self.assertNotIn("No HLS or MP4", output.getvalue())
                dump = Path(output.getvalue().split("Original HTML: ")[1].strip())
                self.assertEqual(dump.read_bytes(), self.server.routes["/case"][1])
