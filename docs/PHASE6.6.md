# Phase 6.6 | Repeatability on the assessment domains

The previous default run finished two of three profiles in 13.312 seconds. Postman lacked an audience. Vapi's two sentences repeated the same capability.

The following runs used the default command with separate output directories under outputs/phase-6.6. Crawling and provider inference were live. Each run reused six Tavily searches and spent zero new search credits. Execution time excludes output export.

| Stage | Completed | Seconds | Findings |
| --- | --- | --- | --- |
| Development 1 | 3/3 | 12.043 | Vapi's audience was a product heading |
| Development 2 | 1/3 | 28.079 | Groq throttling, rejected Postman claims and Supabase page timeouts |
| Development 3 | 2/3 | 18.012 | Rejected Postman claims after fallback |
| Refinement final-1 | 2/3 | 18.276 | One rejected Postman claim |
| Refinement final-2 | 3/3 | 13.096 | All three audience checks passed |
| Refinement final-3 | 3/3 | 14.872 | All three audience checks passed |
| Final build verify-1 | 3/3 | 16.444 | Groq with four calls and 6,925 reported tokens |
| Final build verify-2 | 3/3 | 24.735 | Groq 429 then Cloudflare for all three. Total tokens unknown |

Both verification runs produced eight public addresses, six first-party founders, one external founder candidate, four joint titles, three direct profile links and four probable links. All saved first-party references and supporting quotations resolved. Postman scored 0.905, Supabase 0.855 and Vapi 0.855 or 0.875 depending on audience recovery. These are coverage scores. Two passes on the final build do not guarantee future behavior or establish a speed improvement.

## Changes

- A unique, explicit site audience can replace a missing model answer. Product headings and incomplete audience fragments are screened. Invented citations still fail.
- A lexical overlap check catches repeated summary claims. A distinct homepage feature can replace a rejected second sentence if it passes citation checks. This cannot detect every semantic paraphrase.
- When the site provides a structured founder roster with unique profile links, the model focuses on product and audience fields. Python retains the roster and validates explicit executive titles. This can omit additional executives outside the structured roster.
- Browser navigation for announcements waits for document commitment and a rendered body, then runs normal readiness checks. Branded nested About paths are eligible for discovery. Grafana has not been revalidated end to end.
- Diagnostics retain rejection reasons through repair. In verify-2, both Postman and Supabase relied on validated metadata after the fallback model's repair was insufficient.

## Recheck

Run from the project root using the configured free providers. Use a fresh output directory for each attempt.

```powershell
python -m lead_enrichment --input domains.json --output-dir outputs/recheck
python tools/evaluate.py outputs/recheck/output.json
python -m pytest -q
```

The offline suite passed 296 tests. Check each summary manually as well as the evaluator's labels. When investigating other sites, compare source.visits and source.passages with model_calls, notes, warnings and search.calls before spending more credits.
