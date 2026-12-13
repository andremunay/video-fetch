# Video Fetch 1.1.1.0: draft release notes

Draft for the GitHub Release `v1.1.1.0`. The sizes and SHA-256 values below are placeholders until the signed build exists. Fill them in from the signed build of the commit the `v1.1.1.0` tag will name.

---

Video Fetch 1.1.1.0 for Mac saves only the video. It no longer writes the page's HTML to your Mac, and it no longer makes a folder for each run.

## What changed

- **Only the video is saved.** Video Fetch reads the page in memory to find the video and its title. It no longer saves `page.dump`, `rendered.dump` or `rendered-retry.dump`, and the **View HTML** and **View Rendered HTML** buttons and menu items are gone.
- **Videos are named after their title.** A video is saved directly in **Downloads → Video Fetch**, for example `Big Buck Bunny.mp4`, instead of `video.mp4` in a dated folder. The name comes from the site's title for the video, the title you chose, the page title or the file's own name, in that order, and otherwise from the date and time. A new video never replaces an earlier one: a name already in use gets ` (2)`, ` (3)` and so on.
- **Nothing is left behind by a failed run.** While a run is in progress, the download is kept in a hidden `.video-fetch-` folder inside **Video Fetch**. Video Fetch deletes it when the run ends, fails or is cancelled, or when you close the window. A hidden folder more than a day old, for example after a power cut, is deleted when the next run starts, unless its run is still going. Video Fetch never deletes a folder it didn't make.
- **Open folder shows the video in Finder.** After a successful run, the window shows where the video was saved, and **Open folder** selects it in Finder.

Videos and folders saved by Video Fetch 1.1.0.0 stay where they are.

## Download for Mac

- **Video-Fetch-1.1.1.0-macOS-arm64.dmg** (SIZE bytes), SHA-256 `SHA256_OF_DMG`
- Requirements: a Mac with Apple silicon (M1 or later) and macOS 13.5 or later. Google Chrome or Microsoft Edge must be installed for pages that load their player with scripts.
- Signed with the Developer ID of Andremunay LLC (88K8R9BVAR) and notarized by Apple. The ticket is stapled to both the app and the disk image.

To install, open the disk image and drag **Video Fetch** to **Applications**, replacing 1.1.0.0 if you have it. Open it from Applications. macOS asks once whether you want to open an app downloaded from the internet; choose **Open**. On the first download, macOS asks whether Video Fetch may access files in your Downloads folder; choose **Allow**. Videos are saved in **Downloads → Video Fetch**.

To check the download in Terminal: `shasum -a 256 ~/Downloads/Video-Fetch-1.1.1.0-macOS-arm64.dmg`.

## Windows

The Windows app stays at 1.0.0.0 in Microsoft Store and keeps its earlier behavior. Running Video Fetch from this repository on Windows follows the new behavior: only the video is saved, named after its title, and **Open folder** selects it in File Explorer.

## Build

Version 1.1.1 (build 1.1.1.0), bundle identifier `com.andremunay.videofetch`, arm64 only, built from this tag. See [docs/macos-build.md](https://github.com/andremunay/video-fetch/blob/v1.1.1.0/docs/macos-build.md) for the pinned build, signing, notarization and the one hardened-runtime entitlement.

## Third-party notices and source

The app's **Notices** button opens its license texts and notices. [docs/macos-dependencies.md](https://github.com/andremunay/video-fetch/blob/v1.1.1.0/docs/macos-dependencies.md) lists every component with its source and license. FFmpeg and ffprobe are under LGPL-2.1-or-later.

- **Video-Fetch-1.1.1.0-arm64-media-tools-sources.zip** (SIZE bytes), SHA-256 `SHA256_OF_SOURCES_ZIP`: the FFmpeg 9.1 and dav1d 1.5.5 sources, the build script, configuration and source list used for the Mac media tools. The media tools are the same builds as in 1.1.0.0.

If a download does not work, ask for the source in [GitHub Issues](https://github.com/andremunay/video-fetch/issues). It stays available for as long as this version is distributed and for at least three years after that.
