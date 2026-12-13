# macOS arm64 redistribution inventory

These are the inputs selected on December 10, 2026 for the Step 12 app, Video Fetch 1.1.1.0 for Apple silicon. Version 1.1.1.0 uses the same inputs as 1.1.0.0. The app contains its own Python, Python packages, Playwright driver with Node.js, yt-dlp and media tools. It uses Google Chrome or Microsoft Edge already installed on the Mac. Video Fetch's MIT license applies to the original project code. [How to build, sign and notarize the app](macos-build.md)

`scripts/build-macos-app.sh` downloads every input in [packaging/macos/inputs.tsv](../packaging/macos/inputs.tsv) and stops unless its SHA-256 matches. The media tools come from `scripts/build-macos-ffmpeg.sh`, which pins its own inputs and checks both output hashes.

| Package input | Exact artifact and SHA-256 |
| --- | --- |
| CPython 3.14.6 with Tcl/Tk, python-build-standalone 20260804 | [cpython-3.14.6+20260804-aarch64-apple-darwin-install_only.tar.gz](https://github.com/astral-sh/python-build-standalone/releases/download/20260804/cpython-3.14.6%2B20260804-aarch64-apple-darwin-install_only.tar.gz) · `a39d12dc9b2ce468e368f8a868e4eec0f8723e37935c1fadad7c4b8e07d3f74a` |
| The same build's license files (not shipped as code) | [cpython-3.14.6+20260804-aarch64-apple-darwin-pgo+lto-full.tar.zst](https://github.com/astral-sh/python-build-standalone/releases/download/20260804/cpython-3.14.6%2B20260804-aarch64-apple-darwin-pgo%2Blto-full.tar.zst) · `1abf4d2c56f94537dc178c7e7156f7bee370c2d0779b0b79308b935018303ac0` |
| PyObjC core 13.1 | [pyobjc_core-13.1-cp314-cp314-macosx_10_15_universal2.whl](https://files.pythonhosted.org/packages/1d/91/3022d410b18feb976ddd76ebc996f876de19d0e8aba9666ad7709048863f/pyobjc_core-13.1-cp314-cp314-macosx_10_15_universal2.whl) · `46f7e1cbc9280c2ec6affb8d7ff463912c8f19b4718ae94add0f392340180125` |
| PyObjC Cocoa framework wrappers 13.1 | [pyobjc_framework_cocoa-13.1-cp314-cp314-macosx_10_15_universal2.whl](https://files.pythonhosted.org/packages/13/ce/c98b78f33937457d46c74cf696e2fd6d9f295c1f65bb45be039bef2ee8ca/pyobjc_framework_cocoa-13.1-cp314-cp314-macosx_10_15_universal2.whl) · `72f64c1990c424ccaa5ebc3014860220003b28269c41e35b0ad9f104e84baa43` |
| Playwright 1.65.2 with Playwright Core and Node.js | [playwright-1.65.2-py3-none-macosx_11_0_arm64.whl](https://files.pythonhosted.org/packages/ef/fe/0a7f9109a7fd33631b271893fc311928dc568d1a5f3b3b3f18b90ed95561/playwright-1.65.2-py3-none-macosx_11_0_arm64.whl) · `2e03da7fd7cd6ea92d22524be147e5803649ab0ae9b362b9a78efa869c2f57c7` |
| greenlet 3.5.6, Playwright's Python dependency | [greenlet-3.5.6-cp314-cp314-macosx_11_0_universal2.whl](https://files.pythonhosted.org/packages/66/c0/d254544ae2b8bdd311aef000fafc02828c2771b17d994b3075620ea7cc6e/greenlet-3.5.6-cp314-cp314-macosx_11_0_universal2.whl) · `8cddea1b8339451c2fb3388e138347b6126744f33b611bdb55b7357361cfef46` |
| truststore 0.10.5 | [truststore-0.10.5-py3-none-any.whl](https://files.pythonhosted.org/packages/51/e9/3a7820be2bb0fe53b6bc9c3be26d3d1158004e4c3ab953aa6840b955b1e9/truststore-0.10.5-py3-none-any.whl) · `9aaaedaefaf06d8b206278cf8b5012bc897f485a874503501e12d776df78951c` |
| yt-dlp stable 2026.11.23 | [yt_dlp-2026.11.23-py3-none-any.whl](https://files.pythonhosted.org/packages/30/1e/f4bf64ca733135e609696c6df77a6c22c6d4909b6e293e4563ae51ea335c/yt_dlp-2026.11.23-py3-none-any.whl) · `e9188e0c559905f7ee05acc1ba0b6fb3f310e7565bf6dea5f62b5300e0775e35` |
| yt-dlp EJS 0.8.0, yt-dlp's YouTube challenge solver | [yt_dlp_ejs-0.8.0-py3-none-any.whl](https://files.pythonhosted.org/packages/e3/bd/520769863744b669440a924271a6159ddd82ad5ae26b4ac4d4b69e9f8d44/yt_dlp_ejs-0.8.0-py3-none-any.whl) · `79300e5fca7f937a1eeede11f0456862c1b41107ce1d726871e0207424f4bdb4` |
| FFmpeg 9.1 source | [ffmpeg-9.1.tar.xz](https://ffmpeg.org/releases/ffmpeg-9.1.tar.xz) · `1a4d394ae63d190a526cd052eb4415c156b5c5e2df37efab41a7de0b8fde2433` |
| dav1d 1.5.5 source for software AV1 decoding | [dav1d-1.5.5.tar.xz](https://download.videolan.org/pub/videolan/dav1d/1.5.5/dav1d-1.5.5.tar.xz) · `ca96b1d0ba3f01f55de7231d775892b64994ba061aaeeaaa4f662a390b3abf9e` |

The wheel digests are the files PyPI publishes. The two python-build-standalone archives match the release's `SHA256SUMS`.

## Notices in the app

`Video Fetch.app/Contents/Resources/Notices` holds every notice below. The window's Notices button opens that folder.

| Path in Notices | Contents |
| --- | --- |
| `Video-Fetch-LICENSE.txt` | The MIT License for Video Fetch's own code. |
| `SOURCE.txt` | How to get the complete corresponding source of the LGPL media tools. |
| `python/` | CPython's `LICENSE.txt`, python-build-standalone's `PYTHON.json` and the license of each library that build compiled in: `LICENSE.{bdb,bzip2,cpython,expat,libX11,libXau,libedit,libffi,liblzma,libuuid,libxcb,mpdecimal,ncurses,openssl-1.1,openssl-3,sqlite,tcl,tix,zlib,zstd}.txt`. |
| `python-packages/` | The `licenses` folder of each wheel's `.dist-info`. pyobjc-core's wheel has none, so its `METADATA` is kept; it names the MIT License, and the PyObjC project license in `pyobjc_framework_cocoa-13.1.dist-info/licenses/LICENSE.txt` covers both PyObjC wheels. |
| `playwright-driver/` | The driver's `LICENSE` (Node.js and its bundled components) and `package/LICENSE`, `NOTICE` and `ThirdPartyNotices.txt`. |
| `ffmpeg/`, `dav1d/` | FFmpeg's `COPYING.LGPLv2.1`, `LICENSE.md` and `CREDITS`, and dav1d's `COPYING`. |
| `docs/`, `scripts/`, `packaging/macos/` | This inventory and every file it links to, at their checkout paths: the build guide, the FFmpeg configuration, the FFmpeg build script, the input list, the zstd license, the media source list and the source offer. |

The license files inside the payload stay in place as well, including each wheel's `.dist-info/licenses` and the license sidecars next to the bundled JavaScript in `playwright/driver/package/lib`.

## Python runtime and packages

The app runs python-build-standalone's CPython 3.14.6 for aarch64-apple-darwin, a relocatable build of the PSF source. It reports OpenSSL 3.5.7, SQLite 3.53.1, Tk 9.0 and zlib 1.2.12. Its executable and `libpython3.14.dylib` declare macOS 11.0 as their minimum. [python-build-standalone 20260804](https://github.com/astral-sh/python-build-standalone/releases/tag/20260804) · [CPython 3.14.6 source](https://github.com/python/cpython/tree/v3.14.6) · [Python license](https://docs.python.org/release/3.14.6/license.html)

| Input | What the app keeps |
| --- | --- |
| `python/bin` | `python3.14` only. The worker and the yt-dlp wrapper run it with `-I` or `-E -s`, so no user environment, user site folder or current directory is read. |
| `python/lib` | `libpython3.14.dylib`, the standard library and the Tcl/Tk libraries the build ships. The build leaves out `pkgconfig`, static libraries (`*.a`), test packages, `idlelib`, `turtledemo`, `ensurepip` and `venv`, and writes no bytecode. |
| `site-packages` | Installed from the seven wheels with `pip install --no-index --no-deps --no-compile --target`. The build removes greenlet's tests and the wheel scripts in `bin`. The universal2 libraries in the PyObjC and greenlet wheels are thinned to arm64. |

- python-build-standalone links zstd 1.5.7 into `_zstd`. Its `PYTHON.json` lists `licenses/LICENSE.zstd.txt`, but the archive leaves that file out. The build adds zstd 1.5.7's BSD license from [packaging/macos/notices/LICENSE.zstd.txt](../packaging/macos/notices/LICENSE.zstd.txt) as `Notices/python/LICENSE.zstd.txt`. That text (SHA-256 `7055266497633c9025b777c78eb7235af13922117480ed5c674677adc381c9d8`) is the [cpython-source-deps zstd-1.5.7 LICENSE](https://github.com/python/cpython-source-deps/blob/zstd-1.5.7/LICENSE) already verified for the Windows notices.
- `PYTHON.json` also lists `LICENSE.zlib-ng.txt` for `zlib`, which the archive leaves out too. On macOS this build links the system `/usr/lib/libz.1.dylib` (zlib 1.2.12) instead, so no zlib-ng code ships.
- PyObjC links the system `libffi` in `/usr/lib`. The libffi copy mentioned in PyObjC's license is not shipped.
- Tk 9.0 is present because the standalone Python includes it. The macOS window uses AppKit through PyObjC, not Tk.

## Browser automation and JavaScript

The Playwright wheel contains `playwright/driver/node`, Node.js v26.13.1 for darwin arm64. Upstream signs it with the Node.js Foundation's Developer ID (team HX7739G8FX). Before re-signing, the build stops unless the file's SHA-256 is `266dec4dce3a6cdcf5cdc38722a00cf5ae6a12cc51068d2a227655bbb75751ec`. It declares macOS 13.5 as its minimum and so sets the app's minimum. The app re-signs it with the publisher's identity under the hardened runtime with only `com.apple.security.cs.allow-jit` ([why](macos-build.md#entitlements)). [Playwright Core source](https://github.com/microsoft/playwright/tree/v1.65.2) · [Node source including vendored dependencies](https://github.com/nodejs/node/tree/v26.13.1) · [Node release checksums](https://nodejs.org/dist/v26.13.1/SHASUMS256.txt)

yt-dlp uses the same Node for its JavaScript challenges, as on Windows: `--no-js-runtimes --js-runtimes node:<path>`. yt-dlp EJS 0.8.0 is installed as a wheel, so its JavaScript ships as source. [EJS source](https://github.com/yt-dlp/ejs/tree/0.8.0)

| External component | Role |
| --- | --- |
| Installed Google Chrome or Microsoft Edge | The app tries Chrome first and Edge second in a temporary signed-out profile. The browser vendor supplies and updates it. Without either, the run keeps the page's HTML and names both browsers. |

## yt-dlp

The app runs yt-dlp from its PyPI wheel with the bundled Python, not the PyInstaller `yt_dlp_macos` binary. `Resources/bin/yt-dlp` is a shell script that runs `python3.14 -I -B app/yt_dlp_main.py`, which loads truststore so HTTPS uses the macOS trust store and then calls `yt_dlp.main()`. yt-dlp's source is under the Unlicense. Its optional dependencies (curl-cffi, mutagen, pycryptodomex, websockets, brotli, certifi, requests) are not installed. [yt-dlp 2026.11.23 source](https://github.com/yt-dlp/yt-dlp/tree/2026.11.23) · [Release licensing](https://github.com/yt-dlp/yt-dlp/blob/2026.11.23/README.md#licensing)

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

The release page for v1.1.1.0 will carry `Video-Fetch-1.1.1.0-arm64-media-tools-sources.zip`. Run `bash scripts/stage-macos-sources.sh FFMPEG_BUILD_DIRECTORY OUTPUT_DIRECTORY` on the Mac after `build-macos-ffmpeg.sh` to write it. The script first checks that the build directory's `ffmpeg` and `ffprobe` match the hashes above, so records from a different build are refused. The archive holds the FFmpeg and dav1d source archives checked against `media-tools.tsv`, this inventory with every file it links to (as in Notices) and the project license. Its `build-records` folder holds FFmpeg's `config.h` and `config_components.h`, dav1d's `config.h` and the compiler's dependency file for each FFmpeg object, with the build directory written as `$BUILD`. Set `MAC_FFMPEG_CACHE` to the download cache if the build used a shared one. `Notices/SOURCE.txt` in the app tells recipients where to get the archive and offers it on request for at least three years. [Media source list](../packaging/macos/sources/1.1.0.0-arm64/media-tools.tsv) · [Source offer](../packaging/macos/sources/1.1.0.0-arm64/SOURCE.txt)
