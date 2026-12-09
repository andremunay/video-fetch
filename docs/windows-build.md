# Build Video Fetch for Windows x64

The package targets Windows 11 x64 build 26200 or later. Start opens the progress window, built from standard Windows controls, under the current user's account. Each run writes to the Windows Downloads known folder and uses the user's temporary directory for the worker, browser profile and downloader metadata. Generic scripted discovery uses installed Edge first, then Chrome. Vimeo uses a fresh signed-out Chrome window first, then Edge. Choose **Notices** in the installed window to open the component notices, project license, source download directions (`SOURCE.txt`) and source inventory. The window shows the package version and the publisher's copyright notice beside the **Activity** label.

## Build a version

Use a Windows x64 checkout with Git, Windows PowerShell 5.1 or later, curl.exe and the Windows 10.0.26100.0 SDK x64 packaging and signing tools. Rebuild FFmpeg and ffprobe with the [pinned Linux recipe](windows-dependencies.md#reproduce-the-windows-binaries), or use its retained, hash-matching `bin` directory. In a clean checkout run the following command, substituting that directory and a new or empty output directory.

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\build-windows-msix.ps1 `
    -MediaDirectory C:\build\ffmpeg-9.1\bin -OutputDirectory C:\build\video-fetch-1.0.0.0 -DevelopmentSign
```

The script verifies each downloaded file by SHA-256 before use. It extracts the four PSF Windows Installer packages as an administrative image and runs its Python to stage the runtime. The four MSIs match the core, executable, standard library and Tcl/Tk payloads inside the [inventoried PSF installer](windows-dependencies.md). Each wheel, the included Node executable, yt-dlp, both media tools and the Step 6 notices have pinned hashes. Supply `-InputCache <directory>` to reuse verified input files. The cache stores each filename under its expected SHA-256 so different releases can share the directory. A matching file in an older flat cache can seed the new location offline. An empty cache needs network access to the pinned URLs.

The build retains the unpacked `layout` and an unsigned `Andremunay.VideoFetch_1.0.0.0_x64.msix` for Store submission. The manifest sets the reserved identity and requests `runFullTrust` for the existing desktop window, child processes and reads/writes in the user's Downloads folder. The package version in `packaging/windows/AppxManifest.xml` names the outputs. Update the version, verified inputs, notices and matching sources together when shipping a new tool version.

## Update the logo

[`docs/logo/video-fetch-logo.svg`](logo/video-fetch-logo.svg) is the logo's source: a play button made of stream segments, saffron `#F5B731` on ink `#16194A`. After editing it, run `py -3 scripts/render-logo.py` to redraw the package's `Square150x150Logo.png` (150 px), `Square44x44Logo.png` (44 px) and `StoreLogo.png` (50 px) in `packaging/windows/Assets`, and the 300 px Store logo in `docs/logo`. The script uses the Playwright Chromium from the README setup. The build doesn't generate `resources.pri`, so keep these exact file names and sizes rather than adding scale variants. Customers see a new logo only after a Store update ships it in a new package version.

## Test the installed package

`-DevelopmentSign` also writes a `-dev.msix` and its public `-dev.cer`, then removes the temporary signing key. The signer matches the reserved publisher. On a designated test machine, an administrator can import that public certificate into **Local Machine → Trusted People**. From the standard test account, double-click the matching development MSIX, install it and open **Video Fetch** from Start. For production distribution, submit the unsigned MSIX to Partner Center for Store signing.

To diagnose the unpacked payload, run `layout\runtime\pythonw.exe -B -m progress_window` from PowerShell. This exercises the packaged runtime paths. Start activation, package identity, deployability and file-system access under an installed identity need an installed test. Use the fixture inputs and browser scenarios in [Step 7](../PLAN.md#step-7---build-a-self-contained-windows-msix). Record the checkout revision and the SHA-256 of each tested package. Development signing uses a fresh certificate per build.

To keep fixture tooling off a clean test PC, serve the fixtures from the development PC. Pass that PC's LAN address, for example `py -3 tests/step2_fixture.py --host 192.168.0.28 --port 8766` and `py -3 tests/step3_fixture.py --host 192.168.0.28 --port 8767`. The printed URLs use that address. Do not pass `0.0.0.0`, because the printed URLs and the Step 3 player's referrer check would then name an address that clients cannot use. Allow those TCP ports inbound only from the test PC's address, and check them from the test PC with `Test-NetConnection <address> -Port <port>`. On a non-loopback host, the Step 3 mirror redirect and the Step 5 third-party link use the same host rather than `localhost`. The Step 3 mirror is therefore same-origin with the page there, so cross-origin header stripping is exercised only on loopback.

To check the installed app's missing-component recovery, run `tests\make-missing-component-msix.ps1 -Layout <output>\layout -OutputDirectory <new empty folder>`. It copies the layout, removes `bin\ffmpeg.exe` (or the file named with `-Tool`), and writes only a development-signed `...-missing-ffmpeg-test-dev.msix` and its own certificate. Never submit it. It has the release identity and version, so remove the installed package before adding it, then reinstall the release candidate afterwards.

## Stage the corresponding-source archives

Use Python 3.11 or later and curl on Windows or Linux. Keep the configured `ffmpeg-9.1` directory produced by `scripts/build-store-ffmpeg.sh` private. Its raw `ffbuild/config.log` can contain credentials from the build environment. If the build directory was lost, rerun the [pinned media build](windows-dependencies.md#reproduce-the-windows-binaries) to regenerate it. From the checkout for the package version, run the following command. Substitute the media build directory, a source input cache for this version, and the release output directory.

```powershell
py -3 scripts/stage-windows-sources.py --ffmpeg-build C:\build\media\ffmpeg-9.1 --cache C:\build\source-inputs-1.0.0.0 --output C:\build\release\sources
py -3 scripts/stage-windows-sources.py --output C:\build\release\sources --verify-only
```

The stager reads the version and architecture from the package manifest. The [release pins](../packaging/windows/sources/1.0.0.0-x64) list the upstream URLs, filenames and SHA-256 values for all 6 media inputs and 41 yt-dlp inputs. The media ZIP also includes the two configuration headers, 838 compiler dependency files and two linker maps named in `media-build-files.txt`. Both ZIPs carry the two release lists that the inventory links to, at their checkout paths so those links resolve. `build-tools.tsv` lists the 7 Ubuntu host build tools with their download URLs and digests; the packages themselves are not included. `yt-dlp-microsoft-runtime.tsv` lists the Universal CRT and Visual C++ runtime files inside `yt-dlp.exe`, and the MSIX build checks them. The MSIX's Notices folder carries the inventory, both release lists, the media configuration and the build script at the same checkout paths as the ZIPs, so the inventory's links resolve in all three places. The build copies the release folder's `SOURCE.txt`, with the download directions and recipients' rights, to the top of Notices. The ZIPs leave it out, since they carry the licenses and inventory themselves. Before writing anything, the first command checks that the build directory's `ffmpeg.exe` and `ffprobe.exe` match the release hashes, so build records from a different build are refused. It then fetches missing inputs, checks every digest and writes `Video-Fetch-1.0.0.0-x64-{media-tools,yt-dlp}-sources.zip`. Each ZIP includes its manifest, the redistribution inventory, notices, media configuration and build script. A populated cache with `media-tools` and `yt-dlp` subdirectories supports offline staging.

The second command verifies both ZIPs against the checkout's manifests, compares the four handoff files and the release lists to the checkout, checks the complete member lists and ZIP integrity, and prints the SHA-256 of each finished archive. It can't tell which build produced the archived records; that check happens only while staging, so verify only ZIPs that this stager wrote. Record those hashes alongside the matching MSIX. ZIP timestamps, member order and regenerated compiler records can change the whole-file hashes. The historical media ZIP recorded in Step 7 contains the raw configure log. Keep it private and stage fresh archives with the commands above before distribution. [Historical artifact hashes](../PLAN.md#step-7---build-a-self-contained-windows-msix)

Before distributing binaries, verify recipient access to the matching source and the directions described in the [Windows dependency inventory](windows-dependencies.md#handoff-to-the-package-maintainer).

## Submit to Microsoft Store

The [submission packet](store-submission.md) gives each Partner Center field, the certification notes and the source release steps. Paste the [license terms](store-license-terms.md#terms-to-paste) into **Additional license terms** and link the [privacy statement](privacy.md). Upload only the unsigned MSIX.
