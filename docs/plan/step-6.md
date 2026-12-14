# Step 6 — Prepare the open-source release and reserve the Store identity

[Plan index](../../PLAN.md)

**Depends on** Steps 1 through 5. **Outcome** A contributor can run the project from a clean checkout, and the package maintainer has a verified Store identity and a redistributable set of dependencies.

**Scope** Have the owner choose a license for the project code. Add the license and a README with the app’s purpose, a screenshot, source setup, test command and support route. Review tracked files and history for material that should stay private before publication. Inventory the exact binaries, versions, origins, licenses, notices and corresponding source required for redistribution. Check the chosen Windows yt-dlp and FFmpeg builds specifically. Credit the public sample wherever it appears. [yt-dlp release licensing](https://github.com/yt-dlp/yt-dlp#licensing) · [FFmpeg licensing](https://ffmpeg.org/legal.html) · [Sample attribution](../product.md#public-sample)

The publisher completes free Microsoft Store developer registration using the account type that matches the publishing identity, then reserves the app name in Partner Center. Record the assigned package name, publisher and product ID for packaging and website links. Keep account credentials and identity documents private. [Microsoft registration](https://learn.microsoft.com/en-us/windows/apps/publish/partner-center/open-a-developer-account) · [Name reservation and Store signing](https://learn.microsoft.com/en-us/windows/apps/package-and-deploy/publish-first-app)

**Verify** Follow the README from a fresh checkout and record the revision, fixture input and observed result. Match every planned redistribution to its upstream release and obligations. Confirm the reserved identity in Partner Center before using it in the manifest.

**Windows verification, December 5, 2026**

The owner selected MIT for the original project code. The [contributor README](../../README.md) gives setup, fixture verification, the screenshot and the GitHub Issues support route. The owner confirmed these values on the reserved app's Partner Center Product identity page. The Store product ID matched the product URL.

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

The [Windows x64 inventory](../windows-dependencies.md) records the source and output hashes for the 27.9 MB FFmpeg 9.1/ffprobe pair. Three clean builds reproduced identical executables, including a build from an empty download cache. Windows worker runs verified Play-triggered HLS and separate audio/video merging. The same executables decoded the saved public sample with both streams. The [notice bundle](../windows-notices.zip) contains 2,021 entries and 1,390 distinct verified texts, including the HACL* notices for both the application and yt-dlp Python runtimes. The package uses the Playwright wheel's Node.js runtime for yt-dlp and installed Edge or Chrome for generic discovery. Step 7 verifies these inputs in the installed MSIX.

Publication review covered the starting revision's 34 tracked paths and all 186 distinct blobs, 41 commits and 76 trees reachable from local refs at that point. Gitleaks 8.30.1 reported no leaks in its all-ref Git log, working tree or extracted notice bundle. A separate review checked historical path names, URLs with credentials, local profile paths, private-key indicators, commit identities and stored binary or dump files. The matches reviewed were local fixture values, public URLs and earlier machine-specific Downloads paths without an account name. The screenshot obscures local path prefixes and contains only PNG image chunks.
