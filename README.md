# Lead Enrichment Agent

Turn public company domains into JSON profiles with a two-sentence overview, target audience, public email addresses, leadership, LinkedIn links and a confidence score. A separate audit file shows the evidence behind each accepted field.

**The LLM interprets information, while Python controls execution, verification, resource consumption and final acceptance.**

[View the sample output](examples/output.json) · [Review the email sources](docs/EMAIL-AUDIT.md) · [See repeatability results](docs/PHASE6.6.md) · [Review recovery tests](docs/PHASE6.7.md) · [See field verification results](docs/PHASE6.8.md)

[Explore the architecture](docs/architecture/SYSTEM-ARCHITECTURE.md)

## Quick start

[GitHub Codespaces](#github-codespaces) · [macOS Terminal](#macos-terminal) · [Windows PowerShell and Linux](#windows-powershell-and-linux)

Setup verifies that Python can import the agent from this checkout and that Chromium can render a local page. It requires no API keys for these checks. If you see `No module named lead_enrichment`, rerun the setup command for your platform from the repository root. Setup will try one package reinstall and verify it again. Your existing `.env` is preserved.

### GitHub Codespaces

Open a terminal in the Codespace for this repository. The repository is already cloned. Run the commands below at the shell prompt, outside the agent's `domains >` prompt.

**1. Install the agent and Chromium's Linux dependencies.** Run these commands on first setup or after rebuilding the container.

```bash
cd "$(git rev-parse --show-toplevel)"
python3 setup_project.py --with-deps
```

Setup creates `.venv` and downloads Chromium. The `--with-deps` option installs the Linux libraries Chromium needs and may request administrator privileges. You can leave the virtual environment deactivated.

**2. Configure the agent.** Open `.env` in the Codespaces editor and follow [Configure providers](#2-configure-providers). Groq alone is enough to start. Save the file and check the local configuration.

```bash
python3 run.py --check
```

**3. Run the agent.** For interactive use, run the following command and enter a domain such as `postman.com` when prompted.

```bash
python3 run.py
```

To run all three assessment domains instead, use the shell commands below.

```bash
python3 run.py --input domains.json --corroborate
cat outputs/batch/output.json
```

Open `outputs/batch/diagnostics.json` in the editor to inspect the evidence. See [Read the results](#read-the-results) for single-domain paths.

**If you see `browser_error` or `browser_startup_error`**, check that the Linux dependency installation above finished successfully. If the error persists, run this standalone test. It uses the project's Chromium location and makes no model or Tavily calls.

```bash
.venv/bin/python - <<'PY'
from playwright.sync_api import sync_playwright
from lead_enrichment.browser import configure_browser

configure_browser()
with sync_playwright() as pw:
    browser = pw.chromium.launch(headless=True)
    page = browser.new_page()
    response = page.goto("https://postman.com", wait_until="domcontentloaded", timeout=30000)
    print(response.status if response else "No response", page.url, page.title())
    browser.close()
PY
```

A traceback shows where launch or navigation failed. If the page loads, check the agent's `outputs/postman.com/diagnostics.json` for the failed visit.

### macOS Terminal

**1. Check prerequisites.** Open Terminal and run these commands. You need Git, Python 3.10 or newer with pip, and an internet connection.

```bash
git --version
python3 --version
python3 -m pip --version
```

If Git is missing, run `xcode-select --install` and finish the installation. If Python is missing, older than 3.10, or lacks pip, install [Python for macOS](https://www.python.org/downloads/macos/). Reopen Terminal and repeat the checks.

**2. Clone and install once.** If you already cloned the repository, open its folder in Terminal and run just the last command.

```bash
cd "$HOME"
git clone https://github.com/UckooSoumil308/-Autonomous-Lead-Enrichment-Agent.git lead-enrichment-agent
cd lead-enrichment-agent
python3 setup_project.py
```

Setup prepares Python 3.12, installs the dependencies and headless Chromium, and creates `.env` if needed. The launcher selects `.venv` automatically. No activation command is required.

**3. Configure credentials.** Open the local settings file.

```bash
nano .env
```

For a minimal setup, paste your [Groq API key](https://console.groq.com/keys) after `GROQ_API_KEY=`. Set `GROQ_FREE_CONFIRMED=true` only after confirming the free plan. For Cloudflare fallback and Tavily search, see [Configure providers](#2-configure-providers). Save with **Control+O**, press **Return**, then exit with **Control+X**. Keep this file private.

**4. Check configuration and start the interactive CLI.**

```bash
python3 run.py --check
python3 run.py
```

The check reads local settings. Look for `ready` beside Groq. At `domains >`, type `stripe.com` or `stripe.com, linear.app` and press **Return**. Type `q` at the prompt to quit.

**5. Run the assessment from the Terminal shell.** This processes Postman, Supabase and Vapi. The last two commands print the profiles and open the results folder in Finder.

```bash
python3 run.py --input domains.json --corroborate
cat outputs/batch/output.json
open outputs/batch
```

**Next time**, open Terminal and run these two commands. Adjust the path if you cloned elsewhere.

```bash
cd "$HOME/lead-enrichment-agent"
python3 run.py
```

Continue to [Read the results](#read-the-results).

### Windows PowerShell and Linux

### 1. Clone and install

Start with Git, Python 3.10 or newer with pip, and an internet connection. On Linux, use `python3` if `python` is unavailable.

```sh
git clone https://github.com/UckooSoumil308/-Autonomous-Lead-Enrichment-Agent.git lead-enrichment-agent
cd lead-enrichment-agent
python setup_project.py
```

The installer uses uv (installing a local copy if needed), finds or downloads Python 3.12, installs the locked dependencies in `.venv`, and installs headless Chromium. It creates `.env` from the template and preserves an existing file. Run it again after dependency updates. No environment activation or PowerShell policy changes are needed.

If setup finds an incompatible `.venv`, move it aside before rerunning. On Linux, use `python3 setup_project.py --with-deps` if Chromium needs system libraries. This may require administrator privileges.

### 2. Configure providers

Edit `.env` using [.env.example](.env.example) as a guide. Configure at least one model provider for summaries and audience extraction. Groq alone is enough to start. Without a ready model, the crawler can still collect public contacts and structured founder metadata.

| Service | Credentials in .env | Enable after confirming the free plan |
| --- | --- | --- |
| [Groq API keys](https://console.groq.com/keys) · primary | `GROQ_API_KEY` | `GROQ_FREE_CONFIRMED=true` |
| [Cloudflare Workers AI](https://dash.cloudflare.com/) · fallback | `CLOUDFLARE_ACCOUNT_ID`, `CLOUDFLARE_API_TOKEN` | `CLOUDFLARE_FREE_CONFIRMED=true` |
| [Tavily dashboard](https://app.tavily.com/) · optional founder and LinkedIn search | `TAVILY_API_KEY` | `TAVILY_FREE_CONFIRMED=true` |

The CLI reads the local file. Keep it private and leave paid overages disabled. The confirmation flags record your account settings. They cannot enforce provider billing.

Check local model configuration without making network requests.

```powershell
python run.py --check
```

A `ready` result means the credentials and confirmation flag are present. To verify access with a live request, add `--provider groq` or `--provider cloudflare`.

### 3. Run the agent

To enter your own domains interactively, run the CLI without arguments.

```powershell
python run.py
```

At the prompt, enter `stripe.com` for one profile or `stripe.com, linear.app` for a batch. Press Enter to start or type `q` to quit. Use bare domains without a scheme, path or port.

[domains.json](domains.json) contains Postman, Supabase and Vapi. This command uses the same optional founder corroboration setting as the committed sample.

```powershell
python run.py --input domains.json --corroborate
Get-Content .\outputs\batch\output.json -Raw
```

## Read the results

| Input | Default directory | JSON structure |
| --- | --- | --- |
| One domain, such as `stripe.com` | `outputs/stripe.com/` | One profile and one audit object |
| Multiple domains or any `--input` file | `outputs/batch/` | Array of profiles and an audit with `summary` and `results` |

Each run replaces **output.json** and **diagnostics.json** in its destination. Use `--output-dir outputs/run-2` to preserve earlier results. Git ignores generated runs. The [committed sample](examples/output.json) is a snapshot of a real run.

| Sample domain | Public emails | Verified founders | External founder candidates | LinkedIn links | Confidence |
| --- | ---: | ---: | ---: | --- | ---: |
| [postman.com](examples/postman.com/output.json) | 2 | 3 | 0 | 3 verified | 0.955 |
| [supabase.com](examples/supabase.com/output.json) | 5 | 1 | 1 | 2 probable | 0.855 |
| [vapi.ai](examples/vapi.ai/output.json) | 1 | 2 | 0 | 2 probable | 0.875 |

### More company examples

The three profiles above match the [assessment batch](examples/output.json). Two additional runs show how the agent handles different types of leadership evidence.

- [Stripe](examples/stripe.com/output.json) shows both co-founders and their executive titles. John Collison has a probable LinkedIn match. Patrick Collison's link remains empty because two profiles matched.
- [Linear](examples/linear.app/output.json) shows three co-founders and a COO extracted from a team page. Two founders have probable LinkedIn matches.

**How to check a claim.** For a batch, find the domain under `diagnostics.json` → `results`. Look up `key_leadership[0]` in `field_evidence`. Use its ID in `source.passages` to read the text and in `source.sources` to find the URL. Evidence IDs belong to one domain and run.

- **Verified leadership** requires first-party evidence. A personal link found on the company site can populate `linkedin_url`.
- **External candidates** stay separate. Two qualifying independent sources can support a name in `founder_candidates`. A unique matching indexed profile can appear as `linkedin_candidate` while `linkedin_url` remains null. Follow `search.matches` to `search.evidence` for the sources.
- **Confidence** measures evidence coverage on a 0–1 scale. The maximum weights are overview 25, audience 20, public contacts 15, leadership 25, verified profiles 10 and independent corroboration 5. Evidence quality adjustments appear in `score_points`. Candidates earn no points. A score of 0.90 does not mean 90% accuracy.

**Exit codes** are `0` for all complete, `1` for partial or mixed results and `2` for invalid input or failure of every job. A complete profile can still have missing optional fields. For partial results, inspect `warnings`, `source.visits`, `model_calls` and `search.status`.

## Run options

```powershell
# Single company
python run.py stripe.com

# Batch with a separate output directory
python run.py postman.com supabase.com vapi.ai --output-dir outputs/trial

# Reuse cached searches while keeping the browser and LLM live
python run.py --input domains.json --search-budget 0

# Check all available flags
python run.py --help
```

| Option | Behavior |
| --- | --- |
| `--input FILE` | Read a nonempty UTF-8 JSON array of domains. Duplicate domains share one job. Results retain first occurrence order. |
| `--provider auto` | Try Groq first, then Cloudflare on eligible failures. Use `groq` or `cloudflare` to pin a provider. |
| `--concurrency N` | Run 1–3 domains concurrently. Default 3. |
| `--max-pages N` | Visit 1–5 first-party page targets per domain, including the homepage. Default 5. |
| `--search-budget auto` | Adapt search to evidence gaps. A positive integer caps fresh searches across the batch. Zero permits cache hits only. |
| `--no-search` | Skip external discovery, including cached results. |
| `--corroborate` | Also check founders whose first-party profiles are already complete. This can change the score. |

## How the agent works

![System architecture showing how the agent turns public domains into verified profiles and audit records](docs/architecture/system-architecture.svg)

[Architecture guide](docs/architecture/SYSTEM-ARCHITECTURE.md) | [Research workflow](docs/architecture/agent-workflow.svg) | [Model decisions](docs/architecture/llm-decision-flow.svg) | [Evidence and scoring](docs/architecture/evidence-validation.svg)

1. **Discover.** Playwright renders the homepage in an isolated browser context. Python reads organization JSON-LD, visible text and links, then ranks pages against missing fields. The crawler can consult a sitemap and follow bounded pagination.
2. **Select evidence.** Deduplication and per-field selection keep product descriptions from crowding out leadership evidence. The model receives up to 28 passages targeting 2,800 estimated evidence tokens. Raw HTML stays out of the prompt.
3. **Extract and validate.** The model returns schema-constrained fields. Python checks Pydantic types, citations, wording and repeated sentences. It keeps supported sentences, checks product descriptions for missing facts and allows one targeted repair per extraction attempt. A missing overview takes priority over a missing audience. When equally ranked leadership links compete, the model can select a page ID once per site. Python owns the URL, page budget and fallback order.
4. **Resolve identities.** Tavily can locate overlooked official pages or missing profiles. The agent checks employer and role, filters duplicated sources and withholds ambiguous matches. If a verified founder still lacks a link after page recovery, it can search public founder rosters for explicit name and profile URL pairs. It reuses one roster across founders. These matches appear under `linkedin_candidate` with evidence in diagnostics and earn no verified profile points. It does not browse LinkedIn profiles directly. When an initial lookup leaves gaps, the agent can recheck filtered passages, look up a founder on the official site or seek independent evidence for competing identities. A failed Groq overview repair can trigger one additional validated Cloudflare pass in auto mode.
5. **Export.** Each job has a 60-second deadline after admission. A blocked site or provider failure can yield a partial record while other jobs continue. The audit retains timings, rejected claims and provider attempts.

The crawler has a two-level link limit and a 32-second initial crawl budget. It can miss information behind access challenges, unusual navigation or dynamically loaded lists. Use trusted public company domains. Browser request filtering provides limited protection and does not isolate the process from the network.

## Cost and performance

When all available providers are cooling down, the scheduler can wait once for the earliest reset, up to 30 seconds if at least 15 seconds will remain in the domain budget. Cloudflare has up to 18 seconds for initial extraction.

The `usage` field reports model tokens, estimated cost, Tavily receipts and local reservations. Unknown totals are null. A $0 estimate assumes the confirmed free accounts remain within quota.

Tavily reuses successful searches for seven days. Adaptive mode has no fixed per-domain or batch count. It stops on sufficient evidence, ambiguity, repeated results, errors or the job deadline. Before fresh searches, the agent checks account usage against a supported free allowance of up to 1,000 credits per month. Keep `.tavily-cache/search.sqlite3` in the working directory to preserve the local UTC monthly ledger. Other applications and delayed provider counters can affect the actual balance.

| Observed three-domain run | Time | Fresh search credits | Result |
| --- | ---: | ---: | --- |
| Phase 6.6 · Groq, cached search | 16.444 s | 0 | 3 complete |
| Phase 6.6 · Cloudflare after Groq rate limiting, cached search | 24.735 s | 0 | 3 complete |
| Earlier cold search benchmark with a six-credit cap | 25.633 s | 6 | 2 complete, 1 partial |

These are individual measurements with live browsing and model calls. A fresh checkout starts with an empty search cache. The earlier cold run used a different search policy, so these timings cannot isolate the effect of caching. See the [repeatability report](docs/PHASE6.6.md) and [adaptive search evaluation](docs/PHASE6.5.md).

## Reading the evidence

In `diagnostics.json`, inspect `execution_status` for operational failures and `data_completeness` for missing or uncertain fields. Use `field_basis` to find each field's sources, excerpts, verification level and decision reason. The `decisions` list records targeted follow-ups. A published email is evidence of publication only. Probable profiles stay separate from verified URLs.

The [Phase 6.8 evaluation](docs/PHASE6.8.md) verified all seven reference founders on two runs. The samples in `examples/` are earlier snapshots.

## Manual installation (optional)

Use these steps only if you prefer to manage the Python 3.12 environment yourself. Skip them after running `python setup_project.py`. The same `python run.py` commands work with either installation method.

With **uv**, install the versions pinned in [uv.lock](uv.lock).

```powershell
uv sync --locked --python 3.12
```

With **pip**, use [requirements.txt](requirements.txt), which includes the editable project and development tools.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

After either method, install headless Chromium and create your local configuration.

```powershell
$py = ".\.venv\Scripts\python.exe"
& $py -m playwright install chromium --only-shell
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
```

In a new PowerShell session, set `$py` again. On macOS or Linux, use `uv sync --locked --python 3.12`, then run the following.

```bash
.venv/bin/python -m playwright install chromium --only-shell
test -f .env || cp .env.example .env
```

## Tests and evaluation

In PowerShell, set `$py = ".\.venv\Scripts\python.exe"` in the current session. On macOS and Linux, replace `& $py` with `.venv/bin/python`.

Run the offline suite after installing Chromium. Tests use local fixtures and mocked provider responses. They require no API keys.

```powershell
& $py -m pytest -q
& $py -m ruff check src tests tools
& $py -m ruff format --check src tests tools
& $py -m mypy src
```

Compare the sample and your assessment batch against the same small reference set.

```powershell
& $py tools/evaluate.py examples/output.json outputs/batch/output.json
```

The evaluator checks founder names, titles, profile coverage and audience keywords. Read the summaries and citations separately to assess meaning. See the [evaluation method](docs/PHASE6.md) and [email audit](docs/EMAIL-AUDIT.md) for the reference data and limitations.
