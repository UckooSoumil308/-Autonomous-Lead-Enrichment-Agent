"""Bounded founder discovery. Only a rendered first-party page can add a verified leader."""

import asyncio
import re
from time import perf_counter
from urllib.parse import urlsplit

from playwright.async_api import Browser, Error, async_playwright

from .browser import configure_browser
from .crawl import Plan, visit
from .discovery import Candidate, canonical, identity
from .extraction import FounderCandidate, Leader, ProfileCandidate, Result
from .grounding import executive_title, profile_matches
from .homepage import Homepage, on_site
from .identity import (
    NAME,
    brand,
    corroborate,
    executive,
    founder_names,
    linkedin,
    official,
    profile_excerpt,
)
from .tavily import Hit, Tavily, Trace


def cite(trace: Trace, field: str, hit: Hit) -> str:
    """Keep search references separate from first-party passage IDs."""
    key = next(
        (k for k, v in trace.evidence.items() if v.url == hit.url and v.text == hit.text), None
    )
    if key is None:
        key = f"S{len(trace.evidence) + 1}"
        trace.evidence[key] = hit
    trace.matches.setdefault(field, []).append(key)
    return key


async def revisit(
    browser: Browser | None, domain: str, url: str, source: Homepage
) -> Homepage | None:
    if browser is None:
        configure_browser()
        async with async_playwright() as pw:
            launched = await pw.chromium.launch()
            try:
                return await revisit(launched, domain, url, source)
            finally:
                await launched.close()
    plan = Plan(domain)
    context = await browser.new_context(accept_downloads=False, service_workers="block")
    try:
        await visit(context, plan, Candidate(url, "team", 1, "search"))
    finally:
        source.visits.extend(plan.visits)
        await context.close()
    return plan.pages[0] if plan.pages else None


def confirm_page(result: Result, page: Homepage) -> None:
    p, a = result.profile, result.audit
    source = a.source
    if not source or not on_site(urlsplit(page.url).hostname or "", p.domain):
        return
    # A search snippet can point to this page but cannot substitute for its contents.
    verified = {}
    for item in page.passages.values():
        if item.kind == "json_ld_founder":
            verified[item.text.removesuffix(", Founder")] = item
        else:
            for name in sorted(
                founder_names(Hit(url=page.url, title="", text=item.text), p.domain)
            ):
                verified[name] = item
    known = {person.name.casefold() for person in p.key_leadership}
    for name, item in verified.items():
        if name.casefold() in known:
            continue
        key = f"F{len(p.key_leadership) + 1}"
        field = f"key_leadership[{len(p.key_leadership)}]"
        source.passages[key] = item
        source.sources[key] = page.url
        a.field_evidence[field] = [key]
        links = profile_matches(name, set(verified), page.profiles)
        url = links[0] if len(links) == 1 else None
        if len(links) > 1:
            a.profile_candidates[name] = sorted(links)
        if url:
            source.profiles[url] = page.profiles[url]
            source.sources[url] = page.url
            a.field_evidence[field + ".linkedin_url"] = [url]
        role = executive_title(name, p.domain, item.text) or "Founder"
        p.key_leadership.append(Leader(name=name, role=role, linkedin_url=url))
        known.add(name.casefold())
        a.notes.append("founder_confirmed_on_official_page")
        if "no_leaders_identified_on_visited_pages" in a.notes:
            a.notes.remove("no_leaders_identified_on_visited_pages")


def record_founders(result: Result, hits: list[Hit]) -> None:
    p, a = result.profile, result.audit
    existing = {person.name.casefold(): i for i, person in enumerate(p.key_leadership)}
    seen: set[str] = set()
    groups = corroborate(hits, p.domain)
    for name, sources in groups.items():
        if name.casefold() in seen:
            continue
        seen.add(name.casefold())
        idx = existing.get(name.casefold())
        if idx is None and a.source:
            for key, item in a.source.passages.items():
                if item.kind != "byline" or not item.text.startswith(name + " "):
                    continue
                # Require the company's rendered byline, matching JSON-LD author,
                # and two independent sources for the founding relationship.
                idx = len(p.key_leadership)
                p.key_leadership.append(
                    Leader(name=name, role=item.text[len(name) + 1 :], linkedin_url=None)
                )
                a.field_evidence[f"key_leadership[{idx}]"] = [key]
                a.notes.append("corroborated_official_byline")
                if "no_leaders_identified_on_visited_pages" in a.notes:
                    a.notes.remove("no_leaders_identified_on_visited_pages")
                break
        if idx is not None:
            if "founder" in p.key_leadership[idx].role.casefold():
                for hit in sources[:2]:
                    cite(a.search, f"key_leadership[{idx}].corroboration", hit)
        else:
            field = f"founder_candidates[{len(p.founder_candidates)}]"
            ids = [cite(a.search, field, h) for h in sources[:2]]
            p.founder_candidates.append(FounderCandidate(name=name, source_ids=ids))


def rescore(result: Result) -> None:
    p, a = result.profile, result.audit
    leaders = p.key_leadership
    if not leaders:
        return
    corroborated = sum(
        f"key_leadership[{i}].corroboration" in a.search.matches for i in range(len(leaders))
    )
    for points in (a.coverage_points, a.score_points):
        points.update(
            leadership=25,
            profiles=10 * sum(bool(x.linkedin_url) for x in leaders) / len(leaders),
            corroboration=5 * corroborated / len(leaders),
        )
    p.confidence_score = round(sum(a.score_points.values()) / 100, 4)
    if p.status == "failed":
        p.status = "partial"


async def profile_search(
    api: Tavily, trace: Trace, person: Leader | FounderCandidate, domain: str, hits: list[Hit]
) -> dict[str, Hit]:
    """Try different evidence only while there is an unresolved identity."""
    name = person.name
    role = person.role if isinstance(person, Leader) else ""

    def collect(rows: list[Hit]) -> dict[str, Hit]:
        return {url: h for h in rows if (url := linkedin(h, name, domain, role))}

    matches = collect(hits)
    if matches:
        return matches
    label = brand(domain)
    queries = [f'"{name}" "{label}" founder']
    job = executive(role)
    if job:
        queries.append(f'"{name}" "{job}" "{label}"')
    queries.append(f'"{name}" "{domain}" co-founder')
    seen: set[str] = set()
    for query in dict.fromkeys(queries):
        rows = await api.find(trace, query, profiles=True)
        matches = collect(rows)
        # Another near-identical search cannot resolve competing profile identities.
        if matches or trace.calls[-1].status not in {"ok", "empty"}:
            break
        # Ignore churn among unrelated search results. Stop when a pivot
        # repeats the same subject evidence or returns no new leads.
        relevant = {
            h.url for h in rows if name.casefold() in (h.title + " " + h.text[:120]).casefold()
        }
        if query != queries[0] and not relevant - seen:
            break
        seen.update(relevant)
    return matches


async def discover(
    result: Result, api: Tavily, browser: Browser | None, max_pages: int, corroborate_all: bool
) -> None:
    p, a = result.profile, result.audit
    source = a.source
    if source is None:
        return
    trace = a.search
    domain = p.domain
    label = brand(domain)
    founders = [person for person in p.key_leadership if "founder" in person.role.casefold()]
    if founders and all(person.linkedin_url for person in founders) and not corroborate_all:
        trace.status = "already_covered"
        return
    hits: list[Hit] = []
    if not founders or corroborate_all:
        hits = await api.find(trace, f'"{label}" {domain} co-founders founded by')
        visited = {identity(v.url) for v in source.visits if v.reason != "missing_links"}
        visited.add(identity(source.url))
        if not founders and sum(v.reason != "missing_links" for v in source.visits) < max_pages:
            for hit in hits:
                if not official(hit, domain) or not founder_names(hit, domain):
                    continue
                url = canonical(source.url, hit.url, domain)
                if not url or identity(url) in visited:
                    continue
                try:
                    async with asyncio.timeout(12):
                        page = await revisit(browser, domain, url, source)
                except (TimeoutError, Error, OSError):
                    page = None
                if not page:
                    a.notes.append("official_recheck_unavailable")
                if page:
                    confirm_page(result, page)
                break
        if (
            not founders
            and not corroborate(hits, domain)
            and not any("founder" in leader.role.casefold() for leader in p.key_leadership)
            and trace.calls[-1].status in ("ok", "empty")
        ):
            hits.extend(
                await api.find(trace, f'"{label}" founders company founding team interview')
            )
        record_founders(result, hits)
        rescore(result)

    targets: list[tuple[str, Leader | FounderCandidate]] = [
        (f"key_leadership[{i}]", person)
        for i, person in enumerate(p.key_leadership)
        if "founder" in person.role.casefold() and not person.linkedin_url
    ]
    targets.extend(
        (f"founder_candidates[{i}]", candidate) for i, candidate in enumerate(p.founder_candidates)
    )
    for field, person in targets:
        if person.name in a.profile_candidates or not re.fullmatch(NAME, person.name):
            continue
        matches = await profile_search(api, trace, person, domain, hits)
        if len(matches) == 1:
            url, h = next(iter(matches.items()))
            # Retain only the identity and employer evidence, not the whole profile.
            context = profile_excerpt(h.text)
            key = cite(trace, field + ".linkedin_candidate", h.model_copy(update={"text": context}))
            person.linkedin_candidate = ProfileCandidate(url=url, source_id=key)
        elif matches:
            a.profile_candidates[person.name] = sorted(matches)
            a.notes.append("ambiguous_external_profile")
    if "ambiguous_external_profile" in a.notes:
        a.notes.append("identity_conflict_requires_independent_evidence")
    trace.status = next(
        (c.status for c in trace.calls if c.status not in ("ok", "empty")),
        "matched" if trace.matches else "no_match",
    )


async def enrich_founders(
    result: Result,
    api: Tavily,
    browser: Browser | None,
    max_pages: int,
    corroborate_all: bool,
    seconds: float,
) -> None:
    """Optional discovery must never invalidate an accepted first-party result."""
    started = perf_counter()
    trace = result.audit.search
    try:
        if seconds <= 0:
            trace.status = "deadline"
            return
        async with asyncio.timeout(seconds):
            await discover(result, api, browser, max_pages, corroborate_all)
    except TimeoutError:
        trace.status = "deadline"
    except Exception as exc:
        trace.status = "search_error"
        result.audit.notes.append("search_error:" + type(exc).__name__)
    finally:
        for call in trace.calls:
            if call.status == "pending":
                call.status = "interrupted"
        usage = result.profile.usage
        usage.tavily_reserved = sum(c.reserved for c in trace.calls)
        usage.tavily_credits = (
            None
            if any(c.credits is None for c in trace.calls)
            else sum(c.credits or 0 for c in trace.calls)
        )
        result.audit.timings_ms["search"] = round((perf_counter() - started) * 1000)
