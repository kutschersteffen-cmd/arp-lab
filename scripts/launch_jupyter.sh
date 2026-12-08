#!/bin/bash
# ARP on one port for a JupyterLab behind Jupyter Server Proxy (docs/INSTALLATION.md "Corporate Jupyter (Vertex)").
# The API serves the built frontend (ARP_FRONTEND_DIST), so the browser needs only port 8000:
#
#   scripts/launch_jupyter.sh up      # Postgres (when ARP_LAUNCH_POSTGRES is set), migrations, sandbox, API, worker; prints the URL
#   scripts/launch_jupyter.sh down    # stops all of them
#   scripts/launch_jupyter.sh check   # readiness: one line per check, each should start with "ok" (or "skip")
#   scripts/launch_jupyter.sh users   # two named approvers for real sign-in (a second review needs a second person)
#   scripts/launch_jupyter.sh models  # fills the offline model cache (~/.arp/models); needs huggingface.co or HF_ENDPOINT
#
# Settings come from the environment or backend/.env. Local auth needs ARP_SANDBOX_SHARED_SECRET; when it is unset,
# `up` writes a random one to $TMPDIR/arp-jupyter/sandbox_secret (kept across restarts) and gives it to the API, the
# worker and the sandbox.
# ARP_LAUNCH_POSTGRES=conda runs Postgres from PATH (conda-forge postgresql + pgvector), =pgserver runs it from the
# pgserver pip package (Python 3.12 or older); either keeps its data in ARP_LAUNCH_HOME (default ~/.arp), listens on a
# Unix socket only and sets ARP_POSTGRES_DSN. Unset: ARP_POSTGRES_DSN names your own Postgres.
# The sandbox runs with ARP_SANDBOX_BACKEND=node unless set (Python in Pyodide needs the release tarball: ARP_PYODIDE_SOURCE,
# or the lean one in $ARP_LAUNCH_HOME/pyodide/);
# ARP_LAUNCH_SANDBOX=off starts no sandbox (explorations then fail). A frontend/dist with a RELEASE file is a release
# build (no npm needed) and is never rebuilt.
set -euo pipefail
root=$(cd "$(dirname "$0")/.." && pwd)
state=${TMPDIR:-/tmp}/arp-jupyter
log=$state/api.log
pidfile=$state/api.pid
port=${ARP_LAUNCH_PORT:-8000}  # 8000 is what the Jupyter proxy URL below assumes; override only for tests
sandbox_port=${ARP_LAUNCH_SANDBOX_PORT:-8790}
mkdir -p "$state"

setting() {  # setting NAME: its value from the environment, else from backend/.env; empty when unset
  local value=${!1:-}
  if [ -z "$value" ] && [ -f "$root/backend/.env" ]; then
    value=$(grep -E "^$1=" "$root/backend/.env" | tail -1 | cut -d= -f2- | sed -e 's/^["'\'']//' -e 's/["'\'']$//' || true)
  fi
  printf '%s' "$value"
}

sandbox_backend=$(setting ARP_SANDBOX_BACKEND)
sandbox_backend=${sandbox_backend:-node}  # node: Node 22 and no Deno, as in the corporate workspace; deno where Deno is
home=$(setting ARP_LAUNCH_HOME)
home=${home:-$HOME/.arp}
pg_mode=$(setting ARP_LAUNCH_POSTGRES)
case "$pg_mode" in
  ""|conda|pgserver) ;;
  *) echo "ARP_LAUNCH_POSTGRES must be conda, pgserver or unset, not $pg_mode" >&2; exit 2 ;;
esac
# The offline model cache: `models` fills it, everything else only reads it (HF_HUB_OFFLINE=1 unless you set it).
export HF_HOME=${HF_HOME:-$home/models/hf} FASTEMBED_CACHE_PATH=${FASTEMBED_CACHE_PATH:-$home/models/fastembed} \
  DOCLING_ARTIFACTS_PATH=${DOCLING_ARTIFACTS_PATH:-$home/models/docling}
export ARP_SANDBOX_URL=http://127.0.0.1:$sandbox_port
[ -f "$state/postgres_dsn" ] && [ -n "$pg_mode" ] && ARP_POSTGRES_DSN=$(cat "$state/postgres_dsn") && export ARP_POSTGRES_DSN

alive() {  # alive NAME PATTERN: NAME's pid file names a live process whose command line has PATTERN (a reused pid is not)
  [ -f "$state/$1.pid" ] && tr '\0' ' ' 2>/dev/null <"/proc/$(cat "$state/$1.pid")/cmdline" | grep -q -- "$2"
}

running() { alive api arp.api.main; }

port_busy() { (exec 3<>"/dev/tcp/127.0.0.1/$1") 2>/dev/null; }

fail() { echo "$1" >&2; [ -z "${2:-}" ] || tail -5 "$2" >&2 || true; exit 1; }

mode_error="ARP_AUTH_MODE must be local for this launch: run scripts/launch_jupyter.sh users, add the two lines it prints to backend/.env, then up again"

# Asks the live server, so .env spellings this script's grep misses cannot leave it in dev mode.
signs_in_without_token() { [ "$(curl -s -o /dev/null -w '%{http_code}' --noproxy '*' "http://127.0.0.1:$port/api/me")" != 401 ]; }

stop_one() {  # stop_one NAME PATTERN
  if alive "$1" "$2"; then
    kill "$(cat "$state/$1.pid")" 2>/dev/null || true
    for _ in $(seq 1 20); do alive "$1" "$2" || break; sleep 0.5; done
    alive "$1" "$2" && kill -9 "$(cat "$state/$1.pid")" 2>/dev/null || true
  fi
  rm -f "$state/$1.pid"
}

stop() {
  stop_one worker "arp worker run"
  stop_one api arp.api.main
  stop_one sandbox server.mjs  # it stops its own workers on SIGTERM
}

start_postgres() {  # starts the launcher's own Postgres when ARP_LAUNCH_POSTGRES is set, and exports its DSN
  local dsn data
  case "$pg_mode" in
    conda)
      data=$home/pgdata
      for tool in initdb pg_ctl psql; do
        command -v "$tool" >/dev/null ||
          fail "$tool not found: conda install -c conda-forge postgresql=16 pgvector (or unset ARP_LAUNCH_POSTGRES)"
      done
      [ -f "$(pg_config --sharedir 2>/dev/null)/extension/vector.control" ] ||
        fail "pgvector is not installed next to this Postgres: conda install -c conda-forge pgvector"
      if [ ! -f "$data/PG_VERSION" ]; then
        mkdir -p "$home"
        initdb -D "$data" -U arp -A trust -E UTF8 >"$state/initdb.log" 2>&1 || fail "initdb failed:" "$state/initdb.log"
        # No TCP port: the socket sits in the data directory, which only this account can open.
        printf "listen_addresses = ''\nunix_socket_directories = '%s'\n" "$data" >>"$data/postgresql.conf"
      fi
      if ! pg_ctl -D "$data" status >/dev/null 2>&1; then
        pg_ctl -D "$data" -w -t 60 -l "$state/postgres.log" start >/dev/null || fail "Postgres did not start:" "$state/postgres.log"
      fi
      psql -h "$data" -U arp -d postgres -tAc "SELECT 1 FROM pg_database WHERE datname = 'arp'" | grep -q 1 ||
        psql -h "$data" -U arp -d postgres -qc "CREATE DATABASE arp" >/dev/null
      dsn="postgresql+psycopg://arp@/arp?host=$data"
      ;;
    pgserver)
      mkdir -p "$home"  # pgserver wants the parent of its data directory to exist
      dsn=$(python3 - "$home/pgserver" <<'PY'
import sys
from urllib.parse import urlsplit, urlunsplit
try:
    import pgserver
except ImportError:
    sys.exit("ARP_LAUNCH_POSTGRES=pgserver needs pgserver: pip install pgserver (wheels for Python 3.12 and older)")
server = pgserver.get_server(sys.argv[1], cleanup_mode=None)  # keeps running after this script exits
if "arp" not in server.psql("SELECT datname FROM pg_database;").split():
    server.psql("CREATE DATABASE arp;")
u = urlsplit(server.get_uri())
print(urlunsplit(("postgresql+psycopg", u.netloc, "/arp", u.query, "")))
PY
) || exit 1
      ;;
  esac
  (umask 077 && printf '%s' "$dsn" >"$state/postgres_dsn")
  export ARP_POSTGRES_DSN=$dsn
}

stop_postgres() {
  local bin=""
  case "$pg_mode" in
    conda) [ -f "$home/pgdata/PG_VERSION" ] && pg_ctl -D "$home/pgdata" -m fast stop >/dev/null 2>&1 || true ;;
    pgserver)
      bin=$(python3 -c "import pgserver._commands as c; print(c.POSTGRES_BIN_PATH)" 2>/dev/null) || true
      [ -n "$bin" ] && "$bin/pg_ctl" -D "$home/pgserver" -m fast stop >/dev/null 2>&1 || true
      ;;
  esac
  rm -f "$state/postgres_dsn"
}

node_version() {  # prints the Node version; fails with the reason when it is not the one sandbox/py/versions.json pins
  command -v node >/dev/null || { echo "node not found (conda install -c conda-forge nodejs=22)"; return 1; }
  (cd "$root/sandbox/py" && node -e '
    const p = require("./versions.json"), v = process.versions.node, [a, b] = [v, p.node_min].map((s) => s.split(".").map(Number));
    const old = a[0] === b[0] && (a[1] < b[1] || (a[1] === b[1] && a[2] < b[2]));
    if (a[0] !== Number(p.node) || old) { console.log(`node ${v}, needs ${p.node} (>= ${p.node_min})`); process.exit(1); }
    console.log(v);' 2>&1)
}

pyodide_source() {  # ARP_PYODIDE_SOURCE, else the lean tarball that `demo_pack.py import` leaves in $home/pyodide/
  local source file
  source=$(setting ARP_PYODIDE_SOURCE)
  if [ -z "$source" ]; then
    for file in "$home"/pyodide/pyodide-*.tar.bz2; do [ -f "$file" ] && source=$file; done
  fi
  printf '%s' "$source"
}

vendor_pyodide() {  # Tier B's Pyodide, from the pinned release tarball; does nothing once vendored
  local source
  source=$(pyodide_source)
  if [[ "$source" =~ ^https?://[^/]*@ ]]; then  # Node's fetch refuses user:token URLs, and the URL would land in the log
    echo "warning: ARP_PYODIDE_SOURCE must not carry credentials; download the tarball (curl -u ...) and give its path. Python explorations are off" >&2
    return 1
  fi
  (cd "$root/sandbox/py" && ARP_PYODIDE_SOURCE=$source node fetch_pyodide.mjs) >"$state/pyodide.log" 2>&1 && return 0
  echo "warning: Pyodide not vendored (source: ${source:-GitHub release}), so Python explorations are off: $(grep -m1 '^Error' "$state/pyodide.log" || tail -1 "$state/pyodide.log" | cut -c1-200)" >&2
  echo "  set ARP_PYODIDE_SOURCE in backend/.env to the tarball path (or put it in $home/pyodide/), then $0 up again" >&2
  return 1
}

start_sandbox() {  # sandbox/server.mjs with an empty environment apart from what it needs (as backend/scripts/e2e_stack.sh)
  [ "$(setting ARP_LAUNCH_SANDBOX)" = off ] && return 0
  local off="or set ARP_LAUNCH_SANDBOX=off to start without it" version
  version=$(node_version) || fail "the sandbox needs Node 22 as sandbox/py/versions.json pins it (${version:-node failed}), $off"
  # Tier B (Python): Pyodide in Node under the seccomp launcher (docs/SANDBOX_DEPLOYMENT.md "Backend node"). Vendored
  # before the running check, so `up` after fixing ARP_PYODIDE_SOURCE restarts a sandbox that started without it.
  if [ "$sandbox_backend" = node ] && vendor_pyodide && grep -q "vendored into" "$state/pyodide.log"; then
    stop_one sandbox server.mjs
  fi
  alive sandbox server.mjs && return 0
  port_busy "$sandbox_port" && fail "port $sandbox_port (sandbox) is in use by another process, $off"
  cd "$root/sandbox"
  local python=${ARP_SANDBOX_PYTHON:-}
  nohup env -i PATH="$PATH" HOME="$HOME" ARP_API_URL="http://127.0.0.1:$port" ARP_SANDBOX_BACKEND="$sandbox_backend" \
    ${python:+ARP_SANDBOX_PYTHON="$python"} ARP_SANDBOX_PORT="$sandbox_port" \
    ARP_SANDBOX_SHARED_SECRET="$ARP_SANDBOX_SHARED_SECRET" node server.mjs >"$state/sandbox.log" 2>&1 &
  echo $! >"$state/sandbox.pid"
  for _ in $(seq 1 60); do
    curl -sf --noproxy '*' "$ARP_SANDBOX_URL/health" >/dev/null && return 0
    sleep 0.5  # first: right after the fork the child's command line is still this script's, so `alive` would say no
    alive sandbox server.mjs || break
  done
  stop_one sandbox server.mjs
  fail "the sandbox did not start, $off:" "$state/sandbox.log"
}

start_worker() {  # schedulers and the plan worker run only here (arp/worker/main.py), never in the API
  alive worker "arp worker run" && return 0
  cd "$root/backend"
  nohup python3 -m arp worker run >"$state/worker.log" 2>&1 &
  echo $! >"$state/worker.pid"
  sleep 1
  alive worker "arp worker run" || fail "the worker did not start:" "$state/worker.log"
}

case "${1:-}" in
  up)
    command -v curl >/dev/null || { echo "curl is not installed" >&2; exit 1; }
    required="ARP_LLM_MODEL ARP_LLM_VERIFIER_MODEL"
    [ -n "$pg_mode" ] || required="ARP_POSTGRES_DSN $required"
    [ "$(setting ARP_GEMINI_USE_VERTEX)" = "true" ] && required="$required ARP_GCP_PROJECT"
    missing=0
    for name in $required; do
      [ -n "$(setting "$name")" ] || { echo "$name is not set (environment or backend/.env)" >&2; missing=1; }
    done
    # Dev mode here would sign in anyone reaching port 8000 (spec showcase-login-origins); unset means dev.
    # Read as the app reads it (environment, then backend/.env, any spelling pydantic-settings accepts).
    auth_mode=$(cd "$root/backend" && python3 -c "from arp.config import Settings; print(Settings().auth_mode)") || true
    if [ "$auth_mode" != "local" ]; then
      echo "$mode_error" >&2
      missing=1
    fi
    [ "$missing" = 0 ] || exit 1
    if running && signs_in_without_token; then
      stop
      echo "$mode_error" >&2
      exit 1
    fi
    if ! running && port_busy "$port"; then
      echo "port $port is in use by another process" >&2
      exit 1
    fi
    [ -z "$pg_mode" ] || start_postgres
    secret=$(setting ARP_SANDBOX_SHARED_SECRET)
    if [ -z "$secret" ]; then  # local auth refuses to start without one (spec agent-semantic-layer-ontology D16)
      [ -s "$state/sandbox_secret" ] ||
        (umask 077 && python3 -c "import secrets; print(secrets.token_hex(24), end='')" >"$state/sandbox_secret")
      secret=$(cat "$state/sandbox_secret")
    fi
    export ARP_SANDBOX_SHARED_SECRET=$secret HF_HUB_OFFLINE=${HF_HUB_OFFLINE:-1}
    start_sandbox
    if running; then
      start_worker
      echo "already running (pid $(cat "$pidfile"))"
      exit 0
    fi
    cd "$root/backend"
    python3 -m arp db init-postgres >/dev/null || { stop; exit 1; }
    cd "$root/frontend"
    if [ -f dist/RELEASE ]; then  # a release build, unpacked from the release's arp-frontend-*.tar.gz
      head=$(git -C "$root" rev-parse HEAD 2>/dev/null || true)
      [ -z "$head" ] || grep -q "$head" dist/RELEASE ||
        echo "note: frontend/dist is the release build of $(head -1 dist/RELEASE), not of this checkout" >&2
    # Rebuild when there is no build, it is not the relative one-port build, or its inputs are newer.
    elif [ ! -f dist/index.html ] || ! grep -q '"\./assets/' dist/index.html ||
       [ -n "$(find src public index.html vite.config.ts package-lock.json -newer dist/index.html -print -quit)" ]; then
      if [ ! -d node_modules ] || [ package-lock.json -nt node_modules/.package-lock.json ]; then
        npm ci >"$state/npm.log" 2>&1 || { stop; echo "npm ci failed, see $state/npm.log" >&2; exit 1; }
      fi
      VITE_API_BASE=. npm run build >"$state/build.log" 2>&1 || { stop; echo "frontend build failed, see $state/build.log" >&2; exit 1; }
    fi
    cd "$root/backend"
    ARP_FRONTEND_DIST="$root/frontend/dist" nohup python3 -m uvicorn arp.api.main:app --host 0.0.0.0 --port "$port" >"$log" 2>&1 &
    echo $! >"$pidfile"
    for _ in $(seq 1 120); do
      if curl -sf --noproxy '*' "http://127.0.0.1:$port/api/health" >/dev/null; then
        if signs_in_without_token; then
          stop
          echo "$mode_error" >&2
          exit 1
        fi
        start_worker
        if [ -n "${JUPYTERHUB_SERVICE_PREFIX:-}" ]; then
          echo "${JUPYTERHUB_SERVICE_PREFIX%/}/proxy/$port/"
        else
          echo "http://localhost:$port/"
        fi
        exit 0
      fi
      sleep 1  # first, for the same reason as in start_sandbox
      running || break
    done
    stop
    echo "ARP did not start, see $log" >&2
    tail -5 "$log" >&2 || true
    exit 1
    ;;
  down)
    stop
    stop_postgres
    ;;
  check)
    cd "$root/backend"
    rc=0
    python3 -m arp preflight --base-url "http://127.0.0.1:$port" || rc=1
    if alive worker "arp worker run"; then echo "ok worker"; else echo "FAIL worker: not running (log: $state/worker.log)"; rc=1; fi
    if [ "$(setting ARP_LAUNCH_SANDBOX)" = off ]; then
      echo "skip sandbox"
    elif curl -sf --noproxy '*' "$ARP_SANDBOX_URL/health" >/dev/null; then
      echo "ok sandbox (backend $sandbox_backend)"
      sandbox_up=1
    else
      echo "FAIL sandbox: no answer at $ARP_SANDBOX_URL/health (log: $state/sandbox.log)"
      rc=1
    fi
    if [ "$(setting ARP_LAUNCH_SANDBOX)" != off ] && [ "$sandbox_backend" = node ]; then
      # the pinned Node (the proxy refuses another) and the seccomp launcher: a socket from Node under it must be EPERM
      if version=$(node_version); then echo "ok sandbox node $version"; else echo "FAIL sandbox node: $version"; rc=1; fi
      if command -v node >/dev/null; then
        wall=$(cd "$root/sandbox/py" && timeout 20 "${ARP_SANDBOX_PYTHON:-python3}" -I -S no_net.py "$(command -v node)" -e '
          require("net").connect(9, "127.0.0.1").on("error", (e) => console.log(e.code)).on("connect", () => console.log("CONNECTED"));' 2>&1 | tail -1) || true
        if [ "$wall" = EPERM ]; then echo "ok sandbox network filter"; else echo "FAIL sandbox network filter: ${wall:-no answer}"; rc=1; fi
      else
        echo "FAIL sandbox network filter: node not found"; rc=1
      fi
      # only the log of the sandbox that answers now: an old log can say ready for a sandbox that is gone
      tier=""
      [ -z "${sandbox_up:-}" ] || tier=$(grep -E "^tier python (ready|off)" "$state/sandbox.log" 2>/dev/null | tail -1)
      case "$tier" in
        "tier python ready"*) echo "ok sandbox python" ;;
        "") echo "FAIL sandbox python: ${sandbox_up:+not ready yet (log: $state/sandbox.log)}${sandbox_up:-the sandbox is not running}"; rc=1 ;;
        *"no vendored Pyodide"*) echo "FAIL sandbox python: no vendored Pyodide; set ARP_PYODIDE_SOURCE or import the demo package (pyodide in ~/.arp/pyodide/), then up"; rc=1 ;;
        *) echo "FAIL sandbox python: ${tier#tier python off: }"; rc=1 ;;
      esac
    fi
    HF_HUB_OFFLINE=1 python3 scripts/jupyter_models.py check || rc=1
    # Argus quality modes ask for Claude models; without an Anthropic key these two are what they get.
    if [ -z "$(setting ARP_ANTHROPIC_API_KEY)" ]; then
      fallback=$(setting ARP_GEMINI_FALLBACK_MODEL)
      fallback_verifier=$(setting ARP_GEMINI_FALLBACK_VERIFIER_MODEL)
      if [ -z "$fallback" ] || [ -z "$fallback_verifier" ]; then
        echo "warn gemini fallback: set ARP_GEMINI_FALLBACK_MODEL and ARP_GEMINI_FALLBACK_VERIFIER_MODEL, else Claude-model runs use a default model your gateway may not offer"
      elif [ "$fallback" = "$fallback_verifier" ]; then
        echo "warn gemini fallback: extractor and verifier are both $fallback; a different verifier model checks more"
      fi
    fi
    exit $rc
    ;;
  models)
    cd "$root/backend"
    exec env HF_HUB_OFFLINE=0 python3 scripts/jupyter_models.py fetch
    ;;
  users)
    file=$root/config/users.json
    if [ -e "$file" ]; then
      echo "$file exists already; edit it by hand or remove it first" >&2
      exit 1
    fi
    first=$(python3 -c "import secrets; print(secrets.token_hex(24))")
    second=$(python3 -c "import secrets; print(secrets.token_hex(24))")
    umask 077
    cat >"$file" <<JSON
{
  "users": [
    {"token": "$first", "user_id": "u_reviewer_1", "name": "First Reviewer", "role": "approver", "roles": ["snapshot_reader", "holdings_reader"]},
    {"token": "$second", "user_id": "u_reviewer_2", "name": "Second Reviewer", "role": "approver", "roles": ["snapshot_reader", "holdings_reader"]}
  ]
}
JSON
    echo "Wrote $file (names and roles can be edited there)."
    echo "Add to backend/.env, then run: $0 down && $0 up"
    echo "  ARP_AUTH_MODE=local"
    echo "  ARP_USERS_FILE=$file"
    echo "Sign in: Open ARP, click the round account button at the top right, paste a token into Access token:"
    echo "  First Reviewer:  $first"
    echo "  Second Reviewer: $second"
    echo "Use a private browser window (or Sign out) to act as the second reviewer."
    ;;
  *)
    echo "Usage: $0 up|down|check|users|models" >&2
    exit 2
    ;;
esac
