# Phase 3.5 — Evidence validation and crawler hardening

30 December 2026 · Autonomous Lead Enrichment Agent

The final suite passed 153 tests in 10.80 seconds, including the 99 existing cases. Ruff lint and formatting passed. Strict mypy passed on 14 application files. No dependencies were added.

## Controlled comparison

The expected answers in `tests/test_evaluation.py` were set before changing application code. The same 36 cases ran against both versions. The additional 18 cases in `tests/test_hardening.py` cover new behaviour and are excluded from the comparison.

| Case group | Phase 3 | Phase 3.5 |
|---|---:|---:|
| Leadership attribution | 7/13 | 13/13 |
| Summary grounding | 5/8 | 8/8 |
| Audience and citation | 3/5 | 5/5 |
| Sentence boundaries | 2/3 | 3/3 |
| Ambiguous profiles | 1/1 | 1/1 |
| Following a pending team link | 0/1 | 1/1 |
| Blocked contact page | 0/1 | 1/1 |
| Malformed and truncated output | 2/2 | 2/2 |
| Browser contact recovery | 1/2 | 2/2 |
| **Total** | **21/36** | **36/36** |

In the 13 leadership cases the original validator accepted four correct and six incorrect claims. The revised validator accepted the four correct claims and rejected all nine negatives. Precision increased from 4/10 to 4/4 and recall stayed at 4/4. These small, curated regression cases informed development. They cannot establish 98% precision on unseen websites. Passing the two malformed-output tests means that the application rejects bad responses.

The browser tests measured the page reader after DOMContentLoaded. On the short contact fixture the initial run took 3,523 ms and the final run took 19 ms. On the long fixture the baseline returned in 40 ms without the email. The revised reader recovered the email inserted at 500 ms in 526 ms. These are single controlled runs. The three-run exploratory medians in PHASE1-3-AUDIT.md used a different experimental reader.

## Implementation

- **3.5A** — Labelled claims, negative examples, mocked model failures and local Playwright pages establish the baseline. The per-case comparison is saved in `outputs/phase-3.5/comparison.json`.
- **3.5B** — Python selects verbatim supporting text from submitted evidence. Check citation existence, names, numbers, vocabulary, polarity and sentence boundaries. Require an exact audience phrase. Additional support can come from an independently checked audience or a matching descriptive phrase. Two substantive clauses may cite two separate passages. All retained references remain visible in diagnostics.
- **3.5C** — Preserve common card boundaries. Check roles within sentences and require leadership context, explicit employer evidence or scoped organization metadata. Reject conflicting executive claims and preserve ambiguous profile links as candidates. Do not infer current titles from founding status.
- **3.5D** — Discovery distinguishes missing, possible, supported and verified leadership signals. A bare CEO mention cannot close the gap. A unique matching profile is required for each detected leader before closing the profile gap. These states guide retrieval. Final validation runs separately. The browser looks for page-specific signals and stable content within a bounded wait, with an early exit for visible company mail links on contact pages.
- **3.5E** — Unsupported claims earn no credit. Raw coverage and adjusted points are separate. Discount the overview component by 10% for paraphrase, audience by 10% for corrected citation and contacts by 20% for visible-text-only evidence. These are provisional engineering weights. A content-page access failure produces a warning. Email purpose estimates appear only in diagnostics.
- **3.5F** — Share host checks within a crawl for five seconds. Read at most two same-origin sitemap children and never recurse. Capture visit, crawl, provider, validation and total job times. Keep the five-target, depth-two and 32-second crawl limits. The 60-second end-to-end target is measured here and is not a hard job timeout.
- **3.5G** — Recheck all original and new tests, replay stored evidence and compare fresh domain runs. Preserve Phase 3 originals separately.

### Repair policy

A structurally valid draft with a rejected overview can trigger one additional request to the same configured free provider. Repair only the rejected sentence when possible. Send up to eight homepage passages and 1,800 characters of passage text. Allow eight seconds. Reject out-of-subset references and run validation again. Preserve accepted audience, leaders and contacts. If validation still fails, keep the overview null. Protocol failures and quota errors do not trigger this repair. Usage includes both calls when available.

## Live validation

These are individual runs. The selected output pairs are in `outputs/phase-3.5/<domain>-<provider>/`. Earlier development runs are separate. The Vapi record comes from the recheck after adding support for paired clauses. All three selected records passed schema readback, evidence-key and verbatim quotation checks. Replaying the accepted fields with the final validator retained the summaries, audiences and leaders. Replaying already corrected citations does not recreate the original score penalties.

| Domain | Provider | Pages | Selected / collected | Input / completion | Crawl / provider / total (s) | Emails | Founders with profiles | Score |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| postman.com | Groq | 4 | 28 / 132 | 2,147 / 148 | 9.544 / 0.655 / 10.271 | 2 | 3 | 0.905 |
| supabase.com | Groq | 5 | 28 / 86 | 1,679 / 98 | 10.558 / 0.622 / 11.215 | 5 | 0 | 0.555 |
| vapi.ai | Cloudflare | 3 | 28 / 37 | 1,583 / 97 | 8.209 / 3.267 / 11.494 | 1 | 0 | 0.575 |

Each selected run used one model call. All 23 field-reference groups resolved. The three runs used 5,409 input and 343 completion tokens, averaging 1,803 input tokens per domain. The combined total was 5,752 versus 6,007 in Phase 3. Site content, selection and model outputs changed, so the difference cannot establish a causal token saving. Job timings exclude export and terminal startup.

During development the stricter checks initially withheld the Supabase and Vapi overviews. A targeted repair recovered Supabase in one intermediate run. Cloudflare could not repair Vapi reliably. Inspection showed that its original second sentence drew on two different supported passages. Checking the separate clauses resolved that failure without granting credit for an unsupported qualifier. The selected Postman and Supabase runs both needed an exact audience citation correction.

Across development and verification, the ten CLI runs and two additional saved-evidence probes reported 24,938 tokens including repairs. The selected three-run total is included in that count. Estimated charge was $0 under the operator-confirmed free settings. No billing ledger was checked.

## Remaining limits and next steps

Text matching and negation checks cannot guarantee semantic correctness. Affiliation heuristics can miss legitimate biographies, especially on sites with unusual markup or titles. Limited discovery found no confirmed founders for Supabase or Vapi. Their completed status means the crawl and extraction succeeded with available evidence. Those empty fields remain open for the planned external search phase. The keyless search provider previously returned HTTP 429 and was not tested here. Batch concurrency, automatic fallback and retry ownership remain Phase 4 work.

## Reproduction

Run from the project root in PowerShell. The tests use offline fixtures. The last three commands use live websites and confirmed free provider quotas. They write to a separate directory.

```powershell
$py = ".\.venv\Scripts\python.exe"
$tag = [guid]::NewGuid()
& $py -m pytest -q --basetemp=".cache\tmp-$tag" -o "cache_dir=.cache\cache-$tag"
& $py -m pytest -q -s tests/test_evaluation.py
& $py -m ruff check src tests
& $py -m ruff format --check src tests
& $py -m mypy src
& $py -m lead_enrichment postman.com --provider groq --output-dir outputs/recheck/postman.com-groq
& $py -m lead_enrichment supabase.com --provider groq --output-dir outputs/recheck/supabase.com-groq
& $py -m lead_enrichment vapi.ai --provider cloudflare --output-dir outputs/recheck/vapi.ai-cloudflare
```
