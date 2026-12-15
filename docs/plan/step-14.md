# Step 14 — Verify the first update and ongoing support

[Plan index](../../PLAN.md)

**Depends on** Steps 12 and 15. Step 15 adds the sites this release ships. Step 13 (blocked) is no longer a prerequisite (owner, December 15, 2026). **Outcome** Existing Windows and Mac users can receive a tested fix and keep their saved videos.

**Status, December 15, 2026: implemented; pending owner checks.** Version 1.2.0.0 is built and checked on both platforms from branch `claude/step-14-first-update`. The pins are refreshed, the versions raised, and the docs, notices and source archives updated. The signed and notarized Mac build, the tag, the Store update, the Mac update from andremunay.com, the uninstall checks and publishing are the owner's. See [Status and evidence](#status-and-evidence).

## What happens now

Microsoft Store offers Video Fetch 1.0.0.0 for Windows (`Andremunay.VideoFetch`). The andremunay.com page and the GitHub Release `v1.1.1.0` offer Video Fetch 1.1.1.0 for Mac (`com.andremunay.videofetch`).

- **Windows 1.0.0.0** saves each run in a dated folder under **Downloads → Video Fetch**, with `video.mp4` and the page's original HTML in `page.dump`. It doesn't have the Step 12 change that saves only the video, named after its title, or the eleven sites from Step 15.
- **Mac 1.1.1.0** saves only the video, but doesn't have the Step 15 sites.
- **Pinned components.** Both builds pin Playwright 1.65.2 (Node.js 26.13.1) and yt-dlp 2026.11.23. Windows pins CPython 3.14.6 with Tcl/Tk. The Mac pins python-build-standalone 20260804 (CPython 3.14.6) and yt-dlp EJS 0.8.0.
- **No refresh procedure.** Nothing describes how to refresh these pins, update the notices and source archives, and recheck both platforms. There are no user instructions for getting updates.

## What should change, and why

Ship one maintenance release, 1.2.0.0, to both platforms, and write down how to do it again. A tested update path lets existing users get site fixes, which mostly come from yt-dlp, without losing what they saved.

- **Refresh every pinned component** to its latest stable release, and write the procedure for both platforms. Sites change often, and yt-dlp follows them.
- **Raise the versions under the same identities.** Windows: MSIX `Version` 1.0.0.0 → 1.2.0.0 with the same `Name` and `Publisher`, so Microsoft Store offers it as an update. Mac: `CFBundleShortVersionString` 1.2.0 and `CFBundleVersion` 1.2.0.0 with the same bundle identifier, so the new app replaces the old one in Applications. Sign, notarize and staple the new `.dmg`, and replace the download on andremunay.com and the GitHub Release. One tag, `v1.2.0.0`, marks the source of both builds.
- **Update notices and source.** Every changed component needs its notices in the package and its source in the release archives. Rerun the short fixtures and the licensed sample on each platform.
- **Tell users.** Give plain-language instructions for getting updates (Microsoft Store on Windows, the andremunay.com page on a Mac) and for reporting a problem with **Copy support summary**. Give the Store and the GitHub Release their release notes.

## Scope and dependencies

- **Prerequisites.** Steps 12 and 15 are merged.
- **Owner decisions, December 15, 2026.**
  1. Step 13 (blocked) is no longer a prerequisite. The Mac app keeps requiring installed Chrome or Edge.
  2. Step 15's pending owner checks are folded into this release's checks. They run on the 1.2.0.0 candidates and are recorded here and in [Step 15](step-15.md).
  3. The version is 1.2.0.0 for both, with one tag `v1.2.0.0`. Windows goes from 1.0.0.0 to 1.2.0.0, the Mac from 1.1.1.0 to 1.2.0 (1.2.0.0).
  4. Refresh all pinned components to their latest stable release. Take each SHA-256 from upstream and check it by downloading. Keep a component that has no newer stable release, or whose refresh fails and can't be fixed in this step, and record why. Keep the Playwright version the same on both platforms. A new FFmpeg or dav1d would need rebuilding on both platforms with the LGPL configure flags kept.
- **This PR owns** the pins, versions and release pin folders under `packaging/`; the Windows notice bundle; the dependency inventories, build guides, Store packet, license terms, privacy statement, site compatibility document, README and release notes; and the test changes for the new version.
- **The owner owns** the signed and notarized Mac build, the tag and GitHub Release, the Store submission, the andremunay.com download, and checks A7 to A10, which need the published builds, Partner Center or the owner's Developer ID.
- **Step 13** (blocked) owns a built-in Chromium on the Mac. **Step 15** owns the site routes and the Threads reader, which this release ships unchanged.

## Acceptance criteria and verification

| # | Observable outcome | How to verify |
| --- | --- | --- |
| A1 | The suites pass with the refreshed components. | Windows: `py -3 -m unittest discover -s tests` with Python 3.14.11, Playwright 1.66.0 and yt-dlp 2026.12.12; only the two known `test_ctrl_c_*` console errors are allowed. Mac: the source suite over SSH with the same versions, libx264 fixture encodes replayed. Run the targeted build and window tests first. |
| A2 | The Windows build makes a 1.2.0.0 MSIX under the same identity. | `scripts/build-windows-msix.ps1 -DevelopmentSign` from a clean checkout. The manifest in both MSIX files has `Name="Andremunay.VideoFetch"`, `Publisher="CN=8869B3D9-6401-458D-9B43-7C1F94EC80FF"` and `Version="1.2.0.0"`. Record each file's size and SHA-256. |
| A3 | The Windows package downloads the fixtures and the licensed sample. | Install the development MSIX and run `/direct.mp4`, the Play-triggered `/watch`, `/choice` and the Mux **Big Buck Bunny - adaptive qualities** sample; ffprobe each output. If installing needs a trusted certificate or administrator rights, stop and report it, and run the staged layout instead, labelled as such. |
| A4 | The Mac build makes a 1.2.0.0 app that downloads the fixtures and the sample. | Ad hoc build from a clean checkout over SSH: every input verified, every Mach-O file arm64, version 1.2.0 (1.2.0.0) and `com.andremunay.videofetch`. Run `tests/mac_package_check.py` and `tests/mac_window_check.py` on the fixtures and the sample. |
| A5 | Step 15's sites still work with yt-dlp 2026.12.12. | Run the Step 15 site samples through the CLI on Windows and the Mac and compare formats, dimensions and seconds with [site compatibility](../site-compatibility.md#eleven-more-sites-step-15). Decode each file. Run Step 15's pending checks that don't need the owner, such as the Windows progress-window runs. Record what still needs the owner. |
| A6 | The source archives hold the matching source. | `scripts/stage-windows-sources.py` then `--verify-only`, and `scripts/stage-macos-sources.sh`, into folders outside the repository. Record each archive's size and SHA-256. |
| A7 | The signed Mac build is notarized and stapled. | Owner: in Terminal on the Mac, build from the tagged commit with the Developer ID and notary profile, then [check the signed build](../macos-build.md#check-a-signed-build). |
| A8 | A Windows user on 1.0.0.0 gets 1.2.0.0 from the Store and keeps their files, including `page.dump`. | Owner, after certification. See [Owner checks](#owner-checks-a7-to-a10). |
| A9 | A Mac user on 1.1.1.0 updates from andremunay.com and keeps their files. | Owner, after publishing. See [Owner checks](#owner-checks-a7-to-a10). |
| A10 | Uninstalling keeps the saved files. | Owner, on both platforms. See [Owner checks](#owner-checks-a7-to-a10). |

### Owner checks A7 to A10

Record each result against the `v1.2.0.0` tag, with the date, the machine and what you saw.

- **A7, signed Mac build.** Tag the release commit `v1.2.0.0`. In Terminal on the Mac (not over SSH), from a clean checkout of the tag, run the build in [Build a version](../macos-build.md#build-a-version) with `--identity` and `--notary-profile`. Expect notarization status **Accepted** with no issues in the log. Then run [Check a signed build](../macos-build.md#check-a-signed-build). Expect `codesign --verify` to print **valid on disk** and **satisfies its Designated Requirement**, both `spctl` commands to print `source=Notarized Developer ID`, `stapler validate` to succeed for the app and the disk image, and every Mach-O file to be `arm64`. Record the disk image's size and SHA-256 in the release notes and below.
- **A8, Windows update through the Store.** Start on a PC with Video Fetch 1.0.0.0 installed from the Store and at least one completed 1.0.0.0 run in **Downloads → Video Fetch**: a dated folder with `video.mp4` and `page.dump`. Record the installed version (the window shows `Video Fetch 1.0.0.0` beside **Activity**). After the 1.2.0.0 submission is certified and published, open Microsoft Store, choose **Library**, then **Get updates**. Expect Video Fetch to update in place. Record the new version (`Video Fetch 1.2.0.0` beside **Activity**). Then:
  1. Open the earlier `video.mp4`. Expect it to play.
  2. Open the earlier `page.dump` in a text editor or browser. Expect it to be unchanged and to open.
  3. Download the Mux sample. Expect `Big Buck Bunny - adaptive qualities.mp4` directly in **Downloads → Video Fetch**, 1920×1080, and no new `page.dump` or dated folder.
  4. Run one Step 15 sample, such as Telegram, and choose **Open video**. Expect it to play.
- **A9, Mac update from andremunay.com.** Start on the Mac with Video Fetch 1.1.1.0 in Applications and at least one video it saved. Record the version from Finder's **Get Info** on the app (1.1.1). Download `Video-Fetch-1.2.0.0-macOS-arm64.dmg` from the andremunay.com page in Safari, compare its SHA-256 with the release notes, open it and drag **Video Fetch** to **Applications**, choosing **Replace**. Open it. Expect at most the standard first-open confirmation. Record the new version (1.2.0). Then open the earlier video, download the Mux sample, and run the Threads sample and play it with **Open video** (VP9; see Step 15 A6).
- **A10, uninstall keeps files.** On Windows, uninstall Video Fetch from **Settings → Apps → Installed apps**. Expect it gone from Start and from the list, and every file in **Downloads → Video Fetch**, including 1.0.0.0's run folders and `page.dump`, still there and opening. On the Mac, quit Video Fetch and drag it from **Applications** to the Trash. Expect the saved videos in **Downloads → Video Fetch** to still open.

## Implementation notes

- Take releases and hashes from upstream: python.org and its release SPDX files, python-build-standalone's `SHA256SUMS`, PyPI's file digests, yt-dlp's `SHA2-256SUMS` and release tags, and Node's `SHASUMS256.txt`. Download each file and compare.
- Playwright's wheel carries Node. Check which upstream Node file it matches on each platform. On Windows it is `node.exe` inside the release zip, not the separate `win-x64/node.exe` download.
- yt-dlp's Windows executable bundles its own CPython and libraries. Compare its `python314.dll` and extension modules with the PSF embeddable release, compare its Microsoft runtime with `yt-dlp-microsoft-runtime.tsv`, and read the release's Windows x64 build log for the exact dependency versions. Those versions set the source distributions in `yt-dlp.tsv`.
- When regenerating `docs/windows-notices.zip`, keep each row's revision, path and origin. A notice excerpt that starts at line 1 is the file's leading comment, so check that the new file's comment still ends where the range ends. Check new files in an updated dependency for new copyright holders.
- Build and stage into folders outside the repository. Don't commit build outputs, downloaded inputs or saved videos.

## Status and evidence

All runs on December 15, 2026. The pins, versions and inventories are commit `f5e654b`; the release notes, Store packet, privacy statement, README and these records came after it and change no code. Windows: Windows 11 Home 10.0.26200, not an administrator, Chrome 159.0.8154.59, Edge 159.0.4402.55. Mac: the MacBook (macOS 27.2.1, Xcode 27.2) over SSH from the Windows PC, Chrome 157.0.8103.78. Builds, staged archives and downloads are in scratch folders outside the repository.

### Components

Each new SHA-256 was taken from upstream and matched the downloaded file.

| Component | 1.0.0.0 / 1.1.1.0 | 1.2.0.0 | Evidence |
| --- | --- | --- | --- |
| CPython for Windows | 3.14.6 (with Tcl/Tk 8.6.15) | 3.14.11 (core, exe and lib MSIs; Tcl/Tk dropped) | python.org hashes for the installer, embeddable zip and source; PSF Authenticode signatures valid on the installer and each MSI; the MSIs match the installer's embedded payloads |
| python-build-standalone for the Mac | 20260804 (CPython 3.14.6) | 20261211 (CPython 3.14.11, OpenSSL 3.5.10, SQLite 3.55.0, zstd 1.6.0) | The release's `SHA256SUMS` |
| Playwright, both platforms | 1.65.2 (Node 26.13.1) | 1.66.0 (Node 26.15.0) | PyPI digests. Windows `node.exe` matches `node-v26.15.0-win-x64.zip`; the Mac `node` matches `node-v26.15.0-darwin-arm64.tar.gz`, declares macOS 13.5 and is signed by team HX7739G8FX |
| yt-dlp | 2026.11.23 | 2026.12.12 (Windows exe bundles CPython 3.14.11, OpenSSL 3.5.10) | `SHA2-256SUMS`; PyPI digest for the Mac wheel; release build job 49043063170 |
| yt-dlp EJS (Mac wheel; inside the Windows exe) | 0.8.0 | 0.9.0 | PyPI digest |
| greenlet, truststore, PyObjC | 3.5.6, 0.10.5, 13.1 | Kept: still the latest stable releases | PyPI |
| FFmpeg, dav1d | 9.1, 1.5.5 | Kept: still the latest releases, so the media tools are not rebuilt and keep their hashes | ffmpeg.org, VideoLAN |
| Mac media build tools (meson, ninja, pkgconf and the build's Python in `build-macos-ffmpeg.sh`) | — | Kept: they don't ship, and changing them would change the build that produced the recorded media hashes | — |

Inside `yt-dlp.exe` 2026.12.12, `python314.dll` (`b197419f…28b4`) and the 19 extension modules match the PSF 3.14.11 embeddable release byte for byte. The Microsoft runtime files match the unchanged `yt-dlp-microsoft-runtime.tsv`, its `THIRD_PARTY_LICENSES.txt` is unchanged, and the curl-impersonate DLL is still 2.3.1. The notice bundle was regenerated: 1,675 manifest entries, 40 components, 1,046 texts, 1,078,901 bytes, SHA-256 `1a81d4fe4965bd97e214e50b8b27824871e4f652dfd9dee7368870ef12df067b`.

### Acceptance criteria

| # | Result | Evidence |
| --- | --- | --- |
| A1 | Passed | Windows, Python 3.14.11 venv with Playwright 1.66.0 and the pinned `yt-dlp.exe` 2026.12.12 first on PATH. Targeted first: `tests.test_windows_build` and `tests.test_progress_window` gave only the two known `test_ctrl_c_*` errors once the inventory links named 1.2.0.0, and `tests.test_windows_build` with `tests.test_mac_support` gave 31 tests, OK. Full `python -m unittest discover -s tests` on the final tree: 329 tests in 1,092 s, 2 errors, 9 skipped; the errors were only `test_ctrl_c_cancels_browser_scan_and_joins_discovery_thread` and `test_ctrl_c_with_temporarily_blocked_cli_output`. With the input cache set, `test_pinned_yt_dlp_matches_the_inventory_when_cached` ran and passed against the pinned 2026.12.12 executable. Mac, clean checkout of `f5e654b`, Python 3.14.11 (python-build-standalone 20261211) venv with Playwright 1.66.0, yt-dlp 2026.12.12, EJS 0.9.0 and PyObjC 13.1, the Mac media tools on PATH and libx264 fixture encodes replayed (`replay_tests.py`): 322 tests in 621 s, **OK**, 41 skipped (Windows-only tests and libx264 encodes that weren't recorded, including `test_threads_post.ThreadsRunTests`). |
| A2 | Passed | From a clean clone of `f5e654b`: `build-windows-msix.ps1 -MediaDirectory <Step 10 media bin> -OutputDirectory <new folder> -InputCache <cache> -DevelopmentSign`, 64 s, exit 0. `Andremunay.VideoFetch_1.2.0.0_x64.msix` 92,263,110 bytes, SHA-256 `a5ea51f0d484baa5936403a01cce8bae9bd137d0857b166802542f1d8d191a96`. `Andremunay.VideoFetch_1.2.0.0_x64-dev.msix` 92,212,697 bytes, SHA-256 `0fc73ae82ff3aa6c9afd123e5bccd3dde8f42ad3797ac39ac05148cf2d4a294c`. Both manifests: `Name="Andremunay.VideoFetch" Publisher="CN=8869B3D9-6401-458D-9B43-7C1F94EC80FF" Version="1.2.0.0" ProcessorArchitecture="x64"`. The unsigned package has 1,998 members and no Tcl/Tk files. These are candidates: the Store package must be rebuilt from the tagged commit. |
| A3 | Install blocked; staged layout passed | `Add-AppxPackage` of the development MSIX failed with `0x800B0109` (the root certificate is not trusted). Trusting the new build certificate needs an administrator, and this account isn't one, so the install was not done and no security setting was changed. The development-signed 1.0.0.0 stays installed. Instead, labelled as a layout run: the staged layout's own `runtime\python.exe` started the packaged worker (`run_session.RunWorker`, as the window does), with the layout's `yt-dlp.exe` and media tools, against fixtures on `127.0.0.1`. `/direct.mp4` saved `direct.mp4`, 256×144 H.264 + AAC, 2.000 s. Step 5 `/watch` opened Edge, clicked Play and saved `Feature with a pre-roll (2).mp4` (format `450`, 384×216, 2.187683 s, SHA-256 `3bf66297…6434`, the Step 7 hash). `/choice` saved `Selected feature.mp4` (format `140`, 128×72). Step 3 `/separate` merged `520+sound-English`, 320×180. `/no-media` ended `no-media` and saved nothing. The Mux **Big Buck Bunny - adaptive qualities** saved `Big Buck Bunny - adaptive qualities.mp4`: format `1080`, 1920×1080 H.264, stereo AAC, 634.589889 s, 488,204,087 bytes, SHA-256 `09bb36dd…ff1f`, in 2 min 47 s. Each file passed ffprobe and a full decode with the layout's `ffmpeg.exe`, and no `.video-fetch-` folder was left. |
| A4 | Passed | On the Mac, a clean clone of `f5e654b`: `bash scripts/build-macos-app.sh --media-directory ~/vf-build/ffmpeg-a/bin --output <new folder> --input-cache ~/vf-build/cache` (ad hoc), exit 0. All 11 inputs printed `OK`; `81 Mach-O files, all arm64; highest declared minimum macOS 13.5`; `com.andremunay.videofetch`, version 1.2.0 (1.2.0.0); `codesign --verify --deep --strict` valid. App 254,076 KiB; zip 81,092,728 bytes (`0db59f7e…c1fa`); dmg 90,353,772 bytes (`d2ce5dd1…b786`). `tests/mac_package_check.py` on a `ditto` copy with `HOME` redirected, fixtures on loopback: `/direct.mp4`, Step 5 `/watch` (Chrome opened), `/choice` (second title) and `/separate` saved the same formats, sizes and hashes as on Windows; `/no-media` ended `no-media`; the Mux sample saved format `1080`, 1920×1080, 634.589889 s, 488,204,087 bytes, the same SHA-256 as on Windows. All decoded with the bundled `ffmpeg`. Cancel during a transfer and after the browser opened stopped 5 and 8 processes in about 1.1 s with none left. `tests/mac_window_check.py` with the app's Python: `/direct.mp4`, `/watch` and `/choice` completed, each adding exactly its video; `/no-media` failed and added nothing; no failures; the support summary read `App version: 1.2.0.0` and `macOS: 27.2.1`. |
| A5 | Passed, except Internet Archive on Windows | The eleven Step 15 samples through the source CLI on Windows and the Mac gave the format IDs, dimensions and seconds in the [compatibility table](../site-compatibility.md#recheck-for-1200-step-14), and all decoded. On Windows the Internet Archive item failed with the known **certificate has expired**; it saved on the Mac. Step 15's Windows progress-window runs and Mac window checks are recorded in [Step 15](step-15.md#step-14-results-on-the-1200-candidates). Still needing the owner: **Open video** playback, the Mac A9 run with Chrome moved aside, a live multi-video VK wall post and the survey's source and month. |
| A6 | Passed | Windows, in WSL Ubuntu 26.04 from a clone of `f5e654b`, with the retained Step 10 media build directory: `stage-windows-sources.py --ffmpeg-build … --cache … --output …` then `--verify-only`, both exit 0. `Video-Fetch-1.2.0.0-x64-media-tools-sources.zip`: 6 pinned inputs verified, 842 build records, 301,899,073 bytes, SHA-256 `a8f15f77bd20b9f50bf42ea933d70655b6520310d917831fbca531a81a3fdbf6`. `Video-Fetch-1.2.0.0-x64-yt-dlp-sources.zip`: 41 pinned inputs verified, 224,903,758 bytes, SHA-256 `b6f9172ffe65fa05d12b7b13fa77ab93ffde8acee22fe86fab1cf8982d1d49b8`. Mac: `MAC_FFMPEG_CACHE=~/vf-build/cache bash scripts/stage-macos-sources.sh ~/vf-build/ffmpeg-a <new folder>`, exit 0: `Video-Fetch-1.2.0.0-arm64-media-tools-sources.zip`, 14,014,737 bytes, SHA-256 `c4a9c53f76595939a9d9ef079da50fb51e9c4a757addaeddbe0ffc0fc5d59dbf`, with the 1.2.0.0 `SOURCE.txt` and `media-tools.tsv`. ZIP timestamps change these hashes; the release must carry archives staged from the tagged commit. |
| A7 | Pending (owner) | Needs the Developer ID in an unlocked keychain, so it can't run over SSH. |
| A8 | Pending (owner) | Needs the certified Store update. |
| A9 | Pending (owner) | Needs the published disk image on andremunay.com. |
| A10 | Pending (owner) | After A8 and A9. |

### Deviations and findings

- **Tcl/Tk is no longer in the Windows package.** Python 3.14.11 moved to Tcl/Tk 9.0.5, which changes its layout and notices. Video Fetch never imports `tkinter`, and a test checks that the window doesn't, so the build stops downloading `tcltk.msi`. The notice bundle loses the Tcl, Tk and Tcl zlib entries.
- **The A3 install was blocked** by certificate trust, as described above. The owner or an administrator can import the build's `-dev.cer` into **Local Machine → Trusted People** on a test PC, or rely on the Store-signed package in A8.
- **The Mac zstd license.** python-build-standalone 20261211 now ships `LICENSE.zstd.txt`, with the same text as `packaging/macos/notices/LICENSE.zstd.txt`. The build still writes the repository copy, which gives identical bytes.
- **Run evidence lives outside the repository.** The test videos from A3 stayed in this PC's **Downloads → Video Fetch**, next to the Step 15 files already there.
