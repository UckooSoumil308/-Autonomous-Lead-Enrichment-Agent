"""Resolve local evidence IDs into field-level decisions without asking the model to grade itself."""

from collections.abc import Sequence
from typing import TYPE_CHECKING, Literal

from pydantic import BaseModel, Field

from .identity import person_key, profile_key

if TYPE_CHECKING:
    from .extraction import FounderCandidate, Leader, Result

type Level = Literal["verified", "corroborated", "probable", "ambiguous", "missing", "unavailable"]


class Citation(BaseModel):
    id: str
    url: str
    excerpt: str
    title: str = ""


class FieldBasis(BaseModel):
    level: Level
    confidence: Literal["high", "medium", "low"]
    reason: str
    citations: list[Citation] = Field(default_factory=list)
    identity_key: str | None = None
    match_basis: str | None = None


class Decision(BaseModel):
    field: str
    action: str
    outcome: str


def citation(result: "Result", field: str, key: str) -> Citation | None:
    audit = result.audit
    src = audit.source
    if hit := audit.search.evidence.get(key):
        return Citation(id=key, url=hit.url, title=hit.title, excerpt=hit.text)
    if not src:
        return None
    url = src.sources.get(key, src.url)
    if item := src.passages.get(key):
        quote = audit.supporting_quotes.get(field, {}).get(key, item.text)
        return Citation(
            id=key, url=url, title=item.section, excerpt=quote if quote in item.text else item.text
        )
    if key in src.contacts or key in src.profiles:
        return Citation(id=key, url=url, excerpt=src.profiles.get(key) or key)
    return None


def evaluate(result: "Result") -> dict[str, FieldBasis]:
    p, a = result.profile, result.audit
    fields: dict[str, FieldBasis] = {}

    def add(
        path: str,
        level: Level,
        reason: str,
        *,
        identity: str | None = None,
        match: str | None = None,
        extra: list[str] | None = None,
    ) -> None:
        ids = a.field_evidence.get(path, []) + a.search.matches.get(path, []) + (extra or [])
        refs = [ref for k in dict.fromkeys(ids) if (ref := citation(result, path, k))]
        if level in {"verified", "corroborated", "probable"} and not refs:
            level, reason = "unavailable", "missing_citation"
        if level == "missing" and not a.source:
            level, reason = "unavailable", "site_unavailable"
        fields[path] = FieldBasis(
            level=level,
            reason=reason,
            citations=refs,
            confidence="high"
            if level == "verified"
            else "medium"
            if level in {"corroborated", "probable"}
            else "low",
            identity_key=identity,
            match_basis=match,
        )

    for path, value in [
        ("company_overview.first", p.company_overview),
        ("company_overview.second", p.company_overview),
        ("target_audience", p.target_audience),
    ]:
        if value:
            add(path, "verified", "supported_by_site_passage")
        elif a.provider_status != "ok":
            add(path, "unavailable", a.provider_status)
        else:
            add(path, "missing", "insufficient_supported_text")
    if not p.contact_emails:
        add("contact_emails", "missing", "no_company_address_found")
    for i, email in enumerate(p.contact_emails):
        method = a.source.contacts.get(email, "unknown") if a.source else "unknown"
        add(f"contact_emails[{i}]", "verified", "published_on_site:" + method)
    if not p.key_leadership:
        add("key_leadership", "missing", "no_verified_site_leader")
    groups: dict[str, Sequence[Leader | FounderCandidate]] = {
        "key_leadership": p.key_leadership,
        "founder_candidates": p.founder_candidates,
    }
    for group, people in groups.items():
        for i, person in enumerate(people):
            path = f"{group}[{i}]"
            external = group == "founder_candidates"
            url = getattr(person, "linkedin_url", None)
            key = profile_key(url) if url else person_key(person.name, p.domain)
            corroboration = a.search.matches.get(path + ".corroboration", [])
            add(
                path,
                "corroborated" if external else "verified",
                "independent_founder_sources"
                if external
                else "official_and_external"
                if corroboration
                else "official_identity",
                identity=key,
                extra=corroboration,
            )
            link = path + ".linkedin_url"
            if url:
                add(
                    link,
                    "verified",
                    "official_profile_link",
                    identity=key,
                    match="exact_first_party",
                )
            elif person.name in a.profile_candidates:
                add(
                    link,
                    "ambiguous",
                    "competing_profiles",
                    identity=key,
                    match="ambiguous_conflict",
                    extra=a.search.matches.get(path + ".conflict", []),
                )
            elif candidate := person.linkedin_candidate:
                hit = a.search.evidence.get(candidate.source_id)
                full = (
                    hit
                    and person.name.casefold()
                    in (hit.title + " " + hit.text.lstrip("# ")[: len(person.name)]).casefold()
                )
                add(
                    link,
                    "probable",
                    "external_only",
                    identity=profile_key(candidate.url),
                    match="published_name_link"
                    if hit and not profile_key(hit.url)
                    else "name_company_role"
                    if full
                    else "slug_plus_initial",
                    extra=a.search.matches.get(path + ".linkedin_candidate", [])
                    + a.search.matches.get(path + ".independent", []),
                )
            else:
                add(link, "missing", "no_accepted_profile", identity=key)
    return fields


def failure_category(status: str, code: object = None) -> str | None:
    if code == 429 or status == "rate_limited":
        return "rate_limit"
    if code == 402 or status in {"quota", "monthly_guard", "budget_exhausted"}:
        return "quota"
    if code in (401, 403) or status in {"unauthorized", "denied"}:
        return "authorization"
    if code == 400 or status in {
        "invalid_request",
        "invalid_contract",
        "invalid_response",
        "truncated",
        "unknown_repair_reference",
    }:
        return "validation"
    if isinstance(code, int) and code >= 500:
        return "upstream"
    if status in {"timeout", "domain_deadline", "deadline", "interrupted", "cancelled"}:
        return "timeout"
    if status in {"network_error", "search_unavailable"}:
        return "transport"
    return None if status in {"ok", "empty"} else "other"


def finalize(result: "Result") -> None:
    a = result.audit
    a.field_basis = evaluate(result)
    for call in a.model_calls:
        if category := failure_category(str(call["status"]), call.get("http")):
            call["failure_category"] = category
    for lookup in a.search.calls:
        lookup.failure_category = failure_category(lookup.status, lookup.http)
    a.execution_status = (
        "failed"
        if not a.source
        else "degraded"
        if (
            a.provider_status != "ok"
            or a.search.status not in {"not_requested", "already_covered", "matched", "no_match"}
            or any(w.startswith(("incomplete_visit", "crawl_deadline")) for w in a.warnings)
        )
        else "succeeded"
    )
    a.data_completeness = (
        "complete"
        if all(f.level == "verified" for f in a.field_basis.values())
        else "partial"
        if any(f.citations for f in a.field_basis.values())
        else "empty"
    )
