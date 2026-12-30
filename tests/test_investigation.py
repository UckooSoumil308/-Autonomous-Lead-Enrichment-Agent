"""Replay public evidence through the field planner and fallback boundaries."""

import asyncio
from datetime import UTC, datetime

import httpx
import pytest

from lead_enrichment.basis import finalize
from lead_enrichment.extraction import Extraction, assemble
from lead_enrichment.founders import cite, investigate, recheck_reserve
from lead_enrichment.homepage import Homepage, Passage, Visit
from lead_enrichment.identity import profile_key
from lead_enrichment.investigation import Action, accept_page, distinguish, plan
from lead_enrichment.providers import Settings, parse_probe
from lead_enrichment.scheduler import Scheduler
from lead_enrichment.search import classify_search
from lead_enrichment.tavily import Hit, Lookup

NAME = "Alex Stone"
URL = "https://www.linkedin.com/in/alex-stone"
OTHER = "https://www.linkedin.com/in/alex-stone-2"


def case():
    page = Homepage(
        url="https://cedar.com/",
        retrieved_at=datetime.now(UTC),
        passages={
            "E1": Passage(
                section="Description",
                text="Cedar makes data tools. Cedar monitors jobs for engineers.",
            ),
            "E2": Passage(
                section="Organization founders", text=NAME + ", Founder", kind="json_ld_founder"
            ),
        },
        contacts={},
        profiles={},
        visits=[Visit(url="https://cedar.com/", reason="input:homepage", depth=0, outcome="ok")],
    )
    draft = Extraction(
        overview_first=None,
        overview_second=None,
        first_ids=[],
        second_ids=[],
        audience="engineers",
        audience_ids=["E1"],
        leaders=[],
    )
    return assemble("cedar.com", page, "groq", {"status": "ok"}, draft)


def proof(link=URL):
    return Hit(
        url="https://news.example.net/story",
        title="Interview",
        text=f"Alex Stone founded Cedar. Alex Stone LinkedIn: {link}",
    )


def test_health_is_separate_from_evidence():
    r = case()
    finalize(r)
    a = r.audit
    assert a.execution_status == "succeeded" and a.data_completeness == "partial"
    assert a.field_basis["contact_emails"].level == "missing"
    assert a.field_basis["target_audience"].citations[0].excerpt in a.source.passages["E1"].text
    assert a.field_basis["key_leadership[0]"].identity_key == "cedar.com|alex stone"
    assert not plan(r, 1)
    assert [x.kind for x in plan(r, 2)] == ["official_profile", "official_contact"]


def test_profiles_are_normalized_without_merging_people():
    assert profile_key(URL) == profile_key("https://in.linkedin.com/in/Alex-Stone/")
    assert profile_key("https://evil.example/in/alex-stone") is None
    assert distinguish(NAME, "cedar.com", [URL, OTHER], [proof()])[0] == URL
    assert not distinguish(NAME, "cedar.com", [URL, OTHER], [proof(), proof(OTHER)])
    assert not distinguish(
        NAME,
        "cedar.com",
        [URL, OTHER],
        [proof().model_copy(update={"text": "Alex Stone founded Cedar. Other Person " + URL})],
    )


def test_ambiguous_follow_up_stops_at_probable():
    r = case()
    trace = r.audit.search
    trace.status = "no_match"
    r.audit.profile_candidates[NAME] = [URL, OTHER]
    for url in [URL, OTHER]:
        cite(
            trace,
            "key_leadership[0].conflict",
            Hit(url=url, title="Alex Stone - LinkedIn", text="Founder at Cedar"),
        )

    class Search:
        async def find(self, trace, query):
            trace.calls.append(Lookup(query=query, status="ok"))
            return [proof()]

    asyncio.run(investigate(r, Search(), None, 1))
    finalize(r)
    assert len(trace.calls) == 1
    link = r.audit.field_basis["key_leadership[0].linkedin_url"]
    assert link.level == "probable" and len(link.citations) == 2
    assert r.profile.key_leadership[0].linkedin_url is None
    assert r.profile.key_leadership[0].linkedin_candidate.url == URL


def test_contacts_require_official_render():
    r = case()
    action = Action("contact_emails", "official_contact", "")
    page = r.audit.source.model_copy(
        update={
            "contacts": {"support@cedar.com": "mailto", "support@outside.net": "mailto"},
            "url": "https://outside.net/",
        }
    )
    assert not accept_page(r, page, action)
    page.url = "https://cedar.com/support"
    assert accept_page(r, page, action)
    finalize(r)
    assert r.profile.contact_emails == ["support@cedar.com"]
    assert r.audit.field_basis["contact_emails[0]"].citations[0].url == page.url
    assert not any(x.kind == "official_contact" for x in plan(r, 5))


def test_filtered_passage_recovery():
    r = case()
    item = Passage(section="About", text="Kim River co-founded Cedar.")
    r.audit.source.reserve = [("https://cedar.com/about", item)]
    hits = [
        Hit(
            url="https://one.org/article",
            title="",
            text="Kim River founded Cedar. Engineering origins in Boston.",
        ),
        Hit(
            url="https://two.com/article",
            title="",
            text="Cedar was founded by Kim River. Early product development history.",
        ),
    ]
    recheck_reserve(r, hits)
    assert r.profile.key_leadership[-1].name == "Kim River"
    assert "reserve" not in r.audit.source.model_dump()
    assert r.audit.source.sources["F2"] == "https://cedar.com/about"


def test_quota_explicit():
    response = httpx.Response(402)
    assert classify_search(response)["status"] == parse_probe(response)["status"] == "quota"


@pytest.mark.parametrize("valid", [True, False])
def test_escalation_only_fills_verified_missing_overview(monkeypatch, valid):
    r = case()
    r.audit.notes.append("overview_repair_unsuccessful")
    r.audit.model_calls = [{"status": "ok"}, {"status": "ok"}]

    async def fallback(*args):
        return {"status": "ok"}, {
            "overview_first": "Cedar makes data tools.",
            "first_ids": ["E1"],
            "overview_second": "Cedar monitors jobs.",
            "second_ids": ["E1" if valid else "E999"],
        }

    monkeypatch.setattr("lead_enrichment.scheduler.repair_overview", fallback)

    async def run():
        cfg = Settings(cf_token="test", cf_id="a" * 32, cf_enabled=True)
        s = Scheduler(None, cfg, "auto")
        await s.escalate(r, r.audit.source, None)

    asyncio.run(run())
    assert bool(r.profile.company_overview) == valid
    assert r.profile.target_audience == "engineers"
    assert r.profile.key_leadership[0].name == NAME
    assert r.audit.model_calls[-1]["stage"] == "overview_escalation"


def test_possessive_list_needs_two_corroborated_names():
    from lead_enrichment.identity import founder_pair

    pair = {"Alex Stone", "Kim River"}
    text = "The jury includes our founders, Alex Stone and Kim River , and YC partners."
    assert founder_pair(text, "News", pair) == pair
    assert not founder_pair(text, "Customer stories", pair)
    assert not founder_pair(text, "News", {"Alex Stone"})
    assert not founder_pair("They are not our founders, Alex Stone and Kim River.", "News", pair)


@pytest.mark.parametrize(
    "code,expected",
    [(402, "quota"), (403, "authorization"), (429, "rate_limit"), (503, "upstream")],
)
def test_health_taxonomy(code, expected):
    r = case()
    r.audit.model_calls = [{"http": code, "status": "http_error"}]
    r.audit.search.calls.append(Lookup(query="test", status="http_error", http=code))
    finalize(r)
    assert (
        r.audit.model_calls[0]["failure_category"]
        == r.audit.search.calls[0].failure_category
        == expected
    )
