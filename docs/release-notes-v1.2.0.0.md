# Video Fetch 1.2.0.0: release notes

Release notes for the GitHub Release `v1.2.0.0`, the first update for both platforms, built from `f99cb6d6497c3be85997cbe95fae33062c608916`.

---

Video Fetch 1.2.0.0 is out for Mac and is on its way to Microsoft Store for Windows. It downloads from eleven more video sites, updates its downloader and browser components, and on Windows saves only the video.

## What changed on both platforms

- **Eleven more sites.** Paste a public video page from Pinterest, Telegram, Kick, Threads, VK Video, Snapchat, Internet Archive, OK.ru, RUTUBE, Bluesky or Niconico. When a post has several videos, Video Fetch asks which one to save. A Threads post opens in your installed Chrome first, which gets Threads' highest quality, then Edge. If neither opens, Video Fetch reads the page without a browser, and the video may be lower quality. Pages that need a sign-in, or that a site blocks in your region, save nothing and say why. See the [tested sites](https://github.com/andremunay/video-fetch/blob/v1.2.0.0/docs/site-compatibility.md).
- **Updated components.** yt-dlp 2026.12.12 with yt-dlp EJS 0.9.0, Playwright 1.66.0 with Node.js 26.15.0, and Python 3.14.11. FFmpeg 9.1 with dav1d 1.5.5, greenlet 3.5.6 and truststore 0.10.5 are unchanged, as is PyObjC 13.1 on the Mac.

## What changed on Windows (from 1.0.0.0)

The Windows update reaches Microsoft Store after Microsoft certifies it, and the Store then installs it for you. Your saved videos and folders stay where they are.

- **Only the video is saved.** Video Fetch reads the page in memory to find the video and its title. It no longer saves `page.dump`, `rendered.dump` or `rendered-retry.dump`, and the **View HTML** and **View Rendered HTML** buttons are gone.
- **Videos are named after their title.** A video is saved directly in **Downloads → Video Fetch**, for example `Big Buck Bunny.mp4`, instead of `video.mp4` in a dated folder. A new video never replaces an earlier one: a name already in use gets ` (2)`, ` (3)` and so on.
- **Nothing is left behind by a failed run.** While a run is in progress, the download is kept in a hidden `.video-fetch-` folder inside **Video Fetch**. Video Fetch deletes it when the run ends, fails or is cancelled.
- **Open folder selects the video** in File Explorer.
- **A new app icon.**
- **Earlier downloads stay.** The dated folders that 1.0.0.0 made, with their `video.mp4` and `page.dump`, stay in **Downloads → Video Fetch**. Video Fetch doesn't change or delete them. `page.dump` can hold details from the page you pasted; delete the folder when you no longer need it. See [Earlier versions](https://github.com/andremunay/video-fetch/blob/v1.2.0.0/docs/privacy.md#earlier-versions).
- The package no longer includes Tcl/Tk, which Video Fetch didn't use.

## What changed on the Mac (from 1.1.1.0)

Download the new disk image and replace the app in Applications. Your saved videos stay where they are.

- The new sites and components above. The Mac app still uses Google Chrome or Microsoft Edge, already installed, for pages that load their player with scripts.

## Download for Mac

- **Video-Fetch-1.2.0.0-macOS-arm64.dmg** (90,833,638 bytes), SHA-256 `81088c4277d99b7ab1dcad1e255d99dd45379f4386f607f4473868faaf23ea16`
- Requirements: a Mac with Apple silicon (M1 or later) and macOS 13.5 or later. Google Chrome or Microsoft Edge must be installed for pages that load their player with scripts.
- Signed with the Developer ID of Andremunay LLC (88K8R9BVAR) and notarized by Apple. The ticket is stapled to both the app and the disk image.

To update, quit Video Fetch, open the disk image and drag **Video Fetch** to **Applications**, replacing the old app. Open it from Applications. Videos are saved in **Downloads → Video Fetch**, as before.

To check the download in Terminal: `shasum -a 256 ~/Downloads/Video-Fetch-1.2.0.0-macOS-arm64.dmg`.

## Windows

The Windows update is delivered through Microsoft Store, not from this page. It becomes available after Microsoft certifies the Store submission, which happens after this release is published. Once the [Store listing](https://apps.microsoft.com/detail/9NG9TST18H9N) offers version 1.2.0.0, the Store installs it for you, or open Microsoft Store, choose **Library**, then **Get updates**. The Store package is `Andremunay.VideoFetch` version 1.2.0.0, x64.

## Build

- Windows: MSIX version 1.2.0.0, identity `Andremunay.VideoFetch`, publisher `CN=8869B3D9-6401-458D-9B43-7C1F94EC80FF`, x64. See [docs/windows-build.md](https://github.com/andremunay/video-fetch/blob/v1.2.0.0/docs/windows-build.md).
- Mac: version 1.2.0 (build 1.2.0.0), bundle identifier `com.andremunay.videofetch`, arm64 only. See [docs/macos-build.md](https://github.com/andremunay/video-fetch/blob/v1.2.0.0/docs/macos-build.md).

Both are built from this tag.

## Third-party notices and source

Each app's **Notices** button opens its license texts and notices. [docs/windows-dependencies.md](https://github.com/andremunay/video-fetch/blob/v1.2.0.0/docs/windows-dependencies.md) and [docs/macos-dependencies.md](https://github.com/andremunay/video-fetch/blob/v1.2.0.0/docs/macos-dependencies.md) list every component with its source and license. yt-dlp's Windows executable is under GPL-3.0-or-later, and FFmpeg and ffprobe are under LGPL-2.1-or-later.

- **Video-Fetch-1.2.0.0-x64-media-tools-sources.zip** (301,899,073 bytes), SHA-256 `e6833b992afdb065aa11f5757d7a4ec479c3b16c72699a1cb106b9622fbb31cb`: the FFmpeg 9.1, dav1d 1.5.5 and toolchain sources, the build script, configuration and build records for the Windows media tools. They are the same builds as in 1.0.0.0.
- **Video-Fetch-1.2.0.0-x64-yt-dlp-sources.zip** (224,903,758 bytes), SHA-256 `1ef65a76279877e9e1d32b9724b8819fa2ee400a102dbbccaa563403ab724d78`: the complete corresponding source for yt-dlp 2026.12.12 for Windows and the components it bundles.
- **Video-Fetch-1.2.0.0-arm64-media-tools-sources.zip** (14,014,729 bytes), SHA-256 `16b3712a12269d860ca661d1028b97343c9694db25ffe58971f2b75136b3be74`: the FFmpeg 9.1 and dav1d 1.5.5 sources, the build script, configuration and source list for the Mac media tools. They are the same builds as in 1.1.1.0.

These notes, and the commit that records the final hashes in [Step 14](https://github.com/andremunay/video-fetch/blob/main/docs/plan/step-14.md), are the authoritative record of the archive hashes. If a download does not work, ask for the source in [GitHub Issues](https://github.com/andremunay/video-fetch/issues). It stays available for as long as this version is distributed and for at least three years after that.

## Report a problem

After a run, choose **Copy support summary** and paste it into a new [GitHub issue](https://github.com/andremunay/video-fetch/issues). The summary lists the app version, Windows build or macOS version, the outcome, the failed stage, the error code, the input type and the site's host name. It leaves out the full link, cookies, file paths and page contents. Don't post private links.
