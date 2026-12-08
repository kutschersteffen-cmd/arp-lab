# Installation Guide (Windows / Corporate Network / VS Code / conda)

This guide is for setting up the Agentic Research Pipeline on a **Windows**
machine, in **VS Code**, using **conda with Python 3.11**, on a **corporate
network** that terminates outbound HTTPS through an inspecting proxy and
requires an internal root certificate to be trusted. It complements (does
not replace) the quick-start "Setup" section in the root [`README.md`](../README.md);
this document goes deeper on exactly the steps that tend to fail on a
locked-down corporate laptop, and ships automation for them.

If you're on macOS/Linux, or not behind a corporate proxy, the plain
`README.md` "Setup" section is all you need — skip this file.

## Table of contents

1. [What gets installed, and why](#what-gets-installed-and-why)
2. [Prerequisites](#prerequisites)
3. [Corporate certificates and proxy](#corporate-certificates-and-proxy)
4. [Automated setup (recommended)](#automated-setup-recommended)
5. [Manual setup (step by step)](#manual-setup-step-by-step)
6. [VS Code integration](#vs-code-integration)
7. [Postgres (required)](#postgres-required)
8. [Running the app](#running-the-app)
9. [Verifying your setup](#verifying-your-setup)
10. [LLM provider: Claude and Gemini](#llm-provider-claude-and-gemini)
11. [Corporate Jupyter (Vertex)](#corporate-jupyter-vertex)
12. [Troubleshooting](#troubleshooting)
13. [Keeping your setup up to date](#keeping-your-setup-up-to-date)

## What gets installed, and why

| Component | Tool | Why |
|---|---|---|
| Backend (`backend/arp`) | Python 3.11, installed editable (`pip install -e`) into a conda environment | FastAPI API + Typer CLI, all agent pipelines |
| Frontend (`frontend/`) | Node.js 22 + npm, installed via the same conda environment | React/Vite UI |
| Package manager for both | **conda** (Python) via `environment.yml`, **pip** (Python deps) via `backend/pyproject.toml`, **npm** (JS deps) via `frontend/package.json` | conda's only job here is providing Python 3.11 and Node 22 in one reproducible environment; the actual dependency versions are pinned in `pyproject.toml`/`package.json`, not duplicated in `environment.yml` |
| Database | PostgreSQL 16 with the `pgvector` extension (the `postgres` service in `docker-compose.yml`) | Required: companies, runs, review decisions, facts, documents, holdings and embeddings live there |
| Editor | VS Code, with `.vscode/settings.json` / `launch.json` / `tasks.json` / `extensions.json` already checked in | Correct interpreter auto-selected, pytest wired up, debug configs for the backend and frontend, one-click tasks for setup/tests/dev servers |

Nothing here is containerized by default — see the root README's "Docker
(optional)" section if you'd rather run everything in containers instead
(that path sidesteps most of the certificate issues below, since only the
Docker build step needs the corporate CA, not your host Python/Node/npm
install — see the [Docker note](#docker-alternative) further down).

## Prerequisites

Install these first, in this order (each installer needs the previous one on `PATH`):

1. **Git for Windows** — <https://git-scm.com/download/win>. Accept the
   installer defaults; they add Git and a `git bash`/`git cmd` to `PATH`.
2. **Miniconda (Python 3.11+, 64-bit)** — <https://docs.conda.io/en/latest/miniconda.html>.
   During install, check **"Add Miniconda3 to my PATH environment
   variable"** (the installer warns against it, but for a single-user dev
   laptop it's the simplest path and what the scripts in this repo
   assume; if you skip it, run everything from an "Anaconda Prompt"
   instead of a plain PowerShell window). Full Anaconda also works — only
   `conda` itself and Python 3.11 are needed, its extra pre-installed
   packages aren't used here.
3. After installing, open a **new** PowerShell window (PATH changes don't
   apply to already-open windows) and run once:
   ```powershell
   conda init powershell
   ```
   Close and reopen PowerShell again. This is what makes `conda` and
   `conda activate` work inside PowerShell (and inside VS Code's
   integrated terminal, which defaults to PowerShell) — without it,
   `conda` only works from the separate "Anaconda Prompt" shortcut, which
   the scripts in this repo don't use.
4. **VS Code** — <https://code.visualstudio.com/>.
5. Open this repository folder in VS Code (`File > Open Folder...`). VS
   Code will prompt to install the recommended extensions from
   `.vscode/extensions.json` (Python, Pylance, the debugger, Ruff, the
   Oxc/oxlint linter, PowerShell, and Docker) — click **Install All**.

You do **not** need to separately install Node.js — `environment.yml`
pulls Node 22 into the same conda environment as Python, so both the
backend and frontend end up using tool versions installed the same way,
in the same place, with the same certificate/proxy configuration applied
once (see next section).

## Corporate certificates and proxy

**Skip this section if `pip install`/`npm install`/`git clone` already
work on this machine without errors** (some corporate networks trust
their internal CA at the OS level in a way every tool already picks up,
or route traffic without TLS inspection at all).

**What's actually going wrong**, if it is: a corporate network commonly
routes all outbound HTTPS through a proxy that re-signs every TLS
connection with an internal root CA ("TLS/SSL inspection"), so it can
inspect traffic content. Windows itself usually trusts that CA (via Group
Policy), so a plain browser, `curl.exe`, and PowerShell's
`Invoke-WebRequest` all work fine. **Python, Node.js, and Git for Windows
each ship their own separate list of trusted root certificates and ignore
the Windows certificate store by default** — so `pip install`,
`npm install`, and `git clone` fail with an error like:

```
SSLError: [SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed: unable to get local issuer certificate
```

even though everything else on the same machine works. This is the single
most common blocker on a corporate install and has nothing to do with
this project specifically — the fix below is the same one used for any
Python/Node project on such a network.

### The fix

1. Ask your IT/security team for your company's **root CA certificate**
   (the one used for TLS inspection) as a file — `.pem`, `.crt`, or `.cer`
   (either PEM/Base64 text or binary DER is fine, the script below handles
   both). This is a **public key**, not a secret — it's safe to have on
   any machine that needs to trust the proxy, and IT departments hand
   this out routinely for exactly this purpose.
2. Also ask whether your network needs an **explicit proxy** configured
   (as opposed to fully transparent interception) — if so, get the proxy
   URL, e.g. `http://proxy.mycompany.com:8080`.
3. Run:
   ```powershell
   .\scripts\windows\configure-network.ps1 -CaBundlePath C:\path\to\corporate-root-ca.cer
   # ...or, if you also need an explicit proxy:
   .\scripts\windows\configure-network.ps1 -CaBundlePath C:\path\to\corporate-root-ca.cer -HttpProxy http://proxy.mycompany.com:8080
   ```
4. **Close and reopen VS Code / your terminal** (environment variable
   changes only apply to new processes).

What this script does (see its own `Get-Help` comment header for full
detail): downloads the current public Mozilla CA bundle using `curl.exe`
(which already trusts your proxy via the Windows certificate store —
this is how the script avoids the chicken-and-egg problem of needing a
trusted bundle before you have one), appends your company's certificate
to it, and points pip, conda, npm, git, and Python's own HTTPS stack
(`requests`/`httpx`, which this project's `anthropic` client
uses) at the merged bundle via environment variables and each tool's own
config file. It's idempotent — safe to re-run if IT rotates the
certificate.

Run `Get-Help .\scripts\windows\configure-network.ps1 -Full` for every
parameter and exactly which files/env vars it touches.

### Docker alternative

If you use the Docker path instead (`docker compose up backend frontend
--build`), only the Docker **build** needs to reach the network, and
Docker Desktop has its own proxy/certificate settings under **Settings →
Resources → Proxies** and **Settings → Docker Engine** (for a custom CA,
mount it into the build or use `docker build --build-arg` — outside the
scope of this project's own scripts). This sidesteps configuring your
host's Python/Node/npm/git individually, at the cost of losing native
VS Code debugging into the running containers.

## Automated setup (recommended)

Once prerequisites are installed (and certificates configured, if
needed):

```powershell
.\scripts\windows\setup.ps1
```

This single command (see [`scripts/windows/setup.ps1`](../scripts/windows/setup.ps1)):

- Checks that `conda` and `git` are on `PATH` and fails fast with a clear
  message if not, instead of failing confusingly several steps later.
- Creates (or updates, if it already exists) a conda environment named
  `arp` with Python 3.11 and Node 22, from [`environment.yml`](../environment.yml).
- Installs the backend package in editable/dev mode
  (`pip install -e ".[dev]"`), so code changes take effect immediately
  without reinstalling.
- Copies `backend/.env.example` → `backend/.env` and
  `frontend/.env.example` → `frontend/.env` if they don't already exist
  (never overwrites an existing `.env`, so your API key survives a
  re-run).
- Installs the `pre-commit` secret-scanning hook (see the root README's
  "Contributing" section).
- Runs the backend test suite (informational — a failure here doesn't
  block the rest of setup, but is worth investigating before relying on
  the pipeline).
- Detects the conda environment's exact Python interpreter path and
  writes it into `.vscode/settings.json`, so VS Code selects the right
  interpreter automatically without you needing to run "Python: Select
  Interpreter" by hand.
- Installs frontend dependencies (`npm install`).

Every step checks its own exit code; a real failure stops the script with
a specific message (and, for a certificate-shaped error, a pointer back
to the previous section) instead of silently continuing with a broken
environment. It's safe to re-run any time — every step is idempotent.

Useful flags (see `Get-Help .\scripts\windows\setup.ps1 -Full`):

- `-SkipFrontend` / `-SkipBackend` — set up only one half of the app.
- `-CondaEnvName <name>` — use a different environment name than `arp`.
- `-CaBundlePath` / `-HttpProxy` — run `configure-network.ps1` (see
  above) as the first step, in one command.

After it finishes, fill in `backend\.env` (at minimum
`ARP_ANTHROPIC_API_KEY`) and see [Running the app](#running-the-app).

## Manual setup (step by step)

Equivalent to what `setup.ps1` automates, if you'd rather run each step
yourself (e.g. to understand exactly what's happening, or because the
script hit something it doesn't handle):

```powershell
# 1. Create the conda environment (Python 3.11 + Node 22)
conda env create -f environment.yml
conda activate arp

# 2. Install the backend package (editable, with dev extras: pytest, ruff, pre-commit)
cd backend
pip install -e ".[dev]"
Copy-Item .env.example .env
# now edit backend\.env and fill in ARP_ANTHROPIC_API_KEY

# 3. Start Postgres and create the schema (see "Postgres (required)" below);
#    set ARP_POSTGRES_DSN in backend\.env first
docker compose up -d postgres
arp db init-postgres

# Sanity-check: run the unit tests (no API key/network required)
pytest -q

# 4. Install the pre-commit secret-scanning hook
cd ..
pre-commit install

# 5. Install frontend dependencies
cd frontend
npm install
Copy-Item .env.example .env
cd ..
```

If any of these fail with an SSL/certificate error, go back to
[Corporate certificates and proxy](#corporate-certificates-and-proxy)
first — that's almost always the cause on a corporate machine, not a
problem with this project's dependencies.

## VS Code integration

This repository ships a `.vscode/` folder, so most of the usual manual
VS Code setup (selecting an interpreter, wiring up pytest, writing debug
configs) is already done:

- **`settings.json`** — points at the `arp` conda environment's Python
  interpreter (filled in automatically by `setup.ps1`; if you renamed the
  environment or skipped the script, run **"Python: Select Interpreter"**
  from the Command Palette and pick the one under
  `...\envs\arp\python.exe`), enables pytest discovery
  (`backend/tests`), and turns on Ruff as the formatter/linter for Python
  on save.
- **`extensions.json`** — the recommended extensions listed in
  [Prerequisites](#prerequisites) above.
- **`tasks.json`** (Command Palette → **"Tasks: Run Task"**):
  - `Setup: Full automated setup` / `Setup: Check (diagnostics)` — run
    the two PowerShell scripts from inside VS Code.
  - `Backend: Run tests`, `Frontend: Lint`.
  - `Backend: Start (auto-reload)`, `Frontend: Start dev server` —
    equivalent to `scripts\windows\run-backend.ps1` /
    `run-frontend.ps1`, run as background tasks.
- **`launch.json`** (Run and Debug panel, or **F5**):
  - **"Backend: FastAPI (debug, no reload)"** — runs uvicorn under the
    debugger so breakpoints in `backend/arp/**` actually hit. Deliberately
    without `--reload`: uvicorn's auto-reloader runs your app in a
    *subprocess* the debugger never attaches to, so breakpoints silently
    never fire under `--reload` — use the `Backend: Start (auto-reload)`
    task instead for day-to-day dev without breakpoints, and this launch
    config specifically when you need to step through code.
  - **"Backend: pytest (current file)"** — debug the test file currently
    open in the editor.
  - **"Frontend: Debug in browser (attaches to running dev server)"** —
    starts the Vite dev server (via the background task) and opens it in
    a debugger-attached browser tab, so breakpoints set in `frontend/src`
    `.tsx`/`.ts` files hit directly in VS Code.
  - **"Backend + Frontend (debug)"** — both of the above together.

## Postgres (required)

The backend stores everything it decides on in Postgres with `pgvector`:
companies, runs and their results, review decisions, facts, the document
registry, holdings and chunk embeddings. The API and CLI refuse to start
without `ARP_POSTGRES_DSN` or when the database does not answer.

```powershell
docker compose up -d postgres         # pgvector/pgvector:pg16, user/password/db arp
# in backend\.env:
#   ARP_POSTGRES_DSN=postgresql+psycopg://arp:arp@localhost:5432/arp
arp db init-postgres                  # Alembic upgrade to head, then re-keys legacy rows; idempotent
arp db check-postgres                 # read-only; non-zero exit when not current
```

Re-run `arp db init-postgres` after every upgrade. It applies the pending Alembic
revisions (the same as `arp db upgrade`) and links holdings, securities and
published facts to companies registered since (idempotent); it never drops
anything. A database that has ARP tables but no Alembic revision is refused with
a message; if it already has the current schema, `arp db stamp-head` records
that. The test
suite needs a separate, empty database named in the environment variable
`ARP_TEST_POSTGRES_DSN` (e.g. create `arp_test` and set
`postgresql+psycopg://arp:arp@localhost:5432/arp_test`); it empties its
tables between tests.

### Moving an existing file-based install to Postgres

Earlier versions kept runs, review decisions and the document registry in
files under `runs/` and `backend/.arp_cache/content.db`. Import them once,
with the API stopped:

0. If the deployment already used Postgres (the opt-in portfolio or
   document store), back it up first:
   `pg_dump -Fc -d arp -f arp-before-upgrade.dump`. Step 1 migrates its
   schema, and the previous release cannot run on the migrated schema.
1. `arp db init-postgres`
2. `arp db import --dry-run`: counts per area, identity conflicts, fact
   conflicts and skipped decisions. Writes nothing.
3. `arp db import`: universe files, identifier map, schema registry,
   documents, every run oldest first, facts, ESG loads, the portfolio
   store's portfolios, companies, securities, resolutions and holdings
   snapshots; then re-keys holdings, securities, releases and published
   facts to the imported companies.
   Idempotent; re-run it to finish an interrupted import.
4. `arp db verify` must report no differences.
5. `arp db check-postgres`: lists rows still without a company
   (`unmatched_company_rows`). They keep working through their issuer key.
6. Start the API.

Until steps 1 to 4 are done the API and CLI refuse to start (missing tables or
columns, no Alembic revision, or run directories not yet imported); set
`ARP_SKIP_CUTOVER_CHECK=1` to start anyway.

The files stay on disk and are only read; nothing deletes them.

Rolling back: the previous release cannot run on the migrated schema (it
fails on the new `companies` columns, and its `init-postgres` would add
legacy columns into the new tables). To roll back, stop the API, restore
the dump from step 0 (`pg_restore --clean --if-exists -d arp
arp-before-upgrade.dump`), then redeploy the previous release, which reads
the files again. A file-only install (no Postgres before the upgrade) rolls
back by redeploying the previous release alone. Either way, anything written
after the cut-over is only in the new database and is lost.

The legacy tables earlier versions wrote are kept so `arp db import` can read
them. Once `arp db verify` is clean you may drop them by hand:

```sql
DROP TABLE IF EXISTS company_records, legacy_company_facts, document_registry, index_checkpoints,
  engagement_commitments, engagement_issues;
```

Keep `legacy_companies`: the portfolio store still reads company names,
sectors and countries from it.

## Running the app

```powershell
conda activate arp

# Terminal 1
.\scripts\windows\run-backend.ps1     # http://localhost:8000

# Terminal 2
.\scripts\windows\run-frontend.ps1    # http://localhost:5173
```

(or use the VS Code tasks/launch configs above, which do the same thing
without needing a manually-activated terminal).

## Verifying your setup

```powershell
.\scripts\windows\check-setup.ps1
```

Runs every check independently — prerequisites, the conda environment,
`.env` files, certificate/proxy configuration, and live connectivity to
`api.anthropic.com`, PyPI, and the npm registry — and prints a PASS/FAIL
summary at the end, so one failing check doesn't hide the others behind
it. Run this any time something doesn't work and you're not sure which
step is the problem; it's also the fastest way to hand a precise report
to whoever set up your corporate network policy, if the issue turns out
to be on that side.

## LLM provider: Claude and Gemini

Claude (Anthropic) and Gemini (Google) are both supported. The model id picks
the client: `backend/arp/llm/factory.py` sends `gemini-*` models to
`GeminiClient` (`backend/arp/llm/gemini_client.py`, on Google's `google-genai`
SDK) and every other model to `LangChainAnthropicClient`
(`backend/arp/llm/langchain_client.py`). Every agent calls through the single
`LLMClient.complete_structured` interface (`backend/arp/llm/base.py`).

- **Keys:** `ARP_ANTHROPIC_API_KEY` for Claude models, `ARP_GEMINI_API_KEY`
  for Gemini models. Each is needed only when a run uses that provider's
  model, and the factory raises a clear error naming the missing key.
- **Choosing models:** the default extractor and verifier are Claude. On the
  Extraction screen, the step editor's **Mode** selector (Cheap / Normal /
  Max) sets models per run; Cheap and Max pair a Claude model with a Gemini
  model. The model fields in the step editor accept any model id.
- **Batch runs:** the Message Batches API (50% cheaper) is Anthropic only. A
  batch run sends its Gemini calls one by one.
- **Network:** add `generativelanguage.googleapis.com` to whatever proxy or
  certificate setup you did for `api.anthropic.com` above.
- **Vertex AI:** set `ARP_GEMINI_USE_VERTEX=true` and `ARP_GCP_PROJECT` to call
  Gemini with Google Application Default Credentials instead of an API key.
  See [Corporate Jupyter (Vertex)](#corporate-jupyter-vertex).

`pytest -q` in `backend/` needs no API key at all (every LLM call is mocked in
the unit test suite).

## Corporate Jupyter (Vertex)

ARP on one port inside a JupyterLab, reached through Jupyter Server Proxy, with
Gemini on Vertex AI. One command starts Postgres (optional), the database
migrations, the exploration sandbox, the API with the built frontend, and the
background worker. No Docker, no Vite dev server, no API key.

`backend/.env`:

```ini
ARP_GEMINI_USE_VERTEX=true
ARP_GCP_PROJECT=<your-gcp-project>
ARP_GCP_LOCATION=global
ARP_LLM_MODEL=gemini-3.6-flash
ARP_LLM_VERIFIER_MODEL=gemini-3.6-flash
# What a run uses when it asks for a Claude model (the Extraction screen's Normal mode does).
# The defaults name a model your Vertex project may not offer, so set both.
ARP_GEMINI_FALLBACK_MODEL=gemini-3.6-flash
ARP_GEMINI_FALLBACK_VERIFIER_MODEL=gemini-3.6-flash
# Behind a Gemini gateway instead of Vertex (model names may carry a location suffix, e.g. -eu):
# ARP_GEMINI_BASE_URL=https://<gateway-host>
# ARP_GEMINI_TOKEN_PROVIDER=arp.platform.llm.gcloud_token:GcloudTokenProvider
# ARP_LLM_MODEL=<approved-model>-eu
# ARP_LLM_VERIFIER_MODEL=<approved-verifier-model>-eu
# ARP_GEMINI_FALLBACK_MODEL=<approved-model>-eu
# ARP_GEMINI_FALLBACK_VERIFIER_MODEL=<approved-verifier-model>-eu

# Postgres: either your own server ...
ARP_POSTGRES_DSN=postgresql+psycopg://<user>:<password>@<host>:5432/arp
# ... or one `up` runs itself, data in ~/.arp (ARP_LAUNCH_HOME), Unix socket only, sets ARP_POSTGRES_DSN:
# ARP_LAUNCH_POSTGRES=conda     # initdb, pg_ctl and psql with pgvector from PATH (any install, conda is not needed)
# ARP_LAUNCH_POSTGRES=pgserver  # fallback: `pip install pgserver`, needs Python 3.12 or older

# Real sign-in: the two lines `scripts/launch_jupyter.sh users` prints. `up` refuses to start without them.
ARP_AUTH_MODE=local
ARP_USERS_FILE=<repo>/config/users.json
ARP_TRUSTED_HOSTS=["*"]

# Optional GPU services for parsing, embeddings and rerank.
# ARP_COMPUTE_MODELS_URL=https://...
# ARP_COMPUTE_PARSE_URL=https://...
```

**Gemini through a gateway.** When Gemini is reached through a company gateway with a short-lived OAuth token
instead of Vertex or an API key, set these instead of `ARP_GEMINI_USE_VERTEX`, `ARP_GCP_PROJECT` and `ARP_GCP_LOCATION`:

```ini
ARP_GEMINI_BASE_URL=https://<gateway-host>     # keep the real address in .env, never in the repo
ARP_GEMINI_TOKEN_PROVIDER=arp.platform.llm.gcloud_token:GcloudTokenProvider  # or <module>:<ProviderClass>
ARP_LLM_MODEL=<model-name-with-location>            # name plus location suffix, e.g. <model>-eu
ARP_LLM_VERIFIER_MODEL=<model-name-with-location>
ARP_GEMINI_FALLBACK_MODEL=<model-name-with-location>
ARP_GEMINI_FALLBACK_VERIFIER_MODEL=<model-name-with-location>
```

The token goes in as the API key, on the gateway's `v1beta` API. `GcloudTokenProvider` runs `gcloud auth
print-access-token` (gcloud on PATH, signed in); a provider class of your own is built once per process with no arguments
and needs a `token` attribute. Each client reuses a token for `ARP_GEMINI_TOKEN_TTL_SECONDS` (default 300; gcloud hands
out its cached token until minutes before it expires), then reads it again; when the gateway refuses it (401/403, or the
400 Google answers for an expired key) it reads a new one at once and resends the call. LLM and
embedding calls (`ARP_EMBED_MODEL=gemini`, `ARP_GEMINI_EMBED_MODEL=gemini-embedding-001-eu`) work the same way. `scripts/launch_jupyter.sh check`
sends one test call to the extractor model and one to the verifier model.
A coding agent doing this setup in a corporate workspace follows `docs/CORP_AGENT_INSTRUCTIONS.md`: it edits only `backend/.env`.

**Theme funnel.** Without `ARP_COMPUTE_MODELS_URL` the theme funnel's models run
inside the backend process, with no container or service. NLI needs the `models`
extra (`pip install -e "backend[models]"`); without it each company × activity
pair goes to the debate as if the funnel were off.

Packages come from your Artifactory: point pip and npm at it once
(`pip config set global.index-url <artifactory-pypi-url>`,
`npm config set registry <artifactory-npm-url>`). No conda is needed: every Python package has a wheel for
3.12 and 3.14, so nothing is compiled. Python 3.14 (or 3.12), Node 22 and a Postgres 16 with pgvector
come from the workspace; then:

```bash
python -m venv ~/arp-venv && source ~/arp-venv/bin/activate
pip install -c backend/constraints.txt -e "backend[all,postgres,models]"
```

(With conda, `conda env create -f environment.jupyter.yml` gives Python 3.14, Node 22 and Postgres in one step.)

`backend/constraints.txt` pins the versions CI ran green on Python 3.12 and 3.14 (lxml and nltk
included), so Artifactory cannot hand out newer ones on the day. If one pinned version is missing there,
delete that line and tell the owner. It needs Python 3.12 or 3.14 (numpy 2.5 and scipy 1.18
need 3.12 or newer; on 3.11 leave out `-c`), and `python -V` must not print 3.14.1, which networkx and
torchvision exclude.

`models` brings torch for NLI and the taggers; `all` includes `parsing`
(docling), which Argus needs. torch and torchvision must come from the same
build: if `check` shows `operator torchvision::nms does not exist` in the
`model cache docling` line, reinstall both from one index, e.g.
`pip install --force-reinstall torch torchvision --index-url <artifactory mirror of https://download.pytorch.org/whl/cpu>`.

The sandbox has no npm dependencies, so `up` installs nothing for it. The frontend needs no build
there: download `arp-frontend-<tag>.tar.gz` from the GitHub release of the tag
you run and unpack it with `tar -xzf arp-frontend-<tag>.tar.gz -C frontend`.
A `frontend/dist` with its `RELEASE` file is served as it is (`up` says so when
it is from another commit than the checkout); without one, `up` builds the
frontend with `npm ci` in `frontend/`.

**Python version.** 3.14 and 3.12 both run the full backend test suite in CI.
`pgserver` exists only up to 3.12, so the `pgserver` fallback needs Python 3.12.

**Models offline.** The backend loads its embedding, rerank and NLI models
itself, and docling its PDF layout, table and OCR models. Where the workspace
reaches huggingface.co (or a mirror in `HF_ENDPOINT`), run
`scripts/launch_jupyter.sh models` once: it downloads them to `~/.arp/models`
(about 2.5 GB; docling's go to `~/.arp/models/docling`, read through
`DOCLING_ARTIFACTS_PATH`). Otherwise run it on a machine that can, and
copy `~/.arp/models` across. `up` starts everything with `HF_HUB_OFFLINE=1`,
so nothing tries huggingface.co during the demo; `check` lists each model.
`ARP_LAUNCH_MODELS` names other registry keys (`backend/arp/models/registry.json`).

Create the sign-in tokens once, add the two lines the command prints to
`backend/.env` (as in the block above), then start, check, stop:

```bash
scripts/launch_jupyter.sh users   # writes config/users.json: two approvers, prints their tokens
scripts/launch_jupyter.sh models  # once: the offline model cache
scripts/launch_jupyter.sh up      # Postgres, migrations, sandbox, API (builds the frontend if stale), worker; prints the URL
scripts/launch_jupyter.sh check   # one line per check; each should start with "ok" (or "skip" for an unset GPU service)
scripts/launch_jupyter.sh down    # stops them all, Postgres too when `up` started it
```

`up` prints the path to open, `/user/<id>/proxy/8000/`, after your Jupyter
host name. The API serves the built frontend itself (`ARP_FRONTEND_DIST`), and
the build is relative (`VITE_API_BASE=.`), so it works under that prefix.

**GPU workspace.** The torch models (NLI, taggers, GLiNER, FinBERT) and docling
use the GPU on their own: torch from PyPI on Linux already ships CUDA. For GPU
embeddings and rerank, run this once inside the `arp` environment:

```bash
pip uninstall -y onnxruntime && pip install onnxruntime-gpu
```

Run it again after any later `pip install -e backend` (that reinstalls the CPU
`onnxruntime`). Then `scripts/launch_jupyter.sh check` should show
`ok local models: models on cuda; embeddings on cuda`. `ARP_MODEL_DEVICE` picks
the device for the models the backend loads itself: `auto` (default: GPU when
visible, else CPU), `cpu`, or `cuda` (fails with a clear error when there is no GPU).

`check` makes one real call on `ARP_LLM_MODEL` and one on
`ARP_LLM_VERIFIER_MODEL` with no other provider available, so a model your
project cannot reach shows as `FAIL` instead of being replaced quietly. It also
downloads `ARP_PREFLIGHT_FETCH_URL` to prove the machine can fetch company
documents. After the eight app checks come `worker`, `sandbox`, one
`model cache` line per model, and a `warn gemini fallback` line when the two
fallback models are unset or the same. Logs: `${TMPDIR:-/tmp}/arp-jupyter/` (`api.log`,
`worker.log`, `sandbox.log`, `postgres.log`).

**Sandbox and worker.** The sandbox runs model-written code for explorations
on port 8790, and only the API reaches it. `up` starts it with the `node`
backend (`ARP_SANDBOX_BACKEND`, docs/SANDBOX_DEPLOYMENT.md "Backend node"): Python
runs in Pyodide inside Node 22, behind a seccomp network filter, no Deno needed.
Pyodide comes from its release tarball `pyodide-0.29.3.tar.bz2` (about 390 MB,
GitHub release `pyodide/pyodide`; the npm package lacks numpy and pandas): set
`ARP_PYODIDE_SOURCE` in `backend/.env` to a local copy, and `up` vendors it into
`sandbox/py/pyodide` once (and restarts a sandbox that started without it).
With `ARP_PYODIDE_SOURCE` unset, `up` takes `pyodide-*.tar.bz2` from `~/.arp/pyodide/` (`ARP_LAUNCH_HOME`):
the demo package's `demo_pack.py import` puts its lean copy (39 MB: the runtime and the five packages the
sandbox loads) there, so with the package no download or setting is needed.
An `https://` URL works only for a mirror that needs no sign-in and no proxy
(Node's `fetch` uses neither); otherwise download it first, e.g.
`curl -fL -u <user> -o ~/pyodide-0.29.3.tar.bz2 <artifactory-url>`, and give that
path. `up` refuses a URL with `user:token@` in it. Without Pyodide, JavaScript
still runs.
`check` adds `sandbox node`, `sandbox network filter` and `sandbox python`.
`ARP_LAUNCH_SANDBOX=off` starts none. The worker runs the schedulers and
queued plans; the API does not.

**Run modes.** On the Extraction screen, use **Normal** mode: it asks for
Claude models, which the two fallback settings above turn into your Gemini
model. **Cheap** and **Max** name `gemini-3.8-flash` and `gemini-4-argon`
directly (`backend/arp/extraction/steps.py`); `check` does not test those, so
use them only if your Vertex project offers both.

**Sign-in behind the proxy.** Open ARP, click the round account button at the
top right and paste a token into the "Access token" box; the browser keeps it
until you sign out. Without a
token every API call but the health check answers 401, from the corporate network
and from the Jupyter machine itself, so someone who only has the link sees the token box and
nothing else. The page and the API share one origin through the proxy, so
`ARP_ALLOWED_ORIGINS` is not needed. Never combine `ARP_AUTH_MODE=dev` with
`ARP_ALLOWED_ORIGINS=["*"]`: `"*"` lets any website open in the same browser
act as the dev approver.

**Two reviewers.** `config/users.json` holds two approvers, and a value that
needs a second review must be completed by the other one. Use a private
browser window, or Sign out, to act as the second reviewer. Names and roles
can be edited in the file; restart with `down` and `up` afterwards.

To update: `git pull`, then `scripts/launch_jupyter.sh down` and `up`.

## Troubleshooting

| Symptom | Likely cause | Fix |
|---|---|---|
| `CERTIFICATE_VERIFY_FAILED` / `unable to get local issuer certificate` from pip, npm, or git | Corporate TLS inspection not yet trusted by that tool | [Corporate certificates and proxy](#corporate-certificates-and-proxy) |
| `conda` / `conda activate` not recognized in a PowerShell window | `conda init powershell` was never run, or you're in a window opened before running it | Run `conda init powershell`, then open a **new** terminal window |
| `pip install -e ".[dev]"` fails resolving/building a package (e.g. a compiler error) | A transitive dependency needs a C/C++ build toolchain not present on Windows | Prefer the prebuilt wheel path: make sure you're on Python 3.11 exactly (`python --version` inside the `arp` env) — the pinned versions in `backend/pyproject.toml` are chosen to have Windows wheels on 3.11; a different Python minor version can fall back to a source build |
| `npm install` hangs or times out, no certificate error shown | An explicit corporate proxy is required but not configured | Re-run `configure-network.ps1` with `-HttpProxy` |
| VS Code shows the wrong Python interpreter / `import arp` unresolved in the editor | `.vscode/settings.json`'s interpreter path wasn't updated (e.g. you renamed the conda env, or skipped `setup.ps1`) | Command Palette → "Python: Select Interpreter" → pick the `arp` conda environment |
| Breakpoints in `backend/arp/**` never hit while using "Backend: Start (auto-reload)" | uvicorn's `--reload` runs your app in a subprocess VS Code isn't attached to | Use the **"Backend: FastAPI (debug, no reload)"** launch config instead |
| `ARP_ANTHROPIC_API_KEY is not set` at runtime | `backend/.env` still has the placeholder, or wasn't created | `Copy-Item backend\.env.example backend\.env` (if missing), then fill in the real key |
| `check-setup.ps1` reports `api.anthropic.com` unreachable but a browser can load anthropic.com fine | Python/curl aren't using the corporate CA bundle the browser (via Windows) already trusts | [Corporate certificates and proxy](#corporate-certificates-and-proxy) |
| Everything above passes but a real pipeline run (e.g. `arp theme run`) still fails on an HTTPS call | A different internal/allowlisted domain than the ones this guide checks (e.g. a company proxy that only allows specific domains) | Ask IT to allowlist `api.anthropic.com`; `check-setup.ps1`'s connectivity checks only cover the services this project talks to by default (see the root README's "Data handling" section for the full list) |

## Keeping your setup up to date

After pulling changes that touch `backend/pyproject.toml`,
`frontend/package.json`, or `environment.yml`, re-run:

```powershell
.\scripts\windows\setup.ps1
```

It's idempotent — `conda env update --prune`, `pip install -e` and
`npm install` all pick up added/removed/changed dependencies without
needing to delete and recreate anything.
