# Step 3 — Download the selected video at the best available quality

[Plan index](../../PLAN.md)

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
