"""Prep-only patches for building the demo data package in a 4-core cloud session. Import before ARP starts work.

1. Model calls go through the `claude` CLI (claude_cli_llm.py).
2. Docling reads tables with TableFormer's FAST mode instead of ACCURATE: about twice as fast on CPU, same
   layout model and text. The bank workspace keeps the product default.
3. Theme Radar scans "as of" a past date, GDELT pacing and retry delays (see below).
"""
from __future__ import annotations

import asyncio
import os
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

import claude_cli_llm  # noqa: F401 -- patches arp.llm.factory on import

import arp.emerging_themes.ingestion.base as _ingestion_base
import arp.emerging_themes.ingestion.edgar_fts as _edgar
import arp.emerging_themes.ingestion.gdelt as _gdelt
import arp.emerging_themes.ingestion.regulatory_rss as _rss
import arp.emerging_themes.pipeline as _pipeline
import arp.emerging_themes.signal_store as _signals
import arp.emerging_themes.synthesis as _synthesis
import arp.ingestion.local_files as _lf

_original = _lf._docling_converter


def _fast_converter(ocr: bool = True):
    from docling.datamodel.pipeline_options import TableFormerMode

    converter = _original(ocr)
    for option in converter.format_to_options.values():
        opts = getattr(option, "pipeline_options", None)
        if opts is not None and hasattr(opts, "table_structure_options"):
            opts.table_structure_options.mode = TableFormerMode.FAST
    return converter


_lf._docling_converter = _fast_converter


# 3. Theme Radar scans "as of" a past date (prep only; build_demo_db.py --only radar). While the file
#    $ARP_DEMO_STATE/radar_as_of holds an ISO time, the scan's clock reads that time: its ISO-week period, its
#    lookback window, the end of the GDELT and EDGAR queries and the first-seen time of undated items. The
#    regulator feeds hold only recent items, so items published after that time, and items with no date, are
#    dropped. The signal store reads nothing first seen after that time, so a rerun of an earlier week does not
#    see the later weeks. The sources still return what was really published in that window; nothing is made up.
class _AsOfDatetime(datetime):
    @classmethod
    def now(cls, tz=None):
        marker = Path(os.environ.get("ARP_DEMO_STATE", "")) / "radar_as_of"
        if marker.is_file():
            return cls.fromisoformat(marker.read_text().strip()).astimezone(tz or UTC)
        return super().now(tz)


for _module in (_pipeline, _gdelt, _edgar, _signals, _synthesis):
    _module.datetime = _AsOfDatetime
_pipeline.now_iso = lambda: _AsOfDatetime.now(UTC).isoformat()  # the scan's started_at, beside its finished_at

_read_items = _signals.SignalStore.read_items


def _read_items_until_as_of(self, *, since, until=None, source_types=None):
    # +1 s: undated items are first seen exactly at the clock, and `until` is exclusive
    return _read_items(self, since=since, until=until or _AsOfDatetime.now(UTC) + timedelta(seconds=1), source_types=source_types)


_signals.SignalStore.read_items = _read_items_until_as_of

_rss_fetch = _rss.RegulatoryRssSource.fetch


async def _rss_fetch_until_as_of(self, since):
    now = _AsOfDatetime.now(UTC)
    return [m for m in await _rss_fetch(self, since) if m.published_at and datetime.fromisoformat(m.published_at) <= now]


_rss.RegulatoryRssSource.fetch = _rss_fetch_until_as_of

# GDELT answers more than one request per 5 s with 429, and the source's own retries are shorter than that.
_gdelt_get = _gdelt.get_with_retries
_gdelt_last = [0.0]


async def _gdelt_get_paced(client, url, *, params=None):
    wait = _gdelt_last[0] + 6.0 - time.monotonic()
    if wait > 0:
        await asyncio.sleep(wait)
    try:
        return await _gdelt_get(client, url, params=params)
    finally:
        _gdelt_last[0] = time.monotonic()


_gdelt.get_with_retries = _gdelt_get_paced

_ingestion_base.RETRY_DELAYS_SECONDS = (8.0, 15.0, 30.0)
