"""One provider policy per batch. The HTTP adapters never retry."""

import asyncio
import random
from dataclasses import dataclass, field
from time import perf_counter
from typing import Literal

import httpx

from .basis import Decision
from .extraction import Extraction, Result, assemble, extract, repair_overview, total_tokens
from .homepage import Homepage
from .providers import Provider, Settings

Mode = Literal["auto", "groq", "cloudflare"]
PERMANENT = {"quota", "unauthorized", "denied", "not_found"}
SWITCH_ONLY = {"truncated", "invalid_contract"}
MAX_BACKOFF = 3.0


def transient(call: dict[str, object]) -> bool:
    return call["status"] in ("timeout", "network_error", "rate_limited") or call.get("http") in (
        408,
        500,
        502,
        503,
        504,
    )


@dataclass
class Gate:
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    available_at: float = 0
    disabled: str | None = None

    def observe(self, call: dict[str, object]) -> None:
        status = str(call["status"])
        if status in PERMANENT:
            self.disabled = status
        elif transient(call):
            delay = call.get("retry_after_seconds")
            if not isinstance(delay, int):
                delay = 30 if status == "rate_limited" else 0
            self.available_at = perf_counter() + max(delay, random.uniform(0.4, 0.8))


class Scheduler:
    def __init__(self, client: httpx.AsyncClient, cfg: Settings, mode: Mode):
        self.client = client
        self.cfg = cfg
        self.order: tuple[Provider, ...] = ("groq", "cloudflare") if mode == "auto" else (mode,)
        self.gates = {p: Gate() for p in self.order}

    def unavailable(self, p: Provider) -> str | None:
        state = self.cfg.readiness(p)
        if state != "ready":
            return state
        gate = self.gates[p]
        if gate.disabled:
            return gate.disabled
        if gate.available_at > perf_counter():
            return "cooldown"
        return None

    async def escalate(self, result: Result, page: Homepage, deadline: float | None) -> None:
        """Try only a failed overview on the alternate provider, never replace accepted fields."""
        a, p = result.audit, result.profile
        gate = self.gates.get("cloudflare")
        if (
            not gate
            or gate.lock.locked()
            or self.unavailable("cloudflare")
            or p.usage.provider != "groq"
            or a.provider_status != "ok"
            or p.company_overview
            or "overview_repair_unsuccessful" not in a.notes
            or len(a.model_calls) < 2
            or a.model_calls[-1]["status"] not in {"ok", "invalid_contract", "truncated"}
        ):
            return
        seconds = (
            8.0 if deadline is None else min(8.0, deadline - asyncio.get_running_loop().time() - 2)
        )
        if seconds < 1:
            return
        async with gate.lock:
            start = perf_counter()
            try:
                async with asyncio.timeout(seconds):
                    info, change = await repair_overview(
                        self.client, p.domain, page, "cloudflare", self.cfg, ["first", "second"]
                    )
            except TimeoutError:
                info, change = {"provider": "cloudflare", "status": "timeout"}, {}
            if info["status"] == "no_product_passages":
                return
            gate.observe(info)
            a.timings_ms["provider"] = a.timings_ms.get("provider", 0) + round(
                1000 * (perf_counter() - start)
            )
            a.model_calls.append({**info, "stage": "overview_escalation"})
            decision = Decision(
                field="company_overview", action="alternate_provider", outcome="unsupported"
            )
            a.decisions.append(decision)
            if not change:
                decision.outcome = str(info["status"])
                p.usage.estimated_cost_usd = None
                return
            draft = Extraction.model_validate(
                {**change, "audience": None, "audience_ids": [], "leaders": []}
            )
            checked = assemble(p.domain, page, "cloudflare", info, draft)
            if not checked.profile.company_overview:
                return
            p.company_overview = checked.profile.company_overview
            for path in ("company_overview.first", "company_overview.second"):
                a.field_evidence[path] = checked.audit.field_evidence[path]
                a.supporting_quotes[path] = checked.audit.supporting_quotes[path]
            a.score_points["overview"] = checked.audit.score_points["overview"]
            a.coverage_points["overview"] = checked.audit.coverage_points["overview"]
            p.confidence_score = round(sum(a.score_points.values()) / 100, 4)
            a.warnings.remove("missing_or_unsupported_overview")
            a.rejected_sentences.clear()
            decision.outcome = "verified"
            p.status = "partial" if a.warnings else "complete"

    async def enrich(self, domain: str, page: Homepage, deadline: float | None = None) -> Result:
        """Try at most two extractions, reusing the same evidence on failover."""
        started = perf_counter()
        default = self.order[0]
        if not page.passages:
            return assemble(domain, page, default, {"status": "no_passages"}, None)
        notes: list[str] = []
        attempts: list[Result] = []
        remaining = list(self.order)
        waited = False
        while remaining and len(attempts) < 2:
            # If every viable provider is cooling down, wait once for the
            # earliest reset outside the locks. Reserve time for extraction.
            if deadline and not waited and all(self.unavailable(q) for q in remaining):
                delays = [
                    self.gates[q].available_at - perf_counter()
                    for q in remaining
                    if self.unavailable(q) == "cooldown"
                ]
                if delays and 0 < min(delays) <= min(
                    30, deadline - asyncio.get_running_loop().time() - 15
                ):
                    waited = True
                    await asyncio.sleep(min(delays))
            p = remaining.pop(0)
            gate = self.gates[p]
            # Recheck after waiting. Another domain may have just hit a limit.
            async with gate.lock:
                reason = self.unavailable(p)
                if reason == "cooldown" and not any(self.unavailable(q) is None for q in remaining):
                    delay = gate.available_at - perf_counter()
                    if 0 < delay <= MAX_BACKOFF:
                        await asyncio.sleep(delay)
                        reason = self.unavailable(p)
                if reason:
                    notes.append(f"skipped:{p}:{reason}")
                    continue
                result = await extract(self.client, domain, page, p, self.cfg, deadline=deadline)
                attempts.append(result)
                for call in result.audit.model_calls:
                    gate.observe(call)
            status = result.audit.provider_status
            if not result.audit.model_calls:
                break
            retry = transient(result.audit.model_calls[0])
            if not retry and status not in PERMANENT | SWITCH_ONLY:
                break
            if (
                retry
                and len(attempts) == 1
                and not any(self.unavailable(q) is None for q in remaining)
            ):
                # Never sleep through a long quota reset. Prefer a ready backup.
                if gate.available_at - perf_counter() <= MAX_BACKOFF:
                    remaining.append(p)
        if not attempts:
            reason = self.unavailable(default) or "unavailable"
            result = assemble(domain, page, default, {"status": reason}, None)
        else:
            result = attempts[-1]
            await self.escalate(result, page, deadline)
            calls = [call for item in attempts for call in item.audit.model_calls]
            result.audit.model_calls = calls
            usage = result.profile.usage
            usage.input_tokens = total_tokens(calls, "prompt_tokens")
            usage.completion_tokens = total_tokens(calls, "completion_tokens")
            if len(attempts) > 1:
                notes.append(
                    "provider_retry"
                    if attempts[0].profile.usage.provider == usage.provider
                    else "provider_fallback"
                )
            elif usage.provider != default:
                notes.append("provider_fallback")
        times = result.audit.timings_ms
        for stage in ("provider", "validation"):
            times[stage] = sum(a.audit.timings_ms.get(stage, 0) for a in attempts)
        times["queue_and_backoff"] = max(
            0, round((perf_counter() - started) * 1000) - times["provider"] - times["validation"]
        )
        result.audit.notes.extend(notes)
        return result
