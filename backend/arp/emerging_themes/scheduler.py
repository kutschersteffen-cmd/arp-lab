from __future__ import annotations

import logging
from collections.abc import Callable

import httpx

from arp.config import Settings
from arp.emerging_themes.ingestion.base import MentionSource
from arp.emerging_themes.ingestion.edgar_fts import _DEFAULT_QUERY_TERMS as EDGAR_DEFAULT_TERMS
from arp.emerging_themes.ingestion.edgar_fts import EdgarFullTextSearchSource
from arp.emerging_themes.ingestion.gdelt import _DEFAULT_QUERY_TERMS as GDELT_DEFAULT_TERMS
from arp.emerging_themes.ingestion.gdelt import GdeltSource
from arp.emerging_themes.ingestion.regulatory_rss import RegulatoryRssSource
from arp.emerging_themes.pipeline import run_emerging_themes, run_light_scan
from arp.emerging_themes.signal_store import SignalStore
from arp.ingestion.edgar import EdgarDocumentSource
from arp.ingestion.xbrl import XbrlFactSource
from arp.platform.hooks import get_query_terms_provider
from arp.platform.interval_scheduler import ConfigStore, IntervalScheduler
from arp.platform.llm.base import LLMClient
from arp.retrieval.content_store_factory import content_store_for
from arp.schemas.emerging_themes import EmergingThemesScheduleConfig, LightScanScheduleConfig
from arp.storage.run_store import RunStore
from arp.storage.topic_store import TopicStateStore
from arp.universe import load_company_universe

logger = logging.getLogger(__name__)


def _tracked_terms(settings: Settings) -> list[str]:
    """Extra search terms from the tracked themes' definitions (spec theme-tracking); none on any error."""
    provider = get_query_terms_provider()
    if provider is None:
        return []
    try:
        return provider(settings)
    except Exception:  # noqa: BLE001 - the radar searches its default terms rather than fail
        logger.exception("Theme tracking query terms failed")
        return []


def default_sources(
    settings: Settings, *, transport: httpx.AsyncBaseTransport | None = None
) -> list[MentionSource]:
    """Phase 1's three no-API-key sources -- see docs for why UK NSM/EU
    ESAP connectors aren't included here yet (Phase 2). The EDGAR and GDELT sources also search the tracked themes' terms."""
    extra = _tracked_terms(settings)
    return [
        EdgarFullTextSearchSource(
            settings.edgar_user_agent, query_terms=[*EDGAR_DEFAULT_TERMS, *extra] if extra else None, transport=transport
        ),
        GdeltSource(
            max_records=settings.emerging_themes_gdelt_max_records,
            query_terms=[*GDELT_DEFAULT_TERMS, *extra] if extra else None,
            transport=transport,
        ),
        RegulatoryRssSource(settings.edgar_user_agent, transport=transport),
    ]


class EmergingThemesScheduler(IntervalScheduler):
    """Scheduled emerging-themes run; config in
    the `schedules` store. Manual trigger and
    scheduled firing share the same `run_emerging_themes` entry point.
    """

    config_cls = EmergingThemesScheduleConfig
    job_id = "emerging-themes-schedule"

    def __init__(
        self,
        settings: Settings,
        run_store: RunStore,
        topic_store: TopicStateStore,
        llm_factory: Callable[[], LLMClient],
        signal_store: SignalStore | None = None,
        *,
        config_store: ConfigStore,
    ) -> None:
        super().__init__(settings.emerging_themes_state_dir, config_store, settings.schedule_poll_seconds)
        self.settings = settings
        self.run_store = run_store
        self.topic_store = topic_store
        self._llm_factory = llm_factory  # zero-arg callable -- deferred so a missing API key only errors when a run actually fires
        self.signal_store = signal_store

    def _default_config(self) -> EmergingThemesScheduleConfig:
        s = self.settings
        return EmergingThemesScheduleConfig(
            enabled=s.emerging_themes_schedule_enabled,
            interval_hours=s.emerging_themes_schedule_interval_hours,
            universe_path=str(s.emerging_themes_schedule_universe_path) if s.emerging_themes_schedule_universe_path else None,
        )

    def _ready(self, config: EmergingThemesScheduleConfig) -> bool:
        return config.enabled and bool(config.universe_path)

    def _xbrl_source(self) -> XbrlFactSource:
        """Roadmap P3.2's structured-financials cross-check, gated by
        settings.xbrl_facts_enabled in `_run` below. Built the same way
        `api/deps.py::get_xbrl_source`/`cli.py::_xbrl_source` do -- this
        scheduler has no access to either, so it constructs its own
        EdgarDocumentSource/XbrlFactSource instance rather than sharing one."""
        edgar = EdgarDocumentSource(
            self.settings.edgar_user_agent,
            self.settings.cache_dir,
            content_store=content_store_for(self.settings),
            submissions_ttl_hours=self.settings.edgar_submissions_ttl_hours,
        )
        return XbrlFactSource(edgar, self.settings.cache_dir, ttl_hours=self.settings.xbrl_facts_ttl_hours)

    async def _run(self, config: EmergingThemesScheduleConfig) -> None:
        config.last_run_id = await run_emerging_themes(
            load_company_universe(config.universe_path),
            llm=self._llm_factory(),
            sources=default_sources(self.settings),
            settings=self.settings,
            run_store=self.run_store,
            topic_store=self.topic_store,
            triggered_by="schedule",
            xbrl_source=self._xbrl_source() if self.settings.xbrl_facts_enabled else None,
            signal_store=self.signal_store,
        )


class LightScanScheduler(IntervalScheduler):
    """Scheduled daily light scan; config in the `schedules` store."""

    config_cls = LightScanScheduleConfig
    job_id = "emerging-themes-light-scan"

    def __init__(self, settings: Settings, signal_store: SignalStore, *, config_store: ConfigStore) -> None:
        super().__init__(settings.emerging_themes_state_dir / "light_scan", config_store, settings.schedule_poll_seconds)
        self.settings = settings
        self.signal_store = signal_store

    def _default_config(self) -> LightScanScheduleConfig:
        return LightScanScheduleConfig(enabled=self.settings.emerging_themes_light_scan_enabled)

    async def _run(self, config: LightScanScheduleConfig) -> None:
        scan = await run_light_scan(default_sources(self.settings), self.signal_store, self.settings)
        config.last_scan_id = scan.scan_id

