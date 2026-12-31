"""Enrich a single domain or a JSON list of domains."""

import argparse
import asyncio
import json
import os
import sys
from contextlib import nullcontext
from pathlib import Path
from tempfile import NamedTemporaryFile
from time import perf_counter

import httpx

from .batch import MAX_CONCURRENCY, run_batch, run_site
from .crawl import MAX_PAGES, crawl
from .extraction import Result
from .homepage import Homepage, normalize_domain
from .navigation import Navigator
from .providers import Settings
from .recovery import EXTENDED_PAGES
from .scheduler import Mode, Scheduler
from .tavily import SearchBudget, Tavily
from .terminal import Terminal


def parse_budget(value: str) -> SearchBudget:
    if value == "auto":
        return "auto"
    if not value.isdecimal():
        raise argparse.ArgumentTypeError("Use auto or a nonnegative integer")
    return int(value)


async def run(
    domain: str,
    provider: Mode,
    cfg: Settings,
    max_pages: int = MAX_PAGES,
    search_budget: SearchBudget | None = "auto",
    corroborate: bool = False,
    adaptive_pages: int | None = None,
) -> Result:
    async with httpx.AsyncClient(timeout=12, trust_env=False) as client:
        search = (
            Tavily(client, cfg, search_budget)
            if search_budget is not None and cfg.tavily_key and cfg.tavily_enabled
            else None
        )
        scheduler = Scheduler(client, cfg, provider)
        navigator = Navigator(scheduler)

        async def fetch(target: str, limit: int) -> Homepage:
            return await crawl(target, limit, navigator.choose, search is not None)

        result = await run_site(
            normalize_domain(domain),
            max_pages,
            fetch,
            scheduler,
            search=search,
            corroborate=corroborate,
            adaptive_pages=adaptive_pages,
        )
        navigator.account(result)
        return result


def write_json(path: Path, record: object) -> None:
    payload = json.dumps(record, ensure_ascii=False, indent=2, allow_nan=False)
    with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as tmp:
        try:
            tmp.write(payload + "\n")
        except OSError:
            tmp.close()
            Path(tmp.name).unlink(missing_ok=True)
            raise
    try:
        os.replace(tmp.name, path)
    finally:
        Path(tmp.name).unlink(missing_ok=True)


def export(result: Result, directory: Path) -> None:
    write_json(directory / "diagnostics.json", result.audit.model_dump(mode="json"))
    write_json(directory / "output.json", result.profile.model_dump(mode="json"))


def export_batch(results: list[Result], directory: Path, elapsed_ms: int) -> None:
    summary = {
        "elapsed_ms": elapsed_ms,
        "domains": len(results),
        "statuses": {
            s: sum(r.profile.status == s for r in results)
            for s in ("complete", "partial", "failed")
        },
        "tavily_credits": None
        if any(r.profile.usage.tavily_credits is None for r in results)
        else sum(r.profile.usage.tavily_credits or 0 for r in results),
        "tavily_reserved": sum(r.profile.usage.tavily_reserved for r in results),
        "tavily_cache_hits": sum(c.cached for r in results for c in r.audit.search.calls),
        "provider_calls": sum(len(r.audit.model_calls) for r in results),
        "fallbacks": sum("provider_fallback" in r.audit.notes for r in results),
    }
    write_json(
        directory / "diagnostics.json",
        {"summary": summary, "results": [r.audit.model_dump(mode="json") for r in results]},
    )
    write_json(directory / "output.json", [r.profile.model_dump(mode="json") for r in results])


def report(result: Result) -> None:
    p, a = result.profile, result.audit
    provider = p.usage.provider if a.model_calls else "no call"
    print(
        f"{p.domain} | {p.status} | {provider} | {a.provider_status} | {a.timings_ms.get('total', 0) / 1000:.2f}s",
        flush=True,
    )
    if a.source:
        for visit in a.source.visits:
            print(f"  {visit.reason} | {visit.outcome} | {visit.url}")
        selected = a.source.context_stats.get("selected_passages", len(a.source.passages))
        print(f"  {a.source.stop_reason} | {selected} model passages")
    if a.search.status != "not_requested":
        print(
            f"  search {a.search.status} | {len(p.founder_candidates)} external founders | Tavily credits {p.usage.tavily_credits}"
        )
    for note in a.notes:
        if note.startswith(("provider_", "skipped:")):
            print(f"  {note}")
    for warning in a.warnings:
        print(f"Warning: {warning}")


def prompt_domains(ui: Terminal) -> list[str]:
    while True:
        try:
            line = ui.prompt().strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return []
        if line.lower() in {"q", "quit", "exit"}:
            return []
        values = line.replace(",", " ").split()
        if not values:
            ui.error("Enter at least one domain.")
            continue
        try:
            for value in values:
                normalize_domain(value)
        except ValueError:
            ui.error(f"Invalid domain: {value}. Use a bare domain such as stripe.com.")
            continue
        return values


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Enrich public company domains using confirmed free models."
    )
    parser.add_argument(
        "domains",
        nargs="*",
        help="Bare domains separated by spaces. Omit to enter them interactively.",
    )
    parser.add_argument("--input", type=Path, help="UTF-8 JSON array of bare domains")
    parser.add_argument(
        "--provider",
        choices=("auto", "groq", "cloudflare"),
        default="auto",
        help="Default auto tries Groq then Cloudflare. A named provider pins the run.",
    )
    parser.add_argument(
        "--concurrency", type=int, choices=range(1, MAX_CONCURRENCY + 1), default=MAX_CONCURRENCY
    )
    parser.add_argument(
        "--output-dir", type=Path, help="Directory for output.json and diagnostics.json"
    )
    parser.add_argument(
        "--max-pages",
        type=int,
        choices=range(1, MAX_PAGES + 1),
        default=None,
        help="Explicit page limit. Omit to allow adaptive follow-ups up to 10 pages.",
    )
    parser.add_argument(
        "--search-budget",
        type=parse_budget,
        default="auto",
        help="Adaptive by default. Optional nonnegative search cap, 0 uses cache only.",
    )
    parser.add_argument(
        "--no-search", action="store_true", help="Skip external enrichment including cache"
    )
    parser.add_argument(
        "--corroborate", action="store_true", help="Also check founders who already have profiles"
    )
    args = parser.parse_args()
    budget = None if args.no_search else args.search_budget
    ui = None
    if not args.input and not args.domains and sys.stdin and sys.stdin.isatty():
        ui = Terminal()
        ui.welcome(Settings.read(), args.provider, budget)
        args.domains = prompt_domains(ui)
        if not args.domains:
            return 0
    if bool(args.input) == bool(args.domains):
        parser.error("Use positional domains or --input, exactly one of the two.")
    try:
        raw = json.loads(args.input.read_text(encoding="utf-8-sig")) if args.input else args.domains
        if not isinstance(raw, list) or not raw or not all(isinstance(d, str) for d in raw):
            raise ValueError
        domains = [normalize_domain(d) for d in raw]
    except (OSError, ValueError):
        parser.error("Supply a nonempty list of valid bare domains or a readable JSON array.")
    batch = bool(args.input) or len(domains) > 1
    directory = args.output_dir or Path("outputs") / ("batch" if batch else domains[0])
    if args.input and any(
        args.input.resolve() == (directory / name).resolve()
        for name in ("output.json", "diagnostics.json")
    ):
        parser.error("Choose an output directory separate from the input file.")
    try:
        directory.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile(dir=directory):
            pass
        cfg = Settings.read()
        start = perf_counter()
        show = ui.report if ui else report
        max_pages = MAX_PAGES if args.max_pages is None else args.max_pages
        adaptive_pages = EXTENDED_PAGES if args.max_pages is None else None
        with ui.start(domains) if ui else nullcontext():
            if batch:
                results = asyncio.run(
                    run_batch(
                        domains,
                        cfg,
                        args.provider,
                        max_pages=max_pages,
                        concurrency=args.concurrency,
                        report=show,
                        search_budget=budget,
                        corroborate=args.corroborate,
                        adaptive_pages=adaptive_pages,
                    )
                )
                elapsed = round((perf_counter() - start) * 1000)
                export_batch(results, directory, elapsed)
                if not ui:
                    print(f"{len(results)} unique domains in {elapsed / 1000:.2f}s")
            else:
                result = asyncio.run(
                    run(
                        domains[0],
                        args.provider,
                        cfg,
                        max_pages,
                        budget,
                        args.corroborate,
                        adaptive_pages,
                    )
                )
                results = [result]
                show(result)
                export(result, directory)
    except OSError:
        parser.error(
            "Cannot read configuration or write results. Check local access and output path."
        )
    if ui:
        ui.finish(directory, perf_counter() - start)
    else:
        print(directory / "output.json")
    if all(r.profile.status == "failed" for r in results):
        return 2
    return int(any(r.profile.status != "complete" for r in results))


if __name__ == "__main__":
    raise SystemExit(main())
