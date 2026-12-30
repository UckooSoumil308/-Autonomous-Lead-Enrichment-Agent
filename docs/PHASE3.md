# Phase 3 validation

The crawler now selects public pages based on missing information and combines the evidence in a single extraction request. These are three individual live runs using the named providers. Automatic provider failover, batch processing and external search were outside this phase.

| Domain | Provider | Rendered pages | Selected / collected passages | Input / completion tokens | Public emails | Founders with profiles | Score |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| postman.com | Groq | 4 | 28 / 70 | 2,026 / 149 | 2 | 3 | 0.95 |
| supabase.com | Groq | 4 | 28 / 62 | 1,856 / 108 | 5 | 0 | 0.60 |
| vapi.ai | Cloudflare | 3 | 28 / 33 | 1,764 / 104 | 1 | 0 | 0.60 |

The token counts cover the final calls only. Each result reports an estimated zero-dollar charge under the confirmed free accounts. The coverage score reflects available evidence. It does not estimate the probability that the company record is correct.

## What changed

Postman's Phase 2 homepage run yielded a 0.45 score. Phase 3 found three explicit founders in organization metadata, two addresses on the contact page and personal LinkedIn links beside all three biographies on the press page. The score rose to 0.95. The additional first-party sources do not earn the independent corroboration bonus.

Supabase's contact page provided five specialized addresses. The company page lists investors. None were recorded as leaders. The sitemap returned no usable entries under the bounded parser. Vapi's documentation site supplied a support address. Its sitemap was readable. Neither company's visited pages established founder identities.

For Postman and Supabase, the extractor corrected the audience citation by locating the exact returned phrase elsewhere in the submitted evidence. Each correction appears in the diagnostics. Automated citation checks cannot independently establish the meaning of a summary.

## Verification

All 99 tests passed, including 32 discovery cases. Ruff, formatting, strict mypy and the offline dependency lock check passed. The tests cover nested links, sitemap fallback, malformed metadata, investor exclusion, cyclic pagination, field budgets, a blank-render retry, deadline preservation and exact contact and profile attribution.

The exported files passed schema readback. Every accepted claim had a source reference. Contact and profile URLs were checked against their source pages. The output files were checked for configured secrets.

## Reproduction

Run from the project root in PowerShell after following the setup instructions in README.md.

```powershell
$py = ".\.venv\Scripts\python.exe"
& $py -m lead_enrichment postman.com --output-dir outputs/phase3/postman.com-groq
& $py -m lead_enrichment supabase.com --output-dir outputs/phase3/supabase.com-groq
& $py -m lead_enrichment vapi.ai --provider cloudflare --output-dir outputs/phase3/vapi.ai-cloudflare
```

Each folder contains output.json and diagnostics.json. Reruns replace that folder's paired results. Website content, quotas and model responses can change.
