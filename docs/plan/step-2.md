# Step 2 — Discover media requested by a scripted player

[Plan index](../../PLAN.md)

**Depends on** Step 1. **Outcome** The same launcher identifies a stream that becomes available only after Play.

**Scope** Choose a Windows-compatible browser automation dependency at the start of this step. Demonstrate request observation before navigation and Play activation against a short local player fixture before committing to its install requirements. Add the browser fallback, separate rendered.dump, bounded timeout and candidate grouping. Recognize a master by its content and associate child playlists with it.

**Verify** Use a fixture whose initial HTML omits the playlist and whose Play handler fetches an extensionless HLS master from an endpoint discovered at runtime. Check the fixture request log for Play-triggered retrieval and compare the reported master with the expected URL. Confirm both dumps exist, the original is unchanged, and a player that never serves media times out with a readable result.

**Windows verification, November 30, 2026**

- Before adopting Playwright, an isolated Python 3.14 probe launched Playwright 1.65.2 with Chromium headless shell 159.0.8154.6. A listener installed before navigation to `http://127.0.0.1:64577/watch` saw `/watch`, `/frame` and `/on-load`. Clicking the embedded Play button issued `/play`, then `/stream/manifest?ticket=be0da01adb7b453a9082df396a3dddb8`, a child playlist, initialization file and fragment. The one-second, locally generated 128×72 clip played from a blob URL.
- With the dependencies installed for the current user, `Video Fetch.cmd` accepted `http://127.0.0.1:63315/watch`. The fixture logged two page requests (original fetch and browser navigation), then `/frame`, `/on-load`, `/play`, the issued master, `/stream/low/index.m3u8`, `/stream/low/init.mp4` and `/stream/low/index0.m4s`, in order. The sole result was **HLS master** at `http://127.0.0.1:63315/stream/manifest?ticket=58aeef1de11e413a86e58b121a40177b`. The fixture served it as `application/octet-stream`.
- The same run saved both dumps under `D:\Libraries\Downloads\Video Fetch\2026-11-30_14-05-08_txn5v4ys`. The 240 bytes in `page.dump` matched the served page byte for byte (SHA-256 `320b981bf976723bc599d2be966c5c03190e7e3635ce061c7df08d767109a9c1`). The top-level `rendered.dump` contained `data-player="playing"`.
- At `http://127.0.0.1:63315/auto`, a frame requested the master during load through a redirect. The launcher listed that master and **Independent trailer** at `http://127.0.0.1:63315/catalog/trailer.m3u8`, resolved from a dynamically inserted frame link. The fixture saw no Play click.
- For `http://127.0.0.1:63315/no-media`, the launcher reported browser discovery failure within the configured 30-second discovery window, printed both dump paths under `2026-11-30_14-05-20_26v89dlk` and exited 1. The full process took 33.09 seconds including Python startup, retrieval and shutdown. A run without the Python package and a second with an empty Chromium cache each retained the original dump and printed the corresponding installation command.
- The launcher reported the two static candidates at `http://127.0.0.1:62950/start` and identified `http://127.0.0.1:62950/direct.mp4` directly. The Mux index returned eight labeled static candidates including **Big Buck Bunny - adaptive qualities**. Its master again advertised five variants, up to 1920×1080. [Mux index](https://test-streams.mux.dev/) · [Adaptive master](https://test-streams.mux.dev/x36xhzz/x36xhzz.m3u8)
- All 17 tests passed with `py -3 -m unittest discover -s tests -v`, including grouping redirected variants, alternate renditions and fragments while retaining unrelated sources.

**To repeat** Install the browser dependencies in Command Prompt with `py -3 -m pip install playwright` and `py -3 -m playwright install chromium --only-shell`. With FFmpeg on PATH, start `py -3 tests/step2_fixture.py`. Double-click `Video Fetch.cmd` and paste the printed player URL. The server prints its expected master and logs each request. Use the printed no-media URL to exercise the timeout.
