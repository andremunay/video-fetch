# First release

Double-click the Windows launcher, paste one HTTP(S) page URL, and see progress followed by the paths to the saved video and HTML dump. A single-video page should need no further input. Use ordinary code for every decision. Proposed scope is public, on-demand video, including HLS and direct MP4. Authenticated sessions, DRM, live recording and batch downloads are outside the initial acceptance suite.

On Windows, install the Python dependencies from the project folder with `py -3 -m pip install -r requirements.txt`. Video Fetch uses the Windows certificate store for page and media requests. For generic scripted players, install Chromium with `py -3 -m playwright install chromium --only-shell`. Vimeo discovery uses installed Chrome or Microsoft Edge. The Windows package uses an installed browser for generic scripted pages as well. It tries Edge first, then Chrome. If neither opens, it retains the original HTML and shows how to install or repair a supported browser. Static pages and direct media can proceed without a browser when they supply a usable source.

On macOS, Video Fetch is a notarized app for Apple silicon, downloaded as a `.dmg` from andremunay.com and the GitHub Release. It is signed with the owner's Developer ID and is not in the Mac App Store. It bundles the same downloader and media tools, validates HTTPS with the macOS trust store, and uses installed Chrome, then Edge, for scripted pages. If neither opens, it keeps the original HTML and shows which browser to install. Users update the app by downloading the new version.

## What to save and how to find the video

For an HTML page, save the original response body after HTTP content decoding as page.dump in the run's output folder. Preserve it even if discovery fails. Use the final response URL and document base when resolving relative links. Look for media sources in markup and player configuration. A direct media URL can proceed straight to the downloader.

If a YouTube watch page has no static source, pass its single-video watch URL to yt-dlp's YouTube extractor. Keep yt-dlp and its supported JavaScript runtime current. The official Windows yt-dlp executable includes the extractor's challenge scripts and enables Deno by default for source runs. The Windows package enables the Node.js executable bundled in the Playwright wheel for yt-dlp. [yt-dlp runtime setup](https://github.com/yt-dlp/yt-dlp/wiki/EJS)

For individual Facebook, Instagram, X, TikTok, LinkedIn, Bilibili and Dailymotion posts, save the HTML and give the post URL to yt-dlp. Its site extractor identifies the title and evaluates complete formats, including separate audio and video tracks. For native Reddit posts, look for the matching post's HLS master in the page or its public embed. For Vimeo, open the watch page in a temporary signed-out Chrome or Edge window using Playwright and read the HLS master published for that video. Save the rendered HTML separately. If the browser cannot supply a master, try the published player with yt-dlp. [Test pages and observed results](site-compatibility.md)

For other inconclusive pages, open the page in a browser with request observation active before navigation. Allow scripts to run, inspect player frames, and activate a recognizable Play control if necessary. Save the rendered page separately as rendered.dump. The original and rendered HTML answer different questions. A player can request an HLS playlist while exposing only a blob URL in the document. Inspect media responses as well as the DOM, recognize manifest content even without a filename suffix, and bound the wait for discovery.

Deduplicate sources belonging to the same video and prefer its master playlist over an individual rendition or segment. Carry over required playback context for the selected origin. If several unrelated videos remain plausible, show a labeled choice and download only the selected one. If no source is found, show the stage that failed and the available dump path.

## Quality and outputs

Use yt-dlp's best available video and audio under its quality ordering, allowing separate streams and combined formats. Use FFmpeg for merging when required and retain source quality. Record selected format identifiers and output path. A successful run has a finished playable file, including sound when supplied. Proposed default destination is a fresh folder per run under the user's Downloads/Video Fetch directory on both Windows and macOS. Repeated runs preserve earlier files.

## Public sample

The Mux test index links to multiple titles. Select **Big Buck Bunny - adaptive qualities** for the static-page test. Its master playlist advertised five variants when inspected on November 30, 2026, with a maximum resolution of 1920×1080. Re-read the manifest when testing. The separate 480p link is a rendition of the same movie. [Mux HTML test page](https://test-streams.mux.dev/) · [Adaptive master playlist](https://test-streams.mux.dev/x36xhzz/x36xhzz.m3u8)

Big Buck Bunny © 2008 Blender Foundation, www.bigbuckbunny.org. The film is licensed under CC BY 3.0. Retain attribution and preserve the credits when sharing the complete film. [Blender license and credit instructions](https://peach.blender.org/about/) · [License](https://creativecommons.org/licenses/by/3.0/)

Use a short locally generated clip in a controlled player for the Play-triggered case. The Mux index establishes static discovery and public interoperability. A local player makes timing and expected request behavior independently testable.
