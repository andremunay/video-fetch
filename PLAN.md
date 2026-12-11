# Video Fetch implementation plan

Steps 1 through 11 have verification evidence below. Video Fetch 1.0.0.0 is live as a free Microsoft Store app. Step 11 is done: andremunay.com/video-fetch links to the Store listing, and a clean account installed from it. Steps 12 and 13 are planned. Step 12 adds a notarized Mac app for Apple silicon, downloaded from andremunay.com, and Step 13 tests the first update on both platforms. For the public release, a visitor will go from the Software section of andremunay.com to a free Microsoft Store listing, install Video Fetch, paste a link and open the saved video. GitHub will host the source. Microsoft will sign and distribute the certified MSIX and deliver updates. [Release behavior and sample sources](docs/product.md) · [Microsoft Store distribution](https://learn.microsoft.com/en-us/windows/apps/package-and-deploy/choose-distribution-path)

The public film example throughout this plan is *Big Buck Bunny* © 2008 Blender Foundation, www.bigbuckbunny.org, licensed under CC BY 3.0. Keep the credits when sharing the complete film. [Credit instructions](https://peach.blender.org/about/) · [License](https://creativecommons.org/licenses/by/3.0/)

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

**Windows verification, November 30, 2026**

- Before adopting Playwright, an isolated Python 3.14 probe launched Playwright 1.65.2 with Chromium headless shell 159.0.8154.6. A listener installed before navigation to `http://127.0.0.1:64577/watch` saw `/watch`, `/frame` and `/on-load`. Clicking the embedded Play button issued `/play`, then `/stream/manifest?ticket=be0da01adb7b453a9082df396a3dddb8`, a child playlist, initialization file and fragment. The one-second, locally generated 128×72 clip played from a blob URL.
- With the dependencies installed for the current user, `Video Fetch.cmd` accepted `http://127.0.0.1:63315/watch`. The fixture logged two page requests (original fetch and browser navigation), then `/frame`, `/on-load`, `/play`, the issued master, `/stream/low/index.m3u8`, `/stream/low/init.mp4` and `/stream/low/index0.m4s`, in order. The sole result was **HLS master** at `http://127.0.0.1:63315/stream/manifest?ticket=58aeef1de11e413a86e58b121a40177b`. The fixture served it as `application/octet-stream`.
- The same run saved both dumps under `D:\Libraries\Downloads\Video Fetch\2026-11-30_14-05-08_txn5v4ys`. The 240 bytes in `page.dump` matched the served page byte for byte (SHA-256 `320b981bf976723bc599d2be966c5c03190e7e3635ce061c7df08d767109a9c1`). The top-level `rendered.dump` contained `data-player="playing"`.
- At `http://127.0.0.1:63315/auto`, a frame requested the master during load through a redirect. The launcher listed that master and **Independent trailer** at `http://127.0.0.1:63315/catalog/trailer.m3u8`, resolved from a dynamically inserted frame link. The fixture saw no Play click.
- For `http://127.0.0.1:63315/no-media`, the launcher reported browser discovery failure within the configured 30-second discovery window, printed both dump paths under `2026-11-30_14-05-20_26v89dlk` and exited 1. The full process took 33.09 seconds including Python startup, retrieval and shutdown. A run without the Python package and a second with an empty Chromium cache each retained the original dump and printed the corresponding installation command.
- The launcher reported the two static candidates at `http://127.0.0.1:62950/start` and identified `http://127.0.0.1:62950/direct.mp4` directly. The Mux index returned eight labeled static candidates including **Big Buck Bunny - adaptive qualities**. Its master again advertised five variants, up to 1920×1080. [Mux index](https://test-streams.mux.dev/) · [Adaptive master](https://test-streams.mux.dev/x36xhzz/x36xhzz.m3u8)
- All 17 tests passed with `py -3 -m unittest discover -s tests -v`, including grouping redirected variants, alternate renditions and fragments while retaining unrelated sources.

**To repeat** Install the browser dependencies in Command Prompt with `py -3 -m pip install playwright` and `py -3 -m playwright install chromium --only-shell`. With FFmpeg on PATH, start `py -3 tests/step2_fixture.py`. Double-click `Video Fetch.cmd` and paste the printed player URL. The server prints its expected master and logs each request. Use the printed no-media URL to exercise the timeout.

## Step 3 - Download the selected video at the best available quality

**Depends on** Steps 1 and 2. **Outcome** Pasting a single-video page URL produces one playable local video through yt-dlp.

**Scope** Connect discovery to yt-dlp, handle ambiguous titles, retain necessary request context, and merge separate streams using FFmpeg. Report selected formats and the final path only after successful completion.

**Verify** Run local fixtures for direct MP4, HLS with multiple resolutions, and separate audio/video. Include a master with the best rendition listed last and a player serving a lower rendition during discovery. Use ffprobe to compare final dimensions, audio presence and duration with fixture expectations. Exercise a page with two distinct titles and confirm only the chosen title downloads. Interrupt a transfer and check that the launcher reports an incomplete run.

**Windows verification, November 30, 2026**

`Video Fetch.cmd` ran with yt-dlp 2026.06.09. Paths in the table are under `D:\Libraries\Downloads\Video Fetch`. Each saved video decoded successfully with FFmpeg and contained H.264 video and AAC audio.

| Input | Saved video | Format IDs | ffprobe dimensions and duration |
| --- | --- | --- | --- |
| `http://127.0.0.1:37973/direct.mp4`, first run | `2026-11-30_23-33-33_spjier9x\video.mp4` | `mp4` | 256×144, 2.000000 s |
| Same direct MP4, second run | `2026-11-30_23-33-35_6o9q31zc\video.mp4` | `mp4` | 256×144, 2.000000 s |
| `http://127.0.0.1:37845/watch` | `2026-11-30_23-27-40_o0wjl_yf\video.mp4` | `450` | 384×216, 2.187683 s |
| `http://127.0.0.1:37845/separate` | `2026-11-30_23-27-40_4qqt71u8\video.mp4` | `520+sound-English` | 320×180, 2.021333 s |
| `http://127.0.0.1:60768/choice`, entered `9`, then `2` | `2026-11-30_23-25-25_tyfx67wu\video.mp4` | `140` | 128×72, 2.187683 s |

- Both direct files had 52,434 bytes and matched SHA-256 `d8a85ff239877d42804d5ac782086f8f935f1b17612d143e0b43ea865b5e1b67`. The first file's hash matched before and after the second run. Each run had its own folder.
- The `/watch` fixture recorded Play, the redirect from `/stream/start` to `/stream/manifest?token=opaque%2F%2b`, and playback of the 128×72 variant. yt-dlp selected the last variant in the master, following its signed redirect to the 384×216 playlist. The media origin required the frame referrer, the browser User-Agent, the `viewer` cookie and `X-Media-Ticket`. The redirect to `localhost` preserved the signed URL and byte ranges `0–1354` and `1355–70643`, which returned HTTP 206 with neither the cookie nor `X-Media-Ticket`.
- The `/watch` `page.dump` retained all 240 served bytes with SHA-256 `320b981bf976723bc599d2be966c5c03190e7e3635ce061c7df08d767109a9c1`. Its `rendered.dump` contained `data-player="playing"` and had SHA-256 `3765bf1e41456381c4dc4387b6ded7a4db40581122a798732052a650f14688fa`.
- FFprobe packet hashes matched the generated source for all 24 H.264 and 95 AAC packets in both HLS downloads and in the merged separate-stream download. The combined HLS source durations matched the corresponding outputs. The split audio lasted 2.021333 seconds, matching the merged container duration.
- `/choice` grouped the rendition link under **Selected feature**, leaving two choices. The fixture saw playlist inspection and the selected title’s media payload, with no request to `/unused.mp4`. The matching `page.dump` had SHA-256 `97fc64d6217f537881004522659929270657dfe45348e5e215672ccf198f9a15`. A separate `Q` run exited 1 and retained only `page.dump` under `2026-11-30_23-27-40_r1qqpxvo`.
- Ctrl+C interrupted `http://127.0.0.1:37973/interrupt` after 64,512 bytes reached `video.mp4.part`. The launcher exited 1, reported an incomplete run, and kept `page.dump` and the partial file under `2026-11-30_23-35-52_hi54bm_n`. The dump matched SHA-256 `a3af740197ee32bbf0aad066f2c5897962858ea8be72e95c8b756ecdc5064d01`.
- The `http://127.0.0.1:37973/invalid` fixture served text at an MP4 URL. FFprobe rejected it and the launcher exited 1, kept `page.dump` under `2026-11-30_23-35-52_u8h6pg6n`, and printed neither a selected format nor a saved video path.
- `http://127.0.0.1:37973/truncated` closed the media response after sending 52,434 of 209,736 advertised bytes. yt-dlp failed after two retries. The launcher exited 1 and reported an incomplete run under `2026-11-30_23-32-23_6611bntf`, with a partial file and `page.dump` (SHA-256 `99cfbfbe683ec403f5f195380342b8d1264952b58d4c37802639d470226daf48`).
- The launcher saved the [Mux index](https://test-streams.mux.dev/) under `2026-11-30_23-27-40_35l39odw\page.dump` and listed seven choices, grouping the standalone 480p link under **Big Buck Bunny - adaptive qualities**. The [live master](https://test-streams.mux.dev/x36xhzz/x36xhzz.m3u8) had five variants. yt-dlp reported `240` at 320×184, `380` at 512×288, `480` at 848×480, `720` at 1280×720 and `1080` at 1920×1080. A format-only check through the selected candidate’s relay matched those formats and selected `1080`. Full public download and playback from Explorer are Step 6 checks.
- All 100 tests passed with `py -3 -m unittest discover -s tests -v`.

**To repeat** Have `yt-dlp.exe`, `ffmpeg` and `ffprobe` on PATH, and install the browser dependencies given in Step 2. Run `py -3 tests/step3_fixture.py`, open `Video Fetch.cmd` and enter the printed URLs. Use `9` then `2` on `/choice` and press Ctrl+C during `/interrupt` after transfer progress appears. Run `py -3 -m unittest discover -s tests -v` for the regression suite.

**Windows regression verification, December 1, 2026**

- With fixture origin `http://127.0.0.1:52171`, `Video Fetch.cmd` downloaded `/direct.mp4` at 256×144 (2.000 s), `/watch` at 384×216 (format `450`, 2.188 s), and `/separate` at 320×180 (formats `520+sound-English`, 2.021 s). FFprobe found audio in each. On `/choice`, entering `9` then `2` selected format `140` at 128×72 and the server received no request for `/unused.mp4`. The watch and choice HTML dumps matched the fixture bytes.
- `/invalid` failed frame decoding and `/truncated` exhausted two retries. Both exited 1 with the HTML retained. Ctrl+C during `http://127.0.0.1:56364/interrupt` also exited 1, reported an incomplete transfer and preserved the original dump.
- At `http://[::1]:64690/watch`, Chromium discovered a dynamically inserted MP4 link. The media endpoint required an HttpOnly cookie scoped to `/stream`. The launcher saved both dumps and the finished video.
- The live Mux index yielded seven titles. Through the adaptive Big Buck Bunny master, yt-dlp reported five formats and selected `1080` at 1920×1080 in a format-only check.

**Follow-up review checks, December 1, 2026**

- On the configured Feature/Trailer fixture, selecting Trailer downloaded its 128×72 file without requesting the feature's MP4. The single-title setup fixture chose 384×216 automatically. A Chromium fixture with two players sharing a source still showed two titles after one player reordered and expanded its source list.
- The one-use child playlist fixture downloaded 320×180 video with audio both when the HTML linked the master alone and when it also linked the child. The segment received the cookies from the selected redirect chain. The iframe fixture downloaded the protected 384×216 source using the embed document's referrer.
- At fixture origin `http://127.0.0.1:51611`, the Windows launcher selected format `450` for `/watch` (384×216, 2.188 s) and `520+sound-English` for `/separate` (320×180, 2.021 s). Both contained audio. Invalid media, a short transfer, and Ctrl+C each exited 1 with the HTML retained. The live Mux adaptive master still yielded five formats with `1080` selected in the format-only check.

- For the static referrer regression, the launcher downloaded `/movie.mp4` from four pages at `http://127.0.0.1:56146/watch/`, each with the query `?ticket=fixture`. The server observed two media requests per run. Both omitted `Referer` for `header` (HTTP no-referrer) and `link` (rel=noreferrer), sent only the origin for `meta` (origin policy), and sent the page URL with its query for `default`.

**Review remediation verification, December 1, 2026**

- On Windows Python 3.10.11, a master fetched live and a master read from the discovery cache each served a 2,280,048-byte uncached VOD playlist through its final marker. Both paths exercised disk spooling and BOM-prefixed UTF-8.
- With fixture origin `http://127.0.0.1:56202`, `Video Fetch.cmd` selected `450` for the played-low, best-last HLS case (384×216 with audio), and `520+sound-English` for separate audio (320×180 with audio). Selecting title 2 after invalid input downloaded its 128×72 video. Invalid media, a short response, and Ctrl+C each exited 1 and retained the original HTML.
- The live Mux index listed seven titles. yt-dlp evaluated five variants of the adaptive Big Buck Bunny master through the relay and selected 1920×1080 in a format-only check.

## Step 4 - Show progress in a Windows window

**Depends on** Step 3. **Outcome** A user who double-clicks the launcher can see what the app is doing from URL entry through verification of the saved video.

**Scope** Keep the window responsive during retrieval, discovery and download. Report actual milestones such as saving the original HTML, opening Chromium, pressing Play and waiting for a stream. Show elapsed time during discovery. During transfer, show percentage, speed and ETA when available, or bytes received when the total is unknown. Label separate video and audio transfers, merging and final verification. Preserve the title choice for ambiguous pages. On success offer to open the output folder. On failure show the failed stage and paths to available dumps.

**Verify** Launch from Explorer against the local Play-triggered player, separate-audio fixture and no-media fixture. Record the input URLs, observed stage labels and final paths. Compare the Play milestone with the fixture request log, confirm the window stays responsive during the no-media wait, and open the retained HTML after timeout. For separate streams, confirm each transfer is labeled and success appears only after the merged file passes verification.

**Windows verification, December 1, 2026**

Double-clicking `Video Fetch.cmd` in Explorer opened a single URL and progress window. It accepted successive URLs. Run folders below are under `D:\Libraries\Downloads\Video Fetch`.

- At `http://127.0.0.1:56149/watch`, the history showed **Saved HTML**, **Chromium opened**, **Waiting for a stream**, **Play clicked**, **Waiting for a stream**, **Stream found (1 title)** and **Automatically selected: manifest**. The fixture logged two visits to `/watch`, then `/frame`, `/play`, `/stream/start`, the extensionless master and the low playlist. yt-dlp downloaded format `450` from the master. FFprobe found 384×216 H.264 and AAC, 2.187683 s. **Open folder** opened `2026-12-01_10-54-40__jjwa7fv` in Explorer, containing `video.mp4`, `page.dump` and `rendered.dump`. The original matched all 240 fixture bytes, SHA-256 `320b981bf976723bc599d2be966c5c03190e7e3635ce061c7df08d767109a9c1`. On a repeat, **View rendered HTML** opened the rendered markup from `2026-12-01_11-00-23_p544k7lt` in Notepad, including `data-player="playing"`.
- At `http://127.0.0.1:56149/separate`, the history showed **Video transfer (520)** from 828 bytes to 100%, **Audio transfer (sound-English)** from 765 bytes to 100%, **Merging video and audio**, then **Verifying the saved video with FFmpeg**. The window reported **Verified · Download complete**, formats `520+sound-English`, and `2026-12-01_11-01-34_xbnxx1r9\video.mp4`. FFprobe found 320×180 H.264 video and AAC audio, 2.021333 s.
- At `http://127.0.0.1:8766/no-media`, the timer advanced while the window moved, maximized from 802×562 to 3440×1392 and restored. It displayed **Failed · Browser discovery** at 30 s and listed `page.dump` and `rendered.dump` in `2026-12-01_10-55-38_w6_w_zxk`. **View HTML** opened the original in Notepad showing `<title>Empty player</title><button>Play</button>`.
- At `http://127.0.0.1:56149/choice`, the chooser listed **Unused short** and **Selected feature**. Selecting the feature downloaded format `140` to `2026-12-01_10-56-43_f_dx6pjy\video.mp4` (128×72, AAC, 2.187683 s). The fixture logged no request for `/unused.mp4`. The [Mux index](https://test-streams.mux.dev/) offered seven titles, including **Big Buck Bunny - adaptive qualities** at the [adaptive master](https://test-streams.mux.dev/x36xhzz/x36xhzz.m3u8). The live master advertised five resolutions up to 1920×1080. Cancelling at the chooser retained `2026-12-01_10-57-20_k2djg_8z\page.dump`. The full public download is a Step 6 check.
- At `http://127.0.0.1:49705/unknown.mp4`, the MP4 response omitted Content-Length. The window showed **31,744 bytes received · 29.4 KiB/s** before completion. FFmpeg verified `2026-12-01_11-01-08_53fh54bl\video.mp4` (52,434 bytes). At `http://127.0.0.1:56149/invalid`, the text payload reached 100% transfer, then the window reported **Failed · FFmpeg verification**, with `page.dump` and the unverified file in `2026-12-01_10-58-30_mmiuhols`.
- At `http://127.0.0.1:56149/interrupt`, the window showed **26.5% · 423.4 KiB/s · ETA 0:22**. **Cancel** reported the interrupted media transfer and listed `page.dump` and a 4,876,853-byte `video.mp4.part` in `2026-12-01_10-59-09_zovxpvpc`. Process inspection found the worker and both yt-dlp processes had exited. Closing the window during a second transfer also stopped the worker and both downloader processes, removed its temporary working directory and retained both the HTML and a 3,534,851-byte partial file in `2026-12-01_10-59-41_uahww720`.

- Through the Python CLI, selecting `2` on the same `/choice` page exited 0 and saved format `140` in `2026-12-01_11-03-51_te_nrr58`. A Windows Ctrl+C event during the CLI `/interrupt` transfer exited 1, reported an incomplete run and retained its HTML in `2026-12-01_11-04-37_7k_d3eyq`.
- All 145 tests passed on Windows with Python 3.14.6 in 665.625 seconds, including transfer formatting, malformed progress recovery, the verified-success gate, worker cleanup and grandchild termination.

**To repeat** Start `py -3 tests/step3_fixture.py` for the download cases and `py -3 tests/step2_fixture.py` for the no-media case. Double-click `Video Fetch.cmd` and paste a printed URL. The Python CLI remains available with `py -3 video_fetch.py`. Run `py -3 -m unittest discover -s tests -v` for the regression suite.

**Review remediation verification, December 1, 2026**

Double-clicking `Video Fetch.cmd` in Explorer opened one progress window. The following runs used that same window. Output paths are under `D:\Libraries\Downloads\Video Fetch`.

- At `http://127.0.0.1:60927/watch`, **Saved HTML**, **Chromium opened**, **Waiting for a stream** and **Play clicked** matched the fixture's two visits to the page followed by `/frame`, `/play`, the extensionless master and playback of the low variant. yt-dlp selected format `450`. FFprobe found 384×216 H.264 and AAC, 2.187683 s, in `2026-12-01_11-57-23_csnvkj73\video.mp4`. The 240-byte original matched the fixture SHA-256 `320b981bf976723bc599d2be966c5c03190e7e3635ce061c7df08d767109a9c1`. The rendered HTML contained `data-player="playing"`.
- At `http://127.0.0.1:60927/separate`, **Video transfer (520)** showed ≈100.0% and then 100.0%. **Audio transfer (sound-English)** showed ≈50.0% and then 100.0%. **Merging video and audio** and **Verifying the saved video with FFmpeg** preceded **Verified · Download complete**. FFprobe found 320×180 H.264 and AAC, 2.021333 s, in `2026-12-01_11-59-27_7urbtg2k\video.mp4`.
- For the same 52,434-byte MP4 served with Content-Length at `http://127.0.0.1:61592/known.mp4` and without it at `/unknown.mp4`, the downloader emitted **60.5% · 49.0 KiB/s · ETA 0:00** and **31,744 bytes received · 48.9 KiB/s**, respectively. Both finished files matched the fixture bytes.
- At `http://127.0.0.1:60925/no-media`, the discovery clock advanced from 10 to 16 s while the window maximized and restored. It cleared when the 30-second wait ended with **Failed · Browser discovery**. The window listed both dumps in `2026-12-01_11-58-00_h9l6ezan`. **View HTML** opened the 48-byte original in Notepad, showing `<title>Empty player</title><button>Play</button>`.
- At `http://127.0.0.1:60927/interrupt`, the window showed **22.9% · 429.0 KiB/s · ETA 0:23**. **Cancel** restored the URL and Download controls and reported **Cancelled · Media transfer (mp4)**. It retained `page.dump` and a 4,878,937-byte `video.mp4.part` in `2026-12-01_12-00-19_hvujfhd6`. Real Windows Ctrl+C events during CLI runs on Python 3.12.10 and 3.14.6 each produced exit 1, an incomplete-run message and empty stderr.
- The worker regressions exercised malformed JSON, invalid event fields and a worker exiting with status 7 while a descendant held stdout and a scratch file open. The window recovered after each protocol failure, and scratch cleanup preserved the normal exit status. An interrupted six-byte HTML write left **View HTML** disabled. Cancellation just after atomic publication enabled it and recovered the full original before the saved event arrived.
- Both Python versions passed the 16 progress-window tests, including final diagnostic delivery with an inherited writer, Ctrl+C during a blocked 256 KiB CLI output write, and clearing discovery time. The batch launcher exited 1 with repair instructions for a broken Tcl initialization script and a missing application import. All 15 static retrieval tests passed on Python 3.14.6, including a simulated disk-full error during the original HTML write.

- The final Windows suite passed all 155 tests in 647.950 seconds on Python 3.14.6. An earlier run returned child playlists in the compressed-master browser test. That test passed on its targeted rerun and in the final suite.

## Step 5 - Filter likely ads during video discovery

**Depends on** Step 4. **Outcome** A page with a recognizable ad MP4 in its HTML and a feature revealed only after Play downloads the feature through the same launcher.

**Scope** Apply conservative local ad rules to static and browser-discovered candidates. Continue into Chromium when static discovery yields only filtered sources. Install Playwright request filtering before navigation and offer a retry with filtering disabled if the player fails. Preserve the original HTML. Keep legitimate third-party media and ambiguous titles eligible for selection. Pass the selected title's master playlist to yt-dlp for quality selection.

**Verify** Use a short local page with a static ad MP4, a browser-requested ad and a Play-triggered feature master. Record the URL, fixture request log, offered titles and saved file. Confirm the ad MP4 remains in the original dump, the browser ad request is blocked, and the downloaded video matches the feature. Repeat with a legitimate third-party clip and two unrelated titles to check the choices. Use a fixture whose player requires a blocked request to confirm that retrying without filtering recovers playback.

**Windows launcher verification, December 1, 2026**

Explorer opened the checked-in launcher via `explorer.exe "F:\Repository\video-fetch\Video Fetch.cmd"`. The same progress window accepted the feature, title chooser and recovery runs. Output paths are under `D:\Libraries\Downloads\Video Fetch`.

- At `http://127.0.0.1:50879/watch`, the original 124-byte `page.dump` contained the link to `/AD.mp4` and matched the served HTML (SHA-256 `34a89f304ec704a26bc9e597a8fbc920f45085a9aa47a2ccebfd79b932b86477`). Chromium opened after static discovery filtered the ad. The window logged **Blocked likely ad request: /AdVeRtS/browser.mp4**, and the server received `/ad-attempt?blocked` from the iframe without receiving either ad MP4 request. The server then received `/play`, the extensionless `/feature/manifest?ticket=step5` master and its low rendition. **Main feature** was the sole title. yt-dlp used the master and downloaded format `450` to `2026-12-01_12-31-12_kgcyupuy\video.mp4`. FFprobe found 384×216 H.264 and AAC, 2.187683 s.
- At `http://127.0.0.1:50879/choice`, the chooser offered **Third-party clip** at `http://localhost:50879/external.mp4` and **Road trip** at `http://127.0.0.1:50879/catalog/road-trip.mp4?topic=ads`. Selecting the third-party clip produced two requests for `/external.mp4` and zero requests for the road-trip payload or the static ad playlist. The 211-byte original matched SHA-256 `34e88dc2789b1d9c24f61a4a8706831016022d0df6f1fa8499c84e05732b6d47`. The window verified format `mp4` in `2026-12-01_12-23-50_obf3b8ib\video.mp4`. FFprobe found 256×144 H.264 and AAC, 2.000000 s.
- At `http://127.0.0.1:50879/recover`, the window reported blocking `/preroll/enable`. The server logged three Play attempts and no gate or master request. After the 30-second discovery limit the window offered **Retry without filtering** and **Cancel**. Cancel retained `page.dump` and `rendered.dump` in `2026-12-01_12-24-43_rp9ul5zc`, with no video file. The 140-byte original matched SHA-256 `13e5a320512735e2df91c71bae7810aa0f8686c7e24986676afce2bc207f1d70`.
- On the next `/recover` run, accepting the retry opened a fresh Chromium session in the same run folder. After Play, the server received `/preroll/enable` once, followed by the feature master and low rendition. The window offered **Main feature** and **Static pre-roll**. Selecting the feature downloaded format `450` to `2026-12-01_12-25-31_xqprkn65\video.mp4`. FFprobe found 384×216 H.264 and AAC, 2.187683 s. The folder retained the matching original and both rendered snapshots. `rendered-retry.dump` recorded `data-player="playing"`.
- The CLI at `http://127.0.0.1:52742/recover` exited 1 after `Q`, preserving both dumps in `2026-12-01_12-25-39_8tgxetix`. On a repeat, `R` then `1` exited 0 after one gate request. The video in `2026-12-01_12-26-09_w1xsyvhk\video.mp4` matched the GUI's verified feature byte for byte.
- Entering `http://127.0.0.1:50879/AD.mp4` directly in the CLI produced a verified MP4 in `2026-12-01_12-30-01_couse1fn\video.mp4`.
- The CLI returned the Playwright installation instructions with user packages disabled and the Chromium installation instruction with an empty browser cache. Both checks used `http://127.0.0.1:50879/watch`, exited 1 and retained the original HTML.

**Public format check, December 1, 2026**

The live Mux index offered seven titles, including **Ad-insertion in event stream** and **Big Buck Bunny - adaptive qualities**. The original page was saved in `2026-12-01_12-25-06_dxd4q0x6\page.dump`. Through the selected adaptive master, yt-dlp reported `240` at 320×184, `380` at 512×288, `480` at 848×480, `720` at 1280×720 and `1080` at 1920×1080. Its format-only check selected `1080`. [Mux index](https://test-streams.mux.dev/) · [Adaptive master](https://test-streams.mux.dev/x36xhzz/x36xhzz.m3u8)

**Regression verification, December 1, 2026**

All 164 tests passed on Windows with Python 3.14.6 in 751.090 seconds. The nine Step 5 tests also passed in 42.587 seconds after limiting the browser log to one blocked request per session. They exercise exact URL matching, preservation of player groups, static playlist redirects, early iframe requests, browser redirect candidates, direct media, title choice, and both retry decisions.

**To repeat** Start `py -3 tests/step5_fixture.py` with FFmpeg on PATH, open `Video Fetch.cmd` from Explorer, and paste the printed URLs. The fixture prints the original hashes and logs each request. Use the recovery URL twice to exercise Cancel and Retry without filtering. The CLI accepts `R` to retry or `Q` to cancel. Run `py -3 -m unittest discover -s tests -v` for the regression suite.

**Review remediation verification, December 1, 2026**

- In the Explorer-launched window, `http://127.0.0.1:51277/recover` blocked `/preroll/enable`. Pressing Enter on **Retry without filtering** started one unfiltered attempt. The gate received one GET. Selecting **Main feature** verified format `450` under `2026-12-01_13-13-07_xse3g6n8`. FFprobe found 384×216 H.264 and AAC, 2.187683 s. Both rendered snapshots were present and the original matched the fixture SHA-256 `13e5a320512735e2df91c71bae7810aa0f8686c7e24986676afce2bc207f1d70`.
- Through the launcher's worker on the same origin, `/watch` auto-selected Main feature and downloaded format `450`. The iframe reported its blocked ad attempt. On `/choice`, selecting Third-party clip requested only `localhost:51277/external.mp4` for media. The live Mux index offered seven titles. The selected adaptive Big Buck Bunny master offered five formats, and yt-dlp selected `1080` at 1920×1080 in a format-only check.
- At `http://127.0.0.1:62889/watch`, Chromium requested a dynamically inserted native video at `/start.mp4` that redirected to `/ads/actual.mp4`. The server saw only the two page GETs and the entry GET. Declining recovery exited 1 with both dumps and no video file. Six repetitions of the service-worker regression covered both the top-level player and a cross-origin embed. In each, the legitimate worker-provided feature was discovered and neither the sponsored script nor the ad video executed.

- The Windows suite passed all 178 tests in 856.106 seconds, including the 14 new filter and retry regressions.

**F06 follow-up verification, December 1, 2026**

At `http://127.0.0.1:57462/watch`, the reviewed revision blocked the script inserted by Play and automatically downloaded Trailer. Running the same fixture after the fix at `http://127.0.0.1:64828/watch` offered recovery once. Retrying loaded `/preroll/bootstrap.js`, exposed Feature alongside Trailer, and downloaded the selected `/feature.mp4` through yt-dlp. FFmpeg verified the file. The server received no trailer request, and the run retained `page.dump`, `rendered.dump`, and `rendered-retry.dump`.

## Step 6 - Prepare the open-source release and reserve the Store identity

**Depends on** Steps 1 through 5. **Outcome** A contributor can run the project from a clean checkout, and the package maintainer has a verified Store identity and a redistributable set of dependencies.

**Scope** Have the owner choose a license for the project code. Add the license and a README with the app’s purpose, a screenshot, source setup, test command and support route. Review tracked files and history for material that should stay private before publication. Inventory the exact binaries, versions, origins, licenses, notices and corresponding source required for redistribution. Check the chosen Windows yt-dlp and FFmpeg builds specifically. Credit the public sample wherever it appears. [yt-dlp release licensing](https://github.com/yt-dlp/yt-dlp#licensing) · [FFmpeg licensing](https://ffmpeg.org/legal.html) · [Sample attribution](docs/product.md#public-sample)

The publisher completes free Microsoft Store developer registration using the account type that matches the publishing identity, then reserves the app name in Partner Center. Record the assigned package name, publisher and product ID for packaging and website links. Keep account credentials and identity documents private. [Microsoft registration](https://learn.microsoft.com/en-us/windows/apps/publish/partner-center/open-a-developer-account) · [Name reservation and Store signing](https://learn.microsoft.com/en-us/windows/apps/package-and-deploy/publish-first-app)

**Verify** Follow the README from a fresh checkout and record the revision, fixture input and observed result. Match every planned redistribution to its upstream release and obligations. Confirm the reserved identity in Partner Center before using it in the manifest.

**Windows verification, December 5, 2026**

The owner selected MIT for the original project code. The [contributor README](README.md) gives setup, fixture verification, the screenshot and the GitHub Issues support route. The owner confirmed these values on the reserved app's Partner Center Product identity page. The Store product ID matched the product URL.

| Manifest or Store field | Verified value |
| --- | --- |
| Package/Identity/Name | `Andremunay.VideoFetch` |
| Package/Identity/Publisher | `CN=8869B3D9-6401-458D-9B43-7C1F94EC80FF` |
| Store product ID | `9NG9TST18H9N` |

On Windows 11 x64 build 26200 with Python 3.14.6 and Tcl/Tk 8.6.15, a fresh clone of the pre-README baseline `e4e4f586949555de27d53ad6bc205054fff681ef` ran the Python dependency and browser installation commands later documented in the README. All 207 tests passed in 948.482 seconds. Run folders below are relative to the Windows Downloads/Video Fetch directory.

| Entry point and input | Observed result | Run folder |
| --- | --- | --- |
| Baseline Explorer → Video Fetch.cmd, `http://127.0.0.1:58853/watch` | Play, automatic Main feature selection, format 450, Verified · Download complete | `2026-12-05_16-42-51_bjjlfrga` |
| Fresh clone of the README revision `6c83a4c0ba99d8ec5b998aaf5b908333749948b8`, `http://127.0.0.1:52670/watch` | Clean Git status, both install commands succeeded with developer tools already installed. Explorer opened the launcher. Desktop control stopped before URL entry, so the source CLI completed this repeat. | `2026-12-05_17-00-40_iydmvmnk` |
| Owner's fresh candidate checkout `9f34804fc377d91b68b7c832a7639849a02fbeaa`, Explorer → Video Fetch.cmd, `http://127.0.0.1:50818/watch` | Followed README setup with the developer tools already installed. Ran `py -3 -m pip install -r requirements.txt` and `py -3 -m playwright install chromium --only-shell`. Submitted the fixture, obtained the verified Main feature and used **Open folder** to open the run in Downloads. | `2026-12-05_18-00-23_1fg9cia8` |
| Source workflow using installed Edge 158.0.4370.61, `http://127.0.0.1:53530/watch` | Empty managed-browser cache, requested `msedge` channel opened, Main feature selected | `2026-12-05_16-52-49_0c33o54g` |
| Source workflow using installed Chrome 158.0.8127.108, `http://127.0.0.1:53594/watch` | Empty managed-browser cache, requested `chrome` channel opened, Main feature selected | `2026-12-05_16-52-59_xujn78hw` |

The candidate checkout completed the README workflow through **Open folder**. Its fixture logged the two page loads, player frame, blocked ad notification, Play, feature master, browser's low segments and selected high segments. The saved rendered HTML marked the player as playing. A second Windows run of the complete suite passed all 207 tests in 868.402 seconds on the same runtime and test tree as `f81334014b65a6033f9a70c1eeaf609d16a84436`.

All five original HTML files matched the fixture SHA-256 `34a89f304ec704a26bc9e597a8fbc920f45085a9aa47a2ccebfd79b932b86477`. Each `video.mp4` had SHA-256 `3bf662977eba47ba86bc16b03a9c1efccaee4e2c264868d2a04c0a7c8dcc6434`, 70,644 bytes, 384×216 H.264 and AAC, 2.187683 seconds. The installed-channel fixture logs showed the blocked ad notification, Play, the feature master and the low fragment, then the selected high fragment. The tests set only the launch channel in a temporary test process. Step 7 verifies automatic fallback and the missing-browser recovery action through the installed package.

In the first Explorer-launched window the [Mux index](https://test-streams.mux.dev/) offered seven titles. Selecting **Big Buck Bunny - adaptive qualities** downloaded format `1080` from the [master](https://test-streams.mux.dev/x36xhzz/x36xhzz.m3u8). The master (SHA-256 `f6cd6ff83097063b6ba86ab6dcb739fe55eff1c8402569448b2994f8e7a455f2`) listed `240` 320×184, `380` 512×288, `480` 848×480, `720` 1280×720 and `1080` 1920×1080. In `2026-12-05_16-43-34_vv8i5343`, `page.dump` contained 1,879 bytes (SHA-256 `80c394329ce22037a32b9d0d4e8d16b1ac4f9bd692e21a5e27a9f53c491becff`) and `video.mp4` contained 488,204,087 bytes (SHA-256 `5775391989fc629ee59b42b007fef7a5fe13adf4786de733b5cc628070140ce9`). FFprobe found 1920×1080 H.264, stereo AAC at 44.1 kHz and a duration of 634.589667 seconds. Full FFmpeg audio/video decoding exited 0. **Open folder** opened that run in Explorer. Double-clicking the video started VLC and its playback clock advanced from 00:02 to 00:14 of 10:34. *Big Buck Bunny* © 2008 Blender Foundation, www.bigbuckbunny.org. [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/)

The [Windows x64 inventory](docs/windows-dependencies.md) records the source and output hashes for the 27.9 MB FFmpeg 9.1/ffprobe pair. Three clean builds reproduced identical executables, including a build from an empty download cache. Windows worker runs verified Play-triggered HLS and separate audio/video merging. The same executables decoded the saved public sample with both streams. The [notice bundle](docs/windows-notices.zip) contains 2,021 entries and 1,390 distinct verified texts, including the HACL* notices for both the application and yt-dlp Python runtimes. The package uses the Playwright wheel's Node.js runtime for yt-dlp and installed Edge or Chrome for generic discovery. Step 7 verifies these inputs in the installed MSIX.

Publication review covered the starting revision's 34 tracked paths and all 186 distinct blobs, 41 commits and 76 trees reachable from local refs at that point. Gitleaks 8.30.1 reported no leaks in its all-ref Git log, working tree or extracted notice bundle. A separate review checked historical path names, URLs with credentials, local profile paths, private-key indicators, commit identities and stored binary or dump files. The matches reviewed were local fixture values, public URLs and earlier machine-specific Downloads paths without an account name. The screenshot obscures local path prefixes and contains only PNG image chunks.

## Step 7 - Build a self-contained Windows MSIX

**Depends on** Step 6. **Outcome** Opening Video Fetch from Start launches the existing progress window on a standard Windows account without a terminal, developer tools or separate runtime installs.

**Scope** Add a versioned Windows build that produces the Store submission package from pinned inputs. Declare the tested architecture and minimum Windows version, the reserved identity, icons, desktop entry point and required capabilities. Package Python, Tcl/Tk, Python dependencies, the Playwright driver, yt-dlp, FFmpeg/ffprobe and the Playwright wheel's Node.js runtime for the YouTube path. Give yt-dlp the absolute Node executable using the flags in the [dependency inventory](docs/windows-dependencies.md). For generic scripted discovery, open an installed Microsoft Edge first, then Google Chrome if Edge cannot launch. Keep the signed-out Vimeo player path. If neither browser can open a scripted page, explain how to install or repair a supported browser and show the original dump. Either browser satisfies this prerequisite. Resolve bundled tools and the background worker from the installed package. Write downloads to the user’s Downloads/Video Fetch folder and scratch data to a writable location. Ship the notices from Step 6 and distribute tool updates through versioned MSIX releases.

**Verify** Build from a clean checkout and record the command, revision, package identity, version, architecture, size and checksum. Install a development-signed build on a test Windows machine with no developer runtimes, media tools on PATH or Playwright cache. Launch from Start, download the direct MP4 and Play-triggered fixtures, then cancel a second transfer. Record output paths, audio/video results and worker shutdown. Repeat scripted discovery with Edge installed, Chrome as the only supported browser, and neither browser available. Confirm Play produces the feature on either channel, and the missing-browser case retains page.dump and displays a recovery action. Run the source launcher regression suite as well.

- On the same clean machine with no external Node or Deno available, start the installed app and submit a permitted YouTube input that actually triggers a JavaScript challenge. Capture the worker-launched yt-dlp command with `--no-js-runtimes` and `--js-runtimes node:<absolute package path>`, the solver child process's executable path under `playwright/driver`, and a successful challenge result followed by a verified playable download. Record the input and selected formats. A run that skips the challenge leaves this check pending.
- From Start, open the [tested public Vimeo watch page](https://vimeo.com/222361640) in a fresh signed-out session with Chrome installed, then with only Edge available. Record the installed browser used, the master for the requested video ID, the available and selected formats and the verified output with audio and video. Confirm the run retained the original and rendered page dumps. Keep signed media tokens out of published evidence.

**Windows verification, December 5, 2026**

Implemented at `ab1b01e5f5681517b42325bfebfaa82a936d10b5`. The installed checks below ran unelevated on a Windows 11 x64 development machine, build 26200. Verification on a clean Windows installation with no developer runtimes, media tools or Playwright cache remains pending.

From a clean checkout at that revision, the following command produced the two packages. The input cache held the pinned artifacts and the media directory held the Step 6 binaries. The checkout remained clean. [Build and signing instructions](docs/windows-build.md)

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\build-windows-msix.ps1 -MediaDirectory "$env:TEMP\video-fetch-store-build\bin" -OutputDirectory "$env:TEMP\vf-step7-release-ab1b01e" -InputCache "$env:TEMP\vf-step7-inputs" -DevelopmentSign
```

| Artifact | Bytes | SHA-256 |
| --- | ---: | --- |
| Unsigned Store MSIX | 94,677,421 | `46e76d94450a5c1f6898ea3c08b4c61224a10d4f04a362c813cd9c710c2e2f1d` |
| Development-signed MSIX | 94,591,832 | `a812a5e5b3af7bf137cb5947e72fe3d9243e037b807b0d76b379fd050163d985` |
| Historical media-tool source archive (private, contains raw configure log) | 304,900,927 | `fa4f4edd6f5ddf3ec545641b468790ea3532966bde7f6616cd2435f66b9c07bd` |
| Versioned yt-dlp source archive | 224,921,145 | `955b6eae8eec0b7845e304a1fd2f5dd172cbe2dde1608502cc0385bbab9b0c1e` |

All 3,269 staged payload files matched both MSIX packages byte for byte. The two source archives passed ZIP integrity checks and all 54 input-manifest digest checks. Windows installed `Andremunay.VideoFetch_1.0.0.0_x64__q59hts92e5znp` with status **Ok** after the administrator trusted its matching development certificate. Shell activation of the registered Start entry `Andremunay.VideoFetch_q59hts92e5znp!VideoFetch` opened the progress window without a terminal. The temporary certificate trust was removed after testing.

| Input submitted in the Start-launched window | Observed result | Run directory under Downloads/Video Fetch |
| --- | --- | --- |
| `http://127.0.0.1:60708/direct.mp4` | Format `mp4`, 52,434 bytes, 256×144 H.264/AAC, 2.00 s. | `2026-12-05_19-08-47_te3ozuf4` |
| `http://127.0.0.1:60707/watch` | Edge opened, Play triggered the feature master, and the app selected Main feature, format `450`. Saved both dumps and the expected 70,644-byte 384×216 H.264/AAC file. | `2026-12-05_19-09-37_zmhkg7s2` |
| `http://127.0.0.1:60708/interrupt` | Clicked Cancel after visible transfer progress. Window reported cancellation and retained the original HTML and a partial download. The worker and both observed yt-dlp processes exited. | `2026-12-05_19-10-24_w7dsunvz` |
| [YouTube sample](https://www.youtube.com/watch?v=ol8Iay9O7Tk) | The worker's yt-dlp process launched the packaged Node solver. Its challenge invocation exited 0, followed by format `137+251`, 1920×1080 H.264/Opus, 34.08 s. | `2026-12-05_19-11-02_gmrjr6yt` |
| [Vimeo watch page](https://vimeo.com/222361640) | Chrome opened a fresh signed-out session. The run retained the original and rendered dumps and saved a 17,988,932-byte MP4, 1920×1080 H.264/AAC, 34.048 s. | `2026-12-05_19-12-18_y5ndavcr` |

All four completed downloads passed an independent full audio/video decode with the matching FFmpeg build. The captured YouTube command included `--no-js-runtimes` and `--js-runtimes` with the single argument `node:C:\Program Files\WindowsApps\Andremunay.VideoFetch_1.0.0.0_x64__q59hts92e5znp\runtime\Lib\site-packages\playwright\driver\node.exe`. The observed solver process ran from that exact path.

Additional checks used `Invoke-CommandInDesktopPackage` to drive the installed window and worker with the same package identity. The harness restricted PATH to Windows system directories, pointed the managed browser cache at an empty directory, and varied the browser search directories for the test process. Both browsers remained installed on the host.

- With only Chrome discoverable, the Play fixture selected format `450` and decoded successfully. With neither browser discoverable, the window offered Edge/Chrome installation or repair and enabled **View HTML**. The retained original opened and matched fixture SHA-256 `34a89f304ec704a26bc9e597a8fbc920f45085a9aa47a2ccebfd79b932b86477`. The direct MP4 still verified in that configuration.
- Both the Chrome and Edge-only signed-out Vimeo runs returned a master for video `222361640`, SHA-256 `10391cf599a5140c547b6bcb14687e631cd61c8832fbae4c150b34a7478865b3`. Its variants were 640×360, 960×540, 1280×720 and 1920×1080. Both selected `4030+audio-high-العربية`, retained both dumps and passed a full decode. The first Edge-only attempt timed out retrieving the public page. The repeat completed. The YouTube sample also verified format `137+251` with external Node and Deno absent from PATH. [Wikimedia sample credits and license](https://commons.wikimedia.org/wiki/File:Wikipedia_-_Share_the_Knowledge_(Arabic).webm)

The clean candidate passed all 211 tests with `py -3 -m unittest discover -s tests -v` in 943.381 s. An earlier run of the original 207 tests timed out once in `test_removed_control_cannot_claim_late_automatic_master`; that test passed alone and in the full clean-candidate run. After removal of the temporary signing-certificate trust, the installed Start entry reopened the Video Fetch window.

**Step 7 review verification.** On Windows 11 x64 build 26200, the revised packaged worker downloaded and decoded the Play fixture (`http://127.0.0.1:58052/watch`, format `450`) and the signed-out Vimeo sample in both Edge and Chrome. Process tracing observed renderers for each run and no `--no-sandbox` argument. Both fixture downloads also passed under the registered package identity using the revised build layout. Removing Node from a disposable layout produced the repair instruction for the YouTube sample, and `http://127.0.0.1:62734/direct.mp4` still downloaded and decoded. These were development-host checks.

The revised Windows build produced both MSIX files. Forced signing and certificate-export failures left no development package or public certificate. At that revision, staging from a fresh output directory reproduced all 861 media archive members and all 46 yt-dlp members. The current media archive excludes the raw configure log and has 860 members. Regenerate both archives for distribution using the [build instructions](docs/windows-build.md).

## Step 8 - Make the first download understandable and accessible

**Depends on** Step 7. **Outcome** Someone can paste a link, choose a title if prompted, follow progress, play the result and find it again.

**Scope** Give the URL field a plain-language label. Add **Open video** alongside **Open folder** after a successful download and show the actual save location. Keep the original HTML, rendered HTML and format information available under **Details**, including the original on discovery failure. Give common failures a next action. Provide a copyable support summary with the app version and failed stage, omitting full URLs, query tokens, cookies, local account paths and page contents.

**Verify** From the installed app, complete the single-video, two-title and no-media fixtures using only the keyboard. Repeat the main flow with Windows Narrator and enlarged text. Record the announced field, choices, progress and final status, the file opened by each success action, and the available HTML on failure. Use a fixture URL with a recognizable dummy token and verify the copied summary omits it.

**Implementation status, December 6, 2026**

Implemented at `cb1c5347441e18c65ed78a9ff1a9788ecca8c62a` on Windows 11 x64 build 26200 with Python 3.14.6. The Tk window exposed only 17 unnamed panes to UI Automation, so the progress window now uses standard Win32 controls through ctypes. The worker protocol, job containment and cancellation are unchanged. The checks below ran from source and from the unpacked build layout on the development host. The installed checks follow.

- **Field and controls.** A native UI Automation dump of the source window (`pyw -3 progress_window.py`, read with `tests/uia_probe.py`) listed the URL field as Edit **Paste the link to a video page or video file**, access key Alt+P, keyboard focusable. It listed named buttons **Download**, **Open video**, **Open folder**, **Copy support summary**, **Show details** and **Cancel**. The ProgressBar was named **Download progress**, and the status Text had LiveSetting 1 (polite). After a title list arrived, the dump showed a focusable ComboBox named **Choose a title** and a **Download title** button.
- **Announcements.** Dynamic Annotation sets the polite live setting on the status and transfer lines. Each change raises `EVENT_OBJECT_LIVEREGIONCHANGED`. A WinEvent hook recorded two status announcements and four transfer announcements for 101 progress updates. The transfer announcements came at 25, 50, 75 and 100 percent.
- **Keyboard runs from source.** The source window started without taking the foreground. The driver posted access-key, character, Enter and arrow messages to the window's focused control, and the window's own `IsDialogMessage` loop processed them. Run folders are under `D:\Libraries\Downloads\Video Fetch`.

| Input and keys | Announced status and focus | Result |
| --- | --- | --- |
| Alt+P, typed `http://127.0.0.1:55978/direct.mp4`, Enter | **Starting**, **Page retrieval**, **Preparing download**, **Media transfer (mp4)**, its 100% line, **FFmpeg verification**, **Verified · Download complete**. Focus moved to **Open video**. | **Saved video** showed `2026-12-06_14-30-05_b1ayogcb\video.mp4`, the path **Open video** opens. 256×144 H.264/AAC, 2.000 s. |
| Alt+P, typed `/choice`, Enter, Down, Enter | **Title selection**, then **Choose a title** with focus on the ComboBox at **Unused short**. Down selected **Selected feature [HLS master]**. Focus went to **Cancel**, then to **Open video** after **Verified · Download complete**. | `2026-12-06_14-30-12_531lfw3t\video.mp4`, 128×72 H.264/AAC, 2.187683 s. The 184-byte `page.dump` matched fixture SHA-256 `97fc64d6217f537881004522659929270657dfe45348e5e215672ccf198f9a15`. The fixture logged no request for `/unused.mp4`. |
| Alt+P, typed `http://127.0.0.1:55977/no-video?token=VF-DUMMY-TOKEN-8c41`, Enter, then Alt+Y | **Browser discovery**, then **Failed · Browser discovery. This page has no downloadable video. Choose View HTML to see what was saved.** Details opened, focus moved to **View HTML**, and **Support summary copied** was announced. | **Run folder** showed `2026-12-06_14-30-20_2bhcajjm`, with the 63-byte original `page.dump` (`No video here.`) and `rendered.dump`. **View HTML** and **View rendered HTML** were enabled. |

The copied summary omitted the token, path, query, port and profile path:

```text
Video Fetch support summary
App version: source 18dfc3748aff-dirty
Windows: 10.0.26200
Outcome: Failed
Failed stage: Browser discovery
Error code: no-media
Input type: page
Site host: 127.0.0.1
```

- **Larger text.** Fonts come from the system message font at the window's DPI and are recreated on `WM_SETTINGCHANGE` and `WM_DPICHANGED`. Layout wraps rows and grows the window. Renders with the font scaled to 225% kept every control unclipped at full width and at a 760-pixel-wide window. The Windows **Text size** setting itself was not changed.
- **Packaged layout.** Running the build command from the clean commit produced the packages below. The 16 staged app files matched the commit apart from line endings. `layout\runtime\pythonw.exe -B -m progress_window` showed the same UI Automation names plus **Notices** (Alt+I). It downloaded `http://127.0.0.1:55978/direct.mp4` to `2026-12-06_14-58-11_3z86nmyi\video.mp4`, which the bundled ffprobe read as 256×144 H.264/AAC, 2.000 s. Focus ended on **Open video**.

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\build-windows-msix.ps1 -MediaDirectory "$env:TEMP\video-fetch-store-build\bin" -OutputDirectory "$env:TEMP\vf-step8-release-cb1c534" -InputCache "$env:TEMP\vf-step7-inputs" -DevelopmentSign
```

| Artifact | Bytes | SHA-256 |
| --- | ---: | --- |
| Unsigned Store MSIX | 94,692,804 | `51bfb6538e457c91f4fc8a4e018629c90d138a27cbdf06785c698cc6c6fdd96a` |
| Development-signed MSIX | 94,607,190 | `028112c4179359fbdfb7cb3b5d88a20b95b54d4a75bf4f93a91eba69888fb2e9` |
| Development certificate | 832 | `7f01bb878199eb8ea459820c8ac13af2320ca15b40dc1feed529654cfac1f501` |

- **Regression suite.** `py -3 -m unittest discover -s tests -v` ran 228 tests in 1033.661 s. 227 passed. `test_worker_compressed_text_masters_preserve_bom_and_transcoded_member_uri` returned a child playlist once, the intermittent result recorded in Step 4. It passed three targeted reruns. The new tests cover next-action text for every error code, the token-free support summary and clipboard copy, Open video and Open folder only after verified success, Details keeping `page.dump` after a failure, keyboard Enter, arrow, Tab and retry handling, and the UI Automation names, live setting and throttled announcements.

**Installed verification, December 6, 2026**

An administrator trusted the development certificate above. The Step 7 package was removed, and the development-signed MSIX built from `cb1c534` installed as `Andremunay.VideoFetch_1.0.0.0_x64__q59hts92e5znp` with status **Ok**. Its `progress_window.py` and `win32_ui.py` matched the commit. Each run used the window opened from the installed Start entry. Keyboard input went through the desktop's keyboard input stream. Links were pasted into the field, and every action used access keys, arrows and Enter.

| Input and keys | Observed result | Opened by the action |
| --- | --- | --- |
| Alt+P, pasted `http://127.0.0.1:58254/direct.mp4`, Enter | **Verified · Download complete**. Focus moved to **Open video**. | Enter on **Open video** started VLC with `2026-12-06_15-16-27_r827ln6v\video.mp4`. Alt+F opened that run folder in File Explorer. |
| Alt+P, pasted `http://127.0.0.1:58254/choice`, Enter, Down, Enter | Focus moved to **Choose a title** at **Unused short**. Down selected **Selected feature [HLS master]**, and only `/catalog/` media was requested. **Verified · Download complete**. | **Open video** started VLC with `2026-12-06_15-17-06_c2t_li2m\video.mp4`, 128×72 H.264/AAC, 2.187683 s. |
| Alt+P, pasted `http://127.0.0.1:58251/no-video?token=VF-DUMMY-TOKEN-8c41`, Enter, Enter, Alt+Y | **Failed · Browser discovery. This page has no downloadable video. Choose View HTML to see what was saved.** Details opened with focus on **View HTML**. | Enter on **View HTML** opened the 63-byte original `page.dump` (`No video here.`) in Notepad. `rendered.dump` was also retained, in `2026-12-06_15-17-57_yyhgaepg`. |

The installed app's copied summary (repeat run `2026-12-06_15-19-39_rbvp_ith`) omitted the token, path, query, port and profile:

```text
Video Fetch support summary
App version: 1.0.0.0
Windows: 10.0.26200
Outcome: Failed
Failed stage: Browser discovery
Error code: no-media
Input type: page
Site host: 127.0.0.1
```

`tests/uia_probe.py --pid` against the installed window listed the named Edit (Alt+P), named buttons with access keys, **Download progress**, and the failure status and **Support summary copied** lines with LiveSetting 1.

With Windows Narrator running and **Text size** at 150%, the installed window reflowed the wrapped status and put **Notices** and **Cancel** on a second button row without clipping. The keyboard run of `http://127.0.0.1:58254/direct.mp4` reached **Verified · Download complete**, and Narrator's focus moved to **Open video**. Enter on it started VLC with `2026-12-06_15-25-23_yrl45sbz\video.mp4`. The listener confirmed that Narrator clearly announced the labeled URL field, the stage and transfer progress, the final status and **Open video**.

The installed failure screen showed stale pixels: buttons that had not moved yet painted over the moved **Run folder** field, cutting its path. Their positions did not overlap. `b4b5221` repaints every control after each layout pass. A source capture of the same failure was clean with the fix and showed the cut path without it.

**Review fixes and installed recheck, December 6, 2026**

Three independent reviews of `121bded` confirmed nine window defects. `6dd6965` fixes them:

- The window now scrolls when enlarged text exceeds the work area, and focus changes bring the focused control and its label into view.
- Escape in the activity log no longer closes the window.
- Minimizing no longer inflates the restored size.
- Focus that the app sets while the window is inactive now survives reactivation.
- The support summary reports the window's final result, and it is also available when the worker cannot start.
- Downloads with no known total announce their byte progress about every 10 s.
- Hidden controls are disabled, so their access keys do nothing.
- The default tests no longer touch the user's clipboard.

`py -3 -m unittest discover -s tests -v` ran 236 tests in 943.983 s: all passed, with 1 skipped (the opt-in native clipboard round trip). The follow-up review of `6dd6965` found no P0/P1 issues. Its lower-priority findings and the Tcl/Tk removal are tracked in [#16](https://github.com/andremunay/video-fetch/issues/16)–[#22](https://github.com/andremunay/video-fetch/issues/22).

The development-signed package from `6dd6965`, built with the command above into `vf-step8-release-6dd6965`, has these hashes:

| Artifact | Bytes | SHA-256 |
| --- | ---: | --- |
| Unsigned Store MSIX | 94,695,933 | `8f436333cf8302e1deaf2d6861c480edf290cb88f4c1e27115c58ddcdd2d831a` |
| Development-signed MSIX | 94,610,310 | `f7e561e02797c03565780415fab2a8cb09a59aaafc829fa9d14f59af507c07b1` |
| Development certificate | 832 | `64921fb13179abe835d840018bd7f1e6754b0015e229c70d5b2078a8aaa0b3f9` |

An administrator trusted its certificate and the package was reinstalled (status **Ok**). The following checks used the installed window with **Text size** at 150% and keyboard input only. One title-bar click first brought the window to the front.

- **Single video.** `http://127.0.0.1:58254/direct.mp4` reached **Verified · Download complete** with focus on **Open video**. Enter on it started VLC with `2026-12-06_16-31-12_d2j6e6lo\video.mp4`.
- **Two titles.** For `/choice`, Down and Enter selected the second title. The run downloaded format `140` to `2026-12-06_16-31-41_97f19pcd\video.mp4` (128×72 H.264/AAC, 2.187683 s). The fixture logged no `/unused` request.
- **No media.** `http://127.0.0.1:58251/no-video?token=VF-DUMMY-TOKEN-8c41` showed the failure and its next action, the full **Run folder** path, an intact button row, and a fully visible, focused **View HTML**. Alt+H opened the 63-byte `page.dump` in Notepad, and `rendered.dump` was retained in `2026-12-06_16-32-13_x2pvsx97`. Alt+Y copied the same token-free summary as above.
- **Escape and resizing.** With focus in the activity log, Escape left the window open. Minimizing and restoring kept the window at 736×644 (outer size, in DPI-virtualized units).

## Step 9 - Verify the packaged first run on clean Windows

**Depends on** Steps 7 and 8 and network access for the public sample. **Outcome** A first-time user can complete a real download and recover from a failure with the release candidate.

**Scope** Test each Windows configuration claimed for release. Have someone unfamiliar with the app start from its installed Start menu entry, use the licensed example, play the file with sound, and find it again without coaching. Record where they hesitate and retest any resulting changes.

**Verify** Paste the Mux HTML index, select **Big Buck Bunny - adaptive qualities**, and record the current master, available and selected formats, decoded dimensions, duration, audio and actual video and HTML paths. Compare the file with the current master and play it through **Open video**. Repeat with the short Step 2 player served from a test host so that the clean PC needs no fixture tooling. Check a no-media page, a deliberately missing dependency in a test build, and a repeated download. Record the user-facing recovery action, retained original HTML and preservation of the first run. Triage release-affecting [known issues](BACKLOG.md) against these results and the advertised scope.

**Clean-machine verification, December 7, 2026**

Implemented at `a65896f591c9dba0e08337ced8678cd906d98c1f`, which adds `--host` to the Step 2, 3 and 5 fixtures and the test-only `tests/make-missing-component-msix.ps1`. The app files are unchanged from Step 8. The release claims Windows 11 x64 build 26200 or later, and that is the configuration tested.

The test PC ran Windows 11 Home x64 25H2, build 26200.8894 (registry product name "Windows 10 Home", edition Core), on an Intel Core i5-7200U with 8 GB of memory and a 1920×1080 display. Every check used `Tester`, a standard local account outside Administrators. Tester had no Playwright cache, and no FFmpeg, ffprobe, yt-dlp, Python or Deno on the machine PATH. The machine PATH did include Node.js, Git, VS Code, Docker, GitHub CLI and PowerShell 7. Edge 158.0.4370.61 and Chrome 158.0.8127.109 were installed. An administrator account was used only over SSH, to trust certificates and read results. Fixtures ran on the development PC at 192.168.0.28. A firewall rule allowed TCP 8766–8770 inbound from the test PC only, and `Test-NetConnection` from the test PC reached ports 8766 and 8767.

From a clean worktree of that revision, the command below produced the release candidate. The worktree stayed clean. The build reported identity `Andremunay.VideoFetch`, publisher `CN=8869B3D9-6401-458D-9B43-7C1F94EC80FF`, version 1.0.0.0 and architecture x64. The layout held 3,270 files.

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\build-windows-msix.ps1 -MediaDirectory "$env:TEMP\video-fetch-store-build\bin" -OutputDirectory "$env:TEMP\vf-step9-release-a65896f" -InputCache "$env:TEMP\vf-step7-inputs" -DevelopmentSign
```

| Artifact | Bytes | SHA-256 |
| --- | ---: | --- |
| Unsigned Store MSIX | 94,695,934 | `65423334e1560e96039acaa45fc0ea2b14948b63a99506fb68c5244677bb503b` |
| Development-signed MSIX | 94,610,321 | `1a3791cb46a12a57a9d75818b33308644d67f1edb56f21859b49f3b13843d22f` |
| Development certificate (thumbprint `FF149109EBA917ABE97A69173C9CEC02ADFE9B03`) | 832 | `ab0f500a7c7b22abe7c44a12c2970f0e96983d190973bbbd6578f87a8302311d` |

An administrator imported the certificate into **Local Machine → Trusted People**. Tester then ran `Add-AppxPackage`. It installed `Andremunay.VideoFetch_1.0.0.0_x64__q59hts92e5znp` for Tester only, with status **Ok** and signature kind Developer. Tester's Start apps listed **Video Fetch** as `Andremunay.VideoFetch_q59hts92e5znp!VideoFetch`. The installed app files, media tools and manifest matched the layout. Before the usability session, Tester had no `Downloads\Video Fetch` folder and the app had never run.

**First-time user.** This is the user's report. A person unfamiliar with the app opened Video Fetch from Start and started from the Mux index. They downloaded **Big Buck Bunny - adaptive qualities**, played it with sound, closed the player, then found the video again and played it. The tasks named no controls, and the user reported no hesitations, so the window needed no changes.

The tester's run folder is `C:\Users\Tester\Downloads\Video Fetch\2026-12-07_10-38-48_1m3qtz4e`. It held `page.dump` (1,879 bytes, 10:38:48) and `video.mp4` (488,204,087 bytes, 10:42:23). Tester's Recent items showed the run folder and `video.mp4` at 10:54:28. The window they opened at 10:38:04 was still showing **Verified · Download complete** at 11:01. It listed 7 titles, **Selected title: Big Buck Bunny - adaptive qualities**, format `1080` and the saved path above.

The tester's `page.dump` matched a fresh fetch of the [Mux index](https://test-streams.mux.dev/) byte for byte (SHA-256 `80c394329ce22037a32b9d0d4e8d16b1ac4f9bd692e21a5e27a9f53c491becff`, Last-Modified 11 February 2022). The video's SHA-256 was `09bb36ddb73f08c76ca0f7024c1719244137c2939c0d898ea3e12dd505afff1f`. The package's ffprobe and ffmpeg were copied to run as the administrator; both copies matched the installed files. They reported H.264 High 1920×1080 at 60 fps (634.567 s) and AAC-LC stereo at 44.1 kHz (634.183 s), in a 634.590 s MP4. A full decode exited 0.

**Public sample from Start.** Each run below opened the window through the Start entry (`explorer.exe shell:AppsFolder\…!VideoFetch`) in Tester's session. A script in that session set the URL, sent the same button and list commands a click sends, and saved the window text and screenshots. Paths are under `C:\Users\Tester\Downloads\Video Fetch`.

- **Current master.** The [Mux master](https://test-streams.mux.dev/x36xhzz/x36xhzz.m3u8) (752 bytes, SHA-256 `f6cd6ff83097063b6ba86ab6dcb739fe55eff1c8402569448b2994f8e7a455f2`) listed five variants in this order:
  - `720`: 1280×720
  - `240`: 320×184
  - `380`: 512×288
  - `480`: 848×480
  - `1080`: 1920×1080, 6,221,600 bit/s, `avc1.640028,mp4a.40.2`
- **Available formats.** The packaged yt-dlp 2026.11.23 (same bytes as the installed copy) listed formats `240`, `380`, `480`, `720` and `1080`.
- **Selection and download.** At 11:05 the window listed the same 7 titles. Choosing **Big Buck Bunny - adaptive qualities** downloaded format `1080` to `2026-12-07_11-05-53_5rjtbwwi\video.mp4` in 137.7 s. The original HTML is `page.dump` in that folder.
- **File against the master.** The `1080` media playlist has 64 segments totalling 634.567 s, which matches the video stream's 634.566667 s. The file had the same 1920×1080 H.264/AAC streams as the tester's file, and a full decode exited 0.
- **Open video and Details.** **Open video** started Media Player (`Microsoft.ZuneMusic_11.2610.5.0`), and the screenshot shows **video** playing at 0:08. **Details** showed **Selected format** `1080`. **View HTML** opened `page.dump` in Notepad, and **Open folder** opened the run folder in File Explorer. No rendered HTML was produced, since discovery was static.
- **Repeated download.** The second download had the same 488,204,087 bytes and SHA-256 as the tester's. The tester's `page.dump` and `video.mp4` kept their sizes, times and hashes at 11:09 and again at 11:28, after every other check.

**Step 2 player served from the test host.** Started with `py -3 tests/step2_fixture.py --host 192.168.0.28 --port 8766`.

- `http://192.168.0.28:8766/watch` opened **Microsoft Edge**. Play triggered the printed master `/stream/manifest?ticket=d4803ba254054297a92759247c074b6e`, which was the only candidate. Format `120` downloaded to `2026-12-07_11-10-01_lna3ebnn\video.mp4`.
  - The fixture logged two `/watch` requests, then `/frame`, `/on-load`, `/play`, the master, `/stream/low/index.m3u8`, `init.mp4` and `index0.m4s`. The transfer then requested `init.mp4` and `index0.m4s` again.
  - The video is 128×72 H.264, 1.2 s, with no audio track; the fixture generates no audio. It decoded fully.
  - `page.dump` (240 bytes) matched the printed SHA-256 `320b981bf976723bc599d2be966c5c03190e7e3635ce061c7df08d767109a9c1`. `rendered.dump` contained `data-player="playing"`.
  - **Open video** started Media Player. **View HTML** and **View rendered HTML** opened each dump in Notepad.
- **No-media page.** After 32.5 s, `http://192.168.0.28:8766/no-media` showed **Failed · Browser discovery. This page has no downloadable video. Choose View HTML to see what was saved.**
  - Details opened on its own. **View HTML** opened the retained 48-byte original (`232971c54ff969544302b9418c0573758b2c2884af1476aabe10eece104a9408`, identical to the served page) from `2026-12-07_11-14-29_b3hytl0d`.
  - `rendered.dump` was also retained. **Open folder** opened that folder.

**Step 3 fixtures.** Started with `py -3 tests/step3_fixture.py --host 192.168.0.28 --port 8767`.

- **Direct MP4.** `http://192.168.0.28:8767/direct.mp4` saved format `mp4` to `2026-12-07_11-16-05_l5x_t73_\video.mp4`. It is 52,434 bytes with SHA-256 `d8a85ff239877d42804d5ac782086f8f935f1b17612d143e0b43ea865b5e1b67`, the Step 3 bytes: 256×144 H.264 with AAC, 2.000 s. **Open video** started Media Player.
- **Cancellation.** At 11:16:48, `/interrupt` showed transfer progress, with the window, the worker `python.exe` and two packaged `yt-dlp.exe` processes running. **Cancel** at 11:16:50.9 showed **Cancelled · Media transfer (mp4)** 0.5 s later. By 11:16:55 only the window process remained, and none after the window closed.
  - The run kept `page.dump` (70 bytes, `a3af740197ee32bbf0aad066f2c5897962858ea8be72e95c8b756ecdc5064d01`) and `video.mp4.part` (1,043,671 bytes) in `2026-12-07_11-16-43_w5rhdg7b`.

**Missing dependency.** `tests/make-missing-component-msix.ps1` built `Andremunay.VideoFetch_1.0.0.0_x64-missing-ffmpeg-test-dev.msix` from the release candidate's layout. That package has 89,110,331 bytes, SHA-256 `e99ddcc79d4d9e1f5cd6ad513b26a01f422f1c1780489c8dbef9dacafaf7326d`, and its own certificate `F4CEEC99B8F5C0B6E201B91C1F28EB0E726ED9E0`. Its `bin` held only `ffprobe.exe` and `yt-dlp.exe`, and the release outputs were unchanged.

After the administrator trusted that certificate, Tester removed the release candidate and installed the test package. From Start, the Mux index listed its titles. Choosing **Big Buck Bunny - adaptive qualities** showed **Failed · Preparing download. Repair or reinstall Video Fetch from Settings > Apps.** within 0.6 s. The activity read `The packaged ffmpeg.exe is missing. Repair or reinstall Video Fetch.` After **Show details**, **View HTML** opened the retained `page.dump` (1,879 bytes, same hash as above) from `2026-12-07_11-25-50_a04wsdxr`.

Tester then reinstalled the release candidate, with status **Ok**. Its installed files again matched the layout, and `direct.mp4` from Start completed in `2026-12-07_11-27-53_5oueeo1g`.

**YouTube challenge.** [The sample](https://www.youtube.com/watch?v=ol8Iay9O7Tk) completed from Start twice, in `2026-12-07_11-17-33_udehuc0i` and `2026-12-07_11-19-11_i83mw4z6`.

- Both runs selected format `137+251` and saved `video.mkv`: 1920×1080 H.264 with Opus 48 kHz stereo, 34.08 s. Both decoded fully.
- The administrator's process trace recorded the worker's yt-dlp with `--no-js-runtimes --js-runtimes "node:C:\Program Files\WindowsApps\Andremunay.VideoFetch_1.0.0.0_x64__q59hts92e5znp\runtime\Lib\site-packages\playwright\driver\node.exe"`.
- In the second run, yt-dlp started that packaged `node.exe` twice: once briefly, then as the solver with `--permission -`. Both exited 0, and the download continued. The machine-wide `C:\Program Files\nodejs` remained on PATH but was not used.

**Signed-out Vimeo.** From Start, the [tested watch page](https://vimeo.com/222361640) opened a signed-out **Google Chrome** player window.

- The run selected `4030+audio-high-العربية` and saved `2026-12-07_11-20-15_cbjcjhvf\video.mp4`: 17,988,932 bytes, 1920×1080 H.264 with AAC, 34.048 s. It decoded fully and kept both dumps.
- The master's SHA-256 was `10391cf599a5140c547b6bcb14687e631cd61c8832fbae4c150b34a7478865b3`, as in Step 7. Its variants were 640×360, 960×540, 1280×720 and 1920×1080.

**Browser order (harness check).** These runs followed the Step 7 method. Tester ran the installed window and worker through `Invoke-CommandInDesktopPackage`, under the package identity. The harness limited PATH to Windows directories and pointed `PLAYWRIGHT_BROWSERS_PATH` at an empty folder. It also pointed the Program Files and LocalAppData browser search paths at an empty folder. Both browsers stayed installed.

- **Default order.** `/watch` opened **Microsoft Edge**.
- **Chrome only.** `/watch` opened **Google Chrome**.
  - Both runs selected format `120` and saved identical 10,066-byte videos (`e2104bbed9450912949158d4002a8f038bf4c1000ead087e2b3b6f1b4969425b`). Both decoded fully.
- **Neither browser.** The window showed **Failed · Browser discovery. Install or repair Microsoft Edge or Google Chrome, then try again.** It reported error code `browser-missing`, enabled **View HTML**, and kept the 240-byte original.
- **Direct MP4, neither browser.** `direct.mp4` with neither browser still produced the Step 3 bytes.
- **Vimeo, Edge only.** With only Edge discoverable, Vimeo opened **Microsoft Edge**. It returned the same master and saved identical video bytes to `2026-12-07_11-23-02_l62j36dm`.

**Regression suite.** At that revision, `py -3 -m unittest discover -s tests -v` ran 240 tests in 963.739 s. All passed, with 1 skipped (the opt-in native clipboard round trip). An earlier run of the same command, launched from a background Git Bash shell, reported errors in two tests. Both were Ctrl+C tests that send a console control event to a new console: `test_ctrl_c_cancels_browser_scan_and_joins_discovery_thread` and `test_ctrl_c_with_temporarily_blocked_cli_output`. Each timed out at 20 s. Both passed when rerun alone from PowerShell and in the complete PowerShell run.

**Known-issue triage.** The checks above found no defect. The items below are grouped against these results and the advertised scope.

- **Closed by this evidence.** [#11](https://github.com/andremunay/video-fetch/issues/11): the Step 7 clean-machine checks.
- **Release-affecting, not app behavior.** [#7](https://github.com/andremunay/video-fetch/issues/7) (SDK redistributables inside yt-dlp), [#12](https://github.com/andremunay/video-fetch/issues/12) (GNU Make source handoff) and [#13](https://github.com/andremunay/video-fetch/issues/13) (media build records) concern distribution and source obligations. Resolve them before Step 10 submits binaries.
- **Not reproduced on this machine.** [#16](https://github.com/andremunay/video-fetch/issues/16), [#17](https://github.com/andremunay/video-fetch/issues/17) and [#19](https://github.com/andremunay/video-fetch/issues/19) depend on a 1366-pixel work area, 225% text or reading earlier Activity text with Narrator. They were not reproduced at 1920×1080 and remain accessibility deferrals.
- **Outside the tested scope.** [#8](https://github.com/andremunay/video-fetch/issues/8) (VVC) and [#9](https://github.com/andremunay/video-fetch/issues/9) (HTTP CONNECT proxies) cover media and networks outside the tested samples. Mention proxy networks as a known limitation if they stay deferred.
- **Not release-blocking.** [#14](https://github.com/andremunay/video-fetch/issues/14), [#18](https://github.com/andremunay/video-fetch/issues/18), [#20](https://github.com/andremunay/video-fetch/issues/20), [#21](https://github.com/andremunay/video-fetch/issues/21) and [#22](https://github.com/andremunay/video-fetch/issues/22) affect development workflow, rare failures, the support summary or package size.
- **Backlog VF-001 to VF-017.** These are discovery edge cases for unusual players, service workers and playlist forms. None appeared with the advertised samples, and they remain post-release work.

**Limits.** One machine and one edition were tested. Windows 11 Pro and other hardware were not. The test PC kept system-wide Node.js, Git, VS Code, Docker, VLC and Visual Studio, and two other local accounts. The packaged yt-dlp ignored Node.js on the PATH, but its presence was not removed.

The window was driven by commands to its controls rather than by mouse and keyboard; Step 8 covers keyboard and Narrator use. Sound in the downloaded film was confirmed only by the human tester. Media Player's window title does not name the file. **Open video** passes the saved path shown in the window.

After the checks, both test-only certificates (`FF149109EBA917ABE97A69173C9CEC02ADFE9B03` and `F4CEEC99B8F5C0B6E201B91C1F28EB0E726ED9E0`) were removed from **Trusted People**, leaving it empty, and the test scripts and tool copies were deleted. The release candidate stays installed for Tester with status **Ok**.

**Review fixes.** `4f7d778` changed only test tooling, after the runs above. On a non-loopback host the Step 3 mirror now accepts the media ticket, because that mirror is same-origin there. The missing-component script also refuses an output folder inside the release folder. The laptop runs used `a65896f` and did not exercise either path: they covered Step 3 `direct.mp4` and `/interrupt` only, and wrote the test package outside the release folder. On the development PC at `4f7d778`, the Step 3 `/watch` page served on `localhost` saved the expected 70,644-byte video through `video_fetch.run`, where `a65896f` had returned HTTP 403. The fixture-host, Windows build, filter regression and Step 3 regression tests passed. Lower-priority fixture and script findings are tracked in [#24](https://github.com/andremunay/video-fetch/issues/24)–[#27](https://github.com/andremunay/video-fetch/issues/27).

## Step 10 - Certify and publish the free Microsoft Store app

**Depends on** Step 9. **Outcome** A new user can install the certified MSIX for free through its Microsoft Store listing.

**Scope** Prepare the listing with the tested Windows requirements, screenshots of the actual app, scope of supported public on-demand links, sample attribution, support contact and a public privacy page explaining network requests, locally saved videos and HTML, and what a user can share for support. Complete the age rating, availability, free pricing and any capability declarations. Give certification reviewers the licensed sample URL, title to select, expected result and the reason for any restricted desktop capability. Before first distribution, make the complete matching source and build scripts for the shipped GPL yt-dlp and LGPL FFmpeg/ffprobe executables available to recipients. Put no-charge download directions alongside the binaries in the listing and package. Review the actual package and Store license terms for this submission, including any default terms that would apply. Preserve the applicable GPL and LGPL rights to copy, modify and redistribute covered programs and provide the protection required for the Microsoft Distributable Code. Resolve conflicting terms before submission. Validate the package, submit the tested version in Partner Center, and resolve certification findings before publication. Microsoft provides production signing for the approved MSIX. [Store submission and certification](https://learn.microsoft.com/en-us/windows/apps/package-and-deploy/publish-first-app) · [Store policies](https://learn.microsoft.com/en-us/windows/apps/publish/store-policies)

**Verify** Record the submission version, certification result and live Store product link. On a fresh standard account, install from that listing, launch the app and play the licensed sample. Record the installed package identity and publisher. Confirm the public install requires no manual certificate trust, shell commands or paid purchase.

For submission, record the exact recipient-facing terms and where the listing and installed package show them. Check that the terms for yt-dlp preserve GPL rights and those for the media tools permit LGPL modification and relinking. Check Microsoft runtime redistribution against CPython’s Windows license. Record the publisher’s disposition for the selected FFmpeg codecs. Verify the source directions and archives before any recipient first receives binaries, including a pre-release distribution if applicable. Starting from the Store listing and installed notices, download the source as an ordinary recipient, compare its hashes and versions with the MSIX record, and confirm the matching dependency sources, build scripts and patches for yt-dlp, FFmpeg and ffprobe are present. Record the links, hashes and result at publication. [Windows redistribution inventory](docs/windows-dependencies.md)

**Status, December 9, 2026: done.** Video Fetch 1.0.0.0 passed certification and is live as a free app at [apps.microsoft.com/detail/9NG9TST18H9N](https://apps.microsoft.com/detail/9NG9TST18H9N). A fresh standard account installed it from the Store and played the licensed sample. The publication record is at the end of this step.

- **Store materials.** The [submission packet](docs/store-submission.md) gives each Partner Center field, the certification notes and the `runFullTrust` explanation. The [license terms](docs/store-license-terms.md) hold the text for **Additional license terms**. The [privacy statement](docs/privacy.md) covers network requests, saved files and the support summary.
- **App and package.** The window shows `Video Fetch <version> · Copyright © 2026 andremunay` beside the **Activity** label, or on its own lines above it when the window is narrow. It is created before the label, so Narrator reads it before **Activity** and its log. The package version comes from the manifest. A source run shows `Video Fetch · Copyright © 2026 andremunay`. `Notices\SOURCE.txt` gives the no-charge source download directions and the recipients' GPL and LGPL rights.
- **Notices links ([#29](https://github.com/andremunay/video-fetch/issues/29)).** Notices now keeps the inventory and the files it links to at their checkout paths, as the source ZIPs do: `docs/windows-dependencies.md`, `docs/windows-notices.zip`, `docs/ffmpeg-configuration.txt`, `scripts/build-store-ffmpeg.sh`, `build-tools.tsv` and `yt-dlp-microsoft-runtime.tsv`. The inventory's link to `product.md` now points to the film's credit and license pages, so it resolves everywhere.

Microsoft Learn was read on December 7, 2026. Partner Center accepts up to 10,000 characters of plain text or a single URL for **Additional license terms**, and the Standard Application License Terms apply when it is blank. Desktop screenshots must be PNG, 1366 × 768 or larger. The App Developer Agreement 8.11 requires a publisher's own license to grant rights no more restrictive than Microsoft's Usage Rules. Store policy 10.5.1 requires a privacy policy for Win32 products. The packet links each source.

**Release candidate.** Built at `7c8b2c8c0cabfc6a25e2c24cdc6baff7309834ab` from a clean worktree, with the command below. The worktree stayed clean. The layout held 3,276 files with identity `Andremunay.VideoFetch`, publisher `CN=8869B3D9-6401-458D-9B43-7C1F94EC80FF`, version 1.0.0.0 and architecture x64. The 25 repository files in `app`, `Notices` and the manifest matched that revision's checkout byte for byte. `Notices\SOURCE.txt` has the revised archive-hash wording. Every relative link in `Notices\docs\windows-dependencies.md` resolved to a file inside `Notices`.

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\build-windows-msix.ps1 -MediaDirectory "$env:TEMP\video-fetch-store-build\bin" -OutputDirectory "$env:TEMP\vf-step10-release-7c8b2c8" -InputCache "$env:TEMP\vf-step7-inputs" -DevelopmentSign
```

| Artifact | Bytes | SHA-256 |
| --- | ---: | --- |
| Unsigned Store MSIX | 96,013,297 | `5ec0cf1da47f260eecf99ce5ab8b6029edec0875b619e594f9700be046edd7d5` |
| Development-signed MSIX (not installed) | 95,927,514 | `4b57d79ef813c73e45a0c6a83c80117bdcc64cc807583589bf091648c2d4308c` |
| Development certificate | 832 | `30b845997a434b972a889c7a8a1cebe6ced838cf63f0e37c2ba4386c40459264` |
| `Video-Fetch-1.0.0.0-x64-media-tools-sources.zip` | 302,126,633 | `93c10eae916ca9e3b4d1a96d5be556ce4fc82ec2735c676e0917b62c835990e1` |
| `Video-Fetch-1.0.0.0-x64-yt-dlp-sources.zip` | 224,933,691 | `73e1f50b19a122c6ce14b2be695ff650d974c44b9a2e5f49d19d33bf61ea07d0` |

**Source archives.** From the same worktree, `py -3 scripts/stage-windows-sources.py --ffmpeg-build <media build>\ffmpeg-9.1 --cache <source cache> --output "$env:TEMP\vf-step10-sources-7c8b2c8"` used a retained media build whose `ffmpeg.exe` and `ffprobe.exe` matched the release hashes. It verified 6 media inputs with 842 build records and 41 yt-dlp inputs. `--verify-only` then passed for both archives and printed the hashes above. The archives have 855 and 48 members, no `config.log`, and every relative inventory link names another member.

**Packaged window and screenshots.** This run used the `8609bc3` layout, an earlier build of this step. Its wide layout and app behavior match `7c8b2c8`; only the copyright line's reading order and narrow placement changed, and they were observed again below. `layout\runtime\pythonw.exe -B -m progress_window` opened the window, which a script sized to 1366 × 768 and drove with the commands its controls send. The [Mux index](https://test-streams.mux.dev/) listed 7 titles. **Big Buck Bunny - adaptive qualities** downloaded format `1080` and showed **Verified · Download complete**. Run `2026-12-07_16-33-07_y9gk4dax` under Downloads/Video Fetch held `page.dump` (1,879 bytes, `80c394329ce22037a32b9d0d4e8d16b1ac4f9bd692e21a5e27a9f53c491becff`) and `video.mp4` (488,204,087 bytes, `09bb36ddb73f08c76ca0f7024c1719244137c2939c0d898ea3e12dd505afff1f`, the Step 9 bytes). The packaged ffprobe found 1920×1080 H.264 High and 44.1 kHz stereo AAC-LC, 634.59 s, and a full decode exited 0. The screenshots in [`docs/store`](docs/store) come from this run. *Big Buck Bunny* © 2008 Blender Foundation, www.bigbuckbunny.org. [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/)

**Reading order at `7c8b2c8`.** The packaged window opened idle at its default 736 × 382 size. UI Automation read Text **Video Fetch 1.0.0.0 · Copyright © 2026 andremunay** before the **Activity** label and its log, with the line at the right of the label's row. At 420 pixels wide it still shared that row. At 300 pixels wide it wrapped to two lines above the label, which stayed directly above the log, and the reading order was unchanged. The window closed with exit code 0. `git diff 31e674a 7c8b2c8 -- progress_window.py` leaves the wide-row code path unchanged, so the screenshot still matches.

**Checks.** At `7c8b2c8`, with `VIDEO_FETCH_INPUT_CACHE` set to the build's cache, `py -3 -m unittest discover -s tests -v` from PowerShell ran 250 tests in 911.0 s. All passed, including the pinned yt-dlp inventory test, with 1 skipped: the opt-in native clipboard test. Gitleaks 8.30.1 found no leaks in the history of all refs (67 commits) or the worktree. A review of the 36 commits after `e4e4f58` found only the noreply commit identity, fixture profile paths, the Step 9 `Tester` account path and the LAN fixture address.

**Certification kit.** The owner ran the Windows App Certification Kit 10.0.26100.7705 elevated on the `8609bc3` unsigned MSIX on December 7, 2026, with report `%TEMP%\vf-step10-wack-8609bc3.xml`. The overall result was **WARNING**. Every required test passed except **DPIAwarenessValidation**, a warning from a static check: `pythonw.exe` has no PerMonitorV2 manifest. The app opts in at runtime through `SetProcessDpiAwarenessContext` in `win32_ui.set_dpi_awareness`, which the static check cannot see. The optional **Blocked executables** test failed, listing `CreateProcess` references in bundled runtimes such as `tcl86t.dll` and `node.exe`. That is expected for this full-trust app, which launches its bundled tools. The owner reran the kit elevated on the `7c8b2c8` unsigned MSIX at 22:54 on December 7, 2026, with these commands:

```powershell
& "C:\Program Files (x86)\Windows Kits\10\App Certification Kit\appcert.exe" reset
& "C:\Program Files (x86)\Windows Kits\10\App Certification Kit\appcert.exe" test -appxpackagepath "$env:TEMP\vf-step10-release-7c8b2c8\Andremunay.VideoFetch_1.0.0.0_x64.msix" -reportoutputpath "$env:TEMP\vf-step10-wack-7c8b2c8.xml"
```

The report names `Andremunay.VideoFetch` 1.0.0.0, publisher `CN=8869B3D9-6401-458D-9B43-7C1F94EC80FF`, on Windows 11 Home 10.0.26200, with a complete run. The overall result was again **WARNING**, with the same two results as above: the **DPIAwarenessValidation** warning and the optional **Blocked executables** failure. Every other test passed. The tested MSIX had SHA-256 `5ec0cf1da47f260eecf99ce5ab8b6029edec0875b619e594f9700be046edd7d5`, the release candidate above.

**Owner decisions, recorded December 7, 2026.** Distribute the media tools as built in all markets. Accept the reading that Microsoft's runtime files inside `yt-dlp.exe` sit outside the GPL-covered work. Paste the terms text, leave the website blank until Step 11, upload only the completed-download screenshot, and keep the source retention and SDK indemnity commitments. See the [submission packet](docs/store-submission.md#pricing-and-availability) and [license terms](docs/store-license-terms.md#owner-decisions). [#30](https://github.com/andremunay/video-fetch/issues/30) also remains open for the Microsoft runtime check.

**Publication record**

**Public source, before upload.** The owner made the repository public, and GitHub Release [`v1.0.0.0`](https://github.com/andremunay/video-fetch/releases/tag/v1.0.0.0) was published at 05:18 UTC on December 8, 2026, before the MSIX was uploaded. The tag resolves to `7c8b2c8`, the build commit. The release attaches both source archives, and its notes give their sizes and SHA-256 values from the table above. They name these notes and this record at `7fd3e90` as the authoritative hashes, because `PLAN.md` at the tag shows an earlier candidate's values. They also give the `--verify-only` command, the GitHub Issues fallback and the three-year retention commitment.

From a session with no GitHub credentials, the release page, the privacy page, the dependency inventory, the Issues page and `SOURCE.txt` at the tag each returned HTTP 200. Both archives downloaded with the sizes and SHA-256 values above. An anonymous clone of the tag checked out `7c8b2c8`, and from it `py -3 scripts/stage-windows-sources.py --output <download folder> --verify-only` reported 6 pinned inputs with 842 build records for the media tools and 41 pinned inputs for yt-dlp, exiting 0.

**Submission.** Partner Center Submission 1 for product `9NG9TST18H9N` was submitted on December 8, 2026 (UTC). It used the unsigned MSIX above, which Partner Center validated, and the [submission packet](docs/store-submission.md), with the differences listed in its [as-submitted section](docs/store-submission.md#as-submitted-december-8-2026). The listing is free in all markets. Its additional license terms are the 5,073-character [terms text](docs/store-license-terms.md#terms-to-paste) (SHA-256 `60463f155c93be3aed3c2f18d6d370e0e527ea892f8962f6a665ad80fa652a04`), and its description is the packet's 1,566-character text (SHA-256 `a0446b586422ac0302560f9eb258eba48807c8abe499a09d9a8e3a844c4b9011`). Both hashes were taken from the Partner Center fields and match the repository text. The IARC questionnaire produced 3+, ESRB Everyone, PEGI 3 and USK Everyone, each with the notice **Unrestricted Internet**. The submission was held for **Publish now**.

**Certification and publication.** The submission passed certification, and the owner then chose **Publish now**. On December 9, 2026, Partner Center showed the product **In Microsoft Store** from Submission 1, with Package Family Name `Andremunay.VideoFetch_q59hts92e5znp`.

**Live listing.** The signed-out web listing at [apps.microsoft.com/detail/9NG9TST18H9N](https://apps.microsoft.com/detail/9NG9TST18H9N) showed **Video Fetch** by **Andremunay** under Utilities & tools. It listed the price as **Free**, the rating as EVERYONE with **Unrestricted Internet**, a release date of 12/9/2026 and an approximate size of 213 MB. The description was the packet's text. The listing showed the copyright and non-affiliation line, the support and privacy links, and **Additional terms** whose text hashed to the same 5,073 characters and SHA-256 as above. The publisher's email, address and phone fields were empty.

**Store install on a fresh standard account.** On December 9, 2026, on the Step 9 test PC (Windows 11 Home x64, build 26200), the owner created the local account `StoreTest`. It belongs only to **Users**. Before the install, the Step 9 development-signed package was removed for all users. This left no package of this name installed or staged and no certificate in **Local Machine → Trusted People**, so the install could not reuse it. Signed in as StoreTest, the owner installed the free app from Microsoft Store. The install needed no certificate trust, shell commands or payment: Trusted People stayed empty, the listing is free and the package below is Store-signed.

- **Installed package.** An administrator's `Get-AppxPackage -AllUsers` over SSH listed `Andremunay.VideoFetch_1.0.0.0_x64__q59hts92e5znp`, installed for StoreTest only, with status **Ok** and signature kind **Store**. Its publisher is `CN=8869B3D9-6401-458D-9B43-7C1F94EC80FF` and its Package Family Name is `Andremunay.VideoFetch_q59hts92e5znp`. The installed manifest gives the same name, publisher, version 1.0.0.0 and x64. `AppxSignature.p7x` is valid, signed for that publisher by **Microsoft Marketplace CA G 024**.
- **Notices.** The installed `Notices` folder holds `SOURCE.txt`, `Video-Fetch-LICENSE.txt`, `README.txt`, `MANIFEST.tsv`, `docs`, `scripts`, `packaging` and `texts`. Its `SOURCE.txt` has SHA-256 `9deabdb3ae672514f5dd1ce8cfb3eb2ce2b9b810824462aa7f47efb0843c7983`, the same as the release candidate's layout.
- **Licensed sample.** StoreTest opened **Video Fetch** from Start at 14:58, entered the [Mux index](https://test-streams.mux.dev/) and downloaded **Big Buck Bunny - adaptive qualities**. **Open video** played it, and the owner heard the sound. The run folder `C:\Users\StoreTest\Downloads\Video Fetch\2026-12-09_14-58-28_fj435733` held `page.dump` (1,879 bytes, `80c394329ce22037a32b9d0d4e8d16b1ac4f9bd692e21a5e27a9f53c491becff`) and `video.mp4` (488,204,087 bytes, written at 15:01:32, `09bb36ddb73f08c76ca0f7024c1719244137c2939c0d898ea3e12dd505afff1f`). Both match the Step 9 and screenshot runs byte for byte, so the file is the verified 1920×1080 H.264 and AAC film. The window's `pythonw.exe` was running for StoreTest from the installed package folder.

**Follow-ups.** [#32](https://github.com/andremunay/video-fetch/issues/32) and [#33](https://github.com/andremunay/video-fetch/issues/33) were resolved by the order and release notes above, and the packet now requires both. [#30](https://github.com/andremunay/video-fetch/issues/30), [#34](https://github.com/andremunay/video-fetch/issues/34) and [#35](https://github.com/andremunay/video-fetch/issues/35) remain open. Step 11 added the andremunay.com page. The owner decided not to use it as the listing's website.

## Step 11 - Publish the source and launch on andremunay.com

**Depends on** Steps 6 and 10. **Outcome** Visitors can discover, install and get help with Video Fetch from the Software section. Contributors can find the exact source for the Store release.

**Scope** Publish the reviewed repository, tag the revision used for the certified build, and add release notes with the matching Store version, build instructions and third-party notices. Add a Video Fetch entry and project page to andremunay.com. Make **Get it from Microsoft Store** the primary action. Include a screenshot, a three-step guide, a licensed example, tested site examples and limits, the save location, privacy and help links, and a secondary source link. Link the README back to the public page.

**Verify** Starting at the live home page in a signed-out browser, follow Software → Video Fetch → Microsoft Store. On a clean Windows account, install, paste the example, open the saved video and locate its folder. Record the public URLs, installed version and result. Check the website at mobile width and with keyboard navigation. Open the source tag, privacy page and help link anonymously.

**Status, December 9, 2026 (local; December 10 in UTC): done.** Times in this step are UTC; local time is UTC−7. The andremunay.com page is live, the release notes are complete and the README links back to the page. The owner reported a working clean-account install from the page and decided to leave the Store listing's Website blank.

- **Source and release notes.** Step 10 published the repository and the GitHub Release [`v1.0.0.0`](https://github.com/andremunay/video-fetch/releases/tag/v1.0.0.0) at the build commit `7c8b2c8`, with both source archives. On December 10, 2026 at 00:24 UTC the release notes gained a **Build** section, which names Store version 1.0.0.0 for x64 and links [`docs/windows-build.md`](https://github.com/andremunay/video-fetch/blob/v1.0.0.0/docs/windows-build.md) and the README build section at the tag. They also gained a **Third-party notices** section, which links [`docs/windows-dependencies.md`](https://github.com/andremunay/video-fetch/blob/v1.0.0.0/docs/windows-dependencies.md) and [`docs/windows-notices.zip`](https://github.com/andremunay/video-fetch/blob/v1.0.0.0/docs/windows-notices.zip) at the tag and the package's `Notices` folder. The earlier text, the hashes and both assets are unchanged. At 00:29, anonymous requests returned HTTP 200 for all four linked files at the tag (`docs/windows-build.md`, `README.md`, `docs/windows-dependencies.md` and `docs/windows-notices.zip`). The README showed **Build the Windows package**, and the release page showed the new **Build** and **Third-party notices** headings.
- **Website.** The site PR [andremunay/andremunay#50](https://github.com/andremunay/andremunay/pull/50) passed its Quality gates and Workers Builds checks at `f1bc8f9`. It was merged at 00:20 UTC on December 10, 2026 as `40d50e4`, and the merge-triggered production deployment served [andremunay.com/video-fetch](https://andremunay.com/video-fetch) at 00:22 UTC.
  - **Software card.** Video Fetch is first in Software, with platform Windows, **Learn about Video Fetch** and **Get Video Fetch from Microsoft Store**.
  - **Project page.** The page leads with **Get it from Microsoft Store**. It shows the completed-download screenshot, a three-step guide, the licensed *Big Buck Bunny* example with its credit, the 11 sites from the [tested sites](docs/site-compatibility.md), the limits, the save location and the privacy, help and source links.
  - **GitHub exception.** The site normally has no GitHub links. The owner approved an exception for this page only, for the source release, the privacy statement on `main` (the Store's privacy URL) and Issues.
  - **Deferrals.** Lower-priority review findings are tracked in andremunay/andremunay#47, #48 and #49.
- **Live checks, December 10, 2026, 00:22–00:29 (December 9, 17:22–17:29 local).**
  - **Anonymous requests.** At 00:22, `curl` with no credentials got HTTP 200 for the home page, `/video-fetch`, `sitemap.xml` (which lists `/video-fetch`), the Store listing, the `v1.0.0.0` release, the privacy statement and Issues. At 00:29 the source tag's tree, [`tree/v1.0.0.0`](https://github.com/andremunay/video-fetch/tree/v1.0.0.0), also returned HTTP 200. The screenshot `/software/video-fetch/download-complete-v1.webp` returned `image/webp` with `Cache-Control: public, max-age=31536000, immutable`, and its SHA-256 `cb52dc709a351011757deb32f61390ced4a91f2e92a30177d54c319cd7acaa8b` matched the committed file.
  - **Browser journey.** In the app's built-in browser at 375 × 812, the home page's Software section showed the card. Enter on **Learn about Video Fetch** opened `/video-fetch` with no horizontal overflow and the screenshot loaded at 327 pixels wide from its 1366-pixel source. Enter on **Get it from Microsoft Store** opened `apps.microsoft.com/detail/9ng9tst18h9n`, titled "Video Fetch - Free download and install on Windows | Microsoft Store", which showed Andremunay, Utilities & tools and **Download**. That browser held Microsoft and GitHub sign-ins, so the journey was repeated signed out.
  - **Signed-out journey.** At 00:26 UTC a Playwright script opened installed Microsoft Edge with a new, empty context (0 cookies, no profile) at 375 × 812. It started at the live home page, pressed Enter on **Learn about Video Fetch** in the Video Fetch card and reached `https://andremunay.com/video-fetch`, titled "Video Fetch · Andre Munay", with no horizontal overflow. Enter on **Get it from Microsoft Store** reached `https://apps.microsoft.com/detail/9ng9tst18h9n?hl=en-US&gl=US`, with the same Store title. Its screenshot showed **Video Fetch**, Andremunay, Utilities & tools, the description, an **Install** button, the EVERYONE rating with Unrestricted Internet, and the signed-out account icon.
  - **Keyboard.** In the same built-in browser at 375 × 812, Tab from the top of `/video-fetch` reached the skip link, **Andre's software**, **Get it from Microsoft Store**, **CC BY 3.0**, the privacy, help and source links and the contact address, in that order. Each showed a 3-pixel solid outline. Every stop was at least 44 pixels tall except the inline **CC BY 3.0** link, which falls under the inline-link exception to the WCAG target-size rule. The served page has exactly these eight links. On the home page at the same width, Tab went from the skip link and the home logo to **Learn about Video Fetch** and **Get Video Fetch from Microsoft Store** in the Video Fetch card, then to the next card. Both card links showed the 3-pixel outline and were 44 pixels tall, and the page had no horizontal overflow. The example address, the *Big Buck Bunny* credit and the site names are plain text.
- **README.** The README links the Store listing (free, Windows 11 x64, build 26200 or later) and [andremunay.com/video-fetch](https://andremunay.com/video-fetch) below its introduction. Support links the andremunay.com page again.
- **Clean-account install (owner).** The owner was asked to use a new standard Windows account, first removing `Andremunay.VideoFetch` for all users on the Step 9 and 10 test PC so the Store would download it again. From the andremunay.com home page they were to follow Software → **Learn about Video Fetch** → **Get it from Microsoft Store**, install, paste `https://test-streams.mux.dev/`, download **Big Buck Bunny - adaptive qualities**, open the saved video and use **Open folder**. At 00:42 on December 10, 2026 the owner reported: "Clean account install worked." The report did not give the installed version or the run folder, so neither is recorded here. The Store offers only 1.0.0.0.
- **Store website (owner decision).** On December 10, 2026 the owner decided not to enter `https://andremunay.com/video-fetch` in Partner Center. The page names the tested video sites, and the listing copy names none, to avoid trademark and endorsement questions under Store policies 10.1 and 11.2. The listing's **Website** stays blank. The [submission packet](docs/store-submission.md#properties) records the decision.

## Step 12 - Release a notarized macOS app for Apple silicon

**Depends on** Steps 8 and 11 and the owner's Apple Developer account. **Outcome** A Mac user on Apple silicon can download Video Fetch from andremunay.com, open it from Applications without a security override, paste a link and open the saved video.

**Scope** Separate the shared workflow from Windows-only code so the Windows package does not change behavior. Choose the Mac window toolkit at the start of this step. Show that it supports a labeled field, VoiceOver announcements and keyboard-only use in a short prototype before committing to it. Give the Mac window the Step 8 behavior: the title choice, progress, **Open video** and **Open folder**, **Details** with both HTML dumps, next actions for failures, a support summary with the macOS version, and cancel. Cancel must stop every process the run started. Validate HTTPS with the macOS trust store. Try installed Chrome, then Edge, for scripted pages. If neither opens, keep the HTML and show which browser to install. Save to `~/Downloads/Video Fetch`. If macOS denies access to Downloads, explain how to allow it.

Build a `.app` bundle from pinned inputs with arm64 Python, Tcl/Tk if the toolkit needs it, the Python dependencies, the Playwright driver, yt-dlp, FFmpeg/ffprobe and a Node.js runtime for yt-dlp. Declare and test a minimum macOS version. Extend the dependency inventory, notices and corresponding source to the Mac binaries. Sign every executable and library with Developer ID and a secure timestamp under the hardened runtime. Grant only the entitlements a bundled runtime is shown to need, and record the reason for each in the build document. Notarize and staple the app and a `.dmg`. The owner creates the Developer ID certificate and the notarization credential in their keychain. Neither goes in the repository. Attach the `.dmg` and its SHA-256 to a GitHub Release at the build tag. Add a Mac download to andremunay.com/video-fetch alongside the Store action, with its requirements and first-open steps. Update the README, privacy statement and release notes for macOS.

**Verify** Run the test suite and short fixtures from a source checkout on the Mac, then build from a clean checkout. Record the command, revision, bundle identifier, version, architecture, minimum macOS version, size and checksum. Record the output of `codesign --verify --deep --strict`, `spctl --assess` and `stapler validate`, and confirm the notarization log has no issues. On the MacBook, use a new standard account where Python, FFmpeg, yt-dlp and Node.js are not on PATH, and record that. Download the `.dmg` in Safari from the live andremunay.com page, copy the app to Applications and open it. Confirm the only prompt is the standard first-open confirmation for a downloaded app. Complete the direct MP4, Play-triggered, two-title and no-media fixtures served from a test host, then the licensed sample. Record input URLs, selected formats, dimensions from ffprobe, audio, duration and saved paths. Play each saved video with sound through **Open video** and find it with **Open folder**. Cancel a second transfer, and confirm in `ps` that no yt-dlp, FFmpeg or browser process remains. Repeat the main flow with only the keyboard and with VoiceOver, and record what VoiceOver announces. With Chrome and Edge unavailable, run the Play-triggered fixture and confirm the readable failure and the kept HTML. Deny Downloads access once and record the guidance. On Windows, rerun the test suite and the Windows build check to confirm the Windows release is unchanged.

**Status, December 10, 2026 (local, UTC−7): in progress; the signed build and the owner checks are pending.** The code, the build and its documentation are on branch `claude/step-12-macos-app`. At `8171b6d` the ad hoc build, packaged fixtures, cancel and window checks below passed. The Mac source suite had two worker-discovery failures and one fixture error, and the Windows suite had two console errors that also occur on `main`. The review fixes in `6d42df7` resolved the worker-discovery failures. The owner chose to keep macOS 13.5 as the declared minimum and to state that only macOS 27.2.1 was tested. A Developer ID build needs the login keychain, which SSH cannot unlock, so the owner runs it in Terminal. The GUI checks are the owner's.

- **Environment.** MacBook with an Apple A18 Pro, macOS 27.2.1 (26B131), Xcode 27.2 (27B52), Google Chrome 157.0.8103.78, no Edge, Homebrew, Node or FFmpeg. The Mac checks ran over SSH from the Windows PC as the logged-in user, in `~/video-fetch-work`, a clone of the public repository with the branch fetched from a Git bundle. Window checks ran in that user's GUI session through `open`. SSH sessions cannot read `~/Downloads`, so every scripted run set `HOME` to a scratch folder and saved under its `Downloads/Video Fetch`.
- **Toolkit choice.** A short AppKit prototype through PyObjC 13.1 reported its link field's accessibility title as the visible label, posted a VoiceOver announcement for each status, accepted typed text, moved focus field → **Download** → field with Tab and Shift-Tab, and started on Space and Return. AppKit was kept; Tk was not needed.
- **Fixtures for the Mac.** The fixtures encode their media with FFmpeg's libx264 and test sources, which the LGPL build leaves out. Their encodes were recorded on Windows with the winget FFmpeg and copied into place on the Mac by a wrapper around `subprocess.run`, keyed by the exact FFmpeg command. Everything else ran unchanged: the fixture servers, pages and URLs, and every other command. The servers ran on the Mac's loopback under CPython 3.14.6.
- **Source checkout (`8171b6d`).** A new venv of CPython 3.14.6 installed `requirements.txt` and yt-dlp from PyPI (Playwright 1.66.0, PyObjC 13.1, truststore 0.10.5, yt-dlp 2026.12.06) and the Chromium shell. For the suite, Playwright was then set to the app's pinned 1.65.2 wheel with its shell 159.0.8154.6, as on Windows, and the bundle's LGPL `ffmpeg` and `ffprobe` were on PATH. `python -m unittest discover -s tests -v` ran 258 tests in 608 s: 216 passed and 39 were skipped (33 Windows-only, 3 Windows PowerShell, 2 that need a libx264 encode with an absolute output path, and the cached `yt-dlp.exe` check). Three failed. `test_r9_encrypted_vod_keeps_key_headers_on_the_exact_request` needs FFmpeg's HLS encryption muxer, which the LGPL build leaves out. `test_worker_compressed_text_masters_preserve_bom_and_transcoded_member_uri` and `test_service_worker_identity_responses_reach_dedicated_worker_fetch_and_xhr` failed three of three repeats each: a dedicated worker's first fetches at startup reach the network but not the page observer, so only the child playlists were found. The first failed with Playwright 1.66.0 too; the second passed once under 1.66.0. Both pass on Windows. This is a macOS timing gap in discovery of masters fetched by a worker the moment it starts, to triage before release. `tests/mac_window_check.py` from source with the LGPL `ffmpeg` on PATH completed `http://127.0.0.1:8768/watch` (format 450) and `http://127.0.0.1:8767/choice` (**Selected feature**), each ending **Verified · Download complete** with focus on **Open video**.
- **Clean-checkout build (`8171b6d`, ad hoc).** `bash scripts/build-macos-app.sh --media-directory ~/vf-build/ffmpeg-a/bin --output ~/vf-build/out2 --input-cache ~/vf-build/cache` printed `Checkout 8171b6de7d99063104df8782d6d82325789f4bab` and verified all 11 inputs. It reported `23 Mach-O files, all arm64; highest declared minimum macOS 13.5`; `lipo -archs` gave arm64 for all 23. Bundle identifier `com.andremunay.videofetch`, version 1.1.0 (1.1.0.0), `LSMinimumSystemVersion` 13.5. The launcher, FFmpeg and Node declare 13.5 and libpython 11.0. The app is 255,776 KiB. The ad hoc `Video-Fetch-1.1.0.0-macOS-arm64.zip` was 83,066,897 bytes (`829c4f77b55c67c94873601992a1c0f35a4395b0255c0ec322c573c801cc8be2`) and the `.dmg` 92,341,518 bytes (`a78910a2be4dfb4ac9a5248d4bce8c449ddf0577c65fd99ecea808fa41be3c5c`). These are test artifacts, not release files. `codesign --verify --deep --strict --verbose=2` reported `valid on disk` and `satisfies its Designated Requirement`. FFmpeg's two programs matched their pinned hashes after two independent builds of `scripts/build-macos-ffmpeg.sh`.
- **Entitlement evidence.** Node signed ad hoc under the hardened runtime without entitlements exited 133 with `Failed to reserve virtual memory for CodeRange`. With only `allow-jit` it printed v26.13.1 and drove Chrome for the fixtures below. [Build document](docs/macos-build.md#entitlements)
- **Packaged worker (`8171b6d` build).** `tests/mac_package_check.py` ran the bundle's own Python, `run_session.py` and tools against fixtures served on the Mac's loopback. Results, all checked with the bundled `ffprobe`, each 2 s long with mono AAC: direct MP4 `http://127.0.0.1:8767/direct.mp4` → format `mp4`, 256 × 144; Play-triggered `http://127.0.0.1:8768/watch` → Chrome opened, **Main feature** selected, format 450, 384 × 216; two-title `http://127.0.0.1:8768/choice` → **Road trip**, format `mp4`, 256 × 144, and `http://127.0.0.1:8767/choice` → **Selected feature**, format 140, 128 × 72; separate video and audio `http://127.0.0.1:8767/separate` → `520+sound-English` merged, 320 × 180; no-media `http://127.0.0.1:8766/no-media` → `no-media` after Chrome, `page.dump` and `rendered.dump` kept. The licensed sample `https://test-streams.mux.dev/` with **Big Buck Bunny - adaptive qualities** saved format 1080 over HTTPS: H.264 1920 × 1080 and stereo AAC at 44.1 kHz, 634.59 s, 488,204,087 bytes. A Downloads folder made unreadable gave `output-folder` with the Files & Folders guidance.
- **Cancel (`8171b6d` build).** Cancel during the slow `/interrupt` transfer stopped the worker and yt-dlp's Python in 1.07 s. Cancel after **Google Chrome opened** on `/no-media` stopped the worker, Node and Chrome with its helpers, seven processes across two sessions, in 1.12 s. Afterwards `ps -A` listed no yt-dlp, FFmpeg, Node, Chrome or bundle Python process.
- **Window (`8171b6d` build).** `tests/mac_window_check.py` ran `mac_window.py` from the bundle in the GUI session with synthetic keys. The link field (AXTextField) has the title element "Paste the link to a video page or video file". Typing a URL and pressing Return started each run. On `/choice` the chooser took focus, Return downloaded **Selected feature**, and focus moved to **Open video**. Announcements were each stage, the transfer at ≈75.6% and 100%, and **Verified · Download complete**; the no-media run announced **Failed · Browser discovery. This page has no downloadable video. Choose View HTML to see what was saved.** and focused **View HTML**. Tab reached the field, **Download**, **Open video**, **Open folder**, **Copy support summary**, **Show details**, **Notices**, **View HTML**, **View rendered HTML** and Activity; Shift-Tab reversed. Space on **Copy support summary** copied `macOS: 27.2.1` with App version 1.1.0.0, and Command-I toggled details. `open -n "Video Fetch.app"` started `Contents/MacOS/Video Fetch`, registered as `com.andremunay.videofetch` (arm64), with libpython and AppKit loaded.
- **Windows (`8171b6d`).** `py -3 -m unittest discover -s tests -v` ran 258 tests in 1,108 s with 3 skipped (the POSIX session test, the native clipboard test and the cached `yt-dlp.exe` build check) and 2 errors. Both errors, `test_ctrl_c_cancels_browser_scan_and_joins_discovery_thread` and `test_ctrl_c_with_temporarily_blocked_cli_output`, time out waiting for `GenerateConsoleCtrlEvent` in this agent's console-less session. The same two tests fail the same way at `origin/main` (`d48c285`) in the same session. The rest of `tests/test_windows_build.py`, which runs `tests/check-windows-build.ps1`, passed. `git diff origin/main -- packaging/windows` changes only `APP_FILES`, which adds `platform_support.py` and `run_session.py`; staging those 18 files and importing them in isolation succeeded. Every other Windows input, the manifest and the notices are unchanged.
- **Website.** Branch `claude/video-fetch-mac-download` in andremunay/andremunay, commit `b6d7e62`, adds **Download for Mac**, the first-open steps and `Windows · macOS`. Its unit tests, typecheck, lint and the project-page E2E tests passed locally. The disk image is too large for the site, so the button links the GitHub Release asset; the two new GitHub links need the owner's approval. Not pushed.
- **Pending (owner).** Run the Developer ID build in Terminal on the Mac from the final release candidate, the branch tip that is checked out on the Mac, signed, notarized and tagged `v1.1.0.0`. The tag, the GitHub Release and the signed build must all name that one commit, not `8171b6d`. Record `codesign`, `spctl` (expect `source=Notarized Developer ID` for the app and the disk image), `stapler validate` for both, an empty `issues` list in both notarization logs, and the sizes and SHA-256 of the signed zip and `.dmg`. Stage the media source archive with `scripts/stage-macos-sources.sh`. Publish the `v1.1.0.0` release and the website, then, as **Testing Tester**, a new standard account with no Python, FFmpeg, yt-dlp or Node on PATH: download the `.dmg` in Safari from the live page, confirm the only prompt is the standard first-open confirmation, allow Downloads, complete the fixtures from a test host and the licensed sample, play each video with sound through **Open video**, use **Open folder**, cancel a transfer and check `ps`, repeat with only the keyboard and with VoiceOver (recording what it says), run the Play-triggered fixture with Chrome and Edge unavailable, and deny Downloads once.
- **Pending (owner): recheck on the release commit.** Before release, rerun the affected Mac checks on the signed build of that same commit and record them with its SHA: the worker-discovery tests (`test_worker_compressed_text_masters_preserve_bom_and_transcoded_member_uri`, `test_service_worker_identity_responses_reach_dedicated_worker_fetch_and_xhr`, `test_new_worker_waits_for_a_slow_observer_before_its_first_fetch`), the packaged-worker fixtures (`tests/mac_package_check.py`), and the cancel and window checks (`tests/mac_window_check.py`, including `--quit-during-discovery`).
- **December 11, 2026.** Review fixes landed in `6d42df7`: worker-startup discovery, quit cleanup, browser-session cleanup and others. At `6d42df7` the three worker-discovery tests passed 3/3 on the Mac from source, using the encode-replay runner. The `8171b6d` entries above describe the earlier ad hoc build.

## Step 13 - Verify the first update and ongoing support

**Depends on** Step 12. **Outcome** Existing Windows and Mac users can receive a tested fix and keep their saved videos.

**Scope** Document how to refresh pinned downloader or browser components on both platforms, update their notices, and rerun the short fixtures and licensed sample on each. For Windows, increment the MSIX version under the same identity and submit release notes to the Store. For macOS, increment the app version under the same bundle identifier, sign, notarize and staple the new `.dmg`, and replace the download on andremunay.com and the GitHub Release. Tag the source once for both builds. Give users plain-language instructions for checking for updates (Microsoft Store on Windows, the andremunay.com page on a Mac) and for reporting a problem with the support summary.

**Verify** For the first maintenance release, start each platform with the previous version installed and a completed run in Downloads. On Windows, apply the update through the Store. On the Mac, download the new `.dmg` from andremunay.com and replace the app in Applications. On each, record both versions, reopen the earlier video and HTML, and complete a new download. Uninstall through Windows Settings, and on the Mac move the app from Applications to the Trash. Confirm the app is removed and the user’s saved files still open. Record the observed results against the release tag.
