"""`HoldingsSource`: portfolio snapshots joined to registry companies, and the portfolio maths of `arp.portfolio`
(weighted average, PCAF) applied to them, never re-implemented (spec agent-semantic-layer-ontology, Phase 2.2)."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import select

from arp.db import models as m
from arp.db.session import transaction
from arp.domains.data_hub.semantic.facts import DATAPOINT_TIER
from arp.domains.data_hub.semantic.resolver import describe_companies
from arp.platform.semantic.ports import HoldingRow
from arp.portfolio import aggregation
from arp.portfolio.climate.metrics import compute_financed_emissions
from arp.schemas.portfolio import Holding, SecurityRef
from arp.storage.portfolio_store import portfolio_directories


class _TierFilteredStore:
    """A PortfolioStore view whose data points keep only sources of the allowed trust tiers, so the PCAF maths runs
    unchanged on exactly the values the caller's trust floor admits."""

    def __init__(self, store, allowed_tiers: frozenset[str]) -> None:
        self._store = store
        self._sources = {src for src, tier in DATAPOINT_TIER.items() if tier in allowed_tiers}

    def load_observations(self, company_id: str, field_id: str):
        return [o for o in self._store.load_observations(company_id, field_id) if o.source in self._sources]

    def __getattr__(self, name):
        return getattr(self._store, name)


class PortfolioHoldingsSource:
    """Reads the PortfolioStore the climate analytics read (default: the app's)."""

    def __init__(self, dsn: str | None = None, store=None) -> None:
        self.dsn = dsn
        self._store = store

    @property
    def store(self):
        if self._store is None:
            from arp.storage.factories import get_portfolio_store

            return get_portfolio_store()
        return self._store

    def portfolio_ids(self) -> list[str]:
        return sorted(p.portfolio_id for p in self.store.list_portfolios())

    def _snapshots(self, portfolio_ids: list[str], as_of: str | None) -> list[Holding]:
        store, out = self.store, []
        for pid in portfolio_ids:
            dates = [d for d in store.list_snapshot_dates(pid) if as_of is None or d <= as_of]
            if dates:
                out += store.load_snapshot(pid, dates[-1])
        return out

    def _company_uuids(self, universe_ids: set[str]) -> dict[str, str]:
        """universe (legacy) company id -> registry UUID, through the active `UNIVERSE` alias or the id itself."""
        out: dict[str, str] = {}
        with transaction(self.dsn) as s:
            for cid, value in s.execute(select(m.CompanyIdentifier.company_id, m.CompanyIdentifier.value).where(
                    m.CompanyIdentifier.scheme == m.IdScheme.UNIVERSE, m.CompanyIdentifier.valid_to.is_(None),
                    m.CompanyIdentifier.value.in_({u.upper() for u in universe_ids}))):
                out.update({u: str(cid) for u in universe_ids if u.upper() == value})
            for u in universe_ids - set(out):
                try:
                    uid = UUID(u)
                except ValueError:
                    continue
                if s.get(m.Company, uid) is not None:
                    out[u] = str(uid)
        return out

    def holdings(self, portfolio_ids: list[str], as_of: str | None) -> list[HoldingRow]:
        """Each portfolio's latest snapshot on or before `as_of` (latest overall when None)."""
        holdings = self._snapshots(portfolio_ids, as_of)
        securities, _companies = portfolio_directories(self.store)
        universe = {s.company_id for s in securities.values() if s.company_id}
        uuids = self._company_uuids(universe)
        with transaction(self.dsn) as s:
            info = describe_companies(s, [UUID(u) for u in set(uuids.values())])
        rows = []
        for h in holdings:
            sec = securities.get(h.security_id)
            cid = uuids.get(sec.company_id) if sec and sec.company_id else None
            company = info.get(cid) if cid else None
            rows.append(HoldingRow(
                portfolio_id=h.portfolio_id, security_id=h.security_id, as_of_date=h.as_of_date,
                market_value_eur=h.market_value_eur or 0.0, company_uuid=cid,
                dimensions={
                    "portfolio_id": h.portfolio_id, "company_id": cid,
                    "sector": company.sector if company else None, "country": company.country if company else None,
                    "currency": sec.currency if sec else h.currency, "asset_class": sec.asset_class if sec else None,
                },
            ))
        return rows

    def weighted_average(self, holdings: list[HoldingRow], values: list[float | None]) -> float | None:
        """`aggregation.aggregate`'s market-value weighted average over the given holdings, as one group;
        `values[i]` is holding i's value, already resolved as of that holding's own snapshot date."""
        if not holdings:
            return None
        hs = [Holding.model_construct(holder_id="*", kind="portfolio", security_id=str(i),
                                      as_of_date=h.as_of_date, market_value_eur=h.market_value_eur)
              for i, h in enumerate(holdings)]
        secs = {x.security_id: SecurityRef.model_construct(security_id=x.security_id, name=x.security_id,
                                                           asset_class="other", currency="EUR", company_id=x.security_id)
                for x in hs}
        per_holding = {str(i): v for i, v in enumerate(values) if v is not None}
        result = aggregation.aggregate(hs, secs, {}, group_by="portfolio_id", metric="weighted_avg_datapoint",
                                       as_of=max(h.as_of_date for h in holdings), data_point_values=per_holding)
        return result.rows[0].weighted_avg_value if result.rows else None

    def financed_emissions(self, holdings: list[HoldingRow], allowed_tiers: frozenset[str]) -> dict:
        """`compute_financed_emissions` (PCAF) over exactly these holdings, on the data points the floor admits,
        once per snapshot date so each holding's issuer data resolves as of its own snapshot; the parts are summed."""
        keys = {(h.portfolio_id, h.security_id, h.as_of_date) for h in holdings}
        store = self.store
        securities, _companies = portfolio_directories(store)
        filtered = _TierFilteredStore(store, allowed_tiers)
        total = {"financed_emissions_tco2e": 0.0, "covered_market_value_eur": 0.0, "uncovered_holding_count": 0}
        for snap in sorted({k[2] for k in keys}):
            real = [h for pid in sorted({k[0] for k in keys if k[2] == snap}) for h in store.load_snapshot(pid, snap)
                    if (h.portfolio_id, h.security_id, h.as_of_date) in keys]
            part = compute_financed_emissions(filtered, real, securities, as_of=snap)
            for k in total:
                total[k] += part[k]
        return total
