# Phase 6.9 · Step 1 — Where evidence was lost

**Decision checkpoint.** Keep the production settings unchanged pending review. More capacity by itself did not improve verified leadership. Relaxed discovery admitted useful pages but displaced stronger sources. All results here come from the standalone diagnostic runner. Steps 2 and 3 remain pending.

## Five configurations on the same eight companies

The three assessment companies have seven labeled founders. The eight-domain reference lists 23 leaders including the two Notion founders, with the original assessment as a subset. This is a regression set, not an exhaustive census. Scores and candidate acceptance rules were unchanged.

| Run | Page cap | URL policy | Passage / token cap | Actual pages | Collected | Selected | Estimated evidence tokens | Verified leaders / 23 | Assessment founders / 7 | Emails | Verified LinkedIn |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| A | 5 | Current | 28 / 2800 | 37 | 861 | 224 | 16,783 | 21 | 7 | 13 | 4 |
| B | 10 | Current | 28 / 2800 | 43 | 957 | 224 | 16,333 | 20 | 6 | 13 | 4 |
| C | 5 | Relaxed | 28 / 2800 | 37 | 1,058 | 224 | 16,962 | 17 | 3 | 13 | 4 |
| D | 5 | Current | 56 / 5600 | 37 | 861 | 421 | 31,995 | 21 | 7 | 13 | 4 |
| E | 10 | Relaxed | 56 / 5600 | 57 | 1,721 | 448 | 33,358 | 17 | 3 | 14 | 4 |

All five runs produced eight supported overview pairs and eight audiences after recovery. Field presence does not measure prose quality. Collected and selected counts describe the initial crawl and prompt. Page counts include post-extraction rechecks but exclude sitemap requests. Token estimates cover evidence only, not actual provider usage.

| Run | Incomplete first overview after local validation | Metadata fallback | Rejected leadership warnings | Complete jobs | Uncached search requests skipped |
| --- | ---: | ---: | ---: | ---: | ---: |
| A | 3 | 2 | 2 | 7 | 0 |
| B | 5 | 3 | 2 | 7 | 2 |
| C | 3 | 2 | 2 | 7 | 0 |
| D | 5 | 3 | 6 | 5 | 0 |
| E | 6 | 3 | 10 | 4 | 1 |

## What changed and why

- **Postman** retained all three founders and all three site-linked profiles. No reference field missed in A.
- **Supabase** lost Ant Wilson in B despite a larger budget. The existing recheck requires a reserved last slot. With ten pages the crawl ran out of ordinary links without activating that condition. In C the relaxed filter also changed the Series F article classification. The specific announcement exception is evaluated only when ordinary canonicalization fails. In E the article was reached as a generic page, with Paul Copplestone in E56 but no structured founder byline. The model proposed his name and verification rejected the claim. The change in page classification confounds a pure URL comparison.
- **Vapi** lost both verified founders in C and E. Generic blogs consumed the space previously used for a cached official conference recheck. E also rendered an explicit co-founder and CTO reference to Nikhil Gupta but dropped it during selection. Jordan Dearsley appeared as CEO in E51 without a model proposal. This supports a role check, not a founding claim by itself.
- **Grafana** retained all three leaders and Raj Dutt's verified LinkedIn. The expanded page runs attempted an additional uncached query. A cache miss supplies no evidence about public availability.
- **Vercel** gained privacy@vercel.com from its [privacy notice](https://vercel.com/legal/privacy-notice) in E. A excluded the path and C admitted it without visiting it. A recorded a 301 on the sitemap. The [security contact](https://vercel.com/.well-known/security.txt) remains a separate reference outside the crawler's discovery routes. Both addresses are purpose-specific.
- **Notion** consumed five extra slots in B on localized help pages. The Spanish founder interview path was excluded in A and eligible but unvisited in C and E. A separate control rendered the [English article](https://www.notion.com/blog/first-block-with-ivan-zhao-simon-last) and confirmed both names. That control earned no benchmark credit. An omitted blog author mention of Ivan Zhao in E alone cannot establish founder status. The [Trust Center](https://trust.notion.com/terms-and-privacy) control yielded no accepted addresses. Alternate-domain filtering is a possible contributor, not an isolated cause.
- **Stripe** retained two leaders. Patrick Collison's competing profiles remained unresolved. The sitemap returned 404 in A.
- **Linear** retained all eight leaders. There were no verified profile URLs. Missing URLs for executives without a labeled URL are unresolved, not proof that these profiles exist or that the agent failed to find them.

## Per-field attribution

Each missing target gets one primary label or unknown. The evaluator also records a reason and certainty. A confirmed stage observation does not prove a different policy would have recovered the field. The baseline discovery column includes two confirmed Vercel source gaps and four suspected Notion gaps. Reconciliation includes probable or ambiguous links withheld by design. These counts are not counts of known wrong answers.

| Run | Discovery | Navigation | Rendering | Selection | Extraction | Validation | Reconciliation | Availability | Unknown |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| A | 6 | 0 | 0 | 0 | 0 | 0 | 10 | 0 | 9 |
| B | 6 | 1 | 0 | 0 | 0 | 0 | 10 | 0 | 9 |
| C | 3 | 7 | 0 | 0 | 0 | 0 | 10 | 0 | 9 |
| D | 6 | 0 | 0 | 0 | 0 | 0 | 10 | 0 | 9 |
| E | 3 | 3 | 0 | 1 | 1 | 1 | 10 | 0 | 9 |

The reference file combines previously inspected outputs, external controls and Vercel's privacy address discovered during E. It is evaluation-only. The nine unknown slots do not have confirmed profile labels. No unavailable field was established. No rendered page failed, although sitemap discovery had errors. First-draft rejections that were subsequently recovered do not count as final misses.

## Reproduction and boundaries

From the repository root, use the confirmed free Cloudflare configuration. The runner forces a zero search budget, opens SQLite read-only, refuses reservations and requires no new Tavily searches. The five configurations used zero fresh credits. Keep the local outputs private because they include public page excerpts and paths.

```powershell
& .\.venv\Scripts\python.exe tools/ceiling.py
& .\.venv\Scripts\python.exe tools/attribute.py
```

The first command replaces local diagnostic snapshots. The second runs offline and writes outputs/phase-6.9/attribution.json. Cases are under A through E. The English article and Trust Center controls were separate manual checks.

Depth remained two. Each arm used the same Cloudflare model, current verification rules, and existing crawl timeout. Successful page renders, sitemap responses and identical successful model requests were reused within the process. Cached requests make runtime comparisons inappropriate. The relaxed policy mapped new contact paths to support and other soft paths to the existing low-priority careers class for ranking. No semantic selection was enabled. D varies both passage and evidence token limits, so the results measure the pair, not the marginal effect of passage 29 alone. Only one run per configuration was measured.

**Questions for the next stage.** Can a reserved investigation slot survive changes to the page cap? Can the agent retain announcement semantics while broadening URL eligibility? Can it prioritize founder interviews over generic blogs and localized duplicates? Test those hypotheses before setting thresholds.


---

# Phase 6.9 · Steps 2 & 3 — Adaptive navigation, contact recovery & quote-grounded validation

Completed with **$0 additional spending**, **0 fresh Tavily credits** (30 cache hits), and **zero new dependencies**.

## Architecture changes

### Step 2 — Semantic discovery & bounded adaptive autonomy
- **Hard vs. soft field-specific filtering** ([discovery.py](../src/lead_enrichment/discovery.py)): Auth, transactional, and junk routes remain hard-blocked (`HARD`), while content routes (`blog`, `legal`, `privacy`, `security`, `events`, `investors`, `changelog`, `author`) become eligible via `targeted_candidate()` only when relevant gaps remain. Added broader semantic origin cues (`our journey`, `who we are`, `inside the company`, `behind us`, `meet the team`, `how it started`).
- **Safe same-site `/sitemap.xml` redirects** ([discovery.py](../src/lead_enrichment/discovery.py)): `read_xml()` follows up to two validated HTTPS same-origin redirects (`public_host` checked on every hop). Vercel's `301` now resolves properly (stopping safely on `MAX_XML = 512_000` with `too_large`).
- **RFC 9116 `/.well-known/security.txt` contact recovery** ([recovery.py](../src/lead_enrichment/recovery.py)): Bounded same-origin, size-limited (`16 KB`) fetch validating `Expires`, `Canonical`, and same-domain `mailto:`. Security disclosure emails are tagged `vulnerability_disclosure` separately from general/business contacts; when only `vulnerability_disclosure` is present, `gaps()` allows one low-cost `contact_privacy` check.
- **Explicit page-limit control** ([batch.py](../src/lead_enrichment/batch.py), [__main__.py](../src/lead_enrichment/__main__.py), [recovery.py](../src/lead_enrichment/recovery.py)): Replaced implicit `cap = 10 if max_pages == 5 else max_pages` with explicit `adaptive_pages: int | None = None`. Explicit `--max-pages N` and direct API callers stay strictly capped at `N`; default CLI runs use `5` pages initially and allow adaptive follow-ups up to `EXTENDED_PAGES = 10` only when gaps remain.
- **Improved shortlist & multi-category progression** ([recovery.py](../src/lead_enrichment/recovery.py)):
  - Penalizes localized paths (`-30`) and `/help/category/` sub-pages (`-15`); boosts direct `/privacy`, `/legal/privacy*`, `/security`, `/contact`, and `/press` routes (`+15`).
  - When a localized founder article (`/es-es/blog/<slug>`) matches a known candidate, offers its unlocalized sibling (`/blog/<slug>`) alongside it.
  - Tracks `failed_categories` so one unproductive `team` visit does not abort recovery before trying an untried `contact` route.
  - Reserves 15 s for `targeted_context()` when uninspected passages remain.
- **Closed-set action selection** ([founders.py](../src/lead_enrichment/founders.py), [navigation.py](../src/lead_enrichment/navigation.py)): When `investigate()` has competing actions and tight budget, `Navigator.choose()` picks from approved IDs (`A1..A5` or `STOP`) — never free-form URLs or uncached queries. Fixed `mypy` collision (`resolved = distinguish(...)`).
- **Deterministic multi-signal passage selection** ([context.py](../src/lead_enrichment/context.py)): Added token-Jaccard near-duplicate removal (`>= 0.90` for `>= 8`-token passages), multi-signal scoring (`json_ld` > `byline` > founding/brand/authority/density), duplicate-section penalty inside `leadership` (slots `7 -> 9` within the same `28`-passage / `2,800`-token cap), and `DISCOVERY_RESERVE = 1` for unmatched high-density passages.

### Step 3 — Two-layer, quote-grounded leadership validation
- **Strict nullable claim schema** ([extraction.py](../src/lead_enrichment/extraction.py)): Added `LLMClaim` and `LLMExtraction` (all 7 fields required in JSON Schema for Groq/Cloudflare strict mode: `name`, `role`, `evidence_id`, `company`, `relationship`, `supporting_quote`, `temporal_scope`), while keeping optional defaults on `PersonClaim` for full backward compatibility.
- **Layer 1 deterministic invariants** ([grounding.py](../src/lead_enrichment/grounding.py) `quote_check()`): Returns `"accepted"`, `"ambiguous"`, or `"rejected"`. Hard-rejects fabricated/short quotes, missing person names, excluded/investor/testimonial/negated/quoted text, explicit third-party employers (e.g., `"founder of Example Labs"`), and inferred current executive titles from historical founding claims. Accepts natural founding phrasings (*"started by"*, *"our founding duo"*, *"launched"*, *"built from scratch"*) without per-site regex patches.
- **Layer 2 bounded semantic verifier** ([extraction.py](../src/lead_enrichment/extraction.py) `RelationshipVerdict`): Invoked only on Layer 1 `"ambiguous"` claims (max 2 calls, 6 s timeout each). Never overrides a hard failure, and skips metadata-covered founders and deferred official `byline` passages so corroboration workflows (`supabase.com`) remain intact.

## Live verified results (`outputs/phase-6.9/verified/`)

Run command:
```powershell
.\.venv\Scripts\python.exe -m lead_enrichment postman.com supabase.com vapi.ai grafana.com vercel.com notion.com stripe.com linear.app --search-budget 0 --concurrency 2 --output-dir outputs\phase-6.9\verified
```

All eight jobs fell back automatically to Cloudflare Workers AI (`@cf/meta/llama-3.3-70b-instruct-fp8-fast`) after Groq returned `429` (`rate_limited`) on the initial call — verifying end-to-end provider failover alongside Steps 2 & 3. Elapsed: `119.00 s`, **0 new Tavily credits**, **30 cache hits**, **6 complete / 2 partial / 0 failed**.

| Domain | Baseline A | Verified 6.9 | Verified leaders (A -> 6.9) | Emails (A -> 6.9) | Key result |
| --- | ---: | ---: | ---: | ---: | --- |
| `postman.com` | `0.905` | **`0.925`** | `3 -> 3` | `2 -> 2` | `targeted_context` refined audience; all 3 site-linked LinkedIn URLs kept |
| `supabase.com` | `0.855` | **`0.855`** | `2 -> 2` | `5 -> 5` | Deferred byline preserved Ant Wilson + Paul Copplestone via changelog |
| `vapi.ai` | `0.875` | **`0.875`** | `2 -> 2` | `1 -> 1` | Both founders + executive titles preserved |
| `grafana.com` | `0.8583` | **`0.8583`** | `3 -> 3` | `3 -> 3` | All 3 leaders + Raj Dutt's official LinkedIn preserved |
| `vercel.com` | `0.655` | **`0.825`** | **`1 -> 3`** | **`0 -> 1`** | Layer 2 verified Jeanne Grosser (`COO`) & Malte Ubl (`CTO`) from `/press`; `security.txt` recovered `responsible.disclosure@vercel.com` |
| `notion.com` | `0.405` | **`0.6883`** | **`0 -> 3`** | `0 -> 0` | Autonomous discovery fetched English `first-block-with-ivan-zhao-simon-last` + `/security`; verified Ivan Zhao, Simon Last, and Akshay Kothari with verbatim citations |
| `stripe.com` | `0.805` | **`0.805`** | `2 -> 2` | `1 -> 1` | Both Collison co-founders & titles restored, `complete`, 0 warnings |
| `linear.app` | `0.775` | `0.370` *(timeout)* | `8 -> 3` | `1 -> 1` | Transient Cloudflare extraction timeout; 3 co-founders + `hello@linear.app` retained |

**Totals vs. Baseline A:**
- Assessment founders: **7/7** preserved
- Assessment emails: **8/8** preserved
- Assessment verified LinkedIn: **3/3** preserved (4/4 across all 8 domains including Grafana)
- Total verified leaders: **21** (18/23 reference leaders — **0 missed reference people** on 7 of 8 domains; only Linear's 5 non-founder executives missed due to Cloudflare's transient extraction timeout)
- Total emails: **13 -> 14** (`+responsible.disclosure@vercel.com`)
- Average score (7 non-timeout domains): **`0.8331`** (`0.7752` across all 8 including Linear's timeout)
- New verified leadership citations audited directly in `outputs/phase-6.9/verified/diagnostics.json`:
  - `vercel.com`: Jeanne Grosser (`COO`, `E21`: `"Vercel COO Jeanne Grosser discusses"`), Malte Ubl (`CTO`, `E22`: `"Vercel CTO Malte Ubl explains"`)
  - `notion.com`: Ivan Zhao & Simon Last (`Co-Founder`, `R1`: `"First Block with Notion Co-Founders Ivan Zhao and Simon Last"` + independent `S1`, `S2`), Akshay Kothari (`Co-founder`, `R4`: `"Hosted by our Co-founder Akshay Kothari"`)

## Remaining known limits
- **`privacy@vercel.com`:** Not recovered in the verified run because Vercel's `/legal/privacy-notice` link was not visited inside the `page_limit` / `contact_privacy` sequence after `/security` and `/docs/security/secure-team-access`.
- **`makenotion.com` emails (`security@makenotion.com`, `team@makenotion.com`):** Intentionally excluded until an explicit, authoritative alternate corporate email-domain verification policy is defined and evaluated.
- **Transient Cloudflare timeouts** under full fallback (`linear.app` timed out in the verified run; `vercel.com` timed out in the intermediate run). Running with Groq healthy avoids the 10–15 s per-call Cloudflare latency.
- **Quality gates:** `ruff check src tests tools`, `ruff format --check src tests tools` (46 files), `mypy src` (25 files), and `pytest` (**345/345 passed in 28.82 s**) all passed.

## Verification after hardening

The eight-domain run with `--corroborate` took 82.59 seconds and used three fresh Tavily credits plus cached results. The run used both Groq and Cloudflare. Timing and scores vary with page responses, provider load and cache state. Local artifacts are under `outputs/phase-6.9/validated/`.

| Domain | Status | Confidence | Public emails | Leaders |
| --- | --- | ---: | ---: | ---: |
| postman.com | complete | 0.955 | 2 | 3 |
| supabase.com | complete | 0.855 | 5 | 2 |
| vapi.ai | complete | 0.855 | 1 | 2 |
| grafana.com | complete | 0.8583 | 3 | 3 |
| vercel.com | complete | 0.8375 | 1 | 4 |
| notion.com | complete | 0.6883 | 0 | 3 |
| stripe.com | complete | 0.830 | 2 | 2 |
| linear.app | partial | 0.7812 | 1 | 8 |

The first three rows matched all seven founder labels and three audience checks in `tools/evaluate.py`. Three LinkedIn URLs came from official sources. Four were probable. These labels cover only the assessment set.

The public roster fallback matched Ivan Zhao and Simon Last by adjacent name and URL on one external roster. Both remain probable. No verified Notion contact email was found. A complete job can still have missing fields.

The run exposed duplicate joint-title warnings on Linear. The subsequent fix compares individual title components against the same named person's official roster entry, preserving rejection of incompatible titles. The table records the original batch without replacing individual rows with reruns.

Linear's Cloudflare-only recheck encountered a network error. The auto-mode rerun completed via Cloudflare in 23.92 seconds with 3 leaders and a score of 0.7917. It consumed zero new Tavily credits.

After adding the contiguous roster check, the final live Linear run retained 8 leaders even though the provider reported a network error. The job remained partial. Offline replay of the description produced a supported two-sentence overview. The full offline suite passed 364 tests.

The final metadata fallback was verified by replaying the failed Linear crawl with a simulated network error. It retained eight leaders, recovered the overview and audience, and kept the network warning and partial status. This replay is separate from the live results above.
