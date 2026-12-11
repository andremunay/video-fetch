"""Start the bundled yt-dlp so it validates HTTPS with the macOS trust store.

The Windows package runs the upstream yt-dlp.exe, whose Python checks HTTPS with
the Windows certificate store. The Mac app runs the pinned yt-dlp wheel in the
bundled Python, which has no system trust store of its own, so truststore
replaces the standard library's SSL context before yt-dlp starts.
"""

import truststore

truststore.inject_into_ssl()

from yt_dlp import main  # noqa: E402

main()
