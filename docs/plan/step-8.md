# Step 8 — Make the first download understandable and accessible

[Plan index](../../PLAN.md)

**Depends on** Step 7. **Outcome** Someone can paste a link, choose a title if prompted, follow progress, play the result and find it again.

**Scope** Give the URL field a plain-language label. Add **Open video** alongside **Open folder** after a successful download and show the actual save location. Keep the original HTML, rendered HTML and format information available under **Details**, including the original on discovery failure. Give common failures a next action. Provide a copyable support summary with the app version and failed stage, omitting full URLs, query tokens, cookies, local account paths and page contents.

**Verify** From the installed app, complete the single-video, two-title and no-media fixtures using only the keyboard. Repeat the main flow with Windows Narrator and enlarged text. Record the announced field, choices, progress and final status, the file opened by each success action, and the available HTML on failure. Use a fixture URL with a recognizable dummy token and verify the copied summary omits it.

**Implementation status, December 6, 2026**

Implemented at `cb1c5347441e18c65ed78a9ff1a9788ecca8c62a` on Windows 11 x64 build 26200 with Python 3.14.6. The Tk window exposed only 17 unnamed panes to UI Automation, so the progress window now uses standard Win32 controls through ctypes. The worker protocol, job containment and cancellation are unchanged. The checks below ran from source and from the unpacked build layout on the development host. The installed checks follow.

- **Field and controls.** A native UI Automation dump of the source window (`pyw -3 progress_window.py`, read with `tests/uia_probe.py`) listed the URL field as Edit **Paste the link to a video page or video file**, access key Alt+P, keyboard focusable. It listed named buttons **Download**, **Open video**, **Open folder**, **Copy support summary**, **Show details** and **Cancel**. The ProgressBar was named **Download progress**, and the status Text had LiveSetting 1 (polite). After a title list arrived, the dump showed a focusable ComboBox named **Choose a title** and a **Download title** button.
- **Announcements.** Dynamic Annotation sets the polite live setting on the status and transfer lines. Each change raises `EVENT_OBJECT_LIVEREGIONCHANGED`. A WinEvent hook recorded two status announcements and four transfer announcements for 101 progress updates. The transfer announcements came at 25, 50, 75 and 100 percent.
- **Keyboard runs from source.** The source window started without taking the foreground. The driver posted access-key, character, Enter and arrow messages to the window's focused control, and the window's own `IsDialogMessage` loop processed them. Run folders are under `D:\Libraries\Downloads\Video Fetch`.

| Input and keys | Announced status and focus | Result |
| --- | --- | --- |
| Alt+P, typed `http://127.0.0.1:55978/direct.mp4`, Enter | **Starting**, **Page retrieval**, **Preparing download**, **Media transfer (mp4)**, its 100% line, **FFmpeg verification**, **Verified · Download complete**. Focus moved to **Open video**. | **Saved video** showed `2026-12-06_14-30-05_b1ayogcb\video.mp4`, the path **Open video** opens. 256×144 H.264/AAC, 2.000 s. |
| Alt+P, typed `/choice`, Enter, Down, Enter | **Title selection**, then **Choose a title** with focus on the ComboBox at **Unused short**. Down selected **Selected feature [HLS master]**. Focus went to **Cancel**, then to **Open video** after **Verified · Download complete**. | `2026-12-06_14-30-12_531lfw3t\video.mp4`, 128×72 H.264/AAC, 2.187683 s. The 184-byte `page.dump` matched fixture SHA-256 `97fc64d6217f537881004522659929270657dfe45348e5e215672ccf198f9a15`. The fixture logged no request for `/unused.mp4`. |
| Alt+P, typed `http://127.0.0.1:55977/no-video?token=VF-DUMMY-TOKEN-8c41`, Enter, then Alt+Y | **Browser discovery**, then **Failed · Browser discovery. This page has no downloadable video. Choose View HTML to see what was saved.** Details opened, focus moved to **View HTML**, and **Support summary copied** was announced. | **Run folder** showed `2026-12-06_14-30-20_2bhcajjm`, with the 63-byte original `page.dump` (`No video here.`) and `rendered.dump`. **View HTML** and **View rendered HTML** were enabled. |

The copied summary omitted the token, path, query, port and profile path:

```text
Video Fetch support summary
App version: source 18dfc3748aff-dirty
Windows: 10.0.26200
Outcome: Failed
Failed stage: Browser discovery
Error code: no-media
Input type: page
Site host: 127.0.0.1
```

- **Larger text.** Fonts come from the system message font at the window's DPI and are recreated on `WM_SETTINGCHANGE` and `WM_DPICHANGED`. Layout wraps rows and grows the window. Renders with the font scaled to 225% kept every control unclipped at full width and at a 760-pixel-wide window. The Windows **Text size** setting itself was not changed.
- **Packaged layout.** Running the build command from the clean commit produced the packages below. The 16 staged app files matched the commit apart from line endings. `layout\runtime\pythonw.exe -B -m progress_window` showed the same UI Automation names plus **Notices** (Alt+I). It downloaded `http://127.0.0.1:55978/direct.mp4` to `2026-12-06_14-58-11_3z86nmyi\video.mp4`, which the bundled ffprobe read as 256×144 H.264/AAC, 2.000 s. Focus ended on **Open video**.

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\build-windows-msix.ps1 -MediaDirectory "$env:TEMP\video-fetch-store-build\bin" -OutputDirectory "$env:TEMP\vf-step8-release-cb1c534" -InputCache "$env:TEMP\vf-step7-inputs" -DevelopmentSign
```

| Artifact | Bytes | SHA-256 |
| --- | ---: | --- |
| Unsigned Store MSIX | 94,692,804 | `51bfb6538e457c91f4fc8a4e018629c90d138a27cbdf06785c698cc6c6fdd96a` |
| Development-signed MSIX | 94,607,190 | `028112c4179359fbdfb7cb3b5d88a20b95b54d4a75bf4f93a91eba69888fb2e9` |
| Development certificate | 832 | `7f01bb878199eb8ea459820c8ac13af2320ca15b40dc1feed529654cfac1f501` |

- **Regression suite.** `py -3 -m unittest discover -s tests -v` ran 228 tests in 1033.661 s. 227 passed. `test_worker_compressed_text_masters_preserve_bom_and_transcoded_member_uri` returned a child playlist once, the intermittent result recorded in Step 4. It passed three targeted reruns. The new tests cover next-action text for every error code, the token-free support summary and clipboard copy, Open video and Open folder only after verified success, Details keeping `page.dump` after a failure, keyboard Enter, arrow, Tab and retry handling, and the UI Automation names, live setting and throttled announcements.

**Installed verification, December 6, 2026**

An administrator trusted the development certificate above. The Step 7 package was removed, and the development-signed MSIX built from `cb1c534` installed as `Andremunay.VideoFetch_1.0.0.0_x64__q59hts92e5znp` with status **Ok**. Its `progress_window.py` and `win32_ui.py` matched the commit. Each run used the window opened from the installed Start entry. Keyboard input went through the desktop's keyboard input stream. Links were pasted into the field, and every action used access keys, arrows and Enter.

| Input and keys | Observed result | Opened by the action |
| --- | --- | --- |
| Alt+P, pasted `http://127.0.0.1:58254/direct.mp4`, Enter | **Verified · Download complete**. Focus moved to **Open video**. | Enter on **Open video** started VLC with `2026-12-06_15-16-27_r827ln6v\video.mp4`. Alt+F opened that run folder in File Explorer. |
| Alt+P, pasted `http://127.0.0.1:58254/choice`, Enter, Down, Enter | Focus moved to **Choose a title** at **Unused short**. Down selected **Selected feature [HLS master]**, and only `/catalog/` media was requested. **Verified · Download complete**. | **Open video** started VLC with `2026-12-06_15-17-06_c2t_li2m\video.mp4`, 128×72 H.264/AAC, 2.187683 s. |
| Alt+P, pasted `http://127.0.0.1:58251/no-video?token=VF-DUMMY-TOKEN-8c41`, Enter, Enter, Alt+Y | **Failed · Browser discovery. This page has no downloadable video. Choose View HTML to see what was saved.** Details opened with focus on **View HTML**. | Enter on **View HTML** opened the 63-byte original `page.dump` (`No video here.`) in Notepad. `rendered.dump` was also retained, in `2026-12-06_15-17-57_yyhgaepg`. |

The installed app's copied summary (repeat run `2026-12-06_15-19-39_rbvp_ith`) omitted the token, path, query, port and profile:

```text
Video Fetch support summary
App version: 1.0.0.0
Windows: 10.0.26200
Outcome: Failed
Failed stage: Browser discovery
Error code: no-media
Input type: page
Site host: 127.0.0.1
```

`tests/uia_probe.py --pid` against the installed window listed the named Edit (Alt+P), named buttons with access keys, **Download progress**, and the failure status and **Support summary copied** lines with LiveSetting 1.

With Windows Narrator running and **Text size** at 150%, the installed window reflowed the wrapped status and put **Notices** and **Cancel** on a second button row without clipping. The keyboard run of `http://127.0.0.1:58254/direct.mp4` reached **Verified · Download complete**, and Narrator's focus moved to **Open video**. Enter on it started VLC with `2026-12-06_15-25-23_yrl45sbz\video.mp4`. The listener confirmed that Narrator clearly announced the labeled URL field, the stage and transfer progress, the final status and **Open video**.

The installed failure screen showed stale pixels: buttons that had not moved yet painted over the moved **Run folder** field, cutting its path. Their positions did not overlap. `b4b5221` repaints every control after each layout pass. A source capture of the same failure was clean with the fix and showed the cut path without it.

**Review fixes and installed recheck, December 6, 2026**

Three independent reviews of `121bded` confirmed nine window defects. `6dd6965` fixes them:

- The window now scrolls when enlarged text exceeds the work area, and focus changes bring the focused control and its label into view.
- Escape in the activity log no longer closes the window.
- Minimizing no longer inflates the restored size.
- Focus that the app sets while the window is inactive now survives reactivation.
- The support summary reports the window's final result, and it is also available when the worker cannot start.
- Downloads with no known total announce their byte progress about every 10 s.
- Hidden controls are disabled, so their access keys do nothing.
- The default tests no longer touch the user's clipboard.

`py -3 -m unittest discover -s tests -v` ran 236 tests in 943.983 s: all passed, with 1 skipped (the opt-in native clipboard round trip). The follow-up review of `6dd6965` found no P0/P1 issues. Its lower-priority findings and the Tcl/Tk removal are tracked in [#16](https://github.com/andremunay/video-fetch/issues/16)–[#22](https://github.com/andremunay/video-fetch/issues/22).

The development-signed package from `6dd6965`, built with the command above into `vf-step8-release-6dd6965`, has these hashes:

| Artifact | Bytes | SHA-256 |
| --- | ---: | --- |
| Unsigned Store MSIX | 94,695,933 | `8f436333cf8302e1deaf2d6861c480edf290cb88f4c1e27115c58ddcdd2d831a` |
| Development-signed MSIX | 94,610,310 | `f7e561e02797c03565780415fab2a8cb09a59aaafc829fa9d14f59af507c07b1` |
| Development certificate | 832 | `64921fb13179abe835d840018bd7f1e6754b0015e229c70d5b2078a8aaa0b3f9` |

An administrator trusted its certificate and the package was reinstalled (status **Ok**). The following checks used the installed window with **Text size** at 150% and keyboard input only. One title-bar click first brought the window to the front.

- **Single video.** `http://127.0.0.1:58254/direct.mp4` reached **Verified · Download complete** with focus on **Open video**. Enter on it started VLC with `2026-12-06_16-31-12_d2j6e6lo\video.mp4`.
- **Two titles.** For `/choice`, Down and Enter selected the second title. The run downloaded format `140` to `2026-12-06_16-31-41_97f19pcd\video.mp4` (128×72 H.264/AAC, 2.187683 s). The fixture logged no `/unused` request.
- **No media.** `http://127.0.0.1:58251/no-video?token=VF-DUMMY-TOKEN-8c41` showed the failure and its next action, the full **Run folder** path, an intact button row, and a fully visible, focused **View HTML**. Alt+H opened the 63-byte `page.dump` in Notepad, and `rendered.dump` was retained in `2026-12-06_16-32-13_x2pvsx97`. Alt+Y copied the same token-free summary as above.
- **Escape and resizing.** With focus in the activity log, Escape left the window open. Minimizing and restoring kept the window at 736×644 (outer size, in DPI-virtualized units).
