# Build Video Fetch for macOS (Apple silicon)

The app runs on Apple silicon Macs with macOS 13.5 or later. That minimum comes from the Node.js inside Playwright, the newest of the app's components; Python and the media tools declare older or equal minimums. Only macOS 27.2.1 on an A18 Pro MacBook has been tested. The app is not built for Intel Macs.

| Bundle property | Value |
| --- | --- |
| Bundle identifier | `com.andremunay.videofetch` |
| Version (`CFBundleShortVersionString`, `CFBundleVersion`) | 1.2.0, 1.2.0.0 |
| Minimum macOS (`LSMinimumSystemVersion`) | 13.5 |
| Architecture | arm64 only. The build thins universal2 wheels and stops if any Mach-O file holds another architecture. |
| Signing | Developer ID Application: Andremunay LLC (88K8R9BVAR), hardened runtime, secure timestamp |

Opening **Video Fetch** shows the same window as on Windows, built with AppKit through PyObjC. Each run saves to `~/Downloads/Video Fetch` and uses `$TMPDIR` for the worker, browser profile and downloader metadata. The first run asks for access to Downloads; the app's reason is in `NSDownloadsFolderUsageDescription`. Generic discovery uses installed Google Chrome first, then Microsoft Edge. Choose **Notices** to open the component notices, project license and source directions ([inventory](macos-dependencies.md)).

## How the app is laid out

| Path in `Video Fetch.app/Contents` | Contents |
| --- | --- |
| `MacOS/Video Fetch` | A small C launcher (`packaging/macos/launcher.c`) that embeds the bundled Python and runs `Resources/app/mac_window.py`. Because the app's own executable runs the window, macOS shows Video Fetch's name and icon and asks for Downloads access on its behalf. |
| `Resources/python` | CPython 3.14.11 from python-build-standalone with the Python packages in `lib/python3.14/site-packages`. |
| `Resources/app` | Video Fetch's Python code, the same files as the Windows package except the Windows-only window, plus `yt_dlp_main.py`. |
| `Resources/bin` | `ffmpeg`, `ffprobe` and a `yt-dlp` shell script that runs yt-dlp with the bundled Python. |
| `Resources/Notices` | License texts, notices and source directions. |

The window starts the worker as `python3.14 -E -s run_session.py --worker` in a new session. Cancel and closing the window stop the worker's process group, every process it started, and every session one of those started, which is how Playwright starts the browser. No yt-dlp, FFmpeg, Node or browser process outlives the run.

## Build a version

Use an Apple silicon Mac with Xcode (the command line tools are enough), Git and network access to the pinned URLs. Build FFmpeg and ffprobe first:

```sh
bash scripts/build-macos-ffmpeg.sh ~/build/ffmpeg-9.1
```

Then, from a clean checkout, in Terminal on the Mac whose login keychain holds the Developer ID certificate and the `video-fetch-notary` notarytool profile:

```sh
bash scripts/build-macos-app.sh --media-directory ~/build/ffmpeg-9.1/bin --output ~/build/video-fetch-1.2.0.0 \
    --input-cache ~/build/inputs \
    --identity "Developer ID Application: Andremunay LLC (88K8R9BVAR)" --notary-profile video-fetch-notary
```

The script verifies every input in `packaging/macos/inputs.tsv` by SHA-256, then stages the app with the pinned Python itself. It checks the media tools against the hashes from `build-macos-ffmpeg.sh` and Node against its upstream hash. It thins every Mach-O file to arm64 and stops unless all are arm64 and none needs a newer macOS than 13.5. It signs every Mach-O file from the inside out, then the bundle, each with `--options runtime` and `--timestamp`. It zips the app with `ditto`, submits it with `xcrun notarytool submit --keychain-profile video-fetch-notary --wait`, saves the notarization log and stops if the status is not Accepted or the log lists issues. It staples the ticket to the app, builds `Video-Fetch-1.2.0.0-macOS-arm64.dmg` with the app and an Applications link, signs, notarizes and staples the disk image the same way, and prints the sizes and SHA-256 of the zip and the disk image. `SHA256SUMS.txt` keeps those hashes.

To notarize, set up the profile once in Terminal (the password is an app-specific password for the Apple ID):

```sh
xcrun notarytool store-credentials video-fetch-notary --apple-id APPLE_ID --team-id 88K8R9BVAR
```

`codesign` and `notarytool` need the login keychain unlocked. Over SSH it stays locked, and `codesign` fails with `errSecInternalComponent`, so run the signed build in Terminal on the Mac. Build the release from the commit that is tagged `v1.2.0.0`.

Without `--identity` the script signs ad hoc for local testing. An ad hoc signature has no Team ID, and the hardened runtime then refuses the bundle's own ad hoc signed libraries. Ad hoc builds therefore add `com.apple.security.cs.disable-library-validation` to the Python executable and the launcher only (`packaging/macos/adhoc-library-validation.entitlements`). Developer ID builds never use it.

### Check a signed build

Record the results of these checks against the SHA of the commit that is tagged, which is the commit the signed build was made from.

```sh
app=~/build/video-fetch-1.2.0.0/"Video Fetch.app"; dmg=~/build/video-fetch-1.2.0.0/Video-Fetch-1.2.0.0-macOS-arm64.dmg
codesign --verify --deep --strict --verbose=2 "$app"
spctl --assess --type execute -vv "$app"                         # source=Notarized Developer ID
spctl -a -t open --context context:primary-signature -vv "$dmg"  # source=Notarized Developer ID
xcrun stapler validate "$app"; xcrun stapler validate "$dmg"
find "$app" -type f -exec sh -c 'file -b "$1" | grep -q Mach-O && lipo -archs "$1"' _ {} \; | sort | uniq -c
```

## Entitlements

The app uses the hardened runtime with one entitlement on one file.

| File | Entitlement | Why |
| --- | --- | --- |
| `Resources/python/lib/python3.14/site-packages/playwright/driver/node` | `com.apple.security.cs.allow-jit` | V8 compiles JavaScript into memory it maps as executable. Under the hardened runtime without this entitlement, Node stops at startup. On December 10, 2026, the bundled Node signed ad hoc with `--options runtime` and no entitlements exited with status 133 and `Fatal process out of memory: Failed to reserve virtual memory for CodeRange` for `node -e "console.log(1)"`. Signed with only `allow-jit`, it printed its version (then v26.13.1; v26.15.0 in 1.2.0.0) and ran the Playwright driver for the Step 5 fixture. |

Upstream signs Node with six entitlements, including `allow-unsigned-executable-memory`, `disable-library-validation`, `allow-dyld-env` and `get-task-allow`. The app drops the other five: Node loads no third-party libraries and reads no `DYLD_` variables here, and `get-task-allow` would let other processes attach a debugger. Python, the launcher, FFmpeg and ffprobe need no entitlements. `Info.plist` declares `NSDownloadsFolderUsageDescription`. The app is not sandboxed.

## Update the logo

`py -3 scripts/render-logo.py --platform macos` redraws `packaging/macos/AppIcon.iconset` from `docs/logo/video-fetch-logo.svg`. The build turns that iconset into `VideoFetch.icns` with `iconutil`.

## Refresh the pinned components

Do this for each update release, together with the Windows refresh (**Refresh the pinned components** in `docs/windows-build.md`), so both builds ship the same Playwright and yt-dlp. `docs/plan/step-14.md` records the 1.2.0.0 refresh.

1. **Find the latest stable releases.** Check python-build-standalone for the newest CPython 3.14 `aarch64-apple-darwin` build, PyPI for Playwright, PyObjC, greenlet, truststore, yt-dlp and yt-dlp-ejs, ffmpeg.org for FFmpeg and VideoLAN for dav1d. Keep a component that has no newer stable release, or whose refresh fails and can't be fixed in the same change, and record why.
2. **Take each SHA-256 from upstream and check it.** Use the python-build-standalone release's `SHA256SUMS`, PyPI's file digests and Node's `SHASUMS256.txt`. Download each file and compare.
3. **Update the pins.** Change the URLs and hashes in `packaging/macos/inputs.tsv`. Update the CPython file names in `packaging/macos/stage.py` and `scripts/build-macos-app.sh`, and `NODE_SHA256` in `stage.py` (Node comes from the Playwright wheel; check that it matches `bin/node` in Node's darwin-arm64 archive and still declares macOS 13.5 or older).
4. **Raise the version.** Change `CFBundleShortVersionString` and `CFBundleVersion` in `packaging/macos/Info.plist` and keep `CFBundleIdentifier`. Set `SOURCE_RELEASE` in `stage.py`, copy `packaging/macos/sources/<old version>-arm64` to a folder named for the new version and change the version in its `SOURCE.txt`.
5. **Update the inventory and notices.** Update [the inventory](macos-dependencies.md) with the new versions and the OpenSSL, SQLite and zstd versions the new Python reports. Check the license files in the python-build-standalone archive against the Notices table.
6. **Rebuild the media tools only if FFmpeg or dav1d changed.** Keep the LGPL configure flags. Rebuild on both platforms and update the hashes, `media-tools.tsv` and the configuration file.
7. **Check.** Run the source suite, an ad hoc build from a clean checkout, `tests/mac_package_check.py` and `tests/mac_window_check.py` on the fixtures and the licensed sample, and `scripts/stage-macos-sources.sh`. Then make the signed and notarized build in Terminal and run [Check a signed build](#check-a-signed-build).
