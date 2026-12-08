# Agentic Research Pipeline

Agent pipelines for investment research at scale: build thematic company
universes, extract schema-defined data points from disclosures, and analyse
portfolios — designed for up to ~4,000 companies per run.

Two design rules hold everywhere: **the LLM plans, deterministic code
computes**, and **every citation is re-verified programmatically** against
the source document rather than trusted from the model's self-report.

Python (FastAPI + Typer CLI) backend, React/TypeScript (Vite) frontend,
Postgres + pgvector as the system of record (required).

## Functions

| # | Function | What it does |
|---|---|---|
| 1 | **Thematic Universe Builder** | Turns a macro theme into business activities, matched companies, exposure estimates and cited rationale via an Advocate/Opposing/Adjudicator debate. |
| 2 | **Taxonomy Library** | Reusable, versioned theme definitions with an explicit ratification step; five derivation methods (industry-anchored, authority-source, empirical, news/transcript mining, ETF holdings) plus compare/merge and NACE/NAICS/SIC/GICS crosswalks. |
| 3 | **Data-Point Extraction Engine** | Pulls schema-defined figures (e.g. green capex) from disclosures with an independent verifier on a *different* model, programmatic grounding, review/override/reject with a permanent per-field audit trail. |
| 4 | **Company Identity Resolution** | Agentic resolution of messy company identifiers to a single canonical entity. |
| 5 | **Document Discovery** | Finds each company's IR site, crawls it (bounded, same-domain, robots.txt-respecting), downloads new/changed disclosures. Manual or scheduled. |
| 6 | **Indirect Exposure Tier** *(opt-in)* | Structural supply-chain exposure via EXIOBASE 3 input-output propagation (2022, 163 sectors × 49 regions), reported on the OECD ICIO sector codes. Purely quantitative, zero LLM calls. |
| 7 | **Transition Plan Assessment** | Replication of Colesanti Senni et al. (2024): 64 fixed indicators scored "walk" vs. "talk", each with a grounded RAG verdict. Runs as the `transition_plan_indicators` preset on the generic extraction pipeline. |
| 8 | **Transition Barrier Assessment** | Sector-level counterpart: a 105-cell matrix (35 criteria × 9 hard-to-abate sectors × EU/US/China) backed by 86 verified sources, with staleness tracking and a propose-never-apply EUR-Lex refresh pipeline. |
| 9 | **Portfolio Risk & Exposure Monitoring** | Deterministic holdings aggregation, an NL Q&A agent (LLM drafts the query, the engine computes the number) and **Climate Analytics** (WACI, PCAF-style financed emissions, coverage). |
| 10 | **Emerging Themes Scanner** | Bottom-up theme discovery from EDGAR full-text search, GDELT and regulatory RSS, with cross-period cluster lineage and an action-score promotion gate (corporate action, not mention counts). |
| 11 | **Presentation & Reporting Tool** | One LLM call drafts a report plan; deterministic renderers emit pptx/docx/pdf, reusing an ingested `.pptx` template's layouts, colors and fonts. House decks (`house_deck`) draft a storyline for you to approve, then fill, lint, fit and visually check each slide in the app's own design system, and can be re-run on fresh pipeline data. |
| 12 | **Standing agents** | Taxonomy Researcher and Calibration Agent run on a schedule and *propose* changes for human review — they never apply them. |
| 13 | **XBRL Facts** | Downloads each company's SEC `companyfacts` JSON and latest 10-K (inline XBRL), or for EU companies (`--market esef`, keyed by LEI) the latest ESEF annual report from filings.xbrl.org, and extracts the tagged facts; an extraction run can be verified against the filer's tagged values. CLI and API only in v2 (`arp xbrl ...`, `/api/xbrl`); the XBRL Facts page is gone, and Argus and Research Desk read the facts as sources. Files only, no database. |
| 14 | **Argus Universe** | Landing page of the Argus flows: bring a universe, map it through the security master by exact identifier, see what is already stored per company (identity, documents, extraction runs, XBRL files), then hand the whole universe or a selection to Extraction. Read-only; it starts no run. |
| 15 | **Research Desk** | Chat over chosen companies' stored reports (`#/argus/desk`, `/api/desk`), Quick or Thorough; every answer sentence is checked in code against its sources and marked found, calculated or to check. |

## What changed in v2

v2 is a fork of ARP v1 (late November 2026) refactored into a **modular monolith**. The pipelines above work as
before; what moved is underneath:

- **Layers and bounded contexts.** The backend is split into entrypoints, runtime, five domains (`stewardiq`,
  `argus`, `transition`, `rd_lab`, `data_hub`), platform and core, with a layer DAG and zero import cycles enforced
  in CI by `.github/scripts/arch_guard.py --strict`. The rules are in [`.claude/CLAUDE.md`](.claude/CLAUDE.md#architecture-v2).
- **Background worker.** Schedulers and the plan worker run in a separate `arp worker run` process (one leader via a
  Postgres advisory lock), no longer inside the API process.
- **Alembic.** The schema is versioned with Alembic (`backend/migrations/`, `arp db upgrade`).
- **Postgres only.** The file and JSON stores moved to Postgres (`app_documents` JSONB); OpenSearch (replaced by
  Postgres full-text search), S3/MinIO object storage, snapshots and the file-era importer are gone.
- **Optional extras.** Heavy dependencies (docling, reporting renderers, Neo4j, embeddings) are extras, not hard
  dependencies.
- **Removed features:** Superset BI and the BI designer, Projects, Decision Studio, Equity Index Construction,
  Investment Strategy Replication, Company Financials Extraction and the TNFD and remuneration
  Argus presets, Signal Lab, the XBRL Facts page, pageindex, proxy-voting execution, most of the
  Stewardship workflow screens (Cockpit, Policy Studio, Tiers, Escalation, Fund Overlap) and Arcade.

## Architecture

```
backend/   Python (FastAPI + Typer CLI + worker) — every agent pipeline
  arp/api, arp/cli, arp/worker   entrypoints
  arp/runtime                    composition root (wire())
  arp/domains/<domain>/public.py the only cross-domain entry point
  arp/platform, arp/core         shared infrastructure and leaf helpers
  migrations/                    Alembic revisions
frontend/  React + TypeScript (Vite), one barrel per domain under src/features/<domain>
Postgres   system of record (+ pgvector): companies, runs, review, facts, documents, embeddings, holdings, app documents
runs/      run side files with no table: events, restatement candidates
taxonomies/ portfolios/ reports/ report_templates/ data/documents/
```

- The **Anthropic SDK** (`anthropic`) is the LLM client, behind one narrow
  interface (`arp/platform/llm/base.py`) — schema-forced structured output, a bounded
  validation-retry loop, and a disk-backed response cache.
- **LangGraph** models each per-company multi-step flow as an explicit state
  graph (the classification debate, the extractor/verifier pair, …). Batch
  fan-out, checkpointing and resumability stay outside the graphs, in the
  Postgres run store (`arp/db/runs.py`).
- **LlamaIndex** backs chunking and BM25 evidence selection; hybrid
  (BM25 + local multilingual embedding) retrieval is on by default.
- **`arp/grounding.py`** is independent of all three and re-verifies every
  citation against the original document text.

Every run type is checkpointed and resumable — each company's result
is committed to Postgres in one transaction as it finishes, and a resume
skips every result key already stored, so an interrupted
batch picks back up without redoing completed work. Runs can be cancelled
cooperatively (`arp runs cancel`) and resumed later.

## Setup

Windows / corporate proxy / VS Code + conda: see
[`docs/INSTALLATION.md`](docs/INSTALLATION.md), which ships scripts under
`scripts/windows/` that automate everything below.

Deploying on a server with Docker, from the published images (no checkout, no build): see
[`docs/DEPLOY_WITH_DOCKER.md`](docs/DEPLOY_WITH_DOCKER.md).

```bash
# Backend
cd backend
python3 -m venv .venv && source .venv/bin/activate   # Python 3.11
pip install -e ".[all,dev]"   # [dev] alone runs the app without docling, reporting, Neo4j or embeddings
                                # Reproducible install (corporate workspace): add -c constraints.txt (Python 3.12 or 3.14 only), see docs/INSTALLATION.md
cp .env.example .env            # fill in ARP_ANTHROPIC_API_KEY; ARP_POSTGRES_DSN is preset
docker compose up -d postgres   # required: Postgres + pgvector
docker compose up -d neo4j      # optional: company graph for the theme exposure layers
arp db upgrade                  # Alembic migrations; re-run after every upgrade
pytest -q                       # needs ARP_TEST_POSTGRES_DSN (a separate, empty database)
uvicorn arp.api.main:app --reload            # API on :8000
arp worker run                                # schedulers and the plan worker, separate process

# Frontend
cd frontend && npm install
cp .env.example .env            # VITE_API_BASE
npm run dev                                   # UI on :5173
```

### Sign-in

Every API route except `/api/health` needs a
signed-in user, and every review, ratification and approval is recorded
against that user.

**Current default: dev mode** (`ARP_AUTH_MODE=dev`). Every request from
127.0.0.1/::1 is signed in as an approver named `ARP_DEV_USER` (default `dev`)
without a token; the sidebar shows "Signed in as dev (approver)". Use it only on
your own machine, or with the provided `docker-compose.yml`, which publishes the
API on 127.0.0.1 only and adds the Docker bridge range (`172.16.0.0/12`) to
`ARP_DEV_TRUSTED_NETWORKS` because the browser's requests reach the container
from the bridge, not loopback. That range also covers every other container on
the compose network: while dev mode is on, they get dev approver
access too. On Docker hosts whose compose subnets come from `192.168.0.0/16`
(check `docker network inspect`), adjust `ARP_DEV_TRUSTED_NETWORKS` to match.
The bypass trusts the socket address: never run dev mode behind a proxy on the
same host (every proxied request would arrive from loopback) and never publish
the port on a LAN-reachable address. Requests from anywhere else still need a
token. Dev mode also refuses browser requests from foreign origins (an `Origin`
header not in `ARP_ALLOWED_ORIGINS` gets no bypass, so only the origins listed
there can act as you), and the API only answers the host names in `ARP_TRUSTED_HOSTS`
(default `localhost`, `127.0.0.1`, `[::1]`, `backend`), which blocks DNS
rebinding; this host check applies to every route. Dev mode has a single user, so four-eyes
steps (calibration approval, co-sign) need local mode. The API
refuses to start with `ARP_AUTH_MODE=dev` and `"*"` in `ARP_ALLOWED_ORIGINS`: `"*"` would let any website open in
the same browser act as the dev approver.

**Switching to local mode** (real per-person sign-in):

1. `cp config/users.example.json config/users.json` and give each person a long
   random token (`openssl rand -hex 24`), a unique `user_id`, a name and a role:
   `viewer` (read), `analyst` (change), `approver` (also approve calibrations
   and co-sign). Tokens and `user_id`s must be unique and non-empty, or the API
   refuses to start. `config/users.json` is gitignored; `ARP_USERS_FILE` points
   elsewhere.
2. Set `ARP_AUTH_MODE=local` in `backend/.env` (Docker: in the `backend`
   service's `environment:` in `docker-compose.yml`, and remove
   `ARP_DEV_TRUSTED_NETWORKS` there).
3. Restart the API. Later edits of the users file take effect on the next request, no restart needed.
4. Each person pastes their token into the sidebar; the UI keeps it in the
   browser's `localStorage` until they sign out (or the API rejects it).
5. CLI commands that write need `ARP_CLI_TOKEN` set to the person's token, in either mode.

`ARP_ALLOWED_ORIGINS` is the CORS allow-list for the browser UI, as JSON, e.g.
`ARP_ALLOWED_ORIGINS='["https://arp.example.com"]'`.

`[dev]` is enough to run the app, but **not** enough for a green test suite —
the reporting tests render through headless Chromium and some tests need the
optional extras. For the full suite, as CI installs it:

```bash
pip install -e ".[all,dev,postgres,emerging_themes]"
python -m playwright install chromium
```

The `parsing` extra (docling) pulls in torch, transformers, onnxruntime and opencv; budget
about 1.8 GB for `[all]`. Without `parsing` and `embeddings` the install stays small.

No conda needed. `environment.yml` and `scripts/windows/setup.ps1` use it to
supply Python 3.11 and Node 22, but any 3.11 interpreter works; `uv venv
--python 3.11` fetches one in seconds if the system Python is a different
version. Python 3.11 is what CI and `environment.yml` pin and the only version
verified here.

On a first extraction or theme-matching run, hybrid retrieval downloads a
~120 MB embedding model (it is on by default and needs the `embeddings` extra); `ARP_HYBRID_RETRIEVAL_ENABLED=false`
keeps a first run fully offline.

Docker is an alternative to both:

```bash
cp backend/.env.example backend/.env
docker compose up backend frontend --build    # same ports, state in named volumes
```

There is no authentication in front of either path today — see
[`docs/CORPORATE_READINESS_PLAN.md`](docs/CORPORATE_READINESS_PLAN.md).

Contributors: `pre-commit install` enables the secret-scanning hook that
also runs in CI.

**Data handling.** Document text and company data go to Anthropic's API;
outbound requests reach SEC EDGAR, GDELT, regulatory RSS and crawled IR
sites. Everything else stays on local disk. Review this against your
organization's data-handling policy before pointing it at real holdings.

## CLI

The CLI drives the same pipelines as the API and is the intended path for
large unattended batches. `arp --help` lists every command; a representative
slice:

```bash
arp theme decompose "Electrification" --out theme.json
arp theme run --theme theme.json --universe companies.csv
arp taxonomy create "Electrification" --method industry_anchored
arp extract run --schema schema.json --universe companies.csv
arp transition-barrier scores --region China --pillar Regulation
arp climate waci --group-by portfolio_id
arp report run --title "Electrification Review" --notes notes.txt --format pptx --out review.pptx
arp report plan --title "Q3 Review" --notes notes.txt --format house_deck --out storyline.json   # drafts headlines, no slides yet
arp report plan ... --format house_deck --max-slides 20 --profile workshop --detail comprehensive   # deck length and style (default: 12, committee, balanced)
arp report approve <report_id>      # builds output.pdf + output.pptx and findings; later: arp report rerun <report_id>
arp discover run --universe companies.csv
arp xbrl fetch --universe companies.csv     # market auto (default): SEC companyfacts or ESEF per company, files only; also: arp xbrl screen (routing preview) | arp xbrl taxonomy update | tags | select | files | verify
arp golden-set run                # regression-test before a prompt/model change
arp runs list                     # also: arp runs show <run_id>, arp runs cancel <run_id>
arp worker run                    # background schedulers (one leader per database)
arp db upgrade                    # also: arp db current, arp db stamp-head
```

`companies.csv` columns: `company_id, name, ticker, website, cik, country,
sector` — only `company_id`/`name` are required.

## Data sources

- **SEC EDGAR** — free, no API key; US 10-K/DEF-14A filings.
- **SEC XBRL companyfacts** — free; tagged facts for EDGAR filers (XBRL Facts, and as
  sources in Argus and Research Desk).
- **Local file store** — anything under `data/documents/<company_id>/<doc_type>/`;
  manual uploads and crawler downloads land here identically.
- **Document discovery crawler** — bounded, same-domain, robots.txt-respecting;
  unreachable companies are reported distinctly from "crawled fine, nothing
  matched" and routed to the review queue.
- Earnings-call transcripts have no free public API — supply them via the
  local file store or add a `DocumentSource` connector.

### Value Chain Explorer data

The R&D Lab's Value Chain Explorer reads a prebuilt EXIOBASE 3.11.2 (2022, ixi) table, not committed to the repo.
Download the archive from Zenodo record 23039074, build it once, then point the backend at the output:

```bash
curl -L -o $HOME/IOT_2022_ixi.zip https://zenodo.org/api/records/23039074/files/IOT_2022_ixi.zip/content
echo "4b717f07bc7a8eeda4317aca49e7c2a9  $HOME/IOT_2022_ixi.zip" | md5sum -c -
arp io build-full $HOME/IOT_2022_ixi.zip --out $HOME/value-chain-data
export ARP_VALUE_CHAIN_DIR=$HOME/value-chain-data   # the build prints this line as its second line
```

The build prints `7987 nodes (163 sectors × 49 regions) -> <dir>` and then `ARP_VALUE_CHAIN_DIR=<dir>`. `--out` must be
missing, empty or an earlier `build-full` output; the build replaces an earlier output once it succeeds
and refuses any other non-empty directory. The backend reads `ARP_VALUE_CHAIN_DIR` per request; unset, the screen says
"value chain not built". The output is about 1.5 GB of derived data: keep it outside the repo (as above) and out of git.

## Precision controls

- Programmatic (non-LLM) grounding check on every citation
- Advocate/Opposing/Adjudicator debate for thematic classification
- Extractor/Verifier pair on deliberately different models, to decorrelate errors
- Schema-first structured output with a validation-retry loop
- Confidence scoring plus a mandatory human review queue for anything uncertain
- `provenance` (model + prompt-content hash) on every extracted record
- Golden sets that run the real pipelines before a prompt/model change ships
  (`arp golden-set run`, `run-roles`, `planner`)
- Structured data resolved before LLM judgment wherever it exists — XBRL
  facts, the revenue/CapEx catalogue cascade, ISIC correspondence tables
- Resumable, checkpointed, per-company-isolated batch execution

Full detail in [`docs/METHODOLOGY.md`](docs/METHODOLOGY.md).

## Database and optional services

Postgres with pgvector is required (see Setup) and is the only store: OpenSearch and S3/MinIO are gone in v2.
The schema is versioned with Alembic:

```bash
arp db upgrade        # apply pending migrations
arp db current        # print the revision the database is at
arp db init-postgres  # first run on a new database: upgrades to head, then links legacy-keyed rows to their company
arp db check-postgres # report whether the schema is current (gates a deploy)
```

A new migration goes in `backend/migrations/versions/` as the next linear revision. Neo4j (`docker compose up -d
neo4j`, `graph` extra) is optional and only backs the company graph for the theme exposure layers.

## Documentation

| Doc | Covers |
|---|---|
| [`TECHNICAL_REFERENCE.md`](docs/TECHNICAL_REFERENCE.md) | Full inventory of every module, the agent stack, and all dependencies |
| [`METHODOLOGY.md`](docs/METHODOLOGY.md) | The research this is built on and what each precision control catches |
| [`INSTALLATION.md`](docs/INSTALLATION.md) | From-scratch Windows/VS Code/conda install behind a corporate proxy |
| [`CORPORATE_READINESS_PLAN.md`](docs/CORPORATE_READINESS_PLAN.md) | Phased plan to a corporate deployment (auth, secrets, GCP target) |
| [`PORTFOLIO_RISK_EXPOSURE_PLAN.md`](docs/PORTFOLIO_RISK_EXPOSURE_PLAN.md) | Portfolio monitoring design |
| [`TRANSITION_BARRIER_ASSESSMENT.md`](docs/TRANSITION_BARRIER_ASSESSMENT.md) | The 35 criteria and their source lists |
| [`EMERGING_THEMES_VOCABULARY.md`](docs/EMERGING_THEMES_VOCABULARY.md) | How each scored dimension maps to the research vocabulary |
| [`THEMATIC_INTELLIGENCE_ARCHITECTURE_REVIEW.md`](docs/reviews/THEMATIC_INTELLIGENCE_ARCHITECTURE_REVIEW.md), [`DATABASE_STORAGE_REVIEW.md`](docs/reviews/DATABASE_STORAGE_REVIEW.md), [`SPEC_GAP_ANALYSIS.md`](docs/SPEC_GAP_ANALYSIS.md) | Architecture reviews and gap analyses |
