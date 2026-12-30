"""Offline regression labels for the assessment domains, independent of extraction code."""

import argparse
import json
from pathlib import Path

from lead_enrichment.extraction import Profile

# Positive labels from inspected first-party excerpts and corroborated public search results.
REFERENCE = {
    "postman.com": (
        ("developer", "api"),
        {"Abhinav Asthana": "CEO", "Ankit Sobti": "", "Abhijit Kane": ""},
    ),
    "supabase.com": (("developer", "postgres"), {"Paul Copplestone": "CEO", "Ant Wilson": ""}),
    "vapi.ai": (("developer", "voice"), {"Jordan Dearsley": "CEO", "Nikhil Gupta": "CTO"}),
}


def measure(rows):
    profiles = {row["domain"]: Profile.model_validate(row) for row in rows}
    if profiles.keys() != REFERENCE.keys() or len(rows) != len(REFERENCE):
        raise ValueError("Expected one profile per reference domain")
    expected = {(domain, name) for domain, (_, people) in REFERENCE.items() for name in people}
    found = {
        (domain, p.name): p.role for domain, row in profiles.items() for p in row.key_leadership
    }
    candidates = {
        (domain, p.name) for domain, row in profiles.items() for p in row.founder_candidates
    }
    hits = expected & found.keys()
    titles = {
        (d, n): role for d, (_, people) in REFERENCE.items() for n, role in people.items() if role
    }
    usage = [r.usage for r in profiles.values()]
    tokens = [n for u in usage for n in (u.input_tokens, u.completion_tokens)]
    return dict(
        specific_audiences=sum(
            all(word in (profiles[d].target_audience or "").lower() for word in terms)
            for d, (terms, _) in REFERENCE.items()
        ),
        reference_founders=len(expected),
        verified_label_matches=len(hits),
        verified_precision=len(hits) / len(found) if found else None,
        verified_recall=len(hits) / len(expected),
        combined_label_matches=len(expected & (found.keys() | candidates)),
        unexpected_names=sorted((found.keys() | candidates) - expected),
        joint_titles=sum(
            role in found.get(key, "").upper() and "founder" in found[key].lower()
            for key, role in titles.items()
        ),
        official_links=sum(
            bool(p.linkedin_url) for r in profiles.values() for p in r.key_leadership
        ),
        probable_links=sum(
            bool(p.linkedin_candidate)
            for r in profiles.values()
            for p in [*r.key_leadership, *r.founder_candidates]
        ),
        tokens=None if None in tokens else sum(tokens),
        scores={d: p.confidence_score for d, p in profiles.items()},
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("outputs", type=Path, nargs="+")
    args = parser.parse_args()
    print(
        json.dumps(
            {str(path): measure(json.loads(path.read_bytes())) for path in args.outputs}, indent=2
        )
    )
