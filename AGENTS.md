# Video Fetch

Build a Windows and macOS utility for someone who has a video page URL and wants the best available playable download. Read [the release specification](docs/product.md), then [the numbered plan](PLAN.md).

All runtime decisions must work without an LLM, API key or manual developer tools. Save only the finished video; don't write the page's HTML to the user's device. Treat discovery and quality selection as separate decisions. Use a master playlist when available and let yt-dlp evaluate the formats it offers.

A step is done when its outcome works through its specified entry point and the verification evidence includes actual inputs and observed results. Use short local fixtures for repeatable checks and the licensed public sample for interoperability.

The user selects a numbered step in a separate implementation request. Follow `$implement-plan-step` for the initial and follow-up review rounds. Use `$consolidate-code-reviews` for initial findings, `$remediate-review-findings` for confirmed fixes, and `$triage-follow-up-review` for follow-up findings. Repeat until the review is clean or the user accepts the remaining deferrals. The user may then select `$complete-pr-lifecycle`.
