# Step 14 — Verify the first update and ongoing support

[Plan index](../../PLAN.md)

**Depends on** Steps 12, 13 and 15, which adds the sites this release ships. **Outcome** Existing Windows and Mac users can receive a tested fix and keep their saved videos.

**Scope** Document how to refresh pinned downloader or browser components on both platforms, update their notices, and rerun the short fixtures and licensed sample on each. For Windows, increment the MSIX version under the same identity and submit release notes to the Store. For macOS, increment the app version under the same bundle identifier, sign, notarize and staple the new `.dmg`, and replace the download on andremunay.com and the GitHub Release. Tag the source once for both builds. Give users plain-language instructions for checking for updates (Microsoft Store on Windows, the andremunay.com page on a Mac) and for reporting a problem with the support summary.

**Verify** For the first maintenance release, start each platform with the previous version installed and a completed run in Downloads. On Windows, apply the update through the Store. On the Mac, download the new `.dmg` from andremunay.com and replace the app in Applications. On each, record both versions, reopen the earlier video, and complete a new download. On Windows, where 1.0.0.0 kept `page.dump` beside the video, also confirm that the earlier HTML is still there and opens. Uninstall through Windows Settings, and on the Mac move the app from Applications to the Trash. Confirm the app is removed and the user’s saved files still open. Record the observed results against the release tag.
