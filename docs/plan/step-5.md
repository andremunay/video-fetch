# Step 5 — Filter likely ads during video discovery

[Plan index](../../PLAN.md)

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
