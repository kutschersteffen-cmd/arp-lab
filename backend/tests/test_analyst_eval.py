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
    core = [f"Core Name{i:02d}" for i in range(20)]
    return {"id": "t1", "question": "q", "catalog_theme": "T", "core": core, "edge": ["Edge Alpha", "Edge Beta"],
            "exclude": [f"Out Name{i:02d}" for i in range(5)], "top10": core[:10], "facts": []}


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
    return runner.invoke(analyst_app, ["--cases", str(cases), "--packages", str(tmp_path / "pk"), *args])


def test_ac2_recall_and_excluded_hits(tmp_path):
    case = _case()
    result = _run(tmp_path, case, _package(case))
    assert result.exit_code == 0, result.output
    row = next(line for line in result.output.splitlines() if line.startswith("t1"))
    assert "recall 0.90" in row
    assert "excluded_hits 2" in row


def test_off_ledger_members_without_company_id_all_count_for_recall_and_role(tmp_path):
    case = _case()
    package = _package(case, found=18, hits=0)
    for member in package["universe"][:3]:
        member["company_id"] = None  # off-ledger proposals carry no ledger UUID
    result = _run(tmp_path, case, package)
    assert result.exit_code == 0, result.output
    row = next(line for line in result.output.splitlines() if line.startswith("t1"))
    assert "recall 0.90" in row


def test_two_off_ledger_core_members_without_id_give_full_recall_and_one_grade_each(tmp_path):
    case = _case() | {"core": ["Core Name00", "Core Name01"], "top10": []}
    members = [("Core Name00", "significant"), ("Core Name00", "pure_play"), ("Core Name01", "significant")]
    package = _package(case, found=0, hits=0)
    package["universe"] = [{"company_id": None, "name": n, "role": r, "reason": "", "evidence": []} for n, r in members]
    row = next(line for line in _run(tmp_path, case, package).output.splitlines() if line.startswith("t1"))
    assert "recall 1.00" in row and "role_acc 1.00" in row


def test_universe_adds_recall_in_universe_and_reachable_but_recall_stays_over_the_whole_core(tmp_path):
    case = _case()
    ledger = case["core"][:18] + case["edge"] + case["exclude"]  # Core Name18 and Core Name19 are not in the workbook
    result = _run(tmp_path, case, _package(case, found=18), "--universe", _workbook(tmp_path, ledger), "--show-names")
    row = next(line for line in result.output.splitlines() if line.startswith("t1"))
    assert "recall 0.90" in row and "recall_in_universe 1.00" in row and "reachable 18/20" in row
    assert "not in universe: Core Name18, Core Name19" in result.output


def test_index_map_matches_by_workbook_name_and_adds_world_recalls(tmp_path):
    case = _case() | {"index": {
        "Core Name00": {"index": "world", "index_name": "CORE ZERO HOLDING"},  # the case name differs from the workbook's
        "Core Name01": {"index": "em", "index_name": "CORE ONE"},
        "Core Name02": {"index": "other", "index_name": None}}}
    package = _package(case, found=0, hits=0)
    package["universe"] = [{"company_id": f"id{i}", "name": n, "role": "significant", "reason": "", "evidence": []}
                           for i, n in enumerate(["CORE ZERO HOLDING", "Core Name02"])]
    row = next(line for line in _run(tmp_path, case, package).output.splitlines() if line.startswith("t1"))
    assert "recall 0.10" in row and "recall_world 1.00" in row and "recall_world_em 0.50" in row


def test_spearman_is_n_a_below_three_rated_companies_and_left_out_of_the_mean(tmp_path):
    case = _case()
    package = _package(case, found=2, hits=0)
    package["rating"] = {"bands": {"id0": "AAA", "id1": "AA"}}
    out = _run(tmp_path, case, package, "--gate", "--thresholds", _limits(tmp_path, {"spearman": 0.5})).output
    assert "spearman n/a" in out and "GATE FAIL spearman n/a" in out


def test_spearman_counts_members_off_the_ledger_by_their_band_key(tmp_path):
    case = _case()
    package = _package(case, found=0, hits=0)
    package["universe"] = [{"company_id": None, "name": n, "role": "significant", "reason": "", "evidence": []} for n in case["core"][:4]]
    package["rating"] = {"bands": {f"offledger:{n}": 100 - i for i, n in enumerate(case["core"][:4])}}
    row = next(line for line in _run(tmp_path, case, package).output.splitlines() if line.startswith("t1"))
    assert "spearman 1.00" in row


def test_theme_run_numbers_add_columns_and_a_cold_sum_line_but_the_gate_stays_warm(tmp_path):
    case = _case()
    package = _package(case)
    package["trace"] |= {"theme_run_seconds": 1500, "theme_run_cost_usd": 2.0}  # analyst run: 120 s, 1.5 USD
    out = _run(tmp_path, case, package).output
    row = next(line for line in out.splitlines() if line.startswith("t1"))
    assert "theme_run_seconds 1500.00" in row and "theme_run_cost_usd 2.00" in row
    assert out.count("kalt = Themenlauf + Analystenlauf: seconds 1620.00  cost_usd 3.50") == 2  # the case and ALL
    gated = _run(tmp_path, case, package, "--gate", "--thresholds", _limits(tmp_path, {"seconds": 600, "cost_usd": 5.0}))
    assert gated.exit_code == 0  # 1620 s cold would fail a 600 s gate; the gate only looks at the analyst run


def test_packages_without_theme_run_numbers_print_no_cold_line(tmp_path):
    case = _case()
    assert "kalt" not in _run(tmp_path, case, _package(case)).output


def _role_acc(tmp_path, case: dict, members: list[tuple[str, str, str]]) -> str:
    package = _package(case, found=0, hits=0)
    package["universe"] = [{"company_id": i, "name": n, "role": r, "reason": "", "evidence": []} for i, n, r in members]
    row = next(line for line in _run(tmp_path, case, package).output.splitlines() if line.startswith("t1"))
    return next(cell for cell in row.split("  ") if cell.startswith("role_acc"))


def test_a_company_proposed_more_than_once_is_graded_once_and_right_only_if_all_its_roles_are(tmp_path):
    case = _case()
    alpha, beta = case["core"][:2]
    right_and_wrong = [("a", alpha, "significant"), ("b", alpha, "minor")]  # a core company must not be minor
    assert _role_acc(tmp_path, case, right_and_wrong + [("c", beta, "significant")]) == "role_acc 0.50"
    assert _role_acc(tmp_path, case, right_and_wrong) == "role_acc 0.00"
    both_right = [("a", alpha, "pure_play"), ("b", alpha, "significant"), ("c", beta, "significant")]
    assert _role_acc(tmp_path, case, both_right) == "role_acc 1.00"


def test_theme_run_and_cold_metrics_are_ceilings_in_a_gate(tmp_path):
    case = _case()
    package = _package(case)
    package["trace"] |= {"theme_run_seconds": 1500, "theme_run_cost_usd": 2.0}  # cold sum 1620 s, 3.50 USD
    for key, limit in [("kalt_seconds", 600), ("theme_run_seconds", 600), ("kalt_cost_usd", 3), ("theme_run_cost_usd", 1)]:
        result = _run(tmp_path, case, package, "--gate", "--thresholds", _limits(tmp_path, {key: limit}))
        assert result.exit_code == 1 and f"GATE FAIL {key} " in result.output and f" > {limit:.2f}" in result.output
    ok = _run(tmp_path, case, package, "--gate", "--thresholds", _limits(tmp_path, {"kalt_seconds": 2000}))
    assert ok.exit_code == 0


@pytest.mark.parametrize("key,needs", [
    ("kalt_seconds", "needs theme_run_seconds and theme_run_cost_usd in the package trace"),
    ("recall_world_em", "needs an `index` map in every case"),
    ("recall_in_universe", "needs --universe"),
])
def test_a_threshold_on_a_metric_the_input_cannot_give_says_what_it_needs(tmp_path, key, needs):
    from arp.analyst.scoring import gate_failures

    with pytest.raises(ValueError, match=f"threshold '{key}' {needs}"):
        gate_failures({"recall": 1.0}, {key: 1}, [])
    case = _case()  # and the command turns it into a usage error (the box rich prints around the text depends on the terminal)
    result = _run(tmp_path, case, _package(case), "--gate", "--thresholds", _limits(tmp_path, {key: 1}))
    assert result.exit_code == 2


def _with_claims(case: dict, claims: list[dict], verdicts: list[dict]) -> dict:
    return _package(case) | {"claims": claims, "verdicts": verdicts}


def _claim(i: int, numbers: list[float]) -> dict:
    return {"claim_id": f"c{i}", "text": "x", "numbers": numbers, "evidence": []}


def test_a_package_without_numeric_claims_has_evidence_cov_n_a_and_zero_numeric_claims(tmp_path):
    case = _case()
    package = _with_claims(case, [_claim(1, [])], [{"claim_id": "c1", "verdict": "supported", "reason": ""}])  # a claim with no numbers
    row = next(line for line in _run(tmp_path, case, package).output.splitlines() if line.startswith("t1"))
    assert "evidence_cov n/a" in row and "numeric_claims 0" in row


def test_n_a_evidence_cov_is_left_out_of_the_mean_and_numeric_claims_are_summed(tmp_path):
    case = _case()
    cases = tmp_path / "cases.jsonl"
    cases.write_text(json.dumps(case) + "\n" + json.dumps(case | {"id": "t2"}) + "\n" + json.dumps(case | {"id": "t3"}) + "\n")
    (tmp_path / "pk").mkdir()
    supported = [{"claim_id": "c1", "verdict": "supported", "reason": ""}, {"claim_id": "c2", "verdict": "unsupported", "reason": ""}]
    packages = {
        "t1": _with_claims(case, [_claim(1, [1.0]), _claim(2, [2.0])], supported),  # 1 of 2 numbers supported: 0.50, 2 numeric claims
        "t2": _with_claims(case, [], []),  # n/a: would drag the mean to 0.25 if counted as 0.00
        "t3": _with_claims(case, [_claim(1, [1.0])], supported[:1]),  # 1.00, 1 numeric claim
    }
    for name, package in packages.items():
        (tmp_path / "pk" / f"{name}.json").write_text(json.dumps(package))
    out = runner.invoke(analyst_app, ["--cases", str(cases), "--packages", str(tmp_path / "pk")]).output
    rows = {line.split()[0]: line for line in out.splitlines() if line.startswith(("t1", "t2", "t3", "ALL"))}
    assert "numeric_claims 2" in rows["t1"] and "evidence_cov n/a" in rows["t2"] and "numeric_claims 3" in rows["ALL"]
    assert "evidence_cov 0.75" in rows["ALL"]  # mean of 0.50 and 1.00, t2 left out


def test_a_case_without_numbers_fails_the_evidence_gate_although_the_mean_leaves_it_out(tmp_path):
    case = _case()
    cases = tmp_path / "cases.jsonl"
    cases.write_text(json.dumps(case) + "\n" + json.dumps(case | {"id": "t2"}) + "\n")
    (tmp_path / "pk").mkdir()
    supported = [{"claim_id": f"c{i}", "verdict": "supported", "reason": ""} for i in range(3)]
    (tmp_path / "pk" / "t1.json").write_text(json.dumps(_with_claims(case, [_claim(i, [1.0]) for i in range(3)], supported)))
    (tmp_path / "pk" / "t2.json").write_text(json.dumps(_with_claims(case, [], [])))  # a deck without numbers
    result = runner.invoke(analyst_app, ["--cases", str(cases), "--packages", str(tmp_path / "pk"), "--gate",
                                         "--thresholds", _limits(tmp_path, {"evidence_cov": 1.0})])
    assert result.exit_code == 1
    assert "GATE FAIL evidence_cov n/a in 1 case(s)" in result.output
    row = next(line for line in result.output.splitlines() if line.startswith("ALL"))
    assert "evidence_cov 1.00" in row and "evidence_cov_na 1" in row  # the mean is still shown


def test_no_universe_means_no_reachable_columns(tmp_path):
    case = _case()
    row = next(line for line in _run(tmp_path, case, _package(case)).output.splitlines() if line.startswith("t1"))
    assert "reachable" not in row and "recall_in_universe" not in row


def test_gate_without_thresholds_file_uses_the_ac19_defaults(tmp_path):
    case = _case()
    result = _run(tmp_path, case, _package(case), "--gate")  # recall 0.90 passes, evidence_cov n/a (no numeric claims) fails
    assert result.exit_code == 1
    assert "GATE FAIL evidence_cov n/a" in result.output
    assert "recall" not in result.output.replace("recall 0.90", "").split("GATE")[-1]


def test_unknown_threshold_key_is_a_clear_error(tmp_path):
    from arp.analyst.scoring import gate_failures

    with pytest.raises(ValueError, match="unknown threshold 'recal'"):
        gate_failures({"recall": 1.0}, {"recal": 0.9}, [])
    case = _case()
    result = _run(tmp_path, case, _package(case), "--gate", "--thresholds", _limits(tmp_path, {"recal": 0.9}))
    assert result.exit_code == 2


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
                                 "--gate", "--thresholds", _limits(tmp_path, {})])
    assert result.exit_code == 1
    assert "GATE FAIL t2: no package" in result.output


def test_ac4_all_metrics(tmp_path):
    case = _case()
    names = case["core"][:10]
    universe = [{"company_id": f"id{i}", "name": n, "role": "significant" if i < 8 else "minor", "reason": "",
                 "evidence": []} for i, n in enumerate(names)]
    universe.append({"company_id": "e1", "name": "Edge Alpha", "role": "minor", "reason": "", "evidence": []})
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


@pytest.mark.parametrize("letters", [
    ["AAA", "AA", "AA", "A", "A", "BBB", "BBB", "BB", "B", "CCC"],  # the 7-band scale of the rating step
    ["A+", "A+", "A", "A", "B", "B", "C", "C", "D", "D"],  # the 5-band scale
])
def test_letter_bands_rank_best_first(tmp_path, letters):
    case = _case()
    package = _package(case, found=10, hits=0)
    package["rating"] = {"bands": {f"id{i}": b for i, b in enumerate(letters)}}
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
    assert result["calls_per_min"] == 0.0  # failed calls do not count as throughput


@pytest.mark.parametrize("case_name,workbook_name", [
    ("Siemens Energy", "SIEMENS ENERGY N AG"),
    ("Nibe Industrier", "NIBE INDUSTRIER CLASS B"),
    ("Berkshire Hathaway", "BERKSHIRE HATHAWAY INC CLASS B"),
    ("Tesla", "TESLA INC"),
    ("Applied Materials", "APPLIED MATERIAL INC"),  # the workbook cut the last word
    ("Dell Technologies", "DELL TECHNOLOGIES INC (TEXAS)"),
    ("Air Products and Chemicals", "Air Products & Chemicals, Inc."),
    ("ASML", "ASML HOLDING NV"),
    ("Vertiv", "VERTIV HOLDINGS CLASS A"),
    ("Equinix", "EQUINIX REIT INC"),
    ("Heineken", "HEINEKEN N.V."),
])
def test_workbook_names_match_without_share_classes_legal_forms_and_holding_words(case_name, workbook_name):
    from arp.analyst.scoring import norm, resolve

    assert resolve({"core": [case_name], "edge": [], "exclude": []}, norm(workbook_name)) == case_name


@pytest.mark.parametrize("a,a_workbook,b,b_workbook", [
    ("Heineken", "HEINEKEN NV", "Heineken Holding", "HEINEKEN HOLDING NV"),
    ("Otsuka Holdings", "OTSUKA HOLDINGS", "Otsuka Corp", "OTSUKA CORP"),
    ("SoftBank Group", "SOFTBANK GROUP CORP", "SoftBank", "SOFTBANK"),
])
def test_distinct_companies_stay_distinct_when_the_case_lists_both(a, a_workbook, b, b_workbook):
    from arp.analyst.scoring import norm, resolve

    case = {"core": [a, b], "edge": [], "exclude": []}
    assert resolve(case, norm(a_workbook)) == a and resolve(case, norm(b_workbook)) == b


def test_a_company_with_extra_words_is_not_the_listed_one():
    from arp.analyst.scoring import norm, resolve

    assert resolve({"core": ["SoftBank"], "edge": [], "exclude": []}, norm("SOFTBANK GROUP CORP")) is None


def test_finding_heineken_holding_does_not_count_as_finding_heineken(tmp_path):
    case = _case() | {"core": ["Heineken", "Heineken Holding"] + [f"Core Name{i:02d}" for i in range(18)]}
    package = _package(case, found=0, hits=0)
    package["universe"] = [{"company_id": "h", "name": "HEINEKEN HOLDING NV", "role": "significant", "reason": "", "evidence": []}]
    row = next(line for line in _run(tmp_path, case, package).output.splitlines() if line.startswith("t1"))
    assert "recall 0.05" in row  # 1 of 20
