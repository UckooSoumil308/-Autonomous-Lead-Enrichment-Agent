# Phase 6 | Extraction quality and evaluation

## End-to-end results

The baseline is the preserved Phase 5 verified run. The final batch used live Chromium and Groq on the three assignment sites. Both used seven cached Tavily results with optional corroboration. Phase 6 spent **zero new Tavily credits**. The local ledger remained at seven reservations. Estimated model cost was $0 under the configured free accounts.

| Measure | Phase 5 | Phase 6 |
| --- | ---: | ---: |
| Completed domains | 3/3 | 3/3 |
| Audience includes user group and product context | 0/3 | 3/3 |
| Verified founders matching the seven labels | 5/7 | 6/7 |
| Verified name precision on these labels | 5/5 | 6/6 |
| Verified name recall on these labels | 71.4% | 85.7% |
| Names covered including external candidates | 7/7 | 7/7 |
| Supported joint executive and founder roles retained | 0/4 | 4/4 |
| Direct / probable LinkedIn profiles | 3 / 4 | 3 / 4 |
| Model calls including repairs | 4 | 5 |
| Input / completion tokens | 6,245 / 577 | 6,776 / 783 |
| Total tokens | 6,822 | 7,559 |
| Wall time | 14.245 s | 13.504 s |

Token use increased 10.8%. The final batch needed two targeted overview repairs. A single faster wall time cannot establish a speedup. An earlier Phase 6 run took 17.198 s and was partial on Supabase because the LLM returned a leadership claim before independent validation. A matching byline claim is now deferred to corroboration. Unrelated invalid claims still generate warnings.

The seven names and four titles are a small manually reviewed regression set derived from these sites. They do not represent a complete or independent census. The audience check in tools/evaluate.py tests the user class plus a product keyword. It cannot grade fluency. No unexpected founder names were published. All 26 first-party evidence groups and 11 search mappings resolved, and supporting quotations matched their passages. This does not establish a general hallucination rate. For example, Vapi's source invites users to build agents. The output makes Vapi the grammatical subject, which can imply more automation than the source establishes.

## Findings by company

| Domain | New audience | Leadership evidence | Score change |
| --- | --- | --- | --- |
| Postman | developers working on API development | E22 explicitly calls Abhinav Asthana CEO and co-founder. Two other founders retain their documented role. | 0.955 → 0.955 |
| Supabase | developers building production-grade applications with a Postgres database | E21 names Paul Copplestone as CEO and Co-Founder. Ant Wilson remains an externally corroborated candidate. | 0.555 → 0.855 |
| Vapi | developers creating conversational voice AI | F1 and F2 preserve Jordan Dearsley as Founder & CEO and Nikhil Gupta as Founder & CTO. | 0.855 → 0.875 |

IDs refer to the final saved audit. Titles describe the source at publication. The [Supabase announcement](https://supabase.com/blog/supabase-series-f) and [Vapi conference](https://vapi.ai/vapicon-2026) are dated sources. Current employment is not independently established.

The system awards up to 18 of 20 audience points for a task added by Python from homepage evidence. Directly stated audiences can earn all 20. Supabase gained 25 points for a verified leader and five for corroboration. That score does not penalize missing people when the true team size is unknown. Probable links and external candidates earn no points. Treat scores as coverage heuristics, never as calibrated probabilities.

## Provider experiment

A SHA-256 comparison confirmed identical user evidence across all replay runs. Only the original E passages were sent. Later F passages, search results and crawler timing were excluded. The baseline Groq replay preceded edits. These experiments compare the complete prompt and validation pipeline, so improvements cannot be attributed solely to prompting.

| Replay | Specific audiences | Accepted summaries | Complete jobs | Calls | Total tokens | Provider time |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Original Groq | 0/3 | 3/3 | 3/3 | 4 | 6,774 | 2.118 s |
| Intermediate Groq | 3/3 | 3/3 | 2/3 | 3 | 6,299 | 1.997 s |
| Intermediate Cloudflare | 2/3 | 1/3 | 1/3 | 5 | 6,071 | 13.188 s |
| Final Groq | 3/3 | 3/3 | 3/3 | 5 | 7,403 | 2.904 s |
| Final Cloudflare | 3/3 | 3/3 | 2/3 | 4 | 5,584 | 11.511 s |

Both final providers agreed on audience descriptions. Cloudflare's Supabase overview required the new metadata fallback after its repair failed. Cloudflare's Postman extraction remained partial because three model leadership claims failed validation. The three separately verified organization founders survived. Keep Groq primary. The experiment has too few runs for a reliability estimate.

## Implementation and boundaries

- The model selects a cited user group. Python can add a bounded task from a homepage description and retains both quotes. Unsupported specificity is withheld.
- Explicit joint titles require a name, role and employer. The system checks for conflicts before upgrading a bare founder from first-party passages.
- The sitemap may direct one visit to a branded Series announcement within the existing five-page budget. A byline needs a visible author card, matching person metadata, same-company publisher and two qualifying external sources. A general blog crawl stays disabled. Sites with other markup or path formats may be missed.
- When one repair fails, a narrow description or title fallback is run through the same two-sentence and quotation validators. It incurs no additional provider call.
- The live job still enforces deadlines and provider limits. The offline suite exercises timeouts, rate limits, missing evidence, identity collisions, copied sources, prompt injection and partial failures. **261 tests passed**, including 27 new cases. Ruff and strict mypy for src passed.

## Reproduction

Use the project root and the Python environment in README.md. The archived baseline and live results are local artifacts under outputs/phase-6. The replay tool sends website passages to the selected provider, so use trusted public diagnostics only. Each invocation processes at most three records. It omits search and navigation.

```powershell
$py = ".\.venv\Scripts\python.exe"
& $py -m pytest -q
& $py tools/evaluate.py outputs/phase-6/baseline-output.json outputs/phase-6/verified/output.json
& $py tools/replay.py outputs/phase-6/baseline-diagnostics.json outputs/phase-6/repeat-groq.json --live groq
& $py tools/replay.py outputs/phase-6/baseline-diagnostics.json outputs/phase-6/repeat-cloudflare.json --live cloudflare
& $py -m lead_enrichment --input domains.json --search-budget 0 --corroborate --output-dir outputs/phase-6/repeat
```

The last command still crawls websites and calls the LLM. Missing or expired cached searches can reduce coverage. The offline tests require no account or Tavily credits.
