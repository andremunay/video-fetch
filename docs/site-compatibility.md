# Video site compatibility

Twenty-two sites are covered: eleven from the first release, below, and [eleven more from Step 15](#eleven-more-sites-step-15).

The Windows compatibility run before the title-selection fix downloaded all eleven linked public videos automatically on December 5, 2026. Each file contained video and audio and passed a full FFmpeg decode. These checks cover one signed-out page per site.

After the title-selection fix, the Bilibili page in the table offers two parts. Choose the first for the licensed Big Buck Bunny sample. A link to a specific part selects it automatically.

## Sites and results

The shortlist prioritizes widely visited sites where someone can paste a public, on-demand video page. Ranks are worldwide, across all website categories, for October 2026. They measure visits to the entire domain and exclude native app use. Vimeo and Dailymotion add two dedicated video hosts. Semrush estimated 56.75 million and 819.58 million visits respectively that month. Subscription catalogs and live broadcasts fall outside the [first release](product.md). [Similarweb global ranking](https://www.similarweb.com/blog/research/market-research/most-visited-websites/) · [Vimeo traffic](https://www.semrush.com/website/vimeo.com/overview/) · [Dailymotion traffic](https://www.semrush.com/website/dailymotion.com/overview/)

| Site | Rank | Page to paste | Format IDs | Dimensions | Seconds | Run folder |
| --- | ---: | --- | --- | --- | ---: | --- |
| YouTube | 2 | [Share the Knowledge (Arabic)](https://www.youtube.com/watch?v=ol8Iay9O7Tk) | `137+251` | 1920×1080 | 34.08 | `2026-12-05_11-35-53_870k1lge` |
| Facebook | 3 | [Wikipedia Art installation](https://www.facebook.com/reel/1061241986489294) | `1643569847155597v+1643560427156539a` | 1080×1920 | 45.84 | `2026-12-05_11-36-54_udivov05` |
| Instagram | 4 | [Wikipedia Art installation](https://www.instagram.com/p/DclZ2PWOJbo/) | `dash-1643573047155277v+dash-1643560427156539a` | 1080×1920 | 45.84 | `2026-12-05_11-36-54_6ocwx0qn` |
| X | 6 | [NASA Citizen Science eclipse video](https://x.com/DoNASAScience/status/1713910355842257261) | `hls-871+hls-audio-128000-Audio` | 1280×720 | 102.51 | `2026-12-05_11-36-56_h6q174vz` |
| TikTok | 7 | [Wikipedia Art installation](https://www.tiktok.com/@wikipedia/video/7679065498935479560) | `bytevc1_1080p_1123331-1` | 1080×1920 | 45.84 | `2026-12-05_11-37-00_bs9356xi` |
| Reddit | 9 | [What flying felt like in 1979](https://www.reddit.com/r/aviation/comments/1ptnke4/what_flying_felt_like_in_1979/) | `3596+7-audio_0` | 1920×1080 | 120.88 | `2026-12-05_11-36-03_1j0msro0` |
| LinkedIn | 17 | [Wikipedia Art installation](https://www.linkedin.com/posts/wikipedia-the-free-encyclopedia_if-your-most-recent-rabbit-hole-was-transformed-activity-7499087900496601088-fn9g) | `1` | 720×1280 | 45.83 | `2026-12-05_11-37-17_pzrrhrxp` |
| Bilibili | 24 | [Big Buck Bunny, first part](https://www.bilibili.com/video/BV1gi4y1V7Xx/) | `30080+30280` | 1920×1080 | 634.57 | `2026-12-05_11-41-20_xogfqfrq` |
| Twitch | 28 | [NASA spacewalk clip](https://www.twitch.tv/nasa/clip/SassyMistyHerringCoolStoryBob-pE-YtZRS_7PiXkTE) | `mp4` | 1280×720 | 30.03 | `2026-12-05_11-36-14_byu7ofqy` |
| Dailymotion | — | [Big Buck Bunny](https://www.dailymotion.com/video/x9yfz8u) | `hls-1080@60` | 1920×1080 | 634.61 | `2026-12-05_11-39-49_u41fkhb2` |
| Vimeo | — | [Share the Knowledge (Arabic)](https://vimeo.com/222361640) | `4030+audio-high-العربية` | 1920×1080 | 34.05 | `2026-12-05_11-48-45_cr38fyxa` |

The runs used the Windows CLI and yt-dlp 2026.11.23, before Video Fetch stopped saving page HTML and per-run folders. Each run folder under Downloads/Video Fetch contains the original `page.dump` and a finished `video.mp4` (YouTube produced `video.mkv`). A frame three seconds into each file matched its subject. The Windows progress window also completed the Facebook Reel in `2026-12-05_11-41-02_e7irqta3` and the Vimeo film in `2026-12-05_11-49-28_ssdsz3ch`. With Chrome marked unavailable for a separate check, Microsoft Edge supplied the same Vimeo master formats and Video Fetch saved the film in `2026-12-05_11-51-34_i94mz2qh`.

Facebook and Instagram merged separate video and audio tracks for the requested post. Reddit supplied its master through its public embed. Bilibili completed both DASH tracks using byte-range requests. Dailymotion completed on a repeat after a temporary CDN DNS failure. The Vimeo watch page and published player presented verification or denied access to the headless browser and extractor. A fresh installed Chrome window loaded the signed-out player and supplied its master for the same video ID. The run retained `rendered.dump` alongside the original.

The Mux index still offered **Big Buck Bunny - adaptive qualities**. Its master selected format `1080` at 1920×1080 in a format-only control check. The platform table reports the actual selected formats and decoded dimensions. [Mux index](https://test-streams.mux.dev/) · [Adaptive master](https://test-streams.mux.dev/x36xhzz/x36xhzz.m3u8)

The Windows regression run passed 192 tests. After the Vimeo browser change, the launcher-program tests (24), progress-window tests (17) and rendered-dump checks (2) also passed.

## Eleven more sites (Step 15)

Step 15 routes ten more sites to yt-dlp's site extractors and reads Threads posts' own DASH master. A preliminary survey ranked them 12 to 22 by monthly visits. Its traffic source and month were not recorded, and the implementer could not establish them, so the visit figures in [Step 15](plan/step-15.md#what-happens-now) remain unsourced; the owner should add the source and month. Each page is a public, on-demand video from an official account or of an openly licensed work, chosen to be short.

| Site | Rank | Page to paste | Result | Format IDs | Dimensions | Seconds |
| --- | ---: | --- | --- | --- | --- | ---: |
| Pinterest | 12 | [Adopt a Pixel with NASA's Nancy Grace Roman Telescope](https://www.pinterest.com/pin/142567144448951872/) | Automatic | `V_720P` | 720×1280 | 9.47 |
| Telegram | 13 | [Faster Video Loading, Better Quality](https://t.me/telegram/340) | Automatic | `0` | 1080×1080 | 10.03 |
| Kick | 14 | [whats kick cooking](https://kick.com/kick/clips/clip_01KZ3F4V8R89TM23G2N0FYRN9V) | Automatic | `0` | 1920×1080 | 32.02 |
| Threads | 15 | [Wikipedia Art installation](https://www.threads.com/@wikipedia/post/DclaKNLlGqi) | Automatic; Google Chrome read the post | `1643573047155277v+1643560427156539a` | 1080×1920 (VP9) | 45.84 |
| VK Video | 16 | [VK Звонки](https://vkvideo.ru/video-22822305_456241864) | Automatic | `url1080` | 1920×1080 | 20.04 |
| Snapchat | 17 | [NASA Spotlight](https://www.snapchat.com/spotlight/W7_EDlXWTBiXAEEniNoMPwAAYeG9xcGd0ZWd3AZ14BVv0AZ14BQkrAAAAAQ) | Automatic, by generic static discovery | `mp4` | 540×960 | 87.33 |
| Internet Archive | 18 | [Nixon 1960 ad with Henry Cabot Lodge](https://archive.org/details/Election_Ads/Commercial-Nixon1960ElectionAdwVPcandidateHenryCabotLodge.mpg) | Automatic | `2` (original MPEG-1) | 352×240 | 54.57 |
| OK.ru | 19 | [Подписывайся на 'ОК для медиа'!](https://ok.ru/video/1346475657801) | Automatic; no audio offered | `sd` | 480×480 | 13.27 |
| RUTUBE | 20 | [RUTUBE update notice](https://rutube.ru/video/12bf0cd07ebc998f4c47840d2c18c2c9/) | Automatic | `m3u8-4031-1` | 1920×1080 | 15.12 |
| Bluesky | 21 | [Wikipedia Art installation](https://bsky.app/profile/wikipedia.org/post/3mu5g557znk2s) | Automatic | `blob` | 1080×1920 | 45.91 |
| Niconico | 22 | [Big Buck Bunny](https://www.nicovideo.jp/watch/sm22312215) | Automatic | `video-h264-360p+audio-aac-64kbps` | 640×360 | 33.08 |

Titles are as saved. The runs used `py -3 video_fetch.py` on Windows on December 14, 2026, signed out, with yt-dlp 2026.11.23, Chrome 159 and Edge 159, from the working tree based on `84e6e12` with the Step 15 changes uncommitted. Each file had video, and audio where the site offers it, passed `ffmpeg -v error -i <file> -f null -` and showed the post's subject three seconds in. The same pages gave the same formats and dimensions on the MacBook from source with Chrome 157. Video Fetch saves only the finished video, so there are no run folders; the evidence is in [Step 15](plan/step-15.md#status-and-evidence).

- **Quality.** Each selection is yt-dlp's best for the title. Pinterest's `V_720P` file is 720×1280 although yt-dlp lists it as 1080×1920; its HLS renditions also stop at 720×1280. OK.ru offers only video tracks for this clip, up to 480×480, and the Telegram Tips clips below have no audio track. Kick and Telegram list a single format. RUTUBE's 1920×1080 HLS is its highest, VK's `url1080` matches its highest 1920×1080 tracks, and Bluesky's `blob` original is larger than its 720×1280 HLS.
- **Threads.** Chrome got the larger master, with eight VP9 tracks up to 1080×1920; the static page's master has two H.264 tracks up to 720×1280. A run in which only Edge opened saved `1643560687156513v+1643560427156539a`, H.264 720×1280, as did a run with every browser launch patched to fail, which logged **Using the Threads page without a browser; quality may be lower.** The [share link](https://www.threads.com/share/Dl0ZVu2wP/) opened a different Wikipedia post, *This is your sign NOT to go hiking in a humid subtropical climate…*, whose best rendered track is H.264 720×1280 (`17983377999118379v+17983377957118379a`, 48.51 s).
- **Several videos.** [Telegram Tips 244](https://t.me/TelegramTips/244) offered two titles; choosing the second saved message 245 (496×848, 14.50 s) and `?single` saved message 244 (464×848, 13.40 s). The [Election_Ads item](https://archive.org/details/Election_Ads) offered ten titles, one per film, each with its original and derivatives as formats; on the Mac, choosing the tenth saved the original MPEG-1 shown above.
- **Snapchat.** Spotlight pages stay with generic discovery: yt-dlp's `SnapchatSpotlight` extractor fails on every tested Spotlight with **Unable to extract next.js data**, in 2026.11.23 and 2026.12.06, and Spotlight links redirect to `/@nasa/spotlight/…`, which it doesn't accept. Static discovery finds the Spotlight's own MP4. The Spotlight page request sometimes ends early (`IncompleteRead`); a repeat succeeded.
- **Failures.** [A geo-restricted Niconico video](https://www.nicovideo.jp/watch/so38016254) and [a channel-members video](https://www.nicovideo.jp/watch/so37602536) end with `download-failed`, the extractor's reason in the log and nothing saved. The Snapchat story link `https://story.snapchat.com/s/nasa` opens the NASA profile, which has no public story now; generic discovery offered its 14 Spotlight videos as a title choice. No DRM-only sample was found among these sites.
- **Windows certificates.** On the development PC, Python's OpenSSL with the Windows certificate stores rejects hosts that chain through Let's Encrypt's `Root YE` and `ISRG Root X2` with **certificate has expired**, because the Windows intermediate store holds an expired copy of `ISRG Root X2` (cross-signed by `ISRG Root X1`, valid to September 15, 2025) and OpenSSL prefers it to the current one the server sends. Windows' own verifier accepts the same hosts. It affects yt-dlp's downloads with `--compat-options no-certifi`: the Internet Archive item failed when archive.org redirected to `dn711100.ca.archive.org` and succeeded when it redirected to a GoDaddy-certified `us` node, and Bluesky's HLS listing on `video.bsky.app` failed while its original `blob` still saved. The Mac was not affected.

### Recheck for 1.2.0.0 (Step 14)

On December 15, 2026, the same eleven pages were run again with yt-dlp 2026.12.12, Python 3.14.11 and Playwright 1.66.0, from commit `f5e654b`, signed out. On Windows they ran through `video_fetch.py` with Chrome 159 and Edge 159; on the MacBook (macOS 27.2.1) from source with Chrome 157. Every page gave the same format IDs, dimensions and seconds as the table above, and each file decoded without error with `ffmpeg -v error -i <file> -f null -`. Chrome opened for Threads on both and saved the VP9 1080×1920 track. Two differences:

- **Internet Archive on Windows** still fails with **certificate has expired**, as described under Windows certificates. It saved on the Mac.
- **Flaky first tries on Windows.** The first OK.ru run ended with yt-dlp's **Unable to extract player**, and the first Pinterest page request timed out during the TLS handshake. Both succeeded when run again; `yt-dlp -F` on the OK.ru page also worked with 2026.11.23 and 2026.12.12 at the same time.

yt-dlp 2026.12.12's `SnapchatSpotlight` still fails with **Unable to extract next.js data**, so Snapchat stays with generic discovery. The 1.2.0.0 progress window, driven through its own handlers from the staged MSIX layout, completed Pinterest, Kick, Telegram 340, OK.ru, RUTUBE and Bluesky with **Verified · Download complete**. The 1.2.0.0 Mac app's window completed Threads, Telegram Tips 244 (second title, message 245), Pinterest and Bluesky, and ended the geo-restricted Niconico video with **Failed · Preparing download** and nothing saved. [Step 14](plan/step-14.md#status-and-evidence) has the details.

## Repeating the checks

Use a signed-out Windows session. Paste the exact page link into Video Fetch and record whether it selects the intended video automatically, asks for a choice, or stops. For an offered retry or choice, record the action as well as the result. For a completed transfer, record the format IDs, file name, duration, dimensions and audio. Decode the whole file and check the picture against the post. To claim best available quality, also compare the selected formats with those offered for that title. Keep the licensed [Mux adaptive sample](product.md#public-sample) as the repeatable public quality check.

## Initial check before the fixes

Only YouTube and Twitch completed automatically. TikTok required a manual choice. Facebook and Instagram offered fragments that failed verification. X, LinkedIn, Bilibili and Dailymotion timed out. Reddit and Vimeo displayed access blocks.

The initial run used `py -3 video_fetch.py` from the working tree based on `7649828`, including uncommitted changes, with yt-dlp `2026.11.23`. All eleven pages produced an original HTML dump. FFmpeg decoded all video and audio streams in the three completed files without error. A frame at three seconds matched the subject of each post. Maximum available quality and the Explorer launcher were outside this check.

Evidence is in the following run folders under the Windows Downloads location, `Video Fetch`. The successful outputs were `video.mkv` for YouTube and `video.mp4` for TikTok and Twitch.

| Site | Run folder(s) |
| --- | --- |
| YouTube | `2026-12-05_11-26-38_dfm_b1zo` |
| Facebook | `2026-12-05_11-26-37_7o9lebv2`, `2026-12-05_11-28-05_9sevcyrx` |
| Instagram | `2026-12-05_11-26-39_jhuj0m4n`, `2026-12-05_11-28-05_smj2vj9y` |
| X | `2026-12-05_11-26-57_xl2dlprt`, `2026-12-05_11-28-35_4iclrdj0` |
| TikTok | `2026-12-05_11-27-03_j3iw24wb`, `2026-12-05_11-28-09_7eerduds` |
| Reddit | `2026-12-05_11-27-09_9xed84st` |
| LinkedIn | `2026-12-05_11-27-24_kf3fic67` |
| Bilibili | `2026-12-05_11-27-30_js22pwn2` |
| Twitch | `2026-12-05_11-27-42_hn4o85gm` |
| Dailymotion | `2026-12-05_11-28-13_tqzbf5ct` |
| Vimeo | `2026-12-05_11-27-57_r41bjygb` |

## Sample credits

Wikimedia lists the platform copies and media credits for *Wikipedia Art installation*. *Share the Knowledge (Arabic)* was produced with the Wikimedians of Iraq, Asiacell and the Wikimedia Foundation and is licensed CC BY-SA 3.0. Using the same title on several sites makes it easier to spot a wrong download. [Wikimedia social post credits](https://meta.wikimedia.org/wiki/Social_media/Credits_and_attribution) · [Share the Knowledge credits and license](https://commons.wikimedia.org/wiki/File:Wikipedia_-_Share_the_Knowledge_(Arabic).webm)

*Big Buck Bunny* © 2008 Blender Foundation, www.bigbuckbunny.org, licensed under [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/). The Reddit test uses a native upload with separate video and audio URLs documented on Commons. NASA links the X video in its eclipse coverage and hosts the spacewalk clip on its Twitch channel. [Blender credits](https://peach.blender.org/about/) · [Reddit sample provenance](https://commons.wikimedia.org/wiki/File:What_flying_felt_like_in_1979.webm) · [NASA eclipse coverage](https://science.nasa.gov/get-involved/citizen-science/nasas-scientists-and-volunteers-tackle-the-october-14-solar-eclipse/)

Step 15 samples: NASA posted the Pinterest pin and the Snapchat Spotlight on its official accounts. Telegram posted *Faster Video Loading, Better Quality* on its official `@telegram` channel and *Move Chats From Other Apps* on `@TelegramTips`. The Kick clip is from the official `kick` channel, the VK clip from VK's official community, the OK.ru clip from OK's official `okmedia` group and the RUTUBE clip from the official RUTUBE channel. The Election_Ads item is marked public domain on the Internet Archive. The Niconico upload is a 33-second excerpt of *Big Buck Bunny*, credited as above. [Election_Ads item](https://archive.org/details/Election_Ads)
