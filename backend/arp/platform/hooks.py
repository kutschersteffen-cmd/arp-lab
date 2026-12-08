"""Decoupled runtime hooks between discovery event refresh and the extraction pipeline."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

CreateExtractionFn = Callable[..., str]
ExecuteExtractionFn = Callable[..., Awaitable[str]]

_extraction_runner: tuple[CreateExtractionFn, ExecuteExtractionFn] | None = None


def register_extraction_runner(create_fn: CreateExtractionFn, execute_fn: ExecuteExtractionFn) -> None:
    """Register the extraction run creator and executor for event-driven refresh."""
    global _extraction_runner
    _extraction_runner = (create_fn, execute_fn)


def get_extraction_runner() -> tuple[CreateExtractionFn, ExecuteExtractionFn]:
    """Return the registered `(create_extraction_run, execute_extraction_run)` pair."""
    if _extraction_runner is None:
        raise RuntimeError("Extraction runner not registered; call arp.runtime.container.wire() at startup.")
    return _extraction_runner


TransitionGradeProvider = Callable[[], dict[str, str]]
PresetProvider = Callable[[], list]

_transition_grade_provider: TransitionGradeProvider | None = None
_preset_provider: PresetProvider | None = None


def register_transition_grade_provider(fn: TransitionGradeProvider) -> None:
    """Register `fn() -> {issuer_id: grade}`: live ratified transition grades for the stewardship worklist."""
    global _transition_grade_provider
    _transition_grade_provider = fn


def get_transition_grade_provider() -> TransitionGradeProvider | None:
    """The registered grade provider, or None before `wire()` (no live grades then)."""
    return _transition_grade_provider


def register_preset_provider(fn: PresetProvider) -> None:
    """Register `fn() -> list[DataPointSchema]`: published presets listed after the bundled ones."""
    global _preset_provider
    _preset_provider = fn


def get_preset_provider() -> PresetProvider | None:
    """The registered preset provider, or None before `wire()` (bundled presets only then)."""
    return _preset_provider


ThemeTracker = Callable[..., None]

_theme_tracker: ThemeTracker | None = None


def register_theme_tracker(fn: ThemeTracker) -> None:
    """Register `fn(settings, signal_store, period)`: tracks the catalog's tracked themes after a full radar run."""
    global _theme_tracker
    _theme_tracker = fn


def get_theme_tracker() -> ThemeTracker | None:
    """The registered tracker, or None before `wire()` (no tracking then)."""
    return _theme_tracker


AnalystDeckBuilder = Callable[..., Awaitable[Any]]

_analyst_deck_builder: AnalystDeckBuilder | None = None


def register_analyst_deck_builder(fn: AnalystDeckBuilder) -> None:
    """Register `async fn(package) -> package`: makes the Present report of an analyst run (sets `report_id`; `open_points` are the run's)."""
    global _analyst_deck_builder
    _analyst_deck_builder = fn


def get_analyst_deck_builder() -> AnalystDeckBuilder:
    """The registered deck builder; raises before `wire()`."""
    if _analyst_deck_builder is None:
        raise RuntimeError("Analyst deck builder not registered; call arp.runtime.container.wire() at startup.")
    return _analyst_deck_builder


QueryTermsProvider = Callable[..., list[str]]

_query_terms_provider: QueryTermsProvider | None = None


def register_query_terms_provider(fn: QueryTermsProvider) -> None:
    """Register `fn(settings) -> list[str]`: extra search terms the radar's EDGAR and GDELT sources add to their defaults."""
    global _query_terms_provider
    _query_terms_provider = fn


def get_query_terms_provider() -> QueryTermsProvider | None:
    """The registered provider, or None before `wire()` (default terms only then)."""
    return _query_terms_provider
