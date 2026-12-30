# Phase 1–3 architecture and performance audit

**Autonomous Lead Enrichment Agent · 30 December 2026 · Pre-Phase 4 review**

**Verdict — 8/10 overall.** Keep the architecture. Schedule a focused Phase 3.5 to strengthen LLM reliability, evidence validation and autonomous crawling before adding batch execution. The principal risk is that Python accepts a confidently wrong model answer even when the JSON is valid and all cited evidence IDs exist.

This is a historical record of the review. Phase 3.5 and subsequent improvements are proposals. The audit made no source changes, started no Phase 4 work and issued no new live or paid LLM requests. The live company results below came from saved runs. Additional experiments used synthetic inputs, offline browser fixtures and saved passages. The budget remains strictly zero cost.

## 1. Assessment and verification

These ratings are engineering judgments. They do not measure accuracy percentages.

| Component | Rating | Assessment |
|---|---:|---|
| Phase 1 — Foundation and providers | 9/10 | Strong |
| Phase 2 — LLM extraction | 7/10 | Needs stronger validation |
| Phase 3 — Autonomous crawling | 8/10 | Good, with coverage gaps |
| Code modularity | 9/10 | Strong |
| Anti-hallucination | 6.5/10 | Important weaknesses |
| Token efficiency | 8.5/10 | Strong |
| Execution performance | 7.5/10 | Optimization opportunities |
| Testing | 8/10 | Good coverage, missing difficult cases |
| **Overall** | **8/10** | **Strong foundation** |

| Check | Result |
|---|---|
| Automated tests | 99/99 passed in 4.45 seconds on the final run |
| Ruff linting | Passed |
| Code formatting | Passed, 17 files already formatted |
| Strict mypy | Passed, 13 source files |
| Saved output schema validation | Passed for all three profile and audit pairs |
| Saved evidence reference integrity | All recorded field references resolved to stored evidence and source pages |
| Additional adversarial extraction tests | Unsupported statements and incorrect affiliations or roles could pass |
| Additional browser performance tests | Reproduced both premature capture and unnecessary waiting |

Windows denied access to the default pytest temporary directory during initial setup. The final run used separate fresh temporary and cache paths. The new experiments were independent of the 99 existing tests. A passing reference check establishes that cited material exists. It cannot establish that the material supports the claim.

For the original run records see [Phase 1](PHASE1.md), [Phase 2](PHASE2.md) and [Phase 3](PHASE3.md) in the project root. Code paths below are relative to `src/lead_enrichment/`. Line numbers refer to the reviewed version.

## 2. Phase 1 — Foundation and provider architecture

Retain the shared Groq and Cloudflare provider abstraction, strict Pydantic structured output validation, explicit free-tier confirmation, credential isolation, provider-specific generation settings, separation of integration checks from enrichment and reproducible dependency management.

Groq is primary (`openai/gpt-oss-20b`). Cloudflare Workers AI is the intended fallback (`@cf/meta/llama-3.3-70b-instruct-fp8-fast`). Phase 3 selected providers explicitly. Automatic switching is planned for Phase 4. Free-tier confirmation comes from the operator. No billing balance was independently checked.

| Improvement | Priority |
|---|---|
| Centralize provider capability configuration | Medium |
| Budget tokens separately for each provider | High |
| Handle Retry-After response headers | High |
| Record latency per provider | High |
| Track provider health automatically | Medium |
| Verify a successful live Tavily search | High |

Several provider improvements belong in Phase 4. Both recorded Tavily keyless checks returned HTTP 429. Quota-error handling worked. Successful live search remains unverified, and no keyed fallback was attempted in those checks.

## 3. Phase 2 — LLM extraction and intelligence

This is the highest-value area for an AI and LLM engineering assessment. The tests below supplied simulated model answers directly to Python. They demonstrate validator weaknesses, without implying that either live model produced those errors.

### Finding 1 — Contradictions and invented qualifiers can pass validation

**High risk.** In `extraction.py` lines 109–119, `supports()` relies heavily on meaningful word overlap. It checks cited IDs and numbers, but two overlapping words can satisfy the lexical test even when the meaning reverses.

**Synthetic evidence E1**

> Maple provides tools for backend developers. Maple does not offer payroll software.

| Field | Simulated model answer | Observed result |
|---|---|---|
| Overview, first sentence | Maple offers payroll software. | Accepted despite direct contradiction |
| Overview, second sentence | Maple provides tools for backend developers. | Accepted, supported by E1 |
| Target audience | backend developers in hospitals | Accepted although E1 says only “backend developers” |

**Recommended claim-level validation**

1. Have the LLM generate each claim with an evidence ID and a short supporting quotation.
2. Have Python verify the quotation against that exact source.
3. Validate entities, numbers and qualifiers, including any audience specialization.
4. Check for negation and statements that contradict the claim.
5. Accept, reject or request targeted repair. Leave unsupported fields empty when support cannot be established.

Exact quotations improve traceability. A real quotation can still contradict the generated sentence. Reserve a second LLM verification pass for suspicious claims, subject to free-tier quotas and the remaining time budget.

### Finding 2 — Incorrect leadership attribution

**High risk.** The proximity expression in `extraction.py` lines 126–130 can cross a sentence boundary and bind a role to the next person.

**Synthetic evidence E2**

> Alice Green, CEO. Bob Green, CTO.

Python accepted the simulated claim that Bob Green was CEO. The adjacent text “CEO. Bob Green” matched the reverse-order rule.

**Saved Vapi example.** The passage E5 under “Voice agents for builders” in `outputs/phase3/vapi.ai-cloudflare/diagnostics.json` contains a testimonial followed by “Jason Mitura VP of Software Development”. When supplied directly to `verified_people()`, the name and title passed without establishing employment at Vapi. The shorter role “VP” also passed. The original model correctly omitted this person from the saved company profile. This was a reproduced validation weakness, not an incorrect leader in the actual output.

**Recommended controls**

- Preserve individual biography and team-card boundaries. Associate names and roles within the same meaningful block.
- Reject conflicting assignments and require evidence of affiliation with the target company.
- Treat ambiguous relationships as unconfirmed. Check investors, customer stories and testimonials explicitly.
- Verify company affiliation separately from whether a person holds the stated title somewhere.

### Finding 3 — Confidence currently rewards coverage even when claims are wrong

The provisional formula in `extraction.py` lines 240–265 sums points and divides by 100.

| Field | Points |
|---|---:|
| Company overview | 25 |
| Target audience | 20 |
| At least one contact email | 15 |
| Leadership | 25 |
| LinkedIn profiles | Up to 10, proportional to leaders with profiles |
| Independent corroboration | 5 reserved, currently 0 |

The combined synthetic example above earned **0.70** and status `complete` with no warnings. The contradictory overview earned 25 points, invented audience qualifier 20 and incorrectly attributed executive 25. No emails or profiles were present.

Track three dimensions internally.

| Dimension | Question |
|---|---|
| Coverage | How much information was recovered? |
| Evidence quality | How direct and reliable are the sources? |
| Validation quality | Did the claims pass consistency and attribution checks? |

Incorporate all three into the eventual confidence calculation. Unsupported claims should receive no credit. Keep the primary output compact and put detailed calculations in `diagnostics.json`. The current coverage score is not a calibrated probability of correctness.

**Related status observation.** In a separate simulated run, a contact-page HTTP 403 was present in the visit trace. With a supported overview and audience, the result still showed `complete`, 0.45 and no warnings. The README allows empty leadership and contact lists on a completed run. Consider distinguishing an inaccessible source from a successful search that found no match.

**Sentence validation edge case.** `contract.py` accepted “Maple sells tools in the U.S. It also sells software.” as one sentence. Preserve ordinary abbreviation handling while testing abbreviations at true sentence boundaries.

## 4. Phase 3 — Autonomous crawling and performance

### Finding 4 — Browser readiness can be too early or too late

**Largest measured performance issue.** In `homepage.py` lines 174–181, `read_page()` waits for at least 180 characters of body text or a 3.5-second timeout before capturing the page. A long shell may meet the threshold before JavaScript adds important content. A short page with a useful email may wait the full timeout.

#### Controlled offline Playwright benchmark

Each scenario ran three times per method. Browser requests were fulfilled locally. The short page contained an immediately visible mail link. The long page contained 20 repetitions of “Maple builds developer tools.” and inserted the same link after 500 ms. The address was `help@maple.example`.

Timing began after DOMContentLoaded and covered the page reader. The experimental reader changed the wait to look for a visible company-domain mail link with an 800 ms timeout. Both methods used the same extraction logic. The experiment was temporary and was never installed into the crawler.

| Scenario | Current median | Experimental median | Current recovery | Experimental recovery |
|---|---:|---:|---:|---:|
| Short page, immediate email | 3,518 ms | 21 ms | 3/3 | 3/3 |
| Long page, delayed email | 21 ms | 521 ms | 0/3 | 3/3 |

| Fixture and method | Run 1 | Run 2 | Run 3 |
|---|---:|---:|---:|
| Short, current | 3,523 ms | 3,508 ms | 3,518 ms |
| Short, experimental | 20 ms | 21 ms | 21 ms |
| Long, current | 33 ms | 21 ms | 21 ms |
| Long, experimental | 521 ms | 524 ms | 511 ms |

The experimental condition cut median waiting and extraction time by approximately **99.4% on the short fixture**. It spent about half a second longer on the long page and recovered every delayed email. These figures do not predict overall live crawler speed. The contact-specific condition cannot be applied indiscriminately to other page types.

#### Recommended adaptive page readiness

| Page type | Readiness signals |
|---|---|
| Homepage | Meaningful product content and navigation |
| Contact | Email, contact information or relevant form |
| Team | Biography cards, names and leadership roles |
| About | Company description and organizational information |
| Press | Executive biographies and media information |
| Pricing | Pricing plans and customer segments |

Use a bounded DOM stabilization window and retain a hard timeout. Evaluate both extraction accuracy and elapsed time.

### Finding 5 — The crawler can stop before reaching the team page

In `crawl.py` lines 43–64, role keywords can satisfy the people requirement on a qualifying page. A profile link can then satisfy the profiles requirement without an established match to a leader.

**Synthetic about-page text**

> Join our upcoming Q&A with the CEO.

The fixture also supplied product and audience text, a contact email, an unrelated author LinkedIn profile and a link to the actual team page. The missing-field set became empty. The team page remained pending at depth 2, yet `next_page()` returned no candidate.

Replace binary discovery checks with evidence-aware states.

`MISSING → POSSIBLE → SUPPORTED → VERIFIED`

The word CEO should raise the page's relevance. Require a sufficiently supported person-role-company relationship before satisfying the leadership requirement. Check the profile against that person independently. Choose the next action from the unresolved fields and the quality of evidence already collected.

### Finding 6 — Repeated network and browser work

The host-resolution cache in `homepage.py` lines 82–113 is created for each request filter. `crawl.py` lines 102–134 install a fresh filter per page and separately check the navigation host. Review repeated lookups across pages while retaining navigation safeguards.

| Optimization | Expected benefit |
|---|---|
| Short-lived DNS cache scoped to a domain job | Fewer repeated lookups |
| Shared Chromium process across batch jobs | Lower startup overhead |
| Isolated browser context per domain | Reliable separation |
| Reusable HTTPX client | Connection reuse |
| Bounded sitemap-index support | Better page discovery |
| Per-stage timing instrumentation | Identify actual bottlenecks |

These are proposed optimizations. Measure their effects before adding more complicated concurrency. The current sitemap parser accepts URL sets. Supabase's recorded `empty_or_invalid` result alone does not establish why its sitemap yielded no usable entries.

## 5. Saved enrichment performance

The following figures cover the three individual Phase 3 runs, using stored source evidence and final call usage. They do not represent a fresh live batch or all development calls.

| Metric | Postman | Supabase | Vapi |
|---|---:|---:|---:|
| Provider | Groq | Groq | Cloudflare |
| Pages rendered | 4 | 4 | 3 |
| Passages collected | 70 | 62 | 33 |
| Passages selected | 28 | 28 | 28 |
| Input tokens | 2,026 | 1,856 | 1,764 |
| Completion tokens | 149 | 108 | 104 |
| Emails | 2 | 5 | 1 |
| Founders | 3 | 0 | 0 |
| LinkedIn profiles | 3 | 0 | 0 |
| Current coverage score | 0.95 | 0.60 | 0.60 |

- Across 11 rendered pages, selection reduced 165 passages to 84. Approximately 49% fewer passages entered the extraction context. Token savings against an unfiltered baseline remain unmeasured.
- The three final calls reported 5,646 input and 361 completion tokens, totaling **6,007 tokens**.
- All three saved records contained supported company overviews and public company-domain emails.
- Two of three records, Postman and Supabase, needed automatic audience citation correction. The exact audience phrase was found elsewhere in the submitted evidence.
- Leadership was recovered for one of three companies. This supports the planned external founder discovery phase. Empty lists do not establish that the companies lack founders.
- Postman had three founders in organization metadata and matching profiles in official press biographies. Supabase investors were correctly excluded. Vapi's support address came from its documentation site.
- Classify email purpose separately from validity. Supabase's abuse, events, legal, privacy and security addresses are genuine company contacts with different value for outreach than general business or sales addresses.

The project stores paired `output.json` and `diagnostics.json` files under `outputs/phase3/postman.com-groq/`, `outputs/phase3/supabase.com-groq/` and `outputs/phase3/vapi.ai-cloudflare/`.

## 6. AI engineering improvements and evaluation

1. **Claim-level grounding.** Keep independently inspectable supporting evidence for every generated factual claim.
2. **Selective self-correction.** Request correction only for failed fields using the relevant passages. Preserve valid fields and avoid regenerating the entire profile.
3. **Evidence-aware autonomous navigation.** Choose the next action based on unresolved information and evidence quality. Python retains execution authority.
4. **Labelled evaluation dataset.** Create a small, manually labelled offline collection covering these cases.

| Evaluation scenario | Expected behaviour |
|---|---|
| Investor introduced as a founder elsewhere | Reject for the target |
| Customer CEO testimonial | Reject as target leadership |
| Two executives in one passage | Associate roles correctly |
| Contradictory product claims | Reject or flag |
| Unsupported audience qualifier | Reject |
| Delayed JavaScript email | Recover |
| Ambiguous LinkedIn match | Preserve as a candidate |
| Missing leadership | Trigger discovery |
| Incorrect citation | Correct safely or reject |
| Provider returns truncated JSON | Recover or fail gracefully |

Track field-level precision and recall, unsupported claim rate, citation correctness, execution latency and token usage. Use these results in the assessment walkthrough and interview to demonstrate LLM engineering decisions and their measured impact.

## 7. Software decisions

| Technology | Recommendation |
|---|---|
| Python | Keep |
| Playwright | Keep and optimize |
| Pydantic | Keep |
| HTTPX | Keep |
| Groq | Keep as primary |
| Cloudflare | Keep as fallback |
| Tavily | Keep and verify availability |
| LangGraph | Unnecessary at present |
| LangChain | Unnecessary |
| Vector database | Unnecessary |
| Redis | Unnecessary |
| Local embedding model | Defer unless evaluation demonstrates a need |
| LangSmith | Unnecessary |
| pytest | Expand evaluation coverage |

A transparent Python decision loop can demonstrate autonomous, multi-step behaviour. Require a measurable benefit before adding another framework or infrastructure dependency.

## 8. Proposed roadmap

### Phase 3.5 — Intelligence and performance hardening

| Task | Priority |
|---|---|
| Strengthen semantic evidence validation | Critical |
| Fix leadership attribution | Critical |
| Improve testimonial and company affiliation detection | Critical |
| Implement adaptive browser readiness | Critical |
| Prevent premature crawler termination | High |
| Improve confidence calculation | High |
| Strengthen two-sentence validation | High |
| Add field-level evaluation fixtures | High |
| Add execution timing instrumentation | High |
| Improve sitemap discovery | Medium |
| Reduce redundant DNS operations | Medium |
| Classify email purposes | Medium |

### Full sequence as of the audit

| Phase | Work | Status |
|---|---|---|
| 1 | Foundation and provider integration | Completed |
| 2 | LLM extraction and evidence handling | Completed |
| 3 | Autonomous multi-page discovery | Completed |
| 3.5 | Intelligence and performance hardening | Recommended |
| 4 | Batch execution and provider fallback | Planned |
| 5 | External founder and LinkedIn discovery | Planned |
| 6 | Evaluation and optimization | Planned |
| 7 | Final live assessment execution | Planned |
| 8 | Documentation and submission | Planned |

**Final recommendation.** Retain the architecture. Prioritize Python's ability to catch confident model errors, even when JSON and reference checks pass. Combine that work with intelligent navigation, measurable evaluation and efficient token use. Use the reproduced failures and timing data above as regression cases for the next review.
