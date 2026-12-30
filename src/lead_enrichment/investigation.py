"""Field-directed research. Search results guide navigation and never prove site ownership."""

import re
from dataclasses import dataclass
from typing import Literal
from urllib.parse import urlsplit

from .basis import evaluate
from .extraction import Result, email_purpose
from .grounding import INSTRUCTION, NEGATIVE, OTHER, profile_matches
from .homepage import Homepage, on_site
from .identity import NAME, founder_names, independent, profile_key
from .tavily import Hit


@dataclass(frozen=True)
class Action:
    field: str
    kind: Literal["resolve_identity", "official_profile", "official_contact"]
    query: str
    index: int = 0


def plan(result: Result, limit: int) -> list[Action]:
    p, a = result.profile, result.audit
    src = a.source
    if not src or not src.visits:
        return []
    state = evaluate(result)
    actions = []
    room = sum(v.reason != "missing_links" for v in src.visits) < limit
    for i, person in enumerate(p.key_leadership):
        path = f"key_leadership[{i}].linkedin_url"
        if "founder" not in person.role.lower() or not re.fullmatch(NAME, person.name):
            continue
        if state[path].level == "ambiguous" and a.search.matches.get(
            f"key_leadership[{i}].conflict"
        ):
            actions.append(
                Action(
                    path,
                    "resolve_identity",
                    f'"{person.name}" "{p.domain}" "linkedin.com/in/" founder -site:linkedin.com',
                    i,
                )
            )
        elif room and (
            state[path].level == "missing" or state[path].match_basis == "slug_plus_initial"
        ):
            actions.append(
                Action(
                    path, "official_profile", f'site:{p.domain} "{person.name}" founder linkedin', i
                )
            )
    if room and "contact_emails" in state:
        actions.append(
            Action(
                "contact_emails",
                "official_contact",
                f'site:{p.domain} contact support "@{p.domain}"',
            )
        )
    return actions


def distinguish(
    name: str, domain: str, options: list[str], hits: list[Hit]
) -> tuple[str, Hit] | None:
    """Require a separate publisher explicitly pairing one profile with this founder."""
    allowed = {profile_key(url): url for url in options if profile_key(url)}
    found = {}
    for h in hits:
        if not independent(h, [], domain) or any(
            rx.search(h.text) for rx in (OTHER, NEGATIVE, INSTRUCTION)
        ):
            continue
        links = re.findall(r"https://(?:[a-z]{2,3}\.)?linkedin\.com/in/[\w%-]+/?", h.text, re.I)
        if len(links) != 1 or founder_names(h.model_copy(update={"title": ""}), domain) != {name}:
            continue
        url = allowed.get(profile_key(links[0]))
        if url and re.search(
            rf"(?<!\w){re.escape(name)}(?:\s*[-|:,()]\s*|\s+)(?:LinkedIn:?\s*)?{re.escape(links[0])}",
            h.text,
            re.I,
        ):
            found[url] = h
    return next(iter(found.items())) if len(found) == 1 else None


def accept_page(result: Result, page: Homepage, action: Action) -> bool:
    p, a = result.profile, result.audit
    source = a.source
    if not source or not on_site(urlsplit(page.url).hostname or "", p.domain):
        return False
    if action.kind == "official_contact":
        if p.contact_emails:
            return False
        for email, method in sorted(page.contacts.items()):
            if not on_site(email.partition("@")[2], p.domain) or email_purpose(email) == "unknown":
                continue
            a.field_evidence[f"contact_emails[{len(p.contact_emails)}]"] = [email]
            source.sources[email] = page.url
            source.contacts[email] = method
            p.contact_emails.append(email)
            a.email_purposes[email] = email_purpose(email)
        if not p.contact_emails:
            return False
        a.coverage_points["contacts"] = 15
        a.score_points["contacts"] = (
            12 if all(source.contacts[e] == "visible text" for e in p.contact_emails) else 15
        )
        if "no_matching_company_email_on_visited_pages" in a.notes:
            a.notes.remove("no_matching_company_email_on_visited_pages")
        p.confidence_score = round(sum(a.score_points.values()) / 100, 4)
        return True
    person = p.key_leadership[action.index]
    names = {x.name for x in p.key_leadership} | {c.name for c in p.founder_candidates}
    links = profile_matches(person.name, names, page.profiles)
    if len(links) != 1 or person.linkedin_url:
        return False
    url = links[0]
    key = profile_key(url)
    if not key or any(
        x.linkedin_url and profile_key(x.linkedin_url) == key for x in p.key_leadership
    ):
        return False
    if person.linkedin_candidate and profile_key(person.linkedin_candidate.url) != key:
        a.profile_candidates[person.name] = [person.linkedin_candidate.url, url]
        person.linkedin_candidate = None
        return False
    person.linkedin_candidate = None
    person.linkedin_url = url
    source.profiles[url] = page.profiles[url]
    source.sources[url] = page.url
    a.field_evidence[action.field] = [url]
    return True
