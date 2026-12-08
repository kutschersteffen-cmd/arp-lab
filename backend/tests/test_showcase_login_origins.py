"""The showcase runs with real sign-in (spec showcase-login-origins)."""

import json
import os
import re
import shutil
import socket
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from arp.api.deps import get_run_store, settings_dep
from arp.api.main import app as real_app
from arp.config import Settings
from arp.db.runs import RunStore

REPO = Path(__file__).resolve().parents[2]
SPECS = REPO / "docs" / "superpowers" / "specs"
OLD_LINES = {"dev_trusted_networks": ["0.0.0.0/0"], "allowed_origins": ["*"]}
EVIL = {"Origin": "https://evil.example"}


@pytest.fixture
def showcase_local(tmp_path, pg):
    """The real app under the Showcase-local settings plus `extra`, called from `host`."""
    users = tmp_path / "users.json"
    users.write_text(json.dumps({"users": [
        {"token": "tok_presenter", "user_id": "u_presenter", "name": "Presenter", "role": "approver"}]}))

    def make(host, **extra):
        real_app.dependency_overrides.clear()
        real_app.dependency_overrides[settings_dep] = lambda: Settings(
            auth_mode="local", users_file=users, trusted_hosts=["*"], runs_dir=tmp_path / "runs", **extra
        )
        real_app.dependency_overrides[get_run_store] = lambda: RunStore(pg, tmp_path / "runs")
        return TestClient(real_app, client=(host, 5000))

    yield make
    real_app.dependency_overrides.clear()


def test_foreign_origin_cannot_mutate(showcase_local):  # AC-1
    r = showcase_local("10.1.2.3", **OLD_LINES).post("/api/runs/ac1_none/resume", headers=EVIL)
    assert (r.status_code, r.headers["WWW-Authenticate"]) == (401, "Bearer")


def test_foreign_origin_cannot_read(showcase_local):  # AC-2
    r = showcase_local("10.1.2.3", **OLD_LINES).get("/api/runs", headers=EVIL)
    assert r.status_code == 401


@pytest.mark.parametrize(("host", "run"), [("127.0.0.1", "ac3_none"), ("10.1.2.3", "ac11_none")])  # AC-3, AC-11
def test_no_token_no_origin_cannot_mutate(showcase_local, host, run):
    assert showcase_local(host, **OLD_LINES).post(f"/api/runs/{run}/resume").status_code == 401


def test_presenter_token_reaches_route_from_the_hub(showcase_local):  # AC-4
    r = showcase_local("10.1.2.3").post(
        "/api/runs/ac4_none/resume",
        headers={"Origin": "https://hub.example", "Authorization": "Bearer tok_presenter"},
    )
    assert (r.status_code, r.json()["detail"]) == (404, "Run not found")


def section(text, heading):
    return text.split(f"\n{heading}\n", 1)[1].split("\n## ", 1)[0]


def jupyter_section():
    return section((REPO / "docs" / "INSTALLATION.md").read_text(), "## Corporate Jupyter (Vertex)")


def test_guide_uses_local_sign_in():  # AC-8
    text = jupyter_section()
    ini = text.split("```ini\n", 1)[1].split("```", 1)[0]
    assert "ARP_AUTH_MODE=local" in ini and "ARP_USERS_FILE" in ini
    for gone in ("ARP_AUTH_MODE=dev", "ARP_DEV_TRUSTED_NETWORKS", "ARP_ALLOWED_ORIGINS"):
        assert gone not in ini, gone
    assert "scripts/launch_jupyter.sh users" in text


def plain(text):
    return re.sub(r"\s+", " ", text.replace("*", "").replace("_", ""))


def test_guide_and_readme_warn_against_dev_with_any_origin():  # AC-12
    warning = plain('Never combine `ARP_AUTH_MODE=dev` with `ARP_ALLOWED_ORIGINS=["*"]`: `"*"` lets any website '
                    "open in the same browser act as the dev approver.")
    readme = (REPO / "README.md").read_text()
    assert warning in plain(jupyter_section())
    # spec signin-headers-containers: the README now says the API refuses this combination
    assert plain('The API refuses to start with `ARP_AUTH_MODE=dev` and `"*"` in `ARP_ALLOWED_ORIGINS`: `"*"` would '
                 "let any website open in the same browser act as the dev approver.") in plain(readme)
    assert "another website cannot" not in readme


def assert_run_book(text):
    assert text.index("scripts/launch_jupyter.sh users") < text.index("scripts/launch_jupyter.sh up")
    loader = [line for line in text.splitlines() if "load_showcase_pack.py" in line]
    assert loader and all("ARP_SHOWCASE_TOKEN=" in line for line in loader), loader


def test_run_sheet_signs_in_before_up():  # AC-9
    assert_run_book(section((REPO / "demo" / "showcase" / "RUN_SHEET.md").read_text(), "## Day before"))


def test_showcase_readme_signs_in_before_up():  # AC-13
    assert_run_book((REPO / "demo" / "showcase" / "README.md").read_text())


def row(text, row_id):
    line = next(line for line in text.splitlines() if line.startswith(f"| {row_id} |"))
    return [cell.strip() for cell in line.strip("|").split(" | ")]


def test_voting_spec_retires_showcase_wording():  # AC-10
    text = (SPECS / "2026-11-15-voting-api-login.md").read_text()
    given = row(text, "AC-10")[1]
    assert "showcase-login-origins" in given and "the bank JupyterLab settings" not in given
    must_not_change = next(line for line in text.splitlines() if line.startswith("Must not change"))
    assert "AC-10" not in must_not_change


def test_launch_spec_rows_need_local_env():  # AC-14
    text = (SPECS / "2026-11-11-bank-jupyter-launch-design.md").read_text()
    given = row(text, "AC-11a")[1]
    assert "ARP_AUTH_MODE=local" in given and "showcase-login-origins" in given
    assert "AC-11a" in row(text, "AC-18")[1] and "AC-11a" in row(text, "AC-31")[1]


def test_users_prints_local_env_lines(tmp_path):  # AC-15
    copy = tmp_path / "repo"
    (copy / "scripts").mkdir(parents=True)
    (copy / "config").mkdir()
    shutil.copy(REPO / "scripts" / "launch_jupyter.sh", copy / "scripts")
    r = subprocess.run(["bash", str(copy / "scripts" / "launch_jupyter.sh"), "users"], capture_output=True,
                       text=True, env={**os.environ, "TMPDIR": str(tmp_path)})
    assert r.returncode == 0, r.stderr
    lines = r.stdout.splitlines()
    assert "  ARP_AUTH_MODE=local" in lines
    assert f"  ARP_USERS_FILE={copy}/config/users.json" in lines


STUB = """import http.server, pathlib, sys
port, me = int(sys.argv[sys.argv.index("--port") + 1]), pathlib.Path(sys.argv[1])
class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200 if self.path == "/api/health" else int(me.read_text()))
        self.end_headers()
    def log_message(self, *a):
        pass
http.server.HTTPServer(("127.0.0.1", port), H).serve_forever()
"""


SANDBOX_STUB = """import http.server, os
class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200 if self.path == "/health" else 404)
        self.end_headers()
    def log_message(self, *a):
        pass
http.server.HTTPServer(("127.0.0.1", int(os.environ["ARP_SANDBOX_PORT"])), H).serve_forever()
"""


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
def launcher(tmp_path):
    """A repo copy whose `up` runs stubs instead of uvicorn, the worker, npm and the sandbox; `me` holds the API stub's
    /api/me status, `npm_calls` every npm command line."""
    copy = tmp_path / "repo"
    for d in ("scripts", "backend", "frontend/dist", "sandbox/node_modules", "sandbox/py", "bin"):
        (copy / d).mkdir(parents=True)
    shutil.copy(REPO / "scripts" / "launch_jupyter.sh", copy / "scripts")
    (copy / "frontend" / "dist" / "index.html").write_text('<script src="./assets/x.js"></script>')
    me = tmp_path / "me_status"
    me.write_text("401")
    (tmp_path / "stub.py").write_text(STUB)
    (tmp_path / "sandbox_stub.py").write_text(SANDBOX_STUB)
    shim = copy / "bin" / "python3"  # stands in for the database init, uvicorn and the worker
    shim.write_text(f'#!/bin/bash\ncase "$*" in\n  "-m arp db init-postgres") exit 0 ;;\n'
                    f'  "-m uvicorn "*) exec {sys.executable} {tmp_path / "stub.py"} {me} "$@" ;;\n'
                    f'  "-m arp worker run") exec {sys.executable} -c "import time; time.sleep(600)" "$@" ;;\nesac\n'
                    f'exec {sys.executable} "$@"\n')
    node = copy / "bin" / "node"  # the version check passes; server.mjs is a stub answering /health
    node.write_text(f'#!/bin/bash\ncase "$1" in\n  -e) echo 22.99.0; exit 0 ;;\n'
                    f'  server.mjs) exec {sys.executable} {tmp_path / "sandbox_stub.py"} server.mjs ;;\nesac\nexit 1\n')
    npm_calls = tmp_path / "npm_calls"
    npm = copy / "bin" / "npm"
    npm.write_text(f'#!/bin/bash\necho "$PWD $*" >>{npm_calls}\n')
    for f in (shim, node, npm):
        f.chmod(0o755)
    port = _free_port()
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("ARP_")}
    env.update(PATH=f"{copy / 'bin'}:{env['PATH']}", TMPDIR=str(tmp_path), ARP_LAUNCH_PORT=str(port),
               ARP_LAUNCH_SANDBOX_PORT=str(_free_port()), ARP_POSTGRES_DSN="x", ARP_LLM_MODEL="m",
               ARP_LLM_VERIFIER_MODEL="m")

    def launch(cmd, **extra):
        return subprocess.run(["bash", str(copy / "scripts" / "launch_jupyter.sh"), cmd], capture_output=True,
                              text=True, env={**env, **extra}, timeout=60)

    def serving():
        with socket.socket() as s:
            return s.connect_ex(("127.0.0.1", port)) == 0

    yield SimpleNamespace(launch=launch, serving=serving, me=me, env_file=copy / "backend" / ".env", port=port,
                          copy=copy, npm_calls=npm_calls)
    launch("down")


REFUSAL = "ARP_AUTH_MODE must be local for this launch"


def test_up_refuses_a_live_server_that_signs_in_without_token(launcher):  # code + security review of #569
    """`up` asks the running app: /api/me without a token must be 401, after start and when already running."""
    local = {"ARP_AUTH_MODE": "local"}
    launcher.me.write_text("200")  # a server in dev mode, whatever the settings said
    r = launcher.launch("up", **local)
    assert (r.returncode, REFUSAL in r.stderr, launcher.serving()) == (1, True, False), r
    launcher.me.write_text("401")  # local mode
    r = launcher.launch("up", **local)
    assert (r.returncode, r.stdout) == (0, f"http://localhost:{launcher.port}/\n"), r
    launcher.me.write_text("200")  # the running server signs in without a token
    r = launcher.launch("up", **local)
    assert (r.returncode, REFUSAL in r.stderr, launcher.serving()) == (1, True, False), r


@pytest.mark.parametrize(("env_file", "environ", "starts"), [
    ("ARP_AUTH_MODE=local\nexport ARP_AUTH_MODE=dev\n", {}, False),
    ("ARP_AUTH_MODE=local\nARP_AUTH_MODE = dev\n", {}, False),
    ("ARP_AUTH_MODE=local\n ARP_AUTH_MODE=dev\n", {}, False),
    ("ARP_AUTH_MODE=local\narp_auth_mode=dev\n", {}, False),
    ("ARP_AUTH_MODE=local\n", {"arp_auth_mode": "dev"}, False),
    ("ARP_AUTH_MODE=local # comment\n", {}, True),
    ("export ARP_AUTH_MODE=local\r\n", {}, True),
    ("ARP_AUTH_MODE=dev\nARP_AUTH_MODE=local\n", {}, True),
])
def test_up_reads_auth_mode_as_the_app_does(launcher, env_file, environ, starts):  # code + security review of #569
    launcher.env_file.write_text(env_file)
    r = launcher.launch("up", **environ)
    assert (r.returncode == 0, REFUSAL in r.stderr) == (starts, not starts), r


def _server_env(launcher, tmp_path, name: str = "api") -> dict[str, str]:
    pid = (tmp_path / "arp-jupyter" / f"{name}.pid").read_text().strip()
    raw = Path(f"/proc/{pid}/environ").read_bytes().split(b"\0")
    return dict(item.decode().split("=", 1) for item in raw if b"=" in item)


def test_up_gives_the_api_a_sandbox_secret(launcher, tmp_path):  # agent-semantic-layer-ontology AC-50
    """Local auth needs ARP_SANDBOX_SHARED_SECRET: `up` makes one when none is set and keeps it across restarts."""
    r = launcher.launch("up", ARP_AUTH_MODE="local")
    assert r.returncode == 0, r
    secret = _server_env(launcher, tmp_path)["ARP_SANDBOX_SHARED_SECRET"]
    assert len(secret) == 48 and (tmp_path / "arp-jupyter" / "sandbox_secret").read_text() == secret
    launcher.launch("down")
    assert launcher.launch("up", ARP_AUTH_MODE="local").returncode == 0
    assert _server_env(launcher, tmp_path)["ARP_SANDBOX_SHARED_SECRET"] == secret
    launcher.launch("down")
    assert launcher.launch("up", ARP_AUTH_MODE="local", ARP_SANDBOX_SHARED_SECRET="mine").returncode == 0
    assert _server_env(launcher, tmp_path)["ARP_SANDBOX_SHARED_SECRET"] == "mine"


def _alive(tmp_path, name: str) -> bool:
    pidfile = tmp_path / "arp-jupyter" / f"{name}.pid"
    return pidfile.exists() and Path(f"/proc/{pidfile.read_text().strip()}").exists()


def test_up_starts_worker_and_sandbox_with_the_api_secret(launcher, tmp_path):  # WP3: one command starts the stack
    r = launcher.launch("up", ARP_AUTH_MODE="local")
    assert r.returncode == 0, r
    api, worker, sandbox = (_server_env(launcher, tmp_path, n) for n in ("api", "worker", "sandbox"))
    secret = api["ARP_SANDBOX_SHARED_SECRET"]
    assert worker["ARP_SANDBOX_SHARED_SECRET"] == sandbox["ARP_SANDBOX_SHARED_SECRET"] == secret
    assert api["ARP_SANDBOX_URL"] == worker["ARP_SANDBOX_URL"] == f"http://127.0.0.1:{sandbox['ARP_SANDBOX_PORT']}"
    assert sandbox["ARP_API_URL"] == f"http://127.0.0.1:{launcher.port}"
    assert sandbox["ARP_SANDBOX_BACKEND"] == "node"  # the corporate workspace has Node 22 and no Deno
    assert api["HF_HUB_OFFLINE"] == worker["HF_HUB_OFFLINE"] == "1"
    # the sandbox gets an empty environment apart from what it needs: not the database DSN, not the model settings
    assert sorted(k for k in sandbox if k.startswith("ARP_")) == [
        "ARP_API_URL", "ARP_SANDBOX_BACKEND", "ARP_SANDBOX_PORT", "ARP_SANDBOX_SHARED_SECRET"]
    r = launcher.launch("up", ARP_AUTH_MODE="local")
    assert r.returncode == 0 and r.stdout.startswith("already running"), r
    assert launcher.launch("down").returncode == 0
    assert not any(_alive(tmp_path, n) for n in ("api", "worker", "sandbox"))


def test_up_stops_when_the_sandbox_cannot_start(launcher, tmp_path):
    (launcher.copy / "bin" / "node").write_text("#!/bin/bash\nexit 1\n")  # Node older than 22, or none
    r = launcher.launch("up", ARP_AUTH_MODE="local")
    assert (r.returncode, "Node 22" in r.stderr, launcher.serving()) == (1, True, False), r
    r = launcher.launch("up", ARP_AUTH_MODE="local", ARP_LAUNCH_SANDBOX="off")
    assert r.returncode == 0 and not _alive(tmp_path, "sandbox"), r


def test_up_keeps_a_release_build(launcher):
    """A frontend/dist with a RELEASE file came from the release archive: never rebuilt, so npm is not needed."""
    dist = launcher.copy / "frontend" / "dist"
    (dist / "RELEASE").write_text("v9.9.9\nabc\n")
    (launcher.copy / "frontend" / "src").mkdir()
    (launcher.copy / "frontend" / "src" / "main.tsx").write_text("newer than the build")
    r = launcher.launch("up", ARP_AUTH_MODE="local")
    assert r.returncode == 0, r
    calls = launcher.npm_calls.read_text() if launcher.npm_calls.exists() else ""  # sandbox/ no longer runs npm
    assert "frontend" not in calls


def test_up_rejects_an_unknown_postgres_mode(launcher):
    r = launcher.launch("up", ARP_AUTH_MODE="local", ARP_LAUNCH_POSTGRES="docker")
    assert (r.returncode, "ARP_LAUNCH_POSTGRES must be conda, pgserver or unset" in r.stderr) == (2, True), r
