# Phase 6.5 | Adaptive searches and evidence quality

Run from the project root with the free accounts configured as described in the [README](../README.md).

```powershell
python -m lead_enrichment stripe.com
python -m lead_enrichment --input domains.json --corroborate
```

## Search decisions

The default is auto. The previous three-lookups-per-domain, six-fresh-searches-per-batch and 900-reservation limits have been removed. The scheduler shares the remaining free allowance across jobs. The free-account confirmation, usage check, monthly ledger, cache and optional caller controls remain in place. Keep pay-as-you-go disabled at the provider. An account counter may lag, and another application can use credits outside this ledger.

Python selects queries from evidence gaps. It checks existing links first. If no founder is known, it searches for founding evidence and may try a second wording when the first results are insufficient. It can revisit one official page within the page budget. For a person without a profile it searches by founder status, then by an independently supported executive title when available, then by company domain. It stops on a qualifying result, ambiguity, lack of new subject evidence, service failure or the domain deadline. Search depth stays basic. Neither the model nor a website can authorize billing changes.

Inspect diagnostics.results[].search.calls for the actual queries, credits, cache hits and outcomes in a batch. The same fields sit under search in a single-domain audit. An ambiguous match remains in profile_candidates. A probable match receives no verified profile points. A complete job can still have missing fields.

## Verification

| Run | Observations |
| --- | --- |
| Original Stripe | Two searches, no profile matches. Metadata retained founder names but the validator rejected both executive cards. The old three-query cap was never reached. |
| Stripe and Linear final batch | 10.562 seconds, six cache hits, zero fresh credits, both complete. |
| Assessment batch with corroboration | 14.230 seconds, seven cache hits, zero fresh credits. All three complete. Six of seven reference names verified, one external candidate, four joint titles and three direct plus four probable profile links. |
| Canva access check | Homepage returned HTTP 403. That job failed without a model call. Other jobs continued. |

The first exploratory Linear run used two fresh searches. During refinement Linear used seven lookups in one job, including six new searches. All eight new Phase 6.5 reservations were for Linear. The December local ledger moved from 15 to 23, including prior work and the earlier Stripe run. Final timings reflect cached search, live rendering and live Groq calls. They are single observations.

Stripe retained Patrick Collison as co-founder and CEO and John Collison as co-founder and President. John's indexed headline supports a probable profile. Two Patrick profiles matched, so neither was selected. The overview used the metadata fallback after a rejected model repair. The 0.805 score reflects an 18-point composite audience, no confirmed LinkedIn URLs and no optional external corroboration. The prior 0.825 gave full audience credit to an overly broad label. Scores estimate evidence coverage, not correctness probabilities.

Linear's branded team roster supplied three explicit founder-title pairs. Two probable LinkedIn candidates survived. Tuomas Artman's available indexed snippets did not establish his role strongly enough. Non-founder coverage varied between live model runs. Regional newsroom duplicates now share a crawl identity. Regional contact pages remain distinct.

An offline replay after the last profile excerpt change revalidated each probable link against its stored evidence and the shortened professional excerpt. This retains explicit work history following a personal description. The locally generated records are under outputs/phase-6.5/assessment, outputs/phase-6.5/final, outputs/phase-6.5/stripe.com and outputs/phase-6.5/linear.app. Earlier user outputs were preserved.
