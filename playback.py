"""Replay only the HTTP context that belongs to each media request."""

from contextlib import suppress
from dataclasses import dataclass, field, replace
from http.cookiejar import Cookie, CookieJar, DefaultCookiePolicy
from urllib.parse import urlsplit
from urllib.request import Request


USER_AGENT = "Video Fetch/1"
REFERRER_POLICIES = {"no-referrer", "same-origin", "strict-origin", "origin", "no-referrer-when-downgrade",
                     "origin-when-cross-origin", "strict-origin-when-cross-origin", "unsafe-url"}
META_POLICIES = {"never": "no-referrer", "always": "unsafe-url", "origin-when-crossorigin": "origin-when-cross-origin",
                 "default": "strict-origin-when-cross-origin"}
UNREPLAYABLE_HEADERS = {
    "accept-encoding", "connection", "content-length", "cookie", "cookie2", "expect", "host", "keep-alive",
    "range", "te", "trailer", "transfer-encoding", "upgrade",
}


def header_referrer_policy(value):
    for field in reversed(value.split(",")):
        policy = field.strip().lower()
        if policy in REFERRER_POLICIES:
            return policy
    return ""


def meta_referrer_policy(value):
    policy = value.strip().lower()
    return policy if policy in REFERRER_POLICIES else META_POLICIES.get(policy, "")


def origin(url):
    parts = urlsplit(url)
    port = parts.port
    if port is None:
        port = 443 if parts.scheme == "https" else 80
    return parts.scheme, parts.hostname, port


def referrer_for(page, url, policy):
    source = urlsplit(page)
    if source.scheme not in {"http", "https"} or policy == "no-referrer":
        return ""
    host = source.netloc.rpartition("@")[2]
    if source.port == (443 if source.scheme == "https" else 80):
        host = host.rsplit(":", 1)[0]
    source = source._replace(netloc=host, path=source.path or "/", fragment="")
    same = origin(page) == origin(url)
    if policy == "same-origin" and not same:
        return ""
    downgrade = source.scheme == "https" and urlsplit(url).scheme == "http"
    if downgrade and policy in {"no-referrer-when-downgrade", "strict-origin", "strict-origin-when-cross-origin"}:
        return ""
    origin_only = policy in {"strict-origin", "origin"} or (
        not same and policy in {"origin-when-cross-origin", "strict-origin-when-cross-origin"})
    if origin_only:
        return f"{source.scheme}://{source.netloc}/"
    return source.geturl()


def replay_headers(headers):
    return {name.lower(): value for name, value in headers.items()
            if name.lower() not in UNREPLAYABLE_HEADERS and not name.lower().startswith(("proxy-", "if-", ":"))
            and "\r" not in value and "\n" not in value}


def cookie_jar(jar_type=CookieJar):
    policy = DefaultCookiePolicy(strict_ns_domain=DefaultCookiePolicy.DomainStrictNonDomain)
    return jar_type(policy)


class ProbeCookies(CookieJar):
    """Record the cookie changes made by a single playlist GET and its redirects."""

    def __init__(self, policy):
        super().__init__(policy)
        self.hops = []
        self.changes = None

    def extract_cookies(self, response, request):
        self.changes = []
        try:
            super().extract_cookies(response, request)
        finally:
            self.hops.append((request.full_url, request.get_header("Cookie"), self.changes))
            self.changes = None

    def set_cookie(self, cookie):
        super().set_cookie(cookie)
        if self.changes is not None:
            self.changes.append(((cookie.domain, cookie.path, cookie.name), cookie))

    def clear(self, domain=None, path=None, name=None):
        # Also record expiry of a cookie absent from this isolated probe. Its
        # parent playlist can set that very cookie during the selected replay.
        if self.changes is not None:
            self.changes.append(((domain, path, name), None))
        super().clear(domain, path, name)


def apply_cookie_changes(jar, changes):
    for key, cookie in changes:
        if cookie is None:
            with suppress(KeyError):
                jar.clear(*key)
        else:
            jar.set_cookie(cookie)


@dataclass
class Playback:
    cookies: CookieJar = field(default_factory=cookie_jar)
    page: str = ""
    observed: dict = field(default_factory=dict)
    user_agent: str = USER_AGENT
    manifests: dict = field(default_factory=dict)
    rendition_headers: dict = field(default_factory=dict)
    manifest_cookies: dict = field(default_factory=dict)
    referrer_policy: str = "strict-origin-when-cross-origin"

    def remember(self, url, headers):
        self.observed[url] = replay_headers(headers)

    def scope(self):
        return (self.page, self.referrer_policy, self.user_agent, tuple(self.cookies),
                id(self.observed) if self.observed else None)

    def snapshot(self, *, probe=False):
        cookies = cookie_jar(ProbeCookies if probe else CookieJar)
        for cookie in self.cookies:
            cookies.set_cookie(cookie)
        return replace(self, cookies=cookies)

    def replay_probe(self, hops):
        trial = self.snapshot().cookies
        for url, sent, changes in hops:
            request = Request(url)
            trial.add_cookie_header(request)
            if request.get_header("Cookie") != sent:
                return False
            apply_cookie_changes(trial, changes)
        for _, _, changes in hops:
            apply_cookie_changes(self.cookies, changes)
        return True

    def browser_cookies(self, cookies):
        for item in cookies:
            if item.get("partitionKey") or item.get("_crHasCrossSiteAncestor"):
                continue
            domain = item["domain"]
            # CookieJar treats single-label hosts as name.local.
            if "." not in domain:
                domain += ".local"
            subdomains = domain.startswith(".")
            expires = int(item["expires"]) if item["expires"] >= 0 else None
            self.cookies.set_cookie(Cookie(
                0, item["name"], item["value"], None, False, domain, subdomains, subdomains,
                item["path"], True, item["secure"], expires, expires is None, None, None, {},
            ))

    def request_context(self, root, url, inherited=None):
        root_context = self.observed.get(root)
        context = self.observed.get(url)
        if context is None and inherited and origin(url) == inherited[0]:
            context = inherited[1]
        if context is None and origin(url) == origin(root):
            context = root_context
        if context is None:
            context = {}
            referrer = self.page if root_context is None else root_context.get("referer", "")
            if value := referrer_for(referrer, url, self.referrer_policy):
                context["referer"] = value
        return context

    def request(self, root, url, *, method="GET", headers=None, inherited=None):
        context = self.request_context(root, url, inherited)
        return Request(url, method=method, headers={
            "user-agent": self.user_agent, **context, "accept-encoding": "identity", **(headers or {}),
        })
