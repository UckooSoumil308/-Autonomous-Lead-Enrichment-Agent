"""Bounded company jobs with shared transports and per-domain evidence."""

import asyncio
from collections.abc import Awaitable, Callable
from time import perf_counter

import httpx
from playwright.async_api import Browser, Error, async_playwright
from playwright.async_api import TimeoutError as BrowserTimeout

from .basis import finalize
from .browser import configure_browser
from .crawl import MAX_PAGES, crawl_site
from .extraction import Result, assemble
from .founders import enrich_founders
from .homepage import Homepage, PageFailure, normalize_domain
from .navigation import Navigator
from .providers import Settings
from .scheduler import Mode, Scheduler
from .tavily import SearchBudget, Tavily

DOMAIN_SECONDS = 60
MAX_CONCURRENCY = 3
Fetch = Callable[[str, int], Awaitable[Homepage]]


async def run_site(
    domain: str,
    max_pages: int,
    fetch: Fetch,
    scheduler: Scheduler,
    *,
    search: Tavily | None = None,
    browser: Browser | None = None,
    corroborate: bool = False,
) -> Result:
    """Isolate an ordinary site failure while propagating cancellation."""
    started = perf_counter()
    page = None
    crawled = None
    try:
        async with asyncio.timeout(DOMAIN_SECONDS) as timer:
            page = await fetch(domain, max_pages)
            crawled = perf_counter()
            result = await scheduler.enrich(domain, page, deadline=timer.when())
    except PageFailure as exc:
        reason = str(exc)
    except BrowserTimeout:
        reason = "browser_timeout"
    except TimeoutError:
        reason = "domain_deadline"
    except (Error, OSError):
        reason = "browser_error" if page is None else "provider_error"
    except Exception as exc:
        # The batch boundary must not leak URLs, credentials or raw provider errors.
        reason = f"job_error:{type(exc).__name__}"
    else:
        reason = ""
    if reason:
        result = assemble(domain, page, scheduler.order[0], {"status": reason}, None)
    if search is not None and page is not None:
        remaining = DOMAIN_SECONDS - (perf_counter() - started)
        await enrich_founders(result, search, browser, max_pages, corroborate, remaining)
    finalize(result)
    finished = perf_counter()
    result.audit.timings_ms.update(
        crawl=round(((crawled or finished) - started) * 1000),
        total=round((finished - started) * 1000),
    )
    return result


async def run_batch(
    domains: list[str],
    cfg: Settings,
    mode: Mode = "auto",
    *,
    max_pages: int = MAX_PAGES,
    concurrency: int = MAX_CONCURRENCY,
    search_budget: SearchBudget | None = "auto",
    corroborate: bool = False,
    report: Callable[[Result], None] | None = None,
) -> list[Result]:
    """Validate first, enrich each distinct normalized domain once, retain input order."""
    if not domains or not 1 <= concurrency <= MAX_CONCURRENCY or not 1 <= max_pages <= MAX_PAGES:
        raise ValueError("Invalid batch size or limits")
    targets = list(dict.fromkeys(normalize_domain(d) for d in domains))
    configure_browser()
    slots = asyncio.Semaphore(concurrency)
    async with httpx.AsyncClient(timeout=12, trust_env=False) as client, async_playwright() as pw:
        scheduler = Scheduler(client, cfg, mode)
        search = (
            Tavily(client, cfg, search_budget)
            if search_budget is not None and cfg.tavily_key and cfg.tavily_enabled
            else None
        )
        try:
            browser = await pw.chromium.launch()
        except (Error, OSError):
            failures = [
                assemble(d, None, scheduler.order[0], {"status": "browser_startup_error"}, None)
                for d in targets
            ]
            for failure in failures:
                finalize(failure)
            return failures

        async def job(domain: str) -> Result:
            navigator = Navigator(scheduler)

            async def fetch(target: str, limit: int) -> Homepage:
                return await crawl_site(
                    browser, target, limit, navigator.choose, search is not None
                )

            queued = perf_counter()
            async with slots:
                waited = round((perf_counter() - queued) * 1000)
                result = await run_site(
                    domain,
                    max_pages,
                    fetch,
                    scheduler,
                    search=search,
                    browser=browser,
                    corroborate=corroborate,
                )
                navigator.account(result)
                result.audit.timings_ms["waiting_for_slot"] = waited
                if report:
                    report(result)
                return result

        try:
            return list(await asyncio.gather(*(job(d) for d in targets)))
        finally:
            if browser.is_connected():
                await browser.close()
