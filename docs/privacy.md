# Video Fetch privacy

Last updated December 10, 2026. This page covers Video Fetch 1.0.0.0 for Windows from Microsoft Store, Video Fetch 1.1.0.0 for Mac, and both run from this repository.

Video Fetch runs on your computer. It has no account, advertising or telemetry, and it sends nothing to its publisher. The publisher receives information only when you choose to send it, for example in a [GitHub issue](https://github.com/andremunay/video-fetch/issues).

## Network requests

Video Fetch connects only to the sites needed for the link you paste.

- **The page.** Video Fetch requests the link you paste and follows its redirects. It then requests the media and playlists that the page names. Those sites receive your IP address, the requested addresses and a browser-like user agent, as with any download.
- **Scripted pages.** When a page loads its player with scripts, Video Fetch opens Microsoft Edge or Google Chrome, already installed on your computer, with a new temporary profile. On Windows it tries Edge first; on a Mac it tries Chrome first. It doesn't use your browser profile, so your sign-ins, cookies and history are neither used nor changed. The browser loads the page, its scripts and anything they request, including advertising and analytics on that page. The browser can also make its own requests, as described by its vendor. Vimeo pages open in a visible browser window. Other pages open without a window. When run from the repository instead of the installed package, Video Fetch opens other scripted pages in Playwright's Chromium headless shell instead of Edge or Chrome. Vimeo pages still use Chrome or Edge.
- **yt-dlp.** Video Fetch gives the selected video's link, or the page link for supported sites such as YouTube, to the bundled yt-dlp. yt-dlp requests the page, its video information and the media from that site.
- **Certificates.** Video Fetch checks HTTPS connections with the Windows certificate store, or on a Mac with the macOS trust settings in Keychain. Windows or macOS may contact Microsoft, Apple or a certificate authority to update certificates or check revocation, as they do for other apps.

Video Fetch doesn't contact the publisher, Microsoft, Apple or any other service on its own. It doesn't check for updates; Microsoft Store does that on Windows. On a Mac, check [the Video Fetch page](https://andremunay.com/video-fetch) for a newer version. When you first open the Mac app, macOS checks its notarization with Apple, as it does for other downloaded apps.

Cookies that a site sets during a run are used only for that run. Video Fetch doesn't save them in the run folder.

## Files saved on your computer

Each run creates a new folder under your Downloads folder, in **Video Fetch**, named with the date, time and a random suffix. Earlier runs are kept. The folder can contain:

- `page.dump`: the original HTML of the page you pasted, as the site sent it
- `rendered.dump` and `rendered-retry.dump`: the page as the browser rendered it, for scripted pages
- `video.mp4` or another video file: the downloaded video
- files ending in `.part`: an unfinished download, if a run was cancelled or failed

While a run is in progress, Video Fetch and the browser it opens keep working files, including the temporary browser profile, in your temporary folder (on a Mac, the folder named by `$TMPDIR`). Video Fetch tries to delete them when the run ends. If **Activity** shows `Could not clean` and a folder name, you can delete that folder yourself. yt-dlp may also keep a small cache of site data, such as YouTube player code, in the `.cache\yt-dlp` folder of your Windows user profile, or `~/.cache/yt-dlp` on a Mac.

Video Fetch keeps no history, settings or logs. The **Activity** list disappears when you close the window.

Saved HTML and links can contain account information. If you paste a private or signed-in link, its address, `page.dump` and `rendered.dump` can include names, email addresses, session tokens or other details from that page. Check these files before you share them.

## Support summary

After a run, **Copy support summary** copies a short text to the clipboard. Nothing is sent. The summary lists the app version, Windows build or macOS version, outcome, failed stage, error code, input type and the site's host name. It leaves out the full link, query tokens, cookies, file paths and page contents. You decide whether to paste it into a report.

## Delete your data

- To delete a download, delete its run folder under **Downloads → Video Fetch**, or the whole **Video Fetch** folder.
- To remove the yt-dlp cache, delete `.cache\yt-dlp` in your user profile folder, or `~/.cache/yt-dlp` on a Mac, if it exists.
- Uninstalling Video Fetch from **Settings → Apps** removes the app. On a Mac, drag **Video Fetch** from **Applications** to the Trash. Your saved videos and HTML stay in Downloads until you delete them.
- On a Mac, the Downloads permission you gave Video Fetch is listed in **System Settings → Privacy & Security → Files & Folders**, where you can turn it off.

## Contact

Ask questions about this page or report a problem in [GitHub Issues](https://github.com/andremunay/video-fetch/issues). Don't post private links, saved HTML or personal information there. If a page or video is private, describe the problem without it, or use a [public example](product.md#public-sample).
