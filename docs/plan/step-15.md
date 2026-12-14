# Step 15 — Download from eleven more popular video sites

[Plan index](../../PLAN.md)

**Depends on** Step 12 (the shared workflow and the Mac app, version 1.1.1.0). It does not depend on Step 13. **Outcome** On Windows and on a Mac, a signed-out user who pastes a public, on-demand video page from Pinterest, Telegram, Kick, Threads, VK Video, Snapchat, Internet Archive, OK.ru, RUTUBE, Bluesky or Niconico gets that video at the best quality the site offers, or a readable reason why not.

Step 14 ships this work in the first maintenance release, so this step comes before it in the plan.

## What happens now

[Site compatibility](../site-compatibility.md) covers eleven sites. Nine of them are routed to a yt-dlp site extractor by `site_pages.POST_PATHS`: `video_fetch.discover_page` sees a matching host and path, reports **Looking up the video identified by this … page.**, and passes the post to yt-dlp. YouTube watch pages fall back to yt-dlp's YouTube extractor, and Twitch goes through generic static discovery.

Any other host goes through generic discovery: static discovery of HLS and MP4 sources in the page, then browser discovery in Chrome or Edge. That is how the eleven sites below are handled today, although the pinned yt-dlp (2026.11.23) has an extractor for nine of them. Generic discovery on these pages can miss the video, pick a preview or a lower rendition, or time out. Nobody has run any of them through Video Fetch.

A preliminary survey ranked the next sites by monthly visits and noted whether yt-dlp 2026.11.23 recognizes their video URLs (`yt-dlp --list-extractors` on Windows, December 14, 2026):

| # | Site | Monthly visits | yt-dlp 2026.11.23 |
| ---: | --- | ---: | --- |
| 12 | Pinterest | 1.22B | `Pinterest` |
| 13 | Telegram | 848M | `telegram:embed` |
| 14 | Kick | 316M | `kick:clip`, `kick:vod` (also `kick:live`, out of scope) |
| 15 | Threads | 270M | No extractor; yt-dlp reports an unsupported URL. Video Fetch reads the post's own DASH master instead (below). |
| 16 | VK Video | 230M | `vk` |
| 17 | Snapchat | 205M | `SnapchatSpotlight` only, so it depends on the URL |
| 18 | Internet Archive | 174M | `archive.org` |
| 19 | OK.ru | 155M | `Odnoklassniki` |
| 20 | RUTUBE | 113M | `rutube` |
| 21 | Bluesky | 81M | `Bluesky` |
| 22 | Niconico | 80M | `niconico` |

The survey's traffic source and month are not recorded. Record them in the site compatibility document when this step is implemented, as was done for the first eleven sites.

## What should change, and why

Route each site that yt-dlp recognizes to its extractor, the way Dailymotion and Bilibili are routed now, so the site's own player data decides which video it is and yt-dlp evaluates the formats it offers. Threads gets a route of its own that hands yt-dlp the post's DASH master. Generic discovery stays the fallback for every other page.

- **Routes.** Add host and path patterns to `site_pages.POST_PATHS` for the video page URLs a user would paste: Pinterest pins (including `pin.it` short links after redirect), public Telegram channel posts (`t.me/<channel>/<id>`), Kick clips and VODs, VK Video (`vkvideo.ru` and `vk.com/video…`), Snapchat Spotlight, Internet Archive items (`archive.org/details/<id>`), OK.ru videos, RUTUBE videos, Bluesky posts (`bsky.app/profile/<handle>/post/<id>`) and Niconico watch pages. Add host aliases for mobile and regional hosts that redirect to the same page. Live streams, channels, profiles, playlists and search pages stay out, as the [release specification](../product.md) excludes live broadcasts.
- **Extractor restriction.** Where a site's post can hold several videos (Telegram, VK wall posts, Bluesky, Internet Archive items with several files), add it to `site_pages.POST_EXTRACTORS` so `discover_post_entries` lists its titles with `--use-extractors` and the existing title choice. Give `post_id` and `post_target` what each site needs to keep the selected video after a redirect.
- **Snapchat.** Route only Spotlight URLs. A story or profile link keeps generic discovery. If that finds nothing, the existing no-media message applies.
- **Threads.** yt-dlp has no Threads extractor, but a signed-out Threads post page carries the post's own data, including a DASH master. Video Fetch routes Threads posts, reads that master and lets yt-dlp choose from it, following the rule to use a master when one is available. See [Threads investigation](#threads-investigation) for what this was tested on.
  - **Route.** Add `threads.com` and `threads.net` posts (`/@<user>/post/<code>`) to `POST_PATHS`. `/share/<id>` short links and `threads.net` redirect to the canonical `threads.com/@<user>/post/<code>`, sometimes with an `xmt` query, so route on the final URL.
  - **Page request.** Send `Accept: text/html,application/xhtml+xml;q=0.9,*/*;q=0.8` with the existing `User-Agent: Video Fetch/1` when requesting a Threads page. Without an `Accept` header, Threads returns a 0.66 MB page shell with no post data. Add the header only for Threads hosts, so other sites' responses don't change.
  - **Post data.** Parse the page's `<script type="application/json">` blocks in memory, and pick the object whose `code` equals the post code from the URL. The page also embeds replies and other posts, each with its own `code`, so never take the first video found. `media_type` 2 is a video, and `video_dash_manifest` holds an MPD whose `BaseURL`s are absolute, signed CDN URLs. `video_versions` lists a progressive MP4 with audio, used only when there is no master. A carousel (`carousel_media`) with several videos becomes the existing title choice, one title per video item. A post with no video ends with the existing no-media message.
  - **Rendered page first (option B).** The owner chose [option B](#threads-quality) on December 14, 2026, for the full quality Threads offers browsers. Open the post in the browser that browser discovery would use: Edge, then Chrome, on Windows; Chrome, then Edge, on a Mac; Playwright's Chromium from a source checkout. Wait for the page to load, and read the same `<script type="application/json">` blocks from the rendered page. Use the same 30-second budget as browser discovery, and stop the browser and its helpers once the data is read or the budget runs out. The browser reads only the page. It does not play or save media.
  - **Fallback.** If no browser opens, the budget runs out, or the rendered page has no post with the matching `code`, use the static page request (option A). Log **Using the Threads page without a browser; quality may be lower.** A Mac without Chrome or Edge can therefore still download Threads posts, at the lower quality.
  - **Download.** Give yt-dlp the chosen master from a loopback URL, as the HLS relay does now: extend `download_video.MediaRelay` to serve an in-memory DASH manifest as `application/dash+xml` at a `.mpd` path. yt-dlp's generic MPD parser lists the formats, and the usual `-f bv*+ba/b` chooses and merges them. Media requests go straight from yt-dlp to the CDN, as they do for site extractors. The master's URLs are signed and expire (`oe=` query), so read it in the same run as the download. Before building on this, check that the CDN serves the browser master's signed URLs to yt-dlp's own requests.
  - **Playback.** The 1080p track is VP9, which yt-dlp merges into MP4 with the AAC audio. The existing Instagram result saved this same VP9 track on Windows. Confirm that the saved file plays through **Open video** on Windows and on the Mac. If the Mac can't play it, record that and ask the owner before preferring H.264 there.
- **Failures.** A site that requires login, is blocked in the user's region, or offers only DRM-protected formats ends with an existing failure code and a readable next action, and saves nothing. Niconico and the Russian sites may restrict access outside their regions, and the checks must record which applies.
- **Docs.** Extend the site compatibility document with the eleven sites, their sample pages, results and credits.

## Scope and dependencies

- **Prerequisite.** Step 12 is merged.
- **This PR owns** the routes, aliases and per-site identity handling in `site_pages.py`; the Threads page request, post-data parser and DASH relay path in `video_fetch.py` and `download_video.py`; the unit tests and fixtures; and the site compatibility document.
- **Unchanged.** The pinned yt-dlp version, the Windows MSIX version (1.0.0.0) and the Mac version (1.1.1.0). Packaging and release files don't change. If a site only works with a newer yt-dlp, record that and leave the update to Step 14, which owns refreshing pinned components.
- **Step 14 owns** building, versioning and releasing these changes to existing Windows and Mac users.
- **Step 13** (blocked) owns a built-in Chromium on the Mac.
- **Sample pages.** On December 14, 2026 the owner left the choice of sample pages to the implementer and asked for simple, small ones. Use the *Wikipedia Art installation* clip (45.8 s), already used for five other sites, where it is posted: [Threads](https://www.threads.com/@wikipedia/post/DclaKNLlGqi) and [Bluesky](https://bsky.app/profile/wikipedia.org/post/3mu5g557znk2s), per the [Wikimedia credits list](https://meta.wikimedia.org/wiki/Social_media/Credits_and_attribution). For each other site, use the shortest public, on-demand video you can find from an official account or of an openly licensed work, preferably under one minute and 25 MB. Record its credit.
- **Decisions.** The Threads approach above was investigated on December 14, 2026 at the owner's request. On December 14, 2026 the owner chose [option B](#threads-quality): the rendered page when a browser opens, otherwise the static request.

### Threads quality

Threads tailors the master to the requester. For the sample post:

| Requester | Master size | Video tracks | Best |
| --- | ---: | --- | --- |
| `Video Fetch/1` with `Accept: text/html` | 6,184 bytes | 2 H.264 (`avc1.64001f`, `avc1.4d001e`) | 720 × 1280, 1.80 Mb/s |
| Chromium 156 (the desktop app's browser pane), signed out | 17,181 bytes | 8 VP9 | 1080 × 1920, 3.18 Mb/s (`1643573047155277v`) |

Both include the same AAC track (`1643560427156539a`). The browser's 1080p track has the same ID Instagram gave for this clip in the existing compatibility run. The options were:

- **A. Static request only.** Simple and fast, and needs no browser. Saves 720p H.264 for the sample.
- **B. Rendered page when a browser is available.** Read the same post data from the page as Chrome or Edge renders it, in the way browser discovery already opens scripted pages, and use option A when no browser opens. Saves the full 1080p for the sample but adds a browser launch to every Threads run.

**Chosen: B** (owner, December 14, 2026). Don't change the static request's `User-Agent` to get the larger master.

## Acceptance criteria and verification

| # | Observable outcome | How to verify |
| --- | --- | --- |
| A1 | Each supported video page URL is routed to its site extractor, and URLs that are not supported are not. | New unit tests in `tests/test_video_fetch.py` (or a new `tests/test_site_pages.py`) call `post_site` and `post_target` with a positive URL per site and alias, including a Threads `/share/` redirect target with an `xmt` query, and with negatives: a profile, a channel, a live stream, a Snapchat story and a Threads profile. They return the site name for positives and `None` for negatives. |
| A2 | The existing sites and fixtures behave as before. | On Windows, `py -3 -m unittest discover -s tests` passes, apart from the two `test_ctrl_c_*` console errors that also occur on `main` in a console-less session. On the Mac from source, `test_browser_discovery`, `test_step3_regressions`, `test_video_fetch`, `test_filter_regressions`, `test_ad_filter`, `test_output_name` and `test_mac_support` pass. `git diff origin/main -- packaging` is empty. |
| A3 | A post with several videos offers a choice, and a link to one video selects it. | A unit test with recorded `discover_post_entries` output for one multi-video site shows a title choice. For each site added to `POST_EXTRACTORS`, a live check of a multi-video post records the titles offered and the one saved. |
| A4 | Each recognized site saves the intended video at the best offered quality on Windows. | In a signed-out Windows session, paste one public sample page per site (Pinterest, Telegram, Kick, VK Video, Snapchat Spotlight, Internet Archive, OK.ru, RUTUBE, Bluesky, Niconico) into the Windows CLI and the progress window. For each, record the URL, whether it selected automatically, asked for a choice or stopped, the format IDs, file name, duration, dimensions and audio from ffprobe. Decode the whole file and match a frame to the post. Compare the selected formats with `yt-dlp -F` for the same URL. |
| A5 | The same pages work on a Mac. | Run the A4 pages from a source checkout on the MacBook and record the same fields. Note which runs used Chrome for browser discovery. |
| A6 | A Threads post saves its own video from the rendered page's master when a browser opens. | Unit tests use a short local fixture page holding several posts' JSON, of which only the requested `code` is a video with a DASH master whose `BaseURL`s point to the step 3 fixture server. The page is opened in the test browser, the relay serves the master as `application/dash+xml`, and the run saves the fixture's best video and audio. Further fixtures: a carousel with two videos offers both titles, a post without video ends with the no-media message, and a page with no matching `code` saves nothing. Live: paste the Threads sample, then its `/share/` link, on Windows (Edge) and on the Mac from source (Chrome). Expect `1643573047155277v+1643560427156539a` at 1080 × 1920, or a higher track if Threads offers one. Record the format IDs, dimensions, codecs, duration and audio, decode the whole file, match the frame at 3 s and play it through **Open video**. |
| A9 | Without a browser, Threads falls back to the static page and still saves the post's video. | A unit test makes every browser launch fail. The run logs **Using the Threads page without a browser; quality may be lower.**, reads the static fixture page sent with `Accept: text/html`, and saves the fixture's video. Live: run the Threads sample with browsers unavailable to the run (on Windows, a source run with the launch patched to fail, labelled as such, since Edge is always installed; on the Mac, by moving Chrome aside with the owner's agreement). Expect `1643560687156513v+1643560427156539a`, H.264 720 × 1280. |
| A10 | Cancel during the Threads browser read leaves no browser process. | Cancel on the Threads sample while the browser is reading the page, on Windows and on the Mac. The run ends cancelled, nothing is saved, and Task Manager or `ps -A` shows no browser, helper or Node process from the run. |
| A7 | A blocked, login-only or region-restricted page saves nothing and says why. | For any sample that fails this way, and for one Snapchat story link, record the failure code, the next action shown and that `Downloads/Video Fetch` gained no file and no `.video-fetch-` folder. |
| A8 | The site compatibility document lists all twenty-two sites. | `docs/site-compatibility.md` has a row for each new site with its page, result, format IDs, dimensions and seconds, a note for each failure, the survey's source and month, and credits for the sample pages. |

## Threads investigation

Run on Windows on December 14, 2026, signed out, with yt-dlp 2026.11.23 and a script outside the repository. Nothing was saved apart from the test video.

- **Sample.** `https://www.threads.com/@wikipedia/post/DclaKNLlGqi`, the *Wikipedia Art installation* clip.
- **Without `Accept`.** Python `urllib` with Video Fetch's current headers (`User-Agent: Video Fetch/1`, `Accept-Encoding: gzip, deflate`) got HTTP 200 and 661,560 characters, with no `video_dash_manifest` and no `video_versions`.
- **With `Accept`.** The same request with `Accept: text/html,application/xhtml+xml;q=0.9,*/*;q=0.8` got 964,609 characters with both fields. Exactly one embedded object had `code` `DclaKNLlGqi`: `media_type` 2, `has_audio` true, no carousel, and a 6,184-byte master.
- **Download.** With the master served from `http://127.0.0.1:18790/post.mpd`, `yt-dlp -F` listed `1643560427156539a` (AAC audio only), `1643560713823177v` (360 × 640) and `1643560687156513v` (720 × 1280, H.264). `-f "bv*+ba/b"` saved `1643560687156513v+1643560427156539a`: H.264 720 × 1280 with AAC, 45.835 s, 10,662,158 bytes. `ffmpeg -f null` decoded the whole file without error, and the frame at 3 s shows the acrylic Wikipedia installation with the caption "It's Wikipedia's 25th birthday".
- **Short links.** `https://www.threads.com/share/Dl0ZVu2wP/` redirected once to `https://www.threads.com/@wikipedia/post/DctZ8NJD63x?xmt=…`. `https://www.threads.net/@wikipedia/post/DclaKNLlGqi` and `https://www.threads.com/t/DclaKNLlGqi` redirected once to `https://www.threads.com/@wikipedia/post/DclaKNLlGqi`.
- **Browser.** In a signed-out Chromium 156 browser pane (the Claude desktop app's, user agent `Chrome/156.0.8078.129`), the same post's JSON held the 17,181-byte VP9 master described under [Threads quality](#threads-quality). The page showed a sign-in prompt over the post but still played the video. Profile pages ask for sign-in after scrolling, so only post pages are in scope.

## Implementation notes

- Before writing patterns, confirm each extractor's `_VALID_URL` in yt-dlp 2026.11.23 and run `yt-dlp --simulate --print "%(extractor)s %(id)s"` on each sample page. Keep the Video Fetch pattern no wider than what yt-dlp accepts and what a user would paste from the address bar or share button.
- Short links (`pin.it`, `vk.cc`) are resolved by the page request. Check that `post_target` routes on the final URL and keeps the original's selection where the final URL drops it.
- Telegram's extractor reads the `t.me/<channel>/<id>?embed=1` page. Confirm that `site_video` passes a URL the extractor accepts, and that a post with several videos lists each one.
- Internet Archive items can hold several derivatives of the same film. Choose by yt-dlp's format ranking, not by file order, and check that the choice prompt doesn't list one film's derivatives as separate titles.
- Keep each run's evidence in the step file's status section when the step is done, as in earlier steps. Don't save page HTML. Video Fetch keeps pages in memory only.
