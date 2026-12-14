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
| 15 | Threads | 270M | No extractor; yt-dlp reports an unsupported URL |
| 16 | VK Video | 230M | `vk` |
| 17 | Snapchat | 205M | `SnapchatSpotlight` only, so it depends on the URL |
| 18 | Internet Archive | 174M | `archive.org` |
| 19 | OK.ru | 155M | `Odnoklassniki` |
| 20 | RUTUBE | 113M | `rutube` |
| 21 | Bluesky | 81M | `Bluesky` |
| 22 | Niconico | 80M | `niconico` |

The survey's traffic source and month are not recorded. Record them in the site compatibility document when this step is implemented, as was done for the first eleven sites.

## What should change, and why

Route each site that yt-dlp recognizes to its extractor, the way Dailymotion and Bilibili are routed now, so the site's own player data decides which video it is and yt-dlp evaluates the formats it offers. Generic discovery stays the fallback for every other page and for Threads.

- **Routes.** Add host and path patterns to `site_pages.POST_PATHS` for the video page URLs a user would paste: Pinterest pins (including `pin.it` short links after redirect), public Telegram channel posts (`t.me/<channel>/<id>`), Kick clips and VODs, VK Video (`vkvideo.ru` and `vk.com/video…`), Snapchat Spotlight, Internet Archive items (`archive.org/details/<id>`), OK.ru videos, RUTUBE videos, Bluesky posts (`bsky.app/profile/<handle>/post/<id>`) and Niconico watch pages. Add host aliases for mobile and regional hosts that redirect to the same page. Live streams, channels, profiles, playlists and search pages stay out, as the [release specification](../product.md) excludes live broadcasts.
- **Extractor restriction.** Where a site's post can hold several videos (Telegram, VK wall posts, Bluesky, Internet Archive items with several files), add it to `site_pages.POST_EXTRACTORS` so `discover_post_entries` lists its titles with `--use-extractors` and the existing title choice. Give `post_id` and `post_target` what each site needs to keep the selected video after a redirect.
- **Snapchat.** Route only Spotlight URLs. A story or profile link keeps generic discovery. If that finds nothing, the existing no-media message applies.
- **Threads.** yt-dlp has no Threads extractor, and this step does not write one. Run signed-out public Threads posts through generic discovery and record what it finds. If it reliably finds the post's MP4, keep it. If it finds nothing, the page needs a login, or it picks the wrong video, record the result and file a follow-up issue for a dedicated Threads route. Don't add site-specific scraping in this PR.
- **Failures.** A site that requires login, is blocked in the user's region, or offers only DRM-protected formats ends with an existing failure code and a readable next action, and saves nothing. Niconico and the Russian sites may restrict access outside their regions, and the checks must record which applies.
- **Docs.** Extend the site compatibility document with the eleven sites, their sample pages, results and credits.

## Scope and dependencies

- **Prerequisite.** Step 12 is merged.
- **This PR owns** the routes, aliases and per-site identity handling in `site_pages.py`, any changes they need in `video_fetch.py` and `download_video.py`, the unit tests, and the site compatibility document.
- **Unchanged.** The pinned yt-dlp version, the Windows MSIX version (1.0.0.0) and the Mac version (1.1.1.0). Packaging and release files don't change. If a site only works with a newer yt-dlp, record that and leave the update to Step 14, which owns refreshing pinned components.
- **Step 14 owns** building, versioning and releasing these changes to existing Windows and Mac users.
- **Step 13** (blocked) owns a built-in Chromium on the Mac. Threads results on a Mac without Chrome or Edge are not part of this step.
- **Decisions.** Owner approval is needed for the Threads approach above, and for each sample page. Sample pages should be public posts by official accounts or of openly licensed works (for example *Big Buck Bunny* on Internet Archive), so the same title can be checked across sites.

## Acceptance criteria and verification

| # | Observable outcome | How to verify |
| --- | --- | --- |
| A1 | Each supported video page URL is routed to its site extractor, and URLs that are not supported are not. | New unit tests in `tests/test_video_fetch.py` (or a new `tests/test_site_pages.py`) call `post_site` and `post_target` with a positive URL per site and alias and with negatives: a profile, a channel, a live stream, a Snapchat story and a Threads post. They return the site name for positives and `None` for negatives. |
| A2 | The existing sites and fixtures behave as before. | On Windows, `py -3 -m unittest discover -s tests` passes, apart from the two `test_ctrl_c_*` console errors that also occur on `main` in a console-less session. On the Mac from source, `test_browser_discovery`, `test_step3_regressions`, `test_video_fetch`, `test_filter_regressions`, `test_ad_filter`, `test_output_name` and `test_mac_support` pass. `git diff origin/main -- packaging` is empty. |
| A3 | A post with several videos offers a choice, and a link to one video selects it. | A unit test with recorded `discover_post_entries` output for one multi-video site shows a title choice. For each site added to `POST_EXTRACTORS`, a live check of a multi-video post records the titles offered and the one saved. |
| A4 | Each recognized site saves the intended video at the best offered quality on Windows. | In a signed-out Windows session, paste one public sample page per site (Pinterest, Telegram, Kick, VK Video, Snapchat Spotlight, Internet Archive, OK.ru, RUTUBE, Bluesky, Niconico) into the Windows CLI and the progress window. For each, record the URL, whether it selected automatically, asked for a choice or stopped, the format IDs, file name, duration, dimensions and audio from ffprobe. Decode the whole file and match a frame to the post. Compare the selected formats with `yt-dlp -F` for the same URL. |
| A5 | The same pages work on a Mac. | Run the A4 pages from a source checkout on the MacBook and record the same fields. Note which runs used Chrome for browser discovery. |
| A6 | Threads gives a recorded, readable result. | Run two signed-out public Threads video posts on Windows. Record whether generic discovery saved the post's video or which failure and next action appeared. If it failed, the follow-up issue is filed and linked from the site compatibility document. |
| A7 | A blocked, login-only or region-restricted page saves nothing and says why. | For any sample that fails this way, and for one Snapchat story link, record the failure code, the next action shown and that `Downloads/Video Fetch` gained no file and no `.video-fetch-` folder. |
| A8 | The site compatibility document lists all twenty-two sites. | `docs/site-compatibility.md` has a row for each new site with its page, result, format IDs, dimensions and seconds, a note for each failure, the survey's source and month, and credits for the sample pages. |

## Implementation notes

- Before writing patterns, confirm each extractor's `_VALID_URL` in yt-dlp 2026.11.23 and run `yt-dlp --simulate --print "%(extractor)s %(id)s"` on each sample page. Keep the Video Fetch pattern no wider than what yt-dlp accepts and what a user would paste from the address bar or share button.
- Short links (`pin.it`, `vk.cc`) are resolved by the page request. Check that `post_target` routes on the final URL and keeps the original's selection where the final URL drops it.
- Telegram's extractor reads the `t.me/<channel>/<id>?embed=1` page. Confirm that `site_video` passes a URL the extractor accepts, and that a post with several videos lists each one.
- Internet Archive items can hold several derivatives of the same film. Choose by yt-dlp's format ranking, not by file order, and check that the choice prompt doesn't list one film's derivatives as separate titles.
- Keep each run's evidence in the step file's status section when the step is done, as in earlier steps. Don't save page HTML. Video Fetch keeps pages in memory only.
