# Phase 6.7 · Cross-domain recovery

The eight-domain batch finished in 52.89 seconds with seven complete profiles and one partial profile. Every overview sentence and audience had a reference to an existing passage. This checks provenance. A human still needs to judge whether the wording accurately reflects the passage.

| Domain | Saved baseline | Eight-domain run | Status | Site leaders | External founder candidates |
|---|---:|---:|---|---:|---:|
| postman.com | 0.905 | 0.905 | complete | 3 | 0 |
| supabase.com | 0.855 | 0.855 | complete | 1 | 1 |
| vapi.ai | 0.875 | 0.875 | complete | 2 | 0 |
| grafana.com | 0.350 | 0.825 | complete | 3 | 0 |
| vercel.com | 0.450 | 0.675 | partial | 1 | 0 |
| notion.com | 0.000 | 0.405 | complete | 0 | 2 |
| stripe.com | 0.805 | 0.805 | complete | 2 | 0 |
| linear.app | 0.775 | 0.775 | complete | 8 | 0 |

The baseline combines saved runs from different times. A fresh pre-change probe reproduced all three missing overviews. Grafana already found three leaders and scored 0.600 in that probe. Only the subsequent overview improvement to 0.825 should be attributed to recovery in this comparison.

A follow-up run after refining audience selection took 26.99 seconds. Vercel changed from “humans and AI agents” to “developers” based on its own description. The score fell to 0.655 because corrected audience evidence earns less credit. The agent kept Guillermo Rauch as founder and CEO using two official passages, rejected two additional claims and left ambiguous LinkedIn results unresolved. Vercel remained partial. Grafana and Notion retained their scores. Neither Vercel nor Notion yielded a company email. Notion has two externally corroborated founders and no verified site leaders. Complete describes processing status and can include missing optional data.

## Decisions and limits

- For equally ranked leadership paths in the same category, the agent may ask Groq once to choose among up to five IDs. An unavailable or busy primary, an unknown ID or a three-second timeout leaves the original order intact. Navigation time is part of crawl time. The optional call contributes to usage. Offline tests exercise this branch.
- Python checks each replacement with the same citation, negation, repetition and sentence checks. If a long first sentence consumes the entire feature, both sentences may be split from one description. The two citations can point to the same passage.
- If the overview passes and the audience is missing, a single targeted repair may select a verbatim group from up to four homepage passages. The group must appear in a user relationship. Unsupported claims stay missing.
- A company-prefixed executive attribution can supplement a verified founder. Matching CEO and Chief Executive Officer still requires a matching person and company. Multiple profiles remain ambiguous.
- Scores measure weighted evidence coverage. They are not calibrated probabilities. These rules target English descriptions and can miss unusual phrasing.

## Reproduce locally

From the repository root in PowerShell, use a fresh output directory to preserve existing runs.

```powershell
& .\.venv\Scripts\python.exe -m lead_enrichment postman.com supabase.com vapi.ai grafana.com vercel.com notion.com stripe.com linear.app --output-dir outputs/phase-6.7/repeat
```

The three assessment sites separately finished in 16.46 seconds on Groq. In the eight-site run Cloudflare handled seven sites after provider fallback. The combined run and the follow-up used cached search results and reported zero new Tavily credits. The initial pre-change probe consumed six. A fresh checkout can spend credits and produce different results. Inspect output.json and diagnostics.json together. The mixed batch exits with code 1.

Offline verification covered 308 tests, Ruff and mypy.
