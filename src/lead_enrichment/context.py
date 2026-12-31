"""Select source-backed evidence within a single cross-page prompt budget."""

import json
import re
from collections import Counter, defaultdict
from math import ceil
from urllib.parse import urlsplit

from .discovery import AUDIENCE, ROLE
from .homepage import EXCLUDED, Homepage, Passage, Visit

# Allow roughly 1,000 additional tokens for schema, system prompt and envelope.
EVIDENCE_BUDGET = 2800
MAX_PASSAGES = 28
DISCOVERY_RESERVE = 1
FOUNDING_CUE = re.compile(
    r"\b(?:co[- ]?founders?|founders?|founded|started by|launched by|built by|created by|founding duo|founding team|our story|CEO|CTO|COO|CFO|CPO|president)\b",
    re.I,
)
AUTHORITY_PATH = re.compile(
    r"/(?:about|team|leadership|company|press|newsroom|author|blog|changelog|security|legal|privacy)(?:/|$)",
    re.I,
)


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


def tokens(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]{2,}", text.casefold()))


def near_duplicate(words: set[str], kept: list[set[str]]) -> bool:
    if len(words) < 8:
        return False
    for other in kept:
        if len(other) < 8:
            continue
        union = len(words | other)
        if union and len(words & other) / union >= 0.90:
            return True
    return False


def relevance_score(item: Passage, url: str, brand: str, page_rank: int) -> tuple[int, int]:
    """Deterministic multi-signal passage score (higher priority -> smaller sort key)."""
    if item.kind.startswith("json_ld"):
        return (0, page_rank)
    if item.kind == "byline":
        return (1, page_rank)
    points = 0
    if EXCLUDED.search(item.section):
        points -= 40
    if item.section in {"Page title", "Description", "Organization description"}:
        points += 18
    if FOUNDING_CUE.search(item.text):
        points += 16
    if brand and re.search(rf"(?<!\w){re.escape(brand)}(?!\w)", item.text, re.I):
        points += 6
    if AUTHORITY_PATH.search(urlsplit(url).path):
        points += 5
    unique_words = len(tokens(item.text))
    if 12 <= unique_words <= 90:
        points += 4
    elif unique_words < 5:
        points -= 6
    # Prefer the top items per page slightly while letting strong signals win across pages.
    return (2, page_rank * 2 - points)


def merge(pages: list[Homepage], visits: list[Visit], stop: str) -> Homepage:
    brand = (urlsplit(pages[0].url).hostname or "").removeprefix("www.").split(".")[0]
    contacts: dict[str, str] = {}
    profiles: dict[str, str] = {}
    sources: dict[str, str] = {}
    issues: list[str] = []
    groups: dict[str, list[int]] = defaultdict(list)
    entries: list[tuple[Passage, str, int]] = []
    seen: set[str] = set()
    seen_tokens: list[set[str]] = []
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
            words = tokens(item.text)
            if signature in seen or (
                not item.kind.startswith("json_ld") and near_duplicate(words, seen_tokens)
            ):
                counts["duplicates_removed"] += 1
                continue
            seen.add(signature)
            seen_tokens.append(words)
            cost = passage_cost(item)
            counts["estimated_before_selection"] += cost
            groups[bucket(item)].append(len(entries))
            entries.append((item, page.url, cost))

    # Prefer explicit metadata and high-signal evidence, then keep room for novel vocabulary.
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

    for group, limit, slots in (
        ("leadership", 900, 9),
        ("audience", 600, 6),
        ("overview", 550, 6),
        ("product", 600, 6),
    ):
        ranks: Counter[str] = Counter()
        seen_sections: Counter[str] = Counter()
        ranked = []
        for i in groups[group]:
            passage, url, _ = entries[i]
            ranks[url] += 1
            score = relevance_score(passage, url, brand, ranks[url])
            # Penalize duplicate cards for the exact same person/section inside leadership
            # so other executives (e.g. a co-founder card) are not evicted.
            if group == "leadership" and not passage.kind.startswith("json_ld"):
                seen_sections[passage.section.casefold()] += 1
                if seen_sections[passage.section.casefold()] > 1:
                    score = (score[0], score[1] + 25)
            ranked.append((score, i))
        take([i for _, i in sorted(ranked)], limit, slots=slots)
    # Keep a small reserve for dense passages that did not match regex buckets.
    unmatched = [
        (-len(tokens(entries[i][0].text)), i)
        for i in range(len(entries))
        if i not in selected
        and bucket(entries[i][0]) == "product"
        and len(tokens(entries[i][0].text)) >= 12
    ]
    take([i for _, i in sorted(unmatched)], remaining, slots=DISCOVERY_RESERVE)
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
        research_links=[(page.url, href, label) for page in pages for href, label in page.links],
        extra_passages=[
            (url, item) for i, (item, url, _) in enumerate(entries) if i not in selected
        ],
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
