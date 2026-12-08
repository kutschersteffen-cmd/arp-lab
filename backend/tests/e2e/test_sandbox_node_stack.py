"""The stack with the sandbox's `node` backend (spec hardened-execution-sandbox, Slice 4, AC-88): after
`ARP_SANDBOX_BACKEND=node e2e_stack.sh up` with no Deno, a Python exploration runs in Tier B, and `down` leaves no
proxy, runner.mjs or no_net.py process. Runs in CI's "Sandbox (node backend)" job; skips elsewhere. Calls
`down` itself, so it runs last and alone."""

import json
import os
import shutil
import subprocess
from pathlib import Path

import httpx
import pytest

URL = os.environ.get("ARP_E2E_URL")
STATE = Path(os.environ.get("TMPDIR", "/tmp")) / "arp-e2e"  # e2e_stack.sh's
SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "e2e_stack.sh"
STANDINS = os.environ.get("ARP_STANDINS_DIR")
pytestmark = [
    pytest.mark.e2e,
    pytest.mark.skipif(not URL or os.environ.get("ARP_SANDBOX_BACKEND") != "node" or not STANDINS,
                       reason="needs the stack from ARP_SANDBOX_BACKEND=node e2e_stack.sh up, with ARP_STANDINS_DIR"),
]


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


def test_a_python_exploration_runs_on_the_node_backend_and_down_leaves_no_worker():
    assert shutil.which("deno") is None
    question = "node backend smoke"
    (Path(STANDINS) / "explore.json").write_text(json.dumps({question: [{"code": 'RESULT = "ok"'}]}))
    res = httpx.post("http://127.0.0.1:8000/api/agent/explorations", json={"question": question, "tier": "python"},
                     timeout=240)
    assert res.status_code == 200, res.text
    body = res.json()
    assert (body["status"], body["result"], body["error"]) == ("done", "ok", None)

    proxy = int((STATE / "sandbox.pid").read_text())
    subprocess.run(["bash", str(SCRIPT), "down"], check=True, timeout=60)
    assert not _alive(proxy)
    args = subprocess.run(["ps", "-ww", "-eo", "args="], capture_output=True, text=True, check=True).stdout
    left = [line for line in args.splitlines() if any(name in line for name in ("runner.mjs", "no_net.py"))]
    assert left == []
