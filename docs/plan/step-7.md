# Step 7 — Build a self-contained Windows MSIX

[Plan index](../../PLAN.md)

**Depends on** Step 6. **Outcome** Opening Video Fetch from Start launches the existing progress window on a standard Windows account without a terminal, developer tools or separate runtime installs.

**Scope** Add a versioned Windows build that produces the Store submission package from pinned inputs. Declare the tested architecture and minimum Windows version, the reserved identity, icons, desktop entry point and required capabilities. Package Python, Tcl/Tk, Python dependencies, the Playwright driver, yt-dlp, FFmpeg/ffprobe and the Playwright wheel's Node.js runtime for the YouTube path. Give yt-dlp the absolute Node executable using the flags in the [dependency inventory](../windows-dependencies.md). For generic scripted discovery, open an installed Microsoft Edge first, then Google Chrome if Edge cannot launch. Keep the signed-out Vimeo player path. If neither browser can open a scripted page, explain how to install or repair a supported browser and show the original dump. Either browser satisfies this prerequisite. Resolve bundled tools and the background worker from the installed package. Write downloads to the user’s Downloads/Video Fetch folder and scratch data to a writable location. Ship the notices from Step 6 and distribute tool updates through versioned MSIX releases.

**Verify** Build from a clean checkout and record the command, revision, package identity, version, architecture, size and checksum. Install a development-signed build on a test Windows machine with no developer runtimes, media tools on PATH or Playwright cache. Launch from Start, download the direct MP4 and Play-triggered fixtures, then cancel a second transfer. Record output paths, audio/video results and worker shutdown. Repeat scripted discovery with Edge installed, Chrome as the only supported browser, and neither browser available. Confirm Play produces the feature on either channel, and the missing-browser case retains page.dump and displays a recovery action. Run the source launcher regression suite as well.

- On the same clean machine with no external Node or Deno available, start the installed app and submit a permitted YouTube input that actually triggers a JavaScript challenge. Capture the worker-launched yt-dlp command with `--no-js-runtimes` and `--js-runtimes node:<absolute package path>`, the solver child process's executable path under `playwright/driver`, and a successful challenge result followed by a verified playable download. Record the input and selected formats. A run that skips the challenge leaves this check pending.
- From Start, open the [tested public Vimeo watch page](https://vimeo.com/222361640) in a fresh signed-out session with Chrome installed, then with only Edge available. Record the installed browser used, the master for the requested video ID, the available and selected formats and the verified output with audio and video. Confirm the run retained the original and rendered page dumps. Keep signed media tokens out of published evidence.

**Windows verification, December 5, 2026**

Implemented at `ab1b01e5f5681517b42325bfebfaa82a936d10b5`. The installed checks below ran unelevated on a Windows 11 x64 development machine, build 26200. Verification on a clean Windows installation with no developer runtimes, media tools or Playwright cache remains pending.

From a clean checkout at that revision, the following command produced the two packages. The input cache held the pinned artifacts and the media directory held the Step 6 binaries. The checkout remained clean. [Build and signing instructions](../windows-build.md)

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\build-windows-msix.ps1 -MediaDirectory "$env:TEMP\video-fetch-store-build\bin" -OutputDirectory "$env:TEMP\vf-step7-release-ab1b01e" -InputCache "$env:TEMP\vf-step7-inputs" -DevelopmentSign
```

| Artifact | Bytes | SHA-256 |
| --- | ---: | --- |
| Unsigned Store MSIX | 94,677,421 | `46e76d94450a5c1f6898ea3c08b4c61224a10d4f04a362c813cd9c710c2e2f1d` |
| Development-signed MSIX | 94,591,832 | `a812a5e5b3af7bf137cb5947e72fe3d9243e037b807b0d76b379fd050163d985` |
| Historical media-tool source archive (private, contains raw configure log) | 304,900,927 | `fa4f4edd6f5ddf3ec545641b468790ea3532966bde7f6616cd2435f66b9c07bd` |
| Versioned yt-dlp source archive | 224,921,145 | `955b6eae8eec0b7845e304a1fd2f5dd172cbe2dde1608502cc0385bbab9b0c1e` |

All 3,269 staged payload files matched both MSIX packages byte for byte. The two source archives passed ZIP integrity checks and all 54 input-manifest digest checks. Windows installed `Andremunay.VideoFetch_1.0.0.0_x64__q59hts92e5znp` with status **Ok** after the administrator trusted its matching development certificate. Shell activation of the registered Start entry `Andremunay.VideoFetch_q59hts92e5znp!VideoFetch` opened the progress window without a terminal. The temporary certificate trust was removed after testing.

| Input submitted in the Start-launched window | Observed result | Run directory under Downloads/Video Fetch |
| --- | --- | --- |
| `http://127.0.0.1:60708/direct.mp4` | Format `mp4`, 52,434 bytes, 256×144 H.264/AAC, 2.00 s. | `2026-12-05_19-08-47_te3ozuf4` |
| `http://127.0.0.1:60707/watch` | Edge opened, Play triggered the feature master, and the app selected Main feature, format `450`. Saved both dumps and the expected 70,644-byte 384×216 H.264/AAC file. | `2026-12-05_19-09-37_zmhkg7s2` |
| `http://127.0.0.1:60708/interrupt` | Clicked Cancel after visible transfer progress. Window reported cancellation and retained the original HTML and a partial download. The worker and both observed yt-dlp processes exited. | `2026-12-05_19-10-24_w7dsunvz` |
| [YouTube sample](https://www.youtube.com/watch?v=ol8Iay9O7Tk) | The worker's yt-dlp process launched the packaged Node solver. Its challenge invocation exited 0, followed by format `137+251`, 1920×1080 H.264/Opus, 34.08 s. | `2026-12-05_19-11-02_gmrjr6yt` |
| [Vimeo watch page](https://vimeo.com/222361640) | Chrome opened a fresh signed-out session. The run retained the original and rendered dumps and saved a 17,988,932-byte MP4, 1920×1080 H.264/AAC, 34.048 s. | `2026-12-05_19-12-18_y5ndavcr` |

All four completed downloads passed an independent full audio/video decode with the matching FFmpeg build. The captured YouTube command included `--no-js-runtimes` and `--js-runtimes` with the single argument `node:C:\Program Files\WindowsApps\Andremunay.VideoFetch_1.0.0.0_x64__q59hts92e5znp\runtime\Lib\site-packages\playwright\driver\node.exe`. The observed solver process ran from that exact path.

Additional checks used `Invoke-CommandInDesktopPackage` to drive the installed window and worker with the same package identity. The harness restricted PATH to Windows system directories, pointed the managed browser cache at an empty directory, and varied the browser search directories for the test process. Both browsers remained installed on the host.

- With only Chrome discoverable, the Play fixture selected format `450` and decoded successfully. With neither browser discoverable, the window offered Edge/Chrome installation or repair and enabled **View HTML**. The retained original opened and matched fixture SHA-256 `34a89f304ec704a26bc9e597a8fbc920f45085a9aa47a2ccebfd79b932b86477`. The direct MP4 still verified in that configuration.
- Both the Chrome and Edge-only signed-out Vimeo runs returned a master for video `222361640`, SHA-256 `10391cf599a5140c547b6bcb14687e631cd61c8832fbae4c150b34a7478865b3`. Its variants were 640×360, 960×540, 1280×720 and 1920×1080. Both selected `4030+audio-high-العربية`, retained both dumps and passed a full decode. The first Edge-only attempt timed out retrieving the public page. The repeat completed. The YouTube sample also verified format `137+251` with external Node and Deno absent from PATH. [Wikimedia sample credits and license](https://commons.wikimedia.org/wiki/File:Wikipedia_-_Share_the_Knowledge_(Arabic).webm)

The clean candidate passed all 211 tests with `py -3 -m unittest discover -s tests -v` in 943.381 s. An earlier run of the original 207 tests timed out once in `test_removed_control_cannot_claim_late_automatic_master`; that test passed alone and in the full clean-candidate run. After removal of the temporary signing-certificate trust, the installed Start entry reopened the Video Fetch window.

**Step 7 review verification.** On Windows 11 x64 build 26200, the revised packaged worker downloaded and decoded the Play fixture (`http://127.0.0.1:58052/watch`, format `450`) and the signed-out Vimeo sample in both Edge and Chrome. Process tracing observed renderers for each run and no `--no-sandbox` argument. Both fixture downloads also passed under the registered package identity using the revised build layout. Removing Node from a disposable layout produced the repair instruction for the YouTube sample, and `http://127.0.0.1:62734/direct.mp4` still downloaded and decoded. These were development-host checks.

The revised Windows build produced both MSIX files. Forced signing and certificate-export failures left no development package or public certificate. At that revision, staging from a fresh output directory reproduced all 861 media archive members and all 46 yt-dlp members. The current media archive excludes the raw configure log and has 860 members. Regenerate both archives for distribution using the [build instructions](../windows-build.md).
