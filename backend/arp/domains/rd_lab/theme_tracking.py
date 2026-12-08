"""Theme tracking (spec theme-tracking, slice 1): how many of a week's texts match each tracked theme's activities.

A tracked catalog theme is measured by its taxonomy's highest ratified version: a text matches an activity by the
whole-word keyword rule (`arp.research.keywords`), so every match can be explained by one keyword. One document per ISO
week lives in `app_documents` (namespace `theme_tracking`, key = the week). The trend flag reuses the radar's constants.
Reads and writes sit in `track_week` and `track_after_scan`; everything else takes its data as arguments.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from contextlib import suppress
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from statistics import mean, pstdev

from arp.config import Settings
from arp.db.json_document_repo import JsonDocumentRepo
from arp.db.session import require_dsn
from arp.domains.rd_lab.theme_catalog import load_records, sort_key
from arp.emerging_themes.radar import BASELINE_SCANS, HISTORY_SCANS, SD_FLOOR, flag_for, source_entropy
from arp.emerging_themes.signal_store import SignalStore
from arp.research.keywords import activity_match, kw_match, kw_pattern
from arp.schemas.common import now_iso
from arp.schemas.emerging_themes import SignalItem
from arp.schemas.taxonomy import Taxonomy
from arp.schemas.thematic import ActivityDefinition
from arp.storage.taxonomy_store import TaxonomyStore

NAMESPACE = "theme_tracking"
FLAG_ORDER = ("accelerating", "rising", "new", "steady", "cooling", "quiet")
THEME_EVIDENCE = 5
SNIPPET_MAX = 300
_SENTENCE_END = re.compile(r"(?<=[.!?]) |\r?\n")


class TrackingError(Exception):
    """A user error; `str(self)` is the line the CLI prints."""


@dataclass(frozen=True)
class TrackedTheme:
    candidate_id: str
    name: str
    taxonomy: Taxonomy  # the highest ratified version, the theme's definition


@dataclass(frozen=True)
class Trend:
    flag: str
    share: float  # at the latest period
    baseline_share: float
    burst: float
    mention_count: int


@dataclass(frozen=True)
class ThemeTrend:
    candidate_id: str
    name: str
    trend: Trend
    company_count: int


def week_bounds(period: str) -> tuple[datetime, datetime]:
    """Monday 00:00 UTC of the ISO week and of the next one."""
    if not re.fullmatch(r"[0-9]{4}-W[0-9]{2}", period):
        raise TrackingError("bad period")
    try:
        monday = date.fromisocalendar(int(period[:4]), int(period[6:]), 1)
    except ValueError:
        raise TrackingError("bad period") from None
    start = datetime(monday.year, monday.month, monday.day, tzinfo=UTC)
    return start, start + timedelta(days=7)


def period_before(period: str) -> str:
    iso = (week_bounds(period)[0] - timedelta(days=7)).isocalendar()
    return f"{iso.year}-W{iso.week:02d}"


def tracked_themes(records: dict[str, dict], taxonomies: TaxonomyStore) -> list[TrackedTheme]:
    """The tracked candidates that have a ratified taxonomy version now, in candidate id order."""
    themes = []
    for cid in sorted(records):
        record = records[cid]
        taxonomy = taxonomies.latest_ratified(record["taxonomy_id"]) if record.get("tracked") else None
        if taxonomy is not None:
            themes.append(TrackedTheme(cid, record["name"], taxonomy))
    return themes


def _item_text(item: SignalItem) -> str:
    return f"{item.title}\n{item.text}"


def _snippet(text: str, keyword: str) -> str:
    """The sentence holding the keyword's first occurrence: it ends after `.`, `!` or `?` and a space, or at a line break."""
    hit = kw_pattern(keyword).search(text)
    start = max((m.end() for m in _SENTENCE_END.finditer(text) if m.end() <= hit.start()), default=0)
    end = min((m.start() for m in _SENTENCE_END.finditer(text) if m.start() >= hit.end()), default=len(text))
    return text[start:end].strip()[:SNIPPET_MAX]


def _evidence(item: SignalItem, text: str, matched: list[ActivityDefinition]) -> dict:
    """What the first matching activity and its first matching seed keyword say about the text."""
    activity = matched[0]
    keyword = next(k for k in activity.seed_keywords if kw_match(k, text))
    return {
        "content_hash": item.content_hash, "title": item.title, "url": item.url, "published_at": item.published_at,
        "activity_id": activity.activity_id, "keyword": keyword, "snippet": _snippet(text, keyword),
    }


Hit = tuple[SignalItem, str, list[ActivityDefinition]]  # item, its text, the activities it matches


def _newest_first(hits: list[Hit]) -> list[Hit]:
    """Newest `published_at` first, undated last; ties by content hash (a reverse sort keeps equal items in order)."""
    return sorted(sorted(hits, key=lambda h: h[0].content_hash), key=lambda h: h[0].published_at or "", reverse=True)


def _theme_entry(theme: TrackedTheme, texts: list[tuple[SignalItem, str]]) -> dict:
    activities = theme.taxonomy.theme.activities
    hits = [(item, text, matched) for item, text in texts if (matched := [a for a in activities if activity_match(a, text)])]
    total = len(texts)
    per_activity = Counter(a.activity_id for _, _, matched in hits for a in matched)
    return {
        "candidate_id": theme.candidate_id, "name": theme.name, "taxonomy_id": theme.taxonomy.taxonomy_id,
        "taxonomy_version": theme.taxonomy.version, "mention_count": len(hits), "share": len(hits) / total,
        "source_counts": dict(Counter(item.source_type.value for item, _, _ in hits)),
        "activities": [
            {"activity_id": a.activity_id, "name": a.name, "mention_count": per_activity[a.activity_id],
             "share": per_activity[a.activity_id] / total}
            for a in activities
        ],
        "evidence": [_evidence(item, text, matched) for item, text, matched in _newest_first(hits)[:THEME_EVIDENCE]],
        "companies": [],
    }


def build_week(period: str, themes: list[TrackedTheme], items: list[SignalItem]) -> dict:
    texts = [(item, _item_text(item)) for item in items]
    return {
        "period": period, "tracked_at": now_iso(), "total_mentions": len(items),
        "themes": [_theme_entry(theme, texts) for theme in themes],
    }


def track_week(dsn: str, taxonomies: TaxonomyStore, signals: SignalStore, period: str) -> dict:
    """Measures the tracked themes on the week's texts and stores the document, replacing an earlier one."""
    return store_week(dsn, tracked_themes(load_records(dsn), taxonomies), signals, period)


def store_week(dsn: str, themes: list[TrackedTheme], signals: SignalStore, period: str) -> dict:
    start, end = week_bounds(period)
    if not themes:
        raise TrackingError("no tracked themes")
    items = signals.read_items(since=start, until=end)
    if not items:
        raise TrackingError(f"no texts in {period}")
    document = build_week(period, themes, items)
    JsonDocumentRepo(dsn, NAMESPACE).put(period, document)
    return document


def run_line(document: dict) -> str:
    matched = sum(t["mention_count"] > 0 for t in document["themes"])
    return f"tracked {document['period']}: {matched} of {len(document['themes'])} themes matched in {document['total_mentions']} texts"


def query_terms(settings: Settings) -> list[str]:
    """Extra radar search terms from the tracked definitions (spec theme-tracking, slice 2): per activity the first
    `theme_tracking_query_terms_per_activity` seed keywords, deduplicated ignoring case, themes in catalog list order,
    cut to `theme_tracking_max_query_terms`."""
    per_activity = settings.theme_tracking_query_terms_per_activity
    if per_activity <= 0 or not settings.postgres_dsn:
        return []
    records = load_records(settings.postgres_dsn)
    taxonomies = TaxonomyStore(settings.taxonomies_dir, dsn=settings.postgres_dsn)
    by_id = {t.candidate_id: t for t in tracked_themes(records, taxonomies)}
    terms: dict[str, str] = {}
    for cid in sorted(by_id, key=lambda c: sort_key(records[c])):
        for activity in by_id[cid].taxonomy.theme.activities:
            for keyword in activity.seed_keywords[:per_activity]:
                terms.setdefault(keyword.casefold(), keyword)
    return list(terms.values())[: settings.theme_tracking_max_query_terms]


def track_after_scan(settings: Settings, signal_store: SignalStore, period: str) -> None:
    """The live step after a full radar run: tracks the run's week and the one before; a week without texts is skipped."""
    if not settings.theme_tracking_enabled:
        return
    dsn = require_dsn(settings)
    taxonomies = TaxonomyStore(settings.taxonomies_dir, dsn=settings.postgres_dsn)
    themes = tracked_themes(load_records(dsn), taxonomies)
    for week in (period, period_before(period)):
        with suppress(TrackingError):
            store_week(dsn, themes, signal_store, week)


def load_documents(dsn: str) -> dict[str, dict]:
    """The stored weeks, oldest first."""
    return dict(JsonDocumentRepo(dsn, NAMESPACE).list_items())


def trend_of(series: list[tuple[int, float]], entropy: float) -> Trend:
    """The trend at the last period of `series` ((mention_count, share) per stored period, oldest first), computed like
    the radar's flag."""
    count, share = series[-1]
    baseline = [s for _, s in series[-1 - BASELINE_SCANS : -1]]
    mu = mean(baseline) if baseline else 0.0
    z = (share - mu) / max(pstdev(baseline), SD_FLOOR) if baseline else 0.0
    burst = max(0.0, z) * (1 + entropy) * math.log(1 + count)
    first_seen = next((i for i, (c, _) in enumerate(series) if c > 0), None)
    if all(c == 0 for c, _ in series[-HISTORY_SCANS:]):
        flag = "quiet"
    else:
        flag = flag_for(burst, z, is_new=first_seen == len(series) - 1)
    return Trend(flag, round(share, 4), round(mu, 4), round(burst, 4), count)


def theme_trends(records: dict[str, dict], documents: dict[str, dict]) -> list[ThemeTrend]:
    """The trend of every candidate tracked now, in API order: flag, then burst (highest first), then candidate id."""
    by_week = {week: {t["candidate_id"]: t for t in doc["themes"]} for week, doc in documents.items()}
    rows = []
    for cid in sorted(records):
        if not records[cid].get("tracked"):
            continue
        entries = [by_week[week].get(cid) for week in by_week]
        series = [(e["mention_count"], e["share"]) if e else (0, 0.0) for e in entries]
        latest = entries[-1]
        entropy = source_entropy(latest["source_counts"]) if latest else 0.0
        rows.append(ThemeTrend(cid, records[cid]["name"], trend_of(series, entropy), len(latest["companies"]) if latest else 0))
    return sorted(rows, key=lambda r: (FLAG_ORDER.index(r.trend.flag), -r.trend.burst, r.candidate_id))


def tracking_lines(records: dict[str, dict], documents: dict[str, dict]) -> list[str]:
    """One line per tracked theme, then the count of themes and weeks."""
    if not documents:
        raise TrackingError("no tracking")
    rows = theme_trends(records, documents)
    lines = [
        f"{r.trend.flag}  {r.trend.share * 100:.1f}%  {r.name}  ({r.trend.mention_count} texts, {r.company_count} companies)"
        for r in rows
    ]
    return [*lines, f"{len(rows)} themes over {len(documents)} weeks"]
