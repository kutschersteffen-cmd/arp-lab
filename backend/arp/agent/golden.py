"""Exploration golden set (spec agent-panel-code-mode AC-51): real-model code for each question, run in the real
`sandbox/` service; a case passes when the run is `done`, called every expected capability at least once and, when
the case has `expect`, its result holds the expected numbers and texts (spec code-mode-eval)."""
from __future__ import annotations

import json
import os
import re
import shutil
import socket
import subprocess
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlparse

import httpx

from arp.agent.explorations import run_question
from arp.config import Settings
from arp.core.auth import Principal
from arp.platform.llm.base import LLMClient

SANDBOX_DIR = Path(__file__).resolve().parents[3] / "sandbox"
PRINCIPAL = Principal(user_id="golden", name="golden", role="analyst", roles=["holdings_reader"])
_NUMBER = re.compile(r"(?<!\d)-?\d+(?:\.\d+)?")


def load_cases(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


async def run_case(settings: Settings, llm: LLMClient, case: dict) -> str | None:
    """None when the case passes; else why not."""
    try:
        _code, _model, _cost, run = await run_question(settings, case["question"], PRINCIPAL, llm=llm)
    except Exception as exc:  # noqa: BLE001 - a failed call fails the case, not the run
        return f"model call failed: {type(exc).__name__}: {exc}"
    if run["status"] != "done":
        return f"{run['status']}: {run['error']}"
    called = {c["capability_id"] for c in run["tool_calls"]}
    missing = [c for c in case["expected_capabilities"] if c not in called]
    if missing:
        return f"did not call {', '.join(missing)}"
    return check_result(run["result"], case.get("expect") or {})


def _numbers(value) -> list[float]:
    """Every number in the result, including those written inside strings ("38.2%", "1,234.5")."""
    if isinstance(value, bool) or value is None:
        return []
    if isinstance(value, int | float):
        return [float(value)]
    if isinstance(value, str):
        return [float(n) for n in _NUMBER.findall(re.sub(r"(?<=\d),(?=\d{3}\b)", "", value))]
    items = value.values() if isinstance(value, dict) else value if isinstance(value, list) else []
    return [n for v in items for n in _numbers(v)]


def check_result(result, expect: dict) -> str | None:
    """None when the result holds every expected number (within `tol`, default 0.5 % or 0.05), every text (a list
    means any one of them; case ignored) and the `order` texts in that order of first appearance; else what is missing."""
    found = _numbers(result)
    text = json.dumps(result, ensure_ascii=False, default=str).casefold()
    for want in expect.get("numbers", []):
        value, tol = (want["value"], want["tol"]) if isinstance(want, dict) else (want, max(abs(want) * 0.005, 0.05))
        if not any(abs(n - value) <= tol for n in found):
            return f"result lacks the number {value}"
    for want in expect.get("texts", []):
        options = want if isinstance(want, list) else [want]
        if not any(o.casefold() in text for o in options):
            return f"result lacks the text {' or '.join(options)}"
    positions = [text.find(t.casefold()) for t in expect.get("order", [])]
    if -1 in positions or positions != sorted(positions):
        return f"result does not list {', '.join(expect['order'])} in that order"
    return None


def _answers(url: str) -> bool:
    try:
        return httpx.get(f"{url.rstrip('/')}/health", timeout=2).status_code == 200
    except httpx.HTTPError:
        return False


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _wait(url: str, what: str, seconds: float = 60) -> None:
    end = time.monotonic() + seconds
    while not _answers(url):
        if time.monotonic() > end:
            raise RuntimeError(f"{what} did not start at {url}")
        time.sleep(0.2)


@contextmanager
def tool_route() -> Iterator[str]:
    """Serves the sandbox tool route from this process, where the execution tokens are minted; yields its origin."""
    import uvicorn
    from fastapi import FastAPI

    from arp.agent import tool_router

    app = FastAPI()
    app.include_router(tool_router.router)
    app.get("/health")(lambda: {"ok": True})
    port = _free_port()
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    origin = f"http://127.0.0.1:{port}"
    try:
        _wait(origin, "the tool route")
        yield origin
    finally:
        server.should_exit = True
        thread.join(10)


@contextmanager
def sandbox_service(settings: Settings, api_origin: str) -> Iterator[None]:
    """Starts `sandbox/` on ARP_SANDBOX_URL's port, calling `api_origin`, unless something already answers there. A
    sandbox that already answers sends its tool calls to its own ARP_API_URL, so it must be the one that serves this
    process's tokens; stop it to let this command start its own."""
    if _answers(settings.sandbox_url):
        yield
        return
    if shutil.which("node") is None:
        raise RuntimeError(f"nothing answers at {settings.sandbox_url} and node is not installed to start sandbox/")
    port = urlparse(settings.sandbox_url).port or 8790
    # An empty environment apart from PATH and HOME, as e2e_stack.sh starts it, so no secret reaches the Pyodide
    # download or the service. The node backend, because the golden job has Node and no Deno.
    env = {"PATH": os.environ.get("PATH", ""), "HOME": os.environ.get("HOME", ""), "ARP_API_URL": api_origin,
           "ARP_SANDBOX_PORT": str(port), "ARP_SANDBOX_BACKEND": "node"}
    if settings.sandbox_shared_secret:  # the same secret the API sends as X-Sandbox-Secret
        env["ARP_SANDBOX_SHARED_SECRET"] = settings.sandbox_shared_secret
    subprocess.run(["node", "fetch_pyodide.mjs"], cwd=SANDBOX_DIR / "py", env=env, check=True, capture_output=True)
    proc = subprocess.Popen(["node", "server.mjs"], cwd=SANDBOX_DIR, env=env, stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL)
    try:
        _wait(settings.sandbox_url, "sandbox/")
        yield
    finally:
        proc.terminate()
        proc.wait(10)
