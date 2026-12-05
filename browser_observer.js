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

    function bodyExtent(status, header) {
        if (status !== 206) return true;
        const match = /^bytes 0+-(\d{1,20})\/(\d{1,20}|\*)$/i.exec((header("Content-Range") || "").trim());
        if (!match) return null;
        if (match[2] === "*") return false;
        const end = BigInt(match[1]), total = BigInt(match[2]);
        return end < total ? end + 1n === total : null;
    }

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
        if (playlistPrefix(prefix)) {
            const complete = await fill(manifestBytes + 1);
            if (!complete) chunks[chunks.length - 1] = chunks.at(-1).subarray(0, -1);
            return {data: encode(chunks), complete};
        }
        return {data: prefix, complete: false};
    }

    async function sampleStream(stream, complete) {
        const reader = stream.getReader({mode: "byob"});
        try {
            const result = await sample(async size => {
                const {value} = await reader.read(new Uint8Array(size));
                return value || new Uint8Array();
            });
            result.complete &&= complete;
            return result;
        } finally {
            // A tee's cancel promise can wait for the player's branch to finish.
            reader.cancel().catch(() => {});
        }
    }

    if (probeUrl) {
        const response = await fetch(probeUrl, {redirect: "error"});
        if (!response.ok || !response.body) return null;
        const complete = bodyExtent(response.status, name => response.headers.get(name));
        return complete === null ? null : sampleStream(response.body, complete);
    }

    const report = window.__videoFetchBody;
    const owners = window[Symbol.for("video-fetch.owners")] = new WeakMap();
    let active;
    const owner = () => window.event?.composedPath().map(node => owners.get(node)).find(Boolean)
        || owners.get(document.currentScript) || active;

    function watchScripts(records, activation) {
        if (!activation) return;
        function watch(script) {
            if (owners.has(script) || !script.getAttribute("src")) return;
            const url = script.src;
            owners.set(script, activation);
            script.addEventListener("error", () => window.__videoFetchFailed(url, activation).catch(() => {}), {once: true});
        }
        for (const record of records) {
            if (record.type === "attributes") {
                if (record.target instanceof HTMLScriptElement) watch(record.target);
                continue;
            }
            for (const node of record.addedNodes) {
                if (node instanceof HTMLScriptElement) watch(node);
                else if (node instanceof Element) node.querySelectorAll("script[src]").forEach(watch);
            }
        }
    }

    const scriptObserver = window.__videoFetchFailed && new MutationObserver(records => watchScripts(records, owner()));
    scriptObserver?.observe(document, {subtree: true, childList: true, attributes: true, attributeFilter: ["src"]});

    function restoreActivation(activation, previous) {
        try {
            // A timer or promise callback can finish before mutation delivery.
            if (scriptObserver && activation) watchScripts(scriptObserver.takeRecords(), activation);
        } catch { /* Observation must not interfere with player code. */ }
        active = previous;
    }

    function runAs(activation, callback) {
        const previous = active;
        active = activation;
        try { return callback(); } finally { restoreActivation(activation, previous); }
    }
    window[Symbol.for("video-fetch.play")] = video => runAs(owners.get(video), () => video.play().catch(() => {}));

    // Both explicit .then() and native await on a Promise subclass look up
    // "then" at subscription time. Each consumer keeps its own Play owner.
    class PlayerPromise extends Promise {
        get then() {
            const activation = owner();
            // An explicit .then subscribes synchronously. Native await reads
            // this getter now and calls the method in a thenable job later.
            // Only that job's native resolver queues the await continuation.
            let immediate = true;
            queueMicrotask(() => { immediate = false; });
            return function (fulfilled, rejected) {
                const assimilation = !immediate && [fulfilled, rejected].every(fn =>
                    typeof fn === "function" && Function.prototype.toString.call(fn) === "function () { [native code] }");
                const notify = callback => typeof callback !== "function" ? callback : value => {
                    if (!assimilation) return runAs(activation, () => callback(value));
                    let previous;
                    queueMicrotask(() => { previous = active; active = activation; });
                    try { return callback(value); }
                    finally { queueMicrotask(() => restoreActivation(activation, previous)); }
                };
                return Promise.prototype.then.call(this, notify(fulfilled), notify(rejected));
            };
        }
    }
    function deliver(promise, activation) {
        if (!activation) return promise;
        return new PlayerPromise((resolve, reject) => promise.then(resolve, reject));
    }
    const timer = window.setTimeout;
    window.setTimeout = function (callback, delay, ...args) {
        const activation = owner();
        if (activation && typeof callback === "function") {
            const original = callback;
            callback = function (...args) { return runAs(activation, () => original.apply(this, args)); };
        }
        return timer.call(this, callback, delay, ...args);
    };
    window.Worker = new Proxy(Worker, {
        construct(target, args, newTarget) {
            const worker = Reflect.construct(target, args, newTarget);
            window.__videoFetchWorker(new URL(args[0], document.baseURI).href, owner() || null).catch(() => {});
            return worker;
        },
    });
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
    window.fetch = function (...args) {
        const activation = owner();
        const failed = error => {
            if (activation && window.__videoFetchFailed) {
                const url = new URL(args[0] instanceof Request ? args[0].url : args[0], document.baseURI);
                window.__videoFetchFailed(url.href, activation).catch(() => {});
            }
            throw error;
        };
        const pending = fetchPlayer.apply(this, args);
        let request;
        try {
            const input = args[0], method = args[1]?.method || (input instanceof Request ? input.method : "GET");
            const url = new URL(input instanceof Request ? input.url : input, document.baseURI).href;
            request = ["fetch", method, url];
        } catch { /* Keep the original fetch result if its input cannot be inspected. */ }
        return deliver(pending.then(response => observeFetch(response, activation, request), failed), activation);
    };
    async function observeFetch(response, activation, request) {
        try {
            if (activation) {
                for (const method of ["text", "json", "blob", "arrayBuffer", "formData", "bytes"]) {
                    const read = response[method];
                    if (read) response[method] = function (...args) { return deliver(read.apply(this, args), activation); };
                }
            }
            const mime = (response.headers.get("Content-Type") || "").split(";")[0].trim().toLowerCase();
            if (response.ok && activation && mime === "video/mp4") {
                window.__videoFetchTyped(response.url, activation, mime).catch(() => {});
            } else if (response.ok && response.body && (activation && mediaTypes.includes(mime)
                    || needsSample(response.url, name => response.headers.get(name)))) {
                const complete = bodyExtent(response.status, name => response.headers.get(name));
                if (complete === null) return response;
                const token = await report(response.url, activation || null);
                if (token) {
                    // Clone before returning the original, then release our branch
                    // as soon as its bounded read completes. Never replay a fetch.
                    const sample = sampleStream(response.clone().body, complete);
                    request?.push(response.status, mime);
                    sample.catch(() => null).then(result =>
                        report(response.url, activation || null, token, result, request)).catch(() => {});
                }
            }
        } catch { /* An observer failure must not reject the player's fetch. */ }
        return response;
    }

    function sampleText(text) {
        if (!/^\uFEFF?\s*#EXTM3U(?:\r|\n|$)/.test(text.slice(0, sniffBytes))) return;
        const bytes = new Uint8Array(Math.min(text.length * 3, manifestBytes));
        const {read, written} = new TextEncoder().encodeInto(text.slice(0, manifestBytes), bytes);
        return {data: encode([bytes.subarray(0, written)]), complete: read === text.length};
    }
    const xhrOwners = new WeakMap();
    const xhrURLs = new WeakMap();
    const open = XMLHttpRequest.prototype.open;
    XMLHttpRequest.prototype.open = function (method, url, ...args) {
        const result = open.call(this, method, url, ...args);
        xhrURLs.set(this, [method, new URL(url, document.baseURI).href]);
        return result;
    };
    const observedText = new WeakSet();
    const send = XMLHttpRequest.prototype.send;
    XMLHttpRequest.prototype.send = function (...args) {
        xhrOwners.set(this, owner());
        observedText.delete(this);
        return send.apply(this, args);
    };
    // Getting responseText can materialize a whole decoded string. When the
    // player itself requests a large string, sample only its bounded prefix.
    for (const name of ["response", "responseText"]) {
        const descriptor = Object.getOwnPropertyDescriptor(XMLHttpRequest.prototype, name);
        Object.defineProperty(XMLHttpRequest.prototype, name, {...descriptor, get() {
            const value = descriptor.get.call(this);
            if (this.readyState === 4 && typeof value === "string" && value.length > manifestBytes
                    && !observedText.has(this) && this.status >= 200 && this.status < 300) {
                observedText.add(this);
                const url = this.responseURL;
                const activation = xhrOwners.get(this) || null;
                const complete = bodyExtent(this.status, name => this.getResponseHeader(name));
                if (complete === null) return value;
                const result = sampleText(value);
                if (result) {
                    result.complete &&= complete;
                    report(url, activation).then(token => token && report(url, activation, token, result)).catch(() => {});
                }
            }
            return value;
        }});
    }
    async function onXHRLoad(event) {
        const url = this.responseURL;
        const activation = xhrOwners.get(this) || null;
        let token;
        let result;
        let complete;
        let request;
        try {
            if (!url || this.status < 200 || this.status >= 300) return;
            const mime = (this.getResponseHeader("Content-Type") || "").split(";")[0].trim().toLowerCase();
            if (activation && mime === "video/mp4") {
                window.__videoFetchTyped(url, activation, mime).catch(() => {});
                return;
            }
            if (!(activation && mediaTypes.includes(mime)) && !needsSample(url, name => this.getResponseHeader(name))) return;
            complete = bodyExtent(this.status, name => this.getResponseHeader(name));
            if (complete === null) return;
            // The player's onload can reopen the XHR and transfer its ArrayBuffer.
            // Keep an immutable Blob or a bounded sample before yielding to it.
            const blob = this.responseType === "blob" ? this.response : null;
            if (this.responseType === "arraybuffer") {
                const bytes = new Uint8Array(this.response);
                const prefix = encode([bytes.subarray(0, sniffBytes)]);
                if (bytes.length > sniffBytes && playlistPrefix(prefix)) {
                    result = {data: encode([bytes.subarray(0, manifestBytes)]), complete: bytes.length <= manifestBytes};
                } else {
                    result = {data: prefix, complete: bytes.length <= sniffBytes};
                }
            } else if (["", "text"].includes(this.responseType) && event.loaded > 0 && event.loaded <= manifestBytes) {
                // Chromium's XHR load event counts decoded bytes.
                result = sampleText(this.responseText);
            }
            if (!blob && !result) return;
            request = ["xhr", ...xhrURLs.get(this), this.status, mime];
            token = await report(url, activation);
            if (token && blob) {
                let offset = 0;
                result = await sample(async size => {
                    const start = offset;
                    offset += size;
                    return new Uint8Array(await blob.slice(start, offset).arrayBuffer());
                });
            }
        } catch { /* Observation must not interfere with the player's response. */ }
        finally {
            if (result) result.complete &&= complete;
            if (token) report(url, activation, token, result || null, request).catch(() => {});
        }
    }

    // Chromium dispatches XHR load listeners in registration order. Install
    // ours before page code can assign onload, once for the object's lifetime.
    window.XMLHttpRequest = new Proxy(XMLHttpRequest, {
        construct(target, args, newTarget) {
            const xhr = Reflect.construct(target, args, newTarget);
            EventTarget.prototype.addEventListener.call(xhr, "load", onXHRLoad);
            if (window.__videoFetchFailed) xhr.addEventListener("error", () => {
                const activation = xhrOwners.get(xhr);
                if (activation) window.__videoFetchFailed(xhrURLs.get(xhr)?.[1], activation).catch(() => {});
            });
            return xhr;
        },
    });
    XMLHttpRequest.prototype.constructor = XMLHttpRequest;
}
