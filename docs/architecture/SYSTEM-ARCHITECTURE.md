# Lead Enrichment Agent architecture

[Repository overview](../../README.md) ? [Run the assessment](../../README.md#3-run-the-agent) ? [Phase 6.9 evaluation](../PHASE6.9.md)

The agent uses a custom Python loop. Python tracks what is missing, chooses which tools are available, enforces limits and decides which facts to publish. Models can interpret text and choose among supplied actions. The same evidence rules apply when a fallback provider answers.

## System architecture

![A domain travels from the CLI through crawling, passage selection, extraction, optional research and verification to two JSON files.](system-architecture.svg)

[Open the full diagram](system-architecture.svg)

[run.py](../../run.py) launches the CLI in the local environment. [The CLI](../../src/lead_enrichment/__main__.py) accepts interactive input, positional domains or a JSON file. Single and batch runs share [run_site](../../src/lead_enrichment/batch.py). Batch jobs share a browser and provider limits. Each crawl has a separate browser context and each result has its own evidence IDs.

The agent runs locally. It uses HTTPX for provider requests, Playwright for page rendering and SQLite for search caching and monthly accounting. Neither a running API server nor a separate database service is required.

## Adaptive research workflow

![Two feedback loops update page coverage before extraction and revisit unresolved fields after validation.](agent-workflow.svg)

[Open the full diagram](agent-workflow.svg)

| Decision | Implementation | What stops the work |
| --- | --- | --- |
| Which page should we visit next? | [Discovery](../../src/lead_enrichment/discovery.py) and [crawl planning](../../src/lead_enrichment/crawl.py) rank links against gaps and can consult a sitemap. | Coverage, no useful candidate, depth 2, the initial page allowance or the 32-second crawl budget. |
| Which passages reach the model? | [Context selection](../../src/lead_enrichment/context.py) deduplicates evidence and allocates room across fields. | The initial context allows up to 28 passages targeting 2,800 estimated evidence tokens. This excludes instructions and schema overhead. |
| Is another source useful? | [Founder research](../../src/lead_enrichment/founders.py) and [investigation planning](../../src/lead_enrichment/investigation.py) recheck site evidence and can consult Tavily. | Existing evidence, exhausted actions, unavailable search, quota or deadline. |
| Can the site fill a remaining gap? | [Recovery](../../src/lead_enrichment/recovery.py) can inspect security.txt, revisit shortlisted pages and request focused extraction. A final founder lookup can reuse one public roster across people. | No useful new source, stop choice, page limit or remaining time. |

The CLI starts with five pages by default. Adaptive recovery can extend the page allowance to ten. An explicit `--max-pages` disables that extension. The 60-second job budget starts after admission. Up to three batch jobs run concurrently.

[Tavily](../../src/lead_enrichment/tavily.py) checks a seven-day search cache and a monthly credit ledger. Use `--search-budget 0` for cached search only or `--no-search` to skip Tavily entirely. Neither flag disables site visits or model requests.

## Model decisions and Python controls

![Navigation uses supplied action IDs. Extraction produces typed claims. Python verifies each reply and restricts semantic review to eligible ambiguous relationships.](llm-decision-flow.svg)

[Open the full diagram](llm-decision-flow.svg)

- **Navigation.** [Navigator](../../src/lead_enrichment/navigation.py) can break a tie between leadership links or select a recovery action. Python maps the ID to a known URL or query. The crawler follows its ranked choice if the reply is unusable.
- **Provider routing.** The [scheduler](../../src/lead_enrichment/scheduler.py) normally tries Groq first and Cloudflare second. It checks readiness, cooldowns and retry eligibility. Pinning a provider limits routing to that provider. [Provider adapters](../../src/lead_enrichment/providers.py) define the model IDs and request formats.
- **Extraction.** [Pydantic models and validators](../../src/lead_enrichment/extraction.py) check the draft. One targeted prose repair per extraction attempt prioritizes an incomplete overview over an unsupported audience. In auto mode an unsuccessful Groq overview repair can trigger an additional Cloudflare review.
- **Relationship review.** [Grounding rules](../../src/lead_enrichment/grounding.py) reject unsupported relationships. Up to two eligible ambiguous claims can receive semantic review per extraction attempt. Approval applies to the exact claim. An executive title requires separate support from a historical founding relationship.

## Evidence and confidence

![Site evidence and search results are checked separately. The result is published, labeled as a candidate, or withheld. Six weighted components add up to 100 possible points.](evidence-validation.svg)

[Open the full diagram](evidence-validation.svg)

### Trace a LinkedIn decision

Suppose a company page identifies a founder and an independent publisher lists a LinkedIn profile. [Identity checks](../../src/lead_enrichment/identity.py) assess the name, affiliation and link. A unique qualifying external result can populate `linkedin_candidate` while `linkedin_url` stays null. Competing unresolved profiles stay in diagnostics. Two agreeing independent sources can support a separate `founder_candidates` entry when first-party founder evidence is absent.

To inspect the result, open the matching domain in `diagnostics.json` (under `results` for batches). In `field_basis`, compare `key_leadership[0]` with `key_leadership[0].linkedin_url`. Each has its own level, reason and citations. The first can be verified while the second is probable. Follow citation IDs within that domain only.

### Read the scores

The profile's `confidence_score` is the sum of awarded points divided by 100. It measures weighted evidence coverage. It is not a calibrated probability. The profile component uses the share of leaders with verified links. The corroboration component uses the share of leaders with corroboration. Adding a verified leader without a profile can therefore lower the overall score.

[Audit finalization](../../src/lead_enrichment/basis.py) records two separate outcomes.

| Field | Values | Question |
| --- | --- | --- |
| `execution_status` | succeeded, degraded, failed | Did the collection and provider steps run successfully? |
| `data_completeness` | complete, partial, empty | How much of the field set has supporting evidence? |

A successful job can return an empty contact list. An unavailable provider can leave a useful partial record from metadata or site links. Published email addresses indicate publication only. The agent does not test inbox deliverability.
