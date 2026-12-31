"""Targeted follow-ups after initial evidence acceptance."""

import asyncio
import re
from datetime import UTC, datetime
from urllib.parse import urlsplit

import httpx
from playwright.async_api import Browser, Error

from .basis import Decision
from .context import bucket, passage_cost
from .discovery import identity, targeted_candidate
from .extraction import FounderCandidate, Result, email_purpose, total_tokens
from .founders import confirm_page, rescore, revisit
from .grounding import audience_context
from .homepage import EMAIL, Homepage, Passage, on_site, public_host
from .investigation import Action, accept_page
from .navigation import Navigator
from .scheduler import Scheduler

EXTENDED_PAGES = 10


def gaps(result: Result) -> set[str]:
    p, a = result.profile, result.audit
    missing = set()
    if not p.contact_emails:
        missing.add("email")
    elif all(a.email_purposes.get(e) == "vulnerability_disclosure" for e in p.contact_emails):
        # Security disclosure satisfies email existence, while privacy/legal/general
        # contacts remain worth checking on one low-cost page if available.
        missing.add("contact_privacy")
    if not p.key_leadership or p.founder_candidates:
        missing.add("people")
    if any(
        "founder" in person.role.lower()
        and not person.linkedin_url
        and not person.linkedin_candidate
        for person in p.key_leadership
    ):
        missing.add("profiles")
    if not p.company_overview:
        missing.add("product")
    if not p.target_audience:
        missing.add("audience")
    return missing


def parse_security(text: str, url: str, domain: str) -> dict[str, str]:
    fields: dict[str, list[str]] = {}
    for line in text.splitlines():
        key, sep, value = line.partition(":")
        if sep and not key.startswith("#"):
            fields.setdefault(key.lower(), []).append(value.strip())
    expires = fields.get("expires", [])
    if len(expires) != 1:
        return {}
    try:
        expiry = datetime.fromisoformat(expires[0].replace("Z", "+00:00"))
        if expiry.tzinfo is None or expiry <= datetime.now(UTC):
            return {}
    except ValueError:
        return {}
    if fields.get("canonical") and url not in fields["canonical"]:
        return {}
    found = {}
    for value in fields.get("contact", []):
        email = value.removeprefix("mailto:").lower()
        if (
            value.startswith("mailto:")
            and EMAIL.fullmatch(email)
            and on_site(email.partition("@")[2], domain)
        ):
            found[email] = "security.txt"
    return found


async def security_contact(result: Result, client: httpx.AsyncClient) -> bool:
    src = result.audit.source
    if not src:
        return False
    origin = urlsplit(src.url)
    url = f"https://{origin.netloc}/.well-known/security.txt"
    if origin.scheme != "https" or not await public_host(origin.hostname or ""):
        return False
    try:
        async with client.stream("GET", url, timeout=4, follow_redirects=False) as response:
            if (
                response.status_code != 200
                or "text/plain" not in response.headers.get("content-type", "").lower()
            ):
                return False
            raw = bytearray()
            async for chunk in response.aiter_bytes(4096):
                raw.extend(chunk)
                if len(raw) > 16384:
                    return False
        contacts = parse_security(raw.decode("utf8"), url, result.profile.domain)
    except (httpx.HTTPError, UnicodeError, ValueError):
        return False
    if not contacts:
        return False
    page = Homepage(
        url=url, retrieved_at=datetime.now(UTC), passages={}, profiles={}, contacts=contacts
    )
    accepted = accept_page(result, page, Action("contact_emails", "official_contact", ""))
    if accepted:
        for email in contacts:
            if email in result.profile.contact_emails:
                result.audit.email_purposes[email] = "vulnerability_disclosure"
    return accepted


def shortlist(
    result: Result, *, exclude_categories: set[str] | None = None
) -> dict[str, tuple[str, str, str]]:
    source = result.audit.source
    if not source:
        return {}
    missing = gaps(result)
    visited = {identity(v.url) for v in source.visits} | {identity(source.url)}
    names = [p.name.lower().replace(" ", "-") for p in result.profile.founder_candidates]
    choices: dict[str, tuple[int, str, str, str]] = {}
    blocked = exclude_categories or set()
    for base, href, label in source.research_links:
        link = targeted_candidate(base, href, label, result.profile.domain, missing, names)
        if not link or link.category in blocked:
            continue
        variants = [link.url]
        parsed = urlsplit(link.url)
        stripped = re.sub(r"^/[a-z]{2}(?:-[a-z]{2})?(?=/)", "", parsed.path, flags=re.I)
        if (
            stripped != parsed.path
            and not parsed.path.lower().startswith("/en/")
            and any(name in stripped.lower() for name in names)
        ):
            # Offer the unlocalized sibling alongside a localized founder article.
            variants.insert(0, parsed._replace(path=stripped).geturl())
        for candidate_url in variants:
            if identity(candidate_url) in visited:
                continue
            path = urlsplit(candidate_url).path.lower()
            localized = bool(
                re.match(r"^(?:[a-z]{2}(?:-[a-z]{2})?)/", path.lstrip("/"))
                and not path.lstrip("/").startswith("en/")
            )
            direct_contact = link.category == "contact" and bool(
                re.search(r"/(?:legal/privacy|privacy|security|contact|press)(?:/|$)", path)
            )
            noisy_help = link.category == "contact" and "/help/category/" in path
            priority = (
                100 * sum(name in path for name in names)
                + 20 * ("founder" in path or "founder" in label.lower())
                + 15 * direct_contact
                + 10 * (link.category == "contact")
                - 30 * localized
                - 15 * noisy_help
            )
            key = identity(candidate_url)
            prior = choices.get(key)
            if prior is None or priority > prior[0]:
                choices[key] = (priority, candidate_url, label[:90], link.category)
    ordered = sorted(choices.values(), key=lambda value: -value[0])[:6]
    return {
        f"P{i}": (url, label, category) for i, (_, url, label, category) in enumerate(ordered, 1)
    }


def reconcile_candidates(result: Result) -> None:
    p, a = result.profile, result.audit
    index = {person.name.casefold(): i for i, person in enumerate(p.key_leadership)}
    if not any(c.name.casefold() in index for c in p.founder_candidates):
        return
    retained: list[FounderCandidate] = []
    matches = {
        key: value
        for key, value in a.search.matches.items()
        if not key.startswith("founder_candidates[")
    }
    for i, candidate in enumerate(p.founder_candidates):
        old = f"founder_candidates[{i}]"
        if candidate.name.casefold() in index:
            j = index[candidate.name.casefold()]
            path = f"key_leadership[{j}]"
            matches[path + ".corroboration"] = list(
                dict.fromkeys(matches.get(path + ".corroboration", []) + candidate.source_ids)
            )
            person = p.key_leadership[j]
            if (
                not person.linkedin_url
                and not person.linkedin_candidate
                and candidate.linkedin_candidate
            ):
                person.linkedin_candidate = candidate.linkedin_candidate
                matches[path + ".linkedin_candidate"] = [candidate.linkedin_candidate.source_id]
        else:
            new = f"founder_candidates[{len(retained)}]"
            for key, value in a.search.matches.items():
                if key == old or key.startswith(old + "."):
                    matches[new + key[len(old) :]] = value
            retained.append(candidate)
    a.search.matches = matches
    p.founder_candidates = retained
    rescore(result)


def add_evidence(result: Result, page: Homepage) -> None:
    source = result.audit.source
    if not source:
        return
    source.research_links.extend((page.url, href, label) for href, label in page.links)
    source.extra_passages.extend((page.url, item) for item in page.passages.values())
    missing = gaps(result)
    if missing & {"email", "contact_privacy"}:
        if "email" in missing:
            accept_page(result, page, Action("contact_emails", "official_contact", ""))
        else:
            # Append verified non-disclosure addresses without replacing existing contacts.
            p, a = result.profile, result.audit
            if on_site(urlsplit(page.url).hostname or "", p.domain):
                for email, method in sorted(page.contacts.items()):
                    purpose = email_purpose(email)
                    if (
                        email not in p.contact_emails
                        and on_site(email.partition("@")[2], p.domain)
                        and purpose not in {"unknown", "vulnerability_disclosure"}
                    ):
                        a.field_evidence[f"contact_emails[{len(p.contact_emails)}]"] = [email]
                        source.sources[email] = page.url
                        source.contacts[email] = method
                        p.contact_emails.append(email)
                        a.email_purposes[email] = purpose
                if any(
                    a.email_purposes.get(e) != "vulnerability_disclosure" for e in p.contact_emails
                ):
                    a.score_points["contacts"] = (
                        12
                        if all(source.contacts[e] == "visible text" for e in p.contact_emails)
                        else 15
                    )
                    p.confidence_score = round(sum(a.score_points.values()) / 100, 4)
    if "people" in gaps(result):
        confirm_page(result, page)
        reconcile_candidates(result)
        rescore(result)
    if "profiles" in gaps(result):
        for i, person in enumerate(result.profile.key_leadership):
            if not person.linkedin_url and "founder" in person.role.lower():
                if accept_page(
                    result,
                    page,
                    Action(f"key_leadership[{i}].linkedin_url", "official_profile", "", i),
                ):
                    rescore(result)


def targeted_context(result: Result) -> Homepage | None:
    source = result.audit.source
    missing = gaps(result)
    if not source or not missing & {"product", "audience", "people"}:
        return None
    allowed = set()
    if "people" in missing:
        allowed.add("leadership")
    if missing & {"product", "audience"}:
        allowed.update({"overview", "product", "audience"})
    selected: dict[str, Passage] = {}
    urls = {}
    remaining = 2800
    seen = {p.text for p in source.passages.values()}
    for url, item in source.extra_passages:
        cost = passage_cost(item)
        if bucket(item) not in allowed or cost > remaining or item.text in seen:
            continue
        key = f"R{len(selected) + 1}"
        selected[key] = item
        urls[key] = url
        remaining -= cost
        seen.add(item.text)
        if len(selected) >= 28:
            break
    if not selected:
        return None
    return source.model_copy(
        update={
            "passages": selected,
            "sources": urls,
            "contacts": {},
            "profiles": {},
            "reserve": [],
        }
    )


def merge_recovery(result: Result, recovered: Result) -> None:
    p, a = result.profile, result.audit
    source, extra = a.source, recovered.audit.source
    if not source or not extra:
        return
    for attr, fields, score in (
        ("company_overview", ["company_overview.first", "company_overview.second"], "overview"),
        ("target_audience", ["target_audience"], "audience"),
    ):
        value = getattr(recovered.profile, attr)
        if getattr(p, attr) or not value:
            continue
        setattr(p, attr, value)
        for field in fields:
            refs = recovered.audit.field_evidence.get(field, [])
            a.field_evidence[field] = refs
            a.supporting_quotes[field] = recovered.audit.supporting_quotes.get(field, {})
            for key in refs:
                source.passages[key] = extra.passages[key]
                source.sources[key] = extra.sources[key]
        a.score_points[score] = recovered.audit.score_points[score]
        a.coverage_points[score] = recovered.audit.coverage_points[score]
        if attr == "target_audience":
            quotes = dict(a.supporting_quotes.get("target_audience", {}))
            detailed = audience_context(source, value, quotes)
            if detailed != value:
                p.target_audience = detailed
                a.supporting_quotes["target_audience"] = quotes
                a.field_evidence["target_audience"] = list(quotes)
                a.score_points["audience"] = min(a.score_points["audience"], 18)
                if "audience_task_from_product_metadata" not in a.notes:
                    a.notes.append("audience_task_from_product_metadata")
    # Preserve accepted identities and append only independently verified claims.
    known = {person.name.casefold() for person in p.key_leadership}
    for i, person in enumerate(recovered.profile.key_leadership):
        if person.name.casefold() in known:
            continue
        old = f"key_leadership[{i}]"
        refs = recovered.audit.field_evidence.get(old, [])
        if not refs or any(key not in extra.passages for key in refs):
            continue
        new = f"key_leadership[{len(p.key_leadership)}]"
        for key in refs:
            source.passages[key] = extra.passages[key]
            source.sources[key] = extra.sources[key]
        a.field_evidence[new] = refs
        p.key_leadership.append(person)
        known.add(person.name.casefold())
    reconcile_candidates(result)
    rescore(result)
    if p.company_overview and "missing_or_unsupported_overview" in a.warnings:
        a.warnings.remove("missing_or_unsupported_overview")
        a.rejected_sentences.clear()
    if p.target_audience and "missing_or_unsupported_audience" in a.warnings:
        a.warnings.remove("missing_or_unsupported_audience")
    if not a.warnings and a.provider_status == "ok":
        p.status = "complete"
    p.confidence_score = round(sum(a.score_points.values()) / 100, 4)
    a.model_calls.extend(
        {**call, "stage": "targeted_context"} for call in recovered.audit.model_calls
    )
    p.usage.input_tokens = total_tokens(a.model_calls, "prompt_tokens")
    p.usage.completion_tokens = total_tokens(a.model_calls, "completion_tokens")
    if recovered.profile.usage.estimated_cost_usd is None:
        p.usage.estimated_cost_usd = None


async def recover(
    result: Result,
    scheduler: Scheduler,
    browser: Browser | None,
    deadline: float,
    max_pages: int,
    *,
    adaptive_pages: int | None = None,
) -> None:
    src = result.audit.source
    if not src or not src.visits or not gaps(result):
        return
    if "email" in gaps(result):
        accepted = await security_contact(result, scheduler.client)
        result.audit.decisions.append(
            Decision(
                field="contact_emails",
                action="security_txt",
                outcome="verified" if accepted else "no_new_evidence",
            )
        )
    navigator = Navigator(scheduler)
    cap = (
        max_pages if adaptive_pages is None else max(max_pages, min(EXTENDED_PAGES, adaptive_pages))
    )
    failed_categories: set[str] = set()
    try:
        while gaps(result) and sum(v.reason != "missing_links" for v in src.visits) < cap:
            reserve = (
                15
                if (src.extra_passages and gaps(result) & {"people", "product", "audience"})
                else 8
            )
            if deadline - asyncio.get_running_loop().time() < reserve:
                break
            options = shortlist(result, exclude_categories=failed_categories)
            if not options:
                break
            selected = await navigator.choose(
                {
                    "STOP": "Stop if none of these sources can help the unresolved fields.",
                    **{
                        key: f"Missing {sorted(gaps(result))}; {urlsplit(value[0]).path[:160]} | {value[1]} | {value[2]}"
                        for key, value in options.items()
                    },
                }
            )
            if selected == "STOP":
                break
            url, _label, category = options.get(selected or "", next(iter(options.values())))
            decision = Decision(
                field=",".join(sorted(gaps(result))),
                action="targeted_page",
                outcome="no_new_evidence",
            )
            result.audit.decisions.append(decision)
            before = (
                len(result.profile.key_leadership)
                + len(result.profile.contact_emails)
                + sum(bool(x.linkedin_url) for x in result.profile.key_leadership)
            )
            try:
                async with asyncio.timeout(7):
                    page = await revisit(browser, result.profile.domain, url, src)
            except (TimeoutError, Error, OSError):
                page = None
            if page:
                add_evidence(result, page)
                after = (
                    len(result.profile.key_leadership)
                    + len(result.profile.contact_emails)
                    + sum(bool(x.linkedin_url) for x in result.profile.key_leadership)
                )
                if after > before:
                    decision.outcome = "verified"
            if decision.outcome != "verified":
                # Move on to an untried gap category rather than looping on weak links.
                failed_categories.add(category)
        if deadline - asyncio.get_running_loop().time() > 8 and (extra := targeted_context(result)):
            prior = gaps(result)
            before_leaders = len(result.profile.key_leadership)
            before_emails = len(result.profile.contact_emails)
            src.context_stats["additional_passages"] = len(extra.passages)
            src.context_stats["additional_estimated_tokens"] = sum(
                passage_cost(item) for item in extra.passages.values()
            )
            recovered = await scheduler.enrich(result.profile.domain, extra, deadline=deadline)
            merge_recovery(result, recovered)
            gained = bool(prior - gaps(result)) or (
                len(result.profile.key_leadership) > before_leaders
                or len(result.profile.contact_emails) > before_emails
            )
            result.audit.decisions.append(
                Decision(
                    field=",".join(sorted(prior)),
                    action="targeted_context",
                    outcome="verified" if gained else "no_new_evidence",
                )
            )
    finally:
        navigator.account(result)
