# Video Fetch

Video Fetch saves a playable video and the original page HTML from a public, on-demand video link on Windows. Paste a page or direct media URL. For a scripted player, Video Fetch can open a temporary browser and press Play. When a page offers several titles, choose one. The app gives the master playlist to yt-dlp when available so it can select the best available video and audio. See the [release scope](docs/product.md) and [tested sites](docs/site-compatibility.md).

**[Get Video Fetch from Microsoft Store](https://apps.microsoft.com/detail/9NG9TST18H9N)** (free, Windows 11 x64, build 26200 or later). The [Video Fetch page on andremunay.com](https://andremunay.com/video-fetch) shows how to use it, a licensed example and the tested sites.

![Video Fetch on Windows after it selected Main feature and verified a local fixture download.](docs/windows-fixture.png)

## Run from source on Windows x64

1. Install [Git for Windows](https://gitforwindows.org/) and 64-bit [Python for Windows](https://www.python.org/downloads/windows/) with the Python launcher and pip. Use Python 3.10 or newer. The local fixture below was verified with Python 3.14.6.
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

4. In File Explorer, double-click **Video Fetch.cmd**. Paste the link into **Paste the link to a video page or video file** and press Enter or choose **Download**. If the page offers several titles, choose one from the list and press Enter. After **Verified · Download complete**, the window shows where the video was saved. Choose **Open video** to play it or **Open folder** to find it again. Each run gets its own folder under your Windows **Downloads → Video Fetch**.

   **Show details** offers **View HTML** for the original page (`page.dump`), **View rendered HTML** when browser discovery saved `rendered.dump`, and the selected format. The original HTML stays available when discovery fails. A failed run names the stage and a next step. Every control has an access key (hold Alt to see it), and Tab moves between them. The window works with Narrator and follows the Windows **Text size** setting.

## Build the Windows package

See the [x64 MSIX build and local installation instructions](docs/windows-build.md) for the Store package, development signing and runtime requirements. The [Store submission packet](docs/store-submission.md) lists the Partner Center entries.

## Verify a checkout

Run `py -3 tests/step5_fixture.py` from the project directory. Paste the printed local URL ending in `/watch` into the launcher. The window should automatically select **Main feature** and verify the download. In its output folder, compare `Get-FileHash page.dump -Algorithm SHA256` with the hash printed by the fixture. Run `ffprobe -v error -show_entries stream=codec_name,width,height -of compact video.mp4` to see 384×216 H.264 video and AAC audio. Stop the fixture with Ctrl+C.

Run the full suite from the project directory with `py -3 -m unittest discover -s tests -v`.

For a public example, paste the [Mux test index](https://test-streams.mux.dev/) and select **Big Buck Bunny - adaptive qualities**. *Big Buck Bunny* © 2008 Blender Foundation, www.bigbuckbunny.org, licensed under CC BY 3.0. Preserve the credits when sharing the complete film. [Film credit instructions](https://peach.blender.org/about/) · [License](https://creativecommons.org/licenses/by/3.0/)

## Support and license

Report problems in [GitHub Issues](https://github.com/andremunay/video-fetch/issues). After a run finishes, choose **Copy support summary** and paste it into the report. It lists the app version, Windows build, outcome, failed stage, error code, input type and site host name only. It leaves out the full link, query tokens, cookies, file paths and page contents. Add a public example or local fixture that reproduces the problem. Saved HTML and private page links can contain account information. The [privacy statement](docs/privacy.md) describes the app's network requests and saved files. The [Video Fetch page](https://andremunay.com/video-fetch) also links the Store listing, privacy statement and Issues.

The original Video Fetch code is available under the [MIT License](LICENSE). The [Windows dependency inventory](docs/windows-dependencies.md) identifies the separate terms for upstream components.
