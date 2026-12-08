"""`arp db companies export-universe` and `filings-coverage` (spec company-data-model, slice 4: AC-74..AC-79)."""

import csv
from datetime import date

import pytest
from typer.testing import CliRunner

from arp.cli.db import db_app
from arp.db import models as m
from arp.db import postgres_models as pm
from arp.db.companies import resolve
from arp.db.session import transaction
from arp.universe import load_company_universe

COMPANIES = (
    ("Alpha Supply Inc", "US0000000001", "United States", "AAA"),
    ("Beta Parts GmbH", "DE0000000002", "Germany", None),
    ("Gamma plc", "GB0000000003", "United Kingdom", None),
    ("Delta Old SA", "FR0000000004", "France", None),
)


@pytest.fixture
def portfolio(pg):
    """P1 holds Alpha, Beta, Gamma on 2026-11-02 and Delta only on 2026-10-01; Alpha has a recent 10-K, Beta an old report."""
    ids = {}
    with transaction(pg) as s:
        for name, isin, country, ticker in COMPANIES:
            c = resolve(s, [(m.IdScheme.ISIN, isin)], name=name, allow_create=True)
            s.get(m.Company, c.company_id).country = country
            if ticker:
                s.add(m.CompanyIdentifier(company_id=c.company_id, scheme="TICKER", value=ticker))
            ids[name] = c.company_id
            s.add(pm.SecurityModel(security_id=isin, isin=isin, name=name, asset_class="equity", currency="EUR"))
        s.flush()
        for name, isin, *_ in COMPANIES:
            day = "2026-10-01" if name.startswith("Delta") else "2026-11-02"
            s.add(pm.HoldingModel(portfolio_id="P1", security_id=isin, as_of_date=day, company_id=ids[name]))
        s.add(m.Document(doc_id="d1", company_id=ids["Alpha Supply Inc"], doc_type="10-K", title="t", content_key="k1",
                         published_at=date(2026, 3, 1)))
        s.add(m.Document(doc_id="d2", company_id=ids["Beta Parts GmbH"], doc_type="annual_report", title="t", content_key="k2",
                         published_at=date(2024, 3, 1)))
    return ids


def _invoke(*args):
    return CliRunner().invoke(db_app, ["companies", *args])


def test_export_universe_writes_the_latest_holdings(portfolio, tmp_path):  # AC-74, AC-75
    out = tmp_path / "u.csv"
    res = _invoke("export-universe", "--portfolio", "P1", "--out", str(out))
    assert res.exit_code == 0 and res.stdout == f"3 companies written to {out}\n"
    rows = list(csv.DictReader(out.open()))
    assert list(rows[0]) == ["company_id", "entity_id", "name", "ticker", "cik", "lei", "isin", "country", "sector"]
    assert [r["name"] for r in rows] == ["Alpha Supply Inc", "Beta Parts GmbH", "Gamma plc"]
    alpha = rows[0]
    assert alpha["entity_id"] == alpha["company_id"] == str(portfolio["Alpha Supply Inc"])
    assert (alpha["ticker"], alpha["isin"], alpha["cik"]) == ("AAA", "US0000000001", "")


def test_the_universe_loads_with_entity_ids(portfolio, tmp_path):  # AC-76
    out = tmp_path / "u.csv"
    _invoke("export-universe", "--portfolio", "P1", "--out", str(out))
    refs = load_company_universe(out)
    assert len(refs) == 3 and all(r.entity_id for r in refs)


def test_filings_coverage_counts_by_country(portfolio):  # AC-77
    res = _invoke("filings-coverage", "--portfolio", "P1", "--as-of", "2026-12-05")
    assert res.exit_code == 0
    assert res.stdout.splitlines() == ["Germany: 0/1", "United Kingdom: 0/1", "United States: 1/1", "total: 1/3"]


def test_filings_coverage_lists_the_missing(portfolio, tmp_path):  # AC-78
    out = tmp_path / "m.csv"
    _invoke("filings-coverage", "--portfolio", "P1", "--as-of", "2026-12-05", "--missing", str(out))
    assert out.read_text().splitlines() == [
        "name,isin,country", "Beta Parts GmbH,DE0000000002,Germany", "Gamma plc,GB0000000003,United Kingdom"]


@pytest.mark.parametrize("args", [["export-universe", "--out", "u.csv"], ["filings-coverage"]])
def test_unknown_portfolio_exits_1(pg, args):  # AC-79
    res = _invoke(*args, "--portfolio", "NOPE")
    assert res.exit_code == 1 and "unknown portfolio NOPE" in res.output


def test_an_unwritable_out_path_is_a_message_not_a_traceback(portfolio, tmp_path):
    res = _invoke("export-universe", "--portfolio", "P1", "--out", str(tmp_path / "nope" / "u.csv"))
    assert res.exit_code == 1 and "No such file" in res.output and res.exception.__class__ is SystemExit
