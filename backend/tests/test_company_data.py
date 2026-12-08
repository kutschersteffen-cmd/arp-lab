"""`arp db companies classify` and `show` (spec company-data-model, slice 1: AC-3..AC-14, AC-16, AC-17)."""

from datetime import date

import pytest
from sqlalchemy import select
from typer.testing import CliRunner

from arp.cli.db import db_app
from arp.cli.theme import theme_app
from arp.db import models as m
from arp.db.companies import resolve
from arp.db.session import transaction

HEADER = "ref,scheme,code,share_pct,basis,source"
NACE = "TICKER:AAA,NACE2.1,20.11,60,reported,csv"
GICS = "ISIN:US0000000001,GICS,151010,,reported,csv"
EDGE_HEADER = "supplier_key,supplier_name,customer_key,customer_name,revenue_share,source_doc,source_passage,effective_date,published_at"
EDGE = "TICKER:AAA,A,TICKER:BBB,B,0.25,doc1,We supply B.,2025-01-01,2025-03-01"


@pytest.fixture
def companies(pg):
    with transaction(pg) as s:
        for name, isin, ticker in (("Alpha Supply Inc", "US0000000001", "AAA"), ("Beta Parts GmbH", "DE0000000002", "BBB")):
            cid = resolve(s, [(m.IdScheme.ISIN, isin)], name=name, allow_create=True).company_id
            s.add(m.CompanyIdentifier(company_id=cid, scheme="TICKER", value=ticker))


def _classify(tmp_path, *rows):
    path = tmp_path / "c.csv"
    path.write_text("\n".join([HEADER, *rows]) + "\n")
    return CliRunner().invoke(db_app, ["companies", "classify", "--csv", str(path)])


def _show(ref):
    return CliRunner().invoke(db_app, ["companies", "show", ref])


def _stored(pg, scheme=None):
    with transaction(pg) as s:
        q = select(m.CompanyClassification.scheme, m.CompanyClassification.share_pct, m.CompanyClassification.valid_to)
        if scheme:
            q = q.where(m.CompanyClassification.scheme == scheme)
        return [tuple(r) for r in s.execute(q.order_by(m.CompanyClassification.id))]


def test_classify_then_show(companies, tmp_path):  # AC-3, AC-4
    res = _classify(tmp_path, NACE, GICS)
    assert res.exit_code == 0 and res.stdout == "2 rows, 2 new, 0 changed\n"
    assert _show("TICKER:AAA").stdout.splitlines() == [
        "Alpha Supply Inc", "GICS 151010 -% reported (csv)", "NACE2.1 20.11 60% reported (csv)"]


def test_same_file_again_changes_nothing(companies, tmp_path):  # AC-5
    _classify(tmp_path, NACE, GICS)
    assert _classify(tmp_path, NACE, GICS).stdout == "2 rows, 0 new, 0 changed\n"


def test_changed_share_closes_the_current_row(companies, pg, tmp_path):  # AC-6, AC-7, AC-8
    _classify(tmp_path, NACE, GICS)
    res = _classify(tmp_path, NACE.replace(",60,", ",40,"))
    assert res.stdout == "1 rows, 0 new, 1 changed\n"
    lines = _show("TICKER:AAA").stdout
    assert "NACE2.1 20.11 40% reported (csv)" in lines and "60%" not in lines
    rows = _stored(pg, "NACE2.1")
    assert [(float(sh), vt) for _s, sh, vt in rows] == [(60.0, date.today()), (40.0, None)]


def test_share_is_shown_without_trailing_zeros(companies, tmp_path):
    _classify(tmp_path, NACE.replace(",60,", ",12.50,"))
    assert "NACE2.1 20.11 12.5% reported (csv)" in _show("TICKER:AAA").stdout


@pytest.mark.parametrize(("rows", "message"), [
    ([GICS, "TICKER:AAA,XYZ,1,,reported,csv"], "row 2: unknown scheme XYZ"),  # AC-9
    (["TICKER:ZZZ,GICS,151010,,reported,csv"], "row 1: unknown company TICKER:ZZZ"),  # AC-11
    (["TICKER:AAA,GICS,151010,120,reported,csv"], "row 1: share_pct must be greater than 0 and at most 100"),  # AC-12
    (["TICKER:AAA,GICS,151010,0,reported,csv"], "row 1: share_pct must be greater than 0 and at most 100"),
    (["TICKER:AAA,GICS,151010,NaN,reported,csv"], "row 1: share_pct must be greater than 0 and at most 100"),
    (["TICKER:AAA,GICS,151010,,guessed,csv"], "row 1: unknown basis guessed"),  # AC-13
    (["TICKER:AAA,GICS,,,reported,csv"], "row 1: code is required"),
    (["TICKER:AAA,GICS,151010,,reported,"], "row 1: source is required"),
    ([GICS.replace("ISIN:US0000000001", "TICKER:AAA"), GICS], "row 2: duplicate GICS 151010"),  # AC-14
])
def test_a_bad_row_fails_the_file_and_writes_nothing(companies, pg, tmp_path, rows, message):  # AC-10
    res = _classify(tmp_path, *rows)
    assert res.exit_code == 1 and message in res.stderr
    assert _stored(pg) == []


def test_missing_column(companies, tmp_path):
    path = tmp_path / "c.csv"
    path.write_text("ref,scheme,code\nTICKER:AAA,GICS,1\n")
    res = CliRunner().invoke(db_app, ["companies", "classify", "--csv", str(path)])
    assert res.exit_code == 1 and "missing column: share_pct" in res.stderr


def test_show_unknown_company(companies):
    res = _show("TICKER:QQQ")
    assert res.exit_code == 1 and "unknown company TICKER:QQQ" in res.stderr


def test_show_lists_relations_of_both_directions(companies, tmp_path):  # AC-15..AC-17
    path = tmp_path / "e.csv"
    path.write_text(f"{EDGE_HEADER}\n{EDGE}\n")
    res = CliRunner().invoke(theme_app, ["edges", "import", "--csv", str(path)])
    assert res.exit_code == 0 and res.stdout == "1 rows, 1 new\n"
    assert "supplier_of Beta Parts GmbH (csv)" in _show("TICKER:AAA").stdout.splitlines()
    assert "<- supplier_of Alpha Supply Inc (csv)" in _show("TICKER:BBB").stdout.splitlines()


@pytest.mark.parametrize(("edge", "message"), [
    (EDGE.replace("0.25", "0.3"), "row 1: an edge with this supplier, customer, effective_date and published_at is already stored with different values"),  # AC-19
    (EDGE.replace("TICKER:BBB", "TICKER:QQQ"), "row 1: unknown company TICKER:QQQ"),  # AC-20
    (EDGE.replace("0.25", "1.5"), "row 1: revenue_share must be greater than 0 and at most 1"),  # AC-22
    (EDGE.replace("TICKER:BBB", "ISIN:US0000000001"), "row 1: a company cannot supply itself"),  # AC-23
])
def test_edge_import_refusals(companies, pg, tmp_path, edge, message):
    path = tmp_path / "e.csv"
    path.write_text(f"{EDGE_HEADER}\n{EDGE}\n")
    CliRunner().invoke(theme_app, ["edges", "import", "--csv", str(path)])
    before = len(_relations(pg))
    path.write_text(f"{EDGE_HEADER}\n{edge}\n")
    res = CliRunner().invoke(theme_app, ["edges", "import", "--csv", str(path)])
    assert res.exit_code == 1 and message in res.stderr
    assert len(_relations(pg)) == before


def _relations(pg):
    with transaction(pg) as s:
        return list(s.scalars(select(m.CompanyRelation.id)))


def test_show_prints_one_line_per_pair_for_the_version_in_force(companies, pg, tmp_path):
    path = tmp_path / "e.csv"
    newer = EDGE.replace("2025-01-01", "2025-06-01").replace("2025-03-01", "2025-07-01").replace("doc1", "doc2")
    future = EDGE.replace("2025-01-01", "2999-01-01").replace("2025-03-01", "2999-02-01").replace("0.25", "0.5")
    path.write_text(f"{EDGE_HEADER}\n{EDGE}\n{newer}\n{future}\n")
    assert CliRunner().invoke(theme_app, ["edges", "import", "--csv", str(path)]).exit_code == 0
    assert [line for line in _show("TICKER:AAA").stdout.splitlines() if line.startswith("supplier_of")] == [
        "supplier_of Beta Parts GmbH (csv)"]
