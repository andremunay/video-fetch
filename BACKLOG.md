# Backlog

## VF-001 · P2 · Inspect native MP4 responses with no declared length before EOF

Step 2 follow-up F3, reviewed at `79ec91d65a0d54c02c5edcc589db71b8a35b6d7a`. A native video request received an MP4 signature and 8 KiB immediately. The identity-encoded response had no Content-Length and stayed open. Discovery waited for EOF and timed out before starting its bounded prefix probe.

In `browser_discovery.py`, start the bounded probe for ambiguous native media with unknown length before waiting for the original transfer to finish. Verify with a fixture that keeps the response open after sending the prefix and confirm discovery reports the MP4 while the transfer is still open.

## VF-002 · P2 · Recognize large extensionless MP4s fetched by dedicated workers

Step 2 follow-up F6 at `a7c4762917538898c57c8dd703de30719af0f7fb`. A dedicated worker fetched an extensionless octet-stream response just over 2 MiB twice. Its prefix contained an MP4 signature (ftypisom), but discovery timed out without reporting the URL.

Verify bounded inspection of the original worker transfer with a fixture that returns a large MP4 and a generic nonmedia control. Expect only the MP4 URL, with no replay or full-body copy for classification.

## VF-003 · P2 · Exclude rendered links disproved by a direct response

Step 2 follow-up at `91c4d95`. A rendered link to `/clip.mp4` remained an MP4 candidate after its direct HTTP 200 response returned `application/octet-stream` containing only `{"error":1}`. Discovery records the fully inspected body as unrecognized, but only redirect selection consults that evidence.

Apply the same evidence to direct links that lack a positive media observation. Verify that the JSON response removes the candidate in either observation order and that an unrequested link and a confirmed MP4 remain available.

## VF-004 · P2 · Group HLS members with percent-encoded dot segments

Step 2 follow-up at `91c4d95`. A master references `q/%2e%2e/low.m3u8`, which Chromium resolves to `low.m3u8` in the master's directory. Discovery stores the literal member path and offers the rendition alongside its master.

Match Chromium's resolution of percent-encoded dot segments in HTTP playlist member paths. Verify that the master is the only candidate in either observation order and that encoded separators and signed queries retain their original meaning.

## VF-005 · P2 · Preserve one-use direct MP4 responses

Step 3 review at `7a763b4`, `video_fetch.py:142`. The initial GET consumes a one-use URL before yt-dlp opens it. Preserve the first response and verify a complete download from a fixture that returns HTTP 410 on a second GET.

## VF-006 · P2 · Allow inline HLS session metadata

Step 3 review at `7a763b4`, `download_video.py:248`. The relay rejects a master with a data URI in EXT-X-SESSION-DATA. Preserve inline metadata and verify yt-dlp lists the same HTTP rendition through the relay as it does upstream.

## VF-007 · P2 · Group alternatives passed to player.src()

Step 3 review at `7a763b4`, `video_fetch.py:284`. A source setter receiving two MP4 encodes produces two title choices. Treat its argument array as one player's alternatives and verify the higher-quality encode downloads without prompting.

## VF-008 · P2 · Preserve CORS mode for static video sources

Step 3 review at `7a763b4`, `video_fetch.py:377`. A cross-origin video marked crossorigin="anonymous" loses its Origin header during static playback. Carry the element's mode through its source alternatives and verify a fixture requiring the player origin accepts the request with browser-equivalent credentials handling.

## VF-009 · P2 · Detect media corruption after the first frame

Step 3 review at `7a763b4`, `download_video.py:519`. A fragmented MP4 shortened from 43,291 to 21,645 bytes passed the first-frame check and failed decoding later. Verify the launcher reports an incomplete run when the server advertises the shortened object's actual length and the media contains a later decoding error.

## VF-010 · P2 · Report eligible-source transfer failures after filtering a player alternative

Step 5 follow-up review at `3f5a26c580c4cb137a5569e75c69edbe608458ef`, `video_fetch.py:789`. After an ad redirect rejects one player alternative, a later download or FFmpeg verification error from an eligible source reopens title selection. The reviewer simulated a verification failure and observed that the launcher hid the error and accepted a different title. A truncated transfer could also leave a partial file available for reuse across titles. Cross-title byte reuse has not been verified.

Restrict reselection to a failure caused by filtering the selected source. Verify that an eligible source failing verification reports its error and ends the run without a second chooser. Exercise a truncated transfer and check that its partial file cannot be resumed for another title. Retain the existing recovery for an actual ad redirect.

## VF-011 · P2 · Recover original HTML sources on an unfiltered retry

Step 5 follow-up review at `789fe61`, `video_fetch.py:653`. The original HTML linked Archive footage at `/ad.mp4`. The player removed the link on startup, so retrying with Chromium found no media even though unfiltered static discovery identified the title.

On explicit retry, combine candidates from the saved original HTML with fresh browser results. Verify that the removed link can be selected and that duplicate sources still group under the same title.

## VF-012 · P2 · Offer recovery when Play imports a blocked module

Step 5 follow-up review at `789fe61`, `browser_discovery.py:1564`. A Play handler awaited `import('/preroll/bootstrap.js')`. Filtering blocked the module, but the player reported no interruption and Trailer became the sole candidate. Unfiltered Chromium discovered Feature.

Associate the blocked module load with its unresolved Play action. Verify the user can retry before Trailer downloads, and that the unfiltered retry reveals Feature.

## VF-013 · P2 · Recognize successful native playback before offering recovery

Step 5 follow-up review at `789fe61`, `browser_discovery.py:1562`. A Play button started its associated native video while an incidental `/ads/ping` request was blocked. The fixture received `/film.mp4` and the video's playing callback, yet the launcher required input to continue with Film.

Account for successful playback of the associated video when evaluating the Play interruption. Verify Film downloads automatically after the playing event and that an actually stalled player still offers recovery.

## VF-014 · P2 · Keep URL fragments for typed MP4 fetches

Site compatibility review at `a727448`, `browser_discovery.py:1421`. A player fetches `/movie#feature` as `video/mp4` and plays it through a blob URL. Playwright's response request URL omits the fragment, so a service worker that uses it to select a clip can return a different video on replay.

Preserve the original fetch or XHR URL for typed MP4 responses. Verify with two distinct playable clips at the same path and assert that the saved bytes match the clip selected by the fragment.

## VF-015 · P2 · Replay required player request headers

Site compatibility review at `a727448`, `browser_download.py:110`. A public player can supply a page-issued playback token when fetching the MP4. Browser replay sends only `Range`, so a service worker that checks the token rejects the transfer.

Carry replayable headers from the selected request into the same-origin fetch and set the range for each read. Verify that a worker requiring `X-Media-Ticket` serves the selected file and that the ticket stays scoped to its origin.

## VF-016 · P2 · Accept byte-confirmed MP4s with a generic content type on replay

Site compatibility review at `a727448`, `browser_download.py:210`. Discovery recognizes the MP4 signature when the worker omits `Content-Type` or returns `text/plain`. The relay rejects those same responses during download.

Use the MP4 signature to validate replay when the type is inconclusive. Verify exact output bytes for both header cases and rejection of a nonmedia response with the same headers.

## VF-017 · P2 · Continue a download when a service worker caps byte ranges

Site compatibility review at `a727448`, `browser_download.py:223`. A worker answers `bytes=0-` with `bytes 0-65535/131072` and can serve the rest on a second request. The relay rejects the first chunk as an unexpected range.

Accept a valid contiguous prefix and resume at the next offset. Verify the complete file against its expected bytes with a 64 KiB cap, and reject a response that skips or repeats bytes.
