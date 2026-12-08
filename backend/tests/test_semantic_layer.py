"""Semantic layer Slice 1: ontology, trust tiers, metric catalog, registry (spec agent-semantic-layer-ontology)."""

from __future__ import annotations

import subprocess
import sys
from datetime import UTC, date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from arp.api.deps import settings_dep
from arp.api.main import app
from arp.config import Settings
from arp.core.auth import Principal
from arp.platform.semantic.metrics import (
    BUILTIN_METRICS,
    AggregationPolicy,
    InvalidAggregationError,
    check_aggregation,
    default_policy,
)
from arp.platform.semantic.ontology import build_ontology, compact_skeleton
from arp.platform.semantic.trust import (
    TRUST_TIER_ORDER,
    FactCandidate,
    TrustTier,
    allowed_tiers,
    is_entitled,
    pick_fact,
)
from tests.postgres_helpers import leave_stewardiq_voice, rebuild_database

BACKEND = Path(__file__).resolve().parents[1]
TIERS = ["published", "approved", "auto_accepted", "xbrl", "provider", "pending_review", "held",
         "estimated_proxy", "simulated", "exploratory"]


@pytest.fixture
def client():
    yield TestClient(app)
    app.dependency_overrides.pop(settings_dep, None)


def _settings(**kw) -> Settings:
    return Settings(auth_mode="dev", **kw)


# --- ontology (AC-1) -------------------------------------------------------------------------------------------


def test_ontology_route_lists_kinds_relations_and_tiers(client, tmp_path):  # AC-1
    app.dependency_overrides[settings_dep] = lambda: _settings(value_chain_dir=None)
    resp = client.get("/api/semantic/ontology")
    assert resp.status_code == 200
    body = resp.json()
    assert len(body["entity_kinds"]) == 22 and "Sector" in {e["kind"] for e in body["entity_kinds"]}
    assert len(body["relation_kinds"]) == 41  # 16 original + 25 theme graph pairs
    assert body["trust_tiers"] == TIERS
    rel = {r["kind"]: r for r in body["relation_kinds"] if r["store"] != "theme_graph_edges"}
    assert rel["SUPPLIES_TO"]["available"] is True
    assert rel["FLOWS_TO"]["available"] is False and rel["FLOWS_TO"]["unavailable_reason"] == "value_chain_not_built"
    assert all(r["available"] for k, r in rel.items() if k not in ("SUPPLIES_TO", "FLOWS_TO"))
    assert "artifact_kinds" not in body and "gate_kinds" not in body


def test_ontology_supplies_to_is_available_and_flows_to_follows_configuration(client, tmp_path):  # AC-26
    (tmp_path / "manifest.json").write_text("{}")
    app.dependency_overrides[settings_dep] = lambda: _settings(neo4j_uri=None, value_chain_dir=tmp_path)
    relations = client.get("/api/semantic/ontology").json()["relation_kinds"]
    rel = {r["kind"]: r for r in relations if r["store"] != "theme_graph_edges"}
    assert rel["SUPPLIES_TO"]["available"] is True and rel["SUPPLIES_TO"]["unavailable_reason"] is None
    assert rel["FLOWS_TO"]["available"] is True and rel["FLOWS_TO"]["unavailable_reason"] is None


def test_compact_skeleton_names_every_kind():
    spec = build_ontology(value_chain_built=False)
    text = compact_skeleton()
    assert all(str(e.kind) in text for e in spec.entity_kinds)
    assert all(str(r.kind) in text for r in spec.relation_kinds if r.unavailable_reason != "not_in_v1")


def _ontology(client) -> dict:
    return client.post("/api/semantic/query/describe-ontology", json={}).json()


def test_theme_graph_vocabulary_is_in_the_ontology(client):  # AC-1
    kinds = {e["kind"]: e for e in _ontology(client)["ontology"]["entity_kinds"]}
    for kind in ("Theme", "SubTheme", "ProductTechnology", "InputMaterial", "Application"):
        assert kinds[kind]["store"] == "theme_graph_nodes"


def test_theme_graph_relations_split_by_v1(client):  # AC-2
    edges = [r for r in _ontology(client)["ontology"]["relation_kinds"] if r["store"] == "theme_graph_edges"]
    assert len(edges) == 25
    assert sum(r["available"] for r in edges) == 22
    off = [r for r in edges if not r["available"]]
    assert {r["kind"] for r in off} == {"REDUCES_NEED_FOR", "THREATENED_BY", "DEPENDS_ON"}
    assert {r["unavailable_reason"] for r in off} == {"not_in_v1"}


def test_component_of_points_part_to_whole_and_dropped_relations_are_absent(client):  # AC-3
    relations = _ontology(client)["ontology"]["relation_kinds"]
    component = [r for r in relations if r["kind"] == "COMPONENT_OF"]
    assert len(component) == 1
    assert (component[0]["from_kind"], component[0]["to_kind"], component[0]["family"]) == (
        "ProductTechnology", "ProductTechnology", "physical")
    assert not {"SELLS_TO", "PROCESSED_FROM"} & {r["kind"] for r in relations}


def test_skeleton_lists_v1_pairs_only(client):  # AC-4
    skeleton = _ontology(client)["skeleton"]
    assert "ProductTechnology-[COMPONENT_OF]->ProductTechnology" in skeleton
    assert "DEPENDS_ON" not in skeleton


def test_existing_relations_keep_their_entries(client):  # AC-5, AC-47
    old = {r["kind"]: r for r in _ontology(client)["ontology"]["relation_kinds"] if r["store"] != "theme_graph_edges"}
    assert len(old) == 16 and all(r["family"] is None for r in old.values())
    assert old["SUPPLIES_TO"]["optional"] is True
    assert old["HELD_IN"]["attributes"] == ["as_of_date", "weight", "market_value_eur"]
    assert old["EXPOSED_TO_THEME"]["store"] == "derived: theme run include verdicts + theme_graph_edges"


# --- trust -----------------------------------------------------------------------------------------------------


def test_trust_tiers_and_floors():
    assert [str(t) for t in TRUST_TIER_ORDER] == TIERS
    assert allowed_tiers("published") == {TrustTier.PUBLISHED}
    assert {str(t) for t in allowed_tiers("accepted")} == {"published", "approved", "auto_accepted", "xbrl", "provider"}
    assert TrustTier.PENDING_REVIEW in allowed_tiers("include_unreviewed")
    assert TrustTier.HELD not in allowed_tiers("include_unreviewed")
    assert {TrustTier.HELD, TrustTier.ESTIMATED_PROXY} <= allowed_tiers("include_proxies")
    assert TrustTier.SIMULATED not in allowed_tiers("include_proxies")
    assert TrustTier.SIMULATED in allowed_tiers("include_simulated")
    assert TrustTier.EXPLORATORY not in allowed_tiers("include_simulated")


def test_pick_fact_default_floor_skips_unreviewed():
    rows = [FactCandidate(TrustTier.APPROVED, 100, date(2026, 1, 1)),
            FactCandidate(TrustTier.PENDING_REVIEW, 250, date(2026, 3, 1))]
    pick = pick_fact(rows)
    assert pick.winner.value == 100 and not pick.warnings
    assert pick_fact(rows[1:]) is None
    assert pick_fact(rows[1:], "include_unreviewed").winner.value == 250


def test_pick_fact_newer_approved_beats_published_with_warning():
    rows = [FactCandidate(TrustTier.PUBLISHED, 100, date(2026, 1, 1)),
            FactCandidate(TrustTier.APPROVED, 110, date(2026, 3, 1))]
    pick = pick_fact(rows)
    assert pick.winner.value == 110 and pick.warnings == ["unpublished_newer_fact"]
    assert pick_fact(rows, "published").winner.value == 100


def test_pick_fact_older_approved_loses_to_published():
    rows = [FactCandidate(TrustTier.PUBLISHED, 100, date(2026, 3, 1)),
            FactCandidate(TrustTier.APPROVED, 110, date(2026, 1, 1))]
    pick = pick_fact(rows)
    assert pick.winner.value == 100 and pick.warnings == []


def test_pick_fact_same_tier_latest_wins_and_conflicts_count():
    rows = [FactCandidate(TrustTier.XBRL, 100, date(2025, 12, 31), "sec"),
            FactCandidate(TrustTier.PROVIDER, 103, date(2026, 1, 5), "msci")]
    pick = pick_fact(rows)
    assert pick.winner.value == 100 and pick.conflicting is True
    close = [rows[0], FactCandidate(TrustTier.PROVIDER, 100.5, date(2026, 1, 5), "msci")]
    assert pick_fact(close).conflicting is False
    same_tier = [FactCandidate(TrustTier.PROVIDER, 1, date(2025, 1, 1), "a"),
                 FactCandidate(TrustTier.PROVIDER, 2, date(2025, 6, 1), "a")]
    assert pick_fact(same_tier).winner.value == 2


def test_entitlements():
    assert is_entitled("msci", None)
    assert is_entitled("msci", ["msci", "reported"])
    assert not is_entitled("msci", ["reported"])
    assert is_entitled(None, ["reported"])


def test_principal_entitlement_fields_default_to_unrestricted():
    p = Principal(user_id="u", name="U", role="viewer")
    assert p.entitled_sources is None and p.wall_id is None
    q = Principal(user_id="u", name="U", role="viewer", entitled_sources=["reported"], wall_id="PUBLIC_EQUITY")
    assert q.entitled_sources == ["reported"] and q.wall_id == "PUBLIC_EQUITY"


# --- metric math -----------------------------------------------------------------------------------------------


def test_aggregation_policy_messages():
    with pytest.raises(InvalidAggregationError, match=r"^aggregation 'sum' not allowed for waci; allowed: mv_weighted_avg$"):
        check_aggregation("waci", AggregationPolicy.MV_WEIGHTED_AVG, "sum")
    with pytest.raises(InvalidAggregationError,
                       match=r"^aggregation 'mv_weighted_avg' not allowed for t_flag; allowed: latest, count, count_distinct$"):
        check_aggregation("t_flag", AggregationPolicy.NON_ADDITIVE, "mv_weighted_avg")
    assert check_aggregation("t_flag", AggregationPolicy.NON_ADDITIVE, "count") == AggregationPolicy.COUNT


def test_default_policy_from_data_type():
    assert default_policy("currency_amount") == "sum"
    assert default_policy("number") == "non_additive"
    assert default_policy("percentage") == "non_additive"
    assert default_policy("percentage", has_ratio=True) == "ratio_of_sums"
    for t in ("boolean", "enum", "string", "date"):
        assert default_policy(t) == "non_additive"


def test_builtin_metrics_map_to_their_stored_source():
    by_id = {m.field_id: m for m in BUILTIN_METRICS}
    assert by_id["scope1_emissions"].source_field_id == "climate_scope1_tco2e"
    assert by_id["waci"].source_field_id == "climate_carbon_intensity"
    assert by_id["aligned_capex_eur"].source_field_id == "tp_aligned_capex_eur"
    assert by_id["total_capex_eur"].source_field_id == "tp_total_capex_eur"
    share = by_id["aligned_capex_share"]
    assert (share.numerator_field_id, share.denominator_field_id) == ("aligned_capex_eur", "total_capex_eur")


# --- metric catalog over Postgres (AC-2, AC-3) ---------------------------------------------------------------


def _seed_fields(pg) -> None:
    from arp.db import models as m
    from arp.db.fields import SchemaRegistry, register_provider_field
    from arp.db.session import transaction
    from arp.schemas.datapoints import DataPointSchema, FieldDefinition

    reg = SchemaRegistry(pg)
    fields = [
        FieldDefinition(field_id="t_capex", name="Test capex", description="Capital expenditure", data_type="currency_amount",
                        unit="EUR", extraction_instructions="-", xbrl_tags=["ifrs:CapitalExpenditure"]),
        FieldDefinition(field_id="t_flag", name="Test flag", description="A flag", data_type="boolean",
                        extraction_instructions="-"),
    ]
    saved = reg.save(DataPointSchema(schema_id="sch_semantic_test", name="Semantic test", fields=fields))
    reg.release(saved.schema_id, saved.version)
    with transaction(pg) as s:
        src = m.DataSource(slug="msci", name="MSCI", kind=m.SourceKindDS.API, licence=m.Licence.INTERNAL_ONLY)
        s.add(src)
        s.flush()
        register_provider_field(s, src.source_id, "msci_waci", name="MSCI WACI", unit="tCO2e/EURm", data_type="number")


@pytest.fixture
def wired():
    from arp.runtime.container import wire

    wire()


def test_metrics_route_merges_builtins_live_fields_and_provider_codes(pg, wired, client):  # AC-2
    _seed_fields(pg)
    resp = client.get("/api/semantic/metrics")
    assert resp.status_code == 200
    by_id = {m["field_id"]: m for m in resp.json()}
    for mid, policy in (("market_value_eur", "sum"), ("waci", "mv_weighted_avg"),
                        ("financed_emissions_pcaf", "evic_weighted"), ("aligned_capex_share", "ratio_of_sums"),
                        ("open_engagements", "count")):
        assert by_id[mid]["aggregation_policy"] == policy and by_id[mid]["source_kind"] == "builtin"
    assert by_id["t_capex"]["aggregation_policy"] == "sum"
    assert by_id["t_capex"]["xbrl_tags"] == ["ifrs:CapitalExpenditure"]
    assert {"kind": "xbrl_equivalent", "target": "ifrs:CapitalExpenditure"} in by_id["t_capex"]["relations"]
    assert by_id["t_flag"]["aggregation_policy"] == "non_additive"
    msci = by_id["prov:msci:msci_waci"]
    assert msci["provider_codes"] == ["msci_waci"] and msci["source_kind"] == "provider"
    assert by_id["tc_capex_total"]["source_kind"] == "preset"  # presets not installed are still listed


def test_metrics_route_filters_domain_and_retired(pg, wired, client):
    from arp.db.fields import retire_field
    from arp.db.session import transaction

    _seed_fields(pg)
    with transaction(pg) as s:
        retire_field(s, "t_flag")
    ids = {m["field_id"] for m in client.get("/api/semantic/metrics").json()}
    assert "t_flag" not in ids and "t_capex" in ids
    retired = {m["field_id"]: m for m in client.get("/api/semantic/metrics?include_retired=true").json()}
    assert retired["t_flag"]["retired"] is True
    climate = client.get("/api/semantic/metrics?domain=climate").json()
    assert climate and all(m["domain"] == "climate" for m in climate)


def test_overlay_adds_synonyms_and_policy_without_touching_field_definitions(pg, wired, client):  # AC-3
    from arp.db import models as m
    from arp.db.session import transaction

    _seed_fields(pg)

    def definition_row() -> tuple:
        with transaction(pg) as s:
            d = s.scalars(select(m.FieldDefinition).where(m.FieldDefinition.field_id == "t_capex")).one()
            return (d.version, d.name, d.data_type, d.unit, d.definition, d.effective_from, d.released_at, d.quality)

    before = definition_row()
    with transaction(pg) as s:
        s.add(m.SemanticMetricOverlay(field_id="t_capex", synonyms=["capital spend"], aggregation_policy="latest"))
    resp = client.get("/api/semantic/metrics", params={"q": "capital spend"})
    assert resp.status_code == 200
    body = resp.json()
    assert [x["field_id"] for x in body] == ["t_capex"]
    assert body[0]["aggregation_policy"] == "latest" and body[0]["synonyms"] == ["capital spend"]
    assert definition_row() == before


# --- registry and placement (AC-34, AC-35, AC-36) --------------------------------------------------------------


def test_no_new_top_level_packages():  # AC-34
    names = {p.name for p in (BACKEND / "arp").iterdir()}
    assert not names & {"semantic", "mcp", "agent_presentation"}


def _fresh(code: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "-c", code], cwd=BACKEND, capture_output=True, text=True, timeout=120)


def test_wire_registers_only_domain_adapters():  # AC-35
    res = _fresh("import arp.runtime.container as c; c.wire(); from arp.platform.semantic import registry; "
                 "print({k: type(v).__module__ for k, v in registry.adapters().items()})")
    assert res.returncode == 0, res.stderr
    mods = eval(res.stdout.strip().splitlines()[-1])  # noqa: S307  (a dict literal we printed)
    assert mods and all(v.startswith("arp.domains.") for v in mods.values())
    assert "ActionLog" not in mods


def test_registry_before_wire_raises():  # AC-36
    res = _fresh("from arp.platform.semantic import registry\n"
                 "try:\n    registry.adapters()\nexcept RuntimeError as e:\n    print('RuntimeError:', e)\n")
    assert res.returncode == 0, res.stderr
    assert "RuntimeError:" in res.stdout and "call arp.runtime.container.wire() at startup" in res.stdout


def test_registry_rejects_unknown_ports():
    from arp.platform.semantic.registry import register_semantic_adapters

    with pytest.raises(ValueError, match="ActionLog"):
        register_semantic_adapters(ActionLog=object())


def test_users_file_carries_entitlements(tmp_path):
    import json

    from arp.api.auth import load_users

    path = tmp_path / "users.json"
    path.write_text(json.dumps({"users": [
        {"token": "va", "user_id": "a", "name": "A", "role": "viewer", "entitled_sources": ["msci", "reported"]},
        {"token": "vb", "user_id": "b", "name": "B", "role": "viewer", "wall_id": "PUBLIC_EQUITY"},
    ]}))
    users = load_users(path)
    assert users["va"].entitled_sources == ["msci", "reported"] and users["va"].wall_id is None
    assert users["vb"].entitled_sources is None and users["vb"].wall_id == "PUBLIC_EQUITY"


def test_init_postgres_seeds_the_capex_schema(pg):
    """`arp db init-postgres` on a new database seeds the released schema of Alembic 0003, and a second run keeps it."""
    from typer.testing import CliRunner

    from arp.cli import app
    from arp.config import get_settings
    from arp.db.fields import SchemaRegistry, released_fields
    from tests.postgres_helpers import fresh_database

    with fresh_database(pg) as fresh:
        with pytest.MonkeyPatch.context() as mp:
            mp.setenv("ARP_POSTGRES_DSN", fresh)
            get_settings.cache_clear()
            try:
                for _ in range(2):
                    result = CliRunner().invoke(app, ["db", "init-postgres"])
                    assert result.exit_code == 0, result.output
            finally:
                get_settings.cache_clear()
        schema = SchemaRegistry(fresh).get("sch_transition_capex_v1")
        assert schema.release_flag is True
        assert [f.field_id for f in schema.fields] == ["tp_aligned_capex_eur", "tp_total_capex_eur"]
        released = released_fields(fresh)
        for fid in ("tp_aligned_capex_eur", "tp_total_capex_eur"):
            assert released[fid]["data_type"] == "currency_amount" and released[fid]["unit"] == "EUR"


def _company_is_restricted_column(conn) -> dict:
    from sqlalchemy import text

    return dict(conn.execute(text(
        "SELECT is_nullable, column_default FROM information_schema.columns "
        "WHERE table_name = 'companies' AND column_name = 'is_restricted'")).mappings().one())


def test_alembic_0003_tightens_a_nullable_is_restricted(pg):
    """Alembic over a database where init-postgres added the column nullable: 0003 still ends NOT NULL."""
    from alembic import command
    from sqlalchemy import text

    from arp.db.migrations import alembic_config, upgrade_head
    from arp.db.postgres import get_engine

    with get_engine(pg).begin() as conn:
        conn.execute(text("ALTER TABLE companies DROP COLUMN is_restricted"))
        conn.execute(text("ALTER TABLE companies ADD COLUMN is_restricted BOOLEAN"))
        conn.execute(text("INSERT INTO companies (name) VALUES ('Old Co')"))
    leave_stewardiq_voice(pg)  # 0004 is not idempotent (stewardiq-voice-schema-design D2)
    command.stamp(alembic_config(pg), "0002_signal_store_desk_uploads")
    try:
        upgrade_head(pg)
        with get_engine(pg).begin() as conn:
            col = _company_is_restricted_column(conn)
            assert col["is_nullable"] == "NO" and col["column_default"] == "false"
            assert conn.execute(text("SELECT is_restricted FROM companies")).scalar() is False
    finally:
        rebuild_database(pg)


def test_pick_fact_compares_aware_times_in_utc():
    from datetime import datetime, timedelta, timezone

    published = FactCandidate(TrustTier.PUBLISHED, 100, datetime(2026, 3, 1, 10, tzinfo=UTC))
    older = FactCandidate(TrustTier.APPROVED, 110, datetime(2026, 3, 1, 11, tzinfo=timezone(timedelta(hours=5))))
    pick = pick_fact([published, older])
    assert pick.winner.value == 100 and pick.warnings == []


def test_pick_fact_missing_value_is_not_a_conflict():
    rows = [FactCandidate(TrustTier.PUBLISHED, 100.0, date(2026, 1, 1), "reported"),
            FactCandidate(TrustTier.PROVIDER, None, date(2026, 1, 1), "msci")]
    assert pick_fact(rows).conflicting is False


def test_saved_but_unreleased_preset_is_still_listed(pg, wired, client):
    from arp.db.fields import SchemaRegistry
    from arp.domains.argus.public import PRESETS

    SchemaRegistry(pg).save(PRESETS["sch_transition_capex"]())  # saved, never released
    by_id = {m["field_id"]: m for m in client.get("/api/semantic/metrics").json()}
    assert by_id["tc_capex_total"]["source_kind"] == "preset"
