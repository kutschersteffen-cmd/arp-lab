"""The Theme Radar signal store: every item an Emerging Themes scan fetches, kept once per content hash in
`signal_items`, with its embedding cached in `chunk_embeddings` (`chunk_id = "signal:" + content_hash`), plus
recorded scan runs and Radar health metrics in `signal_scans`."""

from __future__ import annotations

import hashlib
import logging
from datetime import UTC, datetime

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from arp.db.engine import get_engine
from arp.db.postgres_models import SignalItemModel, SignalScanModel
from arp.schemas.emerging_themes import (
    SIGNAL_SOURCE_TYPE,
    RawMention,
    SignalItem,
    SignalScan,
    SignalSourceType,
)

logger = logging.getLogger(__name__)


def content_hash(url: str, title: str, text: str) -> str:
    def norm(s: str) -> str:
        return " ".join(s.split())

    return hashlib.sha256(f"{url}\n{norm(title)}\n{norm(text)}".encode()).hexdigest()


def _ensure_utc(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def _parse_time(value: str | None) -> datetime | None:
    if value is None:
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    return _ensure_utc(parsed)


def _require_time(value: str) -> datetime:
    parsed = _parse_time(value)
    if parsed is None:
        raise ValueError(f"Invalid ISO 8601 timestamp: {value!r}")
    return parsed


def _iso(value: datetime) -> str:
    return _ensure_utc(value).isoformat()


class SignalStore:
    def __init__(self, dsn: str) -> None:
        self._dsn = dsn
        self._engine = get_engine(dsn)

    def add_items(self, items: list[RawMention], *, seen_at: datetime | None = None) -> int:
        """Stores each item whose hash is new; for a stored hash only moves `last_seen_at`. Returns rows inserted."""
        seen = _ensure_utc(seen_at) if seen_at is not None else datetime.now(UTC)
        rows: dict[str, dict] = {}
        for m in items:
            h = content_hash(m.url, m.title, m.text)
            if h in rows:
                continue
            published_at = _parse_time(m.published_at)
            rows[h] = {
                "content_hash": h,
                "source": m.source_type.value,
                "source_type": SIGNAL_SOURCE_TYPE[m.source_type].value,
                "title": m.title,
                "text": m.text,
                "url": m.url,
                "raw_entity_names": m.raw_entity_names,
                "published_at": published_at,
                # A published_at that does not parse as ISO 8601 is stored as null and flagged estimated.
                "published_at_is_estimated": m.published_at_is_estimated or (m.published_at is not None and published_at is None),
                "item_at": published_at or seen,
                "first_seen_at": seen,
                "last_seen_at": seen,
            }
        if not rows:
            return 0
        with Session(self._engine) as session:
            inserted = set(
                session.scalars(
                    pg_insert(SignalItemModel)
                    .values(list(rows.values()))
                    .on_conflict_do_nothing()
                    .returning(SignalItemModel.content_hash)
                )
            )
            seen_before = set(rows) - inserted
            if seen_before:
                session.execute(
                    update(SignalItemModel)
                    .where(SignalItemModel.content_hash.in_(seen_before))
                    .values(last_seen_at=seen)
                )
            session.commit()
        if inserted:
            self._embed([rows[h] for h in rows if h in inserted])
        return len(inserted)

    def _embed(self, rows: list[dict]) -> None:
        from arp.retrieval import embeddings
        from arp.storage.postgres_embeddings import PgVectorEmbeddingsStore

        try:
            vectors = embeddings.embed_texts([f"{r['title']}\n{r['text']}" for r in rows])
            PgVectorEmbeddingsStore(self._dsn).store_embeddings(
                {"signal:" + r["content_hash"]: v for r, v in zip(rows, vectors, strict=True)},
                embeddings.EMBED_MODEL_NAME,
            )
        except Exception:  # noqa: BLE001 - the items stay stored, without embeddings
            logger.exception("Embedding %d signal items failed", len(rows))

    def read_items(
        self,
        *,
        since: datetime,
        until: datetime | None = None,
        source_types: list[SignalSourceType] | None = None,
    ) -> list[SignalItem]:
        query = select(SignalItemModel).where(SignalItemModel.item_at >= _ensure_utc(since))
        if until is not None:
            query = query.where(SignalItemModel.item_at < _ensure_utc(until))
        if source_types is not None:
            query = query.where(SignalItemModel.source_type.in_([t.value for t in source_types]))
        with Session(self._engine) as session:
            rows = session.scalars(query.order_by(SignalItemModel.item_at, SignalItemModel.content_hash)).all()
            return [
                SignalItem(
                    content_hash=r.content_hash,
                    source=r.source,
                    source_type=r.source_type,
                    title=r.title,
                    text=r.text,
                    url=r.url,
                    raw_entity_names=r.raw_entity_names,
                    published_at=_iso(r.published_at) if r.published_at else None,
                    published_at_is_estimated=r.published_at_is_estimated,
                    item_at=_iso(r.item_at),
                    first_seen_at=_iso(r.first_seen_at),
                    last_seen_at=_iso(r.last_seen_at),
                )
                for r in rows
            ]

    def record_scan(self, scan: SignalScan) -> None:
        row = SignalScanModel(
            scan_id=scan.scan_id,
            kind=scan.kind,
            run_id=scan.run_id,
            started_at=_require_time(scan.started_at),
            finished_at=_require_time(scan.finished_at),
            items_fetched=dict(scan.items_fetched),
            items_new=dict(scan.items_new),
            fetch_failures=dict(scan.fetch_failures),
            lag_hours=dict(scan.lag_hours),
            unclustered_share=scan.unclustered_share,
        )
        with Session(self._engine) as session:
            session.add(row)
            session.commit()

    def latest_scans(self, limit: int = 10) -> list[SignalScan]:
        query = (
            select(SignalScanModel)
            .order_by(SignalScanModel.finished_at.desc(), SignalScanModel.scan_id.desc())
            .limit(limit)
        )
        with Session(self._engine) as session:
            rows = session.scalars(query).all()
            return [
                SignalScan(
                    scan_id=r.scan_id,
                    kind=r.kind,
                    run_id=r.run_id,
                    started_at=_iso(r.started_at),
                    finished_at=_iso(r.finished_at),
                    items_fetched=r.items_fetched,
                    items_new=r.items_new,
                    fetch_failures=r.fetch_failures or {},
                    lag_hours=r.lag_hours or {},
                    unclustered_share=r.unclustered_share,
                )
                for r in rows
            ]

    def lag_hours_by_source(self, source_names: list[str], as_of: datetime) -> dict[str, float | None]:
        if not source_names:
            return {}
        as_of_utc = _ensure_utc(as_of)
        query = (
            select(SignalItemModel.source, func.max(SignalItemModel.first_seen_at))
            .where(SignalItemModel.source.in_(source_names))
            .group_by(SignalItemModel.source)
        )
        with Session(self._engine) as session:
            latest = {source: max_seen for source, max_seen in session.execute(query).all()}
        result: dict[str, float | None] = {}
        for name in source_names:
            ts = latest.get(name)
            if ts is None:
                result[name] = None
            else:
                hours = max(0.0, (as_of_utc - _ensure_utc(ts)).total_seconds() / 3600.0)
                result[name] = round(hours, 1)
        return result
