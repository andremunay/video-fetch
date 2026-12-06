# Windows x64 redistribution inventory

These are the inputs selected on December 5, 2026 for the Step 7 MSIX. The source launcher uses separately installed tools. The MSIX will include the interpreter, Playwright driver and media tools, and use a browser already installed on Windows. Video Fetch's MIT license applies to the original project code. The table identifies the exact upstream inputs. The media build section records the Windows executable hashes produced from source.

| Package input | Exact artifact and SHA-256 |
| --- | --- |
| CPython 3.14.6 with Tcl/Tk | [python-3.14.6-amd64.exe](https://www.python.org/ftp/python/3.14.6/python-3.14.6-amd64.exe) · `14b3e9a710a3fcf0bd9b55ab6b60412bd91227563f813fc49040cabc0209e0bd` |
| Playwright 1.65.2 with Playwright Core and Node.js | [playwright-1.65.2-py3-none-win_amd64.whl](https://files.pythonhosted.org/packages/51/9b/f071a3f3250017941a9d0ae27b8fe4deb141ce37b6b9fa176ff5bf8f34df/playwright-1.65.2-py3-none-win_amd64.whl) · `d0aec9e1c97b6f497f3d9f2ad6e1b7f299968e61239d71f100298b0690f3c776` |
| greenlet 3.5.6, Playwright's Windows Python dependency | [greenlet-3.5.6-cp314-cp314-win_amd64.whl](https://files.pythonhosted.org/packages/c9/9e/019642432e6ae283301df1361227d47610709d2dc69a38f95edef266d713/greenlet-3.5.6-cp314-cp314-win_amd64.whl) · `f8f0bd690e1a41294ac87905e8121c81a3761ec2583c768f13467428606c8c7a` |
| truststore 0.10.5 | [truststore-0.10.5-py3-none-any.whl](https://files.pythonhosted.org/packages/51/e9/3a7820be2bb0fe53b6bc9c3be26d3d1158004e4c3ab953aa6840b955b1e9/truststore-0.10.5-py3-none-any.whl) · `9aaaedaefaf06d8b206278cf8b5012bc897f485a874503501e12d776df78951c` |
| yt-dlp stable 2026.11.23 | [yt-dlp.exe](https://github.com/yt-dlp/yt-dlp/releases/download/2026.11.23/yt-dlp.exe) · `622ed48023cac1daa52a3bf3a6ac38f03514de214b5f0fa069389fd0f6d17e5c` |
| FFmpeg 9.1 source | [ffmpeg-9.1.tar.xz](https://ffmpeg.org/releases/ffmpeg-9.1.tar.xz) · `1a4d394ae63d190a526cd052eb4415c156b5c5e2df37efab41a7de0b8fde2433` |
| dav1d 1.5.5 source for software AV1 decoding | [dav1d-1.5.5.tar.xz](https://download.videolan.org/pub/videolan/dav1d/1.5.5/dav1d-1.5.5.tar.xz) · `ca96b1d0ba3f01f55de7231d775892b64994ba061aaeeaaa4f662a390b3abf9e` |
| llvm-mingw 20261202 UCRT cross-toolchain | [Ubuntu x64 toolchain](https://github.com/mstorsjo/llvm-mingw/releases/download/20261202/llvm-mingw-20261202-ucrt-ubuntu-22.04-x86_64.tar.xz) · `a6e2251b0e80035795726afe6b8f5be7c095826ff28434188ce18c4b82f0802b` |

## Verified notice bundle

Ship the contents of [windows-notices.zip](windows-notices.zip) with the MSIX and make them accessible to recipients. The archive SHA-256 is `eb59b8b0d0480cf16ae2f95bf8f64f53eb2bf8e672aefe79747b15b03cb7df65`. Its `MANIFEST.tsv` maps each component, source revision or archive digest, upstream file and notice origin to the exact text in `texts/<notice_sha256>.txt`. Search the manifest by component to find the original filenames. Keep upstream notices already present inside the payload as well.

The collection retains the Python, Playwright, Node and yt-dlp entries, including the notices for their dependencies. The curl-impersonate DLL extracted from yt-dlp matched the 2.3.1 upstream Windows DLL byte for byte (SHA-256 `ae864b926b0a86bfa3b18a664407a1abb71c31a30c317d938f8c88537d044e45`). The `store/` entries identify the new media build’s FFmpeg, dav1d, MinGW-w64, compiler-rt and toolchain notices. They include file-level comments from the FFmpeg build dependencies and dav1d’s C and x86 assembly sources. The archive README credits the Independent JPEG Group.

The archive contains 1,358 manifest entries for 39 components and 898 distinct notice texts. From the checkout root, run this PowerShell check to read the archive in place and verify its members and hashes.

```powershell
$archive = Get-Item docs/windows-notices.zip -ErrorAction Stop
if ((Get-FileHash $archive.FullName -Algorithm SHA256).Hash -ne 'eb59b8b0d0480cf16ae2f95bf8f64f53eb2bf8e672aefe79747b15b03cb7df65') { throw 'Notice archive hash mismatch' }
Add-Type -AssemblyName System.IO.Compression.FileSystem
$zip = [IO.Compression.ZipFile]::OpenRead($archive.FullName)
try {
    $reader = [IO.StreamReader]::new($zip.GetEntry('MANIFEST.tsv').Open())
    try { $rows = @($reader.ReadToEnd() | ConvertFrom-Csv -Delimiter "`t") } finally { $reader.Dispose() }
    $digests = @($rows.notice_sha256 | Sort-Object -Unique)
    $expected = @('README.txt', 'MANIFEST.tsv') + @($digests | ForEach-Object { "texts/$_.txt" })
    if (Compare-Object $expected @($zip.Entries.FullName) -CaseSensitive) { throw 'Unexpected or missing archive member' }
    foreach ($digest in $digests) {
        $stream = $zip.GetEntry("texts/$digest.txt").Open()
        try { $actual = (Get-FileHash -InputStream $stream -Algorithm SHA256).Hash } finally { $stream.Dispose() }
        if ($actual -ne $digest) { throw "Notice hash mismatch for $digest" }
    }
    "$($rows.Count) manifest entries and $($digests.Count) distinct notice texts verified"
} finally { $zip.Dispose() }
```

## Python runtime and packages

Stage these files from the signed PSF x64 installation into an empty runtime directory. Its installer verified with a valid Python Software Foundation Authenticode signature. The corresponding CPython source archive has SHA-256 `143b1dddefaec3bd2e21e3b839b34a2b7fb9842272883c576420d605e9f30c63`. [CPython source archive](https://www.python.org/ftp/python/3.14.6/Python-3.14.6.tar.xz) · [Windows build configuration](https://github.com/python/cpython/tree/v3.14.6/PCbuild)

| Input | Files to stage |
| --- | --- |
| Installation root | `python.exe`, `pythonw.exe`, `python3.dll`, `python314.dll`, `vcruntime140.dll`, `vcruntime140_1.dll` and `LICENSE.txt`. Skip installer tools, headers, import libraries, documentation and `Scripts`. |
| `Lib` | Copy the standard library, excluding the top-level directories `ensurepip` (including its bundled pip wheel), `site-packages`, `idlelib`, `venv`, `turtledemo` and `test`. Omit cached bytecode throughout. |
| `DLLs` | Copy `*.dll` and `*.pyd`, omitting `_test*.pyd` and `_ctypes_test.pyd`. |
| `tcl` | Copy the runtime directories `tcl8`, `tcl8.6`, `tk8.6`, `dde1.4` and `reg1.3`, omitting `tk8.6/demos`. This leaves out `nmake`, build configuration and import libraries. |
| Python packages | Populate a new `Lib/site-packages` from the three runtime wheels in the input table. Include each package and its `.dist-info` directory. Omit the greenlet wheel's `.data` header directory and `greenlet/tests`. |

- Preserve the installed `LICENSE.txt` with the PSF license, historical licenses, Windows binary notices and bundled component terms. Preserve copyright notices and disclaimers and document any modifications. The runtime's Microsoft Distributable Code includes `vcruntime140.dll` and `vcruntime140_1.dll` (14.42.34438.0 in this install). Apply the Windows distribution conditions reproduced in the installed license to the Microsoft code, including the required protection in end-user and redistribution terms. [Python license and third-party notices](https://docs.python.org/release/3.14.6/license.html)
- Tcl and Tk reported 8.6.15. Preserve both upstream `license.terms` and notices for bundled scripts. The observed `tcl86t.dll` SHA-256 was `a308beae8555cff5ac2aff7eaf0aef40b5fe173f047e246dc49da9a4d3ef62f9`, and `tk86t.dll` was `20f4876506bce7f89e53570e64fd1dce30a64548326b45f372871c7019560df4`. [PSF Tcl/Tk binaries](https://github.com/python/cpython-bin-deps/tree/tcltk-8.6.15.0) · [Tcl source and terms](https://github.com/python/cpython-source-deps/tree/tcl-core-8.6.15.0) · [Tk source and terms](https://github.com/python/cpython-source-deps/tree/tk-8.6.15.0)
- Tcl's separate `DLLs/zlib1.dll` reports 1.3.1. Its SHA-256 `1dd27f0411ebb31bd148a61589cee254410915f1e6c37aa3ffa52fac71a5426c` matched the PSF Tcl/Tk x64 artifact. The manifest maps `psf-tcl-zlib1` to the zlib 1.3.1 LICENSE and the copyright and grant in `zlib.h`. The LICENSE also matched Tcl's `compat/zlib/LICENSE` (SHA-256 `845efc77857d485d91fb3e0b884aaa929368c717ae8186b66fe1ed2495753243`). [PSF binary](https://github.com/python/cpython-bin-deps/blob/tcltk-8.6.15.0/amd64/bin/zlib1.dll) · [Tcl's bundled zlib sources](https://github.com/python/cpython-source-deps/tree/tcl-core-8.6.15.0/compat/zlib) · [zlib 1.3.1](https://github.com/madler/zlib/tree/v1.3.1)
- The release's Windows dependency script identifies bzip2 1.0.8, libffi 3.4.4, OpenSSL 3.5.7, mpdecimal 4.0.0, SQLite 3.50.4.0, XZ 5.2.5, zlib-ng 2.2.4 and zstd 1.5.7. Collect their license texts from the matching source-deps tags alongside the standard-library notices for components vendored directly in CPython. Retain Apache 2.0 notices for OpenSSL and the applicable BSD, MIT, zlib and other component notices. [Exact external source and binary tags](https://github.com/python/cpython/blob/v3.14.6/PCbuild/get_externals.bat) · [Source releases](https://github.com/python/cpython-source-deps/tags)
- Keep the wheels' `.dist-info/licenses` directories. Playwright is Apache-2.0, truststore MIT, and greenlet MIT and PSF-2.0 (both `LICENSE` and `LICENSE.PSF`). The wheel hashes matched PyPI's published file digests. [Playwright Python source](https://github.com/microsoft/playwright-python/tree/v1.65.2) · [truststore source distribution](https://pypi.org/project/truststore/0.10.5/#files) · [greenlet source distribution](https://pypi.org/project/greenlet/3.5.6/#files)

An isolated staging check used `python314._pth` with only the staged standard library, DLLs, three wheels and app directory. Under `python.exe -B -S`, the three Python packages imported from staging, Tcl 8.6.15 loaded its staged script library, the Tk DLL loaded and its `tk.tcl` was present. Calling the staged zlib DLL returned 1.3.1. The excluded Python modules, pip wheel and developer directories were absent. With the source workflow’s media tools and browser shell installed, the staged `progress_window.py --worker` received `http://127.0.0.1:52254/watch`, selected Main feature and verified format 450. Run `2026-12-05_17-37-22_cqqvfwbi` retained the fixture HTML (`34a89f304ec704a26bc9e597a8fbc920f45085a9aa47a2ccebfd79b932b86477`) and video (`3bf662977eba47ba86bc16b03a9c1efccaee4e2c264868d2a04c0a7c8dcc6434`). Step 7 exercises the complete installed window and worker.

## Browser automation and JavaScript

The Playwright wheel contains a second runtime at `playwright/driver/node.exe` (Node.js v26.13.1, x64, SHA-256 `f5109dc868ec38703ad8f305e0aceece717cb60d4889873f434017af4e96cccb`). It matched the digest for upstream's `win-x64/node.exe`. Preserve `driver/LICENSE`, including Node's MIT grant and the notices for V8, OpenSSL, libuv, ICU and its other included components. Preserve `driver/package/LICENSE`, `NOTICE`, `ThirdPartyNotices.txt`, and every license sidecar in `driver/package/lib` with the bundled JS. The package notice credits Puppeteer. [Playwright Core source](https://github.com/microsoft/playwright/tree/v1.65.2) · [Node source including vendored dependencies](https://github.com/nodejs/node/tree/v26.13.1) · [Node release checksums](https://nodejs.org/dist/v26.13.1/SHASUMS256.txt)

Use that same executable for packaged yt-dlp. Pass `--no-js-runtimes`, followed by `--js-runtimes` and a single `node:<absolute path to playwright/driver/node.exe>` argument. On a local media input the pinned yt-dlp reported `JS runtimes: node-26.13.1`. Its embedded EJS 0.8.0 core and library also ran offline under that Node executable with the provider's `--permission -` arguments. A synthetic uppercase transform returned `FIXTURE` for `fixture`. [yt-dlp Node provider](https://github.com/yt-dlp/yt-dlp/blob/2026.11.23/yt_dlp/extractor/youtube/jsc/_builtin/node.py) · [EJS source](https://github.com/yt-dlp/ejs/tree/0.8.0)

| External component | Role and verification |
| --- | --- |
| Installed Microsoft Edge or Google Chrome | The package uses Edge first and Chrome as fallback for generic discovery. The browser vendor supplies and updates the executable. Each channel completed the Step 5 fixture with an empty Playwright browser cache. The source launcher's Vimeo path currently tries Chrome then Edge in a temporary signed-out session. |
| Source development browser | `playwright install chromium --only-shell` for 1.65.2 downloads Google Chrome for Testing headless shell 159.0.8154.6 (revision 1255), plus Playwright FFmpeg 1013 and Winldd 1007. None of these three downloads ship in the package. The shell zip hashed to `5db6a6948e6d1299ea3bc87c420d467bf343feae186a316921c930ce02056af5` and contains Google's `ABOUT` and `LICENSE.headless_shell`. [Playwright browser manifest](https://github.com/microsoft/playwright/blob/v1.65.2/packages/playwright-core/browsers.json) · [Upstream Chrome terms clarification](https://github.com/GoogleChromeLabs/chrome-for-testing/issues/21) |
| Deno for source runs | The source launcher uses yt-dlp's default Deno support. The tested upstream x64 Deno 2.9.0 zip hashed to `37e3a8e5f4ee360d08bbeec9ee07fdcaa9dcd1a39d4aeaac5807354aec557451`. Its only member, `deno.exe`, matched the installed tool (`906a1ed48c754ceb91dd2192baaec0e2226b64291b99b630fe0a0a080537def8`). It contains V8 14.9.207.2-rusty and TypeScript 6.0.3. The owner selected the existing Node runtime for the MSIX. [Deno release and MIT source](https://github.com/denoland/deno/releases/tag/v2.9.0) · [Bundled dependency lock](https://github.com/denoland/deno/blob/v2.9.0/Cargo.lock) · [Upstream binary notices issue](https://github.com/denoland/deno/issues/13515) |

## yt-dlp Windows executable

The upstream `yt-dlp.exe` is a PyInstaller one-file build. Its combined license is **GPL-3.0-or-later**, while yt-dlp's own source uses the Unlicense. Preserve the GPLv3 text, upstream LICENSE and the complete `THIRD_PARTY_LICENSES.txt`. The notice extracted from the verified executable hashed to `db2c768518669620aa36c53b70e2471e47cb61c13905a96dd16df0f5f853dd29`. [Release licensing](https://github.com/yt-dlp/yt-dlp/blob/2026.11.23/README.md#licensing) · [Corresponding notices](https://github.com/yt-dlp/yt-dlp/blob/2026.11.23/THIRD_PARTY_LICENSES.txt)

Use the [release tarball](https://github.com/yt-dlp/yt-dlp/releases/download/2026.11.23/yt-dlp.tar.gz) (upstream SHA-256 `8f757547e94c723415fd82bb5da857d8e1b24be2e34218890dfaac134907723e`) and the tagged release tree `6f73a8d1664a58cdef8c25f01ffb5ab9cf730408`. The generated version file records source commit `696c0673e9e06bf50514a11e6796644771ce330e`. Include the build scripts and corresponding sources for the bundled modules and native libraries. The x64 build log records CPython 3.14.10 with OpenSSL 3.5.9 and SQLite 3.50.4, PyInstaller 6.22.3 from yt-dlp's Windows bootloader build and hooks 2026.9. Archive the exact PyInstaller fork build, bootloader exception and hashed build requirements with the source. [Tagged source and build scripts](https://github.com/yt-dlp/yt-dlp/tree/2026.11.23) · [Windows x64 build job](https://github.com/yt-dlp/yt-dlp/actions/runs/45289671790/job/138095110011) · [Pinned Windows bootloader](https://github.com/yt-dlp/yt-dlp/blob/2026.11.23/bundle/requirements/win-x64-pyinstaller.txt)

The x64 build installed brotli 1.2.1, certifi 2026.10.23, cffi 2.1.1, charset-normalizer 3.5.2, curl-cffi 0.17.0, idna 3.20, mutagen 1.48.1, pycparser 3.12, pycryptodomex 3.24.2, requests 2.34.2, urllib3 2.8.0, websockets 17.4 and yt-dlp-ejs 0.8.0. The release lockfiles identify exact distribution hashes. Include the matching source distributions, including Mutagen's GPL source, certifi's MPL-covered files and EJS's vendored Meriyah and Astring. The archive contains the Windows curl-impersonate DLL. curl-cffi's build specifies curl-impersonate 2.3.1 and curl 8.23.0. Include that version's native dependency sources, patches and notices. [Dependency locks](https://github.com/yt-dlp/yt-dlp/tree/2026.11.23/bundle/requirements) · [curl-cffi build](https://github.com/lexiforest/curl_cffi/blob/v0.17.0/Makefile) · [curl-impersonate sources and patches](https://github.com/lexiforest/curl-impersonate/tree/v2.3.1) · [CPython 3.14.10 sources](https://github.com/python/cpython/tree/v3.14.10)

## FFmpeg and ffprobe

The Store selects two stripped Windows x64 programs built from FFmpeg 9.1. Their combined size is 27,940,864 bytes. Both report LGPL-2.1-or-later with `-L`. Video Fetch launches them as separate processes. The contributor setup uses the winget FFmpeg build, including its libx264 encoder for generating test fixtures.

| Step 7 file to stage | Bytes | SHA-256 |
| --- | ---: | --- |
| `bin/ffmpeg.exe` | 14,077,440 | `b040072ce9cf17735fa348661e2ca8ec7b21cc536e74c581976faf13839b21cd` |
| `bin/ffprobe.exe` | 13,863,424 | `8ffec3fd1e67ce3d98e0b70e882a2f7f549293b87fa932ed83c2ca2564ff782f` |

### Reproduce the Windows binaries

Run the recipe from the checkout in an Ubuntu 26.04 x86_64 shell (native or WSL). Use a **new directory on a Linux filesystem** outside any Git checkout, with a path free of spaces. The host needs Bash, coreutils, curl with trusted CA certificates, dpkg-deb, tar, xz, Python 3, Perl and standard Unix text tools. The recipe downloads its cross-compiler and build tools into that directory. It verifies each archive before extracting it, then verifies both output hashes. Three fresh builds produced the hashes above. Two used different paths and 9 and 7 parallel jobs. The third started with an empty download cache and ran the script from a Windows Git checkout with core.autocrlf=true. [Build script and input pins](../scripts/build-store-ffmpeg.sh) · [Actual version and configuration](ffmpeg-configuration.txt)

```sh
bash scripts/build-store-ffmpeg.sh "$HOME/video-fetch-ffmpeg-9.1"
```

Copy the two files from the resulting `bin/`. Retain the `downloads/` archives, the script, `ffmpeg-9.1/ffbuild/config.log`, `config.h`, `config_components.h`, the object dependencies (`*.d`) and both `*_g.map` linker maps. To rebuild offline, set `STORE_FFMPEG_CACHE` to the absolute path of the retained download directory and pass a new build directory. The recipe obtains GNU Make, NASM, Meson, Ninja, pkgconf and its runtime, and the native compiler’s musl development files from a dated Ubuntu snapshot. These tools run on the Linux host. The target compiler, assembler and build inputs are digest-pinned. [Ubuntu snapshot](https://snapshot.ubuntu.com/)

### Source and notices for these hashes

- The FFmpeg 9.1 release signature verified with fingerprint `FCF986EA15E6E293A5644F10B4322F04D67658D8`. Its tag resolves to `74e4393595cf2b5857f0da925c4e0dd74ea306e5`. Preserve the complete unmodified tarball, including the CLI, libraries, configure and makefiles, the LGPL v2.1 text, license index and original copyright notices. This software is based in part on the work of the Independent JPEG Group. [Release verification](https://ffmpeg.org/download.html#verify-releases) · [FFmpeg source](https://github.com/FFmpeg/FFmpeg/tree/74e4393595cf2b5857f0da925c4e0dd74ea306e5)
- The single external codec library is dav1d 1.5.5, linked statically for software AV1 decoding. The release tag resolves to `6c7bee685677fd997a431302be4fea8ea4017606`. Retain its complete unmodified source, Meson cross file, BSD 2-Clause license and individual source and assembly notices. Windows provides Schannel for HTTPS. The configuration enables native H.264, HEVC, VP8/VP9 and AAC, among other decoders. It omits OpenH264, rav1e, Whisper and external video encoders. Keep the original release archives and the recipe with the binaries so recipients can modify and relink the tools. [dav1d source](https://github.com/videolan/dav1d/tree/6c7bee685677fd997a431302be4fea8ea4017606) · [FFmpeg license](https://github.com/FFmpeg/FFmpeg/blob/74e4393595cf2b5857f0da925c4e0dd74ea306e5/COPYING.LGPLv2.1)
- The compiler reports Clang 23.1.7. The pinned llvm-mingw builder is `10242c0ae0aa9b25d29b26065d04165da17d1f90`. Its LLVM source is `6532c21545b74e8dbc62183785d397da73e2442e` and its MinGW-w64 source is `44440eafbd82db5accf0d0adb7ae07caf405a816`. Preserve the builder, the matching compiler-rt and MinGW-w64 sources (including headers, startup objects, CRT and UCRT import library build files) and their notices. The compiler-rt builtins linked into the pair implement stack probes and 128-bit arithmetic. The bundle includes LLVM’s license and exceptions, compiler-rt’s license and the MinGW-w64 runtime redistribution notice. Inspecting the PE imports found only Windows system DLLs and Universal CRT API sets. [Toolchain sources and build scripts](https://github.com/mstorsjo/llvm-mingw/tree/10242c0ae0aa9b25d29b26065d04165da17d1f90) · [compiler-rt](https://github.com/llvm/llvm-project/tree/6532c21545b74e8dbc62183785d397da73e2442e/compiler-rt) · [MinGW-w64](https://github.com/mingw-w64/mingw-w64/tree/44440eafbd82db5accf0d0adb7ae07caf405a816)

Publish the source and recipe alongside the versioned distribution, with the notices and directions in the package. For this static link, retain the materials recipients need to rebuild the CLI with modified libraries. Recipient terms must permit modification for their own use and reverse engineering to debug those modifications. The publisher reviews the actual codecs and distribution markets before first distribution. [LGPL v2.1, sections 4–6](https://github.com/FFmpeg/FFmpeg/blob/74e4393595cf2b5857f0da925c4e0dd74ea306e5/COPYING.LGPLv2.1) · [FFmpeg licensing and codec guidance](https://ffmpeg.org/legal.html)

### Windows runtime verification

The fixture servers generated their inputs using the contributor’s winget FFmpeg. The background worker (`progress_window.py --worker`) received the URLs below with the two new programs first on PATH and the pinned yt-dlp executable. FFprobe read each saved file and FFmpeg decoded its complete first video and audio streams with `-xerror -abort_on empty_output -map 0:V:0 -map 0:a:0 -f null -`. All three decodes exited 0. Run folders are relative to Downloads/Video Fetch.

| Input | Result with Store media tools |
| --- | --- |
| Step 5 Play fixture `http://127.0.0.1:63986/watch` | Worker selected Main feature, format `450`. Run `2026-12-05_18-11-21_pn_9ek23` saved the expected original HTML and a 70,644-byte MP4, 384×216 H.264/AAC, 2.187683 s. Video SHA-256 `3bf662977eba47ba86bc16b03a9c1efccaee4e2c264868d2a04c0a7c8dcc6434`. |
| Step 3 split-stream fixture `http://127.0.0.1:64011/separate` | Worker reported merging `520+sound-English`, then verified the 57,175-byte MP4 in `2026-12-05_18-11-34_8qctabwq`, 320×180 H.264/AAC, 2.021333 s. Video SHA-256 `c1240c826fd2914cd6ba58fd96affbf5e36cfdeadf2065bbedf19edfabe1197e`. A direct HTTP FFprobe of `/split/master.m3u8` also found both tracks. |
| Saved Mux **Big Buck Bunny - adaptive qualities** | Reopened `2026-12-05_16-43-34_vv8i5343/video.mp4`, 488,204,087 bytes, SHA-256 `5775391989fc629ee59b42b007fef7a5fe13adf4786de733b5cc628070140ce9`. FFprobe identified 1920×1080 H.264, 44.1 kHz stereo AAC and 634.589667 s. *Big Buck Bunny* © 2008 Blender Foundation, www.bigbuckbunny.org. [Sample and credit](product.md#public-sample) |

Separate 128×96, 0.75-second local clips with AV1/Opus, VP9/Opus and HEVC/AAC also probed and fully decoded on Windows with these binary hashes. Step 7 verifies the selected pair in the installed MSIX.

## Handoff to the package maintainer

In Step 7, compare the payload with the input hashes, ship the verified notices and stage the corresponding source and build scripts described above in versioned archives. If an input changes, update its provenance and notices and check its corresponding source again. Preserve recipients' rights to copy, modify and redistribute the covered programs in the package and Store terms. Make the complete matching source for yt-dlp and the LGPL media tools available by the time the binaries are distributed, with durable, no-charge download directions accessible to each recipient. Step 10 owns verification of the actual recipient terms for yt-dlp, the LGPL media tools and the Microsoft runtime, the publisher’s codec disposition, and access to matching source from the Store listing and installed notices. Record the source URLs and hashes with that MSIX version. Step 11 publishes the project's source and launch page. [GPLv3 sections 1, 4–6 and 10](https://www.gnu.org/licenses/gpl-3.0.html)
