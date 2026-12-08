"""`arp db companies import-strata` and the STRATA extract (spec company-data-model, slice 3: AC-28..AC-46, AC-50, AC-53..AC-58)."""

import copy
import json
import os
import re
import subprocess
import sys
from datetime import date
from pathlib import Path

import pytest
from sqlalchemy import select
from typer.testing import CliRunner

from arp.cli.db import db_app
from arp.db import models as m
from arp.db.companies import resolve
from arp.db.session import transaction
from arp.db.strata_dataset import gics_code, gics_codes, trim_dataset

VALUATIONS = {"ev_b": 1, "ev_ebit": 2, "mkt_cap_b": 3, "pe_ratio": 4, "price_usd": 5, "chg_1y_pct": 6}


def _constituent(isin, name, industry, fin, **kw):
    return {"isin": isin, "name": name, "country": "United States", "sector": "Materials", "industry": industry,
            "nace21": None, "sec_cik": None, "ticker": None, "live_company_id": None, "themes": ["x"], "fin": fin, **kw}


DATASET = {
    "generated_at": "2026-12-05T08:24:49+00:00",
    "msci_world": {"constituents": [
        _constituent("US0000000001", "Alpha Supply Inc", "Chemicals", {
            "fy": 2025, "rev_m": 1000, "op_m": None, "capex_m": 100, "rnd_m": 50, "fin_tier": "tier2_sec_xbrl",
            "rev_tag": "us-gaap:Revenues", "history": [{"fy": 2025, "rev_m": 1}, {"fy": 2024, "rev_m": 900}],
            **VALUATIONS}, sec_cik="0000000001", ticker="AAA", nace21="20.11"),
        _constituent("DE0000000004", "Delta Drives AG", "Electrical Equipment", {
            "fy": 2025, "rev_m": 400, "fin_tier": "tier1_deep", "rev_tag": "ifrs:Revenue", "history": []},
            live_company_id="ESEF:DDD"),
        _constituent("FR0000000005", "Epsilon SA", "Not A Gics Industry", {
            "fy": 2024, "rev_m": 500, "fin_tier": "tier2_ec_jrc_audited", "rev_tag": "x", "history": []}, nace21="64.19"),
        _constituent(None, "No Isin Ltd", "Chemicals", None),
    ]},
    "companies": [{"company_id": "ESEF:DDD", "name": "ignored", "totals": {"period_end": "2025-09-30", "revenue": 1}, "breakdowns": [
        {"metric": "revenue", "axis_kind": "segment", "items": [
            {"name": "Grid", "value_usd": 300_000_000}, {"name": "Drives", "value_usd": 100_000_000}]},
        {"metric": "capex", "axis_kind": "segment", "items": [{"name": "Grid", "value_usd": 5_000_000}]}]}],
}
INDUSTRIES = (
    'Aerospace & Defense',
    'Air Freight & Logistics',
    'Airlines',
    'Automobile Components',
    'Automobiles',
    'Banks',
    'Beverages',
    'Biotechnology',
    'Broadline Retail',
    'Building Products',
    'Capital Markets',
    'Chemicals',
    'Commercial Services & Supplies',
    'Communications Equipment',
    'Construction & Engineering',
    'Construction Materials',
    'Consumer Finance',
    'Consumer Staples Distribution & Retail',
    'Containers & Packaging',
    'Distributors',
    'Diversified Consumer Services',
    'Diversified Reits',
    'Diversified Telecommunication Services',
    'Electric Utilities',
    'Electrical Equipment',
    'Electronic Equipment Instruments & Components',
    'Energy Equipment & Services',
    'Entertainment',
    'Financial Services',
    'Food Products',
    'Gas Utilities',
    'Ground Transportation',
    'Health Care Equipment & Supplies',
    'Health Care Providers & Services',
    'Health Care Reits',
    'Health Care Technology',
    'Hotels Restaurants & Leisure',
    'Household Durables',
    'Household Products',
    'Independent Power And Renewable Electricity Producers',
    'Industrial Conglomerates',
    'Industrial Reits',
    'Insurance',
    'Interactive Media & Services',
    'It Services',
    'Leisure Products',
    'Life Sciences Tools & Services',
    'Machinery',
    'Marine Transportation',
    'Media',
    'Metals & Mining',
    'Multi-Utilities',
    'Oil Gas & Consumable Fuels',
    'Paper & Forest Products',
    'Passenger Airlines',
    'Personal Care Products',
    'Pharmaceuticals',
    'Professional Services',
    'Real Estate Management & Development',
    'Residential Reits',
    'Retail Reits',
    'Semiconductors & Semiconductor Equipment',
    'Software',
    'Specialized Reits',
    'Specialty Retail',
    'Technology Hardware Storage & Peripherals',
    'Textiles Apparel & Luxury Goods',
    'Tobacco',
    'Trading Companies & Distributors',
    'Transportation Infrastructure',
    'Water Utilities',
    'Wireless Telecommunication Services',
)
EXPECTED = "3 companies (3 new), 4 classifications, 8 observations, 1 unmatched, 1 unmapped gics"


def _import(tmp_path, data=DATASET):
    path = tmp_path / "dataset.json"
    path.write_text(json.dumps(data))
    return CliRunner().invoke(db_app, ["companies", "import-strata", "--dataset", str(path)])


def _show(ref):
    return CliRunner().invoke(db_app, ["companies", "show", ref])


def _facts(pg, isin, field="revenue"):
    with transaction(pg) as s:
        company_id = resolve(s, [("ISIN", isin)], name="", allow_create=False).company_id
        rows = s.execute(select(m.CompanyFact.field_id, m.CompanyFact.period_end, m.CompanyFact.basis, m.CompanyFact.canonical_value)
                         .where(m.CompanyFact.company_id == company_id, m.CompanyFact.field_id.like(f"prov:strata_%:{field}"))
                         .order_by(m.CompanyFact.field_id, m.CompanyFact.period_end, m.CompanyFact.basis)).all()
        return [(f, p, b, float(v)) for f, p, b, v in rows]


def test_import_registers_companies_and_codes(pg, tmp_path):  # AC-28, AC-30, AC-38, AC-39
    res = _import(tmp_path)
    assert res.exit_code == 0 and res.stdout == EXPECTED + "\n"
    assert _show("ISIN:US0000000001").stdout.splitlines() == [
        "Alpha Supply Inc", "GICS 151010 -% reported (strata_msci_world)", "NACE2.1 20.11 -% mapped (strata_msci_world)"]
    assert _show("TICKER:AAA").stdout.splitlines()[0] == _show("CIK:0000000001").stdout.splitlines()[0] == "Alpha Supply Inc"
    with transaction(pg) as s:
        alpha = s.scalar(select(m.Company).where(m.Company.name == "Alpha Supply Inc"))
        assert (alpha.country, alpha.sector) == ("United States", "Materials")


def test_same_file_again_adds_nothing(pg, tmp_path):  # AC-29
    _import(tmp_path)
    assert _import(tmp_path).stdout == "3 companies (0 new), 0 classifications, 0 observations, 1 unmatched, 1 unmapped gics\n"


def test_the_extract_and_the_full_dataset_are_the_same_load(pg, tmp_path):
    _import(tmp_path, trim_dataset(DATASET))
    assert _import(tmp_path).stdout.split(", ")[2] == "0 observations"


def test_financials_become_provider_facts_by_source(pg, tmp_path):  # AC-32, AC-33, AC-34
    _import(tmp_path)
    assert _facts(pg, "US0000000001") == [("prov:strata_sec_xbrl:revenue", date(2024, 12, 31), "", 900.0),
                                          ("prov:strata_sec_xbrl:revenue", date(2025, 12, 31), "", 1000.0)]
    assert _facts(pg, "US0000000001", "capex") and not _facts(pg, "US0000000001", "operating_income")
    assert _facts(pg, "DE0000000004") == [
        ("prov:strata_esef_xbrl:revenue", date(2025, 9, 30), "", 400.0),
        ("prov:strata_esef_xbrl:revenue", date(2025, 9, 30), "segment:Drives", 100.0),
        ("prov:strata_esef_xbrl:revenue", date(2025, 9, 30), "segment:Grid", 300.0)]
    assert _facts(pg, "FR0000000005") == [("prov:strata_jrc:revenue", date(2024, 12, 31), "", 500.0)]


def test_a_deep_company_year_ending_next_january_keeps_its_total_and_segments_together(pg, tmp_path):
    data = copy.deepcopy(DATASET)
    delta = data["msci_world"]["constituents"][1]
    delta["fin"]["history"] = [{"fy": 2024, "rev_m": 350}]
    data["companies"][0]["totals"]["period_end"] = "2026-01-01"  # fy 2025 ends 1 January 2026
    _import(tmp_path, data)
    assert [(p, b) for _f, p, b, _v in _facts(pg, "DE0000000004")] == [
        (date(2025, 1, 1), ""), (date(2026, 1, 1), ""), (date(2026, 1, 1), "segment:Drives"), (date(2026, 1, 1), "segment:Grid")]


def test_a_registered_fiscal_year_end_dates_the_values(pg, tmp_path):
    with transaction(pg) as s:
        resolve(s, [("ISIN", "FR0000000005")], name="Epsilon", allow_create=True, attrs={"fiscal_year_end": "03-31"})
    _import(tmp_path)
    assert _facts(pg, "FR0000000005")[0][1] == date(2024, 3, 31)


def test_sources_loads_fields_and_no_valuations(pg, tmp_path):  # AC-35, AC-36, AC-37, AC-53
    _import(tmp_path)
    with transaction(pg) as s:
        sources = {d.slug: (d.name, d.kind.value, d.licence.value) for d in s.scalars(select(m.DataSource))}
        assert sources["strata_jrc"] == ("EU JRC R&D Scoreboard (via STRATA)", "file", "internal_only")
        load = s.scalar(select(m.SourceLoad).join(m.DataSource).where(m.DataSource.slug == "strata_sec_xbrl"))
        assert (load.as_of, load.request["xbrl_concepts"]) == (date(2026, 12, 5), {"US0000000001": "us-gaap:Revenues"})
        jrc_load = s.scalar(select(m.SourceLoad).join(m.DataSource).where(m.DataSource.slug == "strata_jrc"))
        assert "xbrl_concepts" not in jrc_load.request
        fields = set(s.scalars(select(m.Field.field_id).where(m.Field.field_id.like("prov:strata_%"))))
        assert fields and not any(f.endswith(("ev_b", "ev_ebit", "mkt_cap_b", "pe_ratio", "price_usd", "chg_1y_pct")) for f in fields)
        definition = s.scalar(select(m.FieldDefinition.definition).where(m.FieldDefinition.field_id == "prov:strata_sec_xbrl:revenue"))
        assert definition["group"] == "financials"


def test_existing_company_keeps_its_attributes(pg, tmp_path):  # AC-40, AC-41
    with transaction(pg) as s:
        resolve(s, [("ISIN", "US0000000001")], name="Alpha", allow_create=True, attrs={"country": "USA", "sector": "Chemicals"})
    assert _import(tmp_path).stdout == EXPECTED.replace("(3 new)", "(2 new)") + "\n"
    with transaction(pg) as s:
        alpha = s.scalar(select(m.Company).where(m.Company.name == "Alpha"))
        assert (alpha.country, alpha.sector) == ("USA", "Chemicals")


def _two_registered_companies(pg, *, in_one_run=False):
    with transaction(pg) as s:
        x = resolve(s, [("ISIN", "US0000000001")], name="Alpha X Corp", allow_create=True).company_id
        y = resolve(s, [("CIK", "0000000001")], name="Alpha Y Corp", allow_create=True).company_id
        if in_one_run:  # the merge would give this run the same company twice (primary key of run_companies)
            s.add(m.Run(run_id="r1", run_type="extraction", status=m.RunStatus.COMPLETED))
            s.flush()
            s.add_all(m.RunCompany(run_id="r1", company_id=c, ordinal=i, ref={}) for i, c in enumerate((x, y)))
    return x, y


def test_isin_and_cik_of_two_companies_merge_the_cik_company_into_the_isin_one(pg, tmp_path):  # AC-42, AC-43, AC-59
    x, y = _two_registered_companies(pg)
    assert _import(tmp_path).stdout.splitlines() == [
        f"merged {y} into {x} (US0000000001)",
        "3 companies (2 new), 4 classifications, 8 observations, 1 unmatched, 1 unmapped gics"]
    assert len(_facts(pg, "US0000000001")) + len(_facts(pg, "US0000000001", "capex")) == 3
    assert _show("CIK:0000000001").stdout.splitlines()[0] == "Alpha X Corp"


def test_a_merge_the_database_refuses_skips_the_constituent(pg, tmp_path):  # AC-60, AC-61
    x, y = _two_registered_companies(pg, in_one_run=True)
    assert _import(tmp_path).stdout.splitlines() == [
        f"could not merge {y} into {x} (US0000000001); skipped",
        "2 companies (2 new), 2 classifications, 4 observations, 2 unmatched, 1 unmapped gics"]
    assert not _facts(pg, "US0000000001")


def test_a_shared_cik_is_not_a_key_and_brings_no_financials(pg, tmp_path):  # AC-54..AC-57
    data = copy.deepcopy(DATASET)
    twin = copy.deepcopy(data["msci_world"]["constituents"][0]) | {"isin": "US0000000009", "name": "Alpha Twin"}
    data["msci_world"]["constituents"].append(twin)
    assert _import(tmp_path, data).stdout == "4 companies (4 new), 6 classifications, 4 observations, 1 unmatched, 1 unmapped gics\n"
    assert _show("CIK:0000000001").exit_code == 1
    assert not _facts(pg, "US0000000001") and not _facts(pg, "US0000000009")
    assert _show("TICKER:AAA").stdout.splitlines()[0] == "Alpha Supply Inc"


def test_a_changed_industry_replaces_the_old_code(pg, tmp_path):  # AC-58
    _import(tmp_path)
    data = copy.deepcopy(DATASET)
    data["msci_world"]["constituents"][0]["industry"] = "Construction Materials"
    _import(tmp_path, data)
    out = _show("ISIN:US0000000001").stdout
    assert "GICS 151020 -% reported (strata_msci_world)" in out and "151010" not in out


def test_every_industry_of_the_snapshot_maps_to_a_six_digit_code():  # AC-46
    codes = gics_codes()
    assert all(re.fullmatch(r"\d{6}", gics_code(codes, n) or "") for n in INDUSTRIES), INDUSTRIES


def test_gics_2023_names_map_to_their_codes():
    codes = gics_codes()
    assert gics_code(codes, "Passenger Airlines") == "203020"
    assert gics_code(codes, "Consumer Staples Distribution & Retail") == "301010"
    assert gics_code(codes, "Oil, Gas & Consumable Fuels") == "101020"
    assert gics_code(codes, "Technology Hardware Storage & Peripherals") == "452020"
    assert gics_code(codes, "nonsense") is None


def test_the_extract_drops_valuations_and_unread_keys():  # AC-45
    extract = trim_dataset(DATASET)
    alpha = extract["msci_world"]["constituents"][0]
    assert not set(VALUATIONS) & set(alpha["fin"]) and "themes" not in alpha
    assert extract["companies"] == [{"company_id": "ESEF:DDD", "totals": {"period_end": "2025-09-30"},
                                     "breakdowns": DATASET["companies"][0]["breakdowns"]}]


@pytest.mark.skipif(not os.environ.get("ARP_STRATA_DATASET"), reason="ARP_STRATA_DATASET is not set")
def test_the_script_extracts_the_real_snapshot(tmp_path):  # AC-45
    out = tmp_path / "x.json"
    script = Path(__file__).parent.parent / "scripts" / "strata_extract.py"
    subprocess.run([sys.executable, str(script), os.environ["ARP_STRATA_DATASET"], "--out", str(out)], check=True)
    constituents = json.loads(out.read_text())["msci_world"]["constituents"]
    assert len(constituents) == 1200 and not any(set(VALUATIONS) & set(c.get("fin") or {}) for c in constituents)


def test_only_the_observation_ledger_writes_company_facts():  # AC-50
    writer = re.compile(r"\b(CompanyFact\(|insert\((m\.)?CompanyFact|update\((m\.)?CompanyFact)")
    hits = {p.name for p in Path(__file__).parent.parent.joinpath("arp").rglob("*.py")
            for line in p.read_text().splitlines() if writer.search(line) and not line.startswith("class CompanyFact(")}
    assert hits == {"observations.py"}
