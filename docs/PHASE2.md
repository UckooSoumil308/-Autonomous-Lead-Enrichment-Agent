# Phase 2 validation

The single-domain CLI rendered the Postman homepage, collected evidence, requested a strict extraction and saved both files. The final runs used the same pipeline with each provider selected explicitly. This is a homepage demonstration, separate from the final batch submission.

| Provider | Input tokens | Completion tokens | Coverage | Result folder |
| --- | ---: | ---: | ---: | --- |
| Groq GPT-OSS 20B | 1,524 | 103 | 0.45 | outputs/postman.com |
| Cloudflare Llama 3.3 70B | 1,200 | 80 | 0.45 | outputs/postman-cloudflare |

Counts cover the final requests only. Earlier development requests are excluded. Both providers received cleaned text and produced two sentences. Groq described running tests from an editor. Cloudflare described load simulation. The source passages and both audience labels were checked against the rendered page. Both records earned 25 points for overview and 20 for audience. Neither run established a public email or leader from this homepage.

Groq initially copied a headline and supplied more than one sentence in another field. The validator rejected that overview. More explicit field instructions improved the response. In the final Groq result, the exact audience phrase appeared in E12 instead of the cited E4. The audit records the citation correction. Cloudflare returned one partial result during development. Its final call used temperature zero and passed. Repeated LLM calls can still vary.

The offline suite passed 67 tests, including a delayed JavaScript fixture through both provider adapters with mocked HTTP, schema rejection, attribution errors, missing credentials, quota failure and JSON readback. Ruff, strict mypy and the lockfile check passed. Offline cases use synthetic evidence and do not establish live accuracy on other sites.

See README.md for commands and scope. Advanced multi-page discovery, automatic provider switching and external search are outside this phase.
