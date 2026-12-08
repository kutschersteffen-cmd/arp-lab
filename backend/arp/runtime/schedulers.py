"""Builders for the scheduled background jobs, shared by the worker process
(`arp worker run`, which starts them) and the API (which reads and changes
their schedules). Lives below the API so the worker never imports `arp.api`."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from arp.agents.calibration_agent import CalibrationAgentScheduler
from arp.agents.taxonomy_researcher import TaxonomyResearcherScheduler
from arp.config import get_settings
from arp.db.json_document_repo import JsonDocumentRepo
from arp.db.session import require_dsn
from arp.discovery.scheduler import DiscoveryScheduler
from arp.discovery.site_finder import WebSearchClient, build_web_search_client
from arp.emerging_themes.scheduler import EmergingThemesScheduler, LightScanScheduler
from arp.emerging_themes.signal_store import SignalStore
from arp.llm.factory import batch_settings, build_llm_client
from arp.orchestration.publishing_scheduler import PublishingScheduler
from arp.platform.llm.base import LLMClient
from arp.portfolio.monitoring.scheduler import PortfolioMonitoringScheduler
from arp.retrieval.registry_factory import get_registry
from arp.review.analytics import ReviewAnalyticsScheduler
from arp.storage.factories import get_portfolio_store, get_run_store, get_taxonomy_store
from arp.storage.topic_store import TopicStateStore


def _schedule_store() -> JsonDocumentRepo:
    return JsonDocumentRepo(require_dsn(get_settings()), "schedules")


def _llm_client() -> LLMClient:
    return build_llm_client(get_settings())


@lru_cache
def get_web_search_client() -> WebSearchClient:
    return build_web_search_client(get_settings().discovery_user_agent)


@lru_cache
def get_scheduler() -> DiscoveryScheduler:
    return DiscoveryScheduler(get_settings(), get_run_store(), config_store=_schedule_store())


@lru_cache
def get_topic_store() -> TopicStateStore:
    settings = get_settings()
    return TopicStateStore(settings.emerging_themes_state_dir / "topics", dsn=settings.postgres_dsn)


@lru_cache
def _signal_store_for(dsn: str) -> SignalStore:
    return SignalStore(dsn)


def get_signal_store() -> SignalStore:
    return _signal_store_for(require_dsn(get_settings()))


get_signal_store.cache_clear = _signal_store_for.cache_clear  # type: ignore[attr-defined]


@lru_cache
def _emerging_themes_scheduler_for(state_dir: Path, dsn: str | None, batch_enabled: bool) -> EmergingThemesScheduler:
    settings = batch_settings(
        get_settings().model_copy(update={"emerging_themes_state_dir": state_dir}),
        batch_enabled,
    )
    # The factory builds a fresh client per run: a batching client must never be shared across runs.
    return EmergingThemesScheduler(
        settings,
        get_run_store(),
        get_topic_store(),
        llm_factory=lambda: build_llm_client(settings),
        signal_store=_signal_store_for(dsn) if dsn else None,
        config_store=_schedule_store(),
    )


def get_emerging_themes_scheduler() -> EmergingThemesScheduler:
    settings = get_settings()
    return _emerging_themes_scheduler_for(
        settings.emerging_themes_state_dir,
        settings.postgres_dsn,
        "emerging_themes" in settings.batch_scheduled_run_types,
    )


get_emerging_themes_scheduler.cache_clear = _emerging_themes_scheduler_for.cache_clear  # type: ignore[attr-defined]


@lru_cache
def _light_scan_scheduler_for(state_dir: Path, enabled: bool, dsn: str) -> LightScanScheduler:
    settings = get_settings().model_copy(
        update={"emerging_themes_state_dir": state_dir, "emerging_themes_light_scan_enabled": enabled}
    )
    return LightScanScheduler(settings, _signal_store_for(dsn), config_store=_schedule_store())


def get_light_scan_scheduler() -> LightScanScheduler:
    settings = get_settings()
    return _light_scan_scheduler_for(
        settings.emerging_themes_state_dir,
        settings.emerging_themes_light_scan_enabled,
        require_dsn(settings),
    )


get_light_scan_scheduler.cache_clear = _light_scan_scheduler_for.cache_clear  # type: ignore[attr-defined]


@lru_cache
def get_taxonomy_researcher_scheduler() -> TaxonomyResearcherScheduler:
    return TaxonomyResearcherScheduler(
        get_settings(), get_run_store(), get_taxonomy_store(), _llm_client, get_web_search_client(),
        config_store=_schedule_store(),
    )


@lru_cache
def get_calibration_scheduler() -> CalibrationAgentScheduler:
    return CalibrationAgentScheduler(get_settings(), get_run_store(), get_registry(), config_store=_schedule_store())


@lru_cache
def get_portfolio_monitoring_scheduler() -> PortfolioMonitoringScheduler:
    return PortfolioMonitoringScheduler(get_settings(), get_portfolio_store(), config_store=_schedule_store())


@lru_cache
def get_publishing_scheduler() -> PublishingScheduler:
    return PublishingScheduler(get_settings(), get_portfolio_store(), get_run_store(), config_store=_schedule_store())


@lru_cache
def get_review_analytics_scheduler() -> ReviewAnalyticsScheduler:
    return ReviewAnalyticsScheduler(get_settings(), get_run_store(), config_store=_schedule_store())
