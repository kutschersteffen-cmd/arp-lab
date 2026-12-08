"""Public facade for the Transition Intel bounded context."""

from __future__ import annotations

import arp.domains.transition.ratings as ratings
from arp.domains.transition.analysis import company_detail, plan_analysis
from arp.domains.transition.assessments import (
    export_csv,
    get_assessment,
    list_assessments,
    propose_override,
    ratify_override,
    run_assessment,
)
from arp.domains.transition.audit import evidence_audit
from arp.domains.transition.audit import lever_rows as lever_audit
from arp.domains.transition.handoffs import (
    compose_schema,
    get_handoff,
    handoff_grades,
    handoff_programme,
    live_grades,
    publish_preset,
    published_presets,
    ratified_grades,
)
from arp.domains.transition.inputs import CompanyInputs, save_inputs
from arp.domains.transition.overlays import (
    barrier_matrix,
    cell_history,
    indicators,
    pathways,
    propose_cell,
    propose_criterion,
    propose_indicator,
    propose_pathway,
    ratify_cell,
    ratify_criterion,
    ratify_indicator,
    ratify_pathway,
)
from arp.domains.transition.projects import Theme, create_project, get_project, list_projects
from arp.domains.transition.research import (
    TransitionResearchDraft,
    approve_source,
    create_session,
    document,
    draft_for_session,
    extract,
    latest_session,
    search,
    upload,
)
from arp.domains.transition.research_golden import load_cases as load_draft_golden_cases
from arp.domains.transition.research_golden import score as score_draft_golden
from arp.domains.transition.scorecard.definition import ScorecardDefinition
from arp.domains.transition.scorecard.engine import evaluate_scorecard
from arp.domains.transition.scorecards import (
    create_scorecard,
    get_scorecard,
    list_scorecards,
    new_version,
    preview,
    ratify_version,
    update_version,
)
from arp.domains.transition.semantic import RunTransitionSource
from arp.domains.transition.store import WorkbenchError
from arp.transition_barrier import RUN_TYPE as BARRIER_RUN_TYPE
from arp.transition_barrier.dataset import check_rule_book
from arp.transition_barrier.dataset import filter_scores as barrier_scores
from arp.transition_barrier.dataset import sectors as barrier_sectors
from arp.transition_barrier.ratings import Ratings, current_cell
from arp.transition_barrier.register_mirror import RULEBOOK_SCHEMA_ID, build_rulebook_schema, mirror_from_data_dir
from arp.transition_data.benchmarks import check_benchmarks, load_benchmarks, sector_for_isic

DOMAIN_NAME = "transition"

__all__ = [
    "BARRIER_RUN_TYPE",
    "CompanyInputs",
    "DOMAIN_NAME",
    "RULEBOOK_SCHEMA_ID",
    "Ratings",
    "RunTransitionSource",
    "ScorecardDefinition",
    "Theme",
    "TransitionResearchDraft",
    "WorkbenchError",
    "approve_source",
    "barrier_matrix",
    "barrier_scores",
    "barrier_sectors",
    "build_rulebook_schema",
    "cell_history",
    "check_benchmarks",
    "check_rule_book",
    "compose_schema",
    "company_detail",
    "create_project",
    "create_scorecard",
    "create_session",
    "latest_session",
    "current_cell",
    "document",
    "draft_for_session",
    "evaluate_scorecard",
    "evidence_audit",
    "export_csv",
    "extract",
    "get_assessment",
    "get_handoff",
    "get_project",
    "get_scorecard",
    "handoff_grades",
    "handoff_programme",
    "indicators",
    "list_assessments",
    "lever_audit",
    "list_projects",
    "list_scorecards",
    "live_grades",
    "load_benchmarks",
    "load_draft_golden_cases",
    "mirror_from_data_dir",
    "new_version",
    "pathways",
    "plan_analysis",
    "preview",
    "propose_cell",
    "propose_criterion",
    "propose_indicator",
    "propose_override",
    "propose_pathway",
    "publish_preset",
    "published_presets",
    "ratings",
    "ratified_grades",
    "ratify_cell",
    "ratify_criterion",
    "ratify_indicator",
    "ratify_override",
    "ratify_pathway",
    "ratify_version",
    "run_assessment",
    "save_inputs",
    "score_draft_golden",
    "search",
    "sector_for_isic",
    "update_version",
    "upload",
]
