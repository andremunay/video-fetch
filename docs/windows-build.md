# Build Video Fetch for Windows x64

The package targets Windows 11 x64 build 26200 or later. Start opens the Tk progress window under the current user's account. Each run writes to the Windows Downloads known folder and uses the user's temporary directory for the worker, browser profile and downloader metadata. Generic scripted discovery uses installed Edge first, then Chrome. Vimeo uses a fresh signed-out Chrome window first, then Edge. Choose **Notices** in the installed window to open the component notices, project license and source inventory.

## Build a version

Use a Windows x64 checkout with Git, Windows PowerShell 5.1 or later, curl.exe and the Windows 10.0.26100.0 SDK x64 packaging and signing tools. Rebuild FFmpeg and ffprobe with the [pinned Linux recipe](windows-dependencies.md#reproduce-the-windows-binaries), or use its retained, hash-matching `bin` directory. In a clean checkout run the following command, substituting that directory and a new or empty output directory.

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\build-windows-msix.ps1 `
    -MediaDirectory C:\build\ffmpeg-9.1\bin -OutputDirectory C:\build\video-fetch-1.0.0.0 -DevelopmentSign
```

The script verifies each downloaded file by SHA-256 before use. It extracts the four PSF Windows Installer packages as an administrative image and runs its Python to stage the runtime. The four MSIs match the core, executable, standard library and Tcl/Tk payloads inside the [inventoried PSF installer](windows-dependencies.md). Each wheel, the included Node executable, yt-dlp, both media tools and the Step 6 notices have pinned hashes. Supply `-InputCache <directory>` to reuse verified input files. An empty cache needs network access to the pinned URLs.

The build retains the unpacked `layout` and an unsigned `Andremunay.VideoFetch_1.0.0.0_x64.msix` for Store submission. The manifest sets the reserved identity and requests `runFullTrust` for the existing desktop window, child processes and reads/writes in the user's Downloads folder. The package version in `packaging/windows/AppxManifest.xml` names the outputs. Update the version, verified inputs, notices and matching sources together when shipping a new tool version.

## Test the installed package

`-DevelopmentSign` also writes a `-dev.msix` and its public `-dev.cer`, then removes the temporary signing key. The signer matches the reserved publisher. On a designated test machine, an administrator can import that public certificate into **Local Machine → Trusted People**. From the standard test account, double-click the matching development MSIX, install it and open **Video Fetch** from Start. For production distribution, submit the unsigned MSIX to Partner Center for Store signing.

To diagnose the unpacked payload, run `layout\runtime\pythonw.exe -B -m progress_window` from PowerShell. This exercises the packaged runtime paths. Start activation, package identity, deployability and file-system access under an installed identity need an installed test. Use the fixture inputs and browser scenarios in [Step 7](../PLAN.md#step-7---build-a-self-contained-windows-msix). Record the checkout revision and the SHA-256 of each tested package. Development signing uses a fresh certificate per build.

Before distributing binaries, stage and verify the matching versioned source archives and the recipient's source directions listed in the [Windows dependency inventory](windows-dependencies.md#handoff-to-the-package-maintainer).
