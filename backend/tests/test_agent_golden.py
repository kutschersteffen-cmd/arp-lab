"""The exploration golden runner and `arp agent golden` without a model or a sandbox (spec agent-panel-code-mode
AC-51). The real-model run is the golden-set workflow."""
from __future__ import annotations

import json
from contextlib import contextmanager
from pathlib import Path

import httpx
import pytest
from typer.testing import CliRunner

from arp.agent import golden
from arp.config import Settings


def test_load_cases_skips_blank_lines(tmp_path):
    path = tmp_path / "cases.jsonl"
    path.write_text('{"id": "a"}\n\n{"id": "b"}\n')
    assert golden.load_cases(path) == [{"id": "a"}, {"id": "b"}]


def test_a_model_error_fails_the_case(monkeypatch):
    import asyncio

    async def boom(*args, **kwargs):
        raise ValueError("no key")

    monkeypatch.setattr(golden, "run_question", boom)
    why = asyncio.run(golden.run_case(None, None, {"question": "q", "expected_capabilities": []}))
    assert why == "model call failed: ValueError: no key"


def test_tool_route_serves_the_sandbox_tools_from_this_process():
    with golden.tool_route() as origin:
        assert httpx.get(f"{origin}/health").json() == {"ok": True}
        res = httpx.post(f"{origin}/api/sandbox/tools/resolve_entities", json={})
        assert res.status_code == 401  # no execution token
    assert not golden._answers(origin)


def test_an_answering_sandbox_is_used_as_it_is(monkeypatch):
    monkeypatch.setattr(golden.subprocess, "Popen", lambda *a, **k: pytest.fail("started a second sandbox"))
    with golden.tool_route() as origin, golden.sandbox_service(Settings(sandbox_url=origin), "http://unused"):
        pass


def test_no_node_and_no_sandbox_is_an_error(monkeypatch):
    monkeypatch.setattr(golden, "_answers", lambda url: False)
    monkeypatch.setattr(golden.shutil, "which", lambda name: None)
    with pytest.raises(RuntimeError, match="node is not installed"), \
            golden.sandbox_service(Settings(sandbox_url="http://127.0.0.1:9"), "http://api"):
        pass


def test_starts_the_sandbox_with_an_empty_environment(monkeypatch, tmp_path):
    ran, started = [], {}

    class Proc:
        def terminate(self):
            started["terminated"] = True

        def wait(self, timeout):
            return 0

    def popen(cmd, cwd, env, **kwargs):
        started.update(cmd=cmd, cwd=cwd, env=env)
        return Proc()

    monkeypatch.setattr(golden, "SANDBOX_DIR", tmp_path)
    monkeypatch.setattr(golden, "_answers", lambda url: False)
    monkeypatch.setattr(golden, "_wait", lambda url, what: None)
    monkeypatch.setattr(golden.shutil, "which", lambda name: "/bin/node")
    monkeypatch.setattr(golden.subprocess, "run", lambda cmd, env, **kw: ran.append((cmd, set(env))))
    monkeypatch.setattr(golden.subprocess, "Popen", popen)
    monkeypatch.setenv("ARP_ANTHROPIC_API_KEY", "secret")
    with golden.sandbox_service(Settings(sandbox_url="http://127.0.0.1:8799"), "http://127.0.0.1:5555"):
        assert started["cmd"] == ["node", "server.mjs"]
    stripped = {"PATH", "HOME", "ARP_API_URL", "ARP_SANDBOX_PORT", "ARP_SANDBOX_BACKEND"}  # no ARP_ANTHROPIC_API_KEY
    assert ran == [(["node", "fetch_pyodide.mjs"], stripped)]  # the node backend: the golden job has Node, not Deno
    assert (started["env"]["ARP_SANDBOX_BACKEND"], set(started["env"])) == ("node", stripped)
    assert (started["env"]["ARP_API_URL"], started["env"]["ARP_SANDBOX_PORT"]) == ("http://127.0.0.1:5555", "8799")
    assert started["terminated"]


def test_wait_gives_up(monkeypatch):
    monkeypatch.setattr(golden, "_answers", lambda url: False)
    with pytest.raises(RuntimeError, match="sandbox/ did not start at http://x"):
        golden._wait("http://x", "sandbox/", seconds=0)


@pytest.mark.parametrize(("fails", "code"), [(2, 0), (3, 1)])
def test_cli_prints_each_case_and_gates_on_min_pass(monkeypatch, tmp_path, fails, code):
    from arp.cli import agent as cli
    from arp.llm import factory

    cases = tmp_path / "explore.jsonl"
    cases.write_text("\n".join(json.dumps({"id": f"c{i}", "question": f"q{i}", "expected_capabilities": []})
                               for i in range(10)))

    @contextmanager
    def nothing(*args):
        yield "http://tools"

    async def run_case(settings, llm, case):
        return "did not call x" if int(case["id"][1:]) < fails else None

    monkeypatch.setattr(factory, "build_llm_client", lambda settings: object())
    monkeypatch.setattr(golden, "tool_route", nothing)
    monkeypatch.setattr(golden, "sandbox_service", nothing)
    monkeypatch.setattr(golden, "run_case", run_case)
    out = CliRunner().invoke(cli.agent_app, ["golden", "--cases", str(cases), "--min-pass", "8"])
    assert out.exit_code == code, out.output
    assert "c0: fail: did not call x" in out.output
    assert "c9: pass" in out.output
    assert f"explore golden: {10 - fails}/10 passed (min 8)" in out.output


def test_the_shared_secret_reaches_the_sandbox_it_starts(monkeypatch, tmp_path):
    started = {}

    class Proc:
        def terminate(self):
            pass

        def wait(self, timeout):
            return 0

    monkeypatch.setattr(golden, "SANDBOX_DIR", tmp_path)
    monkeypatch.setattr(golden, "_answers", lambda url: False)
    monkeypatch.setattr(golden, "_wait", lambda url, what: None)
    monkeypatch.setattr(golden.shutil, "which", lambda name: "/bin/node")
    monkeypatch.setattr(golden.subprocess, "run", lambda cmd, env, **kw: None)
    monkeypatch.setattr(golden.subprocess, "Popen", lambda cmd, cwd, env, **kw: started.update(env=env) or Proc())
    with golden.sandbox_service(Settings(sandbox_url="http://127.0.0.1:8799", sandbox_shared_secret="s3"), "http://a"):
        pass
    assert started["env"]["ARP_SANDBOX_SHARED_SECRET"] == "s3"


# Spec code-mode-eval, slice 1: the 15 cases and the expected-answer check.

def test_the_case_file_has_fifteen_cases_five_per_level():  # AC-1
    from arp.agent import sandbox

    cases = golden.load_cases(Path(__file__).parent / "golden" / "code_mode.jsonl")
    assert len(cases) == 15 and len({c["id"] for c in cases}) == 15
    assert sorted(c["level"] for c in cases) == [1] * 5 + [2] * 5 + [3] * 5
    for c in cases:
        assert c["question"].strip()
        assert c["expected_capabilities"] and set(c["expected_capabilities"]) <= set(sandbox.sandbox_capabilities())
        assert set(c["expect"]) & {"numbers", "texts", "order"}


@pytest.mark.parametrize(("result", "expect", "want"), [
    ({"walk": "38.2 %", "n": 13}, {"numbers": [38.2, 13]}, None),  # AC-2
    ({"total": "1,234.5"}, {"numbers": [1234.5]}, None),  # AC-3
    ({"a": "13, 16"}, {"numbers": [13, 16]}, None),
    ({"n": 51}, {"numbers": [50]}, "result lacks the number 50"),  # AC-4
    ({"v": 0.3}, {"numbers": [{"value": 0.31, "tol": 0.02}]}, None),  # AC-5
    ({"v": 0.3}, {"numbers": [{"value": 0.35, "tol": 0.02}]}, "result lacks the number 0.35"),
    ({"name": "RWE AG"}, {"texts": ["rwe", ["BASF", "E.ON"]]}, "result lacks the text BASF or E.ON"),  # AC-6
    ([{"s": "Industrials"}, {"s": "Financials"}], {"order": ["industrials", "Financials"]}, None),  # AC-7
    ([{"s": "Industrials"}, {"s": "Financials"}], {"order": ["Financials", "Industrials"]},
     "result does not list Financials, Industrials in that order"),
    ({"2027": "x"}, {"numbers": [2027]}, "result lacks the number 2027"),  # AC-7b: keys are not values
    ({"n": "Müller"}, {"texts": ["müller"]}, None),
    ({"r": "30-40", "d": "2026-12-31"}, {"numbers": [40, 12, 31]}, None),  # AC-7c: no minus after a digit
    ({"d": -5}, {"numbers": [-5]}, None),
    ({"n": 1}, {"numbers": [1], "texts": ["zzz"], "order": ["a", "b"]}, "result lacks the text zzz"),  # first failure wins
])
def test_check_result(result, expect, want):
    assert golden.check_result(result, expect) == want


def _run_cli(monkeypatch, tmp_path, case, result):
    from arp.cli import agent as cli
    from arp.llm import factory

    seen = {}

    @contextmanager
    def nothing(*args):
        yield "http://tools"

    async def run_question(settings, question, principal, llm=None):
        seen["principal"] = principal
        return "code", "m", 0.0, {"status": "done", "result": result, "error": None,
                                  "tool_calls": [{"capability_id": "query_operations", "args": {}, "result_bytes": 1}]}

    cases = tmp_path / "cases.jsonl"
    cases.write_text(json.dumps(case))
    monkeypatch.setattr(factory, "build_llm_client", lambda settings: object())
    monkeypatch.setattr(golden, "tool_route", nothing)
    monkeypatch.setattr(golden, "sandbox_service", nothing)
    monkeypatch.setattr(golden, "run_question", run_question)
    out = CliRunner().invoke(cli.agent_app, ["golden", "--cases", str(cases), "--min-pass", "1"])
    return out, seen["principal"]


CASE = {"id": "x", "question": "q", "expected_capabilities": ["query_operations"]}


def test_cli_applies_expect_after_the_other_checks(monkeypatch, tmp_path):  # AC-8, AC-9b
    out, principal = _run_cli(monkeypatch, tmp_path, {**CASE, "expect": {"numbers": [93]}}, {"open": 92})
    assert out.exit_code == 1
    assert "x: fail: result lacks the number 93" in out.output
    assert "explore golden: 0/1 passed (min 1)" in out.output
    assert (principal.role, principal.roles) == ("analyst", ["holdings_reader"])


def test_cli_cases_without_expect_behave_as_before(monkeypatch, tmp_path):  # AC-9
    out, _ = _run_cli(monkeypatch, tmp_path, CASE, {"open": 92})
    assert out.exit_code == 0
    assert "x: pass" in out.output and "explore golden: 1/1 passed (min 1)" in out.output
