# Video Fetch

Video Fetch saves a playable video from a public, on-demand video link on Windows and macOS. Paste a page or direct media URL. For a scripted player, Video Fetch can open a temporary browser and press Play. When a page offers several titles, choose one. The app gives the master playlist to yt-dlp when available so it can select the best available video and audio. See the [release scope](docs/product.md) and [tested sites](docs/site-compatibility.md).

**[Get Video Fetch from Microsoft Store](https://apps.microsoft.com/detail/9NG9TST18H9N)** (free, Windows 11 x64, build 26200 or later). The [Video Fetch page on andremunay.com](https://andremunay.com/video-fetch) shows how to use it, a licensed example and the tested sites.

**Download Video Fetch for Mac** (free, Apple silicon, macOS 13.5 or later; tested on macOS 27.2.1): `Video-Fetch-1.2.0.0-macOS-arm64.dmg` from the [v1.2.0.0 release](https://github.com/andremunay/video-fetch/releases/tag/v1.2.0.0) or the [Video Fetch page](https://andremunay.com/video-fetch). Open the disk image and drag **Video Fetch** to **Applications**. The app is signed with the publisher's Developer ID and notarized by Apple. The first time you open it, macOS asks to confirm that you want to open an app downloaded from the internet, and the first download asks for access to your Downloads folder. Video Fetch for Mac uses Google Chrome or Microsoft Edge, already installed, for scripted pages.

![Video Fetch on Windows after it selected Main feature and verified a local fixture download.](docs/windows-fixture.png)

## Getting updates

- **Windows.** Microsoft Store updates Video Fetch for you. To check now, open Microsoft Store, choose **Library**, then **Get updates**.
- **Mac.** Video Fetch doesn't update itself. Check the [Video Fetch page](https://andremunay.com/video-fetch) for a newer version. To update, quit Video Fetch, download the new disk image, open it and drag **Video Fetch** to **Applications**, replacing the old app.

Updating keeps the videos you saved. Version 1.0.0.0 for Windows and 1.1.0.0 for Mac saved each download in a dated folder with a copy of the page (`page.dump`). Those folders stay in **Downloads → Video Fetch** after an update, and after you uninstall the app, until you delete them. The [release notes](docs/release-notes-v1.2.0.0.md) list what changed in 1.2.0.0.

## Report a problem

1. After the run that went wrong, choose **Copy support summary** in the Video Fetch window.
2. Open a new [GitHub issue](https://github.com/andremunay/video-fetch/issues) and paste the summary.
3. Say what you expected and what happened. If you can, add a public link that shows the problem.

The summary lists the app version, your Windows build or macOS version, the outcome, the stage that failed, an error code, the input type and the site's host name only. It leaves out the full link, cookies, file paths and page contents. Don't post links to private pages or videos; they can contain account details.

## Run from source on Windows x64

1. Install [Git for Windows](https://gitforwindows.org/) and 64-bit [Python for Windows](https://www.python.org/downloads/windows/) with the Python launcher and pip. Use Python 3.10 or newer. The local fixture below was verified with Python 3.14.11.
2. Install yt-dlp, FFmpeg (including ffprobe), and Deno. In PowerShell with Windows Package Manager, run the following commands. For Vimeo, have Microsoft Edge or Google Chrome installed.

   ```powershell
   winget install --exact --id yt-dlp.yt-dlp
   winget install --exact --id yt-dlp.FFmpeg
   winget install --exact --id DenoLand.Deno
   ```

3. Open a new PowerShell window so the tools are on PATH. Clone the project and install its Python dependencies and matching browser shell for the same interpreter the launcher uses.

   ```powershell
   git clone https://github.com/andremunay/video-fetch.git
   cd video-fetch
   py -3 -m pip install -r requirements.txt
   py -3 -m playwright install chromium --only-shell
   ```

4. In File Explorer, double-click **Video Fetch.cmd**. Paste the link into **Paste the link to a video page or video file** and press Enter or choose **Download**. If the page offers several titles, choose one from the list and press Enter. After **Verified · Download complete**, the window shows where the video was saved. Choose **Open video** to play it or **Open folder** to show it in File Explorer. Videos are saved in your Windows **Downloads → Video Fetch**, named after their title. A new video never replaces an earlier one; a name already in use gets ` (2)`.

   **Show details** shows the selected format. Video Fetch saves only the video, never the page's HTML. A failed run names the stage and a next step and leaves nothing in the folder. Every control has an access key (hold Alt to see it), and Tab moves between them. The window works with Narrator and follows the Windows **Text size** setting.

## Run from source on a Mac

1. Install Python 3.10 or newer from [python.org](https://www.python.org/downloads/macos/) and Git (`xcode-select --install`). The checks below used CPython 3.14.11 on an Apple silicon Mac with macOS 27.2.1.
2. Put FFmpeg with ffprobe on PATH, for example with [Homebrew](https://brew.sh/): `brew install ffmpeg`. The local fixtures need an FFmpeg with the libx264 encoder, which Homebrew's build includes. For Vimeo pages and YouTube's JavaScript challenges, install Google Chrome or Microsoft Edge and Deno (`brew install deno`).
3. In Terminal, clone the project and install its Python dependencies, yt-dlp and the browser shell into a virtual environment.

   ```sh
   git clone https://github.com/andremunay/video-fetch.git
   cd video-fetch
   python3 -m venv .venv
   .venv/bin/python -m pip install -r requirements.txt yt-dlp
   .venv/bin/python -m playwright install chromium --only-shell
   ```

4. Run `PATH="$PWD/.venv/bin:$PATH" .venv/bin/python mac_window.py`. The window works as described for Windows. Press Return to start, Tab and Shift-Tab to move between controls, Space to press a button and Escape to cancel. **Open video** uses Finder's default app, and **Open folder** shows the video in Finder. Videos are saved in **Downloads → Video Fetch**. Because Terminal starts the window, macOS asks whether Terminal may use Downloads.

Run the suite with `.venv/bin/python -m unittest discover -s tests -v`. Tests that need Windows are skipped.

## Build the Windows package

See the [x64 MSIX build and local installation instructions](docs/windows-build.md) for the Store package, development signing and runtime requirements. The [Store submission packet](docs/store-submission.md) lists the Partner Center entries.

## Build the Mac app

See [Build Video Fetch for macOS](docs/macos-build.md) for the pinned build, Developer ID signing, notarization and the hardened-runtime entitlement. The [macOS dependency inventory](docs/macos-dependencies.md) lists every component and its license.

## Verify a checkout

Run `py -3 tests/step5_fixture.py` from the project directory. Paste the printed local URL ending in `/watch` into the launcher. The window should automatically select **Main feature**, verify the download and show where it was saved. In **Downloads → Video Fetch**, run `ffprobe -v error -show_entries stream=codec_name,width,height -of compact "Feature with a pre-roll.mp4"` (the file takes the page title) to see 384×216 H.264 video and AAC audio. Stop the fixture with Ctrl+C.

Run the full suite from the project directory with `py -3 -m unittest discover -s tests -v`.

For a public example, paste the [Mux test index](https://test-streams.mux.dev/) and select **Big Buck Bunny - adaptive qualities**. *Big Buck Bunny* © 2008 Blender Foundation, www.bigbuckbunny.org, licensed under CC BY 3.0. Preserve the credits when sharing the complete film. [Film credit instructions](https://peach.blender.org/about/) · [License](https://creativecommons.org/licenses/by/3.0/)

## Support and license

Report problems in [GitHub Issues](https://github.com/andremunay/video-fetch/issues), with the support summary, as described in [Report a problem](#report-a-problem). Add a public example or local fixture that reproduces the problem. The [privacy statement](docs/privacy.md) describes the app's network requests and saved files. The [Video Fetch page](https://andremunay.com/video-fetch) also links the Store listing, privacy statement and Issues.

The original Video Fetch code is available under the [MIT License](LICENSE). The [Windows](docs/windows-dependencies.md) and [macOS](docs/macos-dependencies.md) dependency inventories identify the separate terms for upstream components.
