"""Regression checks for the diagnostic runner only."""

import sqlite3
from contextlib import closing
from time import time

import pytest

from lead_enrichment import context, crawl
from tools.attribute import assess
from tools.ceiling import ARMS, cached, experiment_candidate


def test_read_only_search(tmp_path):
    path = tmp_path / "db"
    with closing(sqlite3.connect(path)) as db:
        db.execute("create table hits (id text, ts real, payload text)")
        db.execute("insert into hits values (?,?,?)", ("x", time(), "[]"))
        db.commit()
    assert cached(path, "x")[1] == []
    assert cached(path, "no-hit") is None
    with pytest.raises(RuntimeError):
        cached(path, "x", reserve=True)


def test_diagnostic_limits_do_not_change_defaults():
    assert ARMS["A"] == (crawl.MAX_PAGES, False, context.MAX_PASSAGES, context.EVIDENCE_BUDGET)
    assert not experiment_candidate(
        "https://example.com/", "https://other.example/blog/one", "", "example.com", 1, "link"
    )


def test_missing_profiles_are_not_evidence_of_unavailability():
    row = {
        "profile": {
            "domain": "notion.com",
            "key_leadership": [],
            "founder_candidates": [],
            "contact_emails": [],
            "company_overview": "text",
            "target_audience": "teams",
            "usage": {"tavily_reserved": 0},
        },
        "audit": {"source": {"visits": []}, "search": {"calls": []}, "profile_candidates": {}},
        "drafts": [],
        "links": {},
        "rendered": {},
    }
    report = assess(row)
    assert report["summary"]["availability"] == 0
    assert report["summary"]["unknown"] == 4
