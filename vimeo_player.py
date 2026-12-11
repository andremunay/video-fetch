"""Read the HLS master published to the signed-out Vimeo player."""

import asyncio
from contextlib import suppress
import os
from urllib.parse import urlsplit

from browser_discovery import DISCOVERY_TIMEOUT, playwright_driver, save_rendered
import package_runtime
from playback import Playback
from progress_events import report
from video_fetch import Candidate, display_label, http_url


def config_master(config, video_id):
    if not isinstance(config, dict) or not isinstance(config.get("video"), dict):
        return None
    if str(config["video"].get("id")) != video_id:
        return None
    try:
        hls = config["request"]["files"]["hls"]
        url = hls["cdns"][hls["default_cdn"]]["url"]
        if isinstance(url, str) and url.startswith("https://"):
            return http_url(url)
    except (KeyError, TypeError, ValueError):
        pass
    return None


def discover_vimeo(url, video_id, rendered_path):
    try:
        import playwright.async_api as api
    except ImportError:
        command = "py -3" if os.name == "nt" else "python3"
        report("note", f"Install Playwright with {command} -m pip install -r requirements.txt for browser playback.")
        return None

    def matches(response):
        parts = urlsplit(response.url)
        return (response.ok and parts.scheme == "https" and parts.netloc == "player.vimeo.com"
                and parts.path == f"/video/{video_id}/config")

    async def capture():
        async with playwright_driver(api) as driver:
            options = {"chromium_sandbox": True} if package_runtime.ROOT else {}
            for channel in ("chrome", "msedge"):
                try:
                    browser = await driver.chromium.launch(channel=channel, headless=False, **options)
                    name = "Google Chrome" if channel == "chrome" else "Microsoft Edge"
                    report("note", f"{name} opened the signed-out Vimeo player window.")
                    break
                except api.Error:
                    continue
            else:
                report("note", "No installed Chrome or Edge browser could open the Vimeo player.")
                return None
            async with browser:
                page = await browser.new_page()
                try:
                    async with page.expect_response(matches, timeout=DISCOVERY_TIMEOUT * 1000) as pending:
                        await page.goto(url, wait_until="commit")
                    response = await pending.value
                    config = await response.json()
                    master = config_master(config, video_id)
                    if master:
                        playback = Playback(page=response.request.frame.url)
                        playback.user_agent = await page.evaluate("navigator.userAgent")
                        playback.browser_cookies(await page.context.cookies([master]))
                        title = config["video"].get("title")
                        return Candidate(master, "HLS", display_label(title) if isinstance(title, str) else "Vimeo video",
                                         playback=playback)
                finally:
                    if page.url != "about:blank":
                        with suppress(api.Error, asyncio.TimeoutError):
                            save_rendered(await asyncio.wait_for(page.content(), 1), rendered_path)
        return None

    report("stage", "Opening the Vimeo player in a signed-out browser window.", stage="Browser discovery")
    try:
        return asyncio.run(asyncio.wait_for(capture(), DISCOVERY_TIMEOUT))
    except (api.Error, asyncio.TimeoutError, ValueError, OSError):
        report("note", "The browser did not return a usable Vimeo master. Checking the published player with yt-dlp.")
        return None
