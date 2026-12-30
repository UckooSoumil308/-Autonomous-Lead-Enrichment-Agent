"""Phase 6.5 regression cases with synthetic evidence only."""

import argparse
import asyncio
from datetime import UTC, datetime

import httpx
import pytest

from lead_enrichment.__main__ import parse_budget
from lead_enrichment.discovery import identity
from lead_enrichment.extraction import Extraction, Leader, assemble, metadata_overview
from lead_enrichment.founders import profile_search
from lead_enrichment.grounding import founder_card, team_founders
from lead_enrichment.homepage import Homepage, Passage
from lead_enrichment.identity import linkedin, profile_excerpt
from lead_enrichment.providers import Settings
from lead_enrichment.tavily import Hit, Tavily, Trace

DOMAIN = "maple.com"
NAME = "Morgan Woods"
URL = "https://www.linkedin.com/in/morganwoods"
CFG = Settings(tavily_key="test", tavily_enabled=True)


def site():
    return Homepage(
        url="https://maple.com/",
        retrieved_at=datetime.now(UTC),
        contacts={},
        profiles={},
        passages={
            "E1": Passage(
                section="Description",
                text="Maple is a logistics platform that helps businesses track parcels.",
            ),
            "E2": Passage(
                section="Organization founders", text=NAME + ", Founder", kind="json_ld_founder"
            ),
            "E3": Passage(section=NAME, text=NAME + " Co-founder and President"),
        },
        sources={"E3": "https://maple.com/in/newsroom/information"},
    )


def test_card_and_neutral_description():
    page = site()
    fact = metadata_overview(DOMAIN, page)
    assert fact
    draft = Extraction(
        **fact.model_dump(),
        audience="businesses",
        audience_ids=["E1"],
        leaders=[dict(name=NAME, role="Co-founder and President", evidence_id="E3")],
    )
    result = assemble(DOMAIN, page, "groq", {"status": "ok"}, draft)
    assert result.profile.key_leadership[0].role == "Co-founder and President"
    assert (
        result.profile.company_overview
        == "Maple is a logistics platform. Maple helps businesses track parcels."
    )
    assert result.profile.target_audience == "businesses that track parcels"
    assert not result.audit.warnings
    page.passages["E4"] = Passage(
        section="Product", text="Maple stops fraud without stopping growth."
    )
    draft.overview_second = page.passages["E4"].text
    draft.second_ids = ["E4"]
    assert not assemble(DOMAIN, page, "groq", {"status": "ok"}, draft).profile.company_overview


def test_card_needs_org_and_context():
    page = site()
    page.sources["E3"] = "https://maple.com/company/customers"
    assert not founder_card(page, NAME, "E3")
    page = site()
    del page.passages["E2"]
    assert not founder_card(page, NAME, "E3")


def test_branded_roster():
    p = Passage(
        section="Meet the team behind Maple",
        text="Robin Lake Co-founder, CEO Morgan Woods Co-founder, CPO",
    )
    assert team_founders(p, DOMAIN) == [
        ("Robin Lake", "Co-founder, CEO"),
        (NAME, "Co-founder, CPO"),
    ]
    assert not team_founders(p, "pine.com")
    p.text = "Investors " + p.text
    assert not team_founders(p, DOMAIN)


@pytest.mark.parametrize(
    "title,ok",
    [
        ("Morgan Woods - President at Maple", True),
        ("Morgan Woods - Maple President", True),
        ("Morgan Woods - CEO at Maple", False),
        ("Morgan Woods - Former President at Maple", False),
        ("Morgan Woods - President at Maple Labs", False),
        ("James Woods - President at Maple", False),
    ],
)
def test_verified_executive(title, ok):
    hit = Hit(title=title, url=URL, text="")
    assert bool(linkedin(hit, NAME, DOMAIN, "Co-founder and President")) == ok
    assert not linkedin(hit, NAME, DOMAIN)


def test_locale_collapses_newsroom_only():
    assert identity("https://maple.com/au/newsroom") == identity("https://maple.com/in/newsroom/")
    assert identity("https://maple.com/in/contact") != identity("https://maple.com/au/contact")


def test_optional_limits():
    assert parse_budget("auto") == "auto" and parse_budget("20") == 20 and parse_budget("0") == 0
    with pytest.raises(argparse.ArgumentTypeError):
        parse_budget("-1")


def test_auto_goes_beyond_old_caps_and_stops_at_plan(tmp_path):
    def handler(req):
        if req.method == "GET":
            return httpx.Response(200, json={"account": {"plan_usage": 992, "plan_limit": 1000}})
        return httpx.Response(200, json={"usage": {"credits": 1}, "results": []})

    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            api = Tavily(client, CFG, path=tmp_path / "db")
            trace = Trace()
            for i in range(9):
                await api.find(trace, str(i))
            assert sum(c.reserved for c in trace.calls) == 8
            assert trace.calls[-1].reserved == 0

    asyncio.run(go())


@pytest.mark.parametrize("resolve", [True, False])
def test_adaptive_pivot_and_exhaustion(tmp_path, resolve):
    def handler(req):
        if req.method == "GET":
            return httpx.Response(200, json={"account": {"plan_usage": 0, "plan_limit": 1000}})
        title = (
            "Morgan Woods - Maple President"
            if resolve and b"President" in req.content
            else "Morgan Woods"
        )
        return httpx.Response(
            200,
            json={
                "usage": {"credits": 1},
                "results": [{"title": title, "url": URL, "content": ""}],
            },
        )

    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            api = Tavily(client, CFG, path=tmp_path / "db")
            trace = Trace()
            person = Leader(name=NAME, role="Co-founder and President", linkedin_url=None)
            found = await profile_search(api, trace, person, DOMAIN, [])
            assert bool(found) == resolve
            assert len(trace.calls) == 2

    asyncio.run(go())


def test_description_negation_does_not_invalidate_explicit_headline():
    hit = Hit(
        url=URL,
        title=URL,
        text="# Morgan Woods Headline: Cofounder @ maple.com Current role: Co-Founder Description: I do not read messages.",
    )
    assert linkedin(hit, NAME, DOMAIN) == URL
    assert not linkedin(
        hit.model_copy(update={"text": hit.text.replace("Cofounder", "Not a Cofounder")}),
        NAME,
        DOMAIN,
    )
    assert not linkedin(
        hit.model_copy(
            update={"text": "# Morgan Woods Headline: Advisor Description: Founder at Maple"}
        ),
        NAME,
        DOMAIN,
    )


def test_experience_after_description_remains_auditable():
    hit = Hit(
        url=URL,
        title=URL,
        text="# Morgan Woods Headline: Founder @ Pine Description: Some personal information ## Experience - Founder, CEO at Maple (2023 to present)",
    )
    assert linkedin(hit, NAME, DOMAIN) == URL
    excerpt = profile_excerpt(hit.text)
    assert "personal" not in excerpt
    assert linkedin(hit.model_copy(update={"text": excerpt}), NAME, DOMAIN) == URL
