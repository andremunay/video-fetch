# Step 9 — Verify the packaged first run on clean Windows

[Plan index](../../PLAN.md)

**Depends on** Steps 7 and 8 and network access for the public sample. **Outcome** A first-time user can complete a real download and recover from a failure with the release candidate.

**Scope** Test each Windows configuration claimed for release. Have someone unfamiliar with the app start from its installed Start menu entry, use the licensed example, play the file with sound, and find it again without coaching. Record where they hesitate and retest any resulting changes.

**Verify** Paste the Mux HTML index, select **Big Buck Bunny - adaptive qualities**, and record the current master, available and selected formats, decoded dimensions, duration, audio and actual video and HTML paths. Compare the file with the current master and play it through **Open video**. Repeat with the short Step 2 player served from a test host so that the clean PC needs no fixture tooling. Check a no-media page, a deliberately missing dependency in a test build, and a repeated download. Record the user-facing recovery action, retained original HTML and preservation of the first run. Triage release-affecting [known issues](../../BACKLOG.md) against these results and the advertised scope.

**Clean-machine verification, December 7, 2026**

Implemented at `a65896f591c9dba0e08337ced8678cd906d98c1f`, which adds `--host` to the Step 2, 3 and 5 fixtures and the test-only `tests/make-missing-component-msix.ps1`. The app files are unchanged from Step 8. The release claims Windows 11 x64 build 26200 or later, and that is the configuration tested.

The test PC ran Windows 11 Home x64 25H2, build 26200.8894 (registry product name "Windows 10 Home", edition Core), on an Intel Core i5-7200U with 8 GB of memory and a 1920×1080 display. Every check used `Tester`, a standard local account outside Administrators. Tester had no Playwright cache, and no FFmpeg, ffprobe, yt-dlp, Python or Deno on the machine PATH. The machine PATH did include Node.js, Git, VS Code, Docker, GitHub CLI and PowerShell 7. Edge 158.0.4370.61 and Chrome 158.0.8127.109 were installed. An administrator account was used only over SSH, to trust certificates and read results. Fixtures ran on the development PC at 192.168.0.28. A firewall rule allowed TCP 8766–8770 inbound from the test PC only, and `Test-NetConnection` from the test PC reached ports 8766 and 8767.

From a clean worktree of that revision, the command below produced the release candidate. The worktree stayed clean. The build reported identity `Andremunay.VideoFetch`, publisher `CN=8869B3D9-6401-458D-9B43-7C1F94EC80FF`, version 1.0.0.0 and architecture x64. The layout held 3,270 files.

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\build-windows-msix.ps1 -MediaDirectory "$env:TEMP\video-fetch-store-build\bin" -OutputDirectory "$env:TEMP\vf-step9-release-a65896f" -InputCache "$env:TEMP\vf-step7-inputs" -DevelopmentSign
```

| Artifact | Bytes | SHA-256 |
| --- | ---: | --- |
| Unsigned Store MSIX | 94,695,934 | `65423334e1560e96039acaa45fc0ea2b14948b63a99506fb68c5244677bb503b` |
| Development-signed MSIX | 94,610,321 | `1a3791cb46a12a57a9d75818b33308644d67f1edb56f21859b49f3b13843d22f` |
| Development certificate (thumbprint `FF149109EBA917ABE97A69173C9CEC02ADFE9B03`) | 832 | `ab0f500a7c7b22abe7c44a12c2970f0e96983d190973bbbd6578f87a8302311d` |

An administrator imported the certificate into **Local Machine → Trusted People**. Tester then ran `Add-AppxPackage`. It installed `Andremunay.VideoFetch_1.0.0.0_x64__q59hts92e5znp` for Tester only, with status **Ok** and signature kind Developer. Tester's Start apps listed **Video Fetch** as `Andremunay.VideoFetch_q59hts92e5znp!VideoFetch`. The installed app files, media tools and manifest matched the layout. Before the usability session, Tester had no `Downloads\Video Fetch` folder and the app had never run.

**First-time user.** This is the user's report. A person unfamiliar with the app opened Video Fetch from Start and started from the Mux index. They downloaded **Big Buck Bunny - adaptive qualities**, played it with sound, closed the player, then found the video again and played it. The tasks named no controls, and the user reported no hesitations, so the window needed no changes.

The tester's run folder is `C:\Users\Tester\Downloads\Video Fetch\2026-12-07_10-38-48_1m3qtz4e`. It held `page.dump` (1,879 bytes, 10:38:48) and `video.mp4` (488,204,087 bytes, 10:42:23). Tester's Recent items showed the run folder and `video.mp4` at 10:54:28. The window they opened at 10:38:04 was still showing **Verified · Download complete** at 11:01. It listed 7 titles, **Selected title: Big Buck Bunny - adaptive qualities**, format `1080` and the saved path above.

The tester's `page.dump` matched a fresh fetch of the [Mux index](https://test-streams.mux.dev/) byte for byte (SHA-256 `80c394329ce22037a32b9d0d4e8d16b1ac4f9bd692e21a5e27a9f53c491becff`, Last-Modified 11 February 2022). The video's SHA-256 was `09bb36ddb73f08c76ca0f7024c1719244137c2939c0d898ea3e12dd505afff1f`. The package's ffprobe and ffmpeg were copied to run as the administrator; both copies matched the installed files. They reported H.264 High 1920×1080 at 60 fps (634.567 s) and AAC-LC stereo at 44.1 kHz (634.183 s), in a 634.590 s MP4. A full decode exited 0.

**Public sample from Start.** Each run below opened the window through the Start entry (`explorer.exe shell:AppsFolder\…!VideoFetch`) in Tester's session. A script in that session set the URL, sent the same button and list commands a click sends, and saved the window text and screenshots. Paths are under `C:\Users\Tester\Downloads\Video Fetch`.

- **Current master.** The [Mux master](https://test-streams.mux.dev/x36xhzz/x36xhzz.m3u8) (752 bytes, SHA-256 `f6cd6ff83097063b6ba86ab6dcb739fe55eff1c8402569448b2994f8e7a455f2`) listed five variants in this order:
  - `720`: 1280×720
  - `240`: 320×184
  - `380`: 512×288
  - `480`: 848×480
  - `1080`: 1920×1080, 6,221,600 bit/s, `avc1.640028,mp4a.40.2`
- **Available formats.** The packaged yt-dlp 2026.11.23 (same bytes as the installed copy) listed formats `240`, `380`, `480`, `720` and `1080`.
- **Selection and download.** At 11:05 the window listed the same 7 titles. Choosing **Big Buck Bunny - adaptive qualities** downloaded format `1080` to `2026-12-07_11-05-53_5rjtbwwi\video.mp4` in 137.7 s. The original HTML is `page.dump` in that folder.
- **File against the master.** The `1080` media playlist has 64 segments totalling 634.567 s, which matches the video stream's 634.566667 s. The file had the same 1920×1080 H.264/AAC streams as the tester's file, and a full decode exited 0.
- **Open video and Details.** **Open video** started Media Player (`Microsoft.ZuneMusic_11.2610.5.0`), and the screenshot shows **video** playing at 0:08. **Details** showed **Selected format** `1080`. **View HTML** opened `page.dump` in Notepad, and **Open folder** opened the run folder in File Explorer. No rendered HTML was produced, since discovery was static.
- **Repeated download.** The second download had the same 488,204,087 bytes and SHA-256 as the tester's. The tester's `page.dump` and `video.mp4` kept their sizes, times and hashes at 11:09 and again at 11:28, after every other check.

**Step 2 player served from the test host.** Started with `py -3 tests/step2_fixture.py --host 192.168.0.28 --port 8766`.

- `http://192.168.0.28:8766/watch` opened **Microsoft Edge**. Play triggered the printed master `/stream/manifest?ticket=d4803ba254054297a92759247c074b6e`, which was the only candidate. Format `120` downloaded to `2026-12-07_11-10-01_lna3ebnn\video.mp4`.
  - The fixture logged two `/watch` requests, then `/frame`, `/on-load`, `/play`, the master, `/stream/low/index.m3u8`, `init.mp4` and `index0.m4s`. The transfer then requested `init.mp4` and `index0.m4s` again.
  - The video is 128×72 H.264, 1.2 s, with no audio track; the fixture generates no audio. It decoded fully.
  - `page.dump` (240 bytes) matched the printed SHA-256 `320b981bf976723bc599d2be966c5c03190e7e3635ce061c7df08d767109a9c1`. `rendered.dump` contained `data-player="playing"`.
  - **Open video** started Media Player. **View HTML** and **View rendered HTML** opened each dump in Notepad.
- **No-media page.** After 32.5 s, `http://192.168.0.28:8766/no-media` showed **Failed · Browser discovery. This page has no downloadable video. Choose View HTML to see what was saved.**
  - Details opened on its own. **View HTML** opened the retained 48-byte original (`232971c54ff969544302b9418c0573758b2c2884af1476aabe10eece104a9408`, identical to the served page) from `2026-12-07_11-14-29_b3hytl0d`.
  - `rendered.dump` was also retained. **Open folder** opened that folder.

**Step 3 fixtures.** Started with `py -3 tests/step3_fixture.py --host 192.168.0.28 --port 8767`.

- **Direct MP4.** `http://192.168.0.28:8767/direct.mp4` saved format `mp4` to `2026-12-07_11-16-05_l5x_t73_\video.mp4`. It is 52,434 bytes with SHA-256 `d8a85ff239877d42804d5ac782086f8f935f1b17612d143e0b43ea865b5e1b67`, the Step 3 bytes: 256×144 H.264 with AAC, 2.000 s. **Open video** started Media Player.
- **Cancellation.** At 11:16:48, `/interrupt` showed transfer progress, with the window, the worker `python.exe` and two packaged `yt-dlp.exe` processes running. **Cancel** at 11:16:50.9 showed **Cancelled · Media transfer (mp4)** 0.5 s later. By 11:16:55 only the window process remained, and none after the window closed.
  - The run kept `page.dump` (70 bytes, `a3af740197ee32bbf0aad066f2c5897962858ea8be72e95c8b756ecdc5064d01`) and `video.mp4.part` (1,043,671 bytes) in `2026-12-07_11-16-43_w5rhdg7b`.

**Missing dependency.** `tests/make-missing-component-msix.ps1` built `Andremunay.VideoFetch_1.0.0.0_x64-missing-ffmpeg-test-dev.msix` from the release candidate's layout. That package has 89,110,331 bytes, SHA-256 `e99ddcc79d4d9e1f5cd6ad513b26a01f422f1c1780489c8dbef9dacafaf7326d`, and its own certificate `F4CEEC99B8F5C0B6E201B91C1F28EB0E726ED9E0`. Its `bin` held only `ffprobe.exe` and `yt-dlp.exe`, and the release outputs were unchanged.

After the administrator trusted that certificate, Tester removed the release candidate and installed the test package. From Start, the Mux index listed its titles. Choosing **Big Buck Bunny - adaptive qualities** showed **Failed · Preparing download. Repair or reinstall Video Fetch from Settings > Apps.** within 0.6 s. The activity read `The packaged ffmpeg.exe is missing. Repair or reinstall Video Fetch.` After **Show details**, **View HTML** opened the retained `page.dump` (1,879 bytes, same hash as above) from `2026-12-07_11-25-50_a04wsdxr`.

Tester then reinstalled the release candidate, with status **Ok**. Its installed files again matched the layout, and `direct.mp4` from Start completed in `2026-12-07_11-27-53_5oueeo1g`.

**YouTube challenge.** [The sample](https://www.youtube.com/watch?v=ol8Iay9O7Tk) completed from Start twice, in `2026-12-07_11-17-33_udehuc0i` and `2026-12-07_11-19-11_i83mw4z6`.

- Both runs selected format `137+251` and saved `video.mkv`: 1920×1080 H.264 with Opus 48 kHz stereo, 34.08 s. Both decoded fully.
- The administrator's process trace recorded the worker's yt-dlp with `--no-js-runtimes --js-runtimes "node:C:\Program Files\WindowsApps\Andremunay.VideoFetch_1.0.0.0_x64__q59hts92e5znp\runtime\Lib\site-packages\playwright\driver\node.exe"`.
- In the second run, yt-dlp started that packaged `node.exe` twice: once briefly, then as the solver with `--permission -`. Both exited 0, and the download continued. The machine-wide `C:\Program Files\nodejs` remained on PATH but was not used.

**Signed-out Vimeo.** From Start, the [tested watch page](https://vimeo.com/222361640) opened a signed-out **Google Chrome** player window.

- The run selected `4030+audio-high-العربية` and saved `2026-12-07_11-20-15_cbjcjhvf\video.mp4`: 17,988,932 bytes, 1920×1080 H.264 with AAC, 34.048 s. It decoded fully and kept both dumps.
- The master's SHA-256 was `10391cf599a5140c547b6bcb14687e631cd61c8832fbae4c150b34a7478865b3`, as in Step 7. Its variants were 640×360, 960×540, 1280×720 and 1920×1080.

**Browser order (harness check).** These runs followed the Step 7 method. Tester ran the installed window and worker through `Invoke-CommandInDesktopPackage`, under the package identity. The harness limited PATH to Windows directories and pointed `PLAYWRIGHT_BROWSERS_PATH` at an empty folder. It also pointed the Program Files and LocalAppData browser search paths at an empty folder. Both browsers stayed installed.

- **Default order.** `/watch` opened **Microsoft Edge**.
- **Chrome only.** `/watch` opened **Google Chrome**.
  - Both runs selected format `120` and saved identical 10,066-byte videos (`e2104bbed9450912949158d4002a8f038bf4c1000ead087e2b3b6f1b4969425b`). Both decoded fully.
- **Neither browser.** The window showed **Failed · Browser discovery. Install or repair Microsoft Edge or Google Chrome, then try again.** It reported error code `browser-missing`, enabled **View HTML**, and kept the 240-byte original.
- **Direct MP4, neither browser.** `direct.mp4` with neither browser still produced the Step 3 bytes.
- **Vimeo, Edge only.** With only Edge discoverable, Vimeo opened **Microsoft Edge**. It returned the same master and saved identical video bytes to `2026-12-07_11-23-02_l62j36dm`.

**Regression suite.** At that revision, `py -3 -m unittest discover -s tests -v` ran 240 tests in 963.739 s. All passed, with 1 skipped (the opt-in native clipboard round trip). An earlier run of the same command, launched from a background Git Bash shell, reported errors in two tests. Both were Ctrl+C tests that send a console control event to a new console: `test_ctrl_c_cancels_browser_scan_and_joins_discovery_thread` and `test_ctrl_c_with_temporarily_blocked_cli_output`. Each timed out at 20 s. Both passed when rerun alone from PowerShell and in the complete PowerShell run.

**Known-issue triage.** The checks above found no defect. The items below are grouped against these results and the advertised scope.

- **Closed by this evidence.** [#11](https://github.com/andremunay/video-fetch/issues/11): the Step 7 clean-machine checks.
- **Release-affecting, not app behavior.** [#7](https://github.com/andremunay/video-fetch/issues/7) (SDK redistributables inside yt-dlp), [#12](https://github.com/andremunay/video-fetch/issues/12) (GNU Make source handoff) and [#13](https://github.com/andremunay/video-fetch/issues/13) (media build records) concern distribution and source obligations. Resolve them before Step 10 submits binaries.
- **Not reproduced on this machine.** [#16](https://github.com/andremunay/video-fetch/issues/16), [#17](https://github.com/andremunay/video-fetch/issues/17) and [#19](https://github.com/andremunay/video-fetch/issues/19) depend on a 1366-pixel work area, 225% text or reading earlier Activity text with Narrator. They were not reproduced at 1920×1080 and remain accessibility deferrals.
- **Outside the tested scope.** [#8](https://github.com/andremunay/video-fetch/issues/8) (VVC) and [#9](https://github.com/andremunay/video-fetch/issues/9) (HTTP CONNECT proxies) cover media and networks outside the tested samples. Mention proxy networks as a known limitation if they stay deferred.
- **Not release-blocking.** [#14](https://github.com/andremunay/video-fetch/issues/14), [#18](https://github.com/andremunay/video-fetch/issues/18), [#20](https://github.com/andremunay/video-fetch/issues/20), [#21](https://github.com/andremunay/video-fetch/issues/21) and [#22](https://github.com/andremunay/video-fetch/issues/22) affect development workflow, rare failures, the support summary or package size.
- **Backlog VF-001 to VF-017.** These are discovery edge cases for unusual players, service workers and playlist forms. None appeared with the advertised samples, and they remain post-release work.

**Limits.** One machine and one edition were tested. Windows 11 Pro and other hardware were not. The test PC kept system-wide Node.js, Git, VS Code, Docker, VLC and Visual Studio, and two other local accounts. The packaged yt-dlp ignored Node.js on the PATH, but its presence was not removed.

The window was driven by commands to its controls rather than by mouse and keyboard; Step 8 covers keyboard and Narrator use. Sound in the downloaded film was confirmed only by the human tester. Media Player's window title does not name the file. **Open video** passes the saved path shown in the window.

After the checks, both test-only certificates (`FF149109EBA917ABE97A69173C9CEC02ADFE9B03` and `F4CEEC99B8F5C0B6E201B91C1F28EB0E726ED9E0`) were removed from **Trusted People**, leaving it empty, and the test scripts and tool copies were deleted. The release candidate stays installed for Tester with status **Ok**.

**Review fixes.** `4f7d778` changed only test tooling, after the runs above. On a non-loopback host the Step 3 mirror now accepts the media ticket, because that mirror is same-origin there. The missing-component script also refuses an output folder inside the release folder. The laptop runs used `a65896f` and did not exercise either path: they covered Step 3 `direct.mp4` and `/interrupt` only, and wrote the test package outside the release folder. On the development PC at `4f7d778`, the Step 3 `/watch` page served on `localhost` saved the expected 70,644-byte video through `video_fetch.run`, where `a65896f` had returned HTTP 403. The fixture-host, Windows build, filter regression and Step 3 regression tests passed. Lower-priority fixture and script findings are tracked in [#24](https://github.com/andremunay/video-fetch/issues/24)–[#27](https://github.com/andremunay/video-fetch/issues/27).
