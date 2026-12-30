# Phase 5 | Founder discovery and responsible Tavily use

## Standing budget

**The account has 1,000 Tavily credits per month. Keep spending at $0.** Use cached data for development and demos. Keep paid overages disabled on the account. The project reserves up to 900 basic searches per UTC calendar month to leave 100 credits for other use. Keep the same working directory and preserve the ignored `.tavily-cache/search.sqlite3` ledger. Other projects, users and copies can spend the same account balance.

With `TAVILY_API_KEY` and `TAVILY_FREE_CONFIRMED=true` in the local .env, use this command for repeat checks from the project root.

```powershell
$py = ".\.venv\Scripts\python.exe"
& $py -m lead_enrichment --input domains.json --search-budget 0 --corroborate --output-dir outputs/replay
```

The command permits only cached Tavily results. The site crawl, any official page recheck and the configured LLM remain live. An empty or expired cache can lead to fewer matches. For entirely offline tests, use `& $py -m pytest -q`. No Tavily CLI is needed.

- For normal enrichment, omit `--corroborate` to skip founders with complete first-party coverage. Use `--no-search` to disable the whole discovery step.
- Fresh searches default to six per invocation. Lower this with `--search-budget 1` through `5`. Each domain can attempt at most three queries including cache hits. Optional corroboration shares the batch budget and can leave fewer searches for missing links.
- Successful searches, including empty result sets, are reused for seven days. Only basic search is requested. Automatic parameter selection, generated answers and raw page content are disabled.
- Before the first fresh search the agent checks account usage. It respects the lower of 900 and the reported plan limit. Failed checks, reported pay-as-you-go use and quota errors stop fresh searches. Account counters can lag. A local reservation commits before the search is sent, even if it times out. The ledger limits this installation and cannot enforce account-wide billing.
- `usage.tavily_reserved` counts local reservations for that run. `usage.tavily_credits` uses response receipts and stays null if a charge is unknown. The diagnostics summary counts cache hits. The standalone keyless setup probe is separate from the keyed enrichment workflow.

## Measured use

| Phase 5 activity | New credits | Cache hits |
| --- | ---: | ---: |
| Initial discovery and profile checks | 4 | 0 |
| First three-domain batch with a three-credit cap | 3 | 4 |
| Final verified batch with a zero-credit cap | 0 | 7 |
| **Total new Phase 5 credits** | **7** | |

Seven one-credit receipts agree with the December 2026 local ledger. Tavily's account usage counter still displayed zero during the checks. The exact account balance is therefore unknown. The total excludes earlier setup and other account activity.

## Results

The verified artifacts are in `outputs/phase-5-verified/`. The first development batch in `outputs/phase-5/` predates two fixes for a slow official page and a profile with a Markdown Experience heading. The final run repeated the crawl and Groq extraction with cached searches.

| Domain | First-party founders | External founder candidates | First-party LinkedIn links | Probable links | Score |
| --- | ---: | ---: | ---: | ---: | ---: |
| postman.com | 3 | 0 | 3 | 0 | 0.955 |
| supabase.com | 0 | 2 | 0 | 2 | 0.555 |
| vapi.ai | 2 | 0 | 0 | 2 | 0.855 |

All three jobs completed in 14.245 seconds. Four Groq calls reported 6,245 input tokens and 577 completion tokens. No fallback was required. The profiles contain eight company-domain addresses, including purpose-specific mailboxes. A complete job can still have missing fields.

- Postman supplied direct founder and profile evidence. Optional corroboration matched all three people.
- Supabase had two external candidates, Ant Wilson and Paul Copplestone. Neither was confirmed by the pages visited. Each retains two source IDs.
- A search result led to [Vapi's conference page](https://vapi.ai/vapicon-2026). The rendered page named Jordan Dearsley and Nikhil Gupta as founders. The indexed Jordan profile used an abbreviated surname. A matching full-name URL slug and explicit founder affiliation support a probable match only.

## Evidence rules

Python checks indexed titles and snippets for an explicit founder relationship with the company. Search results never supply a verified link by themselves. When founders are missing, at most one overlooked official page is rendered within the page limit. The search step has up to 18 seconds within the remaining domain deadline. Discovery failure preserves accepted fields.

External names require two agreeing registered publisher domains. The filter excludes the company itself, listed wire services, social sites and marked press releases. Identical titles longer than 30 characters or an overlap of at least 80% of the smaller snippet's distinct words count as potential duplication. These rules reduce syndication risk but cannot prove independence. Name patterns can miss unusual spellings or formats.

Personal LinkedIn matches require a unique qualifying indexed profile, identity evidence and an explicit founder affiliation. The agent never visits LinkedIn. Ambiguous links remain in diagnostics. Candidate names and probable URLs receive no confidence points. Independent corroboration adds up to five points proportionally for first-party leaders.

Follow `field_evidence` to the first-party sources, including F1 and F2 for the Vapi recheck. Follow `search.matches` to `search.evidence` within the same domain for external references. The search step makes no extra LLM calls.

## Verification

All 234 offline tests passed with no errors or skips. Ruff lint and format checks, mypy and offline lockfile verification passed. The saved profiles and audit records passed schema validation. All 25 first-party field references and 11 external match groups resolved, including the stored quotations and profile links. The tests cover copied sources, ambiguous identities, quota responses, cache reuse and budget exhaustion.
