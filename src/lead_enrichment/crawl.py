"""Bounded first-party page discovery before a single extraction call."""

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from time import perf_counter
from urllib.parse import urlsplit

from playwright.async_api import Browser, BrowserContext, Error, async_playwright
from playwright.async_api import TimeoutError as BrowserTimeout

from . import homepage as web
from .browser import configure_browser
from .context import merge
from .discovery import AUDIENCE, ROLE, Candidate, candidate, identity, score, sitemap
from .grounding import leader_names, profile_matches
from .homepage import Homepage, PageFailure, Visit

ChoosePage = Callable[[dict[str, str]], Awaitable[str | None]]
MAX_PAGES = 5
MAX_DEPTH = 2
CRAWL_SECONDS = 32  # Leave time for the model within the 60-second job target.


@dataclass
class Plan:
    domain: str
    research_links: dict[tuple[str, str], str] = field(default_factory=dict)
    pending: dict[str, Candidate] = field(default_factory=dict)
    visited: set[str] = field(default_factory=set)
    kinds: set[str] = field(default_factory=set)
    pages: list[Homepage] = field(default_factory=list)
    visits: list[Visit] = field(default_factory=list)
    missing: set[str] = field(
        default_factory=lambda: {"people", "profiles", "email", "product", "audience"}
    )
    sitemap_checked: bool = False
    hosts: web.HostChecks = field(default_factory=web.HostChecks)
    people: set[str] = field(default_factory=set)
    leadership_state: str = "missing"

    def offer(self, base: str, href: str, label: str, depth: int, origin: str) -> None:
        if depth > MAX_DEPTH:
            return
        if len(self.research_links) < 5000:
            self.research_links.setdefault((base, href), label)
        link = candidate(base, href, label, self.domain, depth, origin)
        if link:
            key = identity(link.url)
            if key not in self.visited:
                self.pending.setdefault(key, link)

    def accept(self, page: Homepage, link: Candidate) -> None:
        self.pages.append(page)
        self.visited.add(identity(page.url))
        self.kinds.add(link.category)
        text = " ".join(p.text for p in page.passages.values())
        if (len(text) > 160 and link.category in {"homepage", "product", "about"}) or any(
            p.kind == "json_ld_description" for p in page.passages.values()
        ):
            self.missing.discard("product")
        if AUDIENCE.search(text):
            self.missing.discard("audience")
        self.people.update(leader_names(page))
        if ROLE.search(text) and self.leadership_state == "missing":
            self.leadership_state = "possible"
        if self.people:
            self.missing.discard("people")
            cards = {url: near for old in self.pages for url, near in old.profiles.items()}
            if all(len(profile_matches(n, self.people, cards)) == 1 for n in self.people):
                self.leadership_state = "verified"
                self.missing.discard("profiles")
            else:
                self.leadership_state = "supported"
                self.missing.add("profiles")
        if page.contacts:
            self.missing.discard("email")
        for href, label in page.links:
            self.offer(page.url, href, label, link.depth + 1, "link")

    def next_page(self) -> Candidate | None:
        ranked = [
            (score(item, self.missing, self.kinds), item)
            for key, item in self.pending.items()
            if key not in self.visited
        ]
        if not ranked:
            return None
        priority, link = max(
            ranked,
            key=lambda pair: (pair[0], pair[1].url if pair[1].category == "announcement" else ""),
        )
        return link if priority > 0 else None

    async def resolve_tie(self, best: Candidate, choose: ChoosePage) -> Candidate:
        """Let the model distinguish similar leadership paths, never construct links."""
        if "people" not in self.missing or best.category not in {
            "about",
            "team",
            "press",
            "careers",
        }:
            return best
        rank = score(best, self.missing, self.kinds)
        options = [
            link
            for key, link in self.pending.items()
            if key not in self.visited
            and link.category == best.category
            and score(link, self.missing, self.kinds) == rank
        ][:5]
        if len(options) < 2:
            return best
        allowed = {f"P{i}": link for i, link in enumerate(options, 1)}
        selection = await choose({k: urlsplit(v.url).path[:120] for k, v in allowed.items()})
        return allowed.get(selection or "", best)

    def needs_map(self) -> bool:
        if self.sitemap_checked or not self.pages:
            return False
        categories = {c.category for key, c in self.pending.items() if key not in self.visited}
        return ("people" in self.missing and not {"team", "about"} & categories) or (
            "email" in self.missing and not {"contact", "support"} & categories
        )

    async def try_map(self) -> None:
        self.sitemap_checked = True
        base = self.pages[0].url
        started = perf_counter()
        outcome, urls = await sitemap(base)
        self.visits.append(
            Visit(
                url="https://" + urlsplit(base).netloc + "/sitemap.xml",
                depth=0,
                reason="missing_links",
                elapsed_ms=round((perf_counter() - started) * 1000),
                outcome=outcome,
                filtered=False,
            )
        )
        for href in urls:
            self.offer(base, href, "", 1, "sitemap")


async def load(context: BrowserContext, link: Candidate, plan: Plan, filtered: bool) -> Homepage:
    page = await context.new_page()
    try:
        await page.route("**/*", web.request_filter(plan.domain, filtered, plan.hosts))
        if link.origin == "search" or link.category == "announcement":
            # Third-party scripts can delay DOMContentLoaded on event sites.
            # Wait for the first document, then use the same bounded content checks.
            response = await page.goto(link.url, wait_until="commit", timeout=8000)
            if response and response.ok:
                await page.wait_for_selector("body", state="attached", timeout=2000)
        else:
            response = await page.goto(link.url, wait_until="domcontentloaded", timeout=10000)
        if not response or not response.ok:
            raise PageFailure(f"http_{response.status}" if response else "navigation_failed")
        return await web.read_page(page, plan.domain, link.category)
    finally:
        await page.close()


async def visit(context: BrowserContext, plan: Plan, link: Candidate) -> bool:
    key = identity(link.url)
    plan.visited.add(key)
    trace = Visit(
        url=link.url,
        reason=f"{link.origin}:{link.category}",
        depth=link.depth,
        outcome="timeout",
        gaps_before=sorted(plan.missing),
    )
    plan.visits.append(trace)
    started = perf_counter()
    try:
        if not await plan.hosts.allowed(urlsplit(link.url).hostname or ""):
            raise PageFailure("nonpublic_or_unresolved_domain")
        try:
            page = await load(context, link, plan, True)
        except PageFailure as exc:
            if str(exc) != "empty_page":
                raise
            trace.filtered = False
            page = await load(context, link, plan, False)
    except (BrowserTimeout, TimeoutError):
        return False
    except (PageFailure, Error) as exc:
        trace.outcome = str(exc) if isinstance(exc, PageFailure) else "browser_error"
        return False
    finally:
        trace.elapsed_ms = round((perf_counter() - started) * 1000)
    if identity(page.url) != key and identity(page.url) in plan.visited:
        trace.outcome = "duplicate_redirect"
        return False
    if (
        page.passages
        and not page.contacts
        and not page.profiles
        and any(old.passages == page.passages for old in plan.pages)
    ):
        trace.outcome = "duplicate_content"
        return False
    trace.outcome = "ok"
    trace.passages = len(page.passages)
    plan.accept(page, link)
    trace.leadership_state = plan.leadership_state
    return True


async def collect(
    context: BrowserContext,
    domain: str,
    max_pages: int = MAX_PAGES,
    choose: ChoosePage | None = None,
    reserve: bool = False,
) -> Homepage:
    if not 1 <= max_pages <= MAX_PAGES:
        raise ValueError("Page limit out of range")
    plan = Plan(domain)
    target: Candidate | None = Candidate("https://" + domain + "/", "homepage", 0, "input")
    stop = "page_limit"
    try:
        async with asyncio.timeout(CRAWL_SECONDS):
            for n in range(max_pages):
                if not target:
                    stop = "no_useful_links"
                    break
                found = await visit(context, plan, target)
                if not found and not plan.pages:
                    raise PageFailure(plan.visits[-1].outcome)
                if not plan.missing:
                    stop = "coverage_reached"
                    break
                if n + 1 >= max_pages:
                    break
                if plan.needs_map():
                    await plan.try_map()
                target = plan.next_page()
                if (
                    reserve
                    and n + 2 == max_pages
                    and target
                    and target.category == "about"
                    and target.origin == "sitemap"
                    and {"about", "announcement"} <= plan.kinds
                    and "people" in plan.missing
                ):
                    stop = "reserved_for_identity"
                    break
                if target and choose:
                    target = await plan.resolve_tie(target, choose)
    except TimeoutError:
        if not plan.pages:
            raise PageFailure("browser_timeout") from None
        stop = "crawl_deadline"
    merged = merge(plan.pages, plan.visits, stop)
    merged.research_links = list(
        dict.fromkeys(
            [
                *merged.research_links,
                *((base, href, label) for (base, href), label in plan.research_links.items()),
            ]
        )
    )
    return merged


async def crawl_site(
    browser: Browser,
    domain: str,
    max_pages: int,
    choose: ChoosePage | None = None,
    reserve: bool = False,
) -> Homepage:
    """Each domain gets isolated storage, cookies and routes."""
    context = await browser.new_context(accept_downloads=False, service_workers="block")
    try:
        return await collect(context, domain, max_pages, choose, reserve)
    finally:
        await context.close()


async def crawl(
    domain: str, max_pages: int = MAX_PAGES, choose: ChoosePage | None = None, reserve: bool = False
) -> Homepage:
    domain = web.normalize_domain(domain)
    configure_browser()
    async with async_playwright() as pw:
        browser = await pw.chromium.launch()
        try:
            return await crawl_site(browser, domain, max_pages, choose, reserve)
        finally:
            await browser.close()
