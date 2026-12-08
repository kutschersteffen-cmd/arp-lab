"""The portfolio side records in Postgres (spec postgres-only-state, slice 3), mixed into PostgresPortfolioStore:
groups, alert rules and holders as `app_documents`; alert, governance, holdings-audit, news and risk-flag lines in
`portfolio_events`; holdings revisions in `holdings_revisions`; data-point observations in `portfolio_observations`.

The first call of any of these methods imports the old files under `portfolios_dir` once per database
(`import_files`); the files are never changed or deleted.
"""

from __future__ import annotations

import logging
from collections.abc import Collection
from pathlib import Path
from typing import Any

from sqlalchemy import Text, cast, func, insert, select, text
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.dialects.postgresql import insert as pg_insert

from arp.core.safe_path import safe_id
from arp.db.json_document_repo import JsonDocumentRepo
from arp.db.postgres_models import HoldingsRevisionModel, PortfolioEventModel, PortfolioObservationModel
from arp.db.session import transaction
from arp.schemas.common import now_iso
from arp.schemas.portfolio import (
    DataPointObservation,
    HolderConfig,
    Holding,
    HoldingKind,
    NewsItem,
    NewsRiskFlag,
    PortfolioGroup,
)
from arp.schemas.portfolio_monitoring import AlertRule

logger = logging.getLogger(__name__)

_CHECKED: set[tuple[str, str]] = set()  # (dsn, portfolios_dir) whose import has run or been found done in this process
_BATCH = 5000  # rows per bulk insert


def _json(model) -> dict:
    return model.model_dump(mode="json")


def _pair(obs: DataPointObservation) -> tuple[str, str]:
    """The observation's (company_id, field_id), both checked by safe_id."""
    return safe_id(obs.company_id, label="company_id"), safe_id(obs.field_id, label="field_id")


def _obs_row(company_id: str, field_id: str, payload: dict) -> dict:
    return {"company_id": company_id, "field_id": field_id, "observed_at": str(payload.get("observed_at", "")),
            "source": str(payload.get("source", "")), "payload": payload}


def _latest_first(stmt, as_of: str | None):
    """`stmt` over portfolio_observations limited to `as_of` (None or "" = no limit), each pair's pick first:
    real before simulated, then the last appended."""
    M = PortfolioObservationModel
    if as_of:
        stmt = stmt.where(func.left(M.observed_at, 10) <= as_of)
    return stmt.order_by(M.source == "simulated", M.id.desc())


class PortfolioRecords:
    """Needs `_dsn`, `_files` (the file store, for its folder and readers) and `_session()` from its host."""

    def _docs(self, namespace: str) -> JsonDocumentRepo:
        return JsonDocumentRepo(self._dsn, namespace)

    def _ready(self) -> None:
        key = (self._dsn, str(self._files.portfolios_dir))
        if key not in _CHECKED:
            self.import_files()
            _CHECKED.add(key)

    # --- groups (versioned: latest save of an id wins) ---

    def save_group(self, group: PortfolioGroup) -> None:
        self._ready()
        self._docs("portfolio_groups").update(
            group.group_id, lambda cur: {"versions": [*(cur or {"versions": []})["versions"], _json(group)]}
        )

    def list_groups(self) -> list[PortfolioGroup]:
        self._ready()
        return [PortfolioGroup.model_validate(doc["versions"][-1]) for _key, doc in self._docs("portfolio_groups").list_items()]

    def get_group(self, group_id: str) -> PortfolioGroup | None:
        self._ready()
        doc = self._docs("portfolio_groups").get(group_id)
        return PortfolioGroup.model_validate(doc["versions"][-1]) if doc else None

    # --- alert rules ---

    def save_rule(self, rule: AlertRule) -> None:
        self._ready()
        self._docs("alert_rules").put(rule.rule_id, _json(rule))

    def delete_rule(self, rule_id: str) -> bool:
        """Removes the rule; its alerts stay in the event log. False when no such rule is stored."""
        self._ready()
        return self._docs("alert_rules").delete(rule_id)

    def get_rule(self, rule_id: str) -> AlertRule | None:
        self._ready()
        doc = self._docs("alert_rules").get(rule_id)
        return AlertRule.model_validate(doc) if doc else None

    def list_rules(self, enabled_only: bool = False) -> list[AlertRule]:
        self._ready()
        rules = [AlertRule.model_validate(doc) for _key, doc in self._docs("alert_rules").list_items()]
        return [r for r in rules if r.enabled] if enabled_only else rules

    # --- holders ---

    def save_holder(self, cfg: HolderConfig) -> None:
        self._ready()
        self._docs("holders").put(f"{cfg.kind}:{cfg.holder_id}", _json(cfg))

    def get_holder(self, kind: HoldingKind, holder_id: str) -> HolderConfig | None:
        self._ready()
        doc = self._docs("holders").get(f"{kind}:{holder_id}")
        return HolderConfig.model_validate(doc) if doc else None

    def list_holders(self) -> list[HolderConfig]:
        self._ready()
        return [HolderConfig.model_validate(doc) for _key, doc in self._docs("holders").list_items()]

    # --- append-only logs ---

    def _append(self, stream: str, payload: dict, *, scope_id: str | None = None, company_id: str | None = None) -> None:
        with self._session() as session:
            session.add(PortfolioEventModel(stream=stream, scope_id=scope_id, company_id=company_id, payload=payload))
            session.commit()

    def _lines(self, stream: str, *, scope_id: str | None = None, company_id: str | None = None) -> list[dict]:
        stmt = select(PortfolioEventModel.payload).where(PortfolioEventModel.stream == stream)
        if scope_id is not None:
            stmt = stmt.where(PortfolioEventModel.scope_id == scope_id)
        if company_id is not None:
            stmt = stmt.where(PortfolioEventModel.company_id == company_id)
        with self._session() as session:
            return [dict(p) for p in session.scalars(stmt.order_by(PortfolioEventModel.id))]

    def append_alert_event(self, scope_id: str, event_type: str, payload: dict) -> None:
        self._ready()
        self._append("alert", {"event_type": event_type, "at": now_iso(), **payload}, scope_id=safe_id(scope_id, label="scope_id"))

    def list_alert_events(self, scope_id: str) -> list[dict]:
        self._ready()
        return self._lines("alert", scope_id=safe_id(scope_id, label="scope_id"))

    def list_all_alert_scope_ids(self) -> list[str]:
        self._ready()
        with self._session() as session:
            return list(session.scalars(
                select(PortfolioEventModel.scope_id).where(PortfolioEventModel.stream == "alert").distinct().order_by(PortfolioEventModel.scope_id)
            ))

    def append_governance_event(self, event_type: str, payload: dict) -> None:
        self._ready()
        self._append("governance", {"event_type": event_type, "at": now_iso(), **payload})

    def list_governance_events(self) -> list[dict]:
        self._ready()
        return self._lines("governance")

    def append_holdings_audit(self, row: dict) -> None:
        self._ready()
        self._append("holdings_audit", row)

    def append_news(self, item: NewsItem) -> None:
        self._ready()
        self._append("news", _json(item), company_id=item.company_id)

    def list_news(self, company_id: str | None = None) -> list[NewsItem]:
        self._ready()
        return [NewsItem.model_validate(p) for p in self._lines("news", company_id=company_id)]

    def append_flag(self, flag: NewsRiskFlag) -> None:
        self._ready()
        self._append("risk_flag", _json(flag), company_id=flag.company_id)

    def list_flags(self, company_id: str | None = None) -> list[NewsRiskFlag]:
        self._ready()
        return [NewsRiskFlag.model_validate(p) for p in self._lines("risk_flag", company_id=company_id)]

    # --- holdings revisions (write-once) ---

    @staticmethod
    def _revision_key(kind: str, holder_id: str, as_of_date: str) -> tuple[str, str, str]:
        return safe_id(kind, label="kind"), safe_id(holder_id, label="holder_id"), safe_id(as_of_date, label="as_of_date")

    def save_revision(self, kind: HoldingKind, holder_id: str, as_of_date: str, revision: int, holdings: list[Holding]) -> None:
        self._ready()
        key = self._revision_key(kind, holder_id, as_of_date)
        stmt = (
            pg_insert(HoldingsRevisionModel)
            .values(kind=key[0], holder_id=key[1], as_of_date=key[2], revision=int(revision), holdings=[_json(h) for h in holdings])
            .on_conflict_do_nothing()
            .returning(HoldingsRevisionModel.revision)
        )
        with self._session() as session:
            written = session.execute(stmt).scalar_one_or_none()
            session.commit()
        if written is None:
            raise FileExistsError(f"{kind}/{holder_id}/{as_of_date}.r{int(revision)}")

    def load_revision(self, kind: HoldingKind, holder_id: str, as_of_date: str, revision: int) -> list[Holding]:
        self._ready()
        key = self._revision_key(kind, holder_id, as_of_date)
        with self._session() as session:
            row = session.get(HoldingsRevisionModel, (*key, int(revision)))
            return [Holding.model_validate(h) for h in row.holdings] if row else []

    def list_revisions(self, kind: HoldingKind, holder_id: str, as_of_date: str) -> list[int]:
        self._ready()
        key = self._revision_key(kind, holder_id, as_of_date)
        with self._session() as session:
            return list(session.scalars(
                select(HoldingsRevisionModel.revision)
                .where(HoldingsRevisionModel.kind == key[0], HoldingsRevisionModel.holder_id == key[1],
                       HoldingsRevisionModel.as_of_date == key[2])
                .order_by(HoldingsRevisionModel.revision)
            ))

    # --- data-point observations (append-only; the latest one per pair is a `real before simulated` pick) ---

    def append_observation(self, obs: DataPointObservation) -> None:
        self._ready()
        with self._session() as session:
            session.execute(insert(PortfolioObservationModel), [_obs_row(*_pair(obs), _json(obs))])
            session.commit()

    def append_new_observations(self, new: list[DataPointObservation]) -> int:
        """Appends the observations whose (company, field, source, period, value) is not stored yet, 5,000 rows per
        insert, and returns how many; a re-run adds nothing."""
        self._ready()
        M = PortfolioObservationModel
        for obs in new:
            _pair(obs)
        stored = select(M.company_id, M.field_id, M.source, func.coalesce(M.payload["period"].astext, ""), M.payload["value"])
        with self._session() as session:
            have = {tuple(row) for row in session.execute(stored.where(M.field_id.in_({o.field_id for o in new})))}
            fresh = [o for o in new if (o.company_id, o.field_id, o.source, o.period, o.value) not in have]
            rows = [_obs_row(o.company_id, o.field_id, _json(o)) for o in fresh]
            for start in range(0, len(rows), _BATCH):
                session.execute(insert(M), rows[start:start + _BATCH])
            session.commit()
        return len(fresh)

    def load_observations(self, company_id: str, field_id: str) -> list[DataPointObservation]:
        self._ready()
        stmt = select(PortfolioObservationModel.payload).where(
            PortfolioObservationModel.company_id == company_id, PortfolioObservationModel.field_id == field_id
        ).order_by(PortfolioObservationModel.id)
        with self._session() as session:
            return [DataPointObservation.model_validate(p) for p in session.scalars(stmt)]

    def load_field_observations(self, company_ids: Collection[str], field_id: str) -> dict[str, list[DataPointObservation]]:
        """`load_observations` of one field for many companies in one query; a company without any is absent."""
        self._ready()
        M = PortfolioObservationModel
        stmt = select(M.company_id, M.payload).where(M.field_id == field_id, M.company_id.in_(list(company_ids))).order_by(M.id)
        out: dict[str, list[DataPointObservation]] = {}
        with self._session() as session:
            for company_id, payload in session.execute(stmt):
                out.setdefault(company_id, []).append(DataPointObservation.model_validate(payload))
        return out

    def list_observation_keys(self) -> list[tuple[str, str]]:
        self._ready()
        cols = (PortfolioObservationModel.company_id, PortfolioObservationModel.field_id)
        with self._session() as session:
            return [(c, f) for c, f in session.execute(select(*cols).distinct().order_by(*cols))]

    def latest_observation(self, company_id: str, field_id: str, as_of: str | None = None) -> DataPointObservation | None:
        """The latest observation on or before `as_of` (None or "" = no limit), a real one before a simulated one."""
        self._ready()
        M = PortfolioObservationModel
        stmt = select(M.payload).where(M.company_id == company_id, M.field_id == field_id)
        with self._session() as session:
            payload = session.scalar(_latest_first(stmt, as_of).limit(1))
        return None if payload is None else DataPointObservation.model_validate(payload)

    def latest_observations(
        self, as_of: str | None = None, field_ids: Collection[str] | None = None
    ) -> dict[tuple[str, str], DataPointObservation]:
        """`latest_observation` of every recorded pair (only `field_ids` when given), in one query."""
        self._ready()
        M = PortfolioObservationModel
        stmt = select(M.company_id, M.field_id, cast(M.payload, Text)).ext(distinct_on(M.company_id, M.field_id)).order_by(M.company_id, M.field_id)
        if field_ids is not None:
            stmt = stmt.where(M.field_id.in_(list(field_ids)))
        stmt = _latest_first(stmt, as_of)
        with self._session() as session:
            # the payload as text, parsed once by pydantic-core, is faster than psycopg's JSON decode plus validation
            return {(c, f): DataPointObservation.model_validate_json(p) for c, f, p in session.execute(stmt)}

    def seed_latest_observations(self) -> dict[tuple[str, str], tuple]:
        """No compact cache file any more; runs the one-time import, which start-up waits for (universe.start_fill)."""
        self._ready()
        return {}

    def warm_observations(self, as_of: str) -> None:
        """What `fill_observation_cache` needs here: the one-time import has run. There is no cache to fill."""
        self._ready()

    def save_latest_observations(self, keys, unchanged_from: dict | None = None) -> bool:
        return False

    # --- one-time import of the old files ---

    def import_files(self) -> dict[str, int] | None:
        """Reads the old files under `portfolios_dir` into Postgres where no record exists yet, once per database.
        Returns the records written per kind, or None when the marker says it already ran."""
        marker = self._docs("portfolio_import")
        if marker.exists("done"):
            return None
        with transaction(self._dsn) as session:  # one importer at a time; the lock ends with the transaction
            session.execute(text("SELECT pg_advisory_xact_lock(hashtext('portfolio_import'))"))
            if marker.exists("done"):
                return None
            counts = {
                "groups": self._import_documents("portfolio_groups", self._group_docs()),
                "alert_rules": self._import_documents("alert_rules", self._files._read_json(self._files.rules_path())),
                "holders": self._import_documents("holders", self._files._read_json(self._files.holders_path())),
                "alert": self._import_alert_events(),
                "governance": self._import_stream("governance", self._files.governance_events_path()),
                "holdings_audit": self._import_stream("holdings_audit", self._files.holdings_audit_path()),
                "news": self._import_stream("news", self._files.news_path(), by_company=True),
                "risk_flag": self._import_stream("risk_flag", self._files.flags_path(), by_company=True),
                "holdings_revisions": self._import_revisions(),
                "observations": self._import_observations(),
            }
            marker.put_if_absent("done", {"imported_at": now_iso(), "counts": counts})
            return counts

    def _group_docs(self) -> dict[str, dict]:
        return {gid: {"versions": versions} for gid, versions in self._files._read_json(self._files.groups_path()).items()}

    def _import_documents(self, namespace: str, docs: dict[str, Any]) -> int:
        repo = self._docs(namespace)
        return sum(repo.put_if_absent(key, doc) for key, doc in docs.items())

    def _import_stream(self, stream: str, path: Path, *, scope_id: str | None = None, by_company: bool = False) -> int:
        """The file's lines as `stream` rows, unless that stream (and scope) has rows already."""
        E = PortfolioEventModel
        with self._session() as session:
            if session.scalar(select(func.count()).where(E.stream == stream, E.scope_id.is_not_distinct_from(scope_id))):
                return 0
            rows = self._files._read_jsonl(path)
            session.add_all(
                E(stream=stream, scope_id=scope_id, company_id=row.get("company_id") if by_company else None, payload=row)
                for row in rows
            )
            session.commit()
            return len(rows)

    def _import_alert_events(self) -> int:
        files = self._files
        return sum(self._import_stream("alert", files.alert_events_path(scope), scope_id=scope)
                   for scope in files.list_all_alert_scope_ids())

    def _import_observations(self) -> int:
        """Pairs whose file has no row yet, each file's lines in order; 5,000 rows per insert."""
        M = PortfolioObservationModel
        with self._session() as session:
            have = {(c, f) for c, f in session.execute(select(M.company_id, M.field_id).distinct())}
        batch: list[dict] = []
        pairs = 0

        def flush() -> None:
            if batch:
                with self._session() as session:
                    session.execute(insert(M), batch)
                    session.commit()
                batch.clear()

        for company_id, field_id in self._files.list_observation_keys():
            if (company_id, field_id) in have:
                continue
            rows = [r for r in self._files._read_jsonl(self._files.observations_path(company_id, field_id)) if isinstance(r, dict)]
            batch += [_obs_row(company_id, field_id, r) for r in rows]
            if rows:
                pairs += 1
                if pairs % 10_000 == 0:
                    logger.info("Imported the observations of %d pairs", pairs)
            if len(batch) >= _BATCH:
                flush()
        flush()
        return pairs

    def _import_revisions(self) -> int:
        root = self._files.portfolios_dir / "holdings" / "revisions"
        written = 0
        for path in sorted(root.glob("*/*/*.r*.jsonl")) if root.is_dir() else []:
            date, _, number = path.stem.rpartition(".r")
            if not date or not number.isdigit():
                continue
            stmt = pg_insert(HoldingsRevisionModel).values(
                kind=path.parent.parent.name, holder_id=path.parent.name, as_of_date=date, revision=int(number),
                holdings=self._files._read_jsonl(path),
            ).on_conflict_do_nothing().returning(HoldingsRevisionModel.revision)
            with self._session() as session:
                written += session.execute(stmt).scalar_one_or_none() is not None
                session.commit()
        return written

