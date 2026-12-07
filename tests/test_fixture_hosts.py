"""Check that the manual fixtures can serve a separate test PC on a chosen address."""

from http.client import HTTPConnection
from shutil import which
from tempfile import TemporaryDirectory
from threading import Thread
import unittest

import step2_fixture
import step3_fixture
import step5_fixture


class FixtureHostOptionTests(unittest.TestCase):
    def test_host_defaults_to_loopback_and_accepts_an_address(self):
        for module in (step2_fixture, step3_fixture, step5_fixture):
            with self.subTest(module=module.__name__):
                self.assertEqual(module.parse_args([]).host, "127.0.0.1")
                self.assertEqual(module.parse_args(["--host", "192.0.2.10"]).host, "192.0.2.10")
        self.assertEqual(step2_fixture.parse_args([]).port, 8766)
        self.assertEqual(step3_fixture.alternate_host("127.0.0.1"), "localhost")
        self.assertEqual(step3_fixture.alternate_host("192.0.2.10"), "192.0.2.10")


@unittest.skipUnless(which("ffmpeg"), "Requires FFmpeg")
class FixtureHostServingTests(unittest.TestCase):
    def serve(self, server_class, host=None):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        server = server_class(directory.name, 0, host) if host else server_class(directory.name)
        self.addCleanup(server.server_close)
        if hasattr(server, "quiet"):
            server.quiet = True
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(server.shutdown)
        return server

    def get(self, server, path, headers=None):
        connection = HTTPConnection("127.0.0.1", server.server_port, timeout=10)
        self.addCleanup(connection.close)
        connection.request("GET", path, headers=headers or {})
        response = connection.getresponse()
        return response.status, response.read()

    def test_default_servers_bind_and_print_loopback(self):
        for server_class, module in ((step2_fixture.PlayerServer, step2_fixture),
                                     (step3_fixture.Step3Server, step3_fixture),
                                     (step5_fixture.Step5Server, step5_fixture)):
            with self.subTest(module=module.__name__):
                server = self.serve(server_class)
                origin = f"http://127.0.0.1:{server.server_port}"
                self.assertEqual(server.server_address[0], "127.0.0.1")
                self.assertEqual(server.origin, origin)
                printed = [line for line in module.describe(server) if "://" in line]
                self.assertTrue(printed)
                self.assertTrue(all(line.count("://") == 1 and f"{origin}/" in line for line in printed), printed)
        self.assertIn(b'href="http://localhost:', server.choice)

    def test_chosen_host_is_bound_printed_and_accepted_by_the_player_checks(self):
        # "localhost" binds the IPv4 loopback address under a different name from the default.
        player = self.serve(step2_fixture.PlayerServer, "localhost")
        origin = f"http://localhost:{player.server_port}"
        self.assertEqual(player.server_address[0], "127.0.0.1")
        self.assertEqual(step2_fixture.describe(player)[:2],
                         [f"Player: {origin}/watch", f"Expected master: {origin}{player.master}"])
        self.assertEqual(step2_fixture.describe(player)[3], f"No media: {origin}/no-media")
        self.assertEqual(self.get(player, "/watch"), (200, step2_fixture.WATCH_HTML))

        step3 = self.serve(step3_fixture.Step3Server, "localhost")
        origin = f"http://localhost:{step3.server_port}"
        lines = step3_fixture.describe(step3)
        self.assertEqual(lines[:len(step3_fixture.PATHS)], [origin + path for path in step3_fixture.PATHS])
        self.assertEqual(step3.mirror_host, "localhost")
        media = {"Cookie": "viewer=allowed", "X-Media-Ticket": "ticket=step3", "User-Agent": "Chrome/1"}
        self.assertEqual(self.get(step3, "/stream/start", {**media, "Referer": origin + "/frame"})[0], 302)
        loopback = f"http://127.0.0.1:{step3.server_port}/frame"
        self.assertEqual(self.get(step3, "/stream/start", {**media, "Referer": loopback})[0], 403)

        step5 = self.serve(step5_fixture.Step5Server, "localhost")
        origin = f"http://localhost:{step5.server_port}"
        self.assertEqual(step5.media_origin, origin)
        self.assertTrue(all(line.startswith(origin + "/") for line in step5_fixture.describe(step5)))
        self.assertEqual(self.get(step5, "/watch"), (200, step5_fixture.WATCH))

    def test_mirror_keeps_the_ticket_only_when_it_is_the_same_origin(self):
        same = self.serve(step3_fixture.Step3Server, "localhost")
        origin = f"http://localhost:{same.server_port}"
        media = {"Cookie": "viewer=allowed", "X-Media-Ticket": "ticket=step3", "User-Agent": "Chrome/1",
                 "Referer": origin + "/frame"}
        connection = HTTPConnection("127.0.0.1", same.server_port, timeout=10)
        self.addCleanup(connection.close)
        connection.request("GET", "/stream/high/packed.bin", headers={**media, "Host": f"localhost:{same.server_port}"})
        redirect = connection.getresponse()
        redirect.read()
        self.assertEqual(redirect.status, 302)
        location = redirect.getheader("Location")
        self.assertTrue(location.startswith(origin + "/mirror/packed.bin?"), location)
        size = same.directory.joinpath("high", "init.mp4").stat().st_size
        span = f"bytes=0-{size - 1}"
        followed = {"Host": f"localhost:{same.server_port}", "X-Media-Ticket": "ticket=step3", "Range": span}
        status, body = self.get(same, location[len(origin):], followed)
        self.assertEqual((status, len(body)), (206, size))

        cross = self.serve(step3_fixture.Step3Server)
        path = "/mirror/packed.bin?sig=m%2F%2b&key=two"
        other = cross.directory.joinpath("high", "init.mp4").stat().st_size
        host = {"Host": f"localhost:{cross.server_port}", "Range": f"bytes=0-{other - 1}"}
        self.assertEqual(self.get(cross, path, {**host, "X-Media-Ticket": "ticket=step3"})[0], 403)
        self.assertEqual(self.get(cross, path, host)[0], 206)


if __name__ == "__main__":
    unittest.main()
