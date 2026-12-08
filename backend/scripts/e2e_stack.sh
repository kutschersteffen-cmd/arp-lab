#!/bin/bash
# Slim app stack for browser tests and the evaluator agent: the API on :8000, the built frontend
# on :5173 (the default CORS origin) and the exploration sandbox on :8790, with demo data seeded, against Postgres
# (the system of record).
# No OpenSearch, MinIO or Superset. Auth runs in its default dev mode, so local requests are signed in.
# Postgres: the CI service, or `bash .claude/hooks/ensure-deps.sh postgres` in a cloud session.
#
#   bash backend/scripts/e2e_stack.sh up     # prints ARP_E2E_URL=... once both answer
#   bash backend/scripts/e2e_stack.sh restart-api  # restarts only the API; returns once /api/health answers
#   bash backend/scripts/e2e_stack.sh down
#
# shortcut: writes demo data into the repo's default data dirs (gitignored); give each run its own
# ARP_*_dir settings if parallel runs ever need isolation.
set -euo pipefail
export ARP_POSTGRES_DSN=${ARP_POSTGRES_DSN:-postgresql+psycopg://arp:arp@localhost:5432/arp_test}
root=$(cd "$(dirname "$0")/../.." && pwd)
# Bearer tokens t_analyst1, t_approver1, t_approver2 sign in as those users even in dev mode (spec transition-intel-workbench D25).
export ARP_USERS_FILE=${ARP_USERS_FILE:-$root/config/users.e2e.json}
state=${TMPDIR:-/tmp}/arp-e2e
mkdir -p "$state"
# Test stand-ins (arp/standins.py): absolute, since the API resolves it from backend/.
[ -n "${ARP_STANDINS_DIR:-}" ] && ARP_STANDINS_DIR=$(realpath -m "$ARP_STANDINS_DIR") && mkdir -p "$ARP_STANDINS_DIR" && export ARP_STANDINS_DIR

wait_for() {  # wait_for URL NAME LOG
  for _ in $(seq 1 60); do curl -sf "$1" >/dev/null && return 0; sleep 1; done
  echo "$2 did not answer at $1; last log lines:" >&2
  tail -20 "$3" >&2
  return 1
}

start_api() {  # from backend/, with the environment exported above plus the sandbox secret `up` wrote
  if [ -z "${ARP_SANDBOX_SHARED_SECRET:-}" ] && [ -f "$state/sandbox_secret" ]; then
    export ARP_SANDBOX_SHARED_SECRET=$(cat "$state/sandbox_secret")
  fi
  nohup uvicorn arp.api.main:app --host 127.0.0.1 --port 8000 >"$state/api.log" 2>&1 &
  echo $! >"$state/api.pid"
}

start_sandbox() {  # the sandbox proxy (sandbox/server.mjs, :8790): an empty environment apart from PATH, HOME, its backend
  # (ARP_SANDBOX_BACKEND: deno, or node for hosts without Deno), ARP_SANDBOX_PYTHON when set, and its own shared secret.
  # It starts its warm Pyodide worker itself; no Docker, no npm dependencies.
  cd "$root/sandbox"
  nohup env -i PATH="$PATH" HOME="$HOME" ARP_API_URL=http://127.0.0.1:8000 ARP_SANDBOX_BACKEND="${ARP_SANDBOX_BACKEND:-deno}" \
    ${ARP_SANDBOX_PYTHON:+ARP_SANDBOX_PYTHON="$ARP_SANDBOX_PYTHON"} ARP_SANDBOX_SHARED_SECRET="$(cat "$state/sandbox_secret")" node server.mjs >"$state/sandbox.log" 2>&1 &
  echo $! >"$state/sandbox.pid"
}

case "${1:-up}" in
  up)
    if [ "${ARP_SANDBOX_BACKEND:-deno}" = node ]; then
      # Backend node (no Deno): Tier B runs Pyodide under Node 22 behind sandbox/py/no_net.py.
      (cd "$root/sandbox/py" && node fetch_pyodide.mjs >"$state/fetch-pyodide.log" 2>&1) \
        || { echo "node fetch_pyodide.mjs failed; last log lines:" >&2; tail -20 "$state/fetch-pyodide.log" >&2; exit 1; }
    else
      # Tier B of the sandbox runs Python in Pyodide under Deno; the pinned version is in sandbox/py/versions.json.
      if ! deno --version 2>/dev/null | grep -q '^deno 2\.'; then
        echo "deno 2.x is required for the sandbox (ARP_SANDBOX_BACKEND=deno)" >&2
        exit 1
      fi
      (cd "$root/sandbox/py" && deno task fetch-pyodide >"$state/fetch-pyodide.log" 2>&1) \
        || { echo "deno task fetch-pyodide failed; last log lines:" >&2; tail -20 "$state/fetch-pyodide.log" >&2; exit 1; }
    fi
    # A fresh random secret per run for the API and the sandbox (X-Sandbox-Secret); restart-api reuses it.
    (umask 077 && printf %s "${ARP_SANDBOX_SHARED_SECRET:-$(head -c 24 /dev/urandom | od -An -tx1 | tr -d ' \n')}" \
      >"$state/sandbox_secret")
    start_sandbox
    cd "$root/backend"
    arp db init-postgres >/dev/null
    arp portfolio seed-demo >/dev/null
    start_api
    cd "$root/frontend"
    node_modules/.bin/vite build >"$state/build.log" 2>&1
    nohup node_modules/.bin/vite preview --host localhost --port 5173 --strictPort >"$state/web.log" 2>&1 &
    echo $! >"$state/web.pid"
    wait_for http://127.0.0.1:8000/api/health API "$state/api.log"
    wait_for http://localhost:5173/ Frontend "$state/web.log"
    wait_for http://127.0.0.1:8790/health Sandbox "$state/sandbox.log"
    echo "ARP_E2E_URL=http://localhost:5173"
    ;;
  restart-api)  # no seeding, no frontend build; vite preview keeps running. Start-up waits up to 60 s for the observation fill
    if [ -f "$state/api.pid" ]; then
      pid=$(cat "$state/api.pid")
      kill "$pid" 2>/dev/null || true
      while kill -0 "$pid" 2>/dev/null; do sleep 0.1; done
    fi
    if curl -sf http://127.0.0.1:8000/api/health >/dev/null; then  # else the new API cannot bind and health answers from the old one
      echo "An API this script did not start ($state/api.pid) still answers on :8000; stop it first" >&2
      exit 1
    fi
    cd "$root/backend"
    start_api
    for _ in $(seq 1 1200); do curl -sf http://127.0.0.1:8000/api/health >/dev/null && exit 0; sleep 0.1; done
    echo "API did not answer at http://127.0.0.1:8000/api/health; last log lines:" >&2
    tail -20 "$state/api.log" >&2
    exit 1
    ;;
  down)
    for p in api web sandbox; do
      [ -f "$state/$p.pid" ] && kill "$(cat "$state/$p.pid")" 2>/dev/null || true
    done
    # The proxy stops its workers on SIGTERM; wait until it has exited, so none of them is left running.
    if [ -f "$state/sandbox.pid" ]; then
      pid=$(cat "$state/sandbox.pid")
      for _ in $(seq 1 50); do kill -0 "$pid" 2>/dev/null || break; sleep 0.1; done
    fi
    rm -f "$state"/{api,web,sandbox}.pid
    ;;
  *) echo "Usage: $0 up|restart-api|down" >&2; exit 2 ;;
esac
