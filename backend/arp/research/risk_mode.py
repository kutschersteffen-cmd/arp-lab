"""Risk mode for theme runs (theme-risk-mode slice 2): a risk theme built from a topic and search terms, and the
per-company `RiskAssessment` of a risk run (`assess_risk`, in `risk_assessment` so the pipeline can call it)."""

from __future__ import annotations

from arp.config import Settings
from arp.job_runtime.job_manager import JobManager
from arp.research.pipeline import create_theme_run
from arp.research.risk_assessment import assess_risk
from arp.schemas.common import CompanyRef
from arp.schemas.thematic import ActivityDefinition, ThemeDefinition
from arp.storage.run_store import RunStore

__all__ = ["assess_risk", "build_risk_theme", "create_risk_theme_run"]

_CHANNELS = [
    ("risk_operations", "Operations",
     "The company's own sites or processes depend on resources or conditions that {t} affects, so {t} could disrupt "
     "them, raise their cost or restrict them.",
     "Generic lists of climate or natural hazards that do not tie {t} to the company's own sites; risks only to "
     "customers or the wider economy."),
    ("risk_supply_chain", "Supply chain",
     "Key suppliers, inputs or raw materials the company relies on are exposed to {t}.",
     "Suppliers named without any link to {t}; the company's own sites (see Operations)."),
    ("risk_regulation", "Regulation",
     "Rules, permits, licences, quotas or prices tied to {t} restrict the company's activities or raise their cost.",
     "General compliance statements that do not name rules tied to {t}."),
]


def _clean_terms(terms: list[str]) -> list[str]:
    out: list[str] = []
    for term in (t.strip() for t in terms):
        if term and term.lower() not in {o.lower() for o in out}:
            out.append(term)
    return out


def build_risk_theme(topic: str, search_terms: list[str], exposure_terms: list[str] | None = None) -> ThemeDefinition:
    topic = topic.strip()
    if not topic:
        raise ValueError("Provide a topic.")
    terms = _clean_terms(search_terms)
    if not terms:
        raise ValueError("Provide at least one search term.")
    keywords = _clean_terms(terms + _clean_terms(exposure_terms or []))
    return ThemeDefinition(
        kind="risk", name=topic, description=f"Companies exposed to {topic}.", risk_terms=terms,
        activities=[
            ActivityDefinition(activity_id=aid, name=name, in_scope_description=ins.format(t=topic),
                               out_of_scope_description=outs.format(t=topic), seed_keywords=list(keywords))
            for aid, name, ins, outs in _CHANNELS
        ],
    )


def create_risk_theme_run(topic: str, search_terms: list[str], companies: list[CompanyRef],
                          settings: Settings, run_store: RunStore) -> str:
    theme = build_risk_theme(topic, search_terms)
    run_id = create_theme_run(theme, companies, settings, run_store)
    JobManager(run_store)._update(
        run_id, lambda m: m.params.update({"mode": "risk", "topic": theme.name, "search_terms": theme.risk_terms}))
    return run_id
