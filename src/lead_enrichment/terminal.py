"""Interactive presentation only. Keep the scriptable CLI output unchanged."""

from pathlib import Path

from rich.console import Console
from rich.status import Status
from rich.text import Text

from .extraction import Result
from .providers import Provider, Settings
from .tavily import SearchBudget

MINT = "#47dfb2"
BLUE = "#629cff"
LOGO = (
    "    ▄     ██       ███████  ▄█████▄  ██████▄",
    "  ▄███▄   ██       ██       ██   ██  ██   ██",
    "▄██▀ ▀██▄ ██       ██████   ███████  ██   ██",
    "▀██▄ ▄██▀ ██       ██       ██   ██  ██   ██",
    "  ▀███▀   ███████  ███████  ██   ██  ██████▀",
    "    ▀",
)
SHADES = ("#5af2bc", "#47dfc3", "#3dd2dd", "#4eb9f4", BLUE, "#9785fa")


class Terminal:
    def __init__(self, console: Console | None = None):
        self.console = console or Console(highlight=False)
        self.done = 0
        self.total = 0

    def welcome(self, cfg: Settings, provider: str, budget: SearchBudget | None) -> None:
        c = self.console
        c.print()
        if c.width >= 47 and c.encoding.lower().replace("-", "") == "utf8":
            for line, color in zip(LOGO, SHADES, strict=True):
                c.print(Text("  " + line, style=color))
        c.print(Text("  Lead Enrichment Agent", style=f"bold {MINT}"))
        providers: tuple[Provider, ...] = ("groq", "cloudflare")
        order = [
            name
            for name in providers
            if provider in ("auto", name) and cfg.readiness(name) == "ready"
        ]
        models = " > ".join(name.title() for name in order) or "unconfigured"
        if budget is None or not cfg.tavily_enabled or not cfg.tavily_key:
            search = "off"
        elif budget == 0:
            search = "cache only"
        elif budget == "auto":
            search = "adaptive"
        else:
            search = f"up to {budget} searches"
        c.print(Text.assemble(("  Model   ", "dim"), models))
        c.print(Text.assemble(("  Tavily  ", "dim"), search))
        c.print()
        c.print(Text("  Enter one or more domains", style="bold"))
        c.print(Text("  stripe.com, linear.app", style=BLUE))
        c.print(Text("  Enter to run   /   q to quit", style="dim"))
        c.print()

    def prompt(self) -> str:
        self.console.print(Text("  domains > ", style=f"bold {MINT}"), end="")
        return input("")

    def error(self, message: str) -> None:
        self.console.print(Text("  ! " + message, style="yellow"))

    def start(self, domains: list[str]) -> Status:
        self.total = len(set(domains))
        label = domains[0] if self.total == 1 else f"{self.total} domains"
        self.console.print()
        self.progress = self.console.status(
            f"Enriching {label} ...", spinner="dots", spinner_style=MINT
        )
        return self.progress

    def report(self, result: Result) -> None:
        p, a = result.profile, result.audit
        self.done += 1
        color = {"complete": MINT, "partial": "yellow", "failed": "red"}[p.status]
        c = self.console
        c.print(
            Text.assemble(("  " + p.domain, "bold"), ("   " + p.status.upper(), "bold " + color))
        )
        if p.status != "failed":
            c.print(
                Text(
                    f"  Score {p.confidence_score:.3f}   /   Emails {len(p.contact_emails)}   /   Leaders {len(p.key_leadership)}"
                )
            )
        credits = p.usage.tavily_credits
        model = p.usage.provider if a.model_calls else "no model call"
        c.print(
            Text(
                f"  {model}   /   {a.timings_ms.get('total', 0) / 1000:.1f}s   /   Tavily credits {credits if credits is not None else 'unknown'}",
                style="dim",
            )
        )
        for warning in dict.fromkeys(a.warnings):
            self.error(warning)
        if a.search.status not in {"matched", "already_covered", "not_requested"}:
            self.error("Search: " + a.search.status)
        if self.done < self.total:
            self.progress.update(f"Enriching domains ... {self.done}/{self.total} finished")
        c.print()

    def finish(self, directory: Path, elapsed: float) -> None:
        self.console.print(Text(f"  Saved in {elapsed:.1f}s", style=f"bold {MINT}"))
        for filename in ("output.json", "diagnostics.json"):
            self.console.print(Text(f"  {directory / filename}", style=BLUE))
        self.console.print()
