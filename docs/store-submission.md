# Microsoft Store submission for Video Fetch 1.0.0.0

This packet lists what to enter in Partner Center for the first submission of Video Fetch, field by field. For the 1.2.0.0 update, see [Update to 1.2.0.0](#update-to-1200). Owner decisions are marked **Decision** with their date. Microsoft Learn pages were read on December 7, 2026. [Step 10](plan/step-10.md) records the package, archives and checks.

| Identity | Value |
| --- | --- |
| Package name | `Andremunay.VideoFetch` |
| Publisher | `CN=8869B3D9-6401-458D-9B43-7C1F94EC80FF` |
| Store product ID | `9NG9TST18H9N` |
| Package | Unsigned `Andremunay.VideoFetch_1.0.0.0_x64.msix`, version 1.0.0.0, x64 |

## Listing copy and third-party sites

Store policy 10.1 requires metadata that accurately describes the product and its limitations. Policy 11.2 requires every name, logo and other content in the product and its metadata to be original, licensed or otherwise permitted. Video Fetch works with some popular video sites, but naming them or showing their content in the listing invites trademark and copyright questions and suggests an endorsement that doesn't exist. The copy below leads with the licensed sample and generic public pages. It names no third-party video service. Keep later edits consistent with that, and keep site examples in the repository's [tested sites](site-compatibility.md). [Microsoft Store Policies 7.20](https://learn.microsoft.com/en-us/windows/apps/publish/store-policies)

## Store listing (English, United States)

Limits are from [Add and edit Store listing info](https://learn.microsoft.com/en-us/windows/apps/publish/publish-your-app/msix/add-and-edit-store-listing-info) and [Add additional information](https://learn.microsoft.com/en-us/windows/apps/publish/publish-your-app/msix/add-additional-information). Microsoft recommends no URLs or HTML in the description.

**Product name.** Video Fetch

**Description** (required, up to 10,000 characters of plain text):

```text
Video Fetch saves a playable copy of a public, on-demand video. Paste the link to a video page or a video file and choose Download.

Video Fetch keeps the page's original HTML, finds the video's playlist or file, and lets the bundled yt-dlp choose the best available video and audio. When the video and audio arrive separately, the bundled FFmpeg joins them. Video Fetch checks the finished file before it reports success.

Some pages load their player with scripts. For these, Video Fetch opens Microsoft Edge or Google Chrome, already installed on your PC, in a temporary session and can press Play to find the video. When a page offers several titles, choose one from the list.

Each download gets its own folder under Downloads > Video Fetch, so earlier downloads stay where they are. After a download, choose Open video to play it or Open folder to find it. Show details lists the selected format and opens the saved HTML.

To try it, use a public test page that links the licensed short film Big Buck Bunny (c) 2008 Blender Foundation, www.bigbuckbunny.org, CC BY 3.0.

Video Fetch is for videos you are allowed to download. It doesn't download DRM-protected video, video that needs a sign-in or many links at once. Live streams aren't supported. Some sites block downloads or change how their pages work. Networks that require an HTTP proxy for HTTPS connections aren't supported yet.

Video Fetch has no account, ads or telemetry. Its own code is open source under the MIT License. Bundled components keep their own licenses, listed under Notices in the app.
```

**What's new in this version.** Leave blank for the first submission.

**Product features** (up to 20, 200 characters each; enter without bullets):

1. Save a playable copy from a public video page or video file link
2. Let yt-dlp choose the best available video and audio the source offers
3. Keep the page's original HTML next to the video
4. Find videos in scripted players with your installed Edge or Chrome
5. Choose a title when a page offers several videos
6. Save each download in its own folder under Downloads
7. Open the video or its folder when the download finishes
8. Copy a support summary that leaves out links, file paths and page contents
9. Use it with the keyboard, Narrator and larger Windows text
10. No account, ads or telemetry

**Screenshots** (Desktop; PNG, 1366 × 768 or larger, up to 10, 50 MB each; captions up to 200 characters). [App screenshots and images](https://learn.microsoft.com/en-us/windows/apps/publish/publish-your-app/msix/screenshots-and-images)

| File | Caption |
| --- | --- |
| [`store/video-fetch-download-complete.png`](store/video-fetch-download-complete.png) | Verified and saved: the licensed film Big Buck Bunny at 1920×1080, ready to open. Big Buck Bunny (c) 2008 Blender Foundation, www.bigbuckbunny.org, CC BY 3.0. |

It is a 1366 × 768 screen capture of the real window, with its visible frame sized to 1366 × 768. It was first taken from the Step 10 build layout and retaken from the 1.2.0.0 build layout for the [update](#update-to-1200). Gray boxes cover the local Downloads path prefix. The PNG files hold only image chunks. Add more screenshots only of the real app, for example the local fixture with **Show details** open.

**Decision (owner, December 7, 2026).** Upload only this screenshot. A title-list capture of the Mux page would show the names of other test streams, including a broadcaster's, so it is left out under policy 11.2.

**Store logos, trailers.** Optional. The package's logos are used if none are uploaded.

**Short description** (recommended; up to 1,000 characters, 270 shown in some views):

```text
Paste a link to a public video page or video file. Video Fetch saves the best available playable copy and the page's original HTML in your Downloads folder.
```

**Additional system requirements** (up to 11 items each, 200 characters):

- Minimum: Windows 11 x64, build 26200 or later
- Minimum: Microsoft Edge or Google Chrome installed, for pages that load their player with scripts
- Minimum: Internet connection and free space in Downloads for the videos you save

**Keywords** (up to 7, 40 characters each): video downloader, save video, download video, HLS, m3u8, MP4, video link. Don't use other products' names. Store policy 10.1.3 forbids other product titles in search terms.

**Copyright and trademark info** (up to 200 characters; this text is 164):

```text
Copyright (c) 2026 andremunay. Not affiliated with or endorsed by Microsoft, Google, Blender Foundation, FFmpeg or yt-dlp. Third-party names belong to their owners.
```

**Additional license terms.** Paste the terms in [Microsoft Store license terms](store-license-terms.md#terms-to-paste). They replace the Standard Application License Terms, which conflict with the GPL and LGPL rights for yt-dlp and the media tools. See that page's owner decisions.

**Developed by.** andremunay

## Properties

**Category.** Utilities + tools. Secondary category: Photo + video. [Categories](https://learn.microsoft.com/en-us/windows/apps/publish/publish-your-app/msix/categories-and-subcategories)

**Privacy policy.** Answer **Yes** to whether the app accesses, collects or transmits personal information. It sends the pasted link to the site and saves page HTML that can include personal information, and Store policy 10.5.1 says Win32 products must always have a privacy policy. Privacy policy URL: `https://github.com/andremunay/video-fetch/blob/main/docs/privacy.md`. The repository must be public before submission. [Privacy policy and support info](https://learn.microsoft.com/en-us/windows/apps/publish/publish-your-app/msix/support-info)

**Website.** Leave blank. **Decision (owner, December 7, 2026):** leave it blank for the first submission. **Decision (owner, December 10, 2026):** do not enter `https://andremunay.com/video-fetch`. That page names the tested video sites, which the listing copy avoids (see [Listing copy and third-party sites](#listing-copy-and-third-party-sites)). See the [Step 11 record](plan/step-11.md).

**Support contact info.** `https://github.com/andremunay/video-fetch/issues`

**Display mode, product declarations, system requirements checkboxes.** Leave the hardware boxes unchecked. Video Fetch needs no touch, pen, camera or other special hardware. Check only declarations that apply. The app doesn't target children, doesn't use accessibility APIs for other apps and doesn't depend on a Microsoft account. [App properties](https://learn.microsoft.com/en-us/windows/apps/publish/publish-your-app/msix/enter-app-properties)

## Pricing and availability

**Pricing.** Free. No trial, add-ons or in-app purchases.

**Visibility.** Public audience, discoverable in the Store. Hold publication until the source release is public; see the checks below.

**Markets.** All markets, per the decision below.

**Codec and market disposition.** **Decision (owner, December 7, 2026):** distribute the media tools as built, in all markets, with no rebuild. This is the publisher's business decision, not a legal opinion. It is recorded before first distribution, as the [dependency inventory](windows-dependencies.md#source-and-notices-for-these-hashes) requires. The facts:

- The bundled `ffmpeg.exe` and `ffprobe.exe` are FFmpeg 9.1 built from source with FFmpeg's native decoders for H.264, HEVC, VP8, VP9, MPEG-4 Part 2, MPEG-1/2 video, MJPEG, Theora and FLV, dav1d for AV1, and audio decoders for AAC, AC-3, E-AC-3, ALAC, FLAC, Opus, Vorbis, MP3, MP2 and PCM. The only encoders are FFmpeg's native AAC, 16-bit PCM and the internal frame wrapper. External encoders such as libx264 and OpenH264 are left out. [Actual configuration](ffmpeg-configuration.txt)
- Video Fetch uses them to join, remux and check downloaded files. Its yt-dlp options request no re-encoding, but the AAC encoder ships in `ffmpeg.exe`.
- FFmpeg's legal page notes that some of its codecs may be covered by patents in some countries and leaves the assessment to each distributor. Several formats above, including H.264, HEVC and AAC, have active patent licensing programs. [FFmpeg legal](https://ffmpeg.org/legal.html)
- Options: distribute in all markets as built; restrict markets; or rebuild without specific decoders and the AAC encoder. A rebuild changes the media hashes, notices and source archives and needs Step 9 rechecks.

## Age ratings

Complete the IARC questionnaire in Partner Center. The question wording appears only there, so answer each one from these facts. [Age ratings](https://learn.microsoft.com/en-us/windows/apps/publish/publish-your-app/msix/age-ratings)

- **Category.** A utility app, not a game, store, social network or streaming service.
- **Content in the app.** No violence, blood, sexual content, nudity, profanity, drugs, alcohol, tobacco, gambling or fear themes. The window shows only text and standard controls.
- **User interaction.** No chat, messaging, user accounts, user-generated content shared with others, or sharing of the user's location.
- **Purchases.** None.
- **Internet content.** Answer **Yes** to unrestricted internet access or web browsing. The user can enter any URL. Video Fetch loads that page, can show it in a browser window for Vimeo, and saves whatever video the user selects. It doesn't filter content by age.

Store policy 11.11.3 asks products that provide web-based content possibly suited to a higher rating to offer a content filter or sign-in opt-in. Video Fetch has neither, so the answer above may produce a higher age rating. Accept that rating rather than understate the access.

## Packages

Upload the unsigned `Andremunay.VideoFetch_1.0.0.0_x64.msix` from the Step 10 build. Microsoft signs it. Don't upload the `-dev.msix` or `-dev.cer`. The manifest targets `Windows.Desktop` 10.0.26200.0 and declares only `runFullTrust`.

## Submission options

### Restricted capability: runFullTrust

Partner Center asks why each restricted capability is needed. Enter:

```text
Video Fetch is a desktop (Win32) app packaged as MSIX. Its entry point is runtime\pythonw.exe with EntryPoint Windows.FullTrustApplication, so the package requires runFullTrust to install and run. The app shows a standard Win32 window. For each download it starts bundled child processes from its package (python.exe as a background worker, yt-dlp.exe, ffmpeg.exe, ffprobe.exe and Playwright's node.exe) and, for pages with scripted players, launches the user's installed Microsoft Edge or Google Chrome through Playwright with a temporary profile. It writes each download to a new folder under the user's Downloads\Video Fetch and uses the user's temporary folder for working files. It declares no other capabilities, installs no services or drivers, and does not run at startup.
```

[Restricted capabilities](https://learn.microsoft.com/en-us/windows/apps/publish/publish-your-app/msix/manage-submission-options#restricted-capabilities) · [runFullTrust](https://learn.microsoft.com/en-us/windows/apps/package-and-deploy/app-capability-declarations)

### Notes for certification

Learn gives no length limit for this field. Enter the date of submission in place of `<date>`.

```text
<date>. No account or sign-in is needed. Testing needs an internet connection.

1. Open Video Fetch from Start.
2. In "Paste the link to a video page or video file", enter https://test-streams.mux.dev/ and press Enter.
3. The page lists several test titles. In "Choose a title", select "Big Buck Bunny - adaptive qualities" and choose "Download title".
4. Expected: progress through page retrieval, preparing download and transfer, then "Verified · Download complete". The selected format is 1080: 1920x1080 H.264 video with stereo AAC audio, about 488 MB and 10 min 34 s. The video is saved as Downloads\Video Fetch\<date and time folder>\video.mp4, shown under "Saved video". "Open video" plays it in the default player. "Open folder" opens the run folder. "Show details" > "View HTML" opens the saved original page (page.dump).
5. "Notices" opens the license and notice folder, including SOURCE.txt with the source download directions for the bundled GPL and LGPL programs.

Big Buck Bunny (c) 2008 Blender Foundation, www.bigbuckbunny.org, licensed under CC BY 3.0.

Pages that load their player with scripts use the installed Microsoft Edge (or Google Chrome); the sample above doesn't need a browser. The runFullTrust explanation is in the restricted capability section.
```

**Publishing hold.** Choose **Don't publish this submission until I select Publish now**, so the source release and the listing's license terms can be checked before anyone can install the app.

## Source availability

Finish these steps before uploading the package to Partner Center. Certification reviewers are the first recipients of the binaries, so the source must already be public when they receive the MSIX.

1. Make the repository public and create the GitHub Release `v1.0.0.0` at `https://github.com/andremunay/video-fetch/releases/tag/v1.0.0.0` from the commit the MSIX was built from.
2. Attach `Video-Fetch-1.0.0.0-x64-media-tools-sources.zip` and `Video-Fetch-1.0.0.0-x64-yt-dlp-sources.zip`, staged by `scripts/stage-windows-sources.py` from that commit. Never attach the media build directory or its `ffbuild/config.log`.
3. List each archive's size and SHA-256 in the release notes, as `SOURCE.txt` in the package says, and in [Step 10](plan/step-10.md). The tag stays on the build commit, whose `PLAN.md` may predate the final hashes. So the notes must name themselves, and the commit that records the final hashes, as the authoritative record.
4. In a signed-out browser, open the release page, download both archives, compare their hashes and run `py -3 scripts/stage-windows-sources.py --output <folder> --verify-only` from a checkout of the tag.

The package's `Notices\SOURCE.txt`, the license terms and this repository give the same release URL and the [GitHub Issues](https://github.com/andremunay/video-fetch/issues) fallback.

## As submitted, December 8, 2026

Submission 1 used this packet's listing text, screenshot, caption, keywords and license terms unchanged. The differences are below. [Step 10](plan/step-10.md) records the certification result, the live listing and the Store install.

- **Order.** The repository was made public, and Release `v1.0.0.0` was published and verified signed out, before the MSIX was uploaded.
- **System requirements.** Partner Center offered no free-text field for additional system requirements, so none was entered. The package's `Windows.Desktop` 10.0.26200.0 minimum sets the supported Windows version.
- **Subcategory.** Left blank. Utilities + tools offered only Backup + manage and File managers, and neither fits.
- **Support info.** Partner Center's support-info block, which the EU Digital Services Act requires, was set to different details than the account's, with only the GitHub Issues URL. The listing shows no email, address or phone.
- **Defaults kept.** Customers can install to alternate drives, OneDrive backups are allowed, and Microsoft decides future device families.
- **Age rating.** Online content: Yes. The four content questions cover only content the seller creates, and were answered No. Web browsing: Yes. IARC returned 3+, ESRB Everyone, PEGI 3 and USK Everyone, each with **Unrestricted Internet**.
- **runFullTrust.** The justification field allows 500 characters, so this shorter text was entered (471 characters):

```text
Video Fetch is a Win32 desktop app packaged as MSIX. Its entry point is runtime\pythonw.exe (Windows.FullTrustApplication), so it needs runFullTrust. For each download it runs bundled tools from its package (python.exe worker, yt-dlp.exe, ffmpeg.exe, ffprobe.exe, Playwright's node.exe) and may launch the installed Edge or Chrome with a temporary profile. It writes to Downloads\Video Fetch and the temp folder. No other capabilities, services, drivers or startup tasks.
```

- **Certification notes.** These went on the product's **Additional testing information** page rather than in the submission, with the date `December 8, 2026 (UTC)`.

## Update to 1.2.0.0

This section lists what changes in Partner Center for the first update, version 1.2.0.0. Create a new submission for the existing product. Everything not listed here stays as submitted on December 8, 2026. [Step 14](plan/step-14.md) records the package and its checks.

| Identity | Value |
| --- | --- |
| Package name | `Andremunay.VideoFetch` (unchanged) |
| Publisher | `CN=8869B3D9-6401-458D-9B43-7C1F94EC80FF` (unchanged) |
| Package | Unsigned `Andremunay.VideoFetch_1.2.0.0_x64.msix`, version 1.2.0.0, x64 |

**Order.** Publish the GitHub Release `v1.2.0.0` with the three source archives and verify it signed out, as in [Source availability](#source-availability), before uploading the package. The license terms and `SOURCE.txt` in the package name that release.

**Packages.** Upload the unsigned 1.2.0.0 MSIX built from the tagged commit. Partner Center replaces 1.0.0.0 with it. Don't upload the `-dev.msix` or `-dev.cer`.

**What's new in this version** (up to 1,500 characters; this text is 626 characters):

```text
Video Fetch now downloads from eleven more public video sites. When a post has several videos, choose which one to save.

Video Fetch now saves only the video, never the page's HTML. Videos are saved directly in Downloads > Video Fetch, named after their title, and a new video never replaces an earlier one. Open folder selects the video in File Explorer. A failed or cancelled download leaves nothing behind.

Folders and page copies saved by the earlier version stay where they are. Delete them yourself when you no longer need them.

This version also updates the bundled yt-dlp, Playwright and Python, and has a new icon.
```

**Description.** 1.0.0.0's description says that Video Fetch keeps the page's original HTML, saves each download in its own folder and opens the saved HTML. None of that is true from 1.2.0.0. Store policy 10.1 requires accurate metadata, so replace the description with:

```text
Video Fetch saves a playable copy of a public, on-demand video. Paste the link to a video page or a video file and choose Download.

Video Fetch reads the page to find the video's playlist or file and lets the bundled yt-dlp choose the best available video and audio. When the video and audio arrive separately, the bundled FFmpeg joins them. Video Fetch checks the finished file before it reports success. It saves only the video, never the page itself.

Some pages load their player with scripts. For these, Video Fetch opens Microsoft Edge or Google Chrome, already installed on your PC, in a temporary session and can press Play to find the video. When a page offers several titles, choose one from the list.

Videos are saved in Downloads > Video Fetch, named after their title. A new video never replaces an earlier one. After a download, choose Open video to play it or Open folder to find it. Show details lists the selected format.

To try it, use a public test page that links the licensed short film Big Buck Bunny (c) 2008 Blender Foundation, www.bigbuckbunny.org, CC BY 3.0.

Video Fetch is for videos you are allowed to download. It doesn't download DRM-protected video, video that needs a sign-in or many links at once. Live streams aren't supported. Some sites block downloads or change how their pages work. Networks that require an HTTP proxy for HTTPS connections aren't supported yet.

Video Fetch has no account, ads or telemetry. Its own code is open source under the MIT License. Bundled components keep their own licenses, listed under Notices in the app.
```

**Short description.** Replace it with:

```text
Paste a link to a public video page or video file. Video Fetch saves the best available playable copy in your Downloads folder, named after the video's title.
```

**Product features.** Replace features 3 and 6 with:

3. Save only the video, never the page itself
6. Name each video after its title, without replacing earlier downloads

**Screenshots.** Replace the screenshot with the retaken [`store/video-fetch-download-complete.png`](store/video-fetch-download-complete.png), with the same caption: "Verified and saved: the licensed film Big Buck Bunny at 1920×1080, ready to open. Big Buck Bunny (c) 2008 Blender Foundation, www.bigbuckbunny.org, CC BY 3.0." The earlier capture showed a saved HTML line, a dated folder's `video.mp4` and version 1.0.0.0. The new one is a 1366 × 768 capture of the real 1.2.0.0 window, made as described under [Screenshots](#store-listing-english-united-states) from the unpacked 1.2.0.0 build layout, and shows the video saved as `Video Fetch\Big Buck Bunny - adaptive qualities.mp4`.

**Privacy policy.** Keep **Yes** and the same URL. The app still sends the pasted link to the site, and the earlier version's saved HTML stays on users' PCs. The [privacy statement](privacy.md) covers 1.2.0.0 and earlier versions.

**Additional license terms.** Replace the pasted text with the [current terms](store-license-terms.md#terms-to-paste). Two sections change: section 2 no longer lists Tcl/Tk, which 1.2.0.0 doesn't ship, and section 5 names the `v1.2.0.0` release.

**Notes for certification.** Replace step 4 of the [earlier notes](#notes-for-certification) with:

```text
4. Expected: progress through page retrieval, preparing download and transfer, then "Verified · Download complete". The selected format is 1080: 1920x1080 H.264 video with stereo AAC audio, about 488 MB and 10 min 34 s. The video is saved as Downloads\Video Fetch\Big Buck Bunny - adaptive qualities.mp4, shown under "Saved video". "Open video" plays it in the default player. "Open folder" opens File Explorer with the video selected.
```

**runFullTrust.** Keep the justification as submitted. It says the app writes to `Downloads\Video Fetch`, which is still true.

**Publishing hold.** Choose **Don't publish this submission until I select Publish now**, then publish once the release and the listing have been checked.
