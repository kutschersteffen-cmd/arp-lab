"""The Company Ledger API (spec company-data-model, slice 6: AC-91..AC-105)."""

import json
import os
import uuid
from datetime import UTC, date, datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, make_url, pool, text
from typer.testing import CliRunner

from arp.api.main import app
from arp.cli.db import db_app
from arp.cli.theme import theme_app
from arp.db import models as m
from arp.db.companies import resolve
from arp.db.company_ledger import ledger
from arp.db.company_list import Point, metrics_of, top_segment
from arp.db.observations import ObservationIn, record
from arp.db.session import transaction

ALPHA, DELTA = "ISIN:US0000000001", "ISIN:DE0000000004"


def _constituent(isin, name, country, industry, fin, **kw):
    return {"isin": isin, "name": name, "country": country, "sector": "Industrials", "industry": industry, "nace21": None,
            "sec_cik": None, "ticker": None, "live_company_id": None, "fin": fin, **kw}


STRATA = {
    "generated_at": "2026-12-05T08:24:49Z",
    "msci_world": {"constituents": [
        _constituent("US0000000001", "Alpha Supply Inc", "United States", "Chemicals", {
            "fy": 2025, "rev_m": 1000, "capex_m": 100, "rnd_m": 50, "fin_tier": "tier2_sec_xbrl",
            "history": [{"fy": 2024, "rev_m": 900}]}, sec_cik="0000000001", ticker="AAA", nace21="20.11"),
        _constituent("DE0000000004", "Delta Werke AG", "Germany", "Electrical Equipment",
                     {"fy": 2025, "rev_m": 400, "fin_tier": "tier1_deep", "history": []}, ticker="DLT",
                     nace21="27.11", live_company_id="ESEF:DLT"),
        _constituent("FR0000000005", "Epsilon SE", "France", "Widget Making",
                     {"fy": 2024, "rev_m": 500, "fin_tier": "tier2_ec_jrc_audited", "history": []}),
    ]},
    "companies": [{"company_id": "ESEF:DLT", "totals": {"period_end": "2025-09-30"}, "breakdowns": [
        {"metric": "revenue", "axis_kind": "segment", "items": [
            {"name": "Grid", "value_usd": 300_000_000}, {"name": "Drives", "value_usd": 100_000_000}]}]}],
}
EDGE = ("supplier_key,supplier_name,customer_key,customer_name,revenue_share,source_doc,source_passage,effective_date,published_at\n"
        "ISIN:US0000000001,A,ISIN:DE0000000004,D,0.1,doc1,We supply Delta.,2025-01-01,2025-03-01\n")


@pytest.fixture
def ledger_fixture(pg, tmp_path):
    """AC-28 done, a 10-K of Alpha published 2026-03-01 and the Alpha -> Delta supply edge."""
    (tmp_path / "d.json").write_text(json.dumps(STRATA))
    assert CliRunner().invoke(db_app, ["companies", "import-strata", "--dataset", str(tmp_path / "d.json")]).exit_code == 0
    (tmp_path / "e.csv").write_text(EDGE)
    assert CliRunner().invoke(theme_app, ["edges", "import", "--csv", str(tmp_path / "e.csv")]).exit_code == 0
    with transaction(pg) as s:
        alpha = resolve(s, [("ISIN", "US0000000001")], name="", allow_create=False).company_id
        s.add(m.Document(doc_id="doc_a", company_id=alpha, doc_type="10-K", title="Alpha 10-K", content_key="k1",
                         source_url="https://example.com/alpha.htm", published_at=date(2026, 3, 1)))
    return TestClient(app)


def _get(client, path, **params):
    return client.get(path, params=params)


def _tab(client, ref, tab):
    r = _get(client, f"/api/companies/{ref}/ledger", tab=tab)
    assert r.status_code == 200, r.text
    return r.json()["content"]


def test_list_orders_by_revenue_then_name(ledger_fixture):  # AC-91
    r = _get(ledger_fixture, "/api/company-list")
    assert r.status_code == 200 and r.json()["total"] == 3
    assert [x["name"] for x in r.json()["rows"]] == ["Alpha Supply Inc", "Epsilon SE", "Delta Werke AG"]


def test_list_row_figures(ledger_fixture):  # AC-92, AC-93
    rows = {x["name"]: x for x in _get(ledger_fixture, "/api/company-list").json()["rows"]}
    alpha = rows["Alpha Supply Inc"]
    assert alpha["ticker"] == "AAA" and alpha["revenue"] == {"value": 1000, "unit": "USD million", "fy": 2025}
    assert (alpha["capex_pct"], alpha["rnd_pct"]) == (10.0, 5.0)
    assert alpha["latest_filing"] == {"doc_id": "doc_a", "doc_type": "10-K", "fiscal_year": 2025, "source_url": "https://example.com/alpha.htm"}
    assert rows["Delta Werke AG"]["top_segment"] == {"name": "Grid", "share_pct": 75.0}
    assert rows["Epsilon SE"]["latest_filing"] is None and rows["Epsilon SE"]["top_segment"] is None


def test_list_filters(ledger_fixture):  # AC-94, AC-95
    by_country = _get(ledger_fixture, "/api/company-list", country="Germany").json()
    assert (by_country["total"], by_country["rows"][0]["name"]) == (1, "Delta Werke AG")
    by_nace = _get(ledger_fixture, "/api/company-list", nace="20").json()
    assert (by_nace["total"], by_nace["rows"][0]["name"]) == (1, "Alpha Supply Inc")
    assert _get(ledger_fixture, "/api/company-list", q="dlt").json()["total"] == 1  # an identifier, not the name
    assert _get(ledger_fixture, "/api/company-list", q="supply").json()["total"] == 1


def test_list_offers_every_country_the_other_filters_leave(ledger_fixture):
    everything = _get(ledger_fixture, "/api/company-list").json()["countries"]
    assert everything == ["France", "Germany", "United States"]
    assert _get(ledger_fixture, "/api/company-list", country="Germany").json()["countries"] == everything  # not narrowed by itself
    assert _get(ledger_fixture, "/api/company-list", nace="20").json()["countries"] == ["United States"]


def test_list_pages_keep_the_total(ledger_fixture):
    page = _get(ledger_fixture, "/api/company-list", limit=1, offset=1).json()
    assert (page["total"], [x["name"] for x in page["rows"]]) == (3, ["Epsilon SE"])


def test_list_by_portfolio_uses_its_latest_holdings(ledger_fixture, pg):
    with transaction(pg) as s:
        alpha = resolve(s, [("ISIN", "US0000000001")], name="", allow_create=False).company_id
        delta = resolve(s, [("ISIN", "DE0000000004")], name="", allow_create=False).company_id
        s.execute(text("INSERT INTO securities (security_id, name, asset_class, currency) VALUES ('S1', 'a', 'equity', 'USD')"))
        s.execute(text("""INSERT INTO holdings (portfolio_id, security_id, as_of_date, company_id) VALUES
            ('P1', 'S1', '2026-11-02', :a), ('P1', 'S1', '2026-10-01', :d)"""), {"a": alpha, "d": delta})
    rows = _get(ledger_fixture, "/api/company-list", portfolio="P1").json()
    assert [x["name"] for x in rows["rows"]] == ["Alpha Supply Inc"]
    assert _get(ledger_fixture, "/api/company-list", portfolio="NOPE").json()["total"] == 0


def test_head_of_the_profile_tab(ledger_fixture):  # AC-96
    r = _get(ledger_fixture, f"/api/companies/{ALPHA}/ledger")
    body = r.json()
    assert r.status_code == 200 and body["tab"] == "profile"
    head = body["head"]
    assert (head["revenue"]["value"], head["capex_pct"], head["latest_filing"]["doc_type"]) == (1000, 10.0, "10-K")
    assert head["ticker"] == "AAA" and head["parent"] is None
    assert {i["scheme"] for i in head["identifiers"]} >= {"ISIN", "TICKER", "CIK"}
    assert body["content"] == {"risks": [], "risk_count": 0, "concentration": {"top_segment": None}}


def test_unknown_company_and_tab(ledger_fixture):  # AC-97, AC-98
    r = _get(ledger_fixture, "/api/companies/TICKER:ZZZ/ledger")
    assert (r.status_code, r.json()["detail"]) == (404, "Company not found")
    assert _get(ledger_fixture, f"/api/companies/{ALPHA}/ledger", tab="bogus").status_code == 422


def test_trends_tab(ledger_fixture):  # AC-99
    content = _tab(ledger_fixture, ALPHA, "trends")
    assert content["years"] == [2024, 2025]
    assert [r["value"] for r in content["series"]["revenue"]] == [900, 1000]
    assert [r and r["value"] for r in content["series"]["capex"]] == [None, 100]
    assert content["cagr_pct"] == 11.1


def test_finances_tab_has_a_null_per_year_without_values(ledger_fixture):
    content = _tab(ledger_fixture, ALPHA, "finances")
    assert content["years"] == [2024, 2025]
    assert content["series"] == {"operating_income": [None, None], "free_cash_flow": [None, None], "net_debt": [None, None]}


def test_activities_tab(ledger_fixture):  # AC-100
    classes = {c["scheme"]: c for c in _tab(ledger_fixture, ALPHA, "activities")["classifications"]}
    assert classes["NACE2.1"]["marks"] == ["mapped"] and classes["GICS"]["marks"] == []
    assert _tab(ledger_fixture, ALPHA, "activities")["themes"] == []


def test_segments_tab(ledger_fixture):  # AC-101
    content = _tab(ledger_fixture, DELTA, "segments")
    assert content["fy"] == 2025
    assert content["axes"] == [{"axis": "segment", "items": [
        {"name": "Grid", "value": 300, "share_pct": 75.0}, {"name": "Drives", "value": 100, "share_pct": 25.0}]}]
    assert _tab(ledger_fixture, ALPHA, "segments") == {"fy": None, "axes": []}


def test_relations_tab(ledger_fixture):  # AC-102
    content = _tab(ledger_fixture, ALPHA, "relations")
    assert content["in"] == []
    (row,) = content["out"]
    assert (row["kind"], row["company"]["name"], row["share_pct"], row["quote"]) == ("supplier_of", "Delta Werke AG", 10, "We supply Delta.")
    assert [r["company"]["name"] for r in _tab(ledger_fixture, DELTA, "relations")["in"]] == ["Alpha Supply Inc"]


@pytest.fixture
def head_db(monkeypatch):
    """A new database at Alembic head (the vote and stewardship `company_uuid` columns are not in the shared test
    schema), also the app's DSN. Dropped afterwards."""
    from alembic import command

    from arp.config import get_settings
    from arp.db.migrations import alembic_config

    base = os.environ.get("ARP_TEST_POSTGRES_DSN")
    if not base:
        pytest.fail("ARP_TEST_POSTGRES_DSN is required: docker compose up -d postgres", pytrace=False)
    name = f"arp_ledger_{uuid.uuid4().hex[:10]}"
    admin = create_engine(base, poolclass=pool.NullPool, isolation_level="AUTOCOMMIT")
    dsn = make_url(base).set(database=name).render_as_string(hide_password=False)
    with admin.connect() as conn:
        conn.execute(text(f"CREATE DATABASE {name}"))
    try:
        command.upgrade(alembic_config(dsn), "head")
        monkeypatch.setenv("ARP_POSTGRES_DSN", dsn)
        get_settings.cache_clear()
        yield dsn
    finally:
        get_settings.cache_clear()
        with admin.connect() as conn:
            conn.execute(text(f"DROP DATABASE IF EXISTS {name} WITH (FORCE)"))
        admin.dispose()


def test_stewardship_tab(head_db):  # AC-103
    with transaction(head_db) as s:
        alpha = resolve(s, [("ISIN", "US0000000001")], name="Alpha Supply Inc", allow_create=True).company_id
        s.add(m.CompanyIdentifier(company_id=alpha, scheme="TICKER", value="AAA"))
        s.execute(text("INSERT INTO vote_meetings (meeting_id, source, company_uuid, meeting_date, meeting_type) "
                       "VALUES ('M1', 't', :a, '2026-05-01', 'AGM'), ('M2', 't', NULL, '2026-06-01', 'AGM')"), {"a": alpha})
        s.execute(text("INSERT INTO vote_items (item_id, source, meeting_id) VALUES ('I1', 't', 'M1'), ('I2', 't', 'M1')"))
        s.execute(text("INSERT INTO stw_companies (company_id, source, name, company_uuid) VALUES ('w1', 't', 'Alpha', :a)"), {"a": alpha})
        s.execute(text("INSERT INTO stw_engagements (engagement_id, source, company_id, company_uuid, status) "
                       "VALUES ('E1', 't', 'w1', :a, 'open')"), {"a": alpha})
    content = _tab(TestClient(app), "TICKER:AAA", "stewardship")
    assert [(v["meeting_id"], v["items"]) for v in content["votes"]] == [("M1", 2)]
    assert [(e["engagement_id"], e["status"]) for e in content["engagements"]] == [("E1", "open")]


def test_holdings_tab_without_a_store_says_so(ledger_fixture, pg):
    with transaction(pg) as s:
        content = ledger(s, resolve(s, [("ISIN", "US0000000001")], name="", allow_create=False).company_id, "holdings", today=date.today())
    assert content.content.model_dump() == {"holders": [], "holders_available": False}


def test_sources_tab(ledger_fixture, pg):  # AC-104
    with transaction(pg) as s:
        alpha = resolve(s, [("ISIN", "US0000000001")], name="", allow_create=False).company_id
        s.add_all([m.Run(run_id="r1", run_type="extraction", status=m.RunStatus.COMPLETED, created_at=datetime(2026, 12, 1, tzinfo=UTC)),
                   m.Run(run_id="r2", run_type="theme", status=m.RunStatus.COMPLETED, created_at=datetime(2026, 12, 2, tzinfo=UTC))])
        s.flush()
        s.add_all([m.RunCompany(run_id=r, company_id=alpha, ordinal=0, ref={"company_id": "AAA-uni"}) for r in ("r1", "r2")])
    content = _tab(ledger_fixture, ALPHA, "sources")
    assert [(d["doc_id"], d["doc_type"]) for d in content["documents"]] == [("doc_a", "10-K")]
    assert content["provider_loads"] == [{"source_label": "STRATA SEC XBRL", "as_of": "2026-12-05"}]
    assert content["argus_ledger"] == "AAA-uni" and [r["run_id"] for r in content["runs"]] == ["r2", "r1"]
    assert [t["run_id"] for t in _tab(ledger_fixture, ALPHA, "activities")["themes"]] == ["r2"]
    assert _tab(ledger_fixture, DELTA, "sources")["argus_ledger"] is None


def test_parent_shows_in_the_head(ledger_fixture, pg):
    with transaction(pg) as s:
        alpha = resolve(s, [("ISIN", "US0000000001")], name="", allow_create=False).company_id
        delta = resolve(s, [("ISIN", "DE0000000004")], name="", allow_create=False).company_id
        s.add(m.CompanyRelation(subject_id=alpha, object_id=delta, kind="parent_of", source="t",
                                effective_date=date(2025, 1, 1), published_at=date(2025, 1, 1)))
    assert _get(ledger_fixture, f"/api/companies/{DELTA}/ledger").json()["head"]["parent"]["name"] == "Alpha Supply Inc"


def test_pending_review_value_is_marked(ledger_fixture, pg):  # AC-105
    with transaction(pg) as s:
        alpha = resolve(s, [("ISIN", "US0000000001")], name="", allow_create=False).company_id
        record(s, [ObservationIn(
            company_id=alpha, field_id="tp_a_ambition_3", field_version=1, source_kind=m.SourceKind.EXTRACTION,
            period_end=date(2025, 12, 31), value="yes", value_state=m.ValueState.FOUND, route=m.Route.REVIEW)])
    (row,) = _tab(ledger_fixture, ALPHA, "transition")["rows"]
    assert (row["field_id"], row["status"], row["marks"], row["fy"]) == ("tp_a_ambition_3", "pending_review", ["pending_review"], 2025)
    assert row["label"] != "tp_a_ambition_3"  # the indicator's question


def test_the_top_segment_is_measured_on_the_revenue_it_sits_in():
    day = date(2025, 12, 31)
    points = [Point("prov:strata_sec_xbrl:revenue", day, "", 200.0, "USD million"),
              Point("prov:strata_sec_xbrl:revenue", day, "segment:A", 50.0, "USD million"),
              Point("prov:strata_sec_xbrl:revenue", date(2024, 12, 31), "segment:Old", 900.0, "USD million")]
    revenue = metrics_of(points, None).revenue
    assert top_segment(points, points[0]).model_dump() == {"name": "A", "share_pct": 25.0} and revenue.fy == 2025
    assert metrics_of([], None).top_segment is None


def test_a_list_page_costs_the_same_few_queries_for_every_row(ledger_fixture, pg):
    from sqlalchemy import event

    from arp.db.engine import get_engine

    statements: list[str] = []

    def count(conn, cursor, statement, parameters, context, executemany):  # noqa: ARG001
        statements.append(statement)

    engine = get_engine(pg)
    event.listen(engine, "before_cursor_execute", count)
    try:
        assert len(_get(ledger_fixture, "/api/company-list").json()["rows"]) == 3
    finally:
        event.remove(engine, "before_cursor_execute", count)
    assert len(statements) <= 8, f"{len(statements)} SQL statements for 3 companies"


def test_a_revenue_that_is_not_a_number_does_not_break_the_list(ledger_fixture, pg):
    with transaction(pg) as s:
        s.execute(text("UPDATE company_facts SET value = '\"n/a\"'::jsonb WHERE field_id LIKE 'prov:strata%revenue' AND basis = ''"
                       " AND company_id = (SELECT company_id FROM company_identifiers WHERE value = 'FR0000000005')"))
    r = _get(ledger_fixture, "/api/company-list")
    assert r.status_code == 200 and r.json()["total"] == 3
