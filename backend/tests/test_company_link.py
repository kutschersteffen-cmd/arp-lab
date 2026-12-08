"""`arp db companies link` and the hardened `companies merge` (spec company-data-model, slice 2: AC-62..AC-73)."""

import os
import uuid
from datetime import date

import pytest
from alembic import command
from sqlalchemy import create_engine, make_url, pool, select, text
from typer.testing import CliRunner

from arp.cli.db import db_app
from arp.db import models as m
from arp.db.companies import merge, resolve
from arp.db.observations import ObservationIn, record
from arp.db.session import transaction

ISIN_A = "US0000000001"


@pytest.fixture
def db(monkeypatch):
    """A new database at Alembic head (the vote and stewardship `company_uuid` columns are not in the shared test
    schema), also the app's DSN. Dropped afterwards."""
    from arp.config import get_settings
    from arp.db.migrations import alembic_config

    base = os.environ.get("ARP_TEST_POSTGRES_DSN")
    if not base:
        pytest.fail("ARP_TEST_POSTGRES_DSN is required: docker compose up -d postgres", pytrace=False)
    name = f"arp_link_{uuid.uuid4().hex[:10]}"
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


def _cli(*args):
    return CliRunner().invoke(db_app, ["companies", *args])


def _company(s, isin, name):
    return resolve(s, [("ISIN", isin)], name=name, allow_create=True).company_id


def _link_fixture(db):
    """AC-62's fixture: companies A and B; meeting M1 (A's ISIN) with items and a decision; M2 (unknown ISIN);
    security S1 held by P1; engagement E1 of the stw company wrdemo_a (company_uuid = A)."""
    with transaction(db) as s:
        a, b = _company(s, ISIN_A, "Alpha Supply Inc"), _company(s, "DE0000000002", "Beta Parts GmbH")
        for table, cols in (
            ("stw_companies", "company_id, source, external_id, company_uuid) VALUES ('wrdemo_a', 't', 'a', :a"),
            ("vote_meetings", "meeting_id, source, external_id, isin) VALUES ('M1', 't', 'm1', 'US0000000001'), ('M2', 't', 'm2', 'XS9999999999'"),
            ("vote_items", "item_id, source, external_id, meeting_id) VALUES ('M1-1', 't', 'i1', 'M1'), ('M1-2', 't', 'i2', 'M1'"),
            ("vote_decisions", "decision_id, source, external_id, item_id, vote) VALUES ('D1', 't', 'd1', 'M1-1', 'for'"),
            ("stw_engagements", "engagement_id, source, external_id, company_id) VALUES ('E1', 't', 'e1', 'wrdemo_a'"),
        ):
            s.execute(text(f"INSERT INTO {table} ({cols})"), {"a": a})
        s.execute(text("INSERT INTO securities (security_id, isin, name, asset_class, currency) VALUES (:i, :i, 'S', 'equity', 'USD')"), {"i": ISIN_A})
        s.execute(text("INSERT INTO holdings (portfolio_id, security_id, as_of_date) VALUES ('P1', :i, '2026-11-02')"), {"i": ISIN_A})
    return a, b


def _one(db, sql, **params):
    with transaction(db) as s:
        return s.execute(text(sql), params).scalar()


def test_link_fills_every_empty_reference_once(db):  # AC-62..AC-65
    a, _ = _link_fixture(db)
    out = _cli("link")
    assert (out.exit_code, out.stdout) == (0, "1 vote meetings, 2 vote items, 1 vote decisions, 1 securities, 1 holdings, 1 engagements linked\n")
    assert _one(db, "SELECT company_uuid FROM vote_meetings WHERE meeting_id='M1'") == a
    assert _one(db, "SELECT company_uuid FROM vote_meetings WHERE meeting_id='M2'") is None
    assert _one(db, "SELECT company_id FROM holdings") == a and _one(db, "SELECT company_uuid FROM securities") == a
    assert _cli("link").stdout == "0 vote meetings, 0 vote items, 0 vote decisions, 0 securities, 0 holdings, 0 engagements linked\n"


def test_link_never_overwrites_a_filled_reference(db):  # AC-66
    _, b = _link_fixture(db)
    with transaction(db) as s:
        s.execute(text("UPDATE vote_meetings SET company_uuid = :b WHERE meeting_id='M1'"), {"b": b})
    _cli("link")
    assert _one(db, "SELECT company_uuid FROM vote_meetings WHERE meeting_id='M1'") == b


def _two(db):
    with transaction(db) as s:
        return _company(s, ISIN_A, "Alpha"), _company(s, "DE0000000002", "Beta")


def test_merge_drops_relations_between_the_two_and_repoints_company_uuid_columns(db):  # AC-67, AC-68, AC-71
    a, b = _two(db)
    with transaction(db) as s:
        s.add(m.CompanyRelation(subject_id=a, object_id=b, kind="supplier_of", source="t",
                                effective_date=date(2025, 1, 1), published_at=date(2025, 1, 1)))
        s.execute(text("INSERT INTO stw_companies (company_id, source, external_id, company_uuid) VALUES ('wrdemo_b', 't', 'b', :b)"), {"b": b})
    out = _cli("merge", str(a), str(b))
    assert (out.exit_code, out.stdout) == (0, f"Merged {b} into {a}.\n")
    assert _one(db, "SELECT count(*) FROM company_relations WHERE subject_id = object_id") == 0
    assert _one(db, "SELECT company_uuid FROM stw_companies WHERE company_id='wrdemo_b'") == a


def test_merge_closes_the_dropped_current_classification_both_have(db):  # AC-69
    a, b = _two(db)
    with transaction(db) as s:
        for company, code in ((a, "151010"), (b, "151010")):
            s.add(m.CompanyClassification(company_id=company, scheme="GICS", code=code, basis="reported", source="csv"))
        s.add(m.CompanyClassification(company_id=b, scheme="NACE2.1", code="20.11", basis="reported", source="csv"))
    _cli("merge", str(a), str(b))
    lines = _cli("show", str(a)).stdout.splitlines()
    assert [ln for ln in lines if "GICS" in ln or "NACE" in ln] == ["GICS 151010 -% reported (csv)", "NACE2.1 20.11 -% reported (csv)"]


def test_merge_keeps_the_kept_companys_current_fact(db):  # AC-70
    a, b = _two(db)
    with transaction(db) as s:
        for company, value in ((a, 1000), (b, 999)):
            record(s, [ObservationIn(
                company_id=company, field_id="revenue", field_version=1, source_kind=m.SourceKind.EXTRACTION,
                period_end=date(2025, 12, 31), value=value, value_state=m.ValueState.FOUND, route=m.Route.AUTO_ACCEPT)])
    with transaction(db) as s:
        merge(s, a, b)
    with transaction(db) as s:
        current = s.scalars(select(m.CompanyFact.value).where(m.CompanyFact.company_id == a, m.CompanyFact.valid_to.is_(None))).all()
    assert current == [1000]


def test_a_refused_merge_exits_1_and_leaves_no_alias(db):  # AC-72, AC-73
    a, b = _two(db)
    with transaction(db) as s:
        s.add(m.Run(run_id="r1", run_type="extraction", status=m.RunStatus.COMPLETED))
        s.flush()
        s.add_all(m.RunCompany(run_id="r1", company_id=c, ordinal=i, ref={}) for i, c in enumerate((a, b)))
    out = _cli("merge", str(a), str(b))
    assert out.exit_code == 1 and out.output.splitlines()[0].startswith("merge failed: ")
    assert _one(db, "SELECT count(*) FROM company_identifiers WHERE scheme='MERGED_INTO'") == 0
