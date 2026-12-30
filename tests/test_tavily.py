"""No real credit use. Fake balance, quota errors and keyed responses."""

import asyncio

import httpx
import pytest

from lead_enrichment import tavily
from lead_enrichment.providers import Settings
from lead_enrichment.tavily import Tavily, Trace

CFG = Settings(tavily_key="mock", tavily_enabled=True)


def account(used=1):
    return httpx.Response(200, json={"account": {"plan_usage": used, "plan_limit": 1000}})


def hits():
    return httpx.Response(
        200,
        json={
            "usage": {"credits": 1},
            "results": [
                {
                    "url": "https://press.example/story?tag=tracking",
                    "title": "Story",
                    "content": "Company founders.",
                }
            ],
        },
    )


def test_reserve_and_replay(tmp_path):
    path = tmp_path / "data.db"
    calls = []

    def handle(req):
        calls.append(req.method)
        assert req.headers["authorization"] == "Bearer mock"
        if req.method == "GET":
            return account()
        assert b'"search_depth":"basic"' in req.content
        return hits()

    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as c:
            t = Trace()
            api = Tavily(c, CFG, 1, path)
            a, b = await asyncio.gather(api.find(t, "one"), api.find(t, "one"))
            assert a == b and a[0].url == "https://press.example/story"
            assert not await api.find(t, "two")
            assert [x.credits for x in t.calls] == [1, 0, 0]
            assert t.calls[1].cached
            assert await Tavily(c, CFG, 0, path).find(Trace(), "one") == a
            assert "mock" not in t.model_dump_json()

    asyncio.run(go())
    assert calls == ["GET", "POST"]


@pytest.mark.parametrize("used", [1000, 1200, -1, None])
def test_balance_fail_closed(tmp_path, used):
    def handle(req):
        assert req.method == "GET"
        return account(used)

    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as c:
            t = Trace()
            assert not await Tavily(c, CFG, path=tmp_path / "db").find(t, "founder")
            assert t.calls[0].reserved == 0

    asyncio.run(go())


@pytest.mark.parametrize("cfg,limit", [(Settings(), 6), (Settings(tavily_key="demo"), 6), (CFG, 0)])
def test_disabled(tmp_path, cfg, limit):
    async def go():
        async with httpx.AsyncClient(
            transport=httpx.MockTransport(lambda req: pytest.fail("disabled"))
        ) as c:
            assert not await Tavily(c, cfg, limit, tmp_path / "db").find(Trace(), "one")

    asyncio.run(go())


def test_monthly_limit_across_runs(tmp_path):

    def handle(req):
        return (
            httpx.Response(200, json={"account": {"plan_usage": 0, "plan_limit": 1}})
            if req.method == "GET"
            else hits()
        )

    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as c:
            t = Trace()
            for q in ("first", "second"):
                await Tavily(c, CFG, path=tmp_path / "db").find(t, q)
            assert [r.status for r in t.calls] == ["ok", "monthly_guard"]

    asyncio.run(go())


@pytest.mark.parametrize(
    "status,body", [(429, ""), (403, "limit reached"), (200, "quota exhausted"), (200, "invalid")]
)
def test_stop_after_failure(tmp_path, status, body):
    posts = []

    def handle(req):
        if req.method == "GET":
            return account()
        posts.append(req.url)
        return httpx.Response(status, text=body)

    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as c:
            api = Tavily(c, CFG, path=tmp_path / "db")
            for q in ("a", "b"):
                assert not await api.find(Trace(), q)

    asyncio.run(go())
    assert len(posts) == 1


def test_expired_cache_requires_new_budget(tmp_path, monkeypatch):
    path = tmp_path / "cache"
    now = 1000000
    monkeypatch.setattr(tavily, "time", lambda: now)

    async def go():
        nonlocal now

        def handle(req):
            return account() if req.method == "GET" else hits()

        async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as c:
            assert await Tavily(c, CFG, 1, path).find(Trace(), "founders")
            now += tavily.TTL + 1
            assert not await Tavily(c, CFG, 0, path).find(Trace(), "founders")

    asyncio.run(go())


def test_one_remaining_credit_shared(tmp_path):
    def handle(req):
        return account(999) if req.method == "GET" else hits()

    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as c:
            api = Tavily(c, CFG, path=tmp_path / "db")
            traces = [Trace() for _ in range(3)]
            await asyncio.gather(*(api.find(t, str(i)) for i, t in enumerate(traces)))
            assert sum(t.calls[0].reserved for t in traces) == 1

    asyncio.run(go())


def test_no_key_in_settings_repr(tmp_path):
    p = tmp_path / ".env"
    p.write_text("TAVILY_API_KEY=private-demo-token\nTAVILY_FREE_CONFIRMED=true\n")
    cfg = Settings.read(p)
    assert cfg.tavily_enabled and cfg.tavily_key == "private-demo-token"
    assert "private-demo-token" not in repr(cfg)
