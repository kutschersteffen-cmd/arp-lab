"""stewardiq-portfolio-monitor-design: monitor maths, charts, CLI and the ask chart (the spec's `unit` rows, plus
own checks of the holdout rows against fixture F1). Postgres tests make their own database at Alembic head, because
the shared test database is built by `ensure_schema` and has no `v_portfolio_issuer_risk_hotspots`."""

from __future__ import annotations

import json
import math
import os
import sys
import uuid
from contextlib import contextmanager
from pathlib import Path

import pytest
from pydantic import ValidationError
from sqlalchemy import create_engine, make_url, pool, text
from typer.testing import CliRunner

from arp.domains.stewardiq.portfolio_monitor.ask_chart import chart_for_answer
from arp.domains.stewardiq.portfolio_monitor.chart_spec import ChartRow, PortfolioChartSpec
from arp.domains.stewardiq.portfolio_monitor.monitor import (
    Issuer,
    MonitorFilters,
    MonitorInputError,
    breakdown,
    build_chart,
    cli_command,
    compute_monitor,
    kpis,
)
from arp.domains.stewardiq.portfolio_monitor.vega import to_vega_lite
from arp.schemas.portfolio import AggregationResult, AggregationRow, AnalyticSpec, TrendPoint

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from seed_portfolio_monitor_f1 import F1_SQL  # noqa: E402

DSN = os.environ.get("ARP_TEST_POSTGRES_DSN")
needs_pg = pytest.mark.skipif(not DSN, reason="ARP_TEST_POSTGRES_DSN not set -- opt-in Postgres integration test")



@contextmanager
def _database():
    from alembic import command

    from arp.db.migrations import alembic_config

    name = f"arp_pm_{uuid.uuid4().hex[:10]}"
    admin = create_engine(DSN, poolclass=pool.NullPool, isolation_level="AUTOCOMMIT")
    dsn = make_url(DSN).set(database=name).render_as_string(hide_password=False)
    with admin.connect() as conn:
        conn.execute(text(f"CREATE DATABASE {name}"))
    try:
        command.upgrade(alembic_config(dsn), "head")
        yield dsn
    finally:
        with admin.connect() as conn:
            conn.execute(text(f"DROP DATABASE IF EXISTS {name} WITH (FORCE)"))
        admin.dispose()




@pytest.fixture(scope="module")
def f1():
    if not DSN:
        pytest.skip("ARP_TEST_POSTGRES_DSN not set")
    with _database() as dsn:
        engine = create_engine(dsn, poolclass=pool.NullPool)
        with engine.begin() as conn:
            for sql in F1_SQL:
                conn.execute(text(sql))
        engine.dispose()
        yield dsn


@pytest.fixture(scope="module")
def empty_db():
    if not DSN:
        pytest.skip("ARP_TEST_POSTGRES_DSN not set")
    with _database() as dsn:
        yield dsn


def _by_name(resp):
    return {i.issuer_name: i for i in resp.issuers}


@needs_pg
def test_monitor_unfiltered_ledger(f1):  # AC-1 .. AC-7
    m = compute_monitor(f1, MonitorFilters())
    assert m.currency == "EUR" and m.as_of_date == "2026-09-30"
    assert [i.issuer_name for i in m.issuers] == ["Alpha Power", "Beta Steel", "Gamma Soft"]
    a, b, c = (_by_name(m)[n] for n in ("Alpha Power", "Beta Steel", "Gamma Soft"))
    assert (a.exposure_eur, a.equity_eur, a.fixed_income_eur) == (120000000.0, 100000000.0, 20000000.0)
    assert (a.portfolio_ids, a.portfolios_holding) == (["P1", "P2"], 2)
    assert (a.financed_emissions_ktco2e, b.financed_emissions_ktco2e, c.financed_emissions_ktco2e) == (60.0, 50.0, 0.0)
    assert (a.walk_talk_gap, a.composite_risk_score, a.waci_tco2e_per_eur_m) == (20.0, 80.0, 400.0)
    assert c.composite_risk_score is None and c.waci_tco2e_per_eur_m is None
    assert [i.is_hotspot for i in m.issuers] == [True, False, False]
    assert (a.active_engagement_id, b.active_engagement_id, c.active_engagement_id) == (None, "ENG-B", None)


@needs_pg
def test_monitor_kpis_and_breakdowns(f1):  # AC-8 .. AC-13
    m = compute_monitor(f1, MonitorFilters())
    k = m.kpis
    assert (k.exposure_eur, k.equity_eur, k.fixed_income_eur, k.financed_emissions_ktco2e) == (
        200000000.0, 180000000.0, 20000000.0, 110.0)
    assert (k.waci_tco2e_per_eur_m, k.waci_coverage_pct) == (341.18, 85.0)
    assert (k.issuer_count, k.hotspot_count, k.engaged_exposure_pct) == (3, 1, 25.0)
    assert [(s.label, s.weight_pct) for s in m.by_sector] == [
        ("Utilities", 60.0), ("Materials", 25.0), ("Information Technology", 15.0)]
    assert [(r.label, r.issuer_count) for r in m.by_region] == [("DE", 1), ("FR", 1), ("US", 1)]
    assert [g.programme_id for g in m.programme_gaps] == [
        "ai", "climate", "governance", "nature", "norm_violations", "supply_chain"]
    climate = next(g for g in m.programme_gaps if g.programme_id == "climate")
    assert (climate.assessed_issuers, climate.flagged_issuers, climate.avg_gap_score) == (2, 1, 63.75)
    assert _by_name(m)["Alpha Power"].programme_gaps["climate"] == 87.5
    assert _by_name(m)["Gamma Soft"].programme_gaps["climate"] is None


@needs_pg
@pytest.mark.parametrize(("filters", "expected"), [
    (MonitorFilters(portfolio_id="P1"), {"Alpha Power": 100000000.0, "Beta Steel": 50000000.0}),
    (MonitorFilters(portfolio_id="P2"), {"Alpha Power": 20000000.0, "Gamma Soft": 30000000.0}),
    (MonitorFilters(asset_class="fixed_income"), {"Alpha Power": 20000000.0}),
    (MonitorFilters(sector="materials"), {"Beta Steel": 50000000.0}),
    (MonitorFilters(region="us"), {"Gamma Soft": 30000000.0}),
    (MonitorFilters(hotspots_only=True), {"Alpha Power": 120000000.0}),
])
def test_monitor_filters(f1, filters, expected):  # AC-14 .. AC-19
    m = compute_monitor(f1, filters)
    assert {i.issuer_name: i.exposure_eur for i in m.issuers} == expected
    assert m.kpis.exposure_eur == sum(expected.values())


@needs_pg
def test_single_portfolio_threshold_and_pro_rata(f1):  # AC-14, AC-15, AC-16
    p1 = _by_name(compute_monitor(f1, MonitorFilters(portfolio_id="P1")))
    assert p1["Alpha Power"].financed_emissions_ktco2e == 50.0 and p1["Alpha Power"].is_hotspot
    assert not _by_name(compute_monitor(f1, MonitorFilters(portfolio_id="P2")))["Alpha Power"].is_hotspot
    assert _by_name(compute_monitor(f1, MonitorFilters(asset_class="fixed_income")))["Alpha Power"].equity_eur == 0.0


@needs_pg
@pytest.mark.parametrize(("filters", "detail"), [
    (MonitorFilters(portfolio_id="NOPE"), "unknown portfolio_id 'NOPE'"),
    (MonitorFilters(asset_class="crypto"), "asset_class must be equity or fixed_income"),
])
def test_monitor_refuses_bad_filters(f1, filters, detail):  # AC-20, AC-21
    with pytest.raises(MonitorInputError, match=detail):
        compute_monitor(f1, filters)


@needs_pg
def test_monitor_empty(empty_db):  # AC-23
    m = compute_monitor(empty_db, MonitorFilters())
    assert m.issuers == [] and m.kpis.exposure_eur == 0.0 and m.kpis.waci_tco2e_per_eur_m is None
    assert m.as_of_date is None and [c.data for c in m.charts] == [[], []]


@needs_pg
def test_monitor_charts(f1):  # AC-25 .. AC-28
    m = compute_monitor(f1, MonitorFilters())
    bar, pareto = (c.model_dump(mode="json") for c in m.charts)
    assert (bar["chart_id"], bar["chart_type"], bar["unit"], bar["subtitle"]) == (
        "exposure_by_sector", "bar", "EUR", "As of 2026-09-30 · Currency: EUR")
    assert bar["data"] == [{"label": "Utilities", "value": 120000000.0}, {"label": "Materials", "value": 50000000.0},
                           {"label": "Information Technology", "value": 30000000.0}]
    assert bar["cli_command"] == "arp portfolio chart --type bar --group-by sector --metric exposure_eur --top 10"
    assert (pareto["chart_id"], pareto["unit"]) == ("emissions_pareto", "ktCO2e")
    assert [(r["label"], r["value"], r["cumulative_pct"]) for r in pareto["data"]] == [
        ("Alpha Power", 60.0, 54.55), ("Beta Steel", 50.0, 100.0), ("Gamma Soft", 0.0, 100.0)]
    one = compute_monitor(f1, MonitorFilters(portfolio_id="P1"), top_n=1).charts[1]
    assert one.cli_command == ("arp portfolio chart --type pareto --group-by issuer --metric financed_emissions"
                               " --top 1 --portfolio P1")
    assert [r.cumulative_pct for r in one.data] == [100.0]


def test_cli_command_quotes_filters():
    f = MonitorFilters(asset_class="equity", sector='Big "S"', region="de", hotspots_only=True)
    assert cli_command("bar", "sector", "waci", 5, f) == (
        'arp portfolio chart --type bar --group-by sector --metric waci --top 5 --asset-class equity'
        ' --sector "Big \\"S\\"" --region "de" --hotspots-only')


def _cli(dsn, *args, monkeypatch):
    from arp.cli import app
    from arp.config import get_settings

    monkeypatch.setenv("ARP_POSTGRES_DSN", dsn)
    get_settings.cache_clear()
    try:
        return CliRunner().invoke(app, ["portfolio", "chart", *args])
    finally:
        get_settings.cache_clear()


@needs_pg
def test_cli_json_matches_monitor(f1, monkeypatch):  # AC-29, AC-30
    out = _cli(f1, "--type", "bar", "--group-by", "sector", "--metric", "exposure_eur", "--top", "10",
               monkeypatch=monkeypatch)
    assert out.exit_code == 0, out.output
    assert json.loads(out.stdout)["data"] == compute_monitor(f1, MonitorFilters()).charts[0].model_dump()["data"]
    waci = json.loads(_cli(f1, "--group-by", "region", "--metric", "waci", monkeypatch=monkeypatch).stdout)
    assert waci["data"] == [{"label": "DE", "value": 400.0}, {"label": "FR", "value": 200.0}]
    assert (waci["coverage_pct"], waci["unit"]) == (85.0, "tCO2e/EUR m")


@needs_pg
@pytest.mark.parametrize(("args", "line"), [
    (["--metric", "dollars"], "--metric must be one of exposure_eur, financed_emissions, waci, composite_risk, walk_talk_gap"),
    (["--type", "bubble"], "--type must be one of bar, pareto, donut, trend"),
    (["--top", "0"], "--top must be at least 1"),
    (["--portfolio", "NOPE"], "--portfolio: unknown portfolio_id 'NOPE'"),
    (["--asset-class", "crypto"], "--asset-class must be equity or fixed_income"),
    (["--export", "png"], "--export png needs --output"),
])
def test_cli_refusals(f1, monkeypatch, args, line):  # AC-31
    out = _cli(f1, *args, monkeypatch=monkeypatch)
    assert out.exit_code == 2
    assert out.stderr.splitlines() == [line]


@needs_pg
def test_cli_svg_deterministic_and_png(f1, monkeypatch, tmp_path):  # AC-32, AC-33
    pytest.importorskip("vl_convert")
    one = _cli(f1, "--group-by", "sector", "--export", "svg", monkeypatch=monkeypatch)
    two = _cli(f1, "--group-by", "sector", "--export", "svg", monkeypatch=monkeypatch)
    assert one.exit_code == 0 and one.stdout.startswith("<svg") and one.stdout == two.stdout
    png = tmp_path / "c.png"
    assert _cli(f1, "--export", "png", "--output", str(png), monkeypatch=monkeypatch).exit_code == 0
    assert png.read_bytes().startswith(b"\x89PNG")


@needs_pg
def test_cli_svg_without_extra(f1, monkeypatch):  # AC-34
    import builtins

    real_import = builtins.__import__

    def no_vl(name, *a, **kw):
        if name == "vl_convert":
            raise ImportError(name)
        return real_import(name, *a, **kw)

    monkeypatch.setattr(builtins, "__import__", no_vl)
    out = _cli(f1, "--export", "svg", monkeypatch=monkeypatch)
    assert out.exit_code == 2 and "install the reporting extra" in out.stderr


def _spec(**kw):
    base = {"chart_id": "x", "chart_type": "bar", "title": "t", "metric": "m", "group_by": "g", "unit": "EUR", "data": []}
    return PortfolioChartSpec(**{**base, **kw})


@pytest.mark.parametrize("kw", [{"unit": "USD"}, {"unit": "EUR m$"}, {"unit": "£"}, {"currency": "USD"}, {"chart_type": "heatmap"}])
def test_chart_spec_rejects_foreign_currency(kw):  # AC-35
    with pytest.raises(ValidationError):
        _spec(**kw)


def test_chart_spec_nan_becomes_zero_and_omits_missing_cumulative():  # AC-35, D6
    spec = _spec(data=[ChartRow(label="a", value=math.nan)])
    assert spec.model_dump(mode="json")["data"] == [{"label": "a", "value": 0.0}]


def test_vega_lite_shapes():  # D9
    bar = to_vega_lite(_spec(subtitle="As of 2026-09-30 · Currency: EUR", data=[ChartRow(label="a", value=1.0)]))
    assert bar["$schema"] == "https://vega.github.io/schema/vega-lite/v5.json"
    assert bar["data"]["values"] == [{"label": "a", "value": 1.0}]
    assert bar["title"] == {"text": "t", "subtitle": "As of 2026-09-30 · Currency: EUR"}
    assert to_vega_lite(_spec())["mark"]["type"] == "text"
    assert to_vega_lite(_spec(subtitle="x"))["title"]["subtitle"] == "x · Currency: EUR"
    pareto = to_vega_lite(_spec(chart_type="pareto", data=[ChartRow(label="a", value=1.0, cumulative_pct=100.0)]))
    assert [layer["mark"]["type"] for layer in pareto["layer"]] == ["bar", "line"]
    assert to_vega_lite(_spec(chart_type="donut", data=[ChartRow(label="a", value=1.0)]))["mark"]["innerRadius"] == 55
    assert to_vega_lite(_spec(chart_type="trend", data=[ChartRow(label="a", value=1.0)]))["mark"]["type"] == "line"


def _result(rows, metric="market_value_sum", as_of="2026-09-30", total=0.0):
    return AggregationResult(spec_name="s", as_of=as_of, metric=metric, group_by="sector", rows=rows,
                             total_market_value_eur=total)


def _analytic(metric="market_value_sum"):
    return AnalyticSpec(name="Exposure by sector", group_by="sector", metric=metric)


def test_ask_bar_chart():  # AC-36 (shape)
    rows = [AggregationRow(group_value="B", market_value_eur=5.0), AggregationRow(group_value="A", market_value_eur=9.0)]
    chart = chart_for_answer(resolvable=True, spec=_analytic(), result=_result(rows), trend=None, unit="EUR")
    assert (chart.chart_type, chart.unit, chart.cli_command) == ("bar", "EUR", None)
    assert [(r.label, r.value) for r in chart.data] == [("A", 9.0), ("B", 5.0)]
    assert chart.subtitle == "As of 2026-09-30 · Currency: EUR"


def test_ask_count_and_datapoint_units():
    rows = [AggregationRow(group_value="A", holding_count=3, weighted_avg_value=None)]
    count = chart_for_answer(resolvable=True, spec=_analytic("count"), result=_result(rows, "count"), trend=None, unit="")
    assert (count.unit, count.data[0].value) == ("count", 3.0)
    dp = chart_for_answer(resolvable=True, spec=_analytic("weighted_avg_datapoint"),
                          result=_result(rows, "weighted_avg_datapoint"), trend=None, unit="USD/t")
    assert (dp.unit, dp.data[0].value) == ("score", 0.0)


def test_ask_trend_chart():  # AC-37 (shape)
    pts = [TrendPoint(as_of="2026-09-30", result=_result([], total=7.0)),
           TrendPoint(as_of="2026-06-30", result=_result([], total=3.0))]
    chart = chart_for_answer(resolvable=True, spec=_analytic(), result=None, trend=pts, unit="EUR")
    assert chart.chart_type == "trend"
    assert [(r.label, r.value) for r in chart.data] == [("2026-06-30", 3.0), ("2026-09-30", 7.0)]
    rows = [AggregationRow(group_value="A", market_value_eur=1.0, weighted_avg_value=10.0),
            AggregationRow(group_value="B", market_value_eur=3.0, weighted_avg_value=20.0),
            AggregationRow(group_value="C", market_value_eur=5.0, weighted_avg_value=None)]
    dp = chart_for_answer(resolvable=True, spec=_analytic("weighted_avg_datapoint"), result=None, unit="t",
                          trend=[TrendPoint(as_of="2026-09-30", result=_result(rows, "weighted_avg_datapoint"))])
    assert dp.data[0].value == 17.5


def test_ask_unresolvable_has_no_chart():  # AC-38
    assert chart_for_answer(resolvable=False, spec=None, result=None, trend=None, unit="") is None


# --- the routes ------------------------------------------------------------------------------------------------------


def _monitor_client(dsn, tmp_path, *, auth_mode="dev"):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from arp.api import deps
    from arp.api.routers import portfolio
    from arp.config import Settings

    users = tmp_path / "users.json"
    users.write_text(json.dumps({"users": [{"token": "ta", "user_id": "u", "name": "A", "role": "analyst"}]}))
    app = FastAPI()
    app.include_router(portfolio.router)
    app.dependency_overrides[deps.settings_dep] = lambda: Settings(postgres_dsn=dsn, auth_mode=auth_mode, users_file=users)
    return TestClient(app)


@needs_pg
def test_monitor_route(f1, tmp_path):  # AC-1, AC-20 .. AC-22, AC-25 (over HTTP)
    c = _monitor_client(f1, tmp_path)
    c.headers["Authorization"] = "Bearer ta"
    body = c.get("/api/portfolio/monitor").json()
    assert body["currency"] == "EUR" and body["as_of_date"] == "2026-09-30"
    assert body["charts"][0]["data"][0] == {"label": "Utilities", "value": 120000000.0}
    assert body["filters"] == {"portfolio_id": None, "asset_class": None, "sector": None, "region": None,
                               "hotspots_only": False, "top_n": 10}
    r = c.get("/api/portfolio/monitor", params={"portfolio_id": "NOPE"})
    assert (r.status_code, r.json()) == (422, {"detail": "unknown portfolio_id 'NOPE'"})
    r = c.get("/api/portfolio/monitor", params={"asset_class": "crypto"})
    assert (r.status_code, r.json()) == (422, {"detail": "asset_class must be equity or fixed_income"})
    assert [c.get("/api/portfolio/monitor", params={"top_n": n}).status_code for n in (0, 201)] == [422, 422]


@needs_pg
def test_monitor_route_needs_sign_in(f1, tmp_path):  # AC-24
    c = _monitor_client(f1, tmp_path, auth_mode="local")
    assert c.get("/api/portfolio/monitor").status_code == 401
    assert c.get("/api/portfolio/monitor", headers={"Authorization": "Bearer ta"}).status_code == 200


def _ask_client(tmp_path, *outputs):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from arp.api import deps
    from arp.api.auth import Principal, current_user
    from arp.api.routers import portfolio
    from arp.config import Settings
    from arp.schemas.common import CompanyRef
    from arp.schemas.portfolio import Holding, Portfolio, SecurityRef
    from arp.storage.portfolio_store import PortfolioStore

    class _LLM:
        def __init__(self, *outs):
            self.outs = list(outs)

        async def complete_structured(self, **kw):
            return self.outs.pop(0), None

    store = PortfolioStore(tmp_path)
    store.save_portfolio(Portfolio(portfolio_id="p1", name="P1"))
    for sid, cid, sector in (("a_eq", "a", "Utilities"), ("b_eq", "b", "Materials")):
        store.save_security(SecurityRef(security_id=sid, name=sid, asset_class="equity", currency="EUR", company_id=cid))
        store.save_company(CompanyRef(company_id=cid, name=cid.upper(), sector=sector))
    for day in ("2026-06-30", "2026-09-30"):
        store.save_snapshot("p1", day, [Holding(portfolio_id="p1", security_id=s, as_of_date=day, quantity=1, price=mv,
                                                market_value=mv, fx_rate_to_eur=1.0, market_value_eur=mv)
                                        for s, mv in (("a_eq", 30.0), ("b_eq", 70.0))])
    settings = Settings(portfolios_dir=tmp_path)
    app = FastAPI()
    app.include_router(portfolio.router)
    app.dependency_overrides[deps.get_portfolio_store] = lambda: store
    app.dependency_overrides[deps.get_llm_client] = lambda: _LLM(*outputs)
    app.dependency_overrides[deps.settings_dep] = lambda: settings
    app.dependency_overrides[current_user] = lambda: Principal(user_id="u", name="U", role="analyst")
    return TestClient(app), store, settings


def test_ask_attaches_bar_chart_and_keeps_answer(tmp_path):  # AC-36, AC-39
    import asyncio

    from arp.portfolio import qa_agent
    from arp.portfolio.qa_agent import _ParsedQuestion
    from arp.storage.portfolio_store import portfolio_directories

    parsed = _ParsedQuestion(resolvable=True, group_by="sector", metric="market_value_sum")
    c, store, settings = _ask_client(tmp_path, parsed)
    body = c.post("/api/portfolio/ask", json={"question": "exposure by sector"}).json()
    chart = body.pop("chart_spec")
    assert (chart["chart_type"], chart["unit"], chart["cli_command"]) == ("bar", "EUR", None)
    assert [(r["label"], r["value"]) for r in chart["data"]] == [("Materials", 70.0), ("Utilities", 30.0)]

    class _Again:
        async def complete_structured(self, **kw):
            return parsed, None

    securities, companies = portfolio_directories(store)
    plain, _ = asyncio.run(qa_agent.answer_question("exposure by sector", _Again(), store, securities, companies))
    plain_json = plain.model_dump(mode="json")
    for key in ("spec",):  # a fresh analytic id and timestamp each run
        body[key].pop("analytic_id"), body[key].pop("created_at")
        plain_json[key].pop("analytic_id"), plain_json[key].pop("created_at")
    assert body == plain_json
    from arp.core.jsonl_io import read_jsonl

    assert len(read_jsonl(settings.portfolios_dir / "qa_audit.jsonl")) == 1


def test_ask_trend_and_unresolvable(tmp_path):  # AC-37, AC-38
    from arp.portfolio.qa_agent import _ParsedQuestion

    trend = _ParsedQuestion(resolvable=True, group_by="sector", metric="market_value_sum")
    c, _, _ = _ask_client(tmp_path / "t", trend)
    body = c.post("/api/portfolio/ask", json={"question": "t", "date_range": ["2026-01-01", "2026-12-31"]}).json()
    assert body["chart_spec"]["chart_type"] == "trend"
    assert [(r["label"], r["value"]) for r in body["chart_spec"]["data"]] == [("2026-06-30", 100.0), ("2026-09-30", 100.0)]
    c2, _, _ = _ask_client(tmp_path / "u", _ParsedQuestion(resolvable=False, clarification_needed="which?"))
    none = c2.post("/api/portfolio/ask", json={"question": "u"}).json()
    assert none["resolvable"] is False and none["chart_spec"] is None


def _issuer_row(cid: str, name: str, exposure: float, sector: str = "Utilities"):
    return Issuer(company_id=cid, issuer_name=name, sector=sector, region="EU", exposure_eur=exposure,
                  equity_eur=exposure, fixed_income_eur=0.0, portfolios_holding=1, portfolio_ids=["p"],
                  waci_tco2e_per_eur_m=10.0, financed_emissions_ktco2e=1.0, walk_talk_gap=0.0,
                  composite_risk_score=50.0, active_engagement_id=None, is_hotspot=False, programme_gaps={})


def test_issuer_chart_keeps_same_name_companies_apart():  # review S3
    issuers = [_issuer_row("c1", "Acme", 100.0), _issuer_row("c2", "Acme", 50.0)]
    spec = build_chart(issuers, chart_type="bar", group_by="issuer", metric="exposure_eur", top=10, f=MonitorFilters(),
                       as_of_date=None)
    assert [(r.label, r.value) for r in spec.data] == [("Acme", 100.0), ("Acme", 50.0)]


def test_short_positions_keep_percentages_in_range():  # review S2
    issuers = [_issuer_row("c1", "Long", 100.0), _issuer_row("c2", "Short", -60.0, sector="Energy")]
    k = kpis(issuers)
    assert 0.0 <= k.waci_coverage_pct <= 100.0
    assert all(0.0 <= b.weight_pct <= 100.0 for b in breakdown(issuers, "sector"))
    spec = build_chart(issuers, chart_type="bar", group_by="sector", metric="waci", top=10, f=MonitorFilters(),
                       as_of_date=None)
    assert spec.coverage_pct is not None and spec.coverage_pct <= 100.0
