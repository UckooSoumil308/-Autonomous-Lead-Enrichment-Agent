"""Phase 1 smoke tests for public homepage rendering, without crawling."""

import asyncio
import os
from pathlib import Path
from time import monotonic
from urllib.parse import urlsplit

from playwright.async_api import Browser, Error, Route, async_playwright
from playwright.async_api import TimeoutError as TimeoutErrorPW

TARGETS = ("postman.com", "supabase.com", "vapi.ai")
BLOCKED_TYPES = {"image", "media", "font"}
ANALYTICS = ("google-analytics.com", "googletagmanager.com", "doubleclick.net")


def should_skip(resource: str, host: str) -> bool:
    return resource in BLOCKED_TYPES or any(host == d or host.endswith("." + d) for d in ANALYTICS)


async def filter_assets(route: Route) -> None:
    req = route.request
    if should_skip(req.resource_type, urlsplit(req.url).hostname or ""):
        await route.abort()
    else:
        await route.continue_()


async def render(browser: Browser, domain: str, filtered: bool) -> dict[str, object]:
    # No sign-in, persistent profile, external profile navigation or user-supplied hosts.
    context = await browser.new_context(accept_downloads=False, service_workers="block")
    try:
        if filtered:
            await context.route("**/*", filter_assets)
        page = await context.new_page()
        response = await page.goto(
            "https://" + domain, wait_until="domcontentloaded", timeout=10000
        )
        status = response.status if response else 0
        if status >= 400 or status == 0:
            return {"status": "blocked" if status in (403, 429) else "http_error", "http": status}
        try:
            await page.wait_for_function(
                "() => document.body?.innerText.length >= 200 && document.links.length > 2",
                timeout=3500,
            )
        except TimeoutErrorPW:
            pass
        body = (await page.locator("body").inner_text(timeout=2000)).strip()
        title = (await page.title()).lower()
        blocked = any(
            word in title + " " + body[:300].lower()
            for word in ("just a moment...", "verify you are human", "access denied", "captcha")
        )
        links = await page.locator("a[href]").count()
        result = "blocked" if blocked else "ok" if len(body) >= 200 and links > 2 else "sparse"
        return {
            "status": result,
            "http": status,
            "host": urlsplit(page.url).hostname,
            "text_chars": len(body),
            "links": links,
        }
    finally:
        await context.close()


async def check_home(browser: Browser, domain: str) -> dict[str, object]:
    started = monotonic()
    filtered = True
    try:
        async with asyncio.timeout(32):
            data = await render(browser, domain, True)
            if data["status"] == "sparse":
                filtered = False
                data = await render(browser, domain, False)
    except (TimeoutError, TimeoutErrorPW):
        data = {"status": "timeout"}
    except Error as exc:
        data = {"status": "browser_error", "type": type(exc).__name__}
    return {
        "domain": domain,
        **data,
        "asset_filter": filtered,
        "seconds": round(monotonic() - started, 2),
    }


def configure_browser() -> None:
    local = Path(".tools/browsers").resolve()
    if local.is_dir():
        os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", str(local))


async def check_sites() -> list[dict[str, object]]:
    configure_browser()
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(headless=True)
        try:
            return list(await asyncio.gather(*(check_home(browser, d) for d in TARGETS)))
        finally:
            await browser.close()
