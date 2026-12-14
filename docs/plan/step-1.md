# Step 1 — Save the HTML dump and discover static media

[Plan index](../../PLAN.md)

**Depends on** No prior step. **Outcome** A double-clickable Windows launcher accepts a URL and reports the saved page.dump and any static candidates.

**Scope** Implement the URL prompt, per-run directory, HTTP retrieval, source preservation and static discovery. Resolve relative sources and identify direct media input. Display useful errors in a window that stays readable.

**Verify** Double-click the launcher and paste a local fixture URL that redirects to HTML containing a relative playlist and a direct MP4 source. Compare the dump bytes with the served HTML and the candidates with their expected absolute URLs. Repeat with empty input, unreachable URL and a page without video. On the Mux index confirm the adaptive Big Buck Bunny master appears. Preserve the first run when repeating the URL.

**Windows verification, November 30, 2026**

- The user double-clicked `Video Fetch.cmd` in Explorer, entered `http://127.0.0.1:62711/watch`, and confirmed the dump path, both candidates, and the window staying open. The launcher followed the redirect to `/site/page.html` and reported `http://127.0.0.1:62711/assets/adaptive/master.m3u8?x=1&y=2` and `http://127.0.0.1:62711/assets/clip.mp4`.
- Two launcher runs saved `page.dump` under `D:\Libraries\Downloads\Video Fetch` in `2026-11-30_13-35-22_ixn7i1c1` and `2026-11-30_13-35-24_y5zpd17a`. Both matched the 187 served HTML bytes after gzip decoding (SHA-256 `bbdcfe975fe248d71d3a2eeb46b80b93795228460029165c2d9d02914dddd918`). Rechecking the first file after the second run gave the same hash.
- With fixture origin `http://127.0.0.1:59503`, `/pages/watch/plain.html` yielded `/pages/watch/streams/master.m3u8?token=a%2Fb&v=1` and `/pages/clip.mp4?download=1`. The launcher identified `/direct-hls` and `/direct.mp4` as HLS and MP4. For `/no-video` it retained the dump and reported no static sources. Blank input produced an input error, and `http://127.0.0.1:1/unreachable` produced a connection-refused retrieval error.
- The [Mux index](https://test-streams.mux.dev/) yielded eight labeled HLS candidates, including **Big Buck Bunny - adaptive qualities** at `https://test-streams.mux.dev/x36xhzz/x36xhzz.m3u8`. The live master contained five variants up to 1920×1080. The launcher saved the index in `D:\Libraries\Downloads\Video Fetch\2026-11-30_13-35-27_gctiapi8\page.dump`.

To repeat the checks, run `py -3 -m unittest discover -s tests -v`. For an Explorer run, start `py -3 tests/step1_fixture.py`, double-click the launcher, and paste the fixture URL it prints.
