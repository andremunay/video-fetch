# Step 15 — Download from eleven more popular video sites

[Plan index](../../PLAN.md)

**Depends on** Step 12 (the shared workflow and the Mac app, version 1.1.1.0). It does not depend on Step 13. **Outcome** On Windows and on a Mac, a signed-out user who pastes a public, on-demand video page from Pinterest, Telegram, Kick, Threads, VK Video, Snapchat, Internet Archive, OK.ru, RUTUBE, Bluesky or Niconico gets that video at the best quality the site offers, or a readable reason why not.

Step 14 ships this work in the first maintenance release, so this step comes before it in the plan.

**Status, December 14, 2026: implemented, with pending owner checks.** The routes, the Threads reader and the docs are on branch `claude/step-15-more-sites`, based on `84e6e12`, committed as `d2536eb` plus the review fixes. Automated checks and the live runs below passed on Windows and on the Mac from source, except where noted. Pending: playback through **Open video** (especially the VP9 Threads file on the Mac), the Mac window checks, the Mac A9 run (which needs Chrome moved aside with the owner's agreement), the remaining Windows progress-window runs for A4, a live multi-video VK wall post, and the survey's source and month. See [Status and evidence](#status-and-evidence).

**Update, December 15, 2026.** The owner folded this step's pending owner checks into [Step 14](step-14.md), the 1.2.0.0 release that ships these sites. They run on the 1.2.0.0 candidates. On those candidates, with yt-dlp 2026.12.12, the remaining Windows progress-window runs for A4 passed except Internet Archive, which hit the known Windows certificate failure, the Mac window checks passed for Threads, Telegram, Pinterest, Bluesky and a failing Niconico page, and every sample gave the same result as below on Windows and the Mac, apart from the known Internet Archive certificate failure on Windows. Still pending on the owner: **Open video** playback, the Mac A9 run with Chrome moved aside, a live multi-video VK wall post, and the survey's source and month. See [Step 14 results](#step-14-results-on-the-1200-candidates).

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
  - **Rendered page first (option B, visible Chrome first).** The owner chose [option B](#threads-quality) on December 14, 2026, for the full quality Threads offers browsers, and then chose to open installed Chrome first. Open the post the way the Vimeo player window does (`vimeo_player.py`): installed Chrome in a visible window (`channel="chrome"`, `headless=False`), then Edge, packaged and from a source checkout alike, with `chromium_sandbox=True` in a package. Don't use Playwright's headless Chromium for Threads, and don't change any `User-Agent`. Report which browser opened. Wait for the page to load, and read the same `<script type="application/json">` blocks from the rendered page. Use the same 30-second budget as browser discovery, and close the browser and its helpers once the data is read, when the budget runs out and on cancel. The browser reads only the page. It does not play or save media.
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
- **Decisions.** The Threads approach above was investigated on December 14, 2026 at the owner's request. On December 14, 2026 the owner chose [option B](#threads-quality): the rendered page when a browser opens, otherwise the static request; and then visible installed Chrome first, then Edge.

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

The implementation's first browser test found that Threads chooses the master by the browser's `User-Agent`, so the browser that browser discovery uses would not get it. On Windows on December 14, 2026, with the same sample post, signed out:

| Requester | Master | Best |
| --- | ---: | --- |
| Static `Video Fetch/1` with `Accept: text/html` | 6,184 bytes | H.264 720p |
| Playwright headless shell 159 (`HeadlessChrome`) | 6,184 bytes | H.264 720p |
| Edge 159, headless | 6,184 bytes | H.264 720p |
| Edge 159, visible window (`Chrome/159.0.0.0 … Edg/159.0.0.0`), twice | 6,184 bytes | H.264 720p |
| Chrome 159, headless (`HeadlessChrome`) | 6,184 bytes | H.264 720p |
| **Chrome 159, visible window (`Chrome/159.0.0.0 Safari/537.36`)** | **17,181 bytes** | **VP9 1080p** |
| Chromium 156 browser pane (`… Chrome/156.0.8078.129 Safari/537.36 …`) | 17,181 bytes | VP9 1080p |
| Headless shell with its context `User-Agent` set to plain Chrome or the pane's | 17,181 bytes | VP9 1080p |
| Mac: Playwright Chromium 159 headless, Chrome 157 headless | 6,184 bytes | H.264 720p |

Cookies (only `csrftoken` and `ig_did`) and reloads made no difference. The CDN served the 1080p master's signed URLs to yt-dlp: `bv*+ba/b` on the loopback master saved `1643573047155277v+1643560427156539a`, VP9 1080 × 1920 with AAC, 45.835 s, 18,568,346 bytes, decoded without error.

**Chosen: visible Chrome first** (owner, December 14, 2026, option 1 of three offered). Open installed Chrome in a visible window, then Edge, as the Vimeo player does. Edge gets the 720p H.264 master; that is expected, not a failure.

## Acceptance criteria and verification

| # | Observable outcome | How to verify |
| --- | --- | --- |
| A1 | Each supported video page URL is routed to its site extractor, and URLs that are not supported are not. | New unit tests in `tests/test_video_fetch.py` (or a new `tests/test_site_pages.py`) call `post_site` and `post_target` with a positive URL per site and alias, including a Threads `/share/` redirect target with an `xmt` query, and with negatives: a profile, a channel, a live stream, a Snapchat story and a Threads profile. They return the site name for positives and `None` for negatives. |
| A2 | The existing sites and fixtures behave as before. | On Windows, `py -3 -m unittest discover -s tests` passes, apart from the two `test_ctrl_c_*` console errors that also occur on `main` in a console-less session. On the Mac from source, `test_browser_discovery`, `test_step3_regressions`, `test_video_fetch`, `test_filter_regressions`, `test_ad_filter`, `test_output_name` and `test_mac_support` pass. `git diff origin/main -- packaging` is empty. |
| A3 | A post with several videos offers a choice, and a link to one video selects it. | A unit test with recorded `discover_post_entries` output for one multi-video site shows a title choice. For each site added to `POST_EXTRACTORS`, a live check of a multi-video post records the titles offered and the one saved. |
| A4 | Each recognized site saves the intended video at the best offered quality on Windows. | In a signed-out Windows session, paste one public sample page per site (Pinterest, Telegram, Kick, VK Video, Snapchat Spotlight, Internet Archive, OK.ru, RUTUBE, Bluesky, Niconico) into the Windows CLI and the progress window. For each, record the URL, whether it selected automatically, asked for a choice or stopped, the format IDs, file name, duration, dimensions and audio from ffprobe. Decode the whole file and match a frame to the post. Compare the selected formats with `yt-dlp -F` for the same URL. |
| A5 | The same pages work on a Mac. | Run the A4 pages from a source checkout on the MacBook and record the same fields. Note which runs used Chrome for browser discovery. |
| A6 | A Threads post saves its own video from the rendered page's master when a browser opens. | Unit tests use a short local fixture page holding several posts' JSON, of which only the requested `code` is a video with a DASH master whose `BaseURL`s point to the step 3 fixture server. The page is opened in the test browser, the relay serves the master as `application/dash+xml`, and the run saves the fixture's best video and audio. Further fixtures: a carousel with two videos offers both titles, a post without video ends with the no-media message, and a page with no matching `code` saves nothing. Live: paste the Threads sample, then its `/share/` link, on Windows and on the Mac from source, with Chrome installed. Expect Chrome to open and `1643573047155277v+1643560427156539a` at 1080 × 1920, or a higher track if Threads offers one. Record a run in which Edge opened as an observation: Edge is expected to get the 720p H.264 master. Record the format IDs, dimensions, codecs, duration and audio, decode the whole file, match the frame at 3 s and play it through **Open video**. |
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

## Status and evidence

All runs on December 14, 2026, signed out, from the Step 15 code on branch `claude/step-15-more-sites`, based on `84e6e12` and committed as `d2536eb`; the review fixes below came after these runs. Windows: Windows 11 Home 10.0.26200, Python 3.14.6, yt-dlp 2026.11.23, FFmpeg N-124716, Playwright 1.65.2, Chrome 159.0.8154.58, Edge 159.0.4402.55. Mac: the MacBook (macOS 27.2.1) over SSH from the Windows PC, in a scratch clone `~/vf-step15-scratch/repo` with the changed files copied in, `HOME=~/vf-step15-scratch/home`, Python 3.14.6 in `~/vf-build/srcenv`, yt-dlp 2026.11.23, FFmpeg 8.1.1, Chrome 157.0.8103.78. Pages stayed in memory; only videos were saved.

### What changed

- **Routes (`site_pages.py`).** Post paths for Pinterest (`pinterest.com` and its country subdomains such as `uk.pinterest.com`, to which regional domains redirect), Telegram (`t.me/<channel>/<id>`), Kick clips (including `?clip=`) and VODs, VK (`vk.com`, `m.vk.com` and `vkvideo.ru` videos and clips, `vk.com` wall posts, and videos or wall posts opened over another page with `z=` or `w=`), Internet Archive (`archive.org/details/<item>` and a file below it), OK.ru, RUTUBE, Bluesky, Niconico and Threads (`threads.com` and `threads.net`). One alias, `m.vk.ru` → `m.vk.com`, follows the observed redirect of signed-out wall posts. A default port (`https://kick.com:443/…`, which `www.kick.com` redirects to) is dropped before matching and before yt-dlp sees the URL. Live streams, channels, profiles, playlists, searches, `m.ok.ru`, `m.vkvideo.ru` (a login page) and `telegram.me` (no redirect) stay unrouted.
- **Titles and selection.** `POST_EXTRACTORS` adds `telegram:embed`, `vk,vk:wallpost`, `Bluesky` and `archive.org`. `post_id` gives the VK video or wall ID from the path or query, the Internet Archive item, the Pinterest pin number and the Kick clip. `post_target` keeps Telegram's `?single` when the post is unchanged. An Internet Archive title's ID is `item/file name`, so that site alone may use `/`, `.` and other printable characters, and every ID is passed to yt-dlp's filter through `re.escape`. A VK wall post lists its videos in no fixed order, so a chosen wall video is downloaded from its own `vk.com/video…` page.
- **Threads (`site_pages.py`, `video_fetch.py`, `download_video.py`).** Threads page requests add `Accept: text/html,application/xhtml+xml;q=0.9,*/*;q=0.8`. `discover_threads` opens installed Chrome in a visible window, then Edge, as the Vimeo player does, reads the page's `application/json` scripts and keeps the object whose `code` is the post's. It reports which browser opened. If neither opens, 30 seconds pass or the rendered page has no such post, it logs **Using the Threads page without a browser; quality may be lower.** and reads the static page. A master is preferred to the progressive MP4; a carousel gives one title per video; no video gives no-media. `MediaRelay` serves the master from memory as `application/dash+xml` at a `.mpd` path, yt-dlp gets it with `--compat-options no-certifi` and fetches the media from the CDN directly. The code is in existing modules rather than a new one, because the packages list their application files under `packaging/`, which this step doesn't change.
- **Small changes found by the live runs and not in the plan.** yt-dlp's `WARNING: [generic] Falling back on generic information extractor`, printed for every relayed DASH master, is no longer shown for those downloads (`download_video.py`). A title that is itself a file name, as Internet Archive gives (`Commercial-….mpg`), is not given the extension twice: before, the item saved as `….mpg.mpg` (`video_fetch.py`). `output_name.py` treats the new sites' placeholder labels, such as **Kick video** and **OK.ru video**, as generic, as it already did for **Vimeo video**, so a post without a title is named from the page title or the date rather than **Kick video**.
- **Review fixes.** After `d2536eb`, the review's confirmed findings were fixed, each with regression tests:
  - R1: a single-video Internet Archive item, whose ID is the bare item identifier such as `gov.archives.arc.12171`, no longer fails with **invalid video identifier**.
  - R2: a `pin.it` share link, which opens `/pin/<id>/sent/?invite_code=…`, is routed to Pinterest.
  - R3: a copy of a Threads post without usable media no longer hides the full copy; the rendered page returns such a copy only once it has loaded, and Video Fetch then reads the static page before reporting no video.
  - R4: this status, the acceptance results and `PLAN.md` now show the step as implemented with pending owner checks.
  - R5: the Threads HTML `Accept` header follows each redirect: added on a redirect onto Threads, removed on one off it.
  - R6: a Threads master is used only when it has at least one `BaseURL` and all its `BaseURL`, `media`, `initialization` and `sourceURL` addresses are absolute; otherwise the progressive MP4 is used.
  - R7: closing the visible Threads window falls back to the static page at once instead of after 30 seconds.
  - Also: the generic extractor warning is hidden only for relayed DASH masters.

### Acceptance criteria

| # | Result | Evidence |
| --- | --- | --- |
| A1 | Passed | `tests/test_site_pages.py`: 27 routed pages with their site and post ID, including both Threads hosts and a share-link target with `xmt`; 40 unrouted pages, including profiles, channels, live pages, searches, a Snapchat story and Spotlight, a Threads profile and share link, and lookalike hosts; aliases, ports, short links and `?single`; the extractor names checked against `yt-dlp --list-extractors`. |
| A2 | Passed | Windows `py -3 -m unittest discover -s tests`: see [test runs](#test-runs); only the two known `test_ctrl_c_*` console errors. Mac: the seven named modules plus `test_site_pages` and `test_threads_post` at `415f3fc` (with the review fixes), from source over SSH: 251 tests in 621 s, OK, 2 skipped. An earlier combined Mac run at `d2536eb` had one browser-scan error that passed 3 of 3 times alone. `git diff origin/main -- packaging` is empty. |
| A3 | Passed, except VK | A recorded `discover_post_entries` output for `https://t.me/TelegramTips/244` gives **Video 1 — …** and **Video 2 — …** (`test_a3_a_multi_video_telegram_post_offers_a_title_choice`), and one for the Election_Ads item gives one title per film and an escaped ID filter. Live: Telegram Tips 244 offered two titles on Windows and the Mac; choosing 2 saved message 245, and `?single` saved message 244. The Election_Ads item offered ten titles, one per film; choosing 10 saved the original MPEG-1 on the Mac, and failed on Windows on a certificate (A4). No public multi-video VK wall post was found, so the VK case rests on a unit test with recorded rows. A Bluesky post holds at most one video. |
| A4 | Passed through the Windows CLI, with the Internet Archive caveat; progress window partial (Pinterest, Kick, Telegram 340, OK.ru, RUTUBE, Bluesky and Internet Archive window runs pending, owner) | Every sample through `py -3 video_fetch.py`: see the [compatibility table](../site-compatibility.md#eleven-more-sites-step-15) for formats, dimensions and seconds. All decoded with `ffmpeg -v error -i <file> -f null -` (exit 0, no output) and the frame at 3 s matched each post. Each selection is yt-dlp's best in `yt-dlp -F` (for Threads, `yt-dlp -F` on the relayed master). The progress window, created from source and driven through its own handlers, completed the Threads sample (`1643573047155277v+1643560427156539a`, VP9 1080×1920), Telegram Tips 244 after a title choice, and VK (`url1080`), each with **Verified · Download complete** and **Open video** enabled, and ended the geo-restricted Niconico video with **Failed · Preparing download. Try again later. …** The Internet Archive item saved once and then failed twice with **certificate has expired** when archive.org redirected to `dn711100.ca.archive.org`; see [Windows certificates](../site-compatibility.md#eleven-more-sites-step-15). |
| A5 | Passed | The same pages from source on the Mac gave the same format IDs, dimensions and durations, all decoded, frames matched. Chrome opened for both Threads runs. |
| A6 | Passed except **Open video** playback (pending, owner) | Fixture tests in `tests/test_threads_post.py` (Windows and Mac): the requested code among decoy posts saves the fixture's best video and audio (`fixture-216v+fixture-a`, 384×216 with audio); a two-video carousel offers both titles; a text post and a page without the code end with **No downloadable title found.** and save nothing; the relay serves the master as `application/dash+xml` at `.mpd`. Live: Chrome opened on Windows and the Mac and both saved `1643573047155277v+1643560427156539a`, VP9 1080×1920 with AAC, 45.835 s, 18,568,346 bytes, decoded without error, frame at 3 s the Wikipedia installation. The share link `https://www.threads.com/share/Dl0ZVu2wP/` resolved to the different post `DctZ8NJD63x` on both and saved `17983377999118379v+17983377957118379a` (H.264 720×1280, 48.505 s), the best in its rendered master. Observation: with only Chrome's launch patched to fail on Windows, **Microsoft Edge opened** and the run saved `1643560687156513v+1643560427156539a`, H.264 720×1280, as expected. Pending on the owner: **Open video** playback. |
| A7 | Passed | Through the window's worker on Windows: `https://www.nicovideo.jp/watch/so38016254` (geo-restricted, "available in Japan") and `https://www.nicovideo.jp/watch/so37602536` (channel members only) ended with `download-failed` and **Try again later. If it fails again, choose Copy support summary and report the problem.**, with the extractor's reason in the log. The Snapchat story link `https://story.snapchat.com/s/nasa` opened the NASA profile, which has no public story, and generic discovery offered its 14 Spotlight videos; cancelling the choice saved nothing. Each run left `Downloads/Video Fetch` with no new file and no `.video-fetch-` folder. No DRM-only sample was found. |
| A8 | Passed, except the survey source | `docs/site-compatibility.md` has a row, notes and credits for each new site. The survey's source and month could not be established and are recorded as unknown. |
| A9 | Passed on Windows; Mac pending | Fixture test with every launch failing: the run logs the fallback line, the static page is requested with `User-Agent: Video Fetch/1` and the HTML `Accept`, and the smaller fixture video is saved. Live, labelled: a Windows source run of the Threads sample with `video_fetch.launch_threads_browser` patched to fail for both channels logged **No installed Chrome or Edge browser could open the Threads post.** and **Using the Threads page without a browser; quality may be lower.**, and saved `1643560687156513v+1643560427156539a`, H.264 720×1280 with AAC, 45.835 s, 10,662,158 bytes, decoded without error. The Mac run is pending on the owner. |
| A10 | Passed | `run_session.RunWorker`, stopped as the window's Cancel does, right after **Google Chrome opened the signed-out Threads post window.** Windows: 8 processes were alive at Cancel (the worker, Node, 5 `chrome.exe`, `conhost`); none remained, no file or work folder was left and the scratch folder was removed. Mac: 7 processes (the worker, Node, Chrome and four helpers); none remained, `ps -A` showed no Chrome, and no file or work folder was left. |

### Test runs

- **Windows, `py -3 -m unittest discover -s tests`.** Before the change (`84e6e12`): 295 tests, 2 errors, 10 skipped. With the final changes: 318 tests in 977 s, 2 errors, 10 skipped. Both times the only errors were the known `test_ctrl_c_cancels_browser_scan_and_joins_discovery_thread` and `test_ctrl_c_with_temporarily_blocked_cli_output` console tests. `tests/test_site_pages.py` (12) and `tests/test_threads_post.py` (11) ran without skips. With the review fixes: 329 tests in 954 s, the same 2 errors, 10 skipped; `tests/test_site_pages.py` (13) and `tests/test_threads_post.py` (20) ran without skips.
- **Mac, `python -m unittest discover -s tests` with `-k` for `test_browser_discovery`, `test_step3_regressions`, `test_video_fetch`, `test_filter_regressions`, `test_ad_filter`, `test_output_name`, `test_mac_support`, `test_site_pages` and `test_threads_post`.** With the final changes: 241 tests in 661 s, 1 error, 2 skipped. The error was `test_fetch_only_sources_retain_the_effective_frame_referrer_policy` (`legacy-default`): the browser scan of its seven frames did not capture one frame's `fetch`. Step 15 doesn't change browser scanning, and the test passed three times in a row when run alone. An earlier run of the same modules, before the last fixes, gave 239 tests, OK, 2 skipped.
- **Lint.** `pyflakes` on the changed modules and tests reports only `download_video.py`'s unused `contextlib.suppress` import, which predates this step.

### Deviations and findings

- **Snapchat stays unrouted.** yt-dlp's `SnapchatSpotlight` fails on every tested Spotlight with **Unable to extract next.js data** in 2026.11.23 and 2026.12.06, and Spotlight links redirect to `/@user/spotlight/…`, which it doesn't accept. Generic static discovery already saves the Spotlight's own MP4, so routing would only break it. Revisit when a yt-dlp release fixes the extractor (Step 14 owns updates).
- **Windows certificate store.** The development PC's intermediate store holds an expired `ISRG Root X2` cross-sign, which OpenSSL prefers to the valid one the server sends, so yt-dlp with `--compat-options no-certifi` rejects Let's Encrypt `Root YE` hosts such as `dn711100.ca.archive.org` and `video.bsky.app`. Windows' own verifier and the Mac accept them. This predates Step 15 and affects any site on that chain; it needs its own change.

### Step 14 results on the 1.2.0.0 candidates

Run on December 15, 2026 from commit `f5e654b` (branch `claude/step-14-first-update`) with yt-dlp 2026.12.12, Python 3.14.11 and Playwright 1.66.0. Windows: Chrome 159.0.8154.59 and Edge 159.0.4402.55. Mac: macOS 27.2.1 with Chrome 157.0.8103.78. [Step 14](step-14.md#status-and-evidence) has the commands.

| # | Result | Evidence |
| --- | --- | --- |
| A4 | Windows progress-window runs passed, except Internet Archive | The 1.2.0.0 progress window from the staged MSIX layout, driven through its own handlers (URL typed into the field, `start`, title choice through `select`), saved Pinterest (`V_720P`), Kick (`0`), Telegram 340 (`0`), RUTUBE (`m3u8-4031-1`), Bluesky (`blob`) and OK.ru (`sd`, on the second try; the first ended with yt-dlp's **Unable to extract player**), each with **Verified · Download complete** and **Open video** and **Open folder** enabled. The Internet Archive item failed at **Preparing download** with **certificate has expired** (the known Windows certificate store issue); the support summary named `archive.org` and `download-failed`. The CLI rerun of all eleven samples matched the [compatibility table](../site-compatibility.md#recheck-for-1200-step-14). |
| A5 | Passed | The eleven samples from source on the Mac gave the same format IDs, dimensions and seconds, and decoded. Internet Archive saved the original MPEG-1. |
| Mac window | Passed | `tests/mac_window_check.py` with the 1.2.0.0 ad hoc app: Threads (VP9 1080×1920, 45.83 s), Telegram Tips 244 (second title, 496×848, 14.50 s), Pinterest and Bluesky completed and each added exactly its video; `https://www.nicovideo.jp/watch/so38016254` ended **Failed · Preparing download** and added nothing. |
| A6, A9 | Pending (owner) | **Open video** playback, including the VP9 Threads file on the Mac, and the Mac A9 run with Chrome moved aside. |

