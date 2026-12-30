# Phase 4 — Batch enrichment and provider resilience

30 December 2026 · Autonomous Lead Enrichment Agent

## Verified run

From the project root, after the [README setup](../README.md), run the following command. Use a different output directory to preserve earlier results.

```powershell
$py = ".\.venv\Scripts\python.exe"
& $py -m lead_enrichment --input domains.json --output-dir outputs/phase-4
```

The three domains finished in **15.363 seconds** from batch start through browser shutdown. The process returned 0. Results are in input order in `outputs/phase-4/output.json`. The corresponding `diagnostics.json` contains timing, sources, decisions and usage.

| Domain | Pages | Site time | Provider | Calls | Input / completion tokens | Emails | Founders with profiles | Score |
|---|---:|---:|---|---:|---:|---:|---:|---:|
| postman.com | 4 | 10.610 s | Groq | 1 | 2,147 / 148 | 2 | 3 | 0.905 |
| supabase.com | 5 | 14.579 s | Groq | 1 | 1,679 / 98 | 5 | 0 | 0.555 |
| vapi.ai | 3 | 10.051 s | Groq | 2 | 2,419 / 283 | 1 | 0 | 0.555 |

The job times overlap. The batch used 6,245 input and 529 completion tokens, totaling 6,774 including Vapi's second-sentence repair. All 23 field-reference groups resolved. Profile and audit schemas, stored quotation matches, profile attribution, email sets, input order and absence of configured credentials in the selected files were checked. None of these checks proves full semantic accuracy.

The final batch needed no fallback. In a separate controlled test, an HTTPX mock intercepted only the Groq request and returned HTTP 429 with a 60-second Retry-After. The scheduler reused saved Vapi evidence for a real Cloudflare request. Cloudflare returned HTTP 200 and a complete profile, using 1,583 input and 97 completion tokens. See `fallback-check.json`. The primary failure was simulated. No quota exhaustion was induced.

Estimated cost was $0 under operator-confirmed free settings. No provider billing ledger was inspected. The two earlier live development batches used 7,336 and 7,480 tokens. Across all three batches and the separate fallback check, reported live usage was 23,270 tokens.

## Design decisions

- **Batch contract.** The CLI accepts one or more positional domains or a JSON array. Syntax validation precedes network activity. The Python API is `lead_enrichment.batch.run_batch`. Normalized duplicates are evaluated once. The single positional domain command retains its object output.
- **Isolation.** One Chromium process, a separate browser context for each site and one shared model HTTP client. A semaphore bounds concurrency at three. A site's 60-second active deadline includes waiting for the model, excludes waiting for a worker and retains observed first-party evidence when available. A content failure becomes a failed or partial record. Cancellation of the whole run still propagates.
- **Rate limits.** Providers have independent locks and cooldowns. The scheduler rechecks availability after acquiring a lock. It honors numeric and HTTP-date Retry-After on 429 and 503. A 429 without a delay starts a 30-second pause. Other transient failures use a short randomized delay. The scheduler prefers a ready backup and waits up to three seconds for a same-provider retry. A longer pause skips that provider for affected jobs.
- **Bounded work.** Up to two initial requests and one field-specific repair per job. Initial attempts have 12-second timeouts and repairs have eight seconds, subject to remaining job time. Authentication, access and missing-endpoint errors disable the provider for this batch. Malformed or truncated responses may switch provider. Refusals do not trigger a switch. A valid but incomplete extraction keeps its accepted fields.
- **Accounting.** A skipped provider is recorded in notes. The call trace identifies the actual model and response status. Totals remain unknown if an attempt omitted usage. Outputs are written via temporary files and replaced individually. The two files do not form a single transaction.

## What changed during verification

The first batch cited an enterprise segment as Vapi's audience. A prompt-only experiment then produced partial results on all three sites, so that change was reverted. Python now prioritizes a unique user class from a direct product description or registered-user statement when a model cites only secondary recruiting or market-segment copy. That decision carries the same provisional discount as a corrected audience citation. In the selected batch the direct Vapi description supported developers. Postman and Supabase each needed an audience citation correction.

## Regression checks

All 187 tests passed in 17.07 seconds, including the 153 pre-existing cases and 34 Phase 4 cases. Ruff lint and format checks passed on 23 files. Strict mypy passed on 16 application files. No new dependencies were added.

The tests cover ordered results and deduplication, concurrency limits, isolated cookies, a failed page alongside successful jobs, unknown job exceptions, domain timeouts, repair timeouts, provider pinning, credential gates, shared rate limits, HTTP date handling, bounded retry, refusal handling, invalid JSON, malformed model contracts, token accounting and evidence prioritization.

```powershell
$tag = [guid]::NewGuid()
& $py -m pytest -q --basetemp=".cache\tmp-$tag" -o "cache_dir=.cache\cache-$tag"
& $py -m ruff check src tests --no-cache
& $py -m ruff format --check src tests --no-cache
& $py -m mypy src --cache-dir=.cache/mypy4
```

## Limits

A completed record may still lack founders. Supabase and Vapi have no confirmed leadership on the selected pages. Automatic external discovery and candidate classification remain Phase 5 work. This release has no crash checkpointing, persistent queue or cross-process rate coordination. Its timing is one observed run, not a guaranteed service level.
