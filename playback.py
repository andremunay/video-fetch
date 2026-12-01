"""Replay only the HTTP context that belongs to each media request."""

from dataclasses import dataclass, field, replace
from http.cookiejar import Cookie, CookieJar, DefaultCookiePolicy
from urllib.parse import urlsplit
from urllib.request import Request


USER_AGENT = "Video Fetch/1"
REFERRER_POLICIES = {"no-referrer", "same-origin", "strict-origin", "origin", "no-referrer-when-downgrade",
                     "origin-when-cross-origin", "strict-origin-when-cross-origin", "unsafe-url"}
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
    source = source._replace(netloc=source.netloc.rpartition("@")[2], fragment="")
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
        self.changes = []
        self.recording = False

    def extract_cookies(self, response, request):
        self.recording = True
        try:
            super().extract_cookies(response, request)
        finally:
            self.recording = False

    def set_cookie(self, cookie):
        super().set_cookie(cookie)
        if self.recording:
            self.changes.append(((cookie.domain, cookie.path, cookie.name), cookie))

    def clear(self, domain=None, path=None, name=None):
        # Also record expiry of a cookie absent from this isolated probe. Its
        # parent playlist can set that very cookie during the selected replay.
        if self.recording:
            self.changes.append(((domain, path, name), None))
        super().clear(domain, path, name)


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

    def snapshot(self, *, probe=False):
        cookies = cookie_jar(ProbeCookies if probe else CookieJar)
        for cookie in self.cookies:
            cookies.set_cookie(cookie)
        return replace(self, cookies=cookies)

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
