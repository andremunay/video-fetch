"""Replay only the HTTP context that belongs to each media request."""

from dataclasses import dataclass, field, replace
from http.cookiejar import Cookie, CookieJar, DefaultCookiePolicy
from urllib.parse import urlsplit
from urllib.request import Request


USER_AGENT = "Video Fetch/1"
UNREPLAYABLE_HEADERS = {
    "accept-encoding", "connection", "content-length", "cookie", "cookie2", "expect", "host", "keep-alive",
    "range", "te", "trailer", "transfer-encoding", "upgrade",
}


def origin(url):
    parts = urlsplit(url)
    port = parts.port
    if port is None:
        port = 443 if parts.scheme == "https" else 80
    return parts.scheme, parts.hostname, port


def origin_url(url):
    parts = urlsplit(url)
    return f"{parts.scheme}://{parts.netloc}"


def replay_headers(headers):
    return {name.lower(): value for name, value in headers.items()
            if name.lower() not in UNREPLAYABLE_HEADERS and not name.lower().startswith(("proxy-", "if-", ":"))
            and "\r" not in value and "\n" not in value}


def cookie_jar():
    policy = DefaultCookiePolicy(strict_ns_domain=DefaultCookiePolicy.DomainStrictNonDomain)
    return CookieJar(policy)


@dataclass
class Playback:
    cookies: CookieJar = field(default_factory=cookie_jar)
    page: str = ""
    observed: dict = field(default_factory=dict)
    user_agent: str = USER_AGENT
    manifests: dict = field(default_factory=dict)
    rendition_headers: dict = field(default_factory=dict)

    def remember(self, url, headers):
        self.observed[url] = replay_headers(headers)

    def snapshot(self):
        cookies = cookie_jar()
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
            if referrer and (urlsplit(referrer).scheme != "https" or urlsplit(url).scheme == "https"):
                context["referer"] = (referrer.partition("#")[0] if origin(referrer) == origin(url)
                                      else origin_url(referrer) + "/")
        return context

    def request(self, root, url, *, method="GET", headers=None, inherited=None):
        context = self.request_context(root, url, inherited)
        return Request(url, method=method, headers={
            "user-agent": self.user_agent, **context, "accept-encoding": "identity", **(headers or {}),
        })
