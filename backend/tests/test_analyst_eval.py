"""Analyst eval (spec analyst-agent-lab AC-2..5): scoring, gate, gateway probe. AC-1 (cases.jsonl) belongs to slice A2."""

from __future__ import annotations

import asyncio
import importlib.util
import json
from pathlib import Path

import openpyxl
import pytest
from typer.testing import CliRunner

from arp.cli.analyst import analyst_app

ROOT = Path(__file__).resolve().parents[2]
runner = CliRunner()


def _case() -> dict:
    core = [f"Core {i}" for i in range(20)]
    return {"id": "t1", "question": "q", "catalog_theme": "T", "core": core, "edge": ["Edge A", "Edge B"],
            "exclude": [f"Out {i}" for i in range(5)], "top10": core[:10], "facts": []}


def _package(case: dict, *, found: int = 18, hits: int = 2, **extra) -> dict:
    names = case["core"][:found] + case["exclude"][:hits]
    universe = [{"company_id": f"id{i}", "name": n, "role": "significant", "reason": "", "evidence": []}
                for i, n in enumerate(names)]
    return {"universe": universe, "claims": [], "verdicts": [],
            "rating": {"bands": {}, "drivers": {}}, "trace": {"seconds": 120, "cost_usd": 1.5}} | extra


def _workbook(tmp_path: Path, names: list[str]) -> str:
    """A holdings workbook shaped like data/holdings/MSCI_World.xlsx: a disclaimer, then a header row with Name."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append([None, "disclaimer"])
    ws.append([None, "Name", "ISIN"])
    for i, name in enumerate(names):
        ws.append([i + 1, name, f"ISIN{i}"])
    path = tmp_path / "holdings.xlsx"
    wb.save(path)
    return str(path)


def _run(tmp_path: Path, case: dict, package: dict, *args: str):
    cases = tmp_path / "cases.jsonl"
    cases.write_text(json.dumps(case) + "\n")
    (tmp_path / "pk").mkdir(exist_ok=True)
    (tmp_path / "pk" / f"{case['id']}.json").write_text(json.dumps(package))
    names = case["core"] + case["edge"] + case["exclude"]
    universe = ["--universe", _workbook(tmp_path, names)] if "--universe" not in args else []
    return runner.invoke(analyst_app, ["--cases", str(cases), "--packages", str(tmp_path / "pk"), *universe, *args])


def test_ac2_recall_and_excluded_hits(tmp_path):
    case = _case()
    result = _run(tmp_path, case, _package(case))
    assert result.exit_code == 0, result.output
    row = next(line for line in result.output.splitlines() if line.startswith("t1"))
    assert "recall 0.90" in row
    assert "excluded_hits 2" in row


def test_core_companies_outside_the_base_universe_are_unreachable_not_misses(tmp_path):
    case = _case()
    ledger = case["core"][:18] + case["edge"] + case["exclude"]  # Core 18 and Core 19 are not in the workbook
    result = _run(tmp_path, case, _package(case), "--universe", _workbook(tmp_path, ledger))
    row = next(line for line in result.output.splitlines() if line.startswith("t1"))
    assert "recall 1.00" in row and "unreachable 2" in row


def test_ac3_gate_fails_below_threshold(tmp_path):
    case = _case()
    (tmp_path / "limits.json").write_text(json.dumps({"recall": 0.95}))
    result = _run(tmp_path, case, _package(case), "--gate", "--thresholds", str(tmp_path / "limits.json"))
    assert result.exit_code == 1
    assert "GATE FAIL recall 0.90 < 0.95" in result.output


def test_gate_passes_and_fails_on_a_max_metric(tmp_path):
    case = _case()
    ok = _run(tmp_path, case, _package(case), "--gate", "--thresholds", _limits(tmp_path, {"seconds": 120}))
    assert ok.exit_code == 0 and "GATE PASS" in ok.output
    slow = _run(tmp_path, case, _package(case), "--gate", "--thresholds", _limits(tmp_path, {"seconds": 100}))
    assert slow.exit_code == 1 and "GATE FAIL seconds 120.00 > 100.00" in slow.output


def _limits(tmp_path: Path, limits: dict) -> str:
    path = tmp_path / "limits.json"
    path.write_text(json.dumps(limits))
    return str(path)


def test_gate_fails_for_a_case_without_package(tmp_path):
    case = _case()
    cases = tmp_path / "cases.jsonl"
    cases.write_text(json.dumps(case) + "\n" + json.dumps(case | {"id": "t2"}) + "\n")
    (tmp_path / "pk").mkdir()
    (tmp_path / "pk" / "t1.json").write_text(json.dumps(_package(case)))
    result = runner.invoke(analyst_app, ["--cases", str(cases), "--packages", str(tmp_path / "pk"),
                                 "--universe", _workbook(tmp_path, case["core"]), "--gate", "--thresholds", _limits(tmp_path, {})])
    assert result.exit_code == 1
    assert "GATE FAIL t2: no package" in result.output


def test_ac4_all_metrics(tmp_path):
    case = _case()
    names = case["core"][:10]
    universe = [{"company_id": f"id{i}", "name": n, "role": "significant" if i < 8 else "minor", "reason": "",
                 "evidence": []} for i, n in enumerate(names)]
    universe.append({"company_id": "e1", "name": "Edge A", "role": "minor", "reason": "", "evidence": []})
    package = {
        "universe": universe,
        "claims": [{"claim_id": "c1", "text": "x", "numbers": [1.0, 2.0], "evidence": []},
                   {"claim_id": "c2", "text": "y", "numbers": [3.0], "evidence": []}],
        "verdicts": [{"claim_id": "c1", "verdict": "supported", "reason": ""},
                     {"claim_id": "c2", "verdict": "unsupported", "reason": ""}],
        # best band for the first company down to the tenth: same order as top10
        "rating": {"bands": {f"id{i}": 100 - i for i in range(10)}, "drivers": {}},
        "trace": {"seconds": 301.234, "cost_usd": 2.0},
    }
    row = next(line for line in _run(tmp_path, case, package).output.splitlines() if line.startswith("t1"))
    assert "recall 0.50" in row
    assert "excluded_hits 0" in row
    assert "role_acc 0.82" in row  # 9 of 11 graded: 8 core members with a core role + the minor edge company; 2 core members are minor
    assert "evidence_cov 0.67" in row
    assert "spearman 1.00" in row
    assert "seconds 301.23" in row
    assert "cost_usd 2.00" in row


def test_letter_bands_rank_best_first(tmp_path):
    case = _case()
    package = _package(case, found=10, hits=0)
    package["rating"] = {"bands": {f"id{i}": b for i, b in enumerate(["A", "A", "B", "B", "C", "C", "D", "D", "E", "F"])}}
    row = next(line for line in _run(tmp_path, case, package).output.splitlines() if line.startswith("t1"))
    assert "spearman 0.9" in row


def test_unknown_band_is_an_error(tmp_path):
    case = _case()
    package = _package(case, found=5, hits=0)
    package["rating"] = {"bands": {"id0": "gold"}}
    assert _run(tmp_path, case, package).exit_code != 0


def test_ac5_gateway_probe(tmp_path, monkeypatch, capsys):
    spec = importlib.util.spec_from_file_location("gateway_probe", ROOT / "backend" / "scripts" / "gateway_probe.py")
    probe_mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(probe_mod)
    (tmp_path / "model").mkdir()
    (tmp_path / "model" / "GatewayProbe.json").write_text(json.dumps({"output": {"answer": "ok"}}))
    monkeypatch.setenv("ARP_STANDINS_DIR", str(tmp_path))
    from arp.config import get_settings

    get_settings.cache_clear()
    monkeypatch.setattr("sys.argv", ["gateway_probe.py", "--calls", "24", "--concurrency", "1,4,12"])
    try:
        probe_mod.main()
    finally:
        get_settings.cache_clear()
    lines = capsys.readouterr().out.strip().splitlines()
    assert len(lines) == 3
    for line, level in zip(lines, (1, 4, 12), strict=True):
        assert line.startswith(f"concurrency={level} ")
        assert all(key in line for key in ("p50_s=", "p90_s=", "errors=0", "calls_per_min="))


def test_probe_counts_failed_calls():
    spec = importlib.util.spec_from_file_location("gateway_probe", ROOT / "backend" / "scripts" / "gateway_probe.py")
    probe_mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(probe_mod)

    class Failing:
        async def complete_structured(self, **_):
            raise RuntimeError("gateway down")

    result = asyncio.run(probe_mod.probe(Failing(), 5, 2))
    assert result["errors"] == 5 and result["p50_s"] == 0.0


@pytest.mark.parametrize("a,b", [("Tesla, Inc.", "tesla"), ("Air Products and Chemicals", "Air Products & Chemicals")])
def test_company_names_match_without_legal_noise(a, b):
    from arp.analyst.scoring import norm

    assert norm(a) == norm(b)
