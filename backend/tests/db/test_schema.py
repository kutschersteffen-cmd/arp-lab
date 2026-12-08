from __future__ import annotations

from datetime import UTC, date, datetime

import pytest
from sqlalchemy import inspect, text
from sqlalchemy.exc import DataError, IntegrityError

from arp.db import models as m
from arp.db.session import engine, transaction

TABLES = {
    "companies", "company_identifiers", "fields", "field_definitions", "data_schemas", "data_schema_fields",
    "provider_metric_codes", "runs", "run_companies", "run_results", "run_errors", "run_held_documents",
    "documents", "data_sources", "source_loads", "field_observations", "value_citations", "review_items",
    "review_decisions", "review_cosigns", "company_facts", "review_item_observations",
}


def test_tables_exist(pg):
    assert set(inspect(engine(pg)).get_table_names()) >= TABLES


def _fact_setup(session):
    c = m.Company(name="Acme")
    session.add_all([c, m.Field(field_id="fld_ab12", kind=m.FieldKind.EXTRACTED)])
    session.flush()
    session.add(m.FieldDefinition(field_id="fld_ab12", version=1, name="n", data_type="number", definition={}))
    session.flush()
    obs = m.FieldObservation(
        company_id=c.id, field_id="fld_ab12", field_version=1, source_kind=m.SourceKind.MANUAL, value=1,
        value_state=m.ValueState.FOUND,
    )
    session.add(obs)
    session.flush()
    return c.id, obs.id


def _fact(cid, oid, valid_to=None):
    return m.CompanyFact(
        company_id=cid, field_id="fld_ab12", period_end=date(2025, 12, 31), value=1, status=m.FactStatus.APPROVED,
        observation_id=oid, valid_to=valid_to,
    )


def test_second_current_fact_is_rejected(pg):
    with pytest.raises(IntegrityError), transaction(pg) as s:
        cid, oid = _fact_setup(s)
        s.add_all([_fact(cid, oid), _fact(cid, oid)])


def test_closed_fact_allows_new_current(pg):
    with transaction(pg) as s:
        cid, oid = _fact_setup(s)
        s.add_all([_fact(cid, oid, valid_to=datetime.now(UTC)), _fact(cid, oid)])


def test_bad_field_id_rejected(pg):
    for bad in ("Scope 1", "prov:msci", "x:y"):
        with pytest.raises(IntegrityError), transaction(pg) as s:
            s.add(m.Field(field_id=bad, kind=m.FieldKind.EXTRACTED))
    with transaction(pg) as s:
        s.add_all([
            m.Field(field_id=ok, kind=m.FieldKind.EXTRACTED)
            for ok in ("eut_reporting_year", "climate_scope1_tco2e", "fld_ab12cd34ef56", "theme:net_zero", "vote:acme:2026_agm")
        ])
        s.add(m.Field(field_id="prov:msci:carbon_emissions_scope_1", kind=m.FieldKind.PROVIDER))


def test_active_alias_unique(pg):
    with transaction(pg) as s:
        c = m.Company(name="A")
        s.add(c)
        s.flush()
        cid = c.id
        s.add(m.CompanyIdentifier(company_id=cid, scheme=m.IdScheme.LEI, value="X"))
    with pytest.raises(IntegrityError), transaction(pg) as s:
        s.add(m.CompanyIdentifier(company_id=cid, scheme=m.IdScheme.LEI, value="X"))
    with transaction(pg) as s:
        s.add(m.CompanyIdentifier(company_id=cid, scheme=m.IdScheme.LEI, value="X", valid_to=date(2020, 1, 1)))


def test_unknown_decision_rejected(pg):
    with transaction(pg) as s:
        c = m.Company(name="A")
        s.add_all([c, m.Run(run_id="r1", run_type="extraction", status=m.RunStatus.PENDING)])
        s.flush()
        item = m.ReviewItem(run_id="r1", company_id=c.id, item_key="k", payload={})
        s.add(item)
        s.flush()
        item_id = item.id
        s.add(m.ReviewDecision(run_id="r1", review_item_id=item_id, decision=m.DecisionKind.APPROVE, row={}))
    with pytest.raises(DataError, match="invalid input value for enum"), transaction(pg) as s:
        s.execute(
            text("INSERT INTO review_decisions (run_id, review_item_id, decision, row) VALUES ('r1', :i, 'maybe', '{}')"),
            {"i": item_id},
        )


def test_two_current_facts_without_period_are_rejected(pg):
    with pytest.raises(IntegrityError), transaction(pg) as s:
        cid, oid = _fact_setup(s)
        a, b = _fact(cid, oid), _fact(cid, oid)
        a.period_end = b.period_end = None
        s.add_all([a, b])
