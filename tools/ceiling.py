"""Isolated diagnostic runner. Execute as a standalone process from the repository root."""

import asyncio
import json
import re
import sqlite3
from collections import defaultdict
from contextlib import ExitStack, closing
from pathlib import Path
from time import time
from unittest.mock import patch
from urllib.parse import urljoin, urlsplit

from pydantic import TypeAdapter

from lead_enrichment import (
    batch,
    context,
    crawl,
    discovery,
    extraction,
    navigation,
    providers,
    tavily,
)
from lead_enrichment.homepage import on_site

ROOT = Path("outputs/phase-6.9")
DOMAINS = "postman.com supabase.com vapi.ai grafana.com vercel.com notion.com stripe.com linear.app".split()
ARMS = {
    "A": (5, False, 28, 2800),
    "B": (10, False, 28, 2800),
    "C": (5, True, 28, 2800),
    "D": (5, False, 56, 5600),
    "E": (10, True, 56, 5600),
}
SOFT = re.compile(
    r"(?:^|/)(blog|events?|legal|privacy|security|investors?|changelog|authors?|press|story)(?:/|$)",
    re.I,
)
HARD = re.compile(
    r"(?:^|/)(?:login|logout|sign-?up|register|auth|customers?|case-studies|integrations|pricing-calculator|partners?|docs/api|terms|jobs|download|unsubscribe|delete|checkout)(?:/|$)",
    re.I,
)


def cached(path, key, **kw):
    if kw:
        raise RuntimeError("Benchmark cannot reserve credits or write to search cache")
    if not path.exists():
        return None
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        row = db.execute(
            "SELECT ts,payload FROM hits WHERE id=? AND ts>?", (key, time() - tavily.TTL)
        ).fetchone()
    if row:
        return row[0], TypeAdapter(list[tavily.Hit]).validate_json(row[1])
    return None


def experiment_candidate(base, href, label, domain, depth, origin):
    link = discovery.candidate(base, href, label, domain, depth, origin)
    if link:
        return link
    url = discovery.canonical(base, href, domain)
    if not url or depth > 2:
        return None
    path = urlsplit(url).path
    if not SOFT.search(path) or len(path.strip("/").split("/")) > 4:
        return None
    category = "support" if re.search(r"privacy|legal|security", path, re.I) else "careers"
    return discovery.Candidate(url, category, depth, origin)


async def experiment():
    cfg = providers.Settings.read()
    if cfg.readiness("cloudflare") != "ready" or not cfg.tavily_enabled:
        raise RuntimeError("Requires confirmed free Cloudflare and configured search cache")
    snapshots, maps, answers = {}, {}, {}
    load, sitemap = crawl.load, crawl.sitemap
    original_offer = crawl.Plan.offer
    original_ignore = discovery.IGNORE

    async def fetch(ctx, link, plan, filtered):
        key = (plan.domain, link.url, link.category == "announcement", filtered)
        if key not in snapshots:
            snapshots[key] = await load(ctx, link, plan, filtered)
        page = snapshots[key]
        info[plan.domain]["rendered"][link.url] = {
            "url": page.url,
            "passages": [p.text for p in page.passages.values()],
            "emails": list(page.contacts),
            "profiles": list(page.profiles),
        }
        return page.model_copy(deep=True)

    async def lookup(base):
        if base not in maps:
            maps[base] = await sitemap(base)
        return maps[base]

    def offer(self, base, href, label, depth, origin):
        original_offer(self, base, href, label, depth, origin)
        try:
            u = urlsplit(urljoin(base, href))
            if u.scheme != "https" or not on_site(u.hostname or "", self.domain):
                return
            path = u.path
            if SOFT.search(path) or discovery.ROLE.search(label):
                entry = self.pending.get(
                    discovery.identity(u._replace(query="", fragment="").geturl())
                )
                info[self.domain]["links"][path] = "eligible" if entry else "excluded_or_seen"
        except ValueError:
            return

    async def complete(client, name, settings, contract, system, payload):
        key = (name, contract.__name__, system, payload)
        if key not in answers:
            response = await providers.complete(client, name, settings, contract, system, payload)
            if response[0]["status"] == "ok":
                answers[key] = response
            else:
                return response
        meta, value = answers[key]
        return dict(meta), value.model_copy(deep=True) if value else None

    original_assemble = extraction.assemble
    for arm, (pages, soft, slots, tokens) in ARMS.items():
        info = defaultdict(lambda: {"rendered": {}, "links": {}, "drafts": []})

        def assemble(
            domain, page, provider, meta, draft, original_assemble=original_assemble, info=info
        ):
            result = original_assemble(domain, page, provider, meta, draft)
            if draft:
                info[domain]["drafts"].append(
                    {
                        "people": [v.name for v in draft.leaders],
                        "overview": bool(draft.overview_first and draft.overview_second),
                        "audience": bool(draft.audience),
                        "rejected": result.audit.warnings,
                    }
                )
            return result

        def report(result, arm=arm, info=info):
            domain = result.profile.domain
            data = {
                "arm": arm,
                "config": ARMS[arm],
                **info[domain],
                **result.model_dump(mode="json"),
            }
            if result.profile.usage.tavily_reserved:
                raise RuntimeError("Search guard failed")
            (ROOT / arm / (domain + ".json")).write_text(
                json.dumps(data, ensure_ascii=False), encoding="utf8"
            )
            print(arm, domain, result.profile.status, result.audit.provider_status, flush=True)

        (ROOT / arm).mkdir(parents=True, exist_ok=True)
        with ExitStack() as stack:
            for module, attr, value in [
                (crawl, "MAX_PAGES", pages),
                (batch, "MAX_PAGES", pages),
                (crawl, "load", fetch),
                (crawl, "sitemap", lookup),
                (crawl.Plan, "offer", offer),
                (discovery, "IGNORE", HARD if soft else original_ignore),
                (crawl, "candidate", experiment_candidate if soft else discovery.candidate),
                (context, "MAX_PASSAGES", slots),
                (context, "EVIDENCE_BUDGET", tokens),
                (tavily, "cache", cached),
                (extraction, "assemble", assemble),
                (extraction, "complete", complete),
                (navigation, "complete", complete),
            ]:
                stack.enter_context(patch.object(module, attr, value))
            await batch.run_batch(
                DOMAINS, cfg, mode="cloudflare", max_pages=pages, search_budget=0, report=report
            )


if __name__ == "__main__":
    asyncio.run(experiment())
