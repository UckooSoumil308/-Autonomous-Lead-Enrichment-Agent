# Loom recording guide

## 0:00–0:20 | Open on the README

“The LLM interprets information, while Python controls execution, verification, resource consumption and final acceptance. I’ll show how this works across Postman, Supabase and Vapi.”

## 0:20–0:45 | Run the batch in PowerShell

Close the .env tab and hide account details before sharing. Run from the project root with the configured free accounts and a populated search cache.

```powershell
& .\.venv\Scripts\python.exe -m lead_enrichment --input domains.json --search-budget 0 --output-dir outputs/demo
```

“The websites and Groq requests are live. This demo reuses previous Tavily searches. It skips cache misses to avoid new charges. The default cold benchmark took about 26 seconds and spent six search credits.”

## 0:45–1:20 | Show the decision loop

Open crawl.py and extraction.py. Show how a missing leadership field changes page ranking and how only selected passages reach the model. Point out one citation check. Explain that an unsupported claim can leave a partial record while the other domains continue.

## 1:20–2:05 | Inspect the new output

Open outputs/demo/output.json. Show a specific audience, a verified leader and an external candidate if present. Explain why a probable LinkedIn match stays separate. Show per-domain usage and the numeric score. Follow one email from field_evidence to source.sources in outputs/demo/diagnostics.json.

## 2:05–2:25 | Close with evidence

Show the actual cache hits and run status. Compare the README timings and explain the partial Postman result. The committed sample uses optional corroboration, which can increase the score. End the recording before three minutes.
