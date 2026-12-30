"""Additional checks beyond the frozen before/after comparison."""

import asyncio
import json

import httpx
import pytest
from test_evaluation import DOMAIN, LINK, URL, evaluate, site

from lead_enrichment import discovery, homepage
from lead_enrichment.crawl import Candidate, Plan
from lead_enrichment.extraction import extract
from lead_enrichment.providers import Settings


def test_cache_scoped_to_crawl(monkeypatch):
    calls = []

    async def resolve(host):
        calls.append(host)
        return host == DOMAIN

    async def go():
        checks = homepage.HostChecks()
        assert all(await asyncio.gather(*(checks.allowed(DOMAIN) for _ in range(8))))
        assert await checks.allowed(DOMAIN)
        assert not await checks.allowed("bad.example")
        assert await homepage.HostChecks().allowed(DOMAIN)

    monkeypatch.setattr(homepage, "public_host", resolve)
    asyncio.run(go())
    assert calls == [DOMAIN, "bad.example", DOMAIN]


def test_bounded_index(monkeypatch):
    seen = []
    maps = [
        "https://other.example/page.xml",
        URL + "sitemap.xml",
        URL + "blog.xml",
        URL + "page.xml",
        URL + "main.xml",
    ]
    index = (
        "<sitemapindex>"
        + "".join("<sitemap><loc>" + u + "</loc></sitemap>" for u in maps)
        + "</sitemapindex>"
    )

    async def resolve(host):
        return host == DOMAIN

    async def send(self, request, **kwargs):
        seen.append(str(request.url))
        body = (
            "<urlset><url><loc>" + URL + "team</loc></url></urlset>"
            if request.url.path == "/page.xml"
            else index
        )
        return httpx.Response(200, content=body.encode())

    monkeypatch.setattr(discovery, "public_host", resolve)
    monkeypatch.setattr(httpx.AsyncClient, "send", send)
    assert asyncio.run(discovery.sitemap(URL)) == ("ok", [URL + "team"])
    assert seen == [URL + "sitemap.xml", URL + "page.xml", URL + "main.xml"]


def test_ambiguous_links_audited():
    page = site()
    page.profiles = {LINK: "Bob Green", LINK + "2": "Bob Green"}
    r = evaluate(page, leaders=[dict(name="Bob Green", role="CTO", evidence_id="E2")])
    assert r.audit.profile_candidates == {"Bob Green": [LINK, LINK + "2"]}
    assert r.audit.score_points["profiles"] == 0


def test_scoring_and_verbatim_quotes():
    page = site()
    page.contacts = {"privacy@maple.example": "visible text"}
    r = evaluate(
        page, audience_ids=["E2"], overview_first="Maple offers tools for backend developers."
    )
    assert r.audit.email_purposes["privacy@maple.example"] == "privacy"
    for field, quotes in r.audit.supporting_quotes.items():
        assert list(quotes) == r.audit.field_evidence[field]
        for key, q in quotes.items():
            assert q in page.passages[key].text
    assert sum(r.audit.coverage_points.values()) == 60
    assert r.profile.confidence_score == 0.525


def test_supported_title_and_audience_additions():
    page = site()
    page.passages["E1"].text = "Maple tools handle fast real time data synchronization."
    page.passages["E2"].section = "Page title"
    page.passages["E2"].text = "Maple enterprise tools for backend developers."
    r = evaluate(
        page,
        overview_first="Maple enterprise tools handle fast real time data synchronization for backend developers.",
        audience_ids=["E2"],
    )
    assert r.audit.field_evidence["company_overview.first"] == ["E1", "E2"]
    assert "overview_supplemented_by_exact_evidence" in r.audit.notes


def test_each_leader_needs_a_matching_card():
    page = site()
    page.passages["E4"] = homepage.Passage(section="Team", text="Rhea Example, CEO")
    page.profiles = {LINK: "Bob Green", LINK + "2": "Someone Else"}
    plan = Plan(DOMAIN)
    plan.accept(page, Candidate(URL, "team", 1, "link"))
    assert plan.people == {"Bob Green", "Rhea Example"}
    assert plan.leadership_state == "supported"
    assert "profiles" in plan.missing
    page2 = site()
    page2.profiles = {LINK + "3": "Rhea Example"}
    plan.accept(page2, Candidate(URL + "press", "press", 2, "link"))
    assert plan.leadership_state == "verified"
    assert "profiles" not in plan.missing


@pytest.mark.parametrize("outcome", ["fixed", "quota", "invalid", "unknown", "unsupported", "both"])
def test_bounded_repair_preserves_valid_fields(outcome):
    seen = []

    def handle(req):
        body = json.loads(req.content)
        seen.append(body)
        draft = dict(
            overview_first="Maple offers payroll software.",
            first_ids=["E1"],
            overview_second="Its dashboard tracks service errors.",
            second_ids=["E3"],
        )
        if len(seen) == 1:
            if outcome == "both":
                draft["overview_second"] = None
            draft.update(audience="backend developers", audience_ids=["E1"], leaders=[])
        else:
            assert len(seen) == 2
            assert "audience" not in body["response_format"]["json_schema"]["schema"]["properties"]
            if outcome == "quota":
                return httpx.Response(429)
            if outcome != "unsupported":
                draft["overview_first"] = "Maple provides tools for backend developers."
            if outcome == "unknown":
                draft["first_ids"] = ["E404"]
            if outcome != "both":
                draft = {"sentence": draft["overview_first"], "evidence_id": draft["first_ids"][0]}
            if outcome == "invalid":
                draft["leaders"] = []
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": json.dumps(draft)}}],
                "usage": {"prompt_tokens": 90, "completion_tokens": 18},
            },
        )

    async def go():
        page = site()
        page.contacts = {"hello@maple.example": "mailto"}
        async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as client:
            return await extract(client, DOMAIN, page, "groq", Settings("fake", groq_enabled=True))

    r = asyncio.run(go())
    assert len(seen) == len(r.audit.model_calls) == 2
    assert r.profile.contact_emails == ["hello@maple.example"]
    assert r.profile.target_audience == "backend developers"
    assert r.profile.usage.input_tokens == (None if outcome == "quota" else 180)
    assert r.profile.usage.completion_tokens == (None if outcome == "quota" else 36)
    assert bool(r.profile.company_overview) == (outcome in {"fixed", "both"})
    assert r.profile.status == ("complete" if outcome in {"fixed", "both"} else "partial")
    assert set(r.audit.timings_ms) == {"provider", "validation"}


def test_card_boundary_and_delayed_team():
    from playwright.async_api import async_playwright

    from lead_enrichment.browser import configure_browser

    async def go():
        configure_browser()
        async with async_playwright() as pw:
            browser = await pw.chromium.launch()
            page = await browser.new_page()
            html = (
                "<body><p>"
                + ("Maple developer tools. " * 20)
                + """</p>
            <script>setTimeout(()=>document.body.insertAdjacentHTML("beforeend",
                "<h2>Team</h2><article>Rhea Example, CEO</article><article>Bob Green, CTO</article>"),500)</script>"""
            )
            await page.route("**/*", lambda r: r.fulfill(content_type="text/html", body=html))
            await page.goto(URL + "team")
            result = await homepage.read_page(page, DOMAIN, "team")
            await browser.close()
            assert [p.text for p in result.passages.values() if p.section == "Team"] == [
                "Rhea Example, CEO",
                "Bob Green, CTO",
            ]

    asyncio.run(go())


@pytest.mark.parametrize(
    "suffix,ok",
    [
        ("including alerts, analytics, reports and dashboards.", True),
        ("including alerts, analytics, reports and payroll.", False),
        ("including alerts, analytics, reports and private dashboards.", False),
    ],
)
def test_two_source_clauses(suffix, ok):
    page = site()
    page.passages["E1"].text = "Maple builds tools for testing database services."
    page.passages["E2"].text = "Teams get alerts, analytics, reports and dashboards."
    claim = "Maple builds tools for testing database services " + suffix
    r = evaluate(page, overview_first=claim, first_ids=["E1", "E2"])
    assert bool(r.profile.company_overview) == ok
    if ok:
        assert set(r.audit.supporting_quotes["company_overview.first"]) == {"E1", "E2"}


def test_comma_list_does_not_swap_titles():
    page = site(bio="Alice Green, CEO, Bob Green, CTO")
    r = evaluate(page, leaders=[dict(name="Bob Green", role="CEO", evidence_id="E2")])
    assert not r.profile.key_leadership


def test_conflicting_claims_are_not_decided_by_order():
    page = site()
    page.passages["E4"] = homepage.Passage(section="Leadership", text="Bob Green, CEO")
    page.passages["E5"] = homepage.Passage(section="About", text="Maple offers payroll software.")
    people = [
        dict(name="Bob Green", role="CTO", evidence_id="E2"),
        dict(name="Bob Green", role="CEO", evidence_id="E4"),
    ]
    for claims in (people, people[::-1]):
        r = evaluate(
            page,
            overview_first="Maple offers payroll software.",
            first_ids=["E1", "E5"],
            leaders=claims,
        )
        assert not r.profile.company_overview
        assert not r.profile.key_leadership
        assert "conflicting_leadership_titles" in r.audit.warnings
