"""lab/world-graph/impact.py (Weltgraph WG-2/WG-3 prototype): propagation and company ranking without a database."""

from __future__ import annotations

import importlib.util
from pathlib import Path

spec = importlib.util.spec_from_file_location("impact", Path(__file__).resolve().parents[2] / "lab" / "world-graph" / "impact.py")
impact = importlib.util.module_from_spec(spec)
spec.loader.exec_module(impact)

CHAIN = {
    "nodes": [{"id": "fab", "label": "Fab"}, {"id": "osat", "label": "OSAT"}, {"id": "chip", "label": "Chip"},
              {"id": "phone", "label": "Phone"}],
    "edges": [{"from": "fab", "to": "chip"}, {"from": "osat", "to": "chip", "dependence": 0.5},
              {"from": "chip", "to": "phone"}],
    "companies": [{"isin": "X1", "name": "ChipCo", "nodes": {"chip": 1.0}}, {"isin": "X2", "name": "PhoneCo", "nodes": {"phone": 0.5}}],
}


def test_loss_takes_the_worst_weighted_input_and_compounds_own_loss():
    losses = impact.node_losses(CHAIN, {"fab": 0.8, "osat": 0.4, "chip": 0.1, "phone": 0.0})
    # chip keeps 0.9 x min(1 - 0.8, 1 - 0.5 x 0.4) = 0.18; phone inherits it
    assert losses == {"fab": 0.8, "osat": 0.4, "chip": 0.82, "phone": 0.82}


def test_company_impact_combines_supply_hit_and_revenue_share():
    losses = {"fab": 0.8, "osat": 0.4, "chip": 0.82, "phone": 0.82}
    geo = {"X2": (0.2, "20.0% of FY2025 revenue in TW"), "X3": (0.3, "30.0% of FY2025 revenue in TW")}
    rows = impact.rank(CHAIN, {"controls": ["X3"]}, losses, geo, {"X3": "SellCo"})
    by = {r["isin"]: r for r in rows}
    assert by["X1"]["impact"] == 0.82
    assert by["X2"]["impact"] == round(1 - (1 - 0.41) * (1 - 0.2), 4)
    assert by["X3"]["impact"] == 0.3 and by["X3"]["control"] and by["X3"]["name"] == "SellCo"
    assert [r["isin"] for r in rows] == ["X1", "X2", "X3"]


def test_cycle_is_refused():
    chain = {"nodes": [{"id": "a"}, {"id": "b"}], "edges": [{"from": "a", "to": "b"}, {"from": "b", "to": "a"}]}
    try:
        impact.node_losses(chain, {"a": 0.0, "b": 0.0})
    except ValueError as e:
        assert "cycle" in str(e)
    else:
        raise AssertionError("cycle not refused")


def _demand():
    spec = importlib.util.spec_from_file_location("demand", Path(__file__).resolve().parents[2] / "lab" / "world-graph" / "demand.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_demand_shock_sums_segment_share_times_drop_and_reports_missing_rows():
    demand = _demand()
    scenario = {"variants": {"v": {"drops": {"snacks": 0.5, "alcohol": 0.1}}},
                "exposures": [{"isin": "A", "name": "SnackCo", "segment": "Snacks", "category": "snacks"},
                              {"isin": "A", "name": "SnackCo", "segment": "Beer", "category": "alcohol"},
                              {"isin": "B", "name": "Gone", "segment": "Nothing", "category": "snacks"}]}
    rows = {("A", "Snacks"): {"share_of_axis": "0.4", "fiscal_year": "2025", "form": "10-K", "accession": "x"},
            ("A", "Beer"): {"share_of_axis": "0.2", "fiscal_year": "2025", "form": "10-K", "accession": "x"}}
    out, missing = demand.at_risk(scenario, "v", rows)
    assert out[0]["revenue_at_risk"] == round(0.4 * 0.5 + 0.2 * 0.1, 4)
    assert len(out[0]["evidence"]) == 2
    assert missing == ["Gone: Nothing"]


def test_direct_output_share_counts_as_supply_hit():
    chain = {"nodes": [], "edges": [], "companies": [{"isin": "M", "name": "MineCo", "direct": {"share": 0.6, "note": "Chile"}}]}
    rows = impact.rank(chain, {}, {}, {}, {})
    assert rows[0]["impact"] == 0.6 and "Chile" in rows[0]["evidence"][0]
