"""The monthly monitoring run: portfolio alerts, then stewardship triggers, for one month.

Blocked (nothing evaluated, nothing written) unless the month's latest holdings load for each portfolio and the
latest ESG load are `ok`. Re-running a month adds no alerts (the evaluators skip what is open) and flags nothing new."""

from __future__ import annotations

import calendar
from datetime import datetime
from typing import Literal

from pydantic import BaseModel

from arp.config import Settings
from arp.db.session import require_dsn
from arp.db.source_loads import latest_load
from arp.portfolio.climate.esg_intake import MONTH
from arp.portfolio.monitoring.evaluator import evaluate_news_triggers, evaluate_threshold_rules, list_alerts
from arp.stewardship import alerts_feed, monitoring, vote_ledger_feed
from arp.stewardship.alerts_feed import LIVE
from arp.stewardship.config_store import PolicyStore
from arp.stewardship.trigger_store import TriggerStore
from arp.stewardship.universe import from_portfolio
from arp.storage.portfolio_store import PortfolioStore
from arp.storage.postgres_engagement_store import PostgresEngagementStore

GRADE_LETTERS = "ABCDEF"  # the transition grades of arp/showcase/simulate.py GRADES


def month_end(month: str) -> str:
    first = datetime.strptime(month, "%Y-%m")  # ValueError if malformed
    return f"{month}-{calendar.monthrange(first.year, first.month)[1]:02d}"


class MonthlyRunResult(BaseModel):
    status: Literal["ran", "blocked"]
    blocked_reasons: list[str] = []
    alerts: int = 0
    triggers: int = 0


def default_esg_provider(store: PortfolioStore, month: str) -> str:
    """The provider used when none is named: `default`, or `simulated` for a month that has only a simulated ESG load
    (`arp showcase load`), so "Run now" works on those months."""
    if latest_load(store, "esg", "default", month) is None and latest_load(store, "esg", "simulated", month) is not None:
        return "simulated"
    return "default"


def load_status(store: PortfolioStore, month: str, portfolio_ids: list[str], esg_provider: str | None = None) -> dict:
    """The month's latest load per source and the reasons a run of it is blocked. Computed on demand, never stored."""
    if not MONTH.fullmatch(month):  # load records are keyed "2026-09"; strptime would also take "2026-9"
        raise ValueError("month must be YYYY-MM")
    esg_provider = esg_provider or default_esg_provider(store, month)

    def status(kind: str, source: str) -> str:
        load = latest_load(store, kind, source, month)
        return "missing" if load is None else load.status

    holdings = {p: status("holdings", p) for p in portfolio_ids}
    esg = status("esg", esg_provider)
    reasons = [f"holdings load for {p} in {month}: {s}" for p, s in holdings.items() if s != "ok"]
    if esg != "ok":
        reasons.append(f"esg load for {esg_provider} in {month}: {esg}")
    return {"month": month, "holdings": holdings, "esg": {"provider": esg_provider, "status": esg}, "blocked_reasons": reasons}


def run_month(
    store: PortfolioStore, settings: Settings, month: str, *, portfolio_ids: list[str], esg_provider: str | None = None
) -> MonthlyRunResult:
    esg_provider = esg_provider or default_esg_provider(store, month)
    reasons = load_status(store, month, portfolio_ids, esg_provider)["blocked_reasons"]
    if reasons:
        return MonthlyRunResult(status="blocked", blocked_reasons=reasons)
    # ESG for month M usually arrives after M ends: date observation lookups to the latest OK ESG load, not the month end
    obs_as_of = max(month_end(month), latest_load(store, "esg", esg_provider, month).at[:10])
    raised = evaluate_threshold_rules(store, as_of=month_end(month))
    raised += evaluate_news_triggers(store, min_severity=settings.portfolio_monitoring_news_min_severity)
    live = [a for a in list_alerts(store) if a.status in LIVE]
    held: dict[str, str] = {}
    sample = from_portfolio(store, as_of=obs_as_of, held_isins_out=held)
    votes = vote_ledger_feed.ledger_rows_for_settings(settings, sample["issuers"], held)
    for fields in (vote_ledger_feed.issuer_fields(votes), alerts_feed.issuer_fields(live)):
        for issuer in sample["issuers"]:
            issuer["fields"].update(fields.get(issuer["issuer_id"], {}))
    records = PostgresEngagementStore(require_dsn(settings)).list_all()
    triggers = monitoring.evaluate(PolicyStore(settings.stewardship_streams_dir).active("monitoring_rules"), sample, records)
    trigger_store = TriggerStore(settings.stewardship_streams_dir, dsn=settings.postgres_dsn)
    stored = trigger_store.record_run(month, triggers)
    # what the Home hub's "Monitoring & Alerts" step reads; a blocked run records nothing
    store.append_governance_event("monthly_run_recorded", {"month": month, "alerts": len(raised), "triggers": len(stored)})
    return MonthlyRunResult(status="ran", alerts=len(raised), triggers=len(stored))
