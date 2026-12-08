"""Semantic layer Slice 2: entity resolver and the federated query engine (spec agent-semantic-layer-ontology)."""

from __future__ import annotations

import json
import uuid
from datetime import UTC, date, datetime
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from arp.api.auth import current_user
from arp.api.deps import settings_dep
from arp.api.main import app
from arp.config import Settings
from arp.core.auth import Principal
from tests.test_semantic_layer import _seed_fields

DEV = Principal(user_id="dev", name="dev", role="approver", roles=["snapshot_reader", "holdings_reader"])
SNAP = "2026-06-30"


@pytest.fixture
def portfolio_store(pg, tmp_path):
    from arp.storage.portfolio_store import PortfolioStore
    from arp.storage.postgres_portfolio_store import PostgresPortfolioStore

    return PostgresPortfolioStore(pg, PortfolioStore(tmp_path / "portfolios"))


@pytest.fixture
def engine(pg, portfolio_store):
    """wire(), with the data point and holdings adapters reading this test's PortfolioStore."""
    from arp.domains.data_hub.public import PortfolioHoldingsSource, PostgresFactSource
    from arp.platform.semantic.registry import register_semantic_adapters
    from arp.runtime.container import wire

    wire()
    register_semantic_adapters(FactSource=PostgresFactSource(store=portfolio_store),
                               HoldingsSource=PortfolioHoldingsSource(store=portfolio_store))
    yield portfolio_store
    wire()


@pytest.fixture
def as_user():
    def set_user(principal: Principal):
        app.dependency_overrides[current_user] = lambda: principal

    set_user(DEV)
    return set_user


@pytest.fixture
def client(engine, as_user):
    return TestClient(app)


# --- fixtures ------------------------------------------------------------------------------------------------


def _company(pg, universe_id: str, name: str, **ids) -> str:
    from arp.db import models as m
    from arp.db.companies import ensure_universe_company
    from arp.db.session import transaction

    with transaction(pg) as s:
        cid = ensure_universe_company(s, universe_id, name=name)
        for scheme, value in ids.items():
            s.add(m.CompanyIdentifier(company_id=cid, scheme=scheme.upper(), value=value))
    return str(cid)


def _source(pg, slug: str) -> int:
    from sqlalchemy import select

    from arp.db import models as m
    from arp.db.session import transaction

    with transaction(pg) as s:
        src = s.scalar(select(m.DataSource).where(m.DataSource.slug == slug))
        if src is None:
            src = m.DataSource(slug=slug, name=slug, kind=m.SourceKindDS.API, licence=m.Licence.INTERNAL_ONLY)
            s.add(src)
            s.flush()
        return src.source_id


def _seed_capex_fields(pg) -> None:
    """The two fields of `sch_transition_capex_v1` (the Slice 1 migration seeds them; tests build the schema
    without migrations)."""
    from arp.db.fields import SchemaRegistry
    from arp.schemas.datapoints import DataPointSchema, FieldDefinition

    fields = [FieldDefinition(field_id=f, name=f, description=f, data_type="currency_amount", unit="EUR",
                              extraction_instructions="-") for f in ("tp_aligned_capex_eur", "tp_total_capex_eur")]
    reg = SchemaRegistry(pg)
    saved = reg.save(DataPointSchema(schema_id="sch_capex_test", name="CapEx test", fields=fields))
    reg.release(saved.schema_id, saved.version)


def _fact(pg, company: str, value, *, field="t_capex", kind="provider", source: int | None = None,
          period="2025-12-31", unit="EUR", status=None, valid_from=None, created_at=None) -> int:
    from sqlalchemy import select

    from arp.db import models as m
    from arp.db.session import transaction

    with transaction(pg) as s:
        version = s.scalar(select(m.FieldDefinition.version).where(m.FieldDefinition.field_id == field))
        o = m.FieldObservation(
            company_id=uuid.UUID(company), field_id=field, field_version=version, source_kind=m.SourceKind(kind),
            source_id=source, period_end=date.fromisoformat(period), basis="", value=value,
            value_state=m.ValueState.FOUND, unit=unit,
            canonical_value=Decimal(str(value)) if unit == "EUR" else None, canonical_unit="EUR" if unit == "EUR" else None,
        )
        if created_at:
            o.created_at = created_at
        s.add(o)
        s.flush()
        if status:
            f = m.CompanyFact(company_id=o.company_id, field_id=field, period_end=o.period_end, basis="", value=value,
                              canonical_value=o.canonical_value, canonical_unit=o.canonical_unit,
                              status=m.FactStatus(status), observation_id=o.id)
            if valid_from:
                f.valid_from = valid_from
            s.add(f)
        return o.id


def _published(pg, company: str, value, *, valid_from: str, field="t_capex", period="2025-12-31") -> None:
    from arp.db.postgres_models import PublishedFactModel, ReleaseModel
    from arp.db.session import transaction

    with transaction(pg) as s:
        s.add(ReleaseModel(release_id="rel_1", doc_id="d1", content_key="k", storage_uri="u", issuer_key="A",
                           issuer_scheme="INTERNAL", run_id="r1", published_at=valid_from, published_by="u",
                           published_by_role="approver"))
        s.flush()
        s.add(PublishedFactModel(
            fact_id="pf_1", issuer_key="A", issuer_scheme="INTERNAL", field_id=field, period_end=period, basis="",
            value=value, unit="EUR", canonical_value=float(value), canonical_unit="EUR", state="published", citation={},
            source_run_id="r1", observed_at=valid_from, item_key="i1", version=1, valid_from=valid_from,
            release_id="rel_1", company_id=uuid.UUID(company),
        ))


def _datapoint(store, key: str, field: str, value, source: str, observed_at="2026-06-01T00:00:00+00:00") -> None:
    from arp.schemas.portfolio import DataPointObservation

    store.append_observation(DataPointObservation(company_id=key, field_id=field, field_name=field, value=value,
                                                  source=source, observed_at=observed_at))


def _portfolio(store, pid: str, positions: list[tuple[str, str | None, float]]) -> None:
    """positions: (security_id, universe company id or None, market value EUR)."""
    from arp.schemas.common import CompanyRef
    from arp.schemas.portfolio import Holding, Portfolio, SecurityRef

    store.save_portfolio(Portfolio(portfolio_id=pid, name=pid))
    for sid, company, _mv in positions:
        if company:
            store.save_company(CompanyRef(company_id=company, name=company))
        store.save_security(SecurityRef(security_id=sid, name=sid, asset_class="equity", currency="EUR", company_id=company))
    store.save_snapshot(pid, SNAP, [Holding(holder_id=pid, security_id=sid, as_of_date=SNAP, market_value_eur=mv)
                                    for sid, _c, mv in positions])


@pytest.fixture
def p1(pg, engine):
    """Fixture P1: A (MV 60, intensity 100), B (MV 30, intensity 250), H3 (MV 10, unresolved)."""
    a = _company(pg, "comp_a", "Company A", isin="DE000000000A")
    b = _company(pg, "comp_b", "Company B")
    _portfolio(engine, "p1", [("SEC_A", "comp_a", 60.0), ("SEC_B", "comp_b", 30.0), ("SEC_X", None, 10.0)])
    _datapoint(engine, "comp_a", "climate_carbon_intensity", 100.0, "internal_api")
    _datapoint(engine, "comp_b", "climate_carbon_intensity", 250.0, "internal_api")
    return a, b


def _post(client, path: str, body: dict):
    return client.post(f"/api/semantic/query/{path}", json=body)


# --- resolve_entities (AC-4) ---------------------------------------------------------------------------------


def test_resolve_entities_fuzzy_name_is_ambiguous(pg, client):  # AC-4
    a = _company(pg, "alpha_ag", "Alpha Energy AG", isin="DE000ALPHA01")
    b = _company(pg, "alpha_h", "Alpha Energy Holdings")
    resp = _post(client, "resolve-entities", {"query": "Alpha Energy", "kind": "company"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ambiguous"
    assert {c["company_uuid"] for c in body["candidates"]} == {a, b} and len(body["candidates"]) == 2
    for c in body["candidates"]:
        assert c["is_restricted"] is False and c["identifiers"]


def test_resolve_entities_exact_by_identifier_name_and_uuid(pg, client):
    from arp.db import models as m
    from arp.db.session import transaction

    a = _company(pg, "alpha_ag", "Alpha Energy AG", isin="DE000ALPHA01")
    _company(pg, "alpha_h", "Alpha Energy Holdings")
    with transaction(pg) as s:
        s.get(m.Company, uuid.UUID(a)).is_restricted = True
    for query in ("ISIN:DE000ALPHA01", "DE000ALPHA01", "alpha energy ag", a):
        body = _post(client, "resolve-entities", {"query": query}).json()
        assert body["status"] == "exact", query
        assert [c["company_uuid"] for c in body["candidates"]] == [a]
        assert body["candidates"][0]["is_restricted"] is True
    assert _post(client, "resolve-entities", {"query": "Nothing Like It"}).json() == {"status": "not_found", "candidates": []}


def test_resolve_entities_portfolio_and_unbuilt_kinds(pg, client, engine, monkeypatch, tmp_path):
    from arp.config import get_settings
    from arp.schemas.portfolio import Portfolio

    monkeypatch.setenv("ARP_RUNS_DIR", str(tmp_path / "runs"))
    monkeypatch.setenv("ARP_TAXONOMIES_DIR", str(tmp_path / "tax"))
    get_settings.cache_clear()

    engine.save_portfolio(Portfolio(portfolio_id="p_eq", name="Global Equity"))
    body = _post(client, "resolve-entities", {"query": "p_eq", "kind": "portfolio"}).json()
    assert body["status"] == "exact" and body["candidates"][0]["id"] == "p_eq"
    resp = _post(client, "resolve-entities", {"query": "x", "kind": "taxonomy"})  # the R&D Lab adapter answers (spec agent-catalog D3)
    assert (resp.status_code, resp.json()) == (200, {"status": "not_found", "candidates": []})


# --- query_facts (AC-6, AC-29, AC-37, AC-38, AC-46, AC-54, AC-55, AC-69) --------------------------------------


def test_bare_company_name_fails_closed(pg, client):
    _seed_fields(pg)
    resp = _post(client, "facts", {"company_ids": ["Alpha Energy"], "field_ids": ["t_capex"]})
    assert resp.status_code == 422
    assert resp.json()["detail"] == "Pass a canonical company UUID or typed ID (e.g. ISIN:...); call resolve_entities first."


def test_unknown_field_is_422(pg, client):
    a = _company(pg, "comp_a", "A")
    resp = _post(client, "facts", {"company_ids": [a], "field_ids": ["no_such_field"]})
    assert resp.status_code == 422 and resp.json()["detail"] == "unknown field or metric: no_such_field"


def test_approved_fact_beats_newer_pending_observation(pg, client):  # AC-6
    _seed_fields(pg)
    a = _company(pg, "comp_a", "A")
    _fact(pg, a, 100, kind="extraction", status="approved")
    _fact(pg, a, 250, kind="extraction")  # a pending value never displaces an accepted fact: no company_facts row
    body = _post(client, "facts", {"company_ids": [a], "field_ids": ["t_capex"]}).json()
    assert [(r["value"], r["tier"]) for r in body["rows"]] == [(100, "approved")]
    assert body["provenance"]["simulated_count"] == 0


def test_pending_review_needs_opt_in(pg, client):  # AC-37
    _seed_fields(pg)
    b = _company(pg, "comp_b", "B")
    _fact(pg, b, 250, kind="extraction", status="pending_review")
    default = _post(client, "facts", {"company_ids": [b], "field_ids": ["t_capex"]}).json()
    assert default["rows"] == [] and default["provenance"]["missing_count"] == 1
    opted = _post(client, "facts", {"company_ids": [b], "field_ids": ["t_capex"], "trust_floor": "include_unreviewed"}).json()
    assert [(r["value"], r["tier"]) for r in opted["rows"]] == [(250, "pending_review")]


def test_simulated_data_point_needs_opt_in(pg, client, engine):  # AC-38
    c = _company(pg, "comp_c", "C")
    _datapoint(engine, "comp_c", "climate_scope1_tco2e", 999.0, "simulated")
    default = _post(client, "facts", {"company_ids": [c], "field_ids": ["scope1_emissions"]}).json()
    assert default["rows"] == [] and default["provenance"]["simulated_count"] == 0
    opted = _post(client, "facts", {"company_ids": [c], "field_ids": ["scope1_emissions"],
                                    "trust_floor": "include_simulated"}).json()
    assert [(r["value"], r["tier"], r["stored_field_id"]) for r in opted["rows"]] == [
        (999.0, "simulated", "climate_scope1_tco2e")]
    assert opted["provenance"]["simulated_count"] == 1 and opted["provenance"]["simulated_note"]


def test_proxy_data_point_needs_include_proxies(pg, client, engine):  # AC-69
    d = _company(pg, "comp_d", "D")
    _datapoint(engine, "comp_d", "climate_scope1_tco2e", 50.0, "estimated_proxy")
    default = _post(client, "facts", {"company_ids": [d], "field_ids": ["scope1_emissions"]}).json()
    assert default["rows"] == [] and default["provenance"]["missing_count"] == 1
    opted = _post(client, "facts", {"company_ids": [d], "field_ids": ["scope1_emissions"],
                                    "trust_floor": "include_proxies"}).json()
    assert [(r["value"], r["tier"]) for r in opted["rows"]] == [(50.0, "estimated_proxy")]


def test_newer_approved_fact_beats_published_with_warning(pg, client):  # AC-54
    _seed_fields(pg)
    a = _company(pg, "comp_a", "A")
    _published(pg, a, 100, valid_from="2026-01-01T00:00:00+00:00")
    _fact(pg, a, 110, kind="extraction", status="approved", valid_from=datetime(2026, 3, 1, tzinfo=UTC))
    body = _post(client, "facts", {"company_ids": [a], "field_ids": ["t_capex"]}).json()
    assert [r["value"] for r in body["rows"]] == [110]
    assert "unpublished_newer_fact" in body["provenance"]["warnings"]
    published = _post(client, "facts", {"company_ids": [a], "field_ids": ["t_capex"], "trust_floor": "published"}).json()
    assert [(r["value"], r["tier"]) for r in published["rows"]] == [(100, "published")]


def test_xbrl_beats_provider_and_counts_the_conflict(pg, client):  # AC-55
    _seed_fields(pg)
    a = _company(pg, "comp_a", "A")
    _fact(pg, a, 100, kind="xbrl")
    _fact(pg, a, 103, kind="provider")
    body = _post(client, "facts", {"company_ids": [a], "field_ids": ["t_capex"]}).json()
    assert [(r["value"], r["tier"]) for r in body["rows"]] == [(100, "xbrl")]
    assert body["provenance"]["conflicting_sources_count"] == 1


def _two_vendor_facts(pg) -> str:
    _seed_fields(pg)
    a = _company(pg, "comp_a", "A")
    _fact(pg, a, 80, source=_source(pg, "msci"), period="2024-12-31")
    _fact(pg, a, 90, source=_source(pg, "reported"), period="2025-12-31")
    return a


def test_vendor_entitlements_filter_provider_facts(pg, client, as_user):  # AC-29 (engine side)
    a = _two_vendor_facts(pg)
    body = {"company_ids": [a], "field_ids": ["t_capex"]}
    as_user(Principal(user_id="va", name="A", role="viewer", entitled_sources=["msci", "reported"]))
    va = _post(client, "facts", body).json()
    assert [r["period_end"] for r in va["rows"]] == ["2024-12-31", "2025-12-31"]
    assert va["provenance"]["filtered_unentitled_sources"] == []
    as_user(Principal(user_id="vb", name="B", role="viewer", entitled_sources=["reported"]))
    vb = _post(client, "facts", body).json()
    assert [(r["period_end"], r["source"]) for r in vb["rows"]] == [("2025-12-31", "reported")]
    assert vb["provenance"]["filtered_unentitled_sources"] == ["msci"]


USERS = [
    {"token": "viewer-a", "user_id": "va", "name": "A", "role": "viewer", "entitled_sources": ["msci", "reported"]},
    {"token": "viewer-b", "user_id": "vb", "name": "B", "role": "viewer", "entitled_sources": ["reported"]},
    {"token": "holder", "user_id": "h", "name": "H", "role": "viewer", "roles": ["holdings_reader"]},
]


@pytest.fixture
def local_client(engine, tmp_path):
    """The real app in local auth with the spec's users fixture (no signed-in override)."""
    path = tmp_path / "users.json"
    path.write_text(json.dumps({"users": USERS}))
    app.dependency_overrides.pop(current_user, None)
    app.dependency_overrides[settings_dep] = lambda: Settings(auth_mode="local", users_file=path)
    yield TestClient(app)
    app.dependency_overrides.pop(settings_dep, None)


@pytest.fixture
def dev_client(engine):
    app.dependency_overrides.pop(current_user, None)
    app.dependency_overrides[settings_dep] = lambda: Settings(auth_mode="dev")
    yield TestClient(app, client=("127.0.0.1", 5000))
    app.dependency_overrides.pop(settings_dep, None)


def test_entitlements_by_token_in_local_auth(pg, local_client):  # AC-29
    a = _two_vendor_facts(pg)
    body = {"company_ids": [a], "field_ids": ["t_capex"]}
    va = local_client.post("/api/semantic/query/facts", json=body, headers={"Authorization": "Bearer viewer-a"})
    vb = local_client.post("/api/semantic/query/facts", json=body, headers={"Authorization": "Bearer viewer-b"})
    assert va.status_code == vb.status_code == 200
    assert len(va.json()["rows"]) == 2 and va.json()["provenance"]["filtered_unentitled_sources"] == []
    assert [r["period_end"] for r in vb.json()["rows"]] == ["2025-12-31"]
    assert vb.json()["provenance"]["filtered_unentitled_sources"] == ["msci"]


def test_dev_auth_is_unrestricted(pg, dev_client):  # AC-46
    a = _two_vendor_facts(pg)
    resp = dev_client.post("/api/semantic/query/facts", json={"company_ids": [a], "field_ids": ["t_capex"]})
    assert resp.status_code == 200
    assert len(resp.json()["rows"]) == 2 and resp.json()["provenance"]["filtered_unentitled_sources"] == []


def test_typed_ids_resolve_and_unresolved_ones_are_reported(pg, client):
    _seed_fields(pg)
    a = _company(pg, "comp_a", "A", isin="DE000000000A")
    _fact(pg, a, 100, kind="extraction", status="approved")
    body = _post(client, "facts", {"company_ids": ["ISIN:DE000000000A", "ISIN:XX0000000000"],
                                   "field_ids": ["t_capex"], "include_citations": True}).json()
    assert [r["company_id"] for r in body["rows"]] == [a]
    assert body["provenance"]["unmapped_keys"] == ["ISIN:XX0000000000"] and body["provenance"]["missing_count"] == 1


# --- aggregate_holdings (AC-7 to AC-10, AC-39, AC-56, AC-57, AC-68) -------------------------------------------


def test_sum_of_an_intensity_is_rejected(pg, client, p1):  # AC-7
    resp = _post(client, "aggregate-holdings", {"portfolio_ids": ["p1"], "metric_id": "waci", "aggregation": "sum"})
    assert resp.status_code == 422
    assert resp.json()["detail"] == "aggregation 'sum' not allowed for waci; allowed: mv_weighted_avg"


def test_waci_weights_by_market_value_with_coverage(pg, client, p1):  # AC-8
    resp = _post(client, "aggregate-holdings", {"portfolio_ids": ["p1"], "metric_id": "waci"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["value"] == 150.0
    prov = body["provenance"]
    assert (prov["covered_weight_pct"], prov["missing_count"], prov["unresolved_weight_pct"]) == (90.0, 1, 10.0)


def test_waci_equals_compute_waci(pg, client, p1, engine):  # AC-68
    from arp.portfolio.climate.metrics import compute_waci
    from arp.storage.portfolio_store import portfolio_directories

    securities, companies = portfolio_directories(engine)
    holdings = engine.load_holdings_as_of(SNAP, ["p1"])
    expected = compute_waci(engine, holdings, securities, companies, as_of=SNAP, portfolio_filter=["p1"])
    value = _post(client, "aggregate-holdings", {"portfolio_ids": ["p1"], "metric_id": "waci"}).json()["value"]
    assert abs(value - expected.rows[0].weighted_avg_value) < 1e-9


def test_ratio_of_sums_is_not_the_mean_of_ratios(pg, client, engine):  # AC-9
    _seed_capex_fields(pg)
    a = _company(pg, "comp_a", "A")
    b = _company(pg, "comp_b", "B")
    for cid, aligned, total in ((a, 30, 100), (b, 10, 60)):
        _fact(pg, cid, aligned, field="tp_aligned_capex_eur", kind="extraction", status="approved")
        _fact(pg, cid, total, field="tp_total_capex_eur", kind="extraction", status="approved")
    _portfolio(engine, "p_c1", [("SEC_A", "comp_a", 50.0), ("SEC_B", "comp_b", 50.0)])
    body = _post(client, "aggregate-holdings", {"portfolio_ids": ["p_c1"], "metric_id": "aligned_capex_share"}).json()
    assert body["value"] == 0.25 and (body["numerator_count"], body["denominator_count"]) == (2, 2)


def test_holdings_grant_is_enforced_in_local_auth(pg, local_client, p1):  # AC-10
    body = {"portfolio_ids": ["p1"], "metric_id": "waci"}
    url = "/api/semantic/query/aggregate-holdings"
    assert local_client.post(url, json=body, headers={"Authorization": "Bearer viewer-a"}).status_code == 403
    ok = local_client.post(url, json=body, headers={"Authorization": "Bearer holder"})
    assert ok.status_code == 200 and ok.json()["value"] == 150.0


def test_dev_auth_reads_holdings_without_a_token(pg, dev_client, p1):  # AC-39
    resp = dev_client.post("/api/semantic/query/aggregate-holdings", json={"portfolio_ids": ["p1"], "metric_id": "waci"})
    assert resp.status_code == 200


def test_sum_excludes_amounts_without_an_fx_rate(pg, client, engine):  # AC-56
    _seed_fields(pg)
    a = _company(pg, "comp_a", "A")
    b = _company(pg, "comp_b", "B")
    _fact(pg, a, 100, kind="extraction", status="approved")
    _fact(pg, b, 50, kind="extraction", status="approved", unit="XYZ")
    _portfolio(engine, "p_fx", [("SEC_A", "comp_a", 50.0), ("SEC_B", "comp_b", 50.0)])
    body = _post(client, "aggregate-holdings", {"portfolio_ids": ["p_fx"], "metric_id": "t_capex"}).json()
    assert body["value"] == 100.0
    assert body["provenance"]["missing_count"] == 1 and "no_fx_rate:XYZ" in body["provenance"]["warnings"]


def test_non_additive_metric_rejects_weighting(pg, client, p1):  # AC-57
    _seed_fields(pg)
    resp = _post(client, "aggregate-holdings", {"portfolio_ids": ["p1"], "metric_id": "t_flag",
                                                "aggregation": "mv_weighted_avg"})
    assert resp.status_code == 422
    assert resp.json()["detail"] == "aggregation 'mv_weighted_avg' not allowed for t_flag; allowed: latest, count, count_distinct"


def test_group_by_and_holdings_metrics(pg, client, p1):
    body = _post(client, "aggregate-holdings", {"portfolio_ids": ["p1"], "metric_id": "market_value_eur",
                                                "group_by": "company_id"}).json()
    assert body["value"] == 100.0
    a, b = p1
    assert {g["key"]: g["value"] for g in body["groups"]} == {a: 60.0, b: 30.0, "(unresolved)": 10.0}
    count = _post(client, "aggregate-holdings", {"metric_id": "holding_count", "portfolio_ids": ["p1"]}).json()
    assert count["value"] == 3.0


def test_simulated_values_stay_out_of_waci_by_default(pg, client, engine):
    _company(pg, "comp_a", "A")
    _company(pg, "comp_b", "B")
    _portfolio(engine, "p2", [("SEC_A", "comp_a", 50.0), ("SEC_B", "comp_b", 50.0)])
    _datapoint(engine, "comp_a", "climate_carbon_intensity", 100.0, "internal_api")
    _datapoint(engine, "comp_b", "climate_carbon_intensity", 300.0, "simulated")
    default = _post(client, "aggregate-holdings", {"portfolio_ids": ["p2"], "metric_id": "waci"}).json()
    assert default["value"] == 100.0 and default["provenance"]["simulated_count"] == 0
    sim = _post(client, "aggregate-holdings", {"portfolio_ids": ["p2"], "metric_id": "waci",
                                               "trust_floor": "include_simulated"}).json()
    assert sim["value"] == 200.0 and sim["provenance"]["simulated_count"] == 1


# --- query_stewardship (AC-70), describe, search, operations --------------------------------------------------


def _stw(pg, key: str, engagement: str, status="open") -> None:
    from arp.db.postgres_models import StwCompanyModel, StwEngagementModel
    from arp.db.session import transaction

    with transaction(pg) as s:
        s.add(StwCompanyModel(company_id=key, name=key))
        s.flush()
        s.add(StwEngagementModel(engagement_id=engagement, company_id=key, theme="climate", status=status))


def test_stewardship_reports_unbridged_keys(pg, client):  # AC-70
    b = _company(pg, "comp_b", "B")
    _stw(pg, "comp_b", "eng_b")
    _stw(pg, "nobridge_1", "eng_x")
    _stw(pg, "comp_b2", "eng_closed", status="closed")
    body = _post(client, "stewardship", {"status": "open"}).json()
    rows = {r["engagement_id"]: r for r in body["rows"]}
    assert set(rows) == {"eng_b", "eng_x"}
    assert rows["eng_b"]["company_id"] == b and rows["eng_x"]["company_id"] is None
    assert body["provenance"]["unmapped_keys"] == ["nobridge_1"]
    only_b = _post(client, "stewardship", {"company_ids": [b]}).json()
    assert [r["engagement_id"] for r in only_b["rows"]] == ["eng_b"] and only_b["provenance"]["unmapped_keys"] == []


def test_stewardship_bridges_by_company_uuid_column(pg, client):
    """A key outside the key rules (the war-room demo's `wrdemo_*`) bridges through its row's `company_uuid`."""
    from sqlalchemy import text

    from arp.db.session import transaction

    b = _company(pg, "comp_b", "B")
    _stw(pg, "wrdemo_b", "eng_wr")
    with transaction(pg) as s:
        s.execute(text("UPDATE stw_companies SET company_uuid = :u WHERE company_id = 'wrdemo_b'"), {"u": b})
    body = _post(client, "stewardship", {"company_ids": [b]}).json()
    assert [(r["engagement_id"], r["company_id"]) for r in body["rows"]] == [("eng_wr", b)]
    assert body["provenance"]["unmapped_keys"] == []


def test_open_engagements_count_over_holdings(pg, client, p1):
    _stw(pg, "comp_a", "eng_a")
    body = _post(client, "aggregate-holdings", {"portfolio_ids": ["p1"], "metric_id": "open_engagements"}).json()
    assert body["value"] == 1.0


def test_describe_ontology_and_search_metrics(pg, client):
    _seed_fields(pg)
    full = _post(client, "describe-ontology", {}).json()
    assert len(full["ontology"]["entity_kinds"]) == 22 and "Trust tiers" in full["skeleton"]
    eng = _post(client, "describe-ontology", {"entity_kind": "Engagement"}).json()["ontology"]
    assert [e["kind"] for e in eng["entity_kinds"]] == ["Engagement"]
    assert {r["kind"] for r in eng["relation_kinds"]} == {"HAS_ENGAGEMENT"}
    found = _post(client, "search-metrics", {"query": "CapitalExpenditure"}).json()["metrics"]
    assert [m["field_id"] for m in found] == ["t_capex"]
    by_source = _post(client, "search-metrics", {"field_ids": ["climate_scope1_tco2e"]}).json()["metrics"]
    assert [m["field_id"] for m in by_source] == ["scope1_emissions"]


def test_operations_filter_without_a_model(pg, client):
    from arp.platform.semantic.registry import register_semantic_adapters

    class Fake:
        def rows(self, target):
            return [{"title": "Feed stale", "severity": "warn"}, {"title": "Unmatched ISIN", "severity": "block"}]

    register_semantic_adapters(OperationsSource=Fake())
    body = _post(client, "operations", {"target": "issues", "filters": {"severity": "block"}}).json()
    assert [r["title"] for r in body["rows"]] == ["Unmatched ISIN"] and body["total"] == 1
    assert _post(client, "operations", {"target": "issues", "contains": "stale"}).json()["total"] == 1


def test_wire_registers_the_slice_2_ports():
    from arp.platform.semantic import registry
    from arp.runtime.container import wire

    wire()
    assert set(registry.adapters()) == {"MetricSource", "EntityResolver", "FactSource", "HoldingsSource",
                                        "TransitionSource", "StewardshipSource", "OperationsSource",
                                        "ThemeSource", "RelationSource"}
    assert all(type(a).__module__.startswith("arp.domains.") for a in registry.adapters().values())


def test_transition_plan_metrics_come_from_the_newest_finished_run(pg):
    from types import SimpleNamespace

    from arp.domains.transition.public import RunTransitionSource
    from arp.schemas.common import JobStatus

    a = _company(pg, "comp_a", "A")

    def run(run_id, created_at, status=JobStatus.COMPLETED):
        return SimpleNamespace(run_id=run_id, run_type="transition_plan", status=status, params={}, created_at=created_at)

    results = {
        "old": [{"company_id": "comp_a", "name": "A", "walk_total_count": 4, "walk_disclosed_count": 1}],
        "new": [{"company_id": "comp_a", "name": "A", "walk_total_count": 4, "walk_disclosed_count": 3,
                 "disclosed_count": 5}],
        "failed": [{"company_id": "comp_a", "name": "A", "walk_total_count": 4, "walk_disclosed_count": 4}],
    }
    store = SimpleNamespace(
        list_runs=lambda: [run("old", "2026-01-01T00:00:00+00:00"), run("new", "2026-02-01T00:00:00+00:00"),
                           run("failed", "2026-03-01T00:00:00+00:00", JobStatus.FAILED)],
        read_results=lambda run_id: results[run_id],
    )
    facts = RunTransitionSource(run_store=store).plan_metrics([a], ["tp_walk_share_pct", "tp_indicators_disclosed"])
    assert {(f.field_id, f.value, f.source) for f in facts} == {
        ("tp_walk_share_pct", 75.0, "run:new"), ("tp_indicators_disclosed", 5.0, "run:new")}


def _two_snapshots(pg, engine) -> None:
    """p_old (2025-06-30) and p_new (2026-06-30) each hold company A at MV 50; A's intensity was 100, then 300."""
    from arp.schemas.common import CompanyRef
    from arp.schemas.portfolio import Holding, Portfolio, SecurityRef

    _company(pg, "comp_a", "A")
    engine.save_company(CompanyRef(company_id="comp_a", name="A"))
    engine.save_security(SecurityRef(security_id="SEC_A", name="A", asset_class="equity", currency="EUR",
                                     company_id="comp_a"))
    for pid, snap in (("p_old", "2025-06-30"), ("p_new", "2026-06-30")):
        engine.save_portfolio(Portfolio(portfolio_id=pid, name=pid))
        engine.save_snapshot(pid, snap, [Holding(holder_id=pid, security_id="SEC_A", as_of_date=snap,
                                                 market_value_eur=50.0)])
    _datapoint(engine, "comp_a", "climate_carbon_intensity", 100.0, "internal_api", "2025-01-01T00:00:00+00:00")
    _datapoint(engine, "comp_a", "climate_carbon_intensity", 300.0, "internal_api", "2026-01-01T00:00:00+00:00")


def test_each_holding_uses_its_own_snapshot_date(pg, client, engine):
    _two_snapshots(pg, engine)
    body = _post(client, "aggregate-holdings", {"portfolio_ids": ["p_old", "p_new"], "metric_id": "waci",
                                                "group_by": "portfolio_id"}).json()
    assert {g["key"]: g["value"] for g in body["groups"]} == {"p_new": 300.0, "p_old": 100.0}
    assert body["value"] == 200.0  # (50 * 100 + 50 * 300) / 100, consistent with the groups
    assert _post(client, "aggregate-holdings", {"metric_id": "waci"}).json()["value"] == 200.0  # every portfolio


def test_pcaf_resolves_issuer_data_per_snapshot(pg, client, engine):
    _two_snapshots(pg, engine)
    for field, (old, new) in {"climate_evic_eur_m": (0.0001, 0.0001), "climate_scope1_tco2e": (100.0, 300.0),
                              "climate_scope2_tco2e": (0.0, 0.0)}.items():
        _datapoint(engine, "comp_a", field, old, "internal_api", "2025-01-01T00:00:00+00:00")
        _datapoint(engine, "comp_a", field, new, "internal_api", "2026-01-01T00:00:00+00:00")
    body = _post(client, "aggregate-holdings", {"metric_id": "financed_emissions_pcaf",
                                                "portfolio_ids": ["p_old", "p_new"]}).json()
    # MV 50 EUR over EVIC 100 EUR: factor 0.5 per holding, on 100 tCO2e (2025 snapshot) and 300 (2026)
    assert body["value"] == 200.0
    assert body["provenance"]["missing_count"] == 0


def test_explicit_empty_portfolio_list_is_not_every_portfolio(pg, client, p1):
    body = _post(client, "aggregate-holdings", {"portfolio_ids": [], "metric_id": "market_value_eur"}).json()
    assert body["value"] == 0.0


def test_provider_value_without_a_source_fails_closed_under_entitlements(pg, client, as_user):
    _seed_fields(pg)
    a = _company(pg, "comp_a", "A")
    _fact(pg, a, 100, kind="provider")  # no data_sources row recorded
    as_user(Principal(user_id="vb", name="B", role="viewer", entitled_sources=["reported"]))
    body = _post(client, "facts", {"company_ids": [a], "field_ids": ["t_capex"]}).json()
    assert body["rows"] == [] and body["provenance"]["filtered_unentitled_sources"] == ["unknown"]
    as_user(DEV)
    assert len(_post(client, "facts", {"company_ids": [a], "field_ids": ["t_capex"]}).json()["rows"]) == 1


# --- Spec code-mode-eval slice 3: metric search by words, tp_* for every assessed company, weight as a share -----


def _found(client, query: str) -> set[str]:
    return {m["field_id"] for m in _post(client, "search-metrics", {"query": query}).json()["metrics"]}


def test_metric_search_matches_words_in_any_order(client):  # AC-20, AC-20b
    assert "waci" in _found(client, "weighted average carbon intensity WACI")
    assert {"scope1_emissions", "scope2_emissions", "scope3_emissions"} <= _found(client, "emissions scopes")
    assert "scope3_emissions" in _found(client, "emissions scope3")


def test_metric_search_still_matches_substrings_and_needs_every_word(client):  # AC-21, AC-22
    assert "scope1_emissions" in _found(client, "Scope 1 emissions")
    assert "scope1_emissions" in _found(client, "scope1")
    assert _found(client, "carbon zebra") == set()


def _run_store(runs: dict[str, tuple[str, dict, list[dict]]]):
    """runs: run_id -> (created_at, params, one record per company key with the number of walk indicators)."""
    from types import SimpleNamespace

    from arp.schemas.common import JobStatus

    return SimpleNamespace(
        list_runs=lambda: [SimpleNamespace(run_id=rid, run_type="transition_plan", status=JobStatus.COMPLETED,
                                           params=params, created_at=created) for rid, (created, params, _) in runs.items()],
        read_results=lambda rid: runs[rid][2],
    )


def _walk(key: str, disclosed: int) -> dict:
    return {"company_id": key, "name": key, "walk_total_count": 100, "walk_disclosed_count": disclosed}


@pytest.fixture
def assessed(pg, engine):
    """K1 and K2 are companies, K3 is not; the newest non-trial run scores all three at 75, an older run K1 at 11 and
    a newer trial run K2 at 99."""
    from arp.domains.transition.public import RunTransitionSource
    from arp.platform.semantic.registry import register_semantic_adapters

    c1, c2 = _company(pg, "K1", "C1"), _company(pg, "K2", "C2")
    store = _run_store({
        "old": ("2026-01-01T00:00:00+00:00", {}, [_walk("K1", 11)]),
        "main": ("2026-02-01T00:00:00+00:00", {}, [_walk("K1", 75), _walk("K2", 75), _walk("K3", 75)]),
        "trial": ("2026-03-01T00:00:00+00:00", {"trial": True}, [_walk("K2", 99)]),
    })
    register_semantic_adapters(TransitionSource=RunTransitionSource(pg, run_store=store))
    return c1, c2


def test_tp_metrics_without_company_ids_cover_every_assessed_company(client, assessed):  # AC-23
    c1, c2 = assessed
    rows = _post(client, "facts", {"field_ids": ["tp_walk_share_pct"]}).json()["rows"]
    assert sorted((r["company_id"], r["value"], r["tier"]) for r in rows) == sorted(
        [(c1, 75.0, "auto_accepted"), (c2, 75.0, "auto_accepted")])


def test_tp_metrics_with_company_ids_are_unchanged(client, assessed):  # AC-24
    c1, _ = assessed
    rows = _post(client, "facts", {"field_ids": ["tp_walk_share_pct"], "company_ids": [c1]}).json()["rows"]
    assert [(r["company_id"], r["value"]) for r in rows] == [(c1, 75.0)]


@pytest.fixture
def weights(pg, engine):
    """P holds A (300) and B (700); Q holds only A (100)."""
    a = _company(pg, "comp_a", "A")
    _company(pg, "comp_b", "B")
    _portfolio(engine, "P", [("SEC_A", "comp_a", 300.0), ("SEC_B", "comp_b", 700.0)])
    _portfolio(engine, "Q", [("SEC_QA", "comp_a", 100.0)])
    return a


def _weight(client, **body):
    return _post(client, "aggregate-holdings", {"metric_id": "portfolio_weight_pct", **body}).json()


def test_a_filtered_weight_is_a_share_of_the_whole_portfolio(client, weights):  # AC-25, AC-27
    assert _weight(client, portfolio_ids=["P"], filters={"company_id": weights})["value"] == 30.0
    assert _weight(client, portfolio_ids=["P"])["value"] == 100.0


def test_each_group_is_a_share_of_its_own_portfolio(client, weights):  # AC-26
    body = _weight(client, portfolio_ids=["P", "Q"], filters={"company_id": weights}, group_by="portfolio_id")
    assert {g["key"]: g["value"] for g in body["groups"]} == {"P": 30.0, "Q": 100.0}
    assert body["value"] == pytest.approx(400 / 11)  # 400 of the 1100 in both portfolios


def test_a_weight_with_no_holdings_is_null(client, weights):
    body = _weight(client, portfolio_ids=["P"], group_by="portfolio_id")
    assert [g["value"] for g in body["groups"]] == [100.0]
    assert _weight(client, portfolio_ids=["P"], filters={"company_id": "00000000-0000-0000-0000-000000000000"})["value"] is None


def test_the_weight_is_null_when_the_portfolios_are_worth_nothing(pg, client, engine):
    _company(pg, "comp_z", "Z")
    _portfolio(engine, "Z", [("SEC_Z", "comp_z", 0.0)])
    assert _weight(client, portfolio_ids=["Z"])["value"] is None
