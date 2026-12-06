# Video site compatibility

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

The runs used the Windows CLI and yt-dlp 2026.11.23. Each run folder under Downloads/Video Fetch contains the original `page.dump` and a finished `video.mp4` (YouTube produced `video.mkv`). A frame three seconds into each file matched its subject. The Windows progress window also completed the Facebook Reel in `2026-12-05_11-41-02_e7irqta3` and the Vimeo film in `2026-12-05_11-49-28_ssdsz3ch`. With Chrome marked unavailable for a separate check, Microsoft Edge supplied the same Vimeo master formats and Video Fetch saved the film in `2026-12-05_11-51-34_i94mz2qh`.

Facebook and Instagram merged separate video and audio tracks for the requested post. Reddit supplied its master through its public embed. Bilibili completed both DASH tracks using byte-range requests. Dailymotion completed on a repeat after a temporary CDN DNS failure. The Vimeo watch page and published player presented verification or denied access to the headless browser and extractor. A fresh installed Chrome window loaded the signed-out player and supplied its master for the same video ID. The run retained `rendered.dump` alongside the original.

The Mux index still offered **Big Buck Bunny - adaptive qualities**. Its master selected format `1080` at 1920×1080 in a format-only control check. The platform table reports the actual selected formats and decoded dimensions. [Mux index](https://test-streams.mux.dev/) · [Adaptive master](https://test-streams.mux.dev/x36xhzz/x36xhzz.m3u8)

The Windows regression run passed 192 tests. After the Vimeo browser change, the launcher-program tests (24), progress-window tests (17) and rendered-dump checks (2) also passed.

## Repeating the checks

Use a signed-out Windows session. Paste the exact page link into Video Fetch and record whether it selects the intended video automatically, asks for a choice, or stops. For an offered retry or choice, record the action as well as the result. Keep the original `page.dump` and the rendered dump when Chromium opens. For a completed transfer, record the format IDs, filename, duration, dimensions and audio. Decode the whole file and check the picture against the post. To claim best available quality, also compare the selected formats with those offered for that title. Keep the licensed [Mux adaptive sample](product.md#public-sample) as the repeatable public quality check.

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
