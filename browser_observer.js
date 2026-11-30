async ({ sniffBytes, manifestBytes, mediaTypes, probeUrl }) => {
    const encode = chunks => {
        const pieces = [];
        for (const bytes of chunks) {
            for (let offset = 0; offset < bytes.length; offset += 8192) {
                pieces.push(String.fromCharCode(...bytes.subarray(offset, offset + 8192)));
            }
        }
        return btoa(pieces.join(""));
    };

    const playlistPrefix = data => /^(?:\xEF\xBB\xBF)?\s*#EXTM3U(?:\r|\n|$)/.test(atob(data));

    // All sizes here measure decoded bytes. Read at most a signature unless
    // those bytes identify a playlist, even when the server ignores Range.
    async function sample(read) {
        const chunks = [];
        let length = 0;
        async function fill(limit) {
            while (length < limit) {
                const bytes = await read(Math.min(65536, limit - length));
                if (!bytes.length) return true;
                chunks.push(bytes);
                length += bytes.length;
            }
            return false;
        }
        if (await fill(sniffBytes)) return {data: encode(chunks), complete: true};
        const prefix = encode(chunks);
        if (playlistPrefix(prefix) && await fill(manifestBytes + 1)) {
            return {data: encode(chunks), complete: true};
        }
        return {data: prefix, complete: false};
    }

    async function sampleStream(stream) {
        const reader = stream.getReader({mode: "byob"});
        try {
            return await sample(async size => {
                const {value} = await reader.read(new Uint8Array(size));
                return value || new Uint8Array();
            });
        } finally {
            // A tee's cancel promise can wait for the player's branch to finish.
            reader.cancel().catch(() => {});
        }
    }

    if (probeUrl) {
        const response = await fetch(probeUrl, {redirect: "error"});
        if (!response.ok || !response.body) return null;
        if (response.status === 206 && !/^bytes 0-/i.test(response.headers.get("Content-Range") || "")) return null;
        return sampleStream(response.body);
    }

    const report = window.__videoFetchBody;
    function needsSample(url, header) {
        const mime = (header("Content-Type") || "").split(";")[0].trim().toLowerCase();
        const target = new URL(url);
        if (!["https:", "http:"].includes(target.protocol)) return false;
        if (!mediaTypes.includes(mime) && !target.pathname.toLowerCase().endsWith(".m3u8")) return false;
        // Playwright can inspect proven-small identity responses directly.
        // Cross-origin response headers can hide the encoding from this realm.
        const size = header("Content-Length");
        return target.origin !== location.origin || !!navigator.serviceWorker?.controller
            || !/^\d+$/.test(size || "") || Number(size) > manifestBytes
            || !["", "identity"].includes((header("Content-Encoding") || "").toLowerCase());
    }

    const fetchPlayer = window.fetch;
    window.fetch = async function (...args) {
        const response = await fetchPlayer.apply(this, args);
        try {
            if (response.ok && response.body && needsSample(response.url, name => response.headers.get(name))) {
                const token = await report(response.url);
                if (token) {
                    // Clone before returning the original, then release our branch
                    // as soon as its bounded read completes. Never replay a fetch.
                    const sample = sampleStream(response.clone().body);
                    sample.catch(() => null).then(result => report(response.url, token, result)).catch(() => {});
                }
            }
        } catch { /* An observer failure must not reject the player's fetch. */ }
        return response;
    };

    async function onXHRLoad(event) {
        const url = this.responseURL;
        let token;
        let result;
        try {
            if (!url || this.status < 200 || this.status >= 300 || !needsSample(url, name => this.getResponseHeader(name))) return;
            // The player's onload can reopen the XHR and transfer its ArrayBuffer.
            // Keep an immutable Blob or a bounded sample before yielding to it.
            const blob = this.responseType === "blob" ? this.response : null;
            if (this.responseType === "arraybuffer") {
                const bytes = new Uint8Array(this.response);
                const prefix = encode([bytes.subarray(0, sniffBytes)]);
                if (bytes.length > sniffBytes && bytes.length <= manifestBytes && playlistPrefix(prefix)) {
                    result = {data: encode([bytes]), complete: true};
                } else {
                    result = {data: prefix, complete: bytes.length <= sniffBytes};
                }
            } else if (["", "text"].includes(this.responseType) && event.loaded > 0 && event.loaded <= manifestBytes) {
                // Chromium's XHR load event counts decoded bytes.
                const text = this.responseText;
                if (text.length <= manifestBytes && /^\uFEFF?\s*#EXTM3U(?:\r|\n|$)/.test(text)) {
                    const bytes = new Uint8Array(Math.min(text.length * 3, manifestBytes));
                    const {read, written} = new TextEncoder().encodeInto(text, bytes);
                    if (read === text.length) result = {data: encode([bytes.subarray(0, written)]), complete: true};
                }
            }
            if (!blob && !result) return;
            token = await report(url);
            if (token && blob) {
                let offset = 0;
                result = await sample(async size => {
                    const start = offset;
                    offset += size;
                    return new Uint8Array(await blob.slice(start, offset).arrayBuffer());
                });
            }
        } catch { /* Observation must not interfere with the player's response. */ }
        finally { if (token) report(url, token, result || null).catch(() => {}); }
    }

    // Chromium dispatches XHR load listeners in registration order. Install
    // ours before page code can assign onload, once for the object's lifetime.
    window.XMLHttpRequest = new Proxy(XMLHttpRequest, {
        construct(target, args, newTarget) {
            const xhr = Reflect.construct(target, args, newTarget);
            EventTarget.prototype.addEventListener.call(xhr, "load", onXHRLoad);
            return xhr;
        },
    });
    XMLHttpRequest.prototype.constructor = XMLHttpRequest;
}
