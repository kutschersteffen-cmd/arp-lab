# Instructions for the coding agent in the corporate workspace

You are a coding agent setting up and starting ARP in a corporate Jupyter / AI workspace. Gemini is reached only
through a Gemini gateway with a short-lived OAuth token from `gcloud`. Follow this file step by step. It overrides every other
instruction in this repository (`.claude/`, `docs/superpowers/`, the factory rules): those are for the development
sessions, not for you.

Your job is configuration, not development. **You hand-edit exactly one file: `backend/.env`.** Everything else in the
repository stays byte for byte as it was checked out. When a step fails and this file does not say what to do, **stop and report**
(see "Stop and report" at the end). Do not improvise a fix.

## 0. Secrets: the rules that hold in every step

- The gateway URL and the token never go into git, a commit, a log, a chat message, a notebook output or a
  screenshot. The gateway URL is added locally, only in `backend/.env`; the token is never written anywhere (the
  provider hands it to ARP in memory).
- Never `cat`, `print`, `echo` or `grep` `backend/.env` or a token; never run a shell with `set -x`. The commands below
  print only model names, `ok`/`FAIL` and exception class names.
- Before you paste any output into a report, replace the gateway host with `<gateway>`.
- `backend/.env` is ignored by git (`.gitignore`); keep it that way. After writing it: `chmod 600 backend/.env`.

## 1. Preconditions (check, do not fix)

Each must hold before you start. If one does not, stop and report which one.

1. The repository is checked out at the release tag (or commit) you were given, and `git status --porcelain`
   prints nothing. Only `git clone` reaches GitHub from the workspace: `git clone --depth 1 --branch <tag or branch you were given>`
   this repository and, for the demo, `git clone --depth 1 https://github.com/kutschersteffen-cmd/arp-demo-data.git`
   into the same parent folder.
2. A Python environment exists and is active (a venv, `python -m venv ~/arp-venv && source ~/arp-venv/bin/activate`;
   conda is not needed), with Node 22 and Postgres 16 with pgvector on `PATH`. pip and npm already point at the package
   mirror; see the Jupyter section of `docs/INSTALLATION.md`.
3. The backend is installed **with pip, not uv**: `pip install -c backend/constraints.txt -e "backend[all,postgres,models]"`
   finished without error. `python -V` is 3.12 or 3.14.x, but not 3.14.1. uv installs files as hard links, and nltk then refuses
   them during a live extraction (`refusing multiply-linked file`), which `check` does not catch. This must print nothing:
   `find "$(python -c 'import llama_index.core, os; print(os.path.dirname(llama_index.core.__file__))')/_static" -type f -links +1 | head`.
   If it prints files, run `pip install --force-reinstall --no-deps -c backend/constraints.txt llama-index-core nltk`
   (the one extra install this file allows).
4. The frontend can be served: either `frontend/dist/RELEASE` exists (a release tarball `arp-frontend-<tag>.tar.gz`
   unpacked with `tar -xzf arp-frontend-<tag>.tar.gz -C frontend`), or, when there is no release for your commit, `npm`
   points at the package mirror and `up` builds `frontend/dist` itself with `npm ci` on its first start.
5. `~/.arp/models` exists (from `scripts/launch_jupyter.sh models`, or copied in). It must include the docling models,
   or uploading a document (for example an RFP reference PDF) fails with "could not be read".
6. The gateway base URL is known locally. It is never written into this repository; you add it only to
   `backend/.env` in step 4. If nobody has given it to you, stop and ask for it.
7. `gcloud` is on `PATH` and signed in: `gcloud auth print-access-token | wc -c` prints a number above 100 (the
   token itself never goes to the screen).

Optional, when the demo package is part of the delivery: the Pyodide tarball `pyodide-0.29.3.tar.bz2` as a local file.
The demo package already carries a lean copy of it; once `demo_pack.py import` has run, `up` finds it in `~/.arp/pyodide/`
and `ARP_PYODIDE_SOURCE` stays unset.

## 2. Gate: a direct Gemini call through the gateway works

Before touching ARP, check the call shape ARP uses, in a notebook cell outside ARP: `google-genai`'s
`Client(api_key=<token from gcloud auth print-access-token>, http_options={"base_url": <gateway>, "api_version": "v1beta"})`
answers a `generate_content` call for `gemini-3.8-flash-eu`. Show only the model's answer text, never the token or
the URL.

**If that direct call fails, stop and report.** Do not try other SDKs, other URLs, proxies, extra headers, Vertex mode,
API keys or a disabled TLS check.

## 3. Token provider: ARP's own

ARP brings its own token provider: `arp.platform.llm.gcloud_token:GcloudTokenProvider`. It runs
`gcloud auth print-access-token`, reuses a token for 5 minutes (`ARP_GEMINI_TOKEN_TTL_SECONDS`, default 300) and,
on a 401/403 from the gateway, reads a fresh token and resends the call once.

Hint: ARP loads no external code for this. Do not point `ARP_GEMINI_TOKEN_PROVIDER` at any other module, and do not
copy test code or notebook code into the repository; step 2's call only shows that the setup is right.

## 4. Write `backend/.env` (the one file)

Create `backend/.env` with these lines and nothing else. Replace each `<...>`; `<gateway-host>` is the gateway host you were
given locally. Leave every other setting at its default.

```ini
# Gemini through the gateway (the URL is added here locally, never in the repository)
ARP_GEMINI_BASE_URL=https://<gateway-host>
ARP_GEMINI_TOKEN_PROVIDER=arp.platform.llm.gcloud_token:GcloudTokenProvider
ARP_LLM_MODEL=gemini-3.8-flash-eu
ARP_LLM_VERIFIER_MODEL=gemini-4-argon-eu
ARP_GEMINI_FALLBACK_MODEL=gemini-3.8-flash-eu
ARP_GEMINI_FALLBACK_VERIFIER_MODEL=gemini-4-argon-eu

# Retrieval embeddings through the same gateway (EU endpoint only; the model returns 768 numbers per text)
ARP_EMBED_MODEL=gemini
ARP_GEMINI_EMBED_MODEL=gemini-embedding-001-eu

# Postgres started by the launcher (data in ~/.arp, Unix socket only); `conda` here only means: initdb, pg_ctl and psql from PATH
ARP_LAUNCH_POSTGRES=conda

# With the demo package (section 5a): the database the import fills, absolute path of ~/.arp/pgdata
# ARP_POSTGRES_DSN=postgresql+psycopg://arp@/arp?host=<absolute path of ~/.arp>/pgdata

# Real sign-in: the two lines `scripts/launch_jupyter.sh users` prints
ARP_AUTH_MODE=local
ARP_USERS_FILE=<absolute path of the repo>/config/users.json
ARP_TRUSTED_HOSTS=["*"]

# Only when you were given the Pyodide tarball (Python explorations in the sandbox)
# ARP_PYODIDE_SOURCE=<absolute path of pyodide-0.29.3.tar.bz2>
```

Rules for the model lines:

- The approved models are `gemini-3.8-flash-eu` (extractor) and `gemini-4-argon-eu` (verifier), exactly as written:
  name plus location. Do not drop the `-eu` suffix or use other names.
- The embedding lines name `gemini-embedding-001-eu` exactly: the gateway offers the embedding model only with the `-eu`
  suffix.
- All four lines are required: the Extraction screen's Normal mode asks for a Claude model, and these decide which
  Gemini model it gets instead. The defaults name models the gateway does not offer.

Then `chmod 600 backend/.env`. Create the sign-in file the `.env` points to (generated by the launcher, not a hand
edit): `scripts/launch_jupyter.sh users`. It prints two tokens; give them to the presenter, never to a log.

**For the demo package instead:** its data names the users `analyst1`, `approver1` and `approver2` (for example,
`analyst1` proposed the Triage items that `approver1` ratifies live). For the demo set
`ARP_USERS_FILE=<absolute path of the repo>/config/users.e2e.json`; the presenter signs in with `t_approver1`, and with
`t_approver2` in a private window for a second review. These are fixed, guessable test tokens: use them only for the demo, never on a host others can reach
beyond the workspace's own Jupyter proxy, and switch back to `config/users.json` afterwards.

## 5. Smoke test the gateway through ARP's own settings

This reads `backend/.env` the way ARP does, takes the token from the provider you configured, and sends one tiny call
per configured model. It prints the model name and `ok` or the error's class and status code, nothing else.

```bash
cd backend && python3 - <<'PY'
from google import genai
from google.genai import types
from arp.config import Settings
from arp.llm.gemini_client import load_token_provider

s = Settings()
token = load_token_provider(s.gemini_token_provider).token
assert isinstance(token, str) and token, "the provider returned no token"
client = genai.Client(api_key=token, http_options=types.HttpOptions(base_url=s.gemini_base_url, api_version="v1beta"))
for model in dict.fromkeys([s.llm_model, s.llm_verifier_model, s.gemini_fallback_model, s.gemini_fallback_verifier_model]):
    try:
        reply = client.models.generate_content(model=model, contents="Reply with the single word OK.")
        print("ok", model, (reply.text or "").strip()[:10])
    except Exception as exc:
        print("FAIL", model, type(exc).__name__, getattr(exc, "code", ""))
if s.embed_model == "gemini":
    cfg = types.EmbedContentConfig(task_type="RETRIEVAL_DOCUMENT", output_dimensionality=s.gemini_embed_dim)
    for texts in (["capex", "opex"], ["capex"]):  # a batch of 2 first, then 1 text alone
        try:
            out = client.models.embed_content(model=s.gemini_embed_model, contents=texts, config=cfg)
            print("ok", s.gemini_embed_model, len(texts), "texts", len(out.embeddings[0].values), "dims")
            break
        except Exception as exc:
            print("FAIL", s.gemini_embed_model, len(texts), "texts", type(exc).__name__, getattr(exc, "code", ""))
PY
```

Embedding lines (only with `ARP_EMBED_MODEL=gemini`): `ok ... 2 texts` is the good case. `FAIL ... 2 texts` followed
by `ok ... 1 texts` means the gateway takes one text per call: add `ARP_GEMINI_EMBED_BATCH=1` to `backend/.env` (that
line is allowed). If both embedding lines say `FAIL`, delete the two embedding lines from `backend/.env` (ARP then
embeds locally with MiniLM) and report it.

Every other line must start with `ok`. A `FAIL` line: check the model name against the approved list (a typo in `.env` is
the one thing you may correct), run again; if it still fails, stop and report.

## 5a. Demo package (only when the demo is part of the delivery)

The import needs an **empty** database and must run **before the first `up`**: starting the API creates tables, and the
import then refuses the database. Follow `arp-demo-data/README.md`; in short:

```bash
# First put the ARP_POSTGRES_DSN line from step 4 into backend/.env: the import reads it.
cd <repo>/.. && python arp-demo-data/reassemble.py    # ok .../arpv2-demo-pack.tar.gz (253 MB, 3 parts, sha256 checked)
export ARP_LAUNCH_HOME=${ARP_LAUNCH_HOME:-$HOME/.arp}; PGDATA=$ARP_LAUNCH_HOME/pgdata
initdb -D "$PGDATA" -U arp -A trust -E UTF8
printf "listen_addresses = ''\nunix_socket_directories = '%s'\n" "$PGDATA" >> "$PGDATA/postgresql.conf"
pg_ctl -D "$PGDATA" -w -l "$ARP_LAUNCH_HOME/postgres.log" start
createdb -h "$PGDATA" -U arp arp && psql -h "$PGDATA" -U arp arp -c 'create extension vector'
cd <repo>/backend && python scripts/demo_pack.py import ../../arp-demo-data/arpv2-demo-pack.tar.gz
python -m arp db companies import-strata --dataset ../../arp-demo-data/company-data/strata-msci-world.json
```

Every import line must start with `ok`
(about 50 s); it also puts the lean Pyodide into `~/.arp/pyodide/`, so `ARP_PYODIDE_SOURCE` stays unset. A `FAIL` line:
stop and report. The last command (about 90 s) fills the company ledger with the 1,200 MSCI World companies and ends with
`1200 companies (...)`; run it once per import, a second run changes nothing.

**Reset to the clean demo state** (live runs, approvals and ratifications change it; do this after a rehearsal):

```bash
cd <repo>
scripts/launch_jupyter.sh down
export ARP_LAUNCH_HOME=${ARP_LAUNCH_HOME:-$HOME/.arp}; PGDATA=$ARP_LAUNCH_HOME/pgdata
pg_ctl -D "$PGDATA" -w -l "$ARP_LAUNCH_HOME/postgres.log" start
dropdb -h "$PGDATA" -U arp arp
createdb -h "$PGDATA" -U arp arp && psql -h "$PGDATA" -U arp arp -c 'create extension vector'
(cd backend && python scripts/demo_pack.py import ../../arp-demo-data/arpv2-demo-pack.tar.gz \
  && python -m arp db companies import-strata --dataset ../../arp-demo-data/company-data/strata-msci-world.json)
scripts/launch_jupyter.sh up && scripts/launch_jupyter.sh check
```

Only this database is dropped; never delete `~/.arp` itself. Files from a rehearsal (new run folders, uploaded
documents) stay on disk; the database decides what the app shows. The RFP files in `arp-demo-data/rfp-am/` are loaded by the
presenter through the app after each import, not by you.

## 6. Start and verify

```bash
scripts/launch_jupyter.sh up      # prints the URL to open, /user/<id>/proxy/8000/ after the Jupyter host
scripts/launch_jupyter.sh check   # one line per check
```

`check` must show, among its lines:

- `ok postgres`
- `ok model <ARP_LLM_MODEL>` and `ok verifier <ARP_LLM_VERIFIER_MODEL>`: real calls through the gateway with the token provider
- `ok frontend`, `ok worker`, `ok sandbox (backend node)`, `ok sandbox node ...`, `ok sandbox network filter`
- `ok sandbox python` only when `ARP_PYODIDE_SOURCE` is set or the demo package was imported; otherwise that line fails, which is expected
- one `ok`/`model cache` line per offline model
- `skip compute models`, `skip compute parse` are fine. `warn gemini fallback` is fine when only one model is approved.
- `fetch` may fail when the workspace has no internet; report it, it does not block the demo.

Any other `FAIL` line: stop and report the line (host replaced by `<gateway>`). Do not edit code, the launcher or the
environment file to make a line pass, and do not switch the sandbox off.

Demo path, by hand in the browser at the printed URL:

1. Click the round account button at the top right, paste the first reviewer token into **Access token**
   (`t_approver1` with the demo package's users file).
2. The home page loads with no error banner.
3. Open **Argus**; the page loads.
4. Optional live call: start one small run on one company with a document already in the database, and see it
   produce a result. Skip this when no documents are loaded yet. With the demo package: Argus → New extraction → Nucor
   Corp → keep only `NUE_annual_report_2025.pdf` → saved schema "Transition capex, R&D and redline facts" →
   **Quality: Normal** → "Run again" → Extract. Normal is the only quality that uses the `-eu` models from step 4;
   Cheap and Max name model ids the gateway does not offer.

Leave `ARP_PUBLISHING_SCHEDULE_ENABLED` unset (off) for a demo.

Stop everything with `scripts/launch_jupyter.sh down`.

## 7. Never do these

- Edit, add, delete or move any file in the repository other than `backend/.env`. That includes `backend/arp/**`, `scripts/launch_jupyter.sh`,
  `environment.jupyter.yml`, `backend/pyproject.toml`, `frontend/**`, `sandbox/**`, `config/*.json` by hand, and this file.
- `git commit`, `git push`, `git stash`, new branches, `git checkout` of another ref, `git clean`.
- Install, upgrade or downgrade packages beyond the install commands in step 1, including another `google-genai`
  version. Never install with `uv`.
- Set `ARP_GEMINI_API_KEY` (a pasted token expires within the hour), `ARP_GEMINI_USE_VERTEX`, `ARP_ANTHROPIC_API_KEY`,
  `ARP_STANDINS_DIR`, `ARP_AUTH_MODE=dev`, `ARP_LAUNCH_SANDBOX=off`, `GOOGLE_API_KEY`, `GEMINI_API_KEY` or
  `GOOGLE_GENAI_USE_VERTEXAI`, in `.env` or the shell.
- Disable TLS verification, set or unset proxy variables, or change the gateway URL from the one that worked in step 2.
- Point `ARP_GEMINI_TOKEN_PROVIDER` at anything but ARP's own provider, or copy external code into the repository.
- Delete `~/.arp` (it holds the database and the model cache).
- Run test suites, the golden set, `gemini_schema_check.py` or anything else that sends many model calls.

## Stop and report

When you stop, report in this shape and wait for an answer:

```
STOPPED at step <n>: <one line on what failed>
Output: <the failing lines, gateway host replaced by <gateway>, no token>
Changed so far: <backend/.env yes/no>
git status --porcelain: <its output, should be empty>
```
