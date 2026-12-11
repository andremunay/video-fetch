# Video Fetch 1.1.0.0: draft release notes

Draft for the GitHub Release `v1.1.0.0`. The sizes and SHA-256 values below come from the signed build of `2be4d4e`. The `v1.1.0.0` tag must name that commit.

---

Video Fetch 1.1.0.0 brings the app to Macs with Apple silicon. It does what the Windows app does: paste a link to a video page or video file, choose a title when the page offers several, and save the best available playable video with the page's original HTML.

## Download for Mac

- **Video-Fetch-1.1.0.0-macOS-arm64.dmg** (92,589,105 bytes), SHA-256 `d1fa9021cbf51b69348a1b9856df6cc7a0573e089e2c61659700a33eb8edf6df`
- Requirements: a Mac with Apple silicon (M1 or later) and macOS 13.5 or later. Tested on macOS 27.2.1. Google Chrome or Microsoft Edge must be installed for pages that load their player with scripts.
- Signed with the Developer ID of Andremunay LLC (88K8R9BVAR) and notarized by Apple. The ticket is stapled to both the app and the disk image.

To install, open the disk image and drag **Video Fetch** to **Applications**. Open it from Applications. macOS asks once whether you want to open an app downloaded from the internet; choose **Open**. On the first download, macOS asks whether Video Fetch may access files in your Downloads folder; choose **Allow**. Each run is saved under **Downloads → Video Fetch**.

To check the download in Terminal: `shasum -a 256 ~/Downloads/Video-Fetch-1.1.0.0-macOS-arm64.dmg`.

## Windows

The Windows app stays at 1.0.0.0 in Microsoft Store. This release changes no Windows behavior; its code now shares the run logic with the Mac window.

## Build

Version 1.1.0 (build 1.1.0.0), bundle identifier `com.andremunay.videofetch`, arm64 only, built from this tag. See [docs/macos-build.md](https://github.com/andremunay/video-fetch/blob/v1.1.0.0/docs/macos-build.md) for the pinned build, signing, notarization and the one hardened-runtime entitlement.

## Third-party notices and source

The app's **Notices** button opens its license texts and notices. [docs/macos-dependencies.md](https://github.com/andremunay/video-fetch/blob/v1.1.0.0/docs/macos-dependencies.md) lists every component with its source and license. FFmpeg and ffprobe are under LGPL-2.1-or-later.

- **Video-Fetch-1.1.0.0-arm64-media-tools-sources.zip** (14,013,716 bytes), SHA-256 `ccf9abb2a6c7eaf7ae37de515296d7536e01d97bb9def83081927811cacec7bc`: the FFmpeg 9.1 and dav1d 1.5.5 sources, the build script, configuration and source list used for the Mac media tools.

If a download does not work, ask for the source in [GitHub Issues](https://github.com/andremunay/video-fetch/issues). It stays available for as long as this version is distributed and for at least three years after that.
