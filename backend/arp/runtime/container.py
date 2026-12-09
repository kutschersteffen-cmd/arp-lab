"""Explicit composition root wiring the 5 bounded contexts and runtime hooks at process startup."""

from __future__ import annotations

from types import ModuleType
from typing import get_args

from arp.agent.presentation.analyst_deck import build_analyst_deck
from arp.agent.skills import load_skills, set_skills
from arp.analyst.check import check as check_claims
from arp.analyst.ports import register_ports
from arp.analyst.rating import rate
from arp.db.trace_store import PostgresTraceRecorder
from arp.domains import DOMAINS
from arp.platform.agent.agents import register_agents
from arp.platform.agent.catalog import Lane
from arp.platform.agent.catalog import register as register_capabilities
from arp.platform.hooks import (
    register_extraction_runner,
    register_preset_provider,
    register_query_terms_provider,
    register_theme_tracker,
    register_transition_grade_provider,
)
from arp.platform.semantic.registry import register_semantic_adapters
from arp.platform.trace import register_trace_recorder
from arp.runtime.platform_agents import PLATFORM_AGENTS
from arp.runtime.platform_capabilities import PLATFORM_CAPABILITIES

_capabilities_registered = False


def domain_facades() -> dict[str, ModuleType]:
    """Return the 5 vertical-slice bounded-context public facades keyed by domain name."""
    from arp.domains.argus import public as argus
    from arp.domains.data_hub import public as data_hub
    from arp.domains.rd_lab import public as rd_lab
    from arp.domains.stewardiq import public as stewardiq
    from arp.domains.transition import public as transition

    facades: dict[str, ModuleType] = {
        "stewardiq": stewardiq,
        "argus": argus,
        "transition": transition,
        "rd_lab": rd_lab,
        "data_hub": data_hub,
    }
    if tuple(facades.keys()) != DOMAINS:
        raise RuntimeError(f"domain_facades keys {tuple(facades.keys())} do not match DOMAINS {DOMAINS}")
    return facades


def _check_agent_capabilities() -> None:
    """Raise before anything is registered if an agent names a capability or selector that does not exist."""
    known = {cap.id for cap in PLATFORM_CAPABILITIES} | {"reads", *(f"lane:{lane}" for lane in get_args(Lane))}
    for agent in PLATFORM_AGENTS:
        for cap in agent.capabilities:
            if cap not in known:
                raise ValueError(f"agent {agent.id}: unknown capability {cap}")


def wire() -> None:
    """Register cross-domain runtime hooks via domain public facades (idempotent)."""
    global _capabilities_registered
    from arp.domains.argus import public as argus
    from arp.domains.data_hub import public as data_hub
    from arp.domains.rd_lab import public as rd_lab
    from arp.domains.stewardiq import public as stewardiq
    from arp.domains.transition import public as transition

    register_extraction_runner(argus.create_extraction_run, argus.execute_extraction_run)
    register_trace_recorder(PostgresTraceRecorder())
    register_transition_grade_provider(transition.live_grades)
    register_preset_provider(transition.published_presets)
    register_theme_tracker(rd_lab.track_after_scan)
    register_query_terms_provider(rd_lab.tracked_query_terms)
    register_semantic_adapters(
        MetricSource=data_hub.PostgresMetricSource(), EntityResolver=data_hub.PostgresEntityResolver(),
        FactSource=data_hub.PostgresFactSource(), HoldingsSource=data_hub.PortfolioHoldingsSource(),
        OperationsSource=data_hub.DataHubOperationsSource(), TransitionSource=transition.RunTransitionSource(),
        StewardshipSource=stewardiq.PostgresStewardshipSource(),
        ThemeSource=rd_lab.RdLabThemeSource(), RelationSource=rd_lab.RdLabRelationSource(),
    )
    register_ports(rate=rate, check=check_claims, deck=build_analyst_deck)
    if not _capabilities_registered:
        _check_agent_capabilities()
        register_capabilities(*PLATFORM_CAPABILITIES)
        register_agents(*PLATFORM_AGENTS)
        set_skills(load_skills())
        _capabilities_registered = True
