# macOS arm64 redistribution inventory

These are the inputs for Video Fetch 1.2.0.0 for Apple silicon. They were first selected on December 10, 2026 for the Step 12 app (1.1.0.0 and 1.1.1.0) and refreshed on December 15, 2026 for Step 14. FFmpeg 9.1 and dav1d 1.5.5 are still the latest releases, so the media tools are the same builds as in 1.1.1.0. `docs/macos-build.md` describes how to refresh these pins. The app contains its own Python, Python packages, Playwright driver with Node.js, yt-dlp and media tools. It uses Google Chrome or Microsoft Edge already installed on the Mac. Video Fetch's MIT license applies to the original project code. [How to build, sign and notarize the app](macos-build.md)

`scripts/build-macos-app.sh` downloads every input in [packaging/macos/inputs.tsv](../packaging/macos/inputs.tsv) and stops unless its SHA-256 matches. The media tools come from `scripts/build-macos-ffmpeg.sh`, which pins its own inputs and checks both output hashes.

| Package input | Exact artifact and SHA-256 |
| --- | --- |
| CPython 3.14.11 with Tcl/Tk, python-build-standalone 20261211 | [cpython-3.14.11+20261211-aarch64-apple-darwin-install_only.tar.gz](https://github.com/astral-sh/python-build-standalone/releases/download/20261211/cpython-3.14.11%2B20261211-aarch64-apple-darwin-install_only.tar.gz) · `a1dc7f402ad6c4939b080bf2d63ba9cd2b1a47d33d21402cec1f97c58a5d89f6` |
| The same build's license files (not shipped as code) | [cpython-3.14.11+20261211-aarch64-apple-darwin-pgo+lto-full.tar.zst](https://github.com/astral-sh/python-build-standalone/releases/download/20261211/cpython-3.14.11%2B20261211-aarch64-apple-darwin-pgo%2Blto-full.tar.zst) · `c88fd7744ea4bed98844996d84e43656545c247fe708ee040fdc57e93acff07e` |
| PyObjC core 13.1 | [pyobjc_core-13.1-cp314-cp314-macosx_10_15_universal2.whl](https://files.pythonhosted.org/packages/1d/91/3022d410b18feb976ddd76ebc996f876de19d0e8aba9666ad7709048863f/pyobjc_core-13.1-cp314-cp314-macosx_10_15_universal2.whl) · `46f7e1cbc9280c2ec6affb8d7ff463912c8f19b4718ae94add0f392340180125` |
| PyObjC Cocoa framework wrappers 13.1 | [pyobjc_framework_cocoa-13.1-cp314-cp314-macosx_10_15_universal2.whl](https://files.pythonhosted.org/packages/13/ce/c98b78f33937457d46c74cf696e2fd6d9f295c1f65bb45be039bef2ee8ca/pyobjc_framework_cocoa-13.1-cp314-cp314-macosx_10_15_universal2.whl) · `72f64c1990c424ccaa5ebc3014860220003b28269c41e35b0ad9f104e84baa43` |
| Playwright 1.66.0 with Playwright Core and Node.js | [playwright-1.66.0-py3-none-macosx_11_0_arm64.whl](https://files.pythonhosted.org/packages/8d/61/7c70264114d9a465261ad6c8d2ec9d57084e9ed102483e0b427c0b51a5ab/playwright-1.66.0-py3-none-macosx_11_0_arm64.whl) · `b54c2f7908be95aa443ff74fd1c0f842ca87b0bef008652c339e5ae27e48bf9d` |
| greenlet 3.5.6, Playwright's Python dependency | [greenlet-3.5.6-cp314-cp314-macosx_11_0_universal2.whl](https://files.pythonhosted.org/packages/66/c0/d254544ae2b8bdd311aef000fafc02828c2771b17d994b3075620ea7cc6e/greenlet-3.5.6-cp314-cp314-macosx_11_0_universal2.whl) · `8cddea1b8339451c2fb3388e138347b6126744f33b611bdb55b7357361cfef46` |
| truststore 0.10.5 | [truststore-0.10.5-py3-none-any.whl](https://files.pythonhosted.org/packages/51/e9/3a7820be2bb0fe53b6bc9c3be26d3d1158004e4c3ab953aa6840b955b1e9/truststore-0.10.5-py3-none-any.whl) · `9aaaedaefaf06d8b206278cf8b5012bc897f485a874503501e12d776df78951c` |
| yt-dlp stable 2026.12.12 | [yt_dlp-2026.12.12-py3-none-any.whl](https://files.pythonhosted.org/packages/c8/b0/648ddb4e9c0a03af66f85e363f8034def1ca281c48e73118238e00676299/yt_dlp-2026.12.12-py3-none-any.whl) · `76b13e5485f34841bf10807be1103bb9d8e0551c0aef9aedbfd0e8eb69d9d974` |
| yt-dlp EJS 0.9.0, yt-dlp's YouTube challenge solver | [yt_dlp_ejs-0.9.0-py3-none-any.whl](https://files.pythonhosted.org/packages/96/5b/283da7401a1450e3da44781dc95c6877ffb66769094e4cccf2a3f5443a66/yt_dlp_ejs-0.9.0-py3-none-any.whl) · `26645e3c6ef8cf9fe1ecd99fbbc56c4e2571ee00d0e405bf042b8ceeed55659b` |
| FFmpeg 9.1 source | [ffmpeg-9.1.tar.xz](https://ffmpeg.org/releases/ffmpeg-9.1.tar.xz) · `1a4d394ae63d190a526cd052eb4415c156b5c5e2df37efab41a7de0b8fde2433` |
| dav1d 1.5.5 source for software AV1 decoding | [dav1d-1.5.5.tar.xz](https://download.videolan.org/pub/videolan/dav1d/1.5.5/dav1d-1.5.5.tar.xz) · `ca96b1d0ba3f01f55de7231d775892b64994ba061aaeeaaa4f662a390b3abf9e` |

The wheel digests are the files PyPI publishes. The two python-build-standalone archives match the release's `SHA256SUMS`.

## Notices in the app

`Video Fetch.app/Contents/Resources/Notices` holds every notice below. The window's Notices button opens that folder.

| Path in Notices | Contents |
| --- | --- |
| `Video-Fetch-LICENSE.txt` | The MIT License for Video Fetch's own code. |
| `SOURCE.txt` | How to get the complete corresponding source of the LGPL media tools. |
| `python/` | CPython's `LICENSE.txt`, python-build-standalone's `PYTHON.json` and the license of each library that build compiled in: `LICENSE.{bdb,bzip2,cpython,expat,fontconfig,freetype,libX11,libXau,libXft,libXrender,libedit,libffi,liblzma,libuuid,libxcb,mpdecimal,ncurses,openssl-3,sqlite,tcl,tix,zlib,zlib-ng,zstd}.txt`. |
| `python-packages/` | The `licenses` folder of each wheel's `.dist-info`. pyobjc-core's wheel has none, so its `METADATA` is kept; it names the MIT License, and the PyObjC project license in `pyobjc_framework_cocoa-13.1.dist-info/licenses/LICENSE.txt` covers both PyObjC wheels. |
| `playwright-driver/` | The driver's `LICENSE` (Node.js and its bundled components) and `package/LICENSE`, `NOTICE` and `ThirdPartyNotices.txt`. |
| `ffmpeg/`, `dav1d/` | FFmpeg's `COPYING.LGPLv2.1`, `LICENSE.md` and `CREDITS`, and dav1d's `COPYING`. |
| `docs/`, `scripts/`, `packaging/macos/` | This inventory and every file it links to, at their checkout paths: the build guide, the FFmpeg configuration, the FFmpeg build script, the input list, the zstd license, the media source list and the source offer. |

The license files inside the payload stay in place as well, including each wheel's `.dist-info/licenses` and the license sidecars next to the bundled JavaScript in `playwright/driver/package/lib`.

## Python runtime and packages

The app runs python-build-standalone's CPython 3.14.11 for aarch64-apple-darwin, a relocatable build of the PSF source. It reports OpenSSL 3.5.10, SQLite 3.55.0, zstd 1.6.0, Tk 9.0 and zlib 1.2.12. Its executable and `libpython3.14.dylib` declare macOS 11.0 as their minimum. [python-build-standalone 20261211](https://github.com/astral-sh/python-build-standalone/releases/tag/20261211) · [CPython 3.14.11 source](https://github.com/python/cpython/tree/v3.14.11) · [Python license](https://docs.python.org/release/3.14.11/license.html)

| Input | What the app keeps |
| --- | --- |
| `python/bin` | `python3.14` only. The worker and the yt-dlp wrapper run it with `-I` or `-E -s`, so no user environment, user site folder or current directory is read. |
| `python/lib` | `libpython3.14.dylib`, the standard library and the Tcl/Tk libraries the build ships. The build leaves out `pkgconfig`, static libraries (`*.a`), test packages, `idlelib`, `turtledemo`, `ensurepip` and `venv`, and writes no bytecode. |
| `site-packages` | Installed from the seven wheels with `pip install --no-index --no-deps --no-compile --target`. The build removes greenlet's tests and the wheel scripts in `bin`. The universal2 libraries in the PyObjC and greenlet wheels are thinned to arm64. |

- python-build-standalone links zstd 1.6.0 into `_zstd`. Release 20261211 ships `licenses/LICENSE.zstd.txt`; earlier releases left it out. The build still writes zstd's BSD license from [packaging/macos/notices/LICENSE.zstd.txt](../packaging/macos/notices/LICENSE.zstd.txt) as `Notices/python/LICENSE.zstd.txt`, in case a later archive leaves it out again. That text (SHA-256 `7055266497633c9025b777c78eb7235af13922117480ed5c674677adc381c9d8`) is the [cpython-source-deps zstd-1.5.7 LICENSE](https://github.com/python/cpython-source-deps/blob/zstd-1.5.7/LICENSE) already verified for the Windows notices, and the 20261211 archive's copy has the same SHA-256.
- Release 20261211 also ships `LICENSE.zlib-ng.txt` for `zlib`. On macOS this build links the system `/usr/lib/libz.1.dylib` (zlib 1.2.12) instead, so no zlib-ng code ships.
- PyObjC links the system `libffi` in `/usr/lib`. The libffi copy mentioned in PyObjC's license is not shipped.
- Tk 9.0 is present because the standalone Python includes it. The macOS window uses AppKit through PyObjC, not Tk.

## Browser automation and JavaScript

The Playwright wheel contains `playwright/driver/node`, Node.js v26.15.0 for darwin arm64. Upstream signs it with the Node.js Foundation's Developer ID (team HX7739G8FX). Before re-signing, the build stops unless the file's SHA-256 is `01664f317e265db40aafb46abcc7c3800fda6f315a07349219d9041da0722e8b`. It matched `bin/node` in upstream's `node-v26.15.0-darwin-arm64.tar.gz` (SHA-256 `6de622de10ad1bd66a25d6d5d9cef09aafc9b9985a79e83dfa0d52f0c93be406`, as listed in the release checksums). It declares macOS 13.5 as its minimum and so sets the app's minimum. The app re-signs it with the publisher's identity under the hardened runtime with only `com.apple.security.cs.allow-jit` ([why](macos-build.md#entitlements)). [Playwright Core source](https://github.com/microsoft/playwright/tree/v1.66.0) · [Node source including vendored dependencies](https://github.com/nodejs/node/tree/v26.15.0) · [Node release checksums](https://nodejs.org/dist/v26.15.0/SHASUMS256.txt)

yt-dlp uses the same Node for its JavaScript challenges, as on Windows: `--no-js-runtimes --js-runtimes node:<path>`. yt-dlp EJS 0.9.0 is installed as a wheel, so its JavaScript ships as source. [EJS source](https://github.com/yt-dlp/ejs/tree/0.9.0)

| External component | Role |
| --- | --- |
| Installed Google Chrome or Microsoft Edge | The app tries Chrome first and Edge second in a temporary signed-out profile. The browser vendor supplies and updates it. Without either, the run saves nothing and names both browsers. |

## yt-dlp

The app runs yt-dlp from its PyPI wheel with the bundled Python, not the PyInstaller `yt_dlp_macos` binary. `Resources/bin/yt-dlp` is a shell script that runs `python3.14 -I -B app/yt_dlp_main.py`, which loads truststore so HTTPS uses the macOS trust store and then calls `yt_dlp.main()`. yt-dlp's source is under the Unlicense. Its optional dependencies (curl-cffi, mutagen, pycryptodomex, websockets, brotli, certifi, requests) are not installed. [yt-dlp 2026.12.12 source](https://github.com/yt-dlp/yt-dlp/tree/2026.12.12) · [Release licensing](https://github.com/yt-dlp/yt-dlp/blob/2026.12.12/README.md#licensing)

## FFmpeg and ffprobe

The app ships two arm64 programs built from FFmpeg 9.1 with the same component list as the Windows build. Only the platform options differ: a native darwin target and macOS Secure Transport (`--enable-securetransport`) in place of Windows Schannel. dav1d 1.5.5 is linked statically. Both report LGPL-2.1-or-later with `-L` and link only system libraries and frameworks (libSystem, CoreFoundation, CoreMedia, CoreVideo and Security). Video Fetch launches them as separate processes. [Build script and input pins](../scripts/build-macos-ffmpeg.sh) · [Actual version and configuration](ffmpeg-macos-configuration.txt)

| Unsigned output of build-macos-ffmpeg.sh | Bytes | SHA-256 |
| --- | ---: | --- |
| `bin/ffmpeg` | 10,199,720 | `c7f01bf05ed515feca3cbb73b6fb14ce2ca251b8d2598aec7f589b8a6af293e4` |
| `bin/ffprobe` | 9,990,152 | `07ab2d0139b3ddf11a7f9c72cfdfae867860b2461665c0a76b1fa3405a290a57` |

Signing adds a code signature, so the files inside the app differ from these hashes. The app build checks these hashes before it signs.

### Reproduce the macOS binaries

Run `bash scripts/build-macos-ffmpeg.sh NEW_DIRECTORY` on an Apple silicon Mac with Xcode's command line tools. The script downloads FFmpeg, dav1d, the pinned python-build-standalone Python (meson needs Python 3.10 or later) and wheels of meson 1.12.1, ninja 1.13.2 and pkgconf 3.0.7.post0. It verifies each download before use, builds with `MACOSX_DEPLOYMENT_TARGET=13.5`, `SOURCE_DATE_EPOCH=0` and `ZERO_AR_DATE=1`, and checks both output hashes. Two builds on December 10, 2026 with Xcode 27.2 (Apple clang 21.0.0) on macOS 27.2.1 produced the hashes above. One used a shared download cache and all cores, the other an empty cache, a different path and four jobs. A different Xcode may produce different bytes; the hash check then stops the script.

### Corresponding source

The release page for v1.2.0.0 will carry `Video-Fetch-1.2.0.0-arm64-media-tools-sources.zip`. Its media sources and build records are the same as in the 1.1.1.0 archive. Run `bash scripts/stage-macos-sources.sh FFMPEG_BUILD_DIRECTORY OUTPUT_DIRECTORY` on the Mac after `build-macos-ffmpeg.sh` to write it. The script first checks that the build directory's `ffmpeg` and `ffprobe` match the hashes above, so records from a different build are refused. The archive holds the FFmpeg and dav1d source archives checked against `media-tools.tsv`, this inventory with every file it links to (as in Notices) and the project license. Its `build-records` folder holds FFmpeg's `config.h` and `config_components.h`, dav1d's `config.h` and the compiler's dependency file for each FFmpeg object, with the build directory written as `$BUILD`. Set `MAC_FFMPEG_CACHE` to the download cache if the build used a shared one. `Notices/SOURCE.txt` in the app tells recipients where to get the archive and offers it on request for at least three years. [Media source list](../packaging/macos/sources/1.2.0.0-arm64/media-tools.tsv) · [Source offer](../packaging/macos/sources/1.2.0.0-arm64/SOURCE.txt)
