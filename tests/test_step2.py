"""Offline regression checks for Phase 6.9 Step 2 adaptive recovery and bounded autonomy."""

import asyncio
from datetime import UTC, datetime, timedelta

import httpx
import pytest

from lead_enrichment.discovery import canonical, read_xml, targeted_candidate
from lead_enrichment.extraction import Extraction, FounderCandidate, assemble
from lead_enrichment.founders import investigate
from lead_enrichment.homepage import Homepage, Passage, Visit
from lead_enrichment.providers import Settings
from lead_enrichment.recovery import parse_security, recover, shortlist
from lead_enrichment.scheduler import Scheduler
from lead_enrichment.tavily import Lookup


def make_result(domain: str = "cedar.com", visits: int = 5):
    page = Homepage(
        url=f"https://{domain}/",
        retrieved_at=datetime.now(UTC),
        passages={
            "E1": Passage(
                section="Description",
                text="Cedar builds cloud workflows for developers.",
            )
        },
        contacts={},
        profiles={},
        visits=[
            Visit(url=f"https://{domain}/p{i}", reason="link:about", depth=1, outcome="ok")
            for i in range(visits)
        ],
        research_links=[
            (
                f"https://{domain}/",
                f"https://{domain}/es-es/blog/first-block-with-alex-stone",
                "Spanish interview",
            ),
            (
                f"https://{domain}/",
                f"https://{domain}/blog/first-block-with-alex-stone",
                "English interview",
            ),
            (f"https://{domain}/", f"https://{domain}/legal/privacy-notice", "Privacy"),
        ],
    )
    draft = Extraction(
        overview_first="Cedar builds cloud workflows.",
        first_ids=["E1"],
        overview_second="Cedar builds workflows for developers.",
        second_ids=["E1"],
        audience="developers",
        audience_ids=["E1"],
        leaders=[],
    )
    result = assemble(domain, page, "groq", {"status": "ok"}, draft)
    result.profile.founder_candidates.append(FounderCandidate(name="Alex Stone", source_ids=["S1"]))
    return result


def test_parse_security_validates_expiry_canonical_and_domain():
    future = (datetime.now(UTC) + timedelta(days=30)).isoformat().replace("+00:00", "Z")
    past = (datetime.now(UTC) - timedelta(days=1)).isoformat().replace("+00:00", "Z")
    url = "https://cedar.com/.well-known/security.txt"
    good = (
        f"# comment\nContact: mailto:security@cedar.com\n"
        f"Contact: mailto:other@outside.net\nExpires: {future}\nCanonical: {url}\n"
    )
    assert parse_security(good, url, "cedar.com") == {"security@cedar.com": "security.txt"}
    assert parse_security(good.replace(future, past), url, "cedar.com") == {}
    assert (
        parse_security(
            good.replace(url, "https://other.com/.well-known/security.txt"), url, "cedar.com"
        )
        == {}
    )


def test_read_xml_follows_same_site_redirect_and_blocks_cross_origin(monkeypatch):
    async def public_ok(_host: str) -> bool:
        return True

    monkeypatch.setattr("lead_enrichment.discovery.public_host", public_ok)

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/sitemap.xml":
            return httpx.Response(301, headers={"location": "/sitemap-index.xml"})
        if request.url.path == "/sitemap-index.xml":
            return httpx.Response(200, content=b"<urlset/>")
        if request.url.path == "/evil.xml":
            return httpx.Response(302, headers={"location": "https://other.example/sitemap.xml"})
        return httpx.Response(404)

    async def check():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            status, body = await read_xml(client, "https://cedar.com/sitemap.xml")
            assert status == "ok" and body == b"<urlset/>"
            status2, body2 = await read_xml(client, "https://cedar.com/evil.xml")
            assert status2 == "http_302" and body2 == b""

    asyncio.run(check())


def test_targeted_candidate_splits_hard_and_soft_filters():
    assert canonical("https://cedar.com/", "/legal/privacy-notice", "cedar.com") is None
    assert (
        targeted_candidate(
            "https://cedar.com/", "/legal/privacy-notice", "Privacy", "cedar.com", {"email"}
        )
        is not None
    )
    assert (
        targeted_candidate(
            "https://cedar.com/", "/legal/privacy-notice", "Privacy", "cedar.com", {"people"}
        )
        is None
    )
    assert (
        targeted_candidate(
            "https://cedar.com/", "/login", "Sign in", "cedar.com", {"email", "people"}
        )
        is None
    )
    assert (
        targeted_candidate(
            "https://cedar.com/",
            "/blog/first-block-with-alex-stone",
            "Story",
            "cedar.com",
            {"people"},
            ["alex-stone"],
        )
        is not None
    )


def test_shortlist_prefers_english_over_localized_copy():
    r = make_result()
    options = shortlist(r)
    first_url = next(iter(options.values()))[0]
    assert first_url == "https://cedar.com/blog/first-block-with-alex-stone"


@pytest.mark.parametrize("reply,expected_action", [("STOP", "stop"), ("A2", "official_contact")])
def test_investigate_action_selector_is_closed_set(reply, expected_action):
    r = make_result(visits=1)
    r.audit.source.passages["E2"] = Passage(
        section="Organization founders", text="Alex Stone, Founder", kind="json_ld_founder"
    )
    r.profile.key_leadership.clear()
    r = assemble(
        "cedar.com",
        r.audit.source,
        "groq",
        {"status": "ok"},
        Extraction(
            overview_first=None,
            overview_second=None,
            first_ids=[],
            second_ids=[],
            audience=None,
            audience_ids=[],
            leaders=[],
        ),
    )
    r.audit.search.status = "no_match"
    called = []

    class Search:
        async def find(self, trace, query):
            called.append(query)
            trace.calls.append(Lookup(query=query, status="ok"))
            return []

    async def choose(_options):
        return reply

    asyncio.run(investigate(r, Search(), None, 2, choose))
    assert r.audit.decisions[0].action == expected_action
    if reply == "STOP":
        assert not called
    else:
        assert called and "contact" in called[0]


def test_recover_honors_explicit_max_pages_unless_adaptive(monkeypatch):
    r = make_result(visits=5)
    visited = []

    async def fake_revisit(_browser, _domain, url, _src):
        visited.append(url)
        return None

    async def fake_security(_result, _client):
        return False

    monkeypatch.setattr("lead_enrichment.recovery.revisit", fake_revisit)
    monkeypatch.setattr("lead_enrichment.recovery.security_contact", fake_security)

    async def check():
        cfg = Settings()
        async with httpx.AsyncClient() as client:
            scheduler = Scheduler(client, cfg, "auto")
            deadline = asyncio.get_running_loop().time() + 20
            await recover(r, scheduler, None, deadline, 5)
            assert visited == []
            await recover(r, scheduler, None, deadline, 5, adaptive_pages=10)
            # First tries untried founder/team candidate, then moves to untried contact category.
            assert visited == [
                "https://cedar.com/blog/first-block-with-alex-stone",
                "https://cedar.com/legal/privacy-notice",
            ]

    asyncio.run(check())


def test_shortlist_distinguishes_vulnerability_only_email_and_prefers_direct_privacy():
    r = make_result(visits=5)
    r.profile.contact_emails = ["security@cedar.com"]
    r.audit.email_purposes["security@cedar.com"] = "vulnerability_disclosure"
    r.audit.source.research_links.append(
        ("https://cedar.com/", "https://cedar.com/help/category/privacy", "Privacy Help")
    )
    options = shortlist(r, exclude_categories={"team"})
    urls = [v[0] for v in options.values()]
    assert urls[0] == "https://cedar.com/legal/privacy-notice"


def test_context_near_dedup_and_discovery_reserve():
    from lead_enrichment.context import merge

    p = Homepage(
        url="https://cedar.com/",
        retrieved_at=datetime.now(UTC),
        passages={
            f"E{i}": Passage(
                section="Features",
                text=(
                    f"Cedar builds reliable distributed workflow pipelines for enterprise systems item {i} today."
                ),
            )
            for i in range(1, 35)
        },
        contacts={},
        profiles={},
    )
    # Near-duplicate variant with 1 token changed out of 11.
    p.passages["E35"] = Passage(
        section="Footer",
        text="Cedar builds reliable distributed workflow pipelines for enterprise systems item 1 now.",
    )
    # Novel founding phrasing not matching ROLE regex directly.
    p.passages["E36"] = Passage(
        section="Story",
        text="Cedar was started by Alex Stone and Kim River in 2019 to simplify observability pipelines.",
    )
    merged = merge([p], [], "page_limit")
    assert merged.context_stats["selected_passages"] <= 28
    assert merged.context_stats["duplicates_removed"] >= 1
    assert any("started by Alex Stone" in item.text for item in merged.passages.values())


@pytest.mark.parametrize(
    "section,text,name,role,quote,rel,scope,expected",
    [
        (
            "Story",
            "Cedar was started by Alex Stone in 2018.",
            "Alex Stone",
            "Founder",
            "Cedar was started by Alex Stone in 2018.",
            "founding",
            "historical",
            "accepted",
        ),
        (
            "About",
            "Our founding duo, Alex Stone and Kim River, launched Cedar.",
            "Kim River",
            "Co-founder",
            "Our founding duo, Alex Stone and Kim River, launched Cedar.",
            "founding",
            "historical",
            "accepted",
        ),
        (
            "Origin",
            "Together, Maya Lin and Sam Patel built Cedar from scratch.",
            "Maya Lin",
            "Co-founder",
            "Together, Maya Lin and Sam Patel built Cedar from scratch.",
            "founding",
            "historical",
            "accepted",
        ),
        (
            "Customer stories",
            "Our customer, Jane Smith, founder of Example Labs, uses Cedar.",
            "Jane Smith",
            "Founder",
            "Jane Smith, founder of Example Labs",
            "founding",
            "historical",
            "rejected",
        ),
        (
            "News",
            "Alex Stone, founder of Other Labs, praised the launch.",
            "Alex Stone",
            "Founder",
            "Alex Stone, founder of Other Labs",
            "founding",
            "historical",
            "rejected",
        ),
        (
            "Story",
            "Cedar was started by Alex Stone in 2018.",
            "Alex Stone",
            "CEO",
            "Cedar was started by Alex Stone in 2018.",
            "founding",
            "historical",
            "rejected",
        ),
        (
            "Story",
            "Cedar was not founded by Alex Stone.",
            "Alex Stone",
            "Founder",
            "Cedar was not founded by Alex Stone.",
            "founding",
            "historical",
            "rejected",
        ),
        (
            "Story",
            "Cedar was built in 2018.",
            "Alex Stone",
            "Founder",
            "Cedar was founded by Alex Stone.",
            "founding",
            "historical",
            "rejected",
        ),
        (
            "History",
            "Alex Stone and Kim River built the company from a garage.",
            "Alex Stone",
            "Founder",
            "Alex Stone and Kim River built the company from a garage.",
            "founding",
            "historical",
            "ambiguous",
        ),
    ],
)
def test_quote_grounded_layer1_invariants(section, text, name, role, quote, rel, scope, expected):
    from lead_enrichment.grounding import quote_check

    passage = Passage(section=section, text=text)
    assert (
        quote_check(passage, name, role, "https://cedar.com/story", quote, rel, scope) == expected
    )


@pytest.mark.parametrize("verdict,expected_count", [("supported", 1), ("insufficient_evidence", 0)])
def test_layer2_semantic_verifier_only_checks_ambiguous_claims(
    monkeypatch, verdict, expected_count
):
    from lead_enrichment.extraction import (
        LLMClaim,
        LLMExtraction,
        RelationshipVerdict,
        extract,
    )

    page = Homepage(
        url="https://cedar.com/history",
        retrieved_at=datetime.now(UTC),
        passages={
            "E1": Passage(
                section="History",
                text="Alex Stone and Kim River built the company from a garage. Cedar offers cloud workflows for developers.",
            ),
            "E2": Passage(
                section="Quotes",
                text="Our customer, Jane Smith, founder of Other Labs, uses Cedar.",
            ),
        },
        contacts={},
        profiles={},
    )
    replies = iter(
        [
            LLMExtraction(
                overview_first="Cedar offers cloud workflows.",
                first_ids=["E1"],
                overview_second="Cedar offers cloud workflows for developers.",
                second_ids=["E1"],
                audience="developers",
                audience_ids=["E1"],
                leaders=[
                    LLMClaim(
                        name="Alex Stone",
                        role="Founder",
                        evidence_id="E1",
                        company="Cedar",
                        relationship="founding",
                        supporting_quote="Alex Stone and Kim River built the company from a garage.",
                        temporal_scope="historical",
                    ),
                    # Hard-rejected customer bio must NEVER reach Layer 2.
                    LLMClaim(
                        name="Jane Smith",
                        role="Founder",
                        evidence_id="E2",
                        company="Cedar",
                        relationship="founding",
                        supporting_quote="Jane Smith, founder of Other Labs",
                        temporal_scope="historical",
                    ),
                ],
            ),
            RelationshipVerdict(
                verdict=verdict,
                reason_code="explicit_target_role"
                if verdict == "supported"
                else "negated_or_unclear",
                evidence_id="E1",
            ),
        ]
    )
    calls = []

    async def fake_complete(_client, _provider, _cfg, schema, _sys, _ctx):
        calls.append(schema.__name__)
        return {"status": "ok", "prompt_tokens": 20, "completion_tokens": 8}, next(replies)

    monkeypatch.setattr("lead_enrichment.extraction.complete", fake_complete)
    cfg = Settings(groq_key="test", groq_enabled=True)
    result = asyncio.run(extract(None, "cedar.com", page, "groq", cfg))
    assert calls == ["LLMExtraction", "RelationshipVerdict"]
    assert len(result.profile.key_leadership) == expected_count
    assert result.profile.usage.input_tokens == 40


def test_layer2_skips_deferred_official_byline(monkeypatch):
    from lead_enrichment.extraction import LLMClaim, LLMExtraction, extract

    page = Homepage(
        url="https://cedar.com/blog/cedar-series-a",
        retrieved_at=datetime.now(UTC),
        passages={
            "E1": Passage(
                section="Description",
                text="Cedar builds cloud workflows for developers.",
            ),
            "E2": Passage(
                section="Article author",
                text="Alex Stone Co-Founder",
                kind="byline",
            ),
        },
        contacts={},
        profiles={},
    )
    calls = []

    async def fake_complete(_client, _provider, _cfg, schema, _sys, _ctx):
        calls.append(schema.__name__)
        return (
            {"status": "ok", "prompt_tokens": 10, "completion_tokens": 5},
            LLMExtraction(
                overview_first="Cedar builds cloud workflows.",
                first_ids=["E1"],
                overview_second="Cedar builds workflows for developers.",
                second_ids=["E1"],
                audience="developers",
                audience_ids=["E1"],
                leaders=[
                    LLMClaim(
                        name="Alex Stone",
                        role="Co-Founder",
                        evidence_id="E2",
                        company="Cedar",
                        relationship="founding",
                        supporting_quote="Alex Stone Co-Founder",
                        temporal_scope="current",
                    )
                ],
            ),
        )

    monkeypatch.setattr("lead_enrichment.extraction.complete", fake_complete)
    result = asyncio.run(
        extract(None, "cedar.com", page, "groq", Settings(groq_key="test", groq_enabled=True))
    )
    assert calls == ["LLMExtraction"]
    assert not result.profile.key_leadership
    assert "byline_deferred_for_corroboration" in result.audit.notes


def test_merge_recovery_enriches_bare_audience_from_homepage_metadata():
    from lead_enrichment.recovery import merge_recovery

    base_page = Homepage(
        url="https://cedar.com/",
        retrieved_at=datetime.now(UTC),
        passages={
            "E1": Passage(
                section="Description",
                text="Cedar is a collaboration platform for API development.",
            )
        },
        contacts={},
        profiles={},
    )
    base_draft = Extraction(
        overview_first="Cedar is a collaboration platform for API development.",
        first_ids=["E1"],
        overview_second="Cedar is a collaboration platform for API development.",
        second_ids=["E1"],
        audience=None,
        audience_ids=[],
        leaders=[],
    )
    base = assemble("cedar.com", base_page, "groq", {"status": "ok"}, base_draft)
    extra_page = Homepage(
        url="https://cedar.com/",
        retrieved_at=datetime.now(UTC),
        passages={
            "R1": Passage(
                section="Hero",
                text="Trusted by millions of developers worldwide.",
            )
        },
        contacts={},
        profiles={},
        sources={"R1": "https://cedar.com/"},
    )
    extra_draft = Extraction(
        overview_first=None,
        first_ids=[],
        overview_second=None,
        second_ids=[],
        audience="developers",
        audience_ids=["R1"],
        leaders=[],
    )
    recovered = assemble("cedar.com", extra_page, "cloudflare", {"status": "ok"}, extra_draft)
    merge_recovery(base, recovered)
    assert base.profile.target_audience == "developers working on API development"
    assert base.audit.score_points["audience"] == 18
    assert "audience_task_from_product_metadata" in base.audit.notes
    assert set(base.audit.field_evidence["target_audience"]) == {"R1", "E1"}


@pytest.mark.parametrize(
    "text,role",
    [
        ("Alex Stone built a dashboard for Cedar.", "Founder"),
        ("Alex Stone founded Cedar in 2011.", "CEO"),
        ("Alex Stone interviewed the founders of Cedar.", "Co-founder"),
        ("Alex Stone, Founder of Other Labs, presented Cedar.", "Founder"),
        ("Alex Stone was formerly Cedar CEO.", "CEO"),
    ],
)
def test_role_cannot_be_inferred_from_unrelated_activity(text, role):
    from lead_enrichment.grounding import quote_check

    p = Passage(section="Story", text=text)
    assert quote_check(p, "Alex Stone", role, "https://cedar.com/story", text) == "rejected"


def test_cropped_negation_is_preserved():
    from lead_enrichment.grounding import quote_check

    p = Passage(section="Story", text="It is not true that Alex Stone founded Cedar.")
    assert (
        quote_check(p, "Alex Stone", "Founder", "https://cedar.com", "Alex Stone founded Cedar.")
        == "rejected"
    )


def test_roster_requires_complete_cards():
    from lead_enrichment.grounding import team_founders

    p = Passage(
        section="Meet our founders",
        text="Meet our founders Alex Stone Co-founder and CEO (pilot) Kim \u00d8degard Co-founder (engineer)",
    )
    assert team_founders(p, "cedar.com") == [
        ("Alex Stone", "Co-founder and CEO"),
        ("Kim \u00d8degard", "Co-founder"),
    ]
    assert not team_founders(p.model_copy(update={"section": "Customer stories"}), "cedar.com")


def test_customer_usage_does_not_define_an_audience():
    from lead_enrichment.grounding import support

    page = make_result().audit.source
    page.passages["E2"] = Passage(section="", text="Acme serves millions of visitors on Cedar.")
    assert not support("Acme", ["E2"], page, audience=True)


@pytest.mark.parametrize(
    "link",
    [
        "evil.linkedin.com/in/alex",
        "http://linkedin.com/in/alex",
        "https://evil.com/linkedin.com/in/alex",
        "linkedin.com/in/alex/posts",
        "linkedin.com/in/alex.example",
    ],
)
def test_publisher_requires_clean_personal_url(link):
    from lead_enrichment.identity import published_profiles
    from lead_enrichment.tavily import Hit

    h = Hit(url="https://example.org/team", title="Cedar founders", text="Alex Stone " + link)
    assert not published_profiles("Alex Stone", "cedar.com", [h])


def test_publisher_roster_reuses_one_lookup_without_score_credit():
    from lead_enrichment.basis import evaluate
    from lead_enrichment.extraction import Leader
    from lead_enrichment.founders import recover_profiles
    from lead_enrichment.tavily import Hit

    r = make_result()
    r.profile.founder_candidates.clear()
    r.profile.key_leadership = [
        Leader(name=n, role="Founder", linkedin_url=None) for n in ["Alex Stone", "Kim River"]
    ]
    r.audit.search.status = "no_match"
    score = r.profile.confidence_score

    class Search:
        async def find(self, trace, query):
            trace.calls.append(Lookup(query=query, status="ok", credits=1, reserved=1))
            return [
                Hit(
                    url="https://example.org/team",
                    title="Cedar co-founders",
                    text="Alex Stone www.linkedin.com/in/alex/ Kim River https://linkedin.com/in/kim",
                )
            ]

    asyncio.run(recover_profiles(r, Search(), 10))
    assert r.profile.usage.tavily_credits == 1
    assert r.profile.confidence_score == score
    for i, slug in enumerate(("alex", "kim")):
        person = r.profile.key_leadership[i]
        assert not person.linkedin_url
        assert person.linkedin_candidate.url == "https://www.linkedin.com/in/" + slug
        assert evaluate(r)[f"key_leadership[{i}].linkedin_url"].level == "probable"


def test_metadata_imperative_needs_same_source_and_passes_verifier():
    from lead_enrichment.extraction import metadata_overview

    page = make_result().audit.source
    page.passages[
        "E1"
    ].text = (
        "Cedar is the development system for teams. Bring code and reviews together in one system."
    )
    value = metadata_overview("cedar.com", page)
    assert value.overview_second == "It brings code and reviews together in one system."
    draft = Extraction(**value.model_dump(), audience="teams", audience_ids=["E1"], leaders=[])
    assert assemble("cedar.com", page, "groq", {"status": "ok"}, draft).profile.company_overview
    offline = assemble("cedar.com", page, "groq", {"status": "network_error"}, None)
    assert offline.profile.company_overview and offline.profile.status == "partial"
    assert "network_error" in offline.audit.warnings
    page.passages["E1"].text = "Bring code and reviews together in one system."
    assert not metadata_overview("cedar.com", page)


def test_joint_roster_title_duplicate_and_conflict():
    from lead_enrichment.extraction import roster_equivalent

    assert roster_equivalent("Co-founder, CEO", "Co-founder, CEO")
    assert roster_equivalent("CEO & Cofounder", "Co-founder, CEO")
    assert not roster_equivalent("CTO and Co-founder", "Co-founder, CEO")


def test_branded_roster_suffix_requires_uninterrupted_cards():
    from lead_enrichment.grounding import team_founders

    p = Passage(
        section="Meet the team behind Cedar",
        text="Alex Stone Co-founder, CEO Kim River COO Casey Lane Head of Product Design",
    )
    assert team_founders(p, "cedar.com")[1:] == [
        ("Kim River", "COO"),
        ("Casey Lane", "Head of Product Design"),
    ]
    assert (
        len(team_founders(p.model_copy(update={"text": p.text + " at Other Labs"}), "cedar.com"))
        == 1
    )
