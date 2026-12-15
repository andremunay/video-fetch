# Video Fetch privacy

Last updated December 15, 2026. This page covers Video Fetch 1.2.0.0 for Windows from Microsoft Store and for Mac, and both run from this repository. Earlier versions saved each run in its own folder with the page's HTML, as described under [Earlier versions](#earlier-versions). Updating doesn't change or delete those folders.

Video Fetch runs on your computer. It has no account, advertising or telemetry, and it sends nothing to its publisher. The publisher receives information only when you choose to send it, for example in a [GitHub issue](https://github.com/andremunay/video-fetch/issues).

## Network requests

Video Fetch connects only to the sites needed for the link you paste.

- **The page.** Video Fetch requests the link you paste and follows its redirects. It then requests the media and playlists that the page names. Those sites receive your IP address, the requested addresses and a browser-like user agent, as with any download.
- **Scripted pages.** When a page loads its player with scripts, Video Fetch opens Microsoft Edge or Google Chrome, already installed on your computer, with a new temporary profile. On Windows it tries Edge first; on a Mac it tries Chrome first. It doesn't use your browser profile, so your sign-ins, cookies and history are neither used nor changed. The browser loads the page, its scripts and anything they request, including advertising and analytics on that page. The browser can also make its own requests, as described by its vendor. Vimeo pages open in a visible browser window. Other pages open without a window. When run from the repository instead of the installed package, Video Fetch opens other scripted pages in Playwright's Chromium headless shell instead of Edge or Chrome. Vimeo pages still use Chrome or Edge.
- **yt-dlp.** Video Fetch gives the selected video's link, or the page link for supported sites such as YouTube, to the bundled yt-dlp. yt-dlp requests the page, its video information and the media from that site.
- **Certificates.** Video Fetch checks HTTPS connections with the Windows certificate store, or on a Mac with the macOS trust settings in Keychain. Windows or macOS may contact Microsoft, Apple or a certificate authority to update certificates or check revocation, as they do for other apps.

Video Fetch doesn't contact the publisher, Microsoft, Apple or any other service on its own. It doesn't check for updates; Microsoft Store does that on Windows. On a Mac, check [the Video Fetch page](https://andremunay.com/video-fetch) for a newer version. When you first open the Mac app, macOS checks its notarization with Apple, as it does for other downloaded apps.

Cookies that a site sets during a run are used only for that run. Video Fetch doesn't save them.

## Files saved on your computer

Video Fetch 1.2.0.0 for Windows and Mac, Video Fetch 1.1.1.0 for Mac, and Video Fetch run from this repository save only the finished video, in the **Video Fetch** folder inside your Downloads folder. The video is named after the video's title, for example `Big Buck Bunny.mp4`. A new video never replaces an earlier one: a name already in use gets ` (2)`, ` (3)` and so on. Video Fetch reads the page you paste in memory to find the video and its title. It doesn't save the page's HTML.

While a run is in progress, the download is kept in a hidden folder whose name starts with `.video-fetch-`, inside **Video Fetch**. When the video is verified, Video Fetch moves it to its name and deletes the hidden folder. It also deletes the hidden folder when a run fails or is cancelled, or when you close the window. If one is left behind, for example after a power cut, the next run deletes it once it is more than a day old. A run marks its hidden folder as its own while it runs, so Video Fetch never deletes the folder of a run that is still going, or a folder it didn't make.

While a run is in progress, Video Fetch and the browser it opens keep working files, including the temporary browser profile, in your temporary folder (on a Mac, the folder named by `$TMPDIR`). Video Fetch tries to delete them when the run ends. If **Activity** shows `Could not clean` and a folder name, you can delete that folder yourself. yt-dlp may also keep a small cache of site data, such as YouTube player code, in the `.cache\yt-dlp` folder of your Windows user profile, or `~/.cache/yt-dlp` on a Mac.

Video Fetch keeps no history, settings or logs. The **Activity** list disappears when you close the window.

Links can contain account information. If you paste a private or signed-in link, its address can include names, email addresses, session tokens or other details.

## Support summary

After a run, **Copy support summary** copies a short text to the clipboard. Nothing is sent. The summary lists the app version, Windows build or macOS version, outcome, failed stage, error code, input type and the site's host name. It leaves out the full link, query tokens, cookies, file paths and page contents. You decide whether to paste it into a report.

## Delete your data

- To delete a download, delete the video in **Downloads → Video Fetch**, or the whole **Video Fetch** folder.
- To remove the yt-dlp cache, delete `.cache\yt-dlp` in your user profile folder, or `~/.cache/yt-dlp` on a Mac, if it exists.
- Uninstalling Video Fetch from **Settings → Apps** removes the app. On a Mac, drag **Video Fetch** from **Applications** to the Trash. Your saved videos stay in Downloads until you delete them.
- On a Mac, the Downloads permission you gave Video Fetch is listed in **System Settings → Privacy & Security → Files & Folders**, where you can turn it off.

## Earlier versions

Video Fetch 1.0.0.0 for Windows and 1.1.0.0 for Mac created a new folder for each run under **Downloads → Video Fetch**, named with the date, time and a random suffix. Besides the video (`video.mp4` or another video file), the folder can contain `page.dump`, the original HTML of the page you pasted, and `rendered.dump` and `rendered-retry.dump`, the page as the browser rendered it. An unfinished download leaves files ending in `.part`. For a private or signed-in link, these files can include names, email addresses, session tokens or other details from that page. Updating to 1.2.0.0, or uninstalling Video Fetch, leaves these folders in place. Check them before you share them, and delete the run folder to delete them.

## Contact

Ask questions about this page or report a problem in [GitHub Issues](https://github.com/andremunay/video-fetch/issues). Don't post private links or personal information there. If a page or video is private, describe the problem without it, or use a [public example](product.md#public-sample).
