# Microsoft Store license terms for Video Fetch

This page holds the recipient-facing terms for the Partner Center **Additional license terms** field of Video Fetch 1.2.0.0 x64. The 1.0.0.0 terms differed in two places: section 2 also listed Tcl/Tk, which 1.2.0.0 no longer ships, and section 5 named the `v1.0.0.0` release. Replace the pasted text when submitting 1.2.0.0. The maintainer notes after the terms explain the choices. They are not legal advice, and the conclusions below are the maintainer's reading rather than settled law.

## Owner decisions

- **Microsoft runtime files inside yt-dlp.** `yt-dlp.exe` is licensed as a whole under GPL-3.0-or-later and carries Microsoft's Universal C Runtime and Visual C++ runtime files. The Windows SDK requires terms that protect those files at least as much as the SDK license. GPLv3 forbids further restrictions on the covered work. Section 6 of the terms applies Microsoft's conditions only to the Microsoft files and states that it limits no right in any other component. This relies on reading those files as system libraries outside the GPL-covered work, as upstream yt-dlp distributes them. No source states that reading for this exact case. **Decision (owner, December 7, 2026):** accepted, matching how upstream yt-dlp distributes the same files. [Microsoft runtime inside yt-dlp](windows-dependencies.md#microsoft-runtime-inside-yt-dlp)
- **Paste the text, not a link.** Partner Center accepts up to 10,000 characters of plain text, or a single URL shown as a link. The text below is 5,065 characters, and a test keeps it under the limit. Pasting it works before the repository is public. A link to this page would also show the notes below. **Decision (owner, December 7, 2026):** paste the text.
- **Owner obligations outside these terms.** The SDK also requires the publisher to indemnify Microsoft against claims about the program's distribution or use, and to show a valid copyright notice on the program. The window shows `Video Fetch 1.2.0.0 · Copyright © 2026 andremunay` beside the **Activity** label. `SOURCE.txt` in the package commits to keeping the source archives available for as long as this version is distributed and for at least three years after. **Decision (owner, December 7, 2026):** the publisher accepts both commitments.

## Terms to paste

Paste everything inside the block into **Store listings → Additional license terms**. Keep the line breaks.

```text
VIDEO FETCH LICENSE TERMS

These terms are an agreement between you and andremunay, the publisher of Video Fetch. They are the complete license terms for Video Fetch from Microsoft Store and apply instead of the Microsoft Store Standard Application License Terms. Microsoft is not a party to them.

1. VIDEO FETCH'S OWN CODE. The original Video Fetch code is licensed under the MIT License:

MIT License

Copyright (c) 2026 andremunay

Permission is hereby granted, free of charge, to any person obtaining a copy of this software and associated documentation files (the "Software"), to deal in the Software without restriction, including without limitation the rights to use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies of the Software, and to permit persons to whom the Software is furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.

2. BUNDLED COMPONENTS. Video Fetch includes separately licensed components, including Python, Playwright with Node.js, yt-dlp, FFmpeg and ffprobe. Each component is governed by its own license, not by section 1. Choose Notices in the Video Fetch window to open their license and notice texts. The list is also at https://github.com/andremunay/video-fetch/blob/main/docs/windows-dependencies.md. If these terms conflict with a component's license, that license governs the component.

3. YT-DLP. yt-dlp.exe is licensed as a whole under the GNU General Public License, version 3 or later. You may copy, modify and redistribute it under that license. Nothing in these terms limits those rights.

4. FFMPEG AND FFPROBE. ffmpeg.exe and ffprobe.exe are licensed under the GNU Lesser General Public License, version 2.1 or later. You may copy, modify and redistribute them under that license. You may also modify the FFmpeg libraries, relink ffmpeg.exe and ffprobe.exe with modified libraries, and reverse engineer them to debug such modifications. Nothing in these terms limits those rights.

5. SOURCE CODE. The complete corresponding source for yt-dlp, ffmpeg.exe and ffprobe.exe, with the build scripts used for this version, is available at no charge from https://github.com/andremunay/video-fetch/releases/tag/v1.2.0.0. SOURCE.txt in the Notices folder gives the directions. If a download does not work, ask at https://github.com/andremunay/video-fetch/issues.

6. MICROSOFT RUNTIME FILES. Video Fetch includes Microsoft runtime files: vcruntime140.dll and vcruntime140_1.dll with Python, and the Universal C Runtime and Visual C++ runtime files inside yt-dlp.exe. Microsoft licenses these files to the publisher. They are not covered by the MIT License, the GPL or the LGPL, and this section limits no right in any other component. For those Microsoft files only:
(a) use them only as part of the program that contains them, on Microsoft Windows;
(b) do not alter any copyright, trademark or patent notice in them;
(c) do not reverse engineer, decompile or disassemble them, except to the extent applicable law expressly permits despite this limitation;
(d) if you distribute them, do so only as part of a program that adds significant primary functionality to them, only to run on Microsoft Windows, and under terms that protect them at least as much as this section; do not use Microsoft's trademarks in your program's name or in a way that suggests it comes from or is endorsed by Microsoft; and do not include them in malicious, deceptive or unlawful programs;
(e) Microsoft and its suppliers keep all rights in them not expressly granted, provide them "as is", and are not liable for any damages related to them, to the extent applicable law permits.

7. USE. You may install and use Video Fetch on any number of your Windows devices. Use it only for video you are allowed to download, and follow the terms of the sites you use it with.

8. NO WARRANTY. Video Fetch is provided "as is", without warranty of any kind. To the extent applicable law permits, the publisher, Microsoft and the component authors give no express warranties or conditions, exclude implied warranties of merchantability, fitness for a particular purpose and non-infringement, and are not liable for any damages arising from Video Fetch. Your local laws may give you rights that these terms cannot change.

9. SUPPORT AND PRIVACY. The publisher, not Microsoft, provides support at https://github.com/andremunay/video-fetch/issues. The privacy statement is at https://github.com/andremunay/video-fetch/blob/main/docs/privacy.md.
```

## Maintainer notes

These notes record why the terms read as they do. Microsoft Learn pages were read on December 7, 2026.

### What Partner Center does with the field

- Partner Center says to leave **Additional license terms** blank to license the app under the **Standard Application License Terms**, and to enter terms there if yours differ. A single URL is shown as a link. Up to 10,000 characters of text are shown as plain text. The page doesn't say where on the listing the terms appear. [Add additional information for MSIX app (updated August 24, 2026)](https://learn.microsoft.com/en-us/windows/apps/publish/publish-your-app/msix/add-additional-information)
- The App Developer Agreement (version 8.11, published March 17, 2026) says the publisher, not Microsoft, licenses the app to customers. If the publisher provides no terms, the Standard Application License Terms apply. A publisher's own license must give download and usage rights no more restrictive than Microsoft's Usage Rules. The agreement also makes the publisher responsible for FOSS license compliance, including source availability. [App Developer Agreement](https://go.microsoft.com/fwlink/?linkid=528905) · [Usage Rules](https://go.microsoft.com/fwlink/p/?LinkId=723143)
- The Standard Application License Terms apply "unless the application comes with separate terms, in which case those terms apply." They forbid reverse engineering, publishing the application for others to copy and transferring it. Those limits conflict with GPL and LGPL rights, so Video Fetch can't rely on them. Partner Center calls the field "additional", so the text says it applies instead of the standard terms, and it stands alone if a reader combines the two. [Standard Application License Terms](https://www.microsoft.com/store/standard-application-license-terms)
- Microsoft's Usage Rules let a customer install an app on up to 10 Windows devices. Section 7 allows any number, which is less restrictive.

### Component terms

- **MIT.** Section 1 reproduces [LICENSE](../LICENSE) unchanged.
- **yt-dlp.** GPLv3 section 10 forbids further restrictions on the rights it grants. Sections 3 and 5 restate those rights and the source location without adding conditions. [GPLv3](https://www.gnu.org/licenses/gpl-3.0.html)
- **FFmpeg and ffprobe.** LGPL v2.1 section 6 requires terms that permit modification for the customer's own use and reverse engineering to debug such modifications. Section 4 grants that directly. [LGPL v2.1, sections 4–6](https://github.com/FFmpeg/FFmpeg/blob/74e4393595cf2b5857f0da925c4e0dd74ea306e5/COPYING.LGPLv2.1)
- **Microsoft runtime files.** The Windows SDK license, as summarized in [Microsoft runtime inside yt-dlp](windows-dependencies.md#microsoft-runtime-inside-yt-dlp), requires distributors and end users to agree to terms that protect the Distributable Code at least as much as the SDK license. Its restrictions cover notices, trademarks, other platforms and malicious programs, and its scope terms forbid reverse engineering. The CPython Windows license imposes the same notice, trademark, platform and malicious-program conditions on `vcruntime140.dll` and `vcruntime140_1.dll`, and says they apply only to the Microsoft code, not to Python. Section 6 mirrors those conditions and limits them to the Microsoft files.

### Why section 6 should not conflict with the GPL or LGPL

- The Universal C Runtime is part of Windows 10 and later, and Windows loads its own copy even when a program carries one. GPLv3 excludes System Libraries from Corresponding Source. The maintainer reads the bundled copy as a system library that yt-dlp's authors don't license under the GPL. On that reading, conditions on those files don't restrict rights in the GPL-covered work.
- The SDK forbids distributing the source of Distributable Code under an Excluded License. Video Fetch distributes only Microsoft's unmodified object code, and the source archives contain no Microsoft runtime source.
- `ffmpeg.exe` and `ffprobe.exe` contain no Microsoft runtime files. They import the Universal C Runtime from Windows. The LGPL reverse-engineering right therefore doesn't meet the restriction in section 6(c).
- `vcruntime140.dll` and `vcruntime140_1.dll` ship beside PSF-licensed Python under Microsoft's Distributable Code conditions, as reproduced in the Python license. Neither is a copyleft license.

### Where recipients see the terms

- **Store listing.** Partner Center shows the pasted text as the listing's license terms. Record the exact location on the live listing after publication in Step 10.
- **Installed package.** **Notices** opens the folder with `Video-Fetch-LICENSE.txt`, `SOURCE.txt`, the component texts and the inventory. The window shows the copyright line at all times.
