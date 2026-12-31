"""End-to-end tests intercept browser traffic and model calls locally."""

import asyncio
import json
import sys
from datetime import UTC, datetime

import httpx
import pytest
from playwright.async_api import Page
from pydantic import ValidationError

from lead_enrichment import __main__ as cli
from lead_enrichment import homepage
from lead_enrichment.extraction import Audit, Extraction, Profile, assemble, extract
from lead_enrichment.homepage import Homepage, Passage, normalize_domain
from lead_enrichment.providers import Settings

PRODUCT = (
    "Maple makes tools for backend developers. Its dashboard checks Node.js services for errors."
)
ROLE = "Rhea Example, Co-founder"
PERSON = {
    "name": "Rhea Example",
    "role": "Co-founder",
    "evidence_id": "E2",
    "company": "Maple",
    "relationship": "founding",
    "supporting_quote": ROLE,
    "temporal_scope": "current",
}
LINK = "https://www.linkedin.com/in/example-founder"
CLAIMS = {
    "overview_first": "Maple makes tools for backend developers.",
    "first_ids": ["E1"],
    "overview_second": "Its dashboard checks Node.js services for errors.",
    "second_ids": ["E1"],
    "audience": "backend developers",
    "audience_ids": ["E1"],
    "leaders": [PERSON],
}


@pytest.fixture
def home():
    return Homepage(
        url="https://maple.example/",
        retrieved_at=datetime.now(UTC),
        passages={
            "E1": Passage(section="About", text=PRODUCT),
            "E2": Passage(section="Team", text=ROLE),
            "E3": Passage(section="Our investors", text="Alex Example, CEO"),
        },
        contacts={"hello@maple.example": "mailto"},
        profiles={LINK: ROLE},
    )


def build(home, **overrides):
    return assemble(
        "maple.example",
        home,
        "groq",
        {"status": "ok", "http": 200},
        Extraction.model_validate(CLAIMS | overrides),
    )


@pytest.mark.parametrize(
    "raw",
    [
        "127.0.0.1",
        "localhost",
        "name.local",
        "bad_domain.test",
        "a.com:80",
        "https://example.com",
        "user@example.com",
        "a.com/path",
        "a.com?x",
        "test..co",
    ],
)
def test_input_validation(raw):
    with pytest.raises(ValueError):
        normalize_domain(raw)


def test_valid_domain():
    assert normalize_domain(" WWW.Postman.com. ") == "postman.com"


def test_claims_and_evidence(home):
    result = build(home)
    assert result.profile.status == "complete"
    assert result.profile.confidence_score == 0.95
    assert result.profile.key_leadership[0].linkedin_url == LINK
    assert result.audit.field_evidence["key_leadership[0]"] == ["E2"]
    assert result.profile.usage.input_tokens is None
    assert (
        json.loads(result.audit.model_dump_json())["source"]["contacts"]["hello@maple.example"]
        == "mailto"
    )


@pytest.mark.parametrize(
    "claim",
    [
        PERSON | {"name": "Mystery Person"},
        PERSON | {"role": "CEO"},
        PERSON | {"evidence_id": "E404"},
        {"name": "Alex Example", "role": "CEO", "evidence_id": "E3"},
    ],
)
def test_unsupported_people_excluded(home, claim):
    result = build(home, leaders=[claim])
    assert result.profile.key_leadership == []
    assert result.profile.confidence_score == 0.60
    assert result.profile.status == "partial"


def test_no_ambiguous_profile(home):
    home.profiles[LINK + "-two"] = ROLE
    out = build(home)
    assert out.profile.key_leadership[0].linkedin_url is None
    assert out.profile.confidence_score == 0.85


@pytest.mark.parametrize(
    "fields",
    [
        {"first_ids": ["E404"]},
        {"second_ids": []},
        {"overview_first": "Maple makes 88 new tools."},
        {"overview_first": "One. Two."},
        {"overview_first": None},
        {"overview_first": "Maple makes tools for a@b.com."},
    ],
)
def test_reject_overview_without_grounding(home, fields):
    result = build(home, **fields)
    assert result.profile.company_overview is None
    assert result.profile.target_audience == "backend developers"


def test_repairs_only_exact_citations_with_existing_ids(home):
    result = build(home, audience_ids=["E2"])
    assert result.audit.field_evidence["target_audience"] == ["E1"]
    assert result.audit.notes == ["audience_reference_corrected_by_exact_match"]
    assert build(home, audience_ids=["E99"]).profile.target_audience is None
    assert (
        build(
            home, audience="healthcare professionals", audience_ids=["E2"]
        ).profile.target_audience
        is None
    )


def test_api_rejection_keeps_contacts(home):
    async def go():
        async with httpx.AsyncClient(
            transport=httpx.MockTransport(lambda req: httpx.Response(429))
        ) as c:
            return await extract(
                c, "maple.example", home, "groq", Settings("mock", groq_enabled=True)
            )

    result = asyncio.run(go())
    assert result.profile.contact_emails == ["hello@maple.example"]
    assert result.audit.warnings == ["rate_limited"]
    assert result.profile.status == "partial"
    assert result.profile.usage.estimated_cost_usd is None


def test_forbid_unrequested_provider_fields():
    with pytest.raises(ValidationError):
        Extraction.model_validate(CLAIMS | {"contact_emails": ["invented@example.com"]})


def test_cli_page_failure(monkeypatch, tmp_path):
    async def fail(domain, max_pages, choose=None, reserve=False):
        raise homepage.PageFailure("blocked")

    monkeypatch.setattr(cli, "crawl", fail)
    monkeypatch.setattr(cli.Settings, "read", lambda: Settings())
    monkeypatch.setattr(sys, "argv", ["lead", "maple.example", "--output-dir", str(tmp_path)])
    assert cli.main() == 2
    audit = Audit.model_validate_json((tmp_path / "diagnostics.json").read_text())
    assert audit.warnings == ["blocked"] and audit.provider_status == "not_called"


HTML = """
<body>
<nav>Navigation text must disappear</nav>
<main id="root">Loading</main>
<script>setTimeout(()=>{document.getElementById('root').innerHTML=`
<h1>Product</h1><p>Maple makes tools for backend developers. Its dashboard checks Node.js services for errors.</p>
<h2>Our team</h2><article>Rhea Example, Co-founder <a href="https://www.linkedin.com/in/example-founder?tracking=1">Bio</a></article>
<h2>Our investors</h2><p>Alex Example, CEO of Other Example. This paragraph is outside the research scope.</p>
`;},100);</script>
<footer><a href="mailto:hello@maple.example?subject=Test">Sales</a> unrelated@other.example</footer>
</body>
"""


@pytest.mark.parametrize("provider", ["groq", "cloudflare"])
def test_cli_delayed_html_to_json(monkeypatch, tmp_path, provider):
    goto = Page.goto

    async def fake_goto(self, url, **kwargs):
        async def serve(route):
            await route.fulfill(content_type="text/html", body=HTML)

        await self.route("**/*", serve)
        return await goto(self, url, **kwargs)

    async def resolve(host):
        return host == "maple.example"

    monkeypatch.setattr(Page, "goto", fake_goto)
    monkeypatch.setattr(homepage, "public_host", resolve)
    monkeypatch.setattr(
        cli.Settings, "read", lambda: Settings("demo", "a" * 32, "demo", True, True)
    )
    calls = []

    async def fake_api(self, url, **kwargs):
        content = kwargs["json"]["messages"][1]["content"]
        assert "Node.js" in content
        assert all(
            s not in content
            for s in [
                "<script",
                "<main",
                "Loading",
                "setTimeout",
                "Navigation text",
                "hello@",
                "Alex Example",
                "https://www.linkedin.com",
            ]
        )
        assert list(json.loads(content)["passages"]) == ["E1", "E2"]
        calls.append(url)
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": json.dumps(CLAIMS)}}],
                "usage": {"prompt_tokens": 550, "completion_tokens": 140},
            },
        )

    monkeypatch.setattr(httpx.AsyncClient, "post", fake_api)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "lead",
            "maple.example",
            "--max-pages",
            "1",
            "--output-dir",
            str(tmp_path),
            "--provider",
            provider,
        ],
    )
    assert cli.main() == 0 and len(calls) == 1
    profile = Profile.model_validate_json((tmp_path / "output.json").read_text(encoding="utf-8"))
    audit = Audit.model_validate_json((tmp_path / "diagnostics.json").read_text(encoding="utf-8"))
    assert profile.company_overview == PRODUCT
    assert profile.contact_emails == ["hello@maple.example"]
    assert profile.key_leadership[0].linkedin_url == LINK
    assert profile.usage.provider == provider and profile.usage.completion_tokens == 140
    assert audit.source.url == "https://maple.example/"
    assert audit.field_evidence["company_overview.first"] == ["E1"]


def test_role_belongs_to_a_different_person(home):
    home.passages["E2"].text = "Rhea Example, Co-founder. Morgan Example, CEO."
    result = build(home, leaders=[PERSON | {"role": "CEO"}])
    assert result.profile.key_leadership == []


def test_missing_model_preserves_email_and_unknown_cost(home):
    result = assemble("maple.example", home, "groq", {"status": "missing_credentials"}, None)
    assert result.profile.contact_emails == ["hello@maple.example"]
    assert result.profile.status == "partial"
    assert result.profile.usage.estimated_cost_usd is None
    assert result.audit.warnings == ["missing_credentials"]
