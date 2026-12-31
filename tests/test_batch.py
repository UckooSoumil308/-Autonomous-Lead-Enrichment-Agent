"""Offline failure injection for provider scheduling, isolation and batch export."""

import asyncio
import json
import sys
from datetime import UTC, datetime, timedelta
from email.utils import format_datetime

import httpx
import pytest

from lead_enrichment import __main__ as cli
from lead_enrichment import batch, scheduler
from lead_enrichment.extraction import Audit, Profile
from lead_enrichment.homepage import Homepage, PageFailure, Passage
from lead_enrichment.providers import Settings, retry_after
from lead_enrichment.scheduler import Scheduler

CFG = Settings("demo", "a" * 32, "other", True, True)
TARGET = "maple.example"
SUMMARY = "Maple offers tools for backend developers."
DETAIL = "Its dashboard checks service errors."
GOOD = dict(
    overview_first=SUMMARY,
    first_ids=["E1"],
    overview_second=DETAIL,
    second_ids=["E1"],
    audience="backend developers",
    audience_ids=["E1"],
    leaders=[],
)


def evidence(domain=TARGET):
    return Homepage(
        url=f"https://{domain}/",
        retrieved_at=datetime.now(UTC),
        passages={"E1": Passage(section="About", text=SUMMARY + " " + DETAIL)},
        contacts={f"hello@{domain}": "mailto"},
        profiles={},
    )


def response(content=GOOD, finish="stop"):
    return httpx.Response(
        200,
        json={
            "choices": [{"message": {"content": content}, "finish_reason": finish}],
            "usage": {"prompt_tokens": 90, "completion_tokens": 25},
        },
    )


def exercise(handler, mode="auto", cfg=CFG):
    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            return await Scheduler(client, cfg, mode).enrich(TARGET, evidence())

    return asyncio.run(go())


@pytest.mark.parametrize(
    "failure", [401, 403, 404, 408, 429, 500, 502, 503, 504, "contract", "truncated", "timeout"]
)
def test_switch_once_and_reuse_evidence(failure):
    seen = []

    def handler(req):
        seen.append((req.url.host, json.loads(req.content)["messages"][1]["content"]))
        if req.url.host == "api.groq.com":
            assert req.headers["authorization"] == "Bearer demo"
            if failure == "timeout":
                raise httpx.ReadTimeout("private")
            if failure == "contract":
                return response("{")
            if failure == "truncated":
                return response("{", "length")
            return httpx.Response(failure, headers={"Retry-After": "120"})
        assert req.headers["authorization"] == "Bearer other"
        return response()

    r = exercise(handler)
    assert [host for host, _ in seen] == ["api.groq.com", "api.cloudflare.com"]
    assert seen[0][1] == seen[1][1]
    assert r.profile.status == "complete"
    assert r.profile.usage.provider == "cloudflare"
    assert "provider_fallback" in r.audit.notes
    assert "private" not in r.model_dump_json()
    assert len(r.audit.model_calls) == 2
    assert r.profile.usage.input_tokens == (180 if failure in ("contract", "truncated") else None)


@pytest.mark.parametrize("code", [400, 422, "refused"])
def test_no_retry_for_bad_input_or_refusal(code):
    calls = []

    def handler(req):
        calls.append(req.url.host)
        return response(None, "content_filter") if code == "refused" else httpx.Response(code)

    r = exercise(handler)
    assert calls == ["api.groq.com"]
    assert r.profile.contact_emails == ["hello@maple.example"] and r.profile.status == "partial"


def test_retry_after_parse():
    assert retry_after("9") == 9
    assert retry_after("0") == 0
    assert retry_after("not a date") is None
    date = format_datetime(datetime.now(UTC) + timedelta(seconds=120), usegmt=True)
    assert 118 <= retry_after(date) <= 120


def test_limit_shared_across_waiters():
    hosts = []
    active = set()

    async def handler(req):
        host = req.url.host
        assert host not in active
        active.add(host)
        hosts.append(host)
        await asyncio.sleep(0.01)
        active.remove(host)
        if host == "api.groq.com":
            return httpx.Response(429, headers={"retry-after": "90"})
        return response()

    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as c:
            policy = Scheduler(c, CFG, "auto")
            return await asyncio.gather(
                *(policy.enrich(d, evidence(d)) for d in ["a.example", "b.example", "c.example"])
            )

    results = asyncio.run(go())
    assert hosts.count("api.groq.com") == 1 and hosts.count("api.cloudflare.com") == 3
    assert all(r.profile.status == "complete" for r in results)
    assert sum("skipped:groq:cooldown" in r.audit.notes for r in results) == 2


def test_long_wait_pinned_does_not_switch():
    r = exercise(lambda req: httpx.Response(429, headers={"Retry-After": "3600"}), "groq")
    assert len(r.audit.model_calls) == 1 and r.audit.provider_status == "rate_limited"
    assert r.profile.status == "partial"


def test_retry_transient_once(monkeypatch):
    monkeypatch.setattr(scheduler.random, "uniform", lambda a, b: 0.01)
    r = exercise(lambda req: httpx.Response(503), "groq")
    assert len(r.audit.model_calls) == 2 and "provider_retry" in r.audit.notes
    assert r.profile.status == "partial"


def test_both_unavailable():
    r = exercise(lambda req: pytest.fail("unconfirmed key"), cfg=Settings("x", "b" * 32, "y"))
    assert not r.audit.model_calls and r.profile.usage.estimated_cost_usd is None
    assert r.profile.contact_emails and "free_plan_unconfirmed" in r.audit.warnings


def test_skip_unconfirmed_primary():
    hosts = []

    def handler(req):
        hosts.append(req.url.host)
        return response()

    r = exercise(handler, cfg=Settings("x", "b" * 32, "y", False, True))
    assert hosts == ["api.cloudflare.com"]
    assert r.profile.usage.provider == "cloudflare" and r.profile.usage.input_tokens == 90


def test_repair_rate_limit_protects_next_domain():
    seen = []

    def handler(req):
        seen.append(req.url.host)
        if len(seen) == 1:
            return response(GOOD | {"overview_first": None})
        if len(seen) == 2:
            return httpx.Response(429)
        return response()

    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as c:
            policy = Scheduler(c, CFG, "auto")
            a = await policy.enrich(TARGET, evidence())
            b = await policy.enrich("b.example", evidence("b.example"))
            return a, b

    a, b = asyncio.run(go())
    assert a.profile.status == "partial" and b.profile.status == "complete"
    assert seen == ["api.groq.com", "api.groq.com", "api.cloudflare.com"]


def test_deadline_preserves_observed_email(monkeypatch):
    monkeypatch.setattr(batch, "DOMAIN_SECONDS", 0.15)

    async def fetch(domain, limit):
        return evidence(domain)

    async def hang(req):
        await asyncio.sleep(5)

    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(hang)) as c:
            return await batch.run_site(TARGET, 1, fetch, Scheduler(c, CFG, "auto"))

    r = asyncio.run(go())
    assert r.profile.status == "partial" and r.profile.contact_emails
    assert r.audit.warnings == ["domain_deadline"]


def test_batch_cli_partial_order_isolation_and_deduplication(monkeypatch, tmp_path):
    contexts = []
    active = peak = 0

    async def fake_collect(context, domain, limit, choose, reserve=False):
        assert callable(choose)
        nonlocal active, peak
        assert limit == 2
        contexts.append(context)
        assert await context.cookies() == []
        await context.add_cookies([dict(url="https://maple.example/", name="local", value="demo")])
        active += 1
        peak = max(peak, active)
        await asyncio.sleep(0.1 if domain == "slow.example" else 0.02)
        active -= 1
        if domain == "bad.example":
            raise PageFailure("http_404")
        if domain == "oops.example":
            raise RuntimeError("do not log this")
        return evidence(domain)

    async def fake_api(self, url, **kwargs):
        return response()

    from lead_enrichment import crawl

    monkeypatch.setattr(crawl, "collect", fake_collect)
    monkeypatch.setattr(httpx.AsyncClient, "post", fake_api)
    monkeypatch.setattr(cli.Settings, "read", lambda: CFG)
    domains = ["slow.example", "bad.example", "www.SLOW.example", "oops.example", "last.example"]
    file = tmp_path / "domains.json"
    file.write_text(json.dumps(domains), encoding="utf-8-sig")
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "lead",
            "--input",
            str(file),
            "--concurrency",
            "2",
            "--max-pages",
            "2",
            "--output-dir",
            str(tmp_path),
        ],
    )
    assert cli.main() == 1
    assert len(set(contexts)) == 4 and peak == 2
    profiles = [
        Profile.model_validate(p) for p in json.loads((tmp_path / "output.json").read_bytes())
    ]
    diag = json.loads((tmp_path / "diagnostics.json").read_bytes())
    audits = [Audit.model_validate(a) for a in diag["results"]]
    assert [p.domain for p in profiles] == [domains[i] for i in (0, 1, 3, 4)]
    assert [a.domain for a in audits] == [p.domain for p in profiles]
    assert diag["summary"]["statuses"] == {"complete": 2, "partial": 0, "failed": 2}
    assert diag["summary"]["provider_calls"] == 2
    assert "do not log this" not in str(diag)
    assert audits[1].warnings == ["http_404"]
    assert profiles[-1].contact_emails == ["hello@last.example"]


@pytest.mark.parametrize(
    "payload", ["[]", "{}", "null", '["valid.example","https://bad.example"]', "[123]", "bad"]
)
def test_invalid_input_rejected_before_launch(payload, tmp_path, monkeypatch):
    file = tmp_path / "domains.json"
    file.write_text(payload)
    monkeypatch.setattr(sys, "argv", ["lead", "--input", str(file), "--output-dir", str(tmp_path)])
    with pytest.raises(SystemExit) as caught:
        cli.main()
    assert caught.value.code == 2 and not (tmp_path / "output.json").exists()


@pytest.mark.parametrize(
    "section,weak,expected",
    [
        ("Enterprise-ready capabilities", "Fortune 100", "designers"),
        ("Pricing", "large enterprises", "designers"),
        ("About", "large enterprises", "large enterprises"),
    ],
)
def test_prefer_declared_audience_over_tier(section, weak, expected):
    from lead_enrichment.extraction import Extraction, assemble

    page = evidence()
    page.passages["E2"] = Passage(
        section="Organization description", text="Illustration software for designers"
    )
    page.passages["E3"] = Passage(section=section, text="Built for " + weak)
    draft = Extraction.model_validate(GOOD | {"audience": weak, "audience_ids": ["E3"]})
    result = assemble(TARGET, page, "groq", {"status": "ok"}, draft)
    assert result.profile.target_audience == expected
    assert result.audit.field_evidence["target_audience"] == (
        ["E2"] if expected == "designers" else ["E3"]
    )


def test_deadline_during_repair_preserves_audience(monkeypatch):
    monkeypatch.setattr(batch, "DOMAIN_SECONDS", 0.25)

    async def fetch(domain, limit):
        return evidence(domain)

    async def handler(req):
        if json.loads(req.content)["response_format"]["json_schema"]["name"] == "LLMExtraction":
            return response(GOOD | {"overview_first": None})
        await asyncio.sleep(5)

    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as c:
            return await batch.run_site(TARGET, 1, fetch, Scheduler(c, CFG, "auto"))

    r = asyncio.run(go())
    assert r.profile.target_audience == "backend developers"
    assert r.profile.status == "partial"
    assert [c["status"] for c in r.audit.model_calls] == ["ok", "timeout"]


def test_wait_for_earliest_provider_only_with_time_left(monkeypatch):
    async def run(seconds):
        async with httpx.AsyncClient(
            transport=httpx.MockTransport(lambda req: response())
        ) as client:
            policy = Scheduler(client, CFG, "auto")
            policy.gates["groq"].available_at = scheduler.perf_counter() + 14
            policy.gates["cloudflare"].available_at = scheduler.perf_counter() + 7

            async def release(delay):
                assert 6 < delay <= 7
                policy.gates["cloudflare"].available_at = 0

            monkeypatch.setattr(scheduler.asyncio, "sleep", release)
            return await policy.enrich(
                TARGET, evidence(), asyncio.get_running_loop().time() + seconds
            )

    assert asyncio.run(run(10)).audit.provider_status == "cooldown"
    ready = asyncio.run(run(45))
    assert ready.profile.usage.provider == "cloudflare"
    assert ready.audit.provider_status == "ok"
