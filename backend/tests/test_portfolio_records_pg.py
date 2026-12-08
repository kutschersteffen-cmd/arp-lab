"""Spec postgres-only-state slice 3: the portfolio side records in Postgres (AC-44..48, AC-50b, AC-51, AC-54)."""

from __future__ import annotations

import json

import pytest
from sqlalchemy import create_engine, inspect, pool, select, text

from arp.db.json_document_repo import JsonDocumentRepo
from arp.db.postgres_models import PortfolioEventModel, PortfolioObservationModel
from arp.schemas.common import now_iso
from arp.schemas.portfolio import DataPointObservation, HolderConfig, Holding, NewsItem, NewsRiskFlag, PortfolioGroup
from arp.schemas.portfolio_monitoring import AlertRule
from arp.storage.portfolio_store import PortfolioStore
from arp.storage.postgres_portfolio_store import PostgresPortfolioStore

pytestmark = pytest.mark.usefixtures("pg")


@pytest.fixture
def store(pg, tmp_path):
    return PostgresPortfolioStore(pg, PortfolioStore(tmp_path / "files"))


def _holding(holder="p1", security="s1", date="2026-10-31") -> Holding:
    return Holding(holder_id=holder, kind="portfolio", security_id=security, as_of_date=date, source="file", currency="EUR", quantity=1, market_value_eur=1.0)


def test_ac44_alert_events_come_back_in_append_order_with_a_timestamp(store):
    store.append_alert_event("c1", "alert_raised", {"alert_id": "a1"})
    store.append_alert_event("c1", "status_changed", {"alert_id": "a1"})
    events = store.list_alert_events("c1")
    assert [e["event_type"] for e in events] == ["alert_raised", "status_changed"]
    assert all(isinstance(e["at"], str) for e in events)


def test_ac45_scope_ids_are_distinct_and_sorted(store):
    for scope in ("c2", "c1", "c2"):
        store.append_alert_event(scope, "alert_raised", {})
    assert store.list_all_alert_scope_ids() == ["c1", "c2"]


def test_ac46_news_and_flags_filter_by_company_in_append_order(store):
    for cid in ("c1", "c2"):
        store.append_news(NewsItem(news_id=f"n-{cid}", company_id=cid, headline="h", excerpt="e", published_at=now_iso()))
        store.append_flag(NewsRiskFlag(news_id=f"n-{cid}", company_id=cid, category="other", severity="low", rationale="r", quote="e"))
    assert [n.company_id for n in store.list_news("c1")] == ["c1"]
    assert [n.company_id for n in store.list_news()] == ["c1", "c2"]
    assert [f.company_id for f in store.list_flags("c1")] == ["c1"]
    assert [f.company_id for f in store.list_flags()] == ["c1", "c2"]


def test_ac46c_governance_events_append_in_order(store):
    store.append_governance_event("load_recorded", {"x": 1})
    store.append_governance_event("load_recorded", {"x": 1})
    events = store.list_governance_events()
    assert len(events) == 2 and all(e["event_type"] == "load_recorded" and e["x"] == 1 and "at" in e for e in events)


def test_ac47_a_revision_is_write_once(store):
    first, second = [_holding(security="s1")], [_holding(security="s2")]
    store.save_revision("portfolio", "p1", "2026-10-31", 1, first)
    with pytest.raises(FileExistsError):
        store.save_revision("portfolio", "p1", "2026-10-31", 1, second)
    assert store.load_revision("portfolio", "p1", "2026-10-31", 1) == first


def test_ac48_revisions_list_sorted(store):
    for n in (2, 1):
        store.save_revision("portfolio", "p1", "2026-10-31", n, [_holding()])
    assert store.list_revisions("portfolio", "p1", "2026-10-31") == [1, 2]


def test_groups_keep_every_version_and_the_latest_wins(store, pg):
    store.save_group(PortfolioGroup(group_id="g1", name="G1", kind="companies", members=["c2", "c1"]))
    store.save_group(PortfolioGroup(group_id="g1", name="G2", kind="companies", members=["c1"]))
    assert store.get_group("g1").name == "G2"
    assert len(JsonDocumentRepo(pg, "portfolio_groups").get("g1")["versions"]) == 2
    assert [g.group_id for g in store.list_groups()] == ["g1"]


def test_rules_and_holders_are_documents(store, pg):
    store.save_rule(AlertRule(rule_id="r1", name="R", rule_type="concentration_threshold", comparator="gt", threshold_value=10))
    store.save_holder(HolderConfig(holder_id="h1", kind="portfolio", name="H"))
    assert [r.rule_id for r in store.list_rules()] == ["r1"]
    assert store.get_holder("portfolio", "h1").name == "H"
    assert JsonDocumentRepo(pg, "holders").exists("portfolio:h1")
    assert store.delete_rule("r1") is True and store.delete_rule("r1") is False
    assert not JsonDocumentRepo(pg, "alert_rules").exists("r1")


def _obs(company="c1", field="f1", at="2026-01-10", source="internal_api", value=1.0) -> DataPointObservation:
    return DataPointObservation(company_id=company, field_id=field, field_name=field, value=value, source=source, observed_at=at)


def test_ac55_an_observation_is_a_row_not_a_file(store, tmp_path):
    store.append_observation(obs := _obs())
    assert store.load_observations("c1", "f1") == [obs]
    with store._session() as session:
        assert len(session.scalars(select(PortfolioObservationModel)).all()) == 1
    assert not (tmp_path / "files" / "datapoints").exists()


def test_ac56_latest_takes_the_last_real_one_on_or_before_as_of(store):
    for at, source in (("2026-01-10", "internal_api"), ("2026-02-10", "simulated"), ("2026-03-10", "internal_api")):
        store.append_observation(_obs(at=at, source=source))
    picked = [store.latest_observation("c1", "f1", as_of).observed_at[:10] for as_of in ("2026-02-28", "2026-12-31", None)]
    assert picked == ["2026-01-10", "2026-03-10", "2026-03-10"]
    assert store.latest_observation("c1", "f1", "").observed_at[:10] == "2026-03-10"  # "" means no limit, as on files


def test_ac57_a_simulated_one_stands_in_when_no_real_one_exists(store):
    store.append_observation(_obs("c2", at="2026-01-10", source="simulated"))
    assert store.latest_observation("c2", "f1", "2026-12-31").source == "simulated"
    assert store.latest_observation("c2", "f1", "2025-12-31") is None


def test_ac58_bulk_latest_equals_the_per_pair_pick(store):
    import random

    rng = random.Random(58)
    for n in range(50):
        for _ in range(rng.randint(1, 4)):
            store.append_observation(_obs(f"c{n}", "f1", f"2026-{rng.randint(1, 12):02d}-10", rng.choice(["internal_api", "simulated"]), rng.random()))
    for as_of in ("2026-03-31", "2026-08-31", "2026-12-31", None):
        bulk = store.latest_observations(as_of)
        for company, field in store.list_observation_keys():
            assert bulk.get((company, field)) == store.latest_observation(company, field, as_of)
        assert set(bulk) <= set(store.list_observation_keys())
    assert set(store.latest_observations("2026-12-31", {"nope"})) == set()


def test_ac59_bulk_latest_of_81000_pairs_takes_two_seconds_at_most(store):
    import statistics
    import time

    from sqlalchemy import insert

    rows = [{"company_id": f"c{n // 50}", "field_id": f"f{n % 50}", "observed_at": f"2026-0{k}-10", "source": "internal_api",
             "payload": _obs(f"c{n // 50}", f"f{n % 50}", f"2026-0{k}-10").model_dump(mode="json")} for n in range(81_000) for k in (1, 2)]
    with store._session() as session:
        session.execute(insert(PortfolioObservationModel), rows)
        session.commit()
    store._ready()
    times = []
    for _ in range(3):
        start = time.perf_counter()
        assert len(store.latest_observations("2026-12-31")) == 81_000
        times.append(time.perf_counter() - start)
    assert statistics.median(times) <= 2.0, times


def test_ac60_observation_keys_are_distinct_and_sorted(store):
    for company, field in (("c2", "f1"), ("c1", "f2"), ("c1", "f1"), ("c1", "f1")):
        store.append_observation(_obs(company, field))
    assert store.list_observation_keys() == [("c1", "f1"), ("c1", "f2"), ("c2", "f1")]


def test_the_file_store_has_the_same_bulk_method(tmp_path):
    files = PortfolioStore(tmp_path)
    files.append_observation(_obs("c1", "f1"))
    files.append_observation(_obs("c2", "f1", source="simulated"))
    assert set(files.latest_observations("2026-12-31")) == {("c1", "f1"), ("c2", "f1")}
    assert set(files.latest_observations("2025-12-31")) == set()
    assert set(files.latest_observations("2026-12-31", {"zz"})) == set()


def _write_old_files(root, *, governance_lines=2):
    """One file of each of the nine kinds, as the file store wrote them."""
    file_store = PortfolioStore(root)
    file_store.save_group(PortfolioGroup(group_id="grp_a", name="G", kind="companies", members=["c1"]))
    file_store.save_rule(AlertRule(rule_id="rule_a", name="R", rule_type="concentration_threshold", comparator="gt", threshold_value=1))
    file_store.save_holder(HolderConfig(holder_id="h1", kind="portfolio", name="H"))
    file_store.append_alert_event("c1", "alert_raised", {"alert_id": "a1"})
    for _ in range(governance_lines):
        file_store.append_governance_event("load_recorded", {})
    file_store.append_holdings_audit({"action": "configure", "holder_id": "h1"})
    file_store.append_news(NewsItem(news_id="n1", company_id="c1", headline="h", excerpt="e", published_at=now_iso()))
    file_store.append_flag(NewsRiskFlag(news_id="n1", company_id="c1", category="other", severity="low", rationale="r", quote="e"))
    file_store.save_revision("portfolio", "p1", "2026-10-31", 1, [_holding()])
    file_store.append_observation(_obs())
    return {p: p.read_bytes() for p in root.rglob("*") if p.is_file()}


def test_ac50b_import_files_counts_each_kind_once_and_leaves_the_files(pg, tmp_path):
    before = _write_old_files(tmp_path / "files")
    store = PostgresPortfolioStore(pg, PortfolioStore(tmp_path / "files"))
    assert list(store.import_files().items()) == [
        ("groups", 1), ("alert_rules", 1), ("holders", 1), ("alert", 1), ("governance", 2), ("holdings_audit", 1),
        ("news", 1), ("risk_flag", 1), ("holdings_revisions", 1), ("observations", 1),
    ]
    assert JsonDocumentRepo(pg, "portfolio_import").exists("done")
    assert store.import_files() is None  # marker set
    assert {p: p.read_bytes() for p in (tmp_path / "files").rglob("*") if p.is_file()} == before
    assert store.get_group("grp_a") and store.get_rule("rule_a") and store.get_holder("portfolio", "h1")
    assert len(store.list_governance_events()) == 2 and store.load_revision("portfolio", "p1", "2026-10-31", 1)
    assert store.latest_observation("c1", "f1") is not None


def test_first_use_imports_and_never_overwrites_a_row(pg, tmp_path):
    _write_old_files(tmp_path / "files")
    JsonDocumentRepo(pg, "alert_rules").put("rule_a", {**json.loads(PortfolioStore(tmp_path / "files").get_rule("rule_a").model_dump_json()), "name": "kept"})
    store = PostgresPortfolioStore(pg, PortfolioStore(tmp_path / "files"))
    assert store.get_rule("rule_a").name == "kept"  # the first call imported, the existing row stayed
    assert store.get_group("grp_a") is not None
    with store._session() as session:
        assert len(session.scalars(select(PortfolioEventModel).where(PortfolioEventModel.stream == "governance")).all()) == 2


def test_a_stream_with_rows_is_not_imported_again(pg, tmp_path):
    _write_old_files(tmp_path / "files")
    store = PostgresPortfolioStore(pg, PortfolioStore(tmp_path / "files"))
    with store._session() as session:  # a row written before any import ran
        session.add(PortfolioEventModel(stream="governance", payload={"event_type": "x"}))
        session.commit()
    assert store.import_files()["governance"] == 0


def test_cli_import_files_prints_one_line_per_kind_then_already_imported(pg, tmp_path, monkeypatch):
    from typer.testing import CliRunner

    from arp.cli import app
    from arp.config import get_settings

    _write_old_files(tmp_path / "files")
    monkeypatch.setenv("ARP_PORTFOLIOS_DIR", str(tmp_path / "files"))
    get_settings.cache_clear()
    first = CliRunner().invoke(app, ["portfolio", "import-files"])
    assert first.exit_code == 0 and first.output.splitlines()[:3] == ["  groups: 1 imported", "  alert_rules: 1 imported", "  holders: 1 imported"]
    second = CliRunner().invoke(app, ["portfolio", "import-files"])
    assert second.exit_code == 0 and second.output.strip() == "Already imported."


def test_ac61_an_observation_file_imports_in_line_order_and_stays(pg, tmp_path):
    files = PortfolioStore(tmp_path / "files")
    files.append_observation(_obs("c61", "f61", "2026-01-10", value=1.0))
    files.append_observation(_obs("c61", "f61", "2026-02-10", value=2.0))
    path = files.observations_path("c61", "f61")
    before = path.read_bytes()
    store = PostgresPortfolioStore(pg, PortfolioStore(tmp_path / "files"))
    assert store.import_files()["observations"] == 1
    with store._session() as session:
        rows = session.scalars(select(PortfolioObservationModel).where(PortfolioObservationModel.company_id == "c61").order_by(PortfolioObservationModel.id)).all()
    assert [r.payload["value"] for r in rows] == [1.0, 2.0] and path.read_bytes() == before


def test_a_pair_with_rows_is_not_imported_from_its_file(pg, tmp_path):
    PortfolioStore(tmp_path / "files").append_observation(_obs("c1", "f1", value=1.0))
    store = PostgresPortfolioStore(pg, PortfolioStore(tmp_path / "other"))
    store.append_observation(_obs("c1", "f1", value=9.0))  # its first call imports nothing and sets the marker
    with store._session() as session:
        session.execute(text("DELETE FROM app_documents WHERE namespace = 'portfolio_import'"))
        session.commit()
    store = PostgresPortfolioStore(pg, PortfolioStore(tmp_path / "files"))
    assert store.import_files()["observations"] == 0
    assert [o.value for o in store.load_observations("c1", "f1")] == [9.0]


def test_ac54_downgrade_drops_all_three_tables_and_upgrade_brings_them_back(pg):
    from alembic import command

    from arp.db.migrations import alembic_config, upgrade_head

    engine = create_engine(pg, poolclass=pool.NullPool)
    tables = {"portfolio_events", "holdings_revisions", "portfolio_observations"}
    try:
        upgrade_head(pg)
        command.downgrade(alembic_config(pg), "0016_run_trace")  # below 0017_portfolio_records
        assert not tables & set(inspect(engine).get_table_names())
        upgrade_head(pg)
        assert tables <= set(inspect(engine).get_table_names())
    finally:
        engine.dispose()


def test_load_field_observations_reads_one_field_of_many_companies_in_one_query(store, tmp_path):
    for company, value in (("c1", 1.0), ("c1", 2.0), ("c2", 3.0)):
        store.append_observation(_obs(company, "f1", value=value))
    store.append_observation(_obs("c1", "f2", value=9.0))
    got = store.load_field_observations(["c1", "c2", "c3"], "f1")
    assert {c: [o.value for o in obs] for c, obs in got.items()} == {"c1": [1.0, 2.0], "c2": [3.0]}
    files = PortfolioStore(tmp_path / "plain")
    files.append_observation(_obs("c1", "f1", value=1.0))
    assert list(files.load_field_observations(["c1", "c2"], "f1")) == ["c1"]
