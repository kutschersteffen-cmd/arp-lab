"""The sandbox proxy in the running stack (spec hardened-execution-sandbox, Slice 1): `e2e_stack.sh up` leaves the proxy
with a warm Python worker and no Docker (AC-53), and after `restart-api` the API still sends the secret the proxy holds
(AC-58). Only tier "python" runs (spec agent-catalog-python-code-mode AC-23 to AC-23b)."""

import os
import subprocess
from pathlib import Path

import httpx
import pytest

URL = os.environ.get("ARP_E2E_URL")
STATE = Path(os.environ.get("TMPDIR", "/tmp")) / "arp-e2e"  # e2e_stack.sh's
SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "e2e_stack.sh"
pytestmark = [
    pytest.mark.e2e,
    pytest.mark.skipif(not URL, reason="ARP_E2E_URL not set -- start backend/scripts/e2e_stack.sh"),
]


def _children(pid: int) -> list[str]:
    out = subprocess.run(["ps", "-o", "comm=", "--ppid", str(pid)], capture_output=True, text=True).stdout
    return out.split()


def _environ(pid: int) -> dict[str, str]:
    raw = Path(f"/proc/{pid}/environ").read_bytes().split(b"\0")
    return dict(item.decode().split("=", 1) for item in raw if b"=" in item)


def test_the_stack_script_uses_no_docker_and_the_proxy_answers():
    assert "docker" not in SCRIPT.read_text()
    assert httpx.get("http://127.0.0.1:8790/health").json() == {"ok": True}


def test_after_restart_api_the_api_sends_the_secret_the_proxy_holds():
    subprocess.run(["bash", str(SCRIPT), "restart-api"], check=True, timeout=180)
    api = int((STATE / "api.pid").read_text())
    secret = _environ(api)["ARP_SANDBOX_SHARED_SECRET"]
    assert secret == (STATE / "sandbox_secret").read_text()
    res = httpx.post("http://127.0.0.1:8790/execute", headers={"X-Sandbox-Secret": secret},
                     json={"code": "RESULT = 1", "tier": "python", "token": "t", "capabilities": []}, timeout=180)
    assert res.json() == {"status": "done", "result": 1, "error": None, "warnings": []}


def test_the_proxy_keeps_one_warm_deno_child():  # AC-53
    proxy = int((STATE / "sandbox.pid").read_text())
    args = subprocess.run(["ps", "-ww", "-o", "args=", "--ppid", str(proxy)], capture_output=True, text=True).stdout
    runners = [line for line in args.splitlines() if "runner.ts" in line and not line.endswith(" check")]
    assert len(runners) == 1  # the /check process, once started, runs no code and is not counted


def test_a_python_run_goes_through_the_proxy():
    secret = (STATE / "sandbox_secret").read_text()
    res = httpx.post("http://127.0.0.1:8790/execute", headers={"X-Sandbox-Secret": secret},
                     json={"code": "import numpy\nRESULT = float(numpy.float64(2.5))", "tier": "python", "token": "t",
                           "capabilities": []}, timeout=180)
    assert res.json() == {"status": "done", "result": 2.5, "error": None, "warnings": []}


def test_a_tier_other_than_python_is_refused_before_any_backend():  # AC-23, AC-23a, AC-23b
    secret = (STATE / "sandbox_secret").read_text()
    wrong = 'tier must be "python"'
    for body in ({"code": "RESULT = 1", "token": "t", "capabilities": []},
                 {"code": "RESULT = 1", "tier": "js", "token": "t", "capabilities": []}):
        res = httpx.post("http://127.0.0.1:8790/execute", headers={"X-Sandbox-Secret": secret}, json=body)
        assert (res.status_code, res.json()) == (200, {"status": "failed", "result": None, "error": wrong})
    res = httpx.post("http://127.0.0.1:8790/check", headers={"X-Sandbox-Secret": secret},
                     json={"code": "RESULT = 1", "tier": "js"})
    assert (res.status_code, res.json()) == (200, {"ok": False, "error": wrong})
    res = httpx.post("http://127.0.0.1:8790/execute", headers={"X-Sandbox-Secret": "wrong"}, json={"tier": "js"})
    assert res.status_code == 401
