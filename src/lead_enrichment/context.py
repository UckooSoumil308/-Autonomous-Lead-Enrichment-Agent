"""Select source-backed evidence within a single cross-page prompt budget."""

import json
import re
from collections import Counter, defaultdict
from math import ceil

from .discovery import AUDIENCE, ROLE
from .homepage import Homepage, Passage, Visit

# Allow roughly 1,000 additional tokens for schema, system prompt and envelope.
EVIDENCE_BUDGET = 2800
MAX_PASSAGES = 28


def estimate(text: str) -> int:
    """Budgeting approximation, separate from provider-reported usage."""
    return max(ceil(len(text.encode("utf8")) / 3), len(re.findall(r"\w+|[^\s\w]", text)))


def passage_cost(item: Passage) -> int:
    return (
        estimate(
            json.dumps(item.model_dump(exclude={"kind"}), ensure_ascii=False, separators=(",", ":"))
        )
        + 6
    )


def bucket(item: Passage) -> str:
    if ROLE.search(item.text) or item.section == "Organization founders":
        return "leadership"
    if AUDIENCE.search(item.text):
        return "audience"
    if item.section in ("Description", "Organization description") or re.search(
        r"\b(about|who we are|mission|our story)\b", item.section, re.I
    ):
        return "overview"
    return "product"


def merge(pages: list[Homepage], visits: list[Visit], stop: str) -> Homepage:
    contacts: dict[str, str] = {}
    profiles: dict[str, str] = {}
    sources: dict[str, str] = {}
    issues: list[str] = []
    groups: dict[str, list[int]] = defaultdict(list)
    entries: list[tuple[Passage, str, int]] = []
    seen: set[str] = set()
    counts: Counter[str] = Counter()
    for page in pages:
        issues.extend(page.issues)
        for key, method in page.contacts.items():
            contacts.setdefault(key, method)
            sources.setdefault(key, page.url)
        for key, context in page.profiles.items():
            profiles.setdefault(key, context)
            sources.setdefault(key, page.url)
        for item in page.passages.values():
            counts["collected_passages"] += 1
            signature = " ".join(item.text.casefold().split())
            if signature in seen:
                counts["duplicates_removed"] += 1
                continue
            seen.add(signature)
            cost = passage_cost(item)
            counts["estimated_before_selection"] += cost
            groups[bucket(item)].append(len(entries))
            entries.append((item, page.url, cost))

    # Prefer explicit metadata, then round-robin sources within each field.
    selected: set[int] = set()
    remaining = EVIDENCE_BUDGET

    def take(indices: list[int], allowance: int, slots: int = MAX_PASSAGES) -> None:
        nonlocal remaining
        for i in indices:
            cost = entries[i][2]
            if slots <= 0:
                break
            if (
                i not in selected
                and cost <= min(allowance, remaining)
                and len(selected) < MAX_PASSAGES
            ):
                selected.add(i)
                slots -= 1
                allowance -= cost
                remaining -= cost

    for group, limit in (
        ("leadership", 800),
        ("audience", 650),
        ("overview", 550),
        ("product", 650),
    ):
        ranks: Counter[str] = Counter()

        ranked = []
        for i in groups[group]:
            passage, url, _ = entries[i]
            ranks[url] += 1
            ranked.append((0 if passage.kind.startswith("json_ld") else ranks[url], i))
        take([i for _, i in sorted(ranked)], limit, slots=7)
    take(list(range(len(entries))), remaining)
    chosen: dict[str, Passage] = {}
    for i in sorted(selected):
        evidence_id = f"E{len(chosen) + 1}"
        item, url, _ = entries[i]
        chosen[evidence_id] = item
        sources[evidence_id] = url
        counts[bucket(item) + "_passages"] += 1
    counts["estimated_evidence_tokens"] = EVIDENCE_BUDGET - remaining
    counts["selected_passages"] = len(chosen)
    counts["evidence_token_target"] = EVIDENCE_BUDGET
    return Homepage(
        url=pages[0].url,
        retrieved_at=pages[0].retrieved_at,
        passages=chosen,
        reserve=[
            (url, item)
            for i, (item, url, _) in enumerate(entries)
            if i not in selected and ROLE.search(item.text)
        ],
        profiles=profiles,
        contacts=contacts,
        sources=sources,
        visits=visits,
        stop_reason=stop,
        issues=issues,
        context_stats=dict(counts),
    )
