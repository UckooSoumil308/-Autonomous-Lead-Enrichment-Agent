# Lead enrichment agent

**The LLM interprets information, while Python controls execution, verification, resource consumption and final acceptance.**

Enrich a list of public company domains from the terminal. The crawler ranks first-party links and selects evidence from up to five pages. Playwright renders the page, Python selects text and contact links, and a configured free model drafts the overview, audience and leadership claims. The exporter checks citations and writes an audit file beside the result.

See [Phase 6 evaluation](docs/PHASE6.md) for measured extraction quality, provider differences and a reproducible comparison.

## Enter domains interactively

After setup, run `python -m lead_enrichment` in a terminal with the virtual environment active. In PowerShell you can also run `.\.venv\Scripts\python.exe -m lead_enrichment` without activation.

At the prompt enter `stripe.com` for one company or `stripe.com, linear.app` for a batch. Press Enter to run or type `q` to quit. Use bare domains without https:// or paths. The terminal prints the output path when finished. The same adaptive search settings apply. Explicit domain arguments or `--input` skip the prompt.

## Run the assessment batch

After setup, run the included [domains.json](domains.json) from the project root. Both commands below select the same three targets. Use either one.

```powershell
$py = ".\.venv\Scripts\python.exe"
& $py -m lead_enrichment --input domains.json
& $py -m lead_enrichment postman.com supabase.com vapi.ai
```

The input file must contain a nonempty UTF-8 JSON array of bare domain strings. Syntax and domain format are checked before browsing. Invalid input exits with code 2. Duplicates including case and leading www variants share one job. Results follow first occurrence order even when later domains finish first.

- `outputs/batch/output.json` is an array with one profile per unique domain. File input always produces an array, even for a single entry.
- `outputs/batch/diagnostics.json` contains a summary and a results array in the same order. Each entry has its own evidence IDs, call trace, timings and warnings. The summary clock includes browser startup and shutdown and excludes file export.
- `--output-dir PATH` changes the destination. Rerunning replaces both files. The CLI returns 0 when all profiles complete, 1 for mixed or partial results and 2 if every job fails or the arguments are invalid.
- `--concurrency 1`, `2` or `3` controls active sites. The default is three. One Chromium process creates a separate context per site. Each has a 60-second active deadline including model queue time, after admission. The batch keeps successful results when another site fails.

### Sample results and timing

[View the generated output.json](examples/output.json) from the three-domain run with `--corroborate`. Confidence scores are JSON numbers on a 0.0–1.0 scale. Postman scored 0.955, Supabase 0.855 and Vapi 0.875. Postman scored 0.905 in both default runs because its first-party profiles were already complete and the default skipped the optional five points for independent corroboration.

| Search configuration | Batch time | Cache hits | Fresh Tavily credits | Domain results |
| --- | ---: | ---: | ---: | --- |
| Default, cold search cache | 25.633 s | 0 | 6 | 2 complete, 1 partial |
| Default, warm search cache | 15.938 s | 6 | 0 | 3 complete |
| Optional corroboration, warm search cache (sample) | 13.504 s | 7 | 0 | 3 complete |

These are individual observations on one machine. Each used live Chromium and five Groq calls. The cold benchmark bypassed Tavily result reads while retaining the same monthly ledger, account check and six-credit cap. A new checkout starts without cached results. Times exclude dependency installation and file export. Network delays and model responses vary.

On the cold run, Postman retained three independently validated first-party founders. Three model leadership claims failed validation, so the job reported `partial` and the batch returned exit code 1. The other sites finished. All three runs returned the same eight [public email addresses and source links](docs/EMAIL-AUDIT.md).

### Adaptive Tavily discovery

**Search is automatic when Tavily is enabled.** The current default has no fixed per-domain or per-batch search count and uses the available free allowance. The timing table above records the previous Phase 6 configuration. See [Phase 6.5 validation](docs/PHASE6.5.md) for the adaptive runs.

- Run `python -m lead_enrichment stripe.com` or `python -m lead_enrichment --input domains.json`. Omitting `--search-budget` is equivalent to `--search-budget auto`.
- The agent skips complete founder profiles. When founder identities are missing it looks for company evidence, then seeks independent corroboration if needed. For unresolved profiles it can switch from founder wording to a verified executive role and a domain-specific query. A qualifying match, competing identities, repeated evidence, errors or the remaining 60-second job deadline stop additional attempts for that task. Ambiguous URLs are retained in diagnostics. Add `--corroborate` to check already covered founders.
- Successful basic searches are cached for seven days. For reproducible testing, `--search-budget 0` reuses only existing searches, a positive integer optionally caps fresh searches, and `--no-search` skips external discovery completely. Browser and model calls are separate.
- **Keep paid overages disabled.** Run from the same project root to retain the ignored `.tavily-cache/search.sqlite3` reservation ledger. Before fresh searches the agent checks account usage and the confirmed free allowance of up to 1,000 monthly credits. It stops on exhausted quota, unavailable usage, detected pay-as-you-go usage or an unrecognized higher plan. The local UTC monthly ledger cannot account for concurrent use in other applications or delayed provider counters. Each new basic search reserves one credit before dispatch. Timeouts can leave conservative reservations.

- Inspect `usage.tavily_credits` and `usage.tavily_reserved` in output.json. Unknown charges are null. In diagnostics.json, follow `search.matches` to `search.evidence` for each domain. Only first-party verification fills `key_leadership` and `linkedin_url`. External results appear separately in `founder_candidates` and `linkedin_candidate`.

### Provider selection

The default `--provider auto` uses Groq first and Cloudflare when Groq is unavailable, rate limited, temporarily failing or returns a malformed or truncated response. Explicit `--provider groq` and `--provider cloudflare` pin all requests to that provider. Only accounts with credentials and an explicit free-tier flag can be called. No ready account still permits collection of public contacts and scoped founder metadata.

One extraction at a time runs per provider, including its optional repair. The scheduler observes shared cooldowns, honors Retry-After on 429 and 503, and avoids repeating authorization failures. It allows at most two extraction attempts per domain and one targeted summary repair. A transient error can retry on the same provider if no backup is ready and the delay is at most three seconds. Model refusals and ordinary bad requests stop that job's model work. A failed repair keeps other accepted fields.

The profile usage identifies the final selected provider. If no call ran, the provider is the configured first choice and costs and counts are unknown. The call trace distinguishes attempts from skips and records per-call token counts. A missing count on any call makes the corresponding total null. See [Phase 4 verification](docs/PHASE4.md) for the measured batch and failover test.

## Enrich a company

Run these commands from the project root after configuring a free account. The setup and credential instructions follow below.

```powershell
$py = ".\.venv\Scripts\python.exe"
& $py -m lead_enrichment postman.com
Get-Content .\outputs\postman.com\output.json
```

To pin a run to Cloudflare, use the following command.

```powershell
& $py -m lead_enrichment postman.com --provider cloudflare --output-dir outputs\postman-cloudflare
```

Pass a bare domain. The local CLI is for public company sites. Each run replaces output.json and diagnostics.json in the selected directory. For one positional domain the default is `outputs/<domain>/`, with a single JSON object in each file. Keep separate directories when comparing runs.

- **output.json** contains a two-sentence overview when supported, the audience, public company-domain emails, leadership, confidence score, run status and model usage.
- **diagnostics.json** maps each accepted claim to its source passage, observed email or personal profile link. It includes score components, missing evidence, corrections and warnings. Inspect it before relying on a result.
- **Exit codes** are 0 for a completed site run, 1 for a partial result and 2 for failure or invalid arguments. A completed run can have empty contact and leadership lists. No match on the visited pages does not establish absence elsewhere.

### Scope and interpretation

Each job uses a bounded first-party crawl and shares the selected evidence across provider attempts. If the overview fails local checks, one targeted repair can request just the rejected sentence or sentences. Add `--max-pages 1` for a homepage-only comparison. Optional founder discovery runs after first-party extraction. See the [Phase 5 results and credit log](docs/PHASE5.md).

1. Render the homepage with Playwright. Capture first-party links and parse organization JSON-LD before removing repeated menus, script content and investor sections. Resolve explicit founder relationships locally and ignore unrelated people.
2. Reassess missing product, audience, contact, leadership and profile signals after each page. Rank candidate pages by purpose and depth. Prefer direct contact pages to sales forms. Check /sitemap.xml when useful links are scarce. An index can supply at most two same-origin XML files, one level deep. Reject malformed XML and responses over 512,000 bytes each.
3. Stop after five page targets including the homepage, two link levels, 32 seconds of crawl time, sufficient signals or exhaustion of useful links. Sitemap requests and a single blank-render retry per affected page do not count as new page targets. The stop signal is a retrieval heuristic, independent of the final score.
4. Deduplicate passages across pages and reserve space by evidence type. Cap the selection at 28 passages and 2,800 estimated evidence tokens, leaving space for instructions and the schema. This is a text-size heuristic. The usage field contains actual provider-reported counts when available.
5. Follow diagnostics.json from field_evidence to source.passages and source.sources. Contact addresses and personal LinkedIn links also act as source keys. The visits list shows requested URLs, reasons, depth, gaps and outcomes. The model never selects an arbitrary URL. A branded Series announcement found in the sitemap can supply an author byline. Accepting it requires matching publisher and author metadata plus independent founder corroboration.

See [Phase 3.5 evaluation](docs/PHASE3.5.md) for the before/after cases, timing and live findings. [Phase 3 results](docs/PHASE3.md) describe the previous version.

The browser blocks common heavy assets, nonpublic hosts and off-site navigation where intercepted. Run locally against trusted target domains. This is not a network isolation boundary.

Only a bounded selection of text goes to the configured model. Python resolves exact emails and profile URLs. The overview goes through sentence, citation, number, negation and vocabulary checks. See supporting_quotes for the exact text retained by Python. Separately supported clauses can use two passages. Conflicting executive titles and ambiguous profile links are withheld. These checks cannot establish full semantic accuracy. An audience citation with a valid but misplaced ID can be corrected only when the exact audience phrase appears in the evidence. For secondary pricing, enterprise or recruitment copy, Python can prioritize a unique user group stated directly in the homepage metadata or registered-user evidence. Both adjustments are recorded. For broad audiences, the validator can attach a task from the homepage description and retain both quotes. Such a composite audience earns at most 18 points. A failed overview repair can fall back to a supported pair of metadata sentences under the same citation checks. Unknown IDs fail validation.

The provisional score awards 25 points for an overview, 20 for audience, 15 for at least one public email, 25 for leadership and up to 10 for profile coverage. Up to five points reward independent corroboration, proportional to the share of verified leaders with two qualifying external sources. External-only names and probable links earn no points. Repeated first-party pages do not qualify. The coverage_points field records those weights. The score_points field applies a 10% discount to the overview component for paraphrases, 10% to audience for a corrected citation or prioritized direct evidence, and 20% to contacts backed only by visible text. Divide the adjusted sum by 100. The score is a heuristic and has no probability interpretation. Reported $0 estimates assume operator-confirmed free accounts. Unknown usage stays null.

Diagnostics include estimated email purposes, candidate profile links, visit outcomes, model_calls and timings_ms. Usage aggregates reported tokens across attempts. Missing token counts produce null totals. A failed content visit is reported as a warning even if another page supplied usable evidence. Missing optional sitemap links alone do not cause partial status.

## Run on this Windows machine

Open PowerShell in the project root. No activation or system Python change is required.

```powershell
Set-Location F:\lead-enrichment-agent
$py = ".\.venv\Scripts\python.exe"
& $py -m lead_enrichment.checks
& $py -m pytest -q
```

The first command using Python inspects the local configuration without network calls. A ready status means credentials and a free-plan confirmation are present. Only the live probe verifies access. An unavailable or skipped requested integration returns exit code 1, after reporting all requested checks.

## Fresh setup

Use Python 3.12 and uv. The lockfile includes the development tools. With uv installed, run the following from a new checkout in PowerShell.

```powershell
uv sync --locked --python 3.12
$py = ".\.venv\Scripts\python.exe"
& $py -m playwright install chromium --only-shell
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
```

For pip, run these commands from the project root in PowerShell. The [requirements.txt](requirements.txt) file includes the editable project and pinned runtime and development packages exported from uv.lock.

```powershell
py -3.12 -m venv .venv
$py = ".\.venv\Scripts\python.exe"
& $py -m pip install -r requirements.txt
& $py -m playwright install chromium --only-shell
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
```

The current workstation keeps uv, Python and Chromium under the ignored .tools directory. For a new checkout Playwright uses its normal browser location.

## Credentials and cost

Edit the local .env only. The probe reads that file from the project directory and ignores ambient API credentials. Never commit it or paste its contents into issue reports.

| Provider | Variables | Activation |
| --- | --- | --- |
| Groq, primary | GROQ_API_KEY | GROQ_FREE_CONFIRMED=true |
| Cloudflare Workers AI, optional fallback | CLOUDFLARE_ACCOUNT_ID and CLOUDFLARE_API_TOKEN | CLOUDFLARE_FREE_CONFIRMED=true |
| Tavily, optional founder search | TAVILY_API_KEY | TAVILY_FREE_CONFIRMED=true |

Confirm the free plan in each provider dashboard before enabling its flag. The flags express operator confirmation. They cannot enforce a billing tier. The program does not purchase credits, upgrade accounts or switch to paid services. Only the standalone keyless probe uses a separate client without authorization. A quota response stops that check.

## Live checks

Run only the checks you want. Each provider receives one short synthetic prompt. The site check opens only the three assignment homepages in separate Chromium contexts. The search check sends one public company query to Tavily and consumes a keyless request.

```powershell
& $py -m lead_enrichment.checks --sites
& $py -m lead_enrichment.checks --provider groq
& $py -m lead_enrichment.checks --provider cloudflare
& $py -m lead_enrichment.checks --search
```

Use `--provider both` to exercise each adapter independently. This is a compatibility test. The readiness probe checks providers individually. Automatic failover runs in the enrichment CLI. An invalid contract means a provider rejected the schema or a response failed the local shape or evidence checks. A quota result means the search was unavailable, so it cannot establish whether a profile exists.

## Quality checks

```powershell
& $py -m ruff check src tests
& $py -m ruff format --check src tests
& $py -m mypy src
& $py -m pytest -q
```

Tests need Chromium but use intercepted HTML and mock HTTP responses. No API keys are needed. See [Phase 1 validation](docs/PHASE1.md) for the live results and remaining limitations.
