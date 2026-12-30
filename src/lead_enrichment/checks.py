"""Phase 1 diagnostics, separate from company enrichment and sample outputs."""

import argparse
import asyncio
import json
from typing import cast

import httpx
from playwright.async_api import Error

from .browser import check_sites
from .providers import Provider, Settings, probe
from .search import search_probe


async def run(args: argparse.Namespace) -> int:
    cfg = Settings.read()
    names: tuple[Provider, ...] = ("groq", "cloudflare")
    results: list[dict[str, object]] = []
    if args.sites:
        try:
            results.extend(await check_sites())
        except (Error, OSError, TimeoutError) as exc:
            results.append(
                {"browser": "chromium", "status": "startup_error", "type": type(exc).__name__}
            )
    if args.search:
        results.append({"search": "tavily", **await search_probe()})
    if args.provider:
        selected = names if args.provider == "both" else (cast(Provider, args.provider),)
        async with httpx.AsyncClient(timeout=25, trust_env=False) as client:
            for name in selected:
                results.append(await probe(client, name, cfg))
    if not results:
        results = [{"provider": name, "status": cfg.readiness(name)} for name in names]
    print(json.dumps(results, indent=2))
    return int(any(item["status"] not in ("ok", "ready") for item in results))


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Check readiness. Without flags, only read local configuration."
    )
    parser.add_argument("--sites", action="store_true", help="Render the three public homepages")
    parser.add_argument("--search", action="store_true", help="Send one keyless Tavily query")
    parser.add_argument(
        "--provider",
        choices=("groq", "cloudflare", "both"),
        help="Test synthetic extraction on confirmed free providers",
    )
    raise SystemExit(asyncio.run(run(parser.parse_args())))


if __name__ == "__main__":
    main()
