"""Offline evaluation of the five ceiling arms. No model or search requests."""

import json
from collections import Counter
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path("outputs/phase-6.9")
STAGES = "discovery navigation rendering selection extraction validation reconciliation availability".split()
REFERENCE = json.loads(
    Path(__file__).with_name("ceiling_reference.json").read_text(encoding="utf8")
)


def leader_sources(row):
    source = row["audit"]["source"] or {}
    fields = row["audit"]["field_evidence"]
    return {
        person["name"]: source["sources"][refs[0]]
        for i, person in enumerate(row["profile"]["key_leadership"])
        if (refs := fields.get(f"key_leadership[{i}]")) and refs[0] in source["sources"]
    }


def assess(row, baseline=None):
    a, p = row["audit"], row["profile"]
    domain = p["domain"]
    reference = REFERENCE[domain]
    source = a["source"] or {}
    visits = source.get("visits", [])
    selected = " ".join(
        item["text"] for k, item in source.get("passages", {}).items() if k.startswith("E")
    )
    rendered = " ".join(text for page in row["rendered"].values() for text in page["passages"])
    leaders = {item["name"]: item for item in p["key_leadership"]}
    candidates = {item["name"]: item for item in p["founder_candidates"]}
    drafts = row["drafts"]
    losses = []

    def miss(field, stage, reason, certainty="confirmed"):
        losses.append(dict(field=field, stage=stage, certainty=certainty, reason=reason))

    for key, flag in (("company_overview", "overview"), ("target_audience", "audience")):
        if not p[key]:
            if not source:
                miss(key, "rendering", "No usable site")
            elif any(d[flag] for d in drafts):
                miss(key, "validation", "Draft present but rejected")
            elif a["provider_status"] != "ok":
                miss(key, "extraction", a["provider_status"])
            else:
                miss(
                    key,
                    "extraction",
                    "No complete draft. Sufficiency of selected evidence unknown",
                    "suspected",
                )
    for email in reference["contacts"]:
        if email in p["contact_emails"]:
            continue
        field = "contact_emails." + email
        if email.endswith("@makenotion.com"):
            miss(
                field,
                "discovery",
                "Trust Center contact not recovered. Alternate email domain also outside policy",
                "suspected",
            )
        elif email == "privacy@vercel.com" and "/legal/privacy-notice" in row["links"]:
            eligible = row["links"]["/legal/privacy-notice"] == "eligible"
            miss(
                field,
                "navigation" if eligible else "discovery",
                "Privacy notice eligible but unvisited" if eligible else "Privacy notice filtered",
            )
        elif email == "responsible.disclosure@vercel.com":
            miss(field, "discovery", "No security.txt discovery route")
        elif any(email in page["emails"] for page in row["rendered"].values()):
            miss(
                field,
                "validation",
                "Address present on a rendered page but absent after merge or checks",
                "suspected",
            )
        else:
            miss(field, None, "No address in captured pages", "unknown")
    for name, url in reference["people"].items():
        field = "leadership." + name
        person = leaders.get(name) or candidates.get(name) or {}
        if name not in leaders:
            witness = (baseline or {}).get(name)
            if name in selected and not any(name in d["people"] for d in drafts):
                miss(
                    field,
                    "extraction",
                    "Name in context but no model proposal. Check role support.",
                    "suspected",
                )
            elif name in rendered and name not in selected and witness:
                miss(
                    field,
                    "selection",
                    "Alternate mention dropped and baseline source not visited",
                    "suspected",
                )
            elif witness and witness not in {page["url"] for page in row["rendered"].values()}:
                failed = next(
                    (v for v in visits if v["url"] == witness and v["outcome"] != "ok"), None
                )
                miss(
                    field,
                    "rendering" if failed else "navigation",
                    ("Failed visit: " if failed else "Baseline source not rendered: ") + witness,
                )
            elif any(name in d["people"] for d in drafts):
                miss(
                    field,
                    "validation",
                    "Proposed name not retained. Role and citation require review",
                    "suspected",
                )
            elif domain == "notion.com" and any(
                "first-block-with-ivan-zhao" in k for k in row["links"]
            ):
                eligible = any(
                    "first-block-with-ivan-zhao" in k and v == "eligible"
                    for k, v in row["links"].items()
                )
                miss(
                    field,
                    "navigation" if eligible else "discovery",
                    "Localized article eligible but unvisited"
                    if eligible
                    else "Localized article filtered before ranking",
                    "suspected",
                )
            elif name in candidates:
                miss(field, "reconciliation", "Only external evidence accepted")
            else:
                miss(field, None, "No identity evidence in the trace", "unknown")
        link = field + ".linkedin_url"
        if person.get("linkedin_url") and (
            not url or url.rstrip("/") == person["linkedin_url"].rstrip("/")
        ):
            continue
        if name in a["profile_candidates"]:
            miss(link, "reconciliation", "Competing profiles")
        elif person.get("linkedin_candidate"):
            miss(link, "reconciliation", "External match without official confirmation")
        elif not url:
            miss(link, None, "No verified URL label or accepted match", "unknown")
        else:
            miss(link, None, "Previously verified link missing", "unknown")
    counts = Counter(x["stage"] or "unknown" for x in losses)
    stats = source.get("context_stats", {})
    return dict(
        domain=domain,
        losses=losses,
        summary={k: counts[k] for k in [*STAGES, "unknown"]},
        metrics=dict(
            pages=sum(v["reason"] != "missing_links" for v in visits),
            failed_pages=sum(
                v["reason"] != "missing_links"
                and v["outcome"] not in {"ok", "duplicate_content", "duplicate_redirect"}
                for v in visits
            ),
            collected=stats.get("collected_passages", 0),
            selected=stats.get("selected_passages", 0),
            estimated_tokens=stats.get("estimated_evidence_tokens", 0),
            overview=int(bool(p["company_overview"])),
            audience=int(bool(p["target_audience"])),
            emails=len(p["contact_emails"]),
            leaders=len(leaders.keys() & reference["people"].keys()),
            profiles=sum(bool(v["linkedin_url"]) for v in leaders.values()),
            omitted_names=sum(
                n in rendered and n not in selected and n not in leaders
                for n in reference["people"]
            ),
            draft_rejections=int(
                bool(drafts and "missing_or_unsupported_overview" in drafts[0]["rejected"])
            ),
            cache_misses=sum(c["status"] == "budget_exhausted" for c in a["search"]["calls"]),
            credits=p["usage"]["tavily_reserved"],
        ),
        failed_visits=[
            (urlsplit(v["url"]).path, v["outcome"]) for v in visits if v["outcome"] != "ok"
        ],
    )


def main():
    results = {}
    baseline = {
        d: leader_sources(json.loads((ROOT / "A" / (d + ".json")).read_text(encoding="utf8")))
        for d in REFERENCE
    }
    for arm in "ABCDE":
        records = [
            assess(json.loads((ROOT / arm / (d + ".json")).read_text(encoding="utf8")), baseline[d])
            for d in REFERENCE
        ]
        result = {"domains": records}
        for key in ("summary", "metrics"):
            result[key] = {k: sum(r[key][k] for r in records) for k in records[0][key]}
        results[arm] = result
        print(arm, result["metrics"], result["summary"])
    (ROOT / "attribution.json").write_text(json.dumps(results, indent=2), encoding="utf8")


if __name__ == "__main__":
    main()
