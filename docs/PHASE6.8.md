# Phase 6.8 · Field-level verification

## What improved

Two live runs matched seven of seven reference founders across the assessment domains, up from six verified and one candidate in the saved Phase 6.7 eight-site run. Both runs retained the same eight email addresses, three first-party LinkedIn links and four probable profiles. No unexpected names appeared against the local reference set. This small set cannot establish accuracy on new companies.

| Domain | Before | Final | Finding |
| --- | ---: | ---: | --- |
| Postman | 0.905 | 0.905 | Three verified founders and three first-party LinkedIn links |
| Supabase | 0.855 | 0.855 | Ant Wilson moved from external candidate to verified founder alongside Paul Copplestone |
| Vapi | 0.875 | 0.875 | Two verified founders with executive titles and probable profiles |
| Grafana | 0.825 | 0.8583 | Raj Dutt's profile verified on his [Grafana author page](https://grafana.com/author/raj/) |
| Vercel | 0.675 | 0.655 | Ambiguous profiles remain unresolved. The audience correction discount also appeared in the final Phase 6.7 recheck |
| Notion | 0.405 | 0.405 | Two external founders, no verified leadership or public email in visited pages |
| Stripe | 0.805 | 0.805 | Patrick Collison's competing profiles remain unresolved |
| Linear | 0.775 | 0.775 | Additional author page supplied no accepted link |

Supabase's [September 2024 developer update](https://supabase.com/changelog/29828-developer-update-september-2024) identifies both founders. The agent cross-checked both names against independent sources. The founding relationship alone does not establish a current title. The score already awarded the full leadership weight when one founder was verified. Count verified names and inspect field evidence alongside the score.

## Decision policy

1. Collect and validate first-party metadata, team text, announcements and links. Keep omitted leadership passages in memory for local lookup without enlarging the model prompt.
2. When search is enabled and a repeated sitemap About page would consume the final slot after an About page and an announcement, reserve it for unresolved leadership. Search snippets can direct the browser to a page. Only rendered evidence can promote a founder to verified status.
3. Build field records in `basis.py`. The planner in `investigation.py` checks individual gaps. Abbreviated or missing founder profiles and missing contacts can trigger a targeted site check while budget remains. Competing external profiles need an independent publisher explicitly linking a single profile to the person and company. That can earn probable status only.
4. Re-evaluate after each action. Avoid repeated queries and retain the five-page ceiling, provider gates, deadline and monthly search guard. The original discovery sequence remains in `founders.py`. The planner adds follow-ups to it.
5. In auto mode a failed Groq overview repair can request one alternate Cloudflare overview if available and time permits. Validate both sentences before updating only the overview. A successful provider response never overrides stronger existing identity evidence.

The diagnostics expose operational health, data completeness, per-field evidence and action outcomes. High, medium and low are policy labels. No probability calibration is claimed. Failure categories distinguish quota, rate limits, authorization, transport, validation, timeout and upstream errors. Search and model status codes remain available for debugging.

## Verification and limits

The final eight-site batch took 61.21 seconds with seven complete and one partial result. Vercel retained rejected leadership warnings. The assessment-only repeat took 26.716 seconds with eight search cache hits. Both used live browsers, Cloudflare fallback and zero fresh search credits. Earlier development runs used six fresh Tavily credits in total. The earlier Phase 6.7 eight-site batch took 52.89 seconds under different provider conditions. No speed improvement has been established.

A fixed-evidence trial across six domains produced validated overview and audience fields on six Cloudflare runs. Groq completed two and rate-limited the remaining four even on spaced retries. There is insufficient paired evidence to rank model quality. The fallback policy therefore stays narrow. The selective repair branch was tested offline. Missing provider usage keeps token totals unknown.

From the repository root, run the following commands in PowerShell. Use a fresh output directory for each measurement.

```powershell
$py = '.\.venv\Scripts\python.exe'
& $py -m lead_enrichment --input domains.json --output-dir outputs/assessment-check
& $py tools/evaluate.py outputs/assessment-check/output.json
& $py -m lead_enrichment postman.com supabase.com vapi.ai grafana.com vercel.com notion.com stripe.com linear.app --output-dir outputs/eight-check
```

Fresh searches can consume credits. Use `--search-budget 0` to allow only cached searches. Inspect the diagnostics before drawing conclusions from a cache miss.
