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
