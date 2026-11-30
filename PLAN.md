# Video Fetch implementation plan

All steps are planned. [Release behavior and sample sources](docs/product.md) apply throughout.

## Step 1 - Save the HTML dump and discover static media

**Depends on** No prior step. **Outcome** A double-clickable Windows launcher accepts a URL and reports the saved page.dump and any static candidates.

**Scope** Implement the URL prompt, per-run directory, HTTP retrieval, source preservation and static discovery. Resolve relative sources and identify direct media input. Display useful errors in a window that stays readable.

**Verify** Double-click the launcher and paste a local fixture URL that redirects to HTML containing a relative playlist and a direct MP4 source. Compare the dump bytes with the served HTML and the candidates with their expected absolute URLs. Repeat with empty input, unreachable URL and a page without video. On the Mux index confirm the adaptive Big Buck Bunny master appears. Preserve the first run when repeating the URL.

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
