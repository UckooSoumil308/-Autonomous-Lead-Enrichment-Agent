# Phase 1 validation

The project runs in an isolated Python 3.12.16 environment on Windows. Dependency resolution, installed package compatibility, Ruff, strict mypy and 36 offline tests passed.

## Live compatibility checks

| Check | Observed result | Interpretation |
| --- | --- | --- |
| Groq GPT-OSS 20B | HTTP 200, 450 input and 161 completion tokens | Passed the synthetic evidence contract after tightening the prompt |
| Cloudflare Llama 3.3 70B FP8 Fast | HTTP 200, 238 input and 57 completion tokens | Passed the same contract |
| Tavily keyless Search | HTTP 429 on two separate checks | Rate limit detected. Live successful search remains unverified |
| Postman | HTTP 200, 6,200 text characters, 211 links | Rendered at www.postman.com |
| Supabase | HTTP 200, 7,915 text characters, 136 links | Rendered at supabase.com |
| Vapi | HTTP 200, 3,117 text characters, 37 links | Rendered at vapi.ai |

Counts reflect the final combined check only. They can change with page content and model responses. The combined command correctly returned 1 because search was rate-limited. No keyed search fallback was attempted.

The first Groq prompt led to a provider-side JSON validation failure for a null audience. Explicit instructions for each field and a deterministic temperature setting resolved the observed issue on two consecutive calls. Regression tests cover a null audience and the provider's rejection response.

## Boundaries

The fixture tests check shape, sentence boundaries, evidence references and a known leadership attribution. They cannot prove accuracy on real companies. Browser success establishes that the target pages rendered enough text and links for further work. No company profiles were generated. Live billing balances were not inspected. The operator confirmed the free tiers in the local configuration.
