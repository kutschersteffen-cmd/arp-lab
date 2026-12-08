"""`FactSource` over Postgres facts and PortfolioStore data points, each row tagged with its trust tier by the
stored-marker table of spec agent-semantic-layer-ontology Phase 1.2 (first match wins)."""

from __future__ import annotations

from dataclasses import replace
from datetime import date, datetime
from uuid import UUID

from sqlalchemy import and_, exists, or_, select

from arp.db import models as m
from arp.db.postgres_models import PublishedFactModel
from arp.db.session import transaction
from arp.domains.data_hub.semantic.resolver import legacy_keys
from arp.normalise.fx import convert_amount
from arp.platform.semantic.ports import StoredFact
from arp.portfolio import datapoint_mapping

SIMULATED_SLUG = "simulated"
UNKNOWN_SOURCE = "unknown"  # entitlement key of a provider observation without a data source
_STATUS_TIER = {
    m.FactStatus.APPROVED: "approved", m.FactStatus.EDITED: "approved", m.FactStatus.AUTO_ACCEPTED: "auto_accepted",
    m.FactStatus.PENDING_REVIEW: "pending_review", m.FactStatus.HELD: "held",
}
_OBSERVATION_TIER = {m.SourceKind.XBRL: "xbrl", m.SourceKind.PROVIDER: "provider"}
# PortfolioStore data point source -> trust tier. `extracted` points passed grounding and checks.
DATAPOINT_TIER = {
    "simulated": "simulated", "estimated_proxy": "estimated_proxy", "extracted": "auto_accepted",
    "internal_api": "provider", "catalogue": "provider",
}


def _iso(v: date | str | None) -> str | None:
    return v.isoformat() if isinstance(v, date) else v


def _dt(v: datetime | str | None) -> datetime | None:
    if v is None or isinstance(v, datetime):
        return v
    try:
        return datetime.fromisoformat(v)
    except ValueError:
        return None


def _float(v) -> float | None:
    return None if v is None else float(v)


def _period_filter(column, period_end: str | None, snapshot_date: str | None, as_date: bool):
    conv = (lambda s: date.fromisoformat(s)) if as_date else (lambda s: s)
    clauses = []
    if period_end is not None:
        clauses.append(column == conv(period_end))
    if snapshot_date is not None:
        clauses.append(or_(column.is_(None), column <= conv(snapshot_date)) if as_date else column <= snapshot_date)
    return clauses


class PostgresFactSource:
    """Reads on every call. `store` is the PortfolioStore whose data points are read (default: the app's)."""

    def __init__(self, dsn: str | None = None, store=None) -> None:
        self.dsn = dsn
        self._store = store

    @property
    def store(self):
        if self._store is None:
            from arp.storage.factories import get_portfolio_store

            return get_portfolio_store()
        return self._store

    def facts(
        self, company_uuids: list[str] | None, field_ids: list[str], *, period_end: str | None, as_of: str | None,
        include_citations: bool, limit: int, snapshot_date: str | None = None,
    ) -> list[StoredFact]:
        ids = None if company_uuids is None else [UUID(c) for c in company_uuids]
        with transaction(self.dsn) as s:
            sources = {d.source_id: d for d in s.scalars(select(m.DataSource))}
            out = self._published(s, ids, field_ids, period_end, as_of, snapshot_date)
            out += self._company_facts(s, ids, field_ids, period_end, as_of, snapshot_date, sources)
            out += self._observations(s, ids, field_ids, period_end, as_of, snapshot_date, sources)
            if include_citations:
                out = self._with_citations(s, out)
            keys = legacy_keys(s, company_uuids) if company_uuids is not None else None
        if period_end is None:
            out += self._datapoints(company_uuids, keys, field_ids, snapshot_date or as_of)
        return out

    @staticmethod
    def _published(s, ids, field_ids, period_end, as_of, snapshot_date) -> list[StoredFact]:
        P = PublishedFactModel
        q = select(P).where(P.field_id.in_(field_ids), P.company_id.is_not(None),
                            *_period_filter(P.period_end, period_end, snapshot_date, as_date=False))
        if ids is not None:
            q = q.where(P.company_id.in_(ids))
        if as_of is None:
            q = q.where(P.valid_to.is_(None))
        else:
            q = q.where(P.valid_from <= as_of, or_(P.valid_to.is_(None), P.valid_to > as_of))
        return [
            StoredFact(company_uuid=str(r.company_id), field_id=r.field_id, period_end=r.period_end, basis=r.basis or "",
                       tier="published", value=r.value, unit=r.unit, canonical_value=r.canonical_value,
                       canonical_unit=r.canonical_unit, valid_from=_dt(r.valid_from))
            for r in s.scalars(q)
        ]

    @staticmethod
    def _company_facts(s, ids, field_ids, period_end, as_of, snapshot_date, sources) -> list[StoredFact]:
        F, Obs = m.CompanyFact, m.FieldObservation
        q = (select(F, Obs).join(Obs, Obs.id == F.observation_id)
             .where(F.field_id.in_(field_ids), *_period_filter(F.period_end, period_end, snapshot_date, as_date=True)))
        if ids is not None:
            q = q.where(F.company_id.in_(ids))
        if as_of is None:
            q = q.where(F.valid_to.is_(None))
        else:
            q = q.where(F.valid_from <= as_of, or_(F.valid_to.is_(None), F.valid_to > as_of))
        out = []
        for f, o in s.execute(q):
            src = sources.get(o.source_id)
            tier = "simulated" if src is not None and src.slug == SIMULATED_SLUG else _STATUS_TIER[f.status]
            out.append(StoredFact(
                company_uuid=str(f.company_id), field_id=f.field_id, period_end=_iso(f.period_end), basis=f.basis,
                tier=tier, value=f.value, unit=o.unit, canonical_value=_float(f.canonical_value),
                canonical_unit=f.canonical_unit, valid_from=f.valid_from, source=src.slug if src else None,
                source_slug=src.slug if src else None, licence=src.licence.value if src else None,
                observation_id=o.id,
            ))
        return out

    @staticmethod
    def _observations(s, ids, field_ids, period_end, as_of, snapshot_date, sources) -> list[StoredFact]:
        """Observations no `company_facts` row points at: xbrl and provider rows get their tier, a `simulated`
        source makes any row simulated, and extraction or manual rows have no tier and are never returned."""
        Obs = m.FieldObservation
        has_fact = exists().where(m.CompanyFact.observation_id == Obs.id)
        q = select(Obs).where(
            Obs.field_id.in_(field_ids), ~has_fact, Obs.value_state.in_([m.ValueState.FOUND, m.ValueState.ZERO]),
            *_period_filter(Obs.period_end, period_end, snapshot_date, as_date=True),
        )
        if ids is not None:
            q = q.where(Obs.company_id.in_(ids))
        if as_of is not None:
            q = q.where(Obs.created_at <= as_of)
        out = []
        for o in s.scalars(q):
            src = sources.get(o.source_id)
            tier = "simulated" if src is not None and src.slug == SIMULATED_SLUG else _OBSERVATION_TIER.get(o.source_kind)
            if tier is None:
                continue
            out.append(StoredFact(
                company_uuid=str(o.company_id), field_id=o.field_id, period_end=_iso(o.period_end), basis=o.basis,
                tier=tier, value=o.value, unit=o.unit, canonical_value=_float(o.canonical_value),
                canonical_unit=o.canonical_unit, valid_from=o.created_at,
                # a provider value with no recorded source fails closed under an entitlement filter (D15)
                source=src.slug if src else o.source_kind.value,
                source_slug=src.slug if src else (UNKNOWN_SOURCE if o.source_kind == m.SourceKind.PROVIDER else None),
                licence=src.licence.value if src else None, observation_id=o.id,
            ))
        return out

    @staticmethod
    def _with_citations(s, facts: list[StoredFact]) -> list[StoredFact]:
        obs_ids = [f.observation_id for f in facts if f.observation_id is not None]
        if not obs_ids:
            return facts
        cites: dict[int, list[dict]] = {}
        for c in s.scalars(select(m.ValueCitation).where(m.ValueCitation.observation_id.in_(obs_ids))
                           .order_by(m.ValueCitation.id)):
            cites.setdefault(c.observation_id, []).append(
                {"doc_id": c.doc_id, "page": c.page, "quote": c.quote, "grounded": c.grounded, "role": c.role.value})
        return [replace(f, citations=tuple(cites.get(f.observation_id, ()))) if f.observation_id else f for f in facts]

    def _datapoints(self, company_uuids, keys, field_ids, as_of: str | None) -> list[StoredFact]:
        """One PortfolioStore data point per company and field, picked by `datapoint_mapping` (the selection
        `compute_waci` uses), never a copy of it."""
        store = self.store
        if keys is None:  # every company: walk the stored data point keys back to companies
            keys = self._all_keys(field_ids)
        out = []
        for cid, legacy in sorted(keys.items()):
            for key in sorted(legacy | {cid}):
                for fid in field_ids:
                    obs = datapoint_mapping.resolve_field_value(store, key, fid, as_of)
                    if obs is None or obs.source not in DATAPOINT_TIER:
                        continue
                    out.append(StoredFact(
                        company_uuid=cid, field_id=fid, period_end=None, basis="", tier=DATAPOINT_TIER[obs.source],
                        value=obs.value, unit=obs.unit, valid_from=_dt(obs.observed_at), source=f"datapoint:{obs.source}",
                    ))
        return out

    def _all_keys(self, field_ids: list[str]) -> dict[str, set[str]]:
        wanted = set(field_ids)
        stored = {k for k, f in self.store.list_observation_keys() if f in wanted}
        out: dict[str, set[str]] = {}
        with transaction(self.dsn) as s:
            for key in stored:
                try:
                    cid = UUID(key)
                except ValueError:
                    cid = s.scalar(select(m.CompanyIdentifier.company_id).where(and_(
                        m.CompanyIdentifier.scheme == m.IdScheme.UNIVERSE, m.CompanyIdentifier.value == key.upper(),
                        m.CompanyIdentifier.valid_to.is_(None))))
                if cid is not None:
                    out.setdefault(str(cid), set()).add(key)
        return out

    def convert(self, value: float, from_unit: str, to_unit: str, period_end: str | None) -> float | None:
        year = int(period_end[:4]) if period_end else date.today().year - 1
        converted, _rate = convert_amount(value, from_unit, to_unit, year)
        return converted
