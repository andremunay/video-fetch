"""Ad filtering through Chromium, the selected media relay, and both prompts."""

from base64 import b64encode
import asyncio
from contextlib import redirect_stdout
from hashlib import sha256
from http.server import ThreadingHTTPServer
from io import StringIO
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
from threading import Event, Thread, enumerate as threads
from time import monotonic
import unittest
from unittest.mock import Mock, patch
from urllib.request import Request, urlopen

import browser_discovery
from browser_download import BrowserMP4, browser_downloads, discover_in_session
import download_video
from step3_fixture import generate
from test_step3_regressions import FixtureHandler
import video_fetch


class FilteredPlayerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        if shutil.which("ffmpeg"):
            generate(Path(temp.name), "small", "128x72", hls=False)
            cls.movie = (Path(temp.name) / "small" / "clip.mp4").read_bytes()

    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), FixtureHandler)
        self.server.requests = []
        self.routes = self.server.routes = {}
        self.origin = f"http://127.0.0.1:{self.server.server_port}"
        self.addCleanup(self.server.server_close)
        thread = Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(self.server.shutdown)
        self.ad_filter = video_fetch.AdFilter()

    def page(self, html, path="/watch"):
        self.routes[path] = html.encode(), "text/html"

    def paths(self):
        return [path for _, path, _ in self.server.requests]

    def scan(self, path="/watch", timeout=8):
        try:
            return browser_discovery.discover_browser(self.origin + path, self.folder / "rendered.dump",
                                                     timeout=timeout, ad_filter=self.ad_filter)
        except browser_discovery.BrowserDiscoveryError as error:
            if "Install Playwright" in str(error) or "Chromium is missing" in str(error):
                self.skipTest(str(error))
            raise

    def run_cli(self, *answers, timeout=8):
        discover_browser = browser_discovery.discover_browser
        output = StringIO()
        with patch("builtins.input", side_effect=[self.origin + "/watch", *answers]), redirect_stdout(output), \
                patch.object(video_fetch, "downloads_folder", return_value=self.folder), \
                patch.object(browser_discovery, "discover_browser", side_effect=lambda url, rendered, **opts:
                             discover_browser(url, rendered, timeout=timeout, **opts)):
            status = video_fetch.main()
        log = output.getvalue()
        if "Install Playwright" in log or "Chromium is missing" in log:
            self.skipTest(log)
        return status, log

    @unittest.skipUnless(all(shutil.which(tool) for tool in ("yt-dlp", "ffprobe", "ffmpeg")), "Needs download tools")
    def test_embedded_worker_only_mp4_downloads_in_original_session(self):
        self.page('<iframe src="/player"></iframe>')
        self.page("""<title>Fixture feature</title><video muted></video><script>
            (async () => {
                await navigator.serviceWorker.register('/worker.js');
                await navigator.serviceWorker.ready;
                if (!navigator.serviceWorker.controller) await new Promise(resolve =>
                    navigator.serviceWorker.addEventListener('controllerchange', resolve, {once:true}));
                document.querySelector('video').src = '/session/' + 'feature#fixture';
            })();
        </script>""", "/player")
        movie = b64encode(self.movie).decode()
        script = """self.addEventListener('activate', e => e.waitUntil(clients.claim()));
            self.addEventListener('fetch', e => {
                if (!new URL(e.request.url).pathname.startsWith('/session/')) return;
                if (!e.request.url.endsWith('#fixture')) return;
                const bytes = Uint8Array.from(atob('MOVIE'), c => c.charCodeAt(0));
                const range = /bytes=(\\d+)-(\\d*)/.exec(e.request.headers.get('Range') || 'bytes=0-');
                const first = Number(range[1]), last = Math.min(Number(range[2] || bytes.length-1), bytes.length-1);
                e.respondWith(new Response(bytes.slice(first,last+1), {status:206, headers:{
                    'Content-Type':'video/mp4', 'Content-Range':'bytes '+first+'-'+last+'/'+bytes.length
                }}));
            });""".replace("MOVIE", movie)
        self.routes["/worker.js"] = script.encode(), "text/javascript"
        generate(self.folder, "different", "256x144", hls=False)
        other_movie = (self.folder / "different" / "clip.mp4").read_bytes()
        self.routes["/session/feature"] = other_movie, "video/mp4"
        self.assertNotEqual(sha256(other_movie).digest(), sha256(self.movie).digest())
        download = download_video.download
        def check_range_then_download(candidate, folder):
            with download_video.relayed(candidate) as local:
                with urlopen(Request(local, headers={"Range": "bytes=37-95"})) as partial:
                    self.assertEqual(partial.status, 206)
                    self.assertEqual(partial.headers["Content-Range"], f"bytes 37-95/{len(self.movie)}")
                    self.assertEqual(partial.read(), self.movie[37:96])
            return download(candidate, folder)
        with patch.object(download_video, "download", side_effect=check_range_then_download):
            status, log = self.run_cli()
        self.assertEqual(status, 0, log)
        self.assertIn("Automatically selected: Fixture feature", log)
        self.assertIn("browser session", log)
        folder, = (self.folder / "Video Fetch").iterdir()
        self.assertEqual((folder / "video.mp4").read_bytes(), self.movie)
        self.assertEqual((folder / "page.dump").read_bytes(), self.routes["/watch"][0])
        self.assertTrue((folder / "rendered.dump").is_file())
        self.assertNotIn("/session/feature", self.paths())

    @unittest.skipUnless(all(shutil.which(tool) for tool in ("yt-dlp", "ffprobe", "ffmpeg")), "Needs download tools")
    def test_sampled_mp4_keeps_its_worker_or_network_transport(self):
        self.page('<iframe src="/player"></iframe>')
        generate(self.folder, "origin", "256x144", hls=False)
        other_movie = (self.folder / "origin" / "clip.mp4").read_bytes()
        # A valid MP4 free-space box makes the network response too large
        # for whole-body inspection, so its original fetch must be sampled.
        padding = browser_discovery.MAX_MANIFEST_BYTES
        other_movie += (padding + 8).to_bytes(4, "big") + b"free" + bytes(padding)
        self.assertNotEqual(other_movie, self.movie)
        self.routes["/opaque"] = other_movie, "application/octet-stream"
        self.routes["/worker.js"] = (f"""
            onactivate = e => e.waitUntil(clients.claim());
            onfetch = e => {{
                if (new URL(e.request.url).pathname !== '/opaque') return;
                if (e.request.url.endsWith('#lookup'))
                    e.respondWith(new Response('player configuration', {{headers: {{'Content-Type':'application/octet-stream'}}}}));
                if (e.request.url.endsWith('#feature'))
                    e.respondWith(new Response(Uint8Array.from(atob('{b64encode(self.movie).decode()}'),
                        c => c.charCodeAt(0)), {{headers: {{'Content-Type':'application/octet-stream'}}}}));
            }};""".encode(), "text/javascript")
        self.routes["/dedicated.js"] = (b"fetch('/opaque#feature').then(r => r.arrayBuffer()).then(b => postMessage(b,[b]));",
                                        "text/javascript")
        for mode, play in (
            ("fetch", "play(await (await fetch('/opaque#feature')).blob())"),
            ("xhr", """const xhr = new XMLHttpRequest(); xhr.open('GET','/opaque#feature');
                       xhr.responseType = 'blob'; xhr.onload = () => play(xhr.response); xhr.send()"""),
            ("dedicated", "new Worker('/dedicated.js').onmessage = e => play(new Blob([e.data], {type:'video/mp4'}))"),
            ("native", "document.querySelector('video').src = '/opaque#feature'"),
            ("network", """await new Promise(resolve => {
                    const xhr = new XMLHttpRequest(); xhr.open('GET','/opaque#lookup');
                    xhr.responseType = 'blob'; xhr.onload = resolve; xhr.send();
                });
                play(await (await fetch('/opaque#network')).blob())"""),
        ):
            with self.subTest(mode=mode):
                self.page("""<video muted></video><script>(async () => {
                    await navigator.serviceWorker.register('/worker.js');
                    await navigator.serviceWorker.ready;
                    if (!navigator.serviceWorker.controller) await new Promise(r =>
                        navigator.serviceWorker.addEventListener('controllerchange', r, {once:true}));
                    const play = blob => document.querySelector('video').src = URL.createObjectURL(blob);
                """ + play + "})();</script>", "/player")
                runs = self.folder / "Video Fetch"
                previous = set(runs.glob("*"))
                self.server.requests.clear()
                status, log = self.run_cli(timeout=browser_discovery.DISCOVERY_TIMEOUT)
                self.assertEqual(status, 0, log)
                folder, = set(runs.iterdir()) - previous
                expected = other_movie if mode == "network" else self.movie
                self.assertEqual(sha256((folder / "video.mp4").read_bytes()).digest(), sha256(expected).digest(), log)
                self.assertEqual((folder / "page.dump").read_bytes(), self.routes["/watch"][0])
                self.assertEqual("/opaque" in self.paths(), mode == "network")

    def test_stalled_worker_lookups_share_deadline_and_keep_browser_transport(self):
        self.page("""<script>(async () => {
            await navigator.serviceWorker.register('/worker.js');
            await navigator.serviceWorker.ready;
            if (!navigator.serviceWorker.controller) await new Promise(r => navigator.serviceWorker.oncontrollerchange=r);
            await Promise.all(Array.from({length:5}, (_, i) => fetch('/worker-movie-' + i)));
        })();</script>""")
        self.routes["/worker.js"] = (b"""onactivate = e => e.waitUntil(clients.claim());
            onfetch = e => { if (new URL(e.request.url).pathname.startsWith('/worker-movie-'))
                e.respondWith(new Response('worker', {headers: {'Content-Type':'video/mp4'}})); };""", "text/javascript")
        captured, release = [], Event()
        capture = BrowserMP4.capture
        async def slow(source):
            captured.append(source.url)
            while not release.is_set():
                await asyncio.sleep(0.05)
            return await capture(source)
        timeout = 12
        with (browser_downloads(), patch.object(BrowserMP4, "capture", slow),
              patch.object(browser_discovery, "REQUEST_GRACE", timeout)):
            started = monotonic()
            candidates = self.scan(timeout=timeout)
            self.assertLess(monotonic() - started, timeout + 2)
            self.assertEqual(len(candidates), 5)
            self.assertCountEqual(captured, [c.url for c in candidates])
            self.assertTrue(all(c.browser_mp4 for c in candidates))
            release.set()
            with download_video.relayed(candidates[-1]) as local, urlopen(local) as response:
                self.assertEqual(response.read(), b"worker")
        self.assertFalse(any(t.name == "Video Fetch browser" for t in threads()))
        self.assertFalse(any(p.startswith("/worker-movie-") for p in self.paths()))

    def test_retry_releases_discarded_browser_before_next_discovery(self):
        released = Event()
        candidate = video_fetch.Candidate(self.origin + "/worker", "MP4", browser_mp4=Mock())
        async def scan(retain):
            try:
                await retain([candidate])
            finally:
                released.set()
            return [candidate]
        def discover(url, path, **opts):
            if "ad_filter" in opts:
                opts["ad_filter"].interrupted_play = True
                return discover_in_session(scan)
            self.assertTrue(released.is_set())
            self.assertFalse(any(t.name == "Video Fetch browser" for t in threads()))
            return [video_fetch.Candidate(self.origin + "/retry", "MP4")]
        with browser_downloads(), patch.object(browser_discovery, "discover_browser", side_effect=discover):
            result = video_fetch.browser_candidates(self.origin, self.folder / "page.dump", self.ad_filter,
                                                    lambda **opts: True)
            self.assertEqual(result[0].url, self.origin + "/retry")

    def test_ad_redirect_discards_session_only_after_its_last_candidate(self):
        released = Event()
        playback = video_fetch.Playback(page=self.origin + "/watch")
        titles = [video_fetch.Candidate(self.origin + "/" + path, "MP4", path, playback=playback, browser_mp4=Mock(),
                                        ad_filter=self.ad_filter) for path in ("first", "second")]
        async def scan(retain):
            try:
                await retain(titles)
            finally:
                released.set()
            return titles
        def download(candidate, folder):
            if candidate in titles:
                self.assertFalse(released.is_set())
                self.ad_filter.reject_root(candidate.url, candidate.playback)
                raise download_video.DownloadError("Filtered redirect")
            return "mp4", folder / "video.mp4"
        def rediscover(*args):
            self.assertTrue(released.is_set())
            self.assertFalse(any(t.name == "Video Fetch browser" for t in threads()))
            return [video_fetch.Candidate(self.origin + "/new", "MP4")]
        self.page("<title>Worker feature</title>")
        with (patch.object(video_fetch, "discover_page", side_effect=lambda *args: (discover_in_session(scan), self.folder)),
              patch.object(video_fetch, "browser_candidates", side_effect=rediscover) as retry,
              patch.object(download_video, "download", side_effect=download)):
            self.assertEqual(video_fetch.run(self.origin + "/watch", choose=lambda items, **opts: items[0]), 0)
            retry.assert_called_once()

    def test_native_redirect_chain_and_redirected_script_do_not_reach_ads_or_selection(self):
        self.page("""<body><a href="/feature.mp4">Feature</a><script src="/control"></script>
            <video muted autoplay></video><script>document.querySelector('video').src='/n1.mp4'</script>""")
        self.routes["/n1.mp4"] = lambda h: h.redirect("/n2.mp4")
        self.routes["/n2.mp4"] = lambda h: h.redirect("/ads/clip.mp4")
        self.routes["/control"] = lambda h: h.redirect("/ads/control.js")
        self.routes["/ads/control.js"] = b"fetch('/ran');document.body.innerHTML += '<a href=/sponsor.mp4>Sponsor</a>'", "text/javascript"
        titles = self.scan()
        self.assertEqual([c.label for c in titles], ["Feature"])
        self.assertIn("/n2.mp4", self.paths())
        self.assertIn("/control", self.paths())
        self.assertFalse({"/ads/clip.mp4", "/ads/control.js", "/ran"} & set(self.paths()))

    def test_only_user_navigation_and_its_http_redirects_are_exempt(self):
        for navigate in ('<script>location.assign("/ads/landing")</script>',
                         '<meta http-equiv="refresh" content="0;url=/ads/landing">'):
            with self.subTest(navigate=navigate):
                self.page('<a href="/feature.mp4">Feature</a>' + navigate, "/ads/watch-page")
                self.routes["/watch"] = lambda h: h.redirect("/ads/watch-page")
                self.page('<a href="/sponsor.mp4">Sponsor</a>', "/ads/landing")
                self.server.requests.clear()
                try:
                    self.scan(timeout=5)
                except browser_discovery.NoBrowserMedia:
                    pass  # A blocked navigation can replace the page with Chromium's error document.
                self.assertIn("/ads/watch-page", self.paths())
                self.assertNotIn("/ads/landing", self.paths())
                self.assertTrue(self.ad_filter.matched)

    def test_nonmedia_explicit_generic_document_does_not_offer_retry(self):
        self.routes["/ads/watch-plain"] = b"Plain document", "text/plain"
        with self.assertRaises(browser_discovery.NoBrowserMedia):
            self.scan("/ads/watch-plain", timeout=4)
        self.assertFalse(self.ad_filter.matched)

    def test_connected_anchor_loses_its_source_but_removed_anchor_stays_eligible(self):
        self.page("""<body><a id="change" href="/pending.mp4">Pending</a>
            <a id="leave" href="/feature.mp4">Feature</a><script>
            setTimeout(() => {change.href='/ads/final.mp4';leave.remove()}, 1400)</script>""")
        self.assertEqual([c.label for c in self.scan()], ["Feature"])

    def test_single_use_cacheable_ticket_with_and_without_ad_traffic(self):
        def ticket(h):
            if self.paths().count("/ticket") > 1:
                return h.send_error(410)
            h.reply(b"ready", "text/plain", headers={"Cache-Control": "public, max-age=600"})
        self.routes["/ticket"] = ticket
        for ad in ("", "await fetch('/ads/check').catch(() => {});"):
            with self.subTest(ad=ad):
                self.page("""<body><script>(async () => {
                    await (await fetch('/ticket')).text(); """ + ad + """
                    if ((await fetch('/ticket')).ok) {
                        const a=document.createElement('a');a.href='/feature.mp4';a.textContent='Feature';document.body.append(a);
                    }
                })()</script>""")
                self.server.requests.clear()
                self.assertEqual([c.label for c in self.scan()], ["Feature"])
                self.assertEqual(self.paths().count("/ticket"), 1)
                self.assertNotIn("/ads/check", self.paths())

    @unittest.skipUnless(shutil.which("ffmpeg"), "Requires FFmpeg")
    def test_worker_cannot_play_or_execute_matched_responses_and_still_serves_feature(self):
        self.routes["/movie"] = self.movie, "video/mp4"
        self.routes["/sw.js"] = b"""
            onactivate = event => event.waitUntil(clients.claim());
            onfetch = event => {
                const url = new URL(event.request.url);
                if (url.pathname === '/ads/preroll.mp4') event.respondWith(fetch('/movie'));
                if (url.pathname === '/ads/synthetic.js') event.respondWith(new Response("fetch('/ran-script')",
                    {headers:{'Content-Type':'text/javascript'}}));
                if (url.pathname === '/feature') event.respondWith(new Response('#EXTM3U\\n#EXT-X-STREAM-INF:BANDWIDTH=1\\nvariant.m3u8\\n',
                    {headers:{'Content-Type':'application/vnd.apple.mpegurl'}}));
            }""", "text/javascript"
        self.page("""<body><video muted autoplay onplaying="fetch('/played-sw')"></video><script>
            (async () => {
                await navigator.serviceWorker.register('/sw.js'); await navigator.serviceWorker.ready;
                if (!navigator.serviceWorker.controller) await new Promise(r => navigator.serviceWorker.oncontrollerchange=r);
                document.querySelector('video').src='/ads/preroll.mp4';
                const script=document.createElement('script');script.src='/ads/synthetic.js';document.body.append(script);
                const feature=await fetch('/feature'); if ((await feature.text()).includes('variant')) await fetch('/legit');
            })()</script>""")
        player = self.routes["/watch"]
        for embedded in (False, True):
            with self.subTest(embedded=embedded):
                self.server.requests.clear()
                self.ad_filter = video_fetch.AdFilter()
                origin = self.origin
                if embedded:
                    origin = f"http://localhost:{self.server.server_port}"
                    self.routes["/frame"] = player
                    self.page(f'<iframe src="{origin}/frame"></iframe>')
                with redirect_stdout(StringIO()) as out:
                    titles = self.scan(timeout=12)
                self.assertEqual([(c.url, c.kind) for c in titles], [(origin + "/feature", "HLS master")])
                self.assertIn("/legit", self.paths())
                self.assertFalse({"/movie", "/played-sw", "/ran-script", "/feature"} & set(self.paths()))
                self.assertIn("Blocked likely ad request", out.getvalue())
                self.assertTrue(self.ad_filter.matched)

    def test_static_redirect_rejections_survive_browser_fallback_and_reset_on_retry(self):
        self.page("""<body><a href="/a.m3u8">A</a><a href="/b.m3u8">B</a></body>""")
        for path in ("/a.m3u8", "/b.m3u8"):
            self.routes[path] = lambda h: h.redirect("/ads/title.m3u8")
        with patch("download_video.download", return_value=("test", self.folder / "video.mp4")) as download:
            status, log = self.run_cli("r", "2", timeout=5)
        self.assertEqual(status, 0, log)
        self.assertEqual(log.count("Chromium opened"), 2)
        self.assertEqual(download.call_args.args[0].url, self.origin + "/b.m3u8")
        self.assertNotIn("/ads/title.m3u8", self.paths())
        folder, = (self.folder / "Video Fetch").iterdir()
        self.assertEqual((folder / "page.dump").read_bytes(), self.routes["/watch"][0])
        for name in ("rendered.dump", "rendered-retry.dump"):
            self.assertTrue((folder / name).is_file())

    def test_mixed_static_grouping_loss_reports_no_eligible_titles(self):
        self.page('<a href="/ad.mp4">Ad</a><a href="/a.m3u8">A</a><a href="/b.m3u8">B</a>')
        for first, second in (("a", "b"), ("b", "a")):
            self.routes[f"/{first}.m3u8"] = (f"#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=10\n{second}.m3u8\n".encode(),)
        with patch("browser_discovery.discover_browser", side_effect=browser_discovery.NoBrowserMedia("no titles")):
            with patch.object(video_fetch, "downloads_folder", return_value=self.folder), redirect_stdout(StringIO()) as out:
                video_fetch.discover_page(self.origin + "/watch", video_fetch.fetch(self.origin + "/watch"), lambda: False)
        self.assertIn("no eligible sources after filtering", out.getvalue())
        self.assertNotIn("only likely ads", out.getvalue())

    @unittest.skipUnless(all(shutil.which(tool) for tool in ("yt-dlp", "ffprobe", "ffmpeg")), "Needs download tools")
    def test_selected_single_hls_or_mp4_redirect_reaches_browser_feature(self):
        for ext in ("m3u8", "mp4"):
            with self.subTest(ext=ext):
                self.server.requests.clear()
                self.page(f"""<body><a href="/entry.{ext}">Static source</a>
                    <script>const a=document.createElement('a'); a.href=['/movie','mp4'].join('.');
                    a.textContent='Feature'; document.body.append(a)</script>""")
                self.routes[f"/entry.{ext}"] = lambda h: h.redirect("/middle")
                self.routes["/middle"] = lambda h: h.redirect("/ads/media.mp4")
                self.routes["/ads/media.mp4"] = self.routes["/movie.mp4"] = self.movie, "video/mp4"
                status, log = self.run_cli()
                self.assertEqual(status, 0, log)
                self.assertIn("Automatically selected: Feature", log)
                self.assertNotIn("/ads/media.mp4", self.paths())
                self.assertIn("/movie.mp4", self.paths())
                self.assertEqual(self.paths().count(f"/entry.{ext}"), 1)
                self.assertIn("Stream found (1 title)", log)

    @unittest.skipUnless(all(shutil.which(tool) for tool in ("yt-dlp", "ffprobe", "ffmpeg")), "Needs download tools")
    def test_relay_filters_player_alternative_and_keeps_unselected_title_unrequested(self):
        self.page("""<video title="Feature"><source src="/entry.mp4"><source src="/movie.mp4"></video>
            <a href="/unused.mp4">Unused</a>""")
        self.routes["/entry.mp4"] = lambda h: h.redirect("/ads/preroll.mp4")
        self.routes["/movie.mp4"] = self.routes["/ads/preroll.mp4"] = self.movie, "video/mp4"
        status, log = self.run_cli("1")
        self.assertEqual(status, 0, log)
        self.assertIn("/entry.mp4", self.paths())
        self.assertIn("/movie.mp4", self.paths())
        self.assertFalse({"/ads/preroll.mp4", "/unused.mp4"} & set(self.paths()))

    @unittest.skipUnless(all(shutil.which(tool) for tool in ("yt-dlp", "ffprobe", "ffmpeg")), "Needs download tools")
    def test_rejected_chosen_title_returns_to_chooser_before_touching_remaining_mp4(self):
        self.page('<a href="/entry.mp4">Selected</a><a href="/other.mp4">Other</a>')
        self.routes["/entry.mp4"] = lambda h: h.redirect("/ads/preroll.mp4")
        self.routes["/ads/preroll.mp4"] = self.routes["/other.mp4"] = self.movie, "video/mp4"
        for answer in ("q", "1"):
            with self.subTest(answer=answer):
                self.server.requests.clear()
                status, log = self.run_cli("1", answer)
                self.assertEqual(status, int(answer == "q"), log)
                self.assertEqual("/other.mp4" in self.paths(), answer == "1")
                self.assertNotIn("/ads/preroll.mp4", self.paths())
        with patch.object(video_fetch, "downloads_folder", return_value=self.folder):
            self.assertEqual(video_fetch.run(self.origin + "/entry.mp4"), 0)
        self.assertIn("/ads/preroll.mp4", self.paths())

    def test_successful_play_with_incidental_blocked_ad_needs_no_retry(self):
        self.page("""<button>Play</button><script>
            document.querySelector('button').onclick = async () => {
                await fetch('/ads/incidental').catch(() => {});
                await (await fetch('/feature')).text();
            };</script>""")
        self.routes["/feature"] = b"#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=1\nvariant.m3u8\n", "application/vnd.apple.mpegurl"
        with patch("download_video.download", return_value=("test", self.folder / "video.mp4")) as download:
            status, log = self.run_cli()
        self.assertEqual(status, 0, log)
        self.assertNotIn("A Play request was filtered", log)
        self.assertNotIn("/ads/incidental", self.paths())
        self.assertEqual(download.call_args.args[0].url, self.origin + "/feature")

    def test_blocked_play_with_trailer_allows_continue_retry_and_cancel(self):
        self.page("""<body><button>Play</button><script>
            const a=document.createElement('a'); a.href=['/trailer','mp4'].join('.'); a.textContent='Trailer';
            document.body.append(a); document.querySelector('button').onclick=async () => {
                await fetch('/preroll/enable'); await fetch('/feature');
            };</script></body>""")
        self.routes["/preroll/enable"] = b"OK", "text/plain"
        self.routes["/feature"] = b"#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=1\nvariant.m3u8\n", "application/vnd.apple.mpegurl"
        for answers, chosen in [(("c",), "/trailer.mp4"), (("q",), None), (("r", "1"), "/feature")]:
            with self.subTest(answers=answers):
                self.server.requests.clear()
                with patch("download_video.download", return_value=("test", self.folder / "video.mp4")) as download:
                    status, log = self.run_cli(*answers, timeout=7)
                self.assertIn("A Play request was filtered", log)
                self.assertEqual(status, 0 if chosen else 1, log)
                if chosen:
                    self.assertEqual(download.call_args.args[0].url, self.origin + chosen, log)
                else:
                    download.assert_not_called()
                self.assertEqual("/preroll/enable" in self.paths(), answers[0] == "r")
                folder = max((self.folder / "Video Fetch").iterdir(), key=lambda p: p.stat().st_ctime_ns)
                self.assertEqual((folder / "page.dump").read_bytes(), self.routes["/watch"][0])
                self.assertTrue((folder / "rendered.dump").is_file())
                self.assertEqual((folder / "rendered-retry.dump").exists(), answers[0] == "r")

    @unittest.skipUnless(all(shutil.which(tool) for tool in ("yt-dlp", "ffprobe", "ffmpeg")), "Needs download tools")
    def test_blocked_play_script_with_trailer_prompts_before_downloading(self):
        self.page("""<body><button>Play</button><script>
            const trailer=document.createElement('a'); trailer.href=['/trailer','mp4'].join('.');
            trailer.textContent='Trailer'; document.body.append(trailer);
            document.querySelector('button').onclick = () => {
                const script=document.createElement('script'); script.src='/preroll/bootstrap.js';
                script.onload=() => {
                    document.body.dataset.player='playing';
                    fetch('/feature');
                };
                document.head.appendChild(script);
            };</script></body>""")
        self.routes["/preroll/bootstrap.js"] = b"window.playerReady = true;", "text/javascript"
        self.routes["/trailer.mp4"] = self.routes["/feature"] = self.movie, "video/mp4"
        for answers, chosen in [(('q',), None), (('c',), "/trailer.mp4"), (('r', '1'), "/feature")]:
            with self.subTest(answers=answers):
                self.server.requests.clear()
                status, log = self.run_cli(*answers, timeout=7)
                self.assertIn("A Play request was filtered", log)
                self.assertEqual(status, int(chosen is None), log)
                self.assertEqual("/preroll/bootstrap.js" in self.paths(), answers[0] == "r")
                self.assertEqual("/trailer.mp4" in self.paths(), chosen == "/trailer.mp4")
                self.assertEqual("/feature" in self.paths(), chosen == "/feature")
                folder = max((self.folder / "Video Fetch").iterdir(), key=lambda p: p.stat().st_ctime_ns)
                self.assertEqual((folder / "page.dump").read_bytes(), self.routes["/watch"][0])
                self.assertNotIn(b'data-player="playing"', (folder / "rendered.dump").read_bytes())
                self.assertEqual((folder / "video.mp4").exists(), chosen is not None)
                retry = folder / "rendered-retry.dump"
                self.assertEqual(retry.exists(), answers[0] == "r")
                if retry.exists():
                    self.assertIn(b'data-player="playing"', retry.read_bytes())

    def test_delayed_play_script_redirect_stays_attributed_to_play(self):
        self.page("""<body><button>Play</button><a href="/trailer.mp4">Trailer</a><script>
            const script=document.createElement('script'); document.head.append(script);
            document.querySelector('button').onclick = () => setTimeout(() => {
                script.src='/bootstrap';
            }, 150);
            </script></body>""")
        self.routes["/bootstrap"] = lambda h: h.redirect("/preroll/bootstrap.js")
        self.assertEqual([c.label for c in self.scan(timeout=7)], ["Trailer"])
        self.assertIn("/bootstrap", self.paths())
        self.assertNotIn("/preroll/bootstrap.js", self.paths())
        self.assertTrue(self.ad_filter.interrupted_play)

    def test_unrelated_blocked_script_does_not_interrupt_play(self):
        self.page("""<body><button>Play</button><a href="/trailer.mp4">Trailer</a><script>
            document.querySelector('button').onclick = () => fetch('/play');
            setTimeout(() => {
                const script=document.createElement('script'); script.src='/preroll/unrelated.js';
                document.head.append(script);
            }, 1800);
            </script></body>""")
        self.routes["/play"] = b"OK", "text/plain"
        self.assertEqual([c.label for c in self.scan(timeout=7)], ["Trailer"])
        self.assertIn("/play", self.paths())
        self.assertNotIn("/preroll/unrelated.js", self.paths())
        self.assertTrue(self.ad_filter.matched)
        self.assertFalse(self.ad_filter.interrupted_play)

    def test_successful_script_play_with_incidental_blocked_script_needs_no_retry(self):
        self.page("""<body><button>Play</button><script>
            document.querySelector('button').onclick = () => {
                const incidental=document.createElement('script'); incidental.src='/preroll/incidental.js';
                const feature=document.createElement('script'); feature.src='/player.js';
                document.head.append(incidental, feature);
            };
            </script></body>""")
        self.routes["/player.js"] = b"fetch('/feature')", "text/javascript"
        self.routes["/feature"] = b"#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=1\nvariant.m3u8\n", "application/vnd.apple.mpegurl"
        self.assertEqual([c.url for c in self.scan(timeout=7)], [self.origin + "/feature"])
        self.assertNotIn("/preroll/incidental.js", self.paths())
        self.assertTrue(self.ad_filter.matched)
        self.assertFalse(self.ad_filter.interrupted_play)


class RetryWindowTests(unittest.TestCase):
    def test_retry_keys_continue_cancel_and_retained_rendered_preference(self):
        import tkinter as tk
        from progress_window import ProgressWindow

        root = tk.Tk()
        self.addCleanup(root.destroy)
        window = ProgressWindow(root)
        window.active = Mock()
        event = {"kind":"retry", "message":"A Play request was filtered", "allow_continue":True}
        for button, key, answer in [(window.retry,"<Return>",True), (window.retry,"<space>",True),
                                    (window.continue_titles,"<Return>","continue")]:
            with self.subTest(key=key, answer=answer):
                window.show(event)
                root.update()
                button.focus_force()
                root.update()
                button.event_generate(key)
                root.update()
                window.active.send.assert_called_once_with(answer)
                window.retry_unfiltered()
                window.active.send.assert_called_once()
                self.assertFalse(window.retry.winfo_ismapped())
                self.assertFalse(window.continue_titles.winfo_ismapped())
                window.active.reset_mock()
        window.show(event)
        window.interrupt()
        window.active.stop.assert_called_once()
        self.assertFalse(window.awaiting_retry)
        with TemporaryDirectory() as temp:
            window.folder = Path(temp)
            for name in ("page.dump","rendered.dump","rendered-retry.dump"):
                (window.folder / name).touch()
            window.finish(1)
            self.assertEqual(window.rendered.name,"rendered-retry.dump")
            self.assertEqual(window.html.name,"page.dump")
            self.assertFalse(window.continue_titles.winfo_ismapped())
