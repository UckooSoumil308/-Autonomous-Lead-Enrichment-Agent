"""Replay saved public first-party evidence only. Explicit live LLM opt-in."""

import argparse
import asyncio
import hashlib
import json
from pathlib import Path

import httpx

from lead_enrichment.extraction import Audit, context_for, extract
from lead_enrichment.providers import Settings


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("diagnostics", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--live", required=True, choices=["groq", "cloudflare"])
    args = parser.parse_args()
    cfg = Settings.read()
    if cfg.readiness(args.live) != "ready":
        parser.error("Free provider unavailable")
    results = []
    data = json.loads(args.diagnostics.read_bytes())
    async with httpx.AsyncClient(trust_env=False, timeout=12) as client:
        for row in data["results"][:3]:
            audit = Audit.model_validate(row)
            page = audit.source
            if not page:
                continue
            # F passages are post-extraction rechecks and were never in the original prompt.
            page.passages = {k: v for k, v in page.passages.items() if k.startswith("E")}
            if len(page.passages) > 28:
                raise ValueError("Unexpected input size")
            payload = context_for(audit.domain, page)
            result = await extract(client, audit.domain, page, args.live, cfg)
            results.append(
                dict(
                    input_sha256=hashlib.sha256(payload.encode()).hexdigest(),
                    profile=result.profile.model_dump(),
                    notes=result.audit.notes,
                    warnings=result.audit.warnings,
                    quotes=result.audit.supporting_quotes,
                    calls=result.audit.model_calls,
                    timings=result.audit.timings_ms,
                )
            )
            print(
                audit.domain,
                result.profile.status,
                result.profile.target_audience,
                result.audit.provider_status,
                flush=True,
            )
            if result.audit.provider_status in {"rate_limited", "unauthorized"}:
                break
    args.output.write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding="utf8")


if __name__ == "__main__":
    asyncio.run(main())
