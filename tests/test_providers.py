import asyncio
import json

import httpx
import pytest
from pydantic import ValidationError

from lead_enrichment.contract import ProbeRecord, single_sentence
from lead_enrichment.providers import Settings, parse_probe, payload, probe

GOOD = dict(
    overview_first="Cedar Example makes an API test tool.",
    overview_second="It checks Node.js endpoints.",
    audience="Backend developers",
    founder="Robin Example",
    role="co-founder",
    overview_ids=["E1"],
    founder_ids=["E2"],
)


@pytest.mark.parametrize(
    "value",
    [
        "Visit postman.com for API docs.",
        "Use vapi.ai.",
        "Example Inc. serves U.S. developers.",
        "It works with Node.js.",
        "Available in the U.S.",
    ],
)
def test_internal_periods(value):
    assert single_sentence(value)


@pytest.mark.parametrize(
    "change",
    [
        {"founder": "Lee Sample"},
        {"role": None},
        {"founder_ids": ["E3"]},
        {"founder_ids": ["E99"]},
        {"overview_ids": []},
        {"unknown": "ignore this"},
        {"overview_second": "One statement. Another statement."},
        {"overview_first": ""},
    ],
)
def test_rejects_invalid_evidence_and_structure(change):
    with pytest.raises(ValidationError):
        ProbeRecord.model_validate(GOOD | change)


def example(content, finish="stop"):
    return httpx.Response(
        200,
        json={
            "choices": [{"finish_reason": finish, "message": {"content": content}}],
            "usage": {
                "prompt_tokens": 123,
                "completion_tokens": 40,
                "completion_tokens_details": {"reasoning_tokens": 22},
            },
        },
    )


def test_truncated():
    assert parse_probe(example("{", "length"))["status"] == "truncated"


def test_provider_contract():
    groq = payload("groq")
    cf = payload("cloudflare")
    strict = groq["response_format"]["json_schema"]
    assert strict["strict"] and strict["schema"]["additionalProperties"] is False
    assert strict["schema"] == cf["response_format"]["json_schema"]
    assert set(strict["schema"]["required"]) == set(GOOD)
    assert groq["reasoning_effort"] == "low" and "reasoning_effort" not in cf


def test_no_secret_leak_or_ambient_credentials(tmp_path, monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "ambient")
    path = tmp_path / ".env"
    assert Settings.read(path).readiness("groq") == "missing_credentials"
    path.write_text("GROQ_API_KEY=sentinel-secret\nGROQ_FREE_CONFIRMED=true\n")
    cfg = Settings.read(path)
    assert cfg.readiness("groq") == "ready"
    assert "sentinel-secret" not in repr(cfg)
    assert "sentinel-secret" not in str(parse_probe(example("sentinel-secret")))


def test_no_unauthorized_outbound_call():
    async def run():
        def fail(req):
            pytest.fail("Disabled providers must not make requests")

        async with httpx.AsyncClient(transport=httpx.MockTransport(fail)) as client:
            cfg = Settings("secret", "x", "token")
            for provider in ("groq", "cloudflare"):
                assert (await probe(client, provider, cfg))["status"] == "free_plan_unconfirmed"
            invalid = Settings(cf_id="../invalid", cf_token="secret", cf_enabled=True)
            assert (await probe(client, "cloudflare", invalid))["status"] == "invalid_account_id"

    asyncio.run(run())


@pytest.mark.parametrize(
    "name,host,key",
    [("groq", "api.groq.com", "testA"), ("cloudflare", "api.cloudflare.com", "testB")],
)
def test_isolated_provider_requests(name, host, key):
    def handler(request):
        assert request.url.host == host
        assert request.headers["Authorization"] == "Bearer " + key
        assert json.loads(request.content) == payload(name)
        return example(json.dumps(GOOD))

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            out = await probe(client, name, Settings("testA", "a" * 32, "testB", True, True))
            assert out["status"] == "ok" and out["completion_tokens"] == 40
            assert key not in str(out)

    asyncio.run(run())


@pytest.mark.parametrize(
    "code,status",
    [
        (401, "unauthorized"),
        (429, "rate_limited"),
        (403, "denied"),
        (500, "http_error"),
        (200, "invalid_contract"),
    ],
)
def test_provider_errors(code, status):
    assert parse_probe(httpx.Response(code, text="unknown"))["status"] == status


def test_provider_schema_rejection():
    response = httpx.Response(
        400, json={"error": {"code": "json_validate_failed", "failed_generation": "private"}}
    )
    assert parse_probe(response) == {"http": 400, "status": "invalid_contract"}
    assert (
        parse_probe(example(json.dumps(GOOD | {"audience": None})))["status"] == "invalid_contract"
    )
