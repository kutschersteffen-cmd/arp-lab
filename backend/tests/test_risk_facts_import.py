"""Spec company-risk-facts: `arp risk-view import`, GET /api/companies/{ref}/risk-factors, the showcase step."""

from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from typer.testing import CliRunner

from arp.risk_view.facts_import import clean_category

DATA = Path(__file__).parents[2] / "demo-data" / "us-risk-factors"
OXY_URL = "https://www.sec.gov/Archives/edgar/data/797468/000162828026009059/oxy-20251231.htm"
R1 = "Volatile global and local commodity pricing strongly affects the Company’s results of operations."
R1_M = "Management may choose to put hedges in place in the future for oil, NGL and natural gas commodities."
TOTAL = "20 companies, 563 risks, 272 mitigations, 1398 facts"


def test_clean_category():  # AC-15
    assert clean_category(" Legal and Regulatory Risks ", "Chevron Corp.") == "Legal and Regulatory Risks"
    for x in ("Table of Contents", "effectively.", "•", "“—Climate Change”", None):
        assert clean_category(x, "Chevron Corp.") is None
    assert clean_category("Acme Holdings", "Acme Holdings") is None


def _import(directory: Path = DATA):
    from arp.cli import app

    return CliRunner().invoke(app, ["risk-view", "import", "--dir", str(directory)])


def _counts(dsn) -> dict[str, int]:
    from arp.db import models as m
    from arp.db.session import transaction

    with transaction(dsn) as s:
        return {t.__tablename__: s.scalar(select(func.count()).select_from(t))
                for t in (m.FieldObservation, m.CompanyFact, m.Company, m.Document, m.ValueCitation)}


@pytest.fixture
def imported(pg):
    r = _import()
    assert r.exit_code == 0, r.output
    return r


def test_import_twice_is_idempotent(pg, imported):  # AC-1, AC-2
    lines = imported.output.splitlines()
    assert lines[-1] == f"{TOTAL} (1398 new)"
    assert "ok OXY: 17 risks, 3 mitigations, 37 facts (37 new)" in lines
    before = _counts(pg)
    again = _import()
    assert again.exit_code == 0, again.output
    assert again.output.splitlines()[-1] == f"{TOTAL} (0 new)"
    assert _counts(pg) == before


def test_company_document_and_facts(pg, imported):  # AC-3, AC-5, AC-6, AC-7, AC-8, AC-30, AC-31
    from arp.api.main import app
    from arp.db import models as m
    from arp.db.session import transaction

    client = TestClient(app)
    oxy = client.get("/api/companies/TICKER:OXY").json()
    assert oxy["name"] == "Occidental Petroleum Corp."
    ids = {(i["scheme"], i["value"]) for i in oxy["identifiers"]}
    assert {("TICKER", "OXY"), ("CIK", "797468"), ("UNIVERSE", "OXY")} <= ids
    cvx = client.get("/api/companies/TICKER:CVX")
    assert cvx.status_code == 200 and cvx.json()["name"] == "Chevron Corp."
    with transaction(pg) as s:
        doc = s.get(m.Document, "sec-0001628280-26-009059")
        assert (doc.doc_type, doc.title, doc.source_url) == ("10-K", "Occidental Petroleum Corp. 10-K FY2025", OXY_URL)
        uncited = s.scalar(
            select(func.count()).select_from(m.CompanyFact)
            .where(m.CompanyFact.valid_to.is_(None),
                   m.CompanyFact.field_id.in_(["risk_factor", "risk_factor_theme", "risk_mitigation"]),
                   ~select(m.ValueCitation.id).join(m.Document, m.Document.doc_id == m.ValueCitation.doc_id)
                   .where(m.ValueCitation.observation_id == m.CompanyFact.observation_id,
                          m.ValueCitation.role == m.CitationRole.PRIMARY, m.Document.source_url.is_not(None)).exists()))
        assert uncited == 0
    rows = client.get("/api/companies/TICKER:OXY/facts", params={"limit": 500}).json()
    assert len(rows) == 37
    assert sorted({r["field_id"] for r in rows}) == ["risk_factor", "risk_factor_theme", "risk_mitigation"]
    assert [sum(r["field_id"] == f for r in rows) for f in ("risk_factor", "risk_factor_theme", "risk_mitigation")] == [17, 17, 3]
    assert {(r["period_end"], r["status"], r["source_label"]) for r in rows} == {
        ("2025-12-31", "auto_accepted", "Occidental Petroleum Corp. 10-K FY2025")}
    by = {(r["field_id"], r["basis"]): r for r in rows}
    assert by[("risk_factor", "r1")]["value"] == R1
    assert by[("risk_factor_theme", "r1")]["value"] == "market"
    assert by[("risk_mitigation", "r1.m1")]["value"] == R1_M
    trail = client.get(f"/api/facts/{by[('risk_factor', 'r1')]['fact_id']}/trail").json()
    assert len(trail["versions"]) == 1
    c = trail["versions"][0]["citations"][0]
    assert (c["role"], c["quote"], c["grounded"], c["page"], c["source_url"]) == ("primary", R1, True, None, OXY_URL)


def test_semantic_layer_finds_the_risks(pg, imported):  # AC-9, AC-10, AC-11
    from arp.api.main import app

    client = TestClient(app)
    metrics = {x["field_id"]: x for x in client.get("/api/semantic/metrics", params={"q": "risk"}).json()}
    for fid, name in (("risk_factor", "Risk factor"), ("risk_factor_theme", "Risk factor theme"),
                      ("risk_mitigation", "Risk mitigation")):
        assert (metrics[fid]["name"], metrics[fid]["aggregation_policy"]) == (name, "non_additive")
    oxy = client.get("/api/companies/TICKER:OXY").json()["id"]
    r = client.post("/api/semantic/query/facts", json={"company_ids": [oxy], "field_ids": ["risk_factor"]})
    assert r.status_code == 200, r.text
    rows = r.json()["rows"]
    assert sorted(x["basis"] for x in rows) == sorted(f"r{i}" for i in range(1, 18))
    assert {x["tier"] for x in rows} == {"auto_accepted"}
    assert next(x for x in rows if x["basis"] == "r1")["value"] == R1
    rows = client.post("/api/semantic/query/facts", json={"company_ids": [oxy], "field_ids": ["risk_mitigation"],
                                                          "include_citations": True}).json()["rows"]
    assert sorted(x["basis"] for x in rows) == ["r1.m1", "r10.m1", "r17.m1"]
    assert all(len(x["citations"]) == 1 and x["citations"][0]["quote"] == x["value"] for x in rows)


def test_risk_factors_endpoint(pg, imported):  # AC-12, AC-13, AC-14, AC-16, AC-17, AC-22c
    from arp.api.main import app
    from arp.db.models import Company
    from arp.db.session import transaction

    client = TestClient(app)
    body = client.get("/api/companies/TICKER:OXY/risk-factors").json()
    assert body["filing"] == {"doc_id": "sec-0001628280-26-009059", "title": "Occidental Petroleum Corp. 10-K FY2025",
                              "source_url": OXY_URL, "period_end": "2025-12-31"}
    assert [r["risk_id"] for r in body["risks"]] == [f"r{i}" for i in range(1, 18)]
    r1 = body["risks"][0]
    assert (r1["heading"], r1["theme"], r1["category"]) == (R1, "market", None)
    assert [m["quote"] for m in r1["mitigations"]] == [R1_M] and r1["mitigations"][0]["fact_id"]
    assert body["risks"][1]["category"] is None
    cvx = client.get("/api/companies/TICKER:CVX/risk-factors").json()["risks"]
    assert len(cvx) == 16
    assert [r["category"] for r in cvx] == (["BUSINESS AND OPERATIONAL RISK FACTORS"] * 9
                                            + ["LEGAL, REGULATORY AND ESG-RELATED RISK FACTORS"] * 6 + ["GENERAL RISK FACTORS"])
    xom = client.get("/api/companies/TICKER:XOM/risk-factors").json()["risks"]
    assert len(xom) == 2 and sum(bool(r["mitigations"]) for r in xom) == 1 and sum(len(r["mitigations"]) for r in xom) == 5
    with transaction(pg) as s:
        plain = Company(name="No Risks AG")
        s.add(plain)
        s.flush()
        plain_id = plain.id
    r = client.get(f"/api/companies/{plain_id}/risk-factors")
    assert r.status_code == 200 and r.json() == {"filing": None, "risks": []}
    r = client.get("/api/companies/TICKER:NOPE/risk-factors")
    assert (r.status_code, r.json()["detail"]) == (404, "Company not found")


def test_reuses_a_company_with_the_cik(pg):  # AC-4
    from arp.api.main import app
    from arp.db.companies import resolve
    from arp.db.models import IdScheme
    from arp.db.session import transaction

    with transaction(pg) as s:
        earlier = resolve(s, [(IdScheme.CIK, "797468")], name="Occidental", allow_create=True).company_id
    assert _import().exit_code == 0
    hits = TestClient(app).get("/api/companies", params={"q": "Occidental"}).json()
    assert [h["id"] for h in hits] == [str(earlier)]


def _copy(tmp_path) -> Path:
    d = tmp_path / "rv"
    shutil.copytree(DATA, d, ignore=shutil.ignore_patterns("*.py"))
    return d


def test_unknown_ticker_is_skipped(pg, tmp_path):  # AC-18
    d = _copy(tmp_path)
    (d / "views" / "ZZZ").mkdir()
    (d / "views" / "ZZZ" / "2025.json").write_text(json.dumps({"company_id": "ZZZ", "fiscal_year": 2025, "status": "ok", "risks": [
        {"id": "r1", "heading": "A risk.", "category": None, "theme": "other", "mitigations": []}]}))
    r = _import(d)
    assert r.exit_code == 1
    lines = r.output.splitlines()
    assert "skip ZZZ: not in companies.csv" in lines
    assert sum(x.startswith("ok ") for x in lines) == 20


def test_view_with_bad_status_is_skipped(pg, tmp_path):  # AC-19
    from arp.db.companies import lookup
    from arp.db.models import CompanyFact
    from arp.db.session import transaction

    d = _copy(tmp_path)
    oxy = json.loads((d / "views" / "OXY" / "2025.json").read_text())
    shutil.rmtree(d / "views")
    (d / "views" / "OXY").mkdir(parents=True)
    (d / "views" / "OXY" / "2025.json").write_text(json.dumps({**oxy, "status": "no_section"}))
    r = _import(d)
    assert r.exit_code == 1 and "skip OXY: status no_section" in r.output.splitlines()
    with transaction(pg) as s:
        cid = lookup(s, "UNIVERSE", "OXY")
        assert cid is None or not s.scalar(select(func.count()).select_from(CompanyFact).where(
            CompanyFact.company_id == cid, CompanyFact.field_id == "risk_factor"))


def test_other_risk_view_commands_need_no_postgres(monkeypatch, tmp_path):  # AC-27
    from arp.cli import app
    from arp.config import get_settings

    monkeypatch.delenv("ARP_POSTGRES_DSN", raising=False)
    monkeypatch.setenv("ARP_ANTHROPIC_API_KEY", "test-key")  # batch builds its model client before reading the manifest
    get_settings.cache_clear()
    monkeypatch.setattr(sys, "argv", ["arp", "risk-view", "run", "--help"])
    assert CliRunner().invoke(app, ["risk-view", "run", "--help"]).exit_code == 0
    manifest = tmp_path / "m.csv"
    manifest.write_text(f"company_id,year,path\nX,2025,{tmp_path / 'gone.pdf'}\n")
    monkeypatch.setattr(sys, "argv", ["arp", "risk-view", "batch"])
    r = CliRunner().invoke(app, ["risk-view", "batch", "--manifest", str(manifest), "--out", str(tmp_path / "o")])
    assert r.exit_code == 1 and f"Missing file: {tmp_path / 'gone.pdf'}" in r.output
    assert "ARP_POSTGRES_DSN" not in r.output
    get_settings.cache_clear()


sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))
import load_showcase_pack as loader  # noqa: E402


def test_showcase_step(pg, imported, capsys):  # AC-20
    assert loader.main(["--only", "us_risk_factors"]) == 0
    assert capsys.readouterr().out.splitlines() == [f"ok us_risk_factors: {TOTAL} (0 new)"]


def test_showcase_step_without_dsn(monkeypatch, capsys):  # AC-20b
    from arp.config import get_settings

    monkeypatch.delenv("ARP_POSTGRES_DSN", raising=False)
    get_settings.cache_clear()
    assert loader.main(["--only", "us_risk_factors"]) == 1
    assert capsys.readouterr().out.splitlines() == [
        "FAIL us_risk_factors: ARP_POSTGRES_DSN is required: Postgres is the system of record."]
    get_settings.cache_clear()
