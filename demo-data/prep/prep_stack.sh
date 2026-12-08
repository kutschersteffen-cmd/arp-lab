#!/bin/bash
# Prep-only: start the API (:8000) and the worker with model calls answered by the `claude` CLI. From backend/.
#   bash ../demo-data/prep/prep_stack.sh up|down
set -euo pipefail
source "$(dirname "$0")/prep_env.sh"
logs=${ARP_DEMO_LOGS:-/home/user/demo-logs}; mkdir -p "$logs"
case "${1:-up}" in
  up)
    nohup python3 -c "import prep_patches, uvicorn; uvicorn.run('arp.api.main:app', host='127.0.0.1', port=8000)" \
      >"$logs/api.log" 2>&1 &
    nohup python3 -c "import prep_patches, runpy, sys; sys.argv=['arp','worker','run']; runpy.run_module('arp', run_name='__main__')" \
      >"$logs/worker.log" 2>&1 &
    for _ in $(seq 1 60); do curl -sf http://127.0.0.1:8000/api/health >/dev/null && echo "API up" && exit 0; sleep 1; done
    echo "API did not start"; tail -20 "$logs/api.log"; exit 1 ;;
  down) pkill -f "import prep_patches" || true ;;
esac
