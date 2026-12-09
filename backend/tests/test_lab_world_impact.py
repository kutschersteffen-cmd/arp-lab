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


def test_demand_drop_outside_the_us_is_scaled_and_segment_rows_win_over_product_rows(tmp_path):
    demand = _demand()
    scenario = {"variants": {"v": {"drops": {"snacks": 0.1}, "non_us_scale": 0.25}},
                "exposures": [{"isin": "A", "name": "SnackCo", "segment": "Snacks", "category": "snacks", "us_share": 0.4}]}
    rows = {("A", "Snacks"): {"share_of_axis": "0.5", "fiscal_year": "2025", "form": "10-K", "accession": "x"}}
    out, _ = demand.at_risk(scenario, "v", rows)
    assert out[0]["revenue_at_risk"] == round(0.5 * 0.1 * (0.4 + 0.6 * 0.25), 4)
    csv_path = tmp_path / "seg.csv"
    csv_path.write_text("company_id,axis_kind,segment,share_of_axis\nA,product,Snacks,0.9\nA,segment,Snacks,0.5\n")
    assert demand.segment_rows(csv_path)[("A", "Snacks")]["share_of_axis"] == "0.5"


def test_supply_hits_add_up_over_nodes_and_cap_at_one():
    chain = {"nodes": [{"id": "a", "label": "A"}, {"id": "b", "label": "B"}], "edges": [],
             "companies": [{"isin": "D", "name": "DellCo", "nodes": {"a": 0.5, "b": 0.3}},
                           {"isin": "M", "name": "MaxCo", "nodes": {"a": 1.0}, "direct": {"share": 0.5, "note": "x"}}]}
    rows = {r["isin"]: r for r in impact.rank(chain, {}, {"a": 0.8, "b": 0.5}, {}, {})}
    assert rows["D"]["supply_hit"] == round(0.5 * 0.8 + 0.3 * 0.5, 4)
    assert rows["M"]["impact"] == 1.0


def test_revenue_shares_add_up_over_outage_labels(tmp_path):
    csv_path = tmp_path / "seg.csv"
    csv_path.write_text("company_id,axis_kind,segment,share_of_axis,fiscal_year,form,accession\n"
                        "C,geography,Chile,0.2,2025,10-K,a\nC,geography,Peru,0.1,2025,10-K,a\n"
                        "C,geography,US,0.7,2025,10-K,a\n")
    share, note = impact.geo_shares(csv_path, {"Chile", "Peru"})["C"]
    assert round(share, 6) == 0.3 and "Chile" in note and "Peru" in note


def test_direct_output_share_counts_as_supply_hit():
    chain = {"nodes": [], "edges": [], "companies": [{"isin": "M", "name": "MineCo", "direct": {"share": 0.6, "note": "Chile"}}]}
    rows = impact.rank(chain, {}, {}, {}, {})
    assert rows[0]["impact"] == 0.6 and "Chile" in rows[0]["evidence"][0]


class _Cursor:
    def __init__(self, row):
        self.row, self.args = row, None

    def execute(self, sql, args):
        self.args = args

    def fetchone(self):
        return self.row


def test_import_share_is_the_importers_share_from_the_outage_countries():
    cur = _Cursor((200.0, 150.0))
    assert impact.import_share(cur, ["2709.00"], "JPN", ["SAU", "ARE"], 2024) == (0.75, 200.0)
    assert cur.args == (["SAU", "ARE"], 2024, ["2709.00"], "JPN")
    assert impact.import_share(_Cursor((None, None)), ["2709.00"], "XXX", ["SAU"], 2024) == (0.0, 0.0)


sec_spec = importlib.util.spec_from_file_location("sectors", Path(__file__).resolve().parents[2] / "lab" / "world-graph" / "sectors.py")
sectors = importlib.util.module_from_spec(sec_spec)
sec_spec.loader.exec_module(sectors)


def test_sector_layer_maps_nace_by_longest_prefix_and_weights_by_output():
    table = {"20.1": {"Chemicals nec", "Plastics, basic"}, "20": {"Chemicals nec"}}
    assert sectors.sectors_for("20.14", table) == ("20.1", {"Chemicals nec", "Plastics, basic"})
    assert sectors.sectors_for("21.10", table) == ("", set())
    nodes = [{"id": "DE.1", "region": "DE", "sector": "Chemicals nec", "x": 300.0},
             {"id": "DE.2", "region": "DE", "sector": "Plastics, basic", "x": 100.0}]
    loss = sectors.np.array([0.1, 0.5])
    companies = [{"isin": "C1", "name": "ChemCo", "country": "Germany", "nace21": "20.14"},
                 {"isin": "C2", "name": "OilCo", "country": "France", "nace21": "06.10"}]
    scenario = {"direct": [{"isin": "C2", "share": 0.2, "note": "Gulf fields"}], "controls": ["C1"]}
    rows = sectors.rank(nodes, loss, companies, scenario, table, {})
    assert [(r["isin"], r["impact"]) for r in rows] == [("C1", 0.2), ("C2", 0.2)]
    assert rows[0]["control"] and "NACE 20.1" in rows[0]["evidence"][0]
