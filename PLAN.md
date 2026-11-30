# Video Fetch implementation plan

Step 1 is verified on Windows. Steps 2–4 are planned. [Release behavior and sample sources](docs/product.md) apply throughout.

## Step 1 - Save the HTML dump and discover static media

**Depends on** No prior step. **Outcome** A double-clickable Windows launcher accepts a URL and reports the saved page.dump and any static candidates.

**Scope** Implement the URL prompt, per-run directory, HTTP retrieval, source preservation and static discovery. Resolve relative sources and identify direct media input. Display useful errors in a window that stays readable.

**Verify** Double-click the launcher and paste a local fixture URL that redirects to HTML containing a relative playlist and a direct MP4 source. Compare the dump bytes with the served HTML and the candidates with their expected absolute URLs. Repeat with empty input, unreachable URL and a page without video. On the Mux index confirm the adaptive Big Buck Bunny master appears. Preserve the first run when repeating the URL.

**Windows verification, November 30, 2026**

- The user double-clicked `Video Fetch.cmd` in Explorer, entered `http://127.0.0.1:62711/watch`, and confirmed the dump path, both candidates, and the window staying open. The launcher followed the redirect to `/site/page.html` and reported `http://127.0.0.1:62711/assets/adaptive/master.m3u8?x=1&y=2` and `http://127.0.0.1:62711/assets/clip.mp4`.
- Two launcher runs saved `page.dump` under `D:\Libraries\Downloads\Video Fetch` in `2026-11-30_13-35-22_ixn7i1c1` and `2026-11-30_13-35-24_y5zpd17a`. Both matched the 187 served HTML bytes after gzip decoding (SHA-256 `bbdcfe975fe248d71d3a2eeb46b80b93795228460029165c2d9d02914dddd918`). Rechecking the first file after the second run gave the same hash.
- With fixture origin `http://127.0.0.1:59503`, `/pages/watch/plain.html` yielded `/pages/watch/streams/master.m3u8?token=a%2Fb&v=1` and `/pages/clip.mp4?download=1`. The launcher identified `/direct-hls` and `/direct.mp4` as HLS and MP4. For `/no-video` it retained the dump and reported no static sources. Blank input produced an input error, and `http://127.0.0.1:1/unreachable` produced a connection-refused retrieval error.
- The [Mux index](https://test-streams.mux.dev/) yielded eight labeled HLS candidates, including **Big Buck Bunny - adaptive qualities** at `https://test-streams.mux.dev/x36xhzz/x36xhzz.m3u8`. The live master contained five variants up to 1920×1080. The launcher saved the index in `D:\Libraries\Downloads\Video Fetch\2026-11-30_13-35-27_gctiapi8\page.dump`.

To repeat the checks, run `py -3 -m unittest discover -s tests -v`. For an Explorer run, start `py -3 tests/step1_fixture.py`, double-click the launcher, and paste the fixture URL it prints.

## Step 2 - Discover media requested by a scripted player

**Depends on** Step 1. **Outcome** The same launcher identifies a stream that becomes available only after Play.

**Scope** Choose a Windows-compatible browser automation dependency at the start of this step. Demonstrate request observation before navigation and Play activation against a short local player fixture before committing to its install requirements. Add the browser fallback, separate rendered.dump, bounded timeout and candidate grouping. Recognize a master by its content and associate child playlists with it.

**Verify** Use a fixture whose initial HTML omits the playlist and whose Play handler fetches an extensionless HLS master from an endpoint discovered at runtime. Check the fixture request log for Play-triggered retrieval and compare the reported master with the expected URL. Confirm both dumps exist, the original is unchanged, and a player that never serves media times out with a readable result.

## Step 3 - Download the selected video at the best available quality

**Depends on** Steps 1 and 2. **Outcome** Pasting a single-video page URL produces one playable local video through yt-dlp.

**Scope** Connect discovery to yt-dlp, handle ambiguous titles, retain necessary request context, and merge separate streams using FFmpeg. Report selected formats and the final path only after successful completion.

**Verify** Run local fixtures for direct MP4, HLS with multiple resolutions, and separate audio/video. Include a master with the best rendition listed last and a player serving a lower rendition during discovery. Use ffprobe to compare final dimensions, audio presence and duration with fixture expectations. Exercise a page with two distinct titles and confirm only the chosen title downloads. Interrupt a transfer and check that the launcher reports an incomplete run.

## Step 4 - Verify the Windows first-run experience

**Depends on** Step 3 and network access for the public sample. **Outcome** A new Windows user can set up the dependencies and complete a download from Explorer.

**Scope** Document the actual setup, output location and dependency diagnostics. Exercise the full launcher workflow without developer tools or LLM services.

**Verify** Follow setup on a clean Windows account, double-click the launcher, paste the Mux HTML page and select the adaptive Big Buck Bunny title. Record the master, available formats, chosen formats, output dimensions, duration, audio and paths. Compare against the current master and play the finished file. Repeat with the Step 2 fixture and with a missing required dependency. Confirm actionable feedback and retained dumps where HTML was fetched.
