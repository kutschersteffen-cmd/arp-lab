"""StewardIQ slice 1: 12 stw_* tables, VOICE columns on 8 existing tables, CHECKs, 3 triggers, 6 programmes, 3 views.

Spec: docs/superpowers/specs/2026-11-28-stewardiq-voice-schema-design.md. Not idempotent (plain CREATE). Imports
nothing from `arp` (D1: none of this is declared on the shared ORM `Base`). No inspector calls, so `--sql` works.

Revision ID: 0004_stewardiq_voice
Revises: 0005_transition_workbench
Create Date: 2026-11-28
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import ARRAY, JSONB

revision: str = "0004_stewardiq_voice"
down_revision: str | Sequence[str] | None = "0005_transition_workbench"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# D8: PostgreSQL E'...' treats \v as a literal 'v', so the vertical tab is \x0b;   is the no-break space.
_WS_CHARS = r"E' \t\n\r\f\x0b '"


def _bt(col: str) -> str:
    return f"btrim({col}, {_WS_CHARS})"


def _not_model(col: str) -> str:
    return f"lower({_bt(col)}) <> 'model'"


def _nonblank(col: str) -> str:
    return f"length({_bt(col)}) > 0"


def _differs(a: str, b: str) -> str:
    return f"lower({_bt(a)}) <> lower({_bt(b)})"


def _sql(stmt: str) -> None:
    op.execute(sa.text(stmt))


# ---- column helpers -------------------------------------------------------------------------------------------------

def _t(name: str, *args, nullable: bool = True, default: str | None = None, **kw) -> sa.Column:
    return sa.Column(name, sa.Text(), *args, nullable=nullable,
                     server_default=sa.text(default) if default is not None else None, **kw)


def _jsonb(name: str, default: str = "'{}'::jsonb") -> sa.Column:
    return sa.Column(name, JSONB(), nullable=False, server_default=sa.text(default))


def _arr(name: str) -> sa.Column:
    return sa.Column(name, ARRAY(sa.Text()), nullable=False, server_default=sa.text("'{}'::text[]"))


def _bool(name: str, default: str) -> sa.Column:
    return sa.Column(name, sa.Boolean(), nullable=False, server_default=sa.text(default))


def _now(name: str) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()"))


def _ts(name: str) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=True)


def _uuid_fk(table: str, *, nullable: bool = True, name: str = "company_uuid") -> sa.Column:
    return sa.Column(name, sa.Uuid(), sa.ForeignKey("companies.id", name=f"fk_{table}_{name}"), nullable=nullable)


def _fk(name: str, target: str, fk_name: str, *, nullable: bool = True, ondelete: str | None = None,
        primary_key: bool = False) -> sa.Column:
    return sa.Column(name, sa.Text(), sa.ForeignKey(target, name=fk_name, ondelete=ondelete),
                     nullable=nullable, primary_key=primary_key)


def _ck(expr: str, name: str) -> sa.CheckConstraint:
    return sa.CheckConstraint(expr, name=name)


def _src_unique(table: str) -> sa.UniqueConstraint:
    return sa.UniqueConstraint("source", "external_id", name=f"uq_{table}_source_external_id")


PILLARS = "('Environmental', 'Social', 'Governance', 'Cross-Cutting / Strategy')"
AMBITIONS = "('Transparency', 'Operational', 'Strategic')"
ROLES = "('N/A (Individual)', 'Lead Engager', 'Co-Lead', 'Active Participant', 'Passive Signatory')"
OBJECTIVE_STATUSES = (
    "'Not Started', 'Initiated', 'In Progress', 'On Track', 'Off Track', 'At Risk', "
    "'Milestone Reached', 'Milestone Achieved', "
    "'Achieved', 'Stalled', 'Closed - Achieved', 'Closed - Partially Achieved', 'Closed - Unachieved', 'Open'"
)
NEW_TABLES = (  # creation order; downgrade drops in reverse (children first)
    "stw_programmes",
    "stw_objective_library",
    "stw_programme_expectations",
    "stw_programme_assessments",
    "stw_sector_material_risks",
    "stw_evidence_assessments",
    "stw_validation_events",
    "stw_objective_vote_links",
    "stw_selection_reviews",
    "stw_programme_lifecycle_events",
    "stw_client_exceptions",
    "stw_report_runs",
)


def _create_new_tables() -> None:  # one create_table per table, in spec order
    op.create_table(
        "stw_programmes",
        _t("programme_id", primary_key=True, nullable=False),
        _t("label", nullable=False),
        _t("description"),
        _t("fir_theme"),
        _bool("built_in", "false"),
        _bool("active", "true"),
        _t("created_by"),
        _now("created_at"),
        _jsonb("extension_metadata"),
        _ck(f"created_by IS NULL OR {_nonblank('created_by')}", "ck_stw_programmes_nonblank_actor"),
    )
    op.create_table(
        "stw_objective_library",
        _t("library_code", primary_key=True, nullable=False),
        _t("esg_pillar", nullable=False),
        _t("esg_theme", nullable=False),
        _t("default_ambition", nullable=False),
        _t("default_expectation", nullable=False),
        _arr("linked_field_ids"),
        _bool("active", "true"),
        _jsonb("extension_metadata"),
        _ck(f"esg_pillar IN {PILLARS}", "ck_stw_obj_lib_esg_pillar"),
        _ck(f"default_ambition IN {AMBITIONS}", "ck_stw_obj_lib_ambition"),
    )
    op.create_table(
        "stw_programme_expectations",
        _t("expectation_id", primary_key=True, nullable=False),
        _fk("programme_id", "stw_programmes.programme_id", "fk_stw_programme_expectations_programme_id",
            nullable=False),
        _fk("library_code", "stw_objective_library.library_code", "fk_stw_programme_expectations_library_code"),
        _t("title", nullable=False),
        _t("expectation_rule", nullable=False),
        _t("ambition_level", nullable=False, default="'Operational'"),
        _t("extraction_schema_id"),
        sa.Column("extraction_schema_version", sa.Integer(), nullable=True),
        _fk("linked_field_id", "fields.field_id", "fk_stw_programme_expectations_linked_field_id"),
        sa.Column("display_order", sa.SmallInteger(), nullable=False, server_default=sa.text("1")),
        _bool("active", "true"),
        _jsonb("extension_metadata"),
        _ck(f"ambition_level IN {AMBITIONS}", "ck_stw_prog_exp_ambition"),
    )
    op.create_index("ix_stw_programme_expectations_programme_id", "stw_programme_expectations", ["programme_id"])
    op.create_index("ix_stw_programme_expectations_field_id", "stw_programme_expectations", ["linked_field_id"])

    op.create_table(
        "stw_programme_assessments",
        _t("assessment_id", primary_key=True, nullable=False),
        _uuid_fk("stw_programme_assessments", nullable=False),
        _fk("expectation_id", "stw_programme_expectations.expectation_id",
            "fk_stw_programme_assessments_expectation_id", nullable=False),
        _t("status", nullable=False),
        _t("source_kind", nullable=False, default="'EXTRACTION'"),
        _t("observed_value"),
        _t("assessment_summary"),
        _fk("extraction_run_id", "runs.run_id", "fk_stw_programme_assessments_run_id"),
        _fk("source_document_id", "documents.doc_id", "fk_stw_programme_assessments_doc_id"),
        _arr("citation_ids"),
        _now("assessed_at"),
        _t("assessed_by", nullable=False),
        _jsonb("extension_metadata"),
        _ck("status IN ('Met', 'Partial', 'Gap', 'Broken', 'No Data')", "ck_stw_prog_assess_status"),
        _ck("source_kind IN ('EXTRACTION', 'XBRL', 'PROVIDER', 'MANUAL')", "ck_stw_prog_assess_source_kind"),
        _ck(_not_model("assessed_by"), "ck_stw_prog_assess_no_model"),
        _ck(_nonblank("assessed_by"), "ck_stw_prog_assess_nonblank_actor"),
    )
    op.create_index("ix_stw_programme_assessments_company_exp", "stw_programme_assessments",
                    ["company_uuid", "expectation_id", "assessed_at"])
    op.create_index("ix_stw_programme_assessments_expectation_id", "stw_programme_assessments", ["expectation_id"])

    op.create_table(
        "stw_sector_material_risks",
        _t("sector_risk_id", primary_key=True, nullable=False),
        _t("sector_code", nullable=False),
        _t("risk_pillar", nullable=False),
        _t("risk_title", nullable=False),
        _t("materiality_level", nullable=False),
        _t("rationale", nullable=False),
        _t("linked_barrier_sector"),
        _t("policy_version", nullable=False, default="'v1'"),
        _jsonb("extension_metadata"),
        _ck("risk_pillar IN ('Transition', 'Physical / Nature', 'Supply Chain', 'Governance', 'AI / Cyber', "
            "'Norms / Social')", "ck_stw_sector_risk_pillar"),
        _ck("materiality_level IN ('Critical', 'High', 'Medium')", "ck_stw_sector_risk_materiality"),
    )
    op.create_index("ix_stw_sector_material_risks_sector", "stw_sector_material_risks", ["sector_code", "risk_pillar"])

    op.create_table(
        "stw_evidence_assessments",
        _t("assessment_id", primary_key=True, nullable=False),
        _fk("objective_id", "stw_objectives.objective_id", "fk_stw_evidence_assessments_objective_id",
            nullable=False, ondelete="CASCADE"),
        _fk("engagement_id", "stw_engagements.engagement_id", "fk_stw_evidence_assessments_engagement_id",
            nullable=False, ondelete="CASCADE"),
        sa.Column("assessment_date", sa.Date(), nullable=False),
        _t("assessed_by", nullable=False),
        _t("investor_described_outputs", nullable=False),
        _t("company_acknowledgment"),
        _t("verifiable_outcomes", nullable=False),
        _t("external_confounders", nullable=False, default="''"),
        _t("supporting_artifact_ref", nullable=False),
        _fk("grounded_document_id", "documents.doc_id", "fk_stw_evidence_assessments_doc_id"),
        sa.Column("influence_level", sa.SmallInteger(), nullable=False),
        _t("influence_rationale", nullable=False),
        sa.Column("validation_required", sa.Boolean(), sa.Computed("influence_level >= 3", persisted=True),
                  nullable=False),
        _t("validation_status", nullable=False, default="'Pending Review'"),
        _t("validator_name"),
        _ts("validation_date"),
        _t("validator_comment"),
        _jsonb("extension_metadata"),
        _now("created_at"),
        _ck("influence_level BETWEEN 1 AND 5", "ck_stw_evidence_influence_level"),
        _ck("validation_status IN ('Not Required', 'Pending Review', 'Approved', 'Revision Requested')",
            "ck_stw_evidence_validation_status"),
        _ck("influence_level < 3 OR validation_status <> 'Not Required'", "ck_stw_evidence_l3_validation_req"),
        _ck(f"influence_level < 3 OR {_nonblank('external_confounders')}", "ck_stw_evidence_l3_confounders"),
        _ck("influence_level < 3 OR validation_status <> 'Approved' "
            f"OR (validator_name IS NOT NULL AND {_nonblank('validator_name')})",
            "ck_stw_evidence_l3_approved_validator"),
        _ck(f"validator_name IS NULL OR ({_nonblank('validator_name')} "
            f"AND {_differs('validator_name', 'assessed_by')})", "ck_stw_evidence_four_eyes"),
        _ck(f"{_not_model('assessed_by')} AND (validator_name IS NULL OR {_not_model('validator_name')})",
            "ck_stw_evidence_no_model"),
        _ck(f"{_nonblank('assessed_by')} AND (validator_name IS NULL OR {_nonblank('validator_name')})",
            "ck_stw_evidence_nonblank_actors"),
    )
    op.create_index("ix_stw_evidence_assessments_objective_latest", "stw_evidence_assessments",
                    ["objective_id", "assessment_date", "created_at"])
    op.create_index("ix_stw_evidence_assessments_engagement_id", "stw_evidence_assessments", ["engagement_id"])

    op.create_table(
        "stw_validation_events",
        _t("event_id", primary_key=True, nullable=False),
        _fk("assessment_id", "stw_evidence_assessments.assessment_id", "fk_stw_validation_events_assessment_id",
            nullable=False, ondelete="CASCADE"),
        _t("from_status", nullable=False),
        _t("to_status", nullable=False),
        _t("actor", nullable=False),
        _t("comment"),
        _now("occurred_at"),
        _ck(_not_model("actor"), "ck_stw_validation_events_no_model"),
        _ck(_nonblank("actor"), "ck_stw_validation_events_nonblank_actor"),
    )
    op.create_index("ix_stw_validation_events_assessment_id", "stw_validation_events", ["assessment_id", "occurred_at"])

    op.create_table(
        "stw_objective_vote_links",
        _fk("objective_id", "stw_objectives.objective_id", "fk_stw_obj_vote_links_objective_id",
            nullable=False, ondelete="CASCADE", primary_key=True),
        _fk("vote_item_id", "vote_items.item_id", "fk_stw_obj_vote_links_item_id",
            nullable=False, ondelete="CASCADE", primary_key=True),
        _t("link_type", nullable=False),
        _t("link_note"),
        _now("created_at"),
        _ck("link_type IN ('alignment_check', 'conditional_warning', 'historical_context')",
            "ck_stw_obj_vote_link_type"),
    )
    op.create_index("ix_stw_objective_vote_links_vote_item_id", "stw_objective_vote_links", ["vote_item_id"])

    op.create_table(
        "stw_selection_reviews",
        _t("review_id", primary_key=True, nullable=False),
        _t("source", nullable=False, default="'app'"),
        _t("external_id"),
        _uuid_fk("stw_selection_reviews"),
        _t("legacy_issuer_id"),
        _t("cycle"),
        _t("scope", nullable=False, default="'house'"),
        _t("review_type", nullable=False, default="'initial_inclusion'"),
        sa.Column("exposure_eur_snapshot", sa.Numeric(18, 2), nullable=False, server_default=sa.text("0.00")),
        _t("policy_version", nullable=False, default="'v0'"),
        sa.Column("weights_version", sa.Integer(), nullable=True),
        _t("interaction_class", nullable=False, default="'Engagement'"),
        _t("coalition_role", nullable=False, default="'N/A (Individual)'"),
        _jsonb("capacity_impact_json"),
        _jsonb("overlay_conflict_flags", "'[]'::jsonb"),
        _t("rationale_memo", nullable=False, default="''"),
        _t("analyst_id", nullable=False),
        _bool("four_eyes_required", "false"),
        _t("ratified_by"),
        _ts("ratified_at"),
        _t("review_status", nullable=False, default="'Draft'"),
        _now("created_at"),
        _jsonb("extension_metadata"),
        _src_unique("stw_selection_reviews"),
        _ck("company_uuid IS NOT NULL OR legacy_issuer_id IS NOT NULL", "ck_stw_selection_reviews_company_ref"),
        _ck("review_type IN ('initial_inclusion', 'periodic_continuation', 'ad_hoc_trigger', 'termination_review')",
            "ck_stw_selection_reviews_review_type"),
        _ck("interaction_class IN ('Engagement', 'Dialogue')", "ck_stw_selection_reviews_interaction"),
        _ck(f"coalition_role IN {ROLES}", "ck_stw_selection_reviews_coalition"),
        _ck("review_status IN ('Draft', 'Staged', 'Pending_Four_Eyes', 'Ratified', 'Rejected')",
            "ck_stw_selection_reviews_status"),
        _ck("NOT four_eyes_required OR ratified_by IS NULL "
            f"OR ({_nonblank('ratified_by')} AND {_differs('ratified_by', 'analyst_id')})",
            "ck_stw_selection_reviews_four_eyes"),
        _ck(f"{_not_model('analyst_id')} AND (ratified_by IS NULL OR {_not_model('ratified_by')})",
            "ck_stw_selection_reviews_no_model"),
        _ck(f"{_nonblank('analyst_id')} AND (ratified_by IS NULL OR {_nonblank('ratified_by')})",
            "ck_stw_selection_reviews_nonblank_actors"),
    )
    op.create_index("ix_stw_selection_reviews_company_uuid", "stw_selection_reviews", ["company_uuid"])
    op.create_index("ix_stw_selection_reviews_cycle_scope", "stw_selection_reviews", ["cycle", "scope"])
    op.create_index("ix_stw_selection_reviews_status", "stw_selection_reviews", ["review_status"])

    op.create_table(
        "stw_programme_lifecycle_events",
        _t("lifecycle_event_id", primary_key=True, nullable=False),
        _t("source", nullable=False, default="'app'"),
        _t("external_id"),
        _fk("review_id", "stw_selection_reviews.review_id", "fk_stw_lifecycle_review_id", ondelete="RESTRICT"),
        _uuid_fk("stw_programme_lifecycle_events"),
        _t("legacy_issuer_id"),
        _t("company_name"),
        _fk("programme_id", "stw_programmes.programme_id", "fk_stw_lifecycle_programme_id", nullable=False),
        _t("action", nullable=False),
        _t("exit_reason_code"),
        _t("non_selection_rationale"),
        _arr("promoted_expectation_ids"),
        _arr("citation_ids"),
        _t("actor_id", nullable=False),
        _t("validator_id"),
        _now("effective_at"),
        _jsonb("extension_metadata"),
        _src_unique("stw_programme_lifecycle_events"),
        _ck("company_uuid IS NOT NULL OR legacy_issuer_id IS NOT NULL", "ck_stw_lifecycle_company_ref"),
        _ck("action IN ('INCLUDE', 'CONTINUE', 'TERMINATE', 'DECLINE_MONITOR', 'PROPOSE', 'REMOVE')",
            "ck_stw_lifecycle_action"),
        _ck("exit_reason_code IS NULL OR exit_reason_code IN ('objectives_met', 'below_threshold_divested', "
            "'unresponsive_exhausted', 'exclusion_referral', 'consolidated')", "ck_stw_lifecycle_exit_reason_code"),
        _ck("action <> 'TERMINATE' OR exit_reason_code IS NOT NULL", "ck_stw_lifecycle_terminate_exit_code"),
        _ck(f"validator_id IS NULL OR ({_nonblank('validator_id')} AND {_differs('validator_id', 'actor_id')})",
            "ck_stw_lifecycle_four_eyes"),
        _ck(f"{_not_model('actor_id')} AND (validator_id IS NULL OR {_not_model('validator_id')})",
            "ck_stw_lifecycle_no_model"),
        _ck(f"{_nonblank('actor_id')} AND (validator_id IS NULL OR {_nonblank('validator_id')})",
            "ck_stw_lifecycle_nonblank_actors"),
    )
    op.create_index("ix_stw_lifecycle_company_prog", "stw_programme_lifecycle_events",
                    ["company_uuid", "programme_id", "effective_at"])
    op.create_index("ix_stw_lifecycle_review_id", "stw_programme_lifecycle_events", ["review_id"])

    op.create_table(
        "stw_client_exceptions",
        _t("exception_id", primary_key=True, nullable=False),
        _t("source", nullable=False, default="'app'"),
        _t("external_id"),
        _t("client_id", nullable=False),
        _t("client_name"),
        _t("portfolio_id"),
        _uuid_fk("stw_client_exceptions"),
        _t("legacy_company_id"),
        _fk("engagement_id", "stw_engagements.engagement_id", "fk_stw_client_exceptions_engagement_id",
            ondelete="SET NULL"),
        _t("domain"),
        _t("subject_id"),
        _t("kind"),
        _jsonb("detail"),
        _t("status", nullable=False, default="'open'"),
        _t("exception_type", nullable=False),
        _t("theme"),
        _t("decision", nullable=False, default="'pending'"),
        _jsonb("rule_payload"),
        _t("note", nullable=False, default="''"),
        _t("decided_by"),
        _ts("decided_at"),
        _now("created_at"),
        _jsonb("extension_metadata"),
        _src_unique("stw_client_exceptions"),
        _ck("exception_type IN ('exclusion_list', 'programme_override', 'threshold_override', 'reporting_overlay')",
            "ck_stw_client_exceptions_type"),
        _ck("kind IS NULL OR kind IN ('vote_expectation_differs', 'vote_inconsistent')",
            "ck_stw_client_exceptions_kind"),
        _ck("status IN ('open', 'acknowledged', 'resolved', 'dismissed', 'pending', 'active', 'expired')",
            "ck_stw_client_exceptions_status"),
        _ck("decision IN ('pending', 'adopt', 'decline', 'active', 'expired')", "ck_stw_client_exceptions_decision"),
        _ck(f"decided_by IS NULL OR {_not_model('decided_by')}", "ck_stw_client_exceptions_no_model"),
        _ck(f"decided_by IS NULL OR {_nonblank('decided_by')}", "ck_stw_client_exceptions_nonblank_actor"),
    )
    op.create_index("ix_stw_client_exceptions_client_company", "stw_client_exceptions", ["client_id", "company_uuid"])
    op.create_index("ix_stw_client_exceptions_engagement", "stw_client_exceptions", ["engagement_id"])

    report_actors = ("ratified_by", "approved_by", "e8_cleared_by")
    op.create_table(
        "stw_report_runs",
        _t("report_run_id", primary_key=True, nullable=False,
           default="'rep_' || substr(md5(random()::text || clock_timestamp()::text), 1, 12)"),
        _t("report_id"),
        _t("client_id"),
        _arr("portfolio_ids"),
        sa.Column("period_start", sa.Date(), nullable=True),
        sa.Column("period_end", sa.Date(), nullable=True),
        sa.Column("as_of", sa.Date(), nullable=True),
        _t("status", nullable=False, default="'draft'"),
        _t("report_layer", nullable=False, default="'layer_a_external'"),
        _t("framework"),
        _t("audience", nullable=False, default="'external'"),
        _bool("anonymised", "false"),
        _jsonb("toggles_json"),
        sa.Column("row_count", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("masked_l3_count", sa.Integer(), nullable=False, server_default=sa.text("0")),
        _t("e8_style_status", nullable=False, default="'not_applicable'"),
        _jsonb("e8_style_flags", "'[]'::jsonb"),
        _t("e8_cleared_by"),
        _ts("e8_cleared_at"),
        _t("e8_clearance_note"),
        _t("export_format", nullable=False, default="'json'"),
        _t("artifact_uri"),
        _t("content_sha256"),
        _t("generated_by", nullable=False, default="'system'"),
        _t("approved_by"),
        _t("ratified_by"),
        _ts("ratified_at"),
        _now("created_at"),
        _jsonb("extension_metadata"),
        _ck("report_layer IN ('layer_a_external', 'layer_a_internal_audit', 'layer_b_narrative', 'client_packet', "
            "'regulatory_packet')", "ck_stw_report_runs_layer"),
        _ck("audience IN ('external', 'internal_audit')", "ck_stw_report_runs_audience"),
        _ck("e8_style_status IN ('not_applicable', 'clean', 'flagged', 'cleared')", "ck_stw_report_runs_e8_status"),
        _ck("export_format IN ('json', 'csv', 'md', 'pdf', 'pptx')", "ck_stw_report_runs_format"),
        _ck("ratified_by IS NULL OR e8_style_status <> 'flagged'", "ck_stw_report_runs_e8_gate"),
        _ck(" AND ".join([_not_model("generated_by")] + [f"({c} IS NULL OR {_not_model(c)})" for c in report_actors]),
            "ck_stw_report_runs_no_model"),
        _ck(" AND ".join([_nonblank("generated_by")] + [f"({c} IS NULL OR {_nonblank(c)})" for c in report_actors]),
            "ck_stw_report_runs_nonblank_actors"),
    )
    op.create_index("ix_stw_report_runs_client_created", "stw_report_runs", ["client_id", "created_at"])
    op.create_index("ix_stw_report_runs_layer", "stw_report_runs", ["report_layer", "created_at"])


# ---- columns on the 8 existing tables (appended in this order; D3: their CHECKs are NOT VALID) ----------------------

_MAX_INFLUENCE = (
    "CASE WHEN coalition_role = 'Passive Signatory' THEN 2 WHEN coalition_role = 'Active Participant' THEN 4 ELSE 5 END"
)
# (table, column, SQL type and options). Generated columns come after the columns they read.
ADDED_COLUMNS: tuple[tuple[str, str, str], ...] = (
    ("stw_companies", "company_uuid", "UUID"),
    ("stw_engagements", "company_uuid", "UUID"),
    ("stw_engagements", "interaction_class", "TEXT NOT NULL DEFAULT 'Engagement'"),
    ("stw_engagements", "voice_eligible", "BOOLEAN GENERATED ALWAYS AS (interaction_class = 'Engagement') STORED NOT NULL"),
    ("stw_engagements", "selection_date", "DATE"),
    ("stw_engagements", "selection_rule_ref", "TEXT"),
    ("stw_engagements", "materiality_tier", "TEXT"),
    ("stw_engagements", "collaboration_mode", "TEXT NOT NULL DEFAULT 'Individual'"),
    ("stw_engagements", "coalition_name", "TEXT"),
    ("stw_engagements", "coalition_role", "TEXT NOT NULL DEFAULT 'N/A (Individual)'"),
    ("stw_engagements", "max_allowed_influence", f"SMALLINT GENERATED ALWAYS AS ({_MAX_INFLUENCE}) STORED NOT NULL"),
    ("stw_engagements", "lead_engager", "TEXT"),
    ("stw_engagements", "pm_owner", "TEXT"),
    ("stw_engagements", "case_open_date", "DATE"),
    ("stw_engagements", "case_close_date", "DATE"),
    ("stw_engagements", "case_status", "TEXT"),
    ("stw_engagements", "schema_version", "TEXT NOT NULL DEFAULT '1.0'"),
    ("stw_engagements", "extension_metadata", "JSONB NOT NULL DEFAULT '{}'::jsonb"),
    ("stw_engagements", "created_at", "TIMESTAMPTZ DEFAULT now()"),
    ("stw_engagements", "updated_at", "TIMESTAMPTZ DEFAULT now()"),
    ("stw_objectives", "programme_id", "TEXT"),
    ("stw_objectives", "library_code", "TEXT"),
    ("stw_objectives", "esg_pillar", "TEXT"),
    ("stw_objectives", "esg_theme", "TEXT"),
    ("stw_objectives", "ambition_level", "TEXT"),
    ("stw_objectives", "house_expectation", "TEXT NOT NULL DEFAULT ''"),
    ("stw_objectives", "current_milestone", "TEXT"),
    ("stw_objectives", "current_performance", "TEXT"),
    ("stw_objectives", "milestone_progress_pct", "NUMERIC(5,2) NOT NULL DEFAULT 0.00"),
    ("stw_objectives", "objective_status", "TEXT"),
    ("stw_objectives", "extension_metadata", "JSONB NOT NULL DEFAULT '{}'::jsonb"),
    ("stw_objectives", "created_at", "TIMESTAMPTZ DEFAULT now()"),
    ("stw_activities", "activity_date", "DATE"),
    ("stw_activities", "channel", "TEXT"),
    ("stw_activities", "company_counterparty_level", "TEXT"),
    ("stw_activities", "participants", "TEXT"),
    ("stw_activities", "company_receptiveness", "TEXT"),
    ("stw_activities", "e6_interaction_type", "TEXT NOT NULL DEFAULT 'informational'"),
    ("stw_activities", "workflow_status", "TEXT NOT NULL DEFAULT 'draft'"),
    ("stw_activities", "approved_by", "TEXT"),
    ("stw_activities", "approved_at", "TIMESTAMPTZ"),
    ("stw_activities", "document_id", "TEXT"),
    ("stw_activities", "citation_ids", "TEXT[] NOT NULL DEFAULT '{}'::text[]"),
    ("stw_activities", "provenance", "JSONB NOT NULL DEFAULT '{}'::jsonb"),
    ("stw_activities", "extension_metadata", "JSONB NOT NULL DEFAULT '{}'::jsonb"),
    ("stw_activities", "created_at", "TIMESTAMPTZ DEFAULT now()"),
    ("stw_commitments", "source_activity_id", "TEXT"),
    ("stw_commitments", "watchdog_verdict", "TEXT"),
    ("stw_commitments", "verified_doc_id", "TEXT"),
    ("stw_commitments", "verified_xbrl_tag", "TEXT"),
    ("stw_commitments", "verified_by", "TEXT"),
    ("stw_commitments", "verified_at", "TIMESTAMPTZ"),
    ("stw_commitments", "extension_metadata", "JSONB NOT NULL DEFAULT '{}'::jsonb"),
    ("vote_meetings", "company_uuid", "UUID"),
    ("vote_meetings", "source_accession", "TEXT"),
    ("vote_items", "company_uuid", "UUID"),
    ("vote_decisions", "company_uuid", "UUID"),
    ("vote_decisions", "for_against_management", "TEXT"),
    ("vote_decisions", "source_accession", "TEXT"),
)

# (table, constraint, column, target, ON DELETE). The two to new tables are created after those tables exist.
ADDED_FKS: tuple[tuple[str, str, str, str, str | None], ...] = (
    ("stw_companies", "fk_stw_companies_company_uuid", "company_uuid", "companies (id)", None),
    ("stw_engagements", "fk_stw_engagements_company_uuid", "company_uuid", "companies (id)", None),
    ("stw_objectives", "fk_stw_objectives_programme_id", "programme_id", "stw_programmes (programme_id)", None),
    ("stw_objectives", "fk_stw_objectives_library_code", "library_code", "stw_objective_library (library_code)", None),
    ("stw_activities", "fk_stw_activities_document_id", "document_id", "documents (doc_id)", None),
    ("stw_commitments", "fk_stw_commitments_source_activity_id", "source_activity_id", "stw_activities (activity_id)",
     "SET NULL"),
    ("stw_commitments", "fk_stw_commitments_verified_doc_id", "verified_doc_id", "documents (doc_id)", None),
    ("vote_meetings", "fk_vote_meetings_company_uuid", "company_uuid", "companies (id)", None),
    ("vote_items", "fk_vote_items_company_uuid", "company_uuid", "companies (id)", None),
    ("vote_decisions", "fk_vote_decisions_company_uuid", "company_uuid", "companies (id)", None),
)

ADDED_INDEXES: tuple[tuple[str, str, str], ...] = (
    ("ix_stw_companies_company_uuid", "stw_companies", "company_uuid"),
    ("ix_stw_engagements_company_uuid", "stw_engagements", "company_uuid"),
    ("ix_stw_engagements_voice_eligible", "stw_engagements", "voice_eligible"),
    ("ix_stw_objectives_programme_id", "stw_objectives", "programme_id"),
    ("ix_stw_objectives_library_code", "stw_objectives", "library_code"),
    ("ix_stw_activities_e6_status", "stw_activities", "e6_interaction_type, workflow_status"),
    ("ix_vote_meetings_company_uuid", "vote_meetings", "company_uuid"),
    ("ix_vote_items_company_uuid", "vote_items", "company_uuid"),
    ("ix_vote_decisions_source_accession", "vote_decisions", "source_accession"),
)

ADDED_CHECKS: tuple[tuple[str, str, str], ...] = (
    ("stw_engagements", "ck_stw_engagements_interaction_class", "interaction_class IN ('Engagement', 'Dialogue')"),
    ("stw_engagements", "ck_stw_engagements_materiality_tier",
     "materiality_tier IS NULL OR materiality_tier IN ('Critical', 'High', 'Medium')"),
    ("stw_engagements", "ck_stw_engagements_collaboration_mode", "collaboration_mode IN ('Individual', 'Collaborative')"),
    ("stw_engagements", "ck_stw_engagements_coalition_role", f"coalition_role IN {ROLES}"),
    ("stw_engagements", "ck_stw_engagements_collab_role",
     "(collaboration_mode = 'Individual' AND coalition_role = 'N/A (Individual)') "
     "OR (collaboration_mode = 'Collaborative' AND coalition_role <> 'N/A (Individual)')"),
    ("stw_objectives", "ck_stw_objectives_esg_pillar", f"esg_pillar IS NULL OR esg_pillar IN {PILLARS}"),
    ("stw_objectives", "ck_stw_objectives_ambition_level", f"ambition_level IS NULL OR ambition_level IN {AMBITIONS}"),
    ("stw_objectives", "ck_stw_objectives_objective_status",
     f"objective_status IS NULL OR objective_status IN ({OBJECTIVE_STATUSES})"),
    ("stw_objectives", "ck_stw_objectives_status",
     "status IS NULL OR status IN ("
     "'open', 'closed', 'initiated', 'in_progress', 'achieved', 'stalled', 'abandoned', 'unachieved', "
     f"{OBJECTIVE_STATUSES})"),
    ("stw_objectives", "ck_stw_objectives_milestone_pct", "milestone_progress_pct BETWEEN 0.00 AND 100.00"),
    ("stw_activities", "ck_stw_activities_channel",
     "channel IS NULL OR channel IN ('1-on-1 Meeting', 'Group / Coalition Meeting', 'Board Call', 'Formal Letter', "
     "'Email', 'AGM Question', 'PM Voice Capture', 'Other')"),
    ("stw_activities", "ck_stw_activities_counterparty",
     "company_counterparty_level IS NULL OR company_counterparty_level IN ('Board / Chair', "
     "'Lead Independent Director', 'C-Suite / Executive', 'Operational Management', 'Sustainability / ESG Team', "
     "'Investor Relations', 'Other')"),
    ("stw_activities", "ck_stw_activities_receptiveness",
     "company_receptiveness IS NULL OR company_receptiveness IN ('High - Constructive', "
     "'Medium - Neutral / Cautious', 'Low - Defensive / Resistant', 'No Response')"),
    ("stw_activities", "ck_stw_activities_e6_type",
     "e6_interaction_type IN ('informational', 'advocacy_pressure', 'other')"),
    ("stw_activities", "ck_stw_activities_workflow_status",
     "workflow_status IN ('draft', 'approved', 'sent', 'logged')"),
    ("stw_activities", "ck_stw_activities_e6_advocacy_gate",
     "e6_interaction_type <> 'advocacy_pressure' OR workflow_status = 'draft' "
     f"OR (approved_by IS NOT NULL AND {_nonblank('approved_by')})"),
    ("stw_activities", "ck_stw_activities_e6_four_eyes",
     "e6_interaction_type <> 'advocacy_pressure' OR approved_by IS NULL OR logged_by IS NULL "
     f"OR {_differs('approved_by', 'logged_by')}"),
    ("stw_activities", "ck_stw_activities_no_model_approver",
     f"(approved_by IS NULL OR {_not_model('approved_by')}) AND (logged_by IS NULL OR {_not_model('logged_by')})"),
    ("stw_activities", "ck_stw_activities_nonblank_actors",
     f"(logged_by IS NULL OR {_nonblank('logged_by')}) AND (approved_by IS NULL OR {_nonblank('approved_by')})"),
    ("stw_commitments", "ck_stw_commitments_status",
     "status IN ('open', 'verified', 'missed', 'Monitoring', 'Fulfilled', 'Partial', 'Broken', 'Withdrawn')"),
)


def _extend_existing_tables() -> None:
    for table, column, ddl in ADDED_COLUMNS:
        _sql(f'ALTER TABLE {table} ADD COLUMN "{column}" {ddl}')
    for table, name, column, target, on_delete in ADDED_FKS:
        if target.startswith("stw_programmes") or target.startswith("stw_objective_library"):
            continue  # added in _link_objectives_to_new_tables, after those tables exist
        suffix = f" ON DELETE {on_delete}" if on_delete else ""
        _sql(f'ALTER TABLE {table} ADD CONSTRAINT {name} FOREIGN KEY ("{column}") REFERENCES {target}{suffix}')
    for name, table, cols in ADDED_INDEXES:
        _sql(f"CREATE INDEX {name} ON {table} ({cols})")
    for table, name, expr in ADDED_CHECKS:
        _sql(f"ALTER TABLE {table} ADD CONSTRAINT {name} CHECK ({expr}) NOT VALID")


def _link_objectives_to_new_tables() -> None:
    for table, name, column, target, _ in ADDED_FKS:
        if target.startswith("stw_programmes") or target.startswith("stw_objective_library"):
            _sql(f'ALTER TABLE {table} ADD CONSTRAINT {name} FOREIGN KEY ("{column}") REFERENCES {target}')


# ---- triggers (#63's SQL, unchanged) --------------------------------------------------------------------------------

TRIGGER_FUNCTIONS_SQL = (
    """
CREATE OR REPLACE FUNCTION enforce_stw_evidence_role_cap()
RETURNS TRIGGER AS $$
DECLARE
    v_obj_engagement_id TEXT;
    v_max_allowed SMALLINT;
    v_role TEXT;
BEGIN
    SELECT engagement_id
      INTO v_obj_engagement_id
      FROM stw_objectives
     WHERE objective_id = NEW.objective_id;

    IF v_obj_engagement_id IS NULL OR v_obj_engagement_id <> NEW.engagement_id THEN
        RAISE EXCEPTION 'Objective % belongs to engagement %, not %',
            NEW.objective_id, COALESCE(v_obj_engagement_id, '<missing>'), NEW.engagement_id
            USING ERRCODE = '23514';
    END IF;

    SELECT max_allowed_influence, coalition_role
      INTO v_max_allowed, v_role
      FROM stw_engagements
     WHERE engagement_id = NEW.engagement_id;

    IF v_max_allowed IS NOT NULL AND NEW.influence_level > v_max_allowed THEN
        RAISE EXCEPTION 'Influence level % exceeds max_allowed_influence % for coalition_role % (engagement_id=%)',
            NEW.influence_level, v_max_allowed, v_role, NEW.engagement_id
            USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql
""",
    """
CREATE OR REPLACE FUNCTION enforce_stw_engagement_role_cap_downgrade()
RETURNS TRIGGER AS $$
DECLARE
    v_new_max SMALLINT;
    v_max_existing SMALLINT;
BEGIN
    v_new_max := CASE
        WHEN NEW.coalition_role = 'Passive Signatory' THEN 2
        WHEN NEW.coalition_role = 'Active Participant' THEN 4
        ELSE 5
    END;

    SELECT MAX(influence_level)
      INTO v_max_existing
      FROM stw_evidence_assessments
     WHERE engagement_id = NEW.engagement_id;

    IF v_max_existing IS NOT NULL AND v_max_existing > v_new_max THEN
        RAISE EXCEPTION 'Cannot downgrade coalition_role to % (max_allowed_influence=%) while engagement % has evidence assessment at influence_level %',
            NEW.coalition_role, v_new_max, NEW.engagement_id, v_max_existing
            USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql
""",
    """
CREATE OR REPLACE FUNCTION enforce_stw_objective_engagement_reparent()
RETURNS TRIGGER AS $$
BEGIN
    IF NEW.engagement_id IS DISTINCT FROM OLD.engagement_id
       AND EXISTS (
           SELECT 1
             FROM stw_evidence_assessments
            WHERE objective_id = OLD.objective_id
       ) THEN
        RAISE EXCEPTION 'Cannot reparent objective % from engagement % to % while evidence assessments exist',
            OLD.objective_id, OLD.engagement_id, NEW.engagement_id
            USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql
""",
)

# (trigger, table, timing, function)
TRIGGERS: tuple[tuple[str, str, str, str], ...] = (
    ("trg_stw_evidence_role_cap", "stw_evidence_assessments", "BEFORE INSERT OR UPDATE",
     "enforce_stw_evidence_role_cap"),
    ("trg_stw_engagement_role_cap_downgrade", "stw_engagements", "BEFORE UPDATE OF coalition_role, collaboration_mode",
     "enforce_stw_engagement_role_cap_downgrade"),
    ("trg_stw_objective_engagement_reparent", "stw_objectives", "BEFORE UPDATE OF engagement_id",
     "enforce_stw_objective_engagement_reparent"),
)


# ---- seeds -----------------------------------------------------------------------------------------------------------

BUILTIN_PROGRAMMES: tuple[tuple[str, str, str, str], ...] = (
    ("climate", "Climate", "Climate transition, decarbonisation & Paris alignment engagement programme",
     "climate_mitigation"),
    ("nature", "Nature", "Natural capital, biodiversity & land use engagement programme", "natural_capital"),
    ("governance", "Governance",
     "Corporate governance, board effectiveness & executive remuneration engagement programme",
     "governance_board_pay"),
    ("ai", "AI", "Responsible AI, digital ethics & data governance engagement programme", "digital_responsibility"),
    ("supply_chain", "Supply Chain",
     "Supply chain human rights, labour standards & value-chain due diligence engagement programme", "human_rights"),
    ("norm_violations", "Norm Violations",
     "UNGC / OECD Guidelines norm violations & severe controversy remediation engagement programme",
     "business_ethics"),
)


def _seed_programmes() -> None:
    def q(s: str) -> str:
        return "'" + s.replace("'", "''") + "'"

    values = ",\n    ".join(f"({q(p)}, {q(label)}, {q(desc)}, {q(theme)}, true, true)"
                             for p, label, desc, theme in BUILTIN_PROGRAMMES)
    _sql(f"INSERT INTO stw_programmes (programme_id, label, description, fir_theme, built_in, active) VALUES\n    {values}")


# ---- views (#63's SQL without coverage_tier / current_escalation_step; hotspots per D6) -----------------------------

_VOICE_L3_UNVALIDATED_SQL = (
    "e.influence_level >= 3 AND ("
    "e.validation_status <> 'Approved' "
    "OR e.assessed_by IS NULL "
    f"OR length({_bt('e.assessed_by')}) = 0 "
    "OR e.validator_name IS NULL "
    f"OR length({_bt('e.validator_name')}) = 0 "
    f"OR lower({_bt('e.validator_name')}) = lower({_bt('e.assessed_by')})"
    ")"
)
_VOICE_HELD_SQL = f"({_VOICE_L3_UNVALIDATED_SQL} OR e.influence_level > c.max_allowed_influence)"

_VOICE_CTES_SQL = """
WITH company_ids AS (
    SELECT
        company_id,
        MIN(value) FILTER (WHERE scheme = 'LEI')  AS lei,
        MIN(value) FILTER (WHERE scheme = 'ISIN') AS isin
    FROM company_identifiers
    WHERE valid_to IS NULL
      AND scheme IN ('LEI', 'ISIN')
    GROUP BY company_id
),
activity_rollup AS (
    SELECT
        objective_id,
        COUNT(*) AS total_activities,
        COUNT(*) FILTER (
            WHERE e6_interaction_type = 'advocacy_pressure'
               OR interaction_type = 'advocacy_pressure'
        ) AS advocacy_activities,
        MAX(COALESCE(activity_date, occurred_at::date)) AS last_activity_date
    FROM stw_activities
    WHERE objective_id IS NOT NULL
    GROUP BY objective_id
),
latest_evidence AS (
    SELECT DISTINCT ON (objective_id, engagement_id) *
    FROM stw_evidence_assessments
    ORDER BY objective_id, engagement_id, assessment_date DESC, created_at DESC, assessment_id DESC
),
vote_rollup AS (
    SELECT
        l.objective_id,
        COUNT(DISTINCT vd.decision_id) AS linked_votes_count,
        COUNT(DISTINCT vd.decision_id) FILTER (
            WHERE vd.against_management IS TRUE
               OR upper(COALESCE(vd.for_against_management, '')) = 'AGAINST'
        ) AS votes_against_mgmt,
        STRING_AGG(
            DISTINCT COALESCE(
                NULLIF(vd.source_accession, ''),
                NULLIF(vm.source_accession, ''),
                CASE
                    WHEN vm.external_id ~ '^[0-9]{10}-[0-9]{2}-[0-9]{6}:'
                    THEN split_part(vm.external_id, ':', 1)
                END
            ),
            '; '
            ORDER BY COALESCE(
                NULLIF(vd.source_accession, ''),
                NULLIF(vm.source_accession, ''),
                CASE
                    WHEN vm.external_id ~ '^[0-9]{10}-[0-9]{2}-[0-9]{6}:'
                    THEN split_part(vm.external_id, ':', 1)
                END
            )
        ) AS sec_npx_accessions
    FROM stw_objective_vote_links l
    JOIN vote_items vi ON vi.item_id = l.vote_item_id
    JOIN vote_meetings vm ON vm.meeting_id = vi.meeting_id
    LEFT JOIN vote_decisions vd ON vd.item_id = vi.item_id
    GROUP BY l.objective_id
)
"""

_VOICE_SELECT_PREFIX_SQL = """
SELECT
    c.engagement_id                                                               AS case_id,
    c.company_uuid                                                                AS company_id,
    co.name                                                                       AS issuer_name,
    cid.lei                                                                       AS lei,
    cid.isin                                                                      AS isin,
    co.sector                                                                     AS sector,
    co.country                                                                    AS domicile,
    COALESCE(c.selection_date, c.started_at::date)                                AS selection_date,
    c.selection_rule_ref                                                          AS selection_rule_ref,
    c.interaction_class                                                           AS interaction_class,
    c.voice_eligible                                                              AS voice_eligible,
    c.collaboration_mode                                                          AS collaboration_mode,
    c.coalition_name                                                              AS coalition_name,
    c.coalition_role                                                              AS coalition_role,
    c.max_allowed_influence                                                       AS max_allowed_influence_cap,
    (e.influence_level IS NULL OR e.influence_level <= c.max_allowed_influence)   AS role_cap_check_pass,
    COALESCE(
        c.case_status,
        CASE lower(c.status)
            WHEN 'open'     THEN 'Active'
            WHEN 'stalled'  THEN 'Stalled'
            WHEN 'resolved' THEN 'Closed - Achieved'
            WHEN 'closed'   THEN 'Closed - Unachieved'
            ELSE c.status
        END
    )                                                                             AS case_status,
    o.objective_id                                                                AS objective_id,
    o.library_code                                                                AS library_code,
    o.esg_pillar                                                                  AS esg_pillar,
    o.esg_theme                                                                   AS esg_theme,
    COALESCE(o.ambition_level, INITCAP(o.objective_type))                         AS ambition_level,
    o.description                                                                 AS objective_description,
    o.house_expectation                                                           AS house_expectation,
    o.current_performance                                                         AS current_performance,
    o.milestone_progress_pct                                                      AS milestone_progress_pct,
    COALESCE(
        o.objective_status,
        CASE lower(o.status)
            WHEN 'initiated'   THEN 'Open'
            WHEN 'in_progress' THEN 'In Progress'
            WHEN 'closed'      THEN 'Closed - Achieved'
            WHEN 'abandoned'   THEN 'Closed - Unachieved'
            ELSE o.status
        END
    )                                                                             AS objective_status,
    COALESCE(a.total_activities, 0)                                               AS total_activities,
    COALESCE(a.advocacy_activities, 0)                                            AS advocacy_activities,
    a.last_activity_date                                                          AS last_activity_date,
    COALESCE(v.linked_votes_count, 0)                                             AS linked_votes_count,
    COALESCE(v.votes_against_mgmt, 0)                                             AS votes_against_mgmt,
    v.sec_npx_accessions                                                          AS sec_npx_accessions,
    e.assessment_id                                                               AS assessment_id,
    e.assessment_date                                                             AS assessment_date,
    e.assessed_by                                                                 AS assessed_by,
    e.investor_described_outputs                                                  AS triad_investor_outputs,
    e.company_acknowledgment                                                      AS triad_company_acknowledgment,
    e.verifiable_outcomes                                                         AS triad_verifiable_outcomes,
    e.external_confounders                                                        AS external_confounders,
    e.supporting_artifact_ref                                                     AS supporting_artifact_ref,
"""

_VOICE_SELECT_SUFFIX_SQL = f"""
    COALESCE(e.validation_required, FALSE)                                        AS validation_required_l3_plus,
    COALESCE(e.validation_status, 'Unscored')                                     AS validation_status,
    e.validator_name                                                              AS validator_name,
    e.validation_date                                                             AS validation_date,
    CASE
        WHEN e.assessment_id IS NULL THEN NULL
        WHEN {_VOICE_HELD_SQL} THEN NULL
        ELSE e.influence_level
    END                                                                           AS reportable_influence_level,
    CASE
        WHEN e.assessment_id IS NULL THEN 'IN PROGRESS - UNSCORED'
        WHEN e.influence_level > c.max_allowed_influence THEN 'HELD - ROLE CAP EXCEEDED'
        WHEN e.influence_level >= 3 AND e.validation_status = 'Revision Requested' THEN 'REVISION REQUESTED'
        WHEN {_VOICE_L3_UNVALIDATED_SQL} THEN 'HELD - PENDING VALIDATION'
        ELSE 'REPORTABLE'
    END                                                                           AS reporting_gate_status,
    CASE
        WHEN NOT c.voice_eligible THEN 'N/A (Dialogue)'
        WHEN e.assessment_id IS NULL OR {_VOICE_HELD_SQL} THEN 'Pending Assessment'
        WHEN e.influence_level >= 4 AND COALESCE(o.ambition_level, INITCAP(o.objective_type)) IN ('Strategic', 'Operational') THEN 'Transformation'
        WHEN e.influence_level >= 3 THEN 'Contributory'
        ELSE 'Signal'
    END                                                                           AS derived_voice_category,
    CASE
        WHEN NOT c.voice_eligible THEN 'voice_eligible=FALSE (Dialogue) -> Excluded'
        WHEN e.assessment_id IS NULL THEN 'voice_eligible=TRUE & unscored -> Pending Assessment'
        WHEN {_VOICE_HELD_SQL} THEN 'voice_eligible=TRUE & L3+ held pending 4-Eyes -> NULL (MASKED)'
        WHEN e.influence_level >= 4 AND COALESCE(o.ambition_level, INITCAP(o.objective_type)) IN ('Strategic', 'Operational') THEN 'voice_eligible=TRUE & validated L4+ & Strategic/Operational -> Transformation'
        WHEN e.influence_level >= 3 THEN 'voice_eligible=TRUE & validated L3 -> Contributory'
        ELSE 'voice_eligible=TRUE & L1-L2 -> Signal'
    END                                                                           AS voice_derivation_formula
"""

_VOICE_FROM_SQL = """
FROM stw_engagements c
JOIN companies co ON co.id = c.company_uuid
LEFT JOIN company_ids cid ON cid.company_id = co.id
JOIN stw_objectives o ON o.engagement_id = c.engagement_id
LEFT JOIN activity_rollup a ON a.objective_id = o.objective_id
LEFT JOIN latest_evidence e ON e.objective_id = o.objective_id AND e.engagement_id = c.engagement_id
LEFT JOIN vote_rollup v ON v.objective_id = o.objective_id
"""

VIEW_VOICE_LAYER_A_EXTERNAL_SQL = (
    "CREATE OR REPLACE VIEW v_voice_layer_a_external AS\n"
    + _VOICE_CTES_SQL
    + _VOICE_SELECT_PREFIX_SQL
    + f"""    CASE
        WHEN e.assessment_id IS NULL THEN NULL
        WHEN {_VOICE_HELD_SQL}
            THEN 'Held pending four-eyes validation'
        ELSE e.influence_rationale
    END                                                                           AS influence_rationale,
"""
    + _VOICE_SELECT_SUFFIX_SQL
    + _VOICE_FROM_SQL
    + "WHERE c.voice_eligible = TRUE"
)

VIEW_VOICE_LAYER_A_INTERNAL_AUDIT_SQL = (
    "CREATE OR REPLACE VIEW v_voice_layer_a_internal_audit AS\n"
    + _VOICE_CTES_SQL
    + _VOICE_SELECT_PREFIX_SQL
    + "    e.influence_rationale                                                         AS influence_rationale,\n"
    + _VOICE_SELECT_SUFFIX_SQL
    + ",\n    e.influence_level                                                             AS proposed_influence_level\n"
    + _VOICE_FROM_SQL
)

VIEW_PORTFOLIO_ISSUER_RISK_HOTSPOTS_SQL = """
CREATE OR REPLACE VIEW v_portfolio_issuer_risk_hotspots AS
WITH latest_per_portfolio AS (
    SELECT
        portfolio_id,
        MAX(as_of_date) AS as_of_date
    FROM holdings
    WHERE kind = 'portfolio'
    GROUP BY portfolio_id
),
holding_rollup AS (
    SELECT
        COALESCE(h.company_id, s.company_uuid)                                     AS company_id,
        MAX(h.as_of_date)                                                          AS as_of,
        SUM(h.market_value_eur)                                                    AS aggregated_eur,
        SUM(h.market_value_eur) FILTER (
            WHERE lower(s.asset_class) = 'equity'
        )                                                                          AS equity_eur,
        SUM(h.market_value_eur) FILTER (
            WHERE lower(s.asset_class) IN ('corporate_bond', 'government_bond', 'fixed_income', 'fixed income', 'bond')
        )                                                                          AS fixed_income_eur,
        COUNT(DISTINCT h.portfolio_id)                                             AS portfolios_holding,
        ARRAY_AGG(DISTINCT h.portfolio_id ORDER BY h.portfolio_id)                 AS portfolio_ids
    FROM holdings h
    JOIN latest_per_portfolio lpp
      ON lpp.portfolio_id = h.portfolio_id
     AND lpp.as_of_date = h.as_of_date
    JOIN securities s ON s.security_id = h.security_id
    WHERE h.kind = 'portfolio'
      AND COALESCE(h.company_id, s.company_uuid) IS NOT NULL
    GROUP BY COALESCE(h.company_id, s.company_uuid)
),
latest_climate AS (
    SELECT DISTINCT ON (company_id, field_id)
        company_id,
        field_id,
        COALESCE(
            canonical_value,
            CASE
                WHEN jsonb_typeof(value) = 'number'
                    THEN (value #>> '{}')::numeric
                WHEN jsonb_typeof(value) = 'string'
                     AND btrim(value #>> '{}', E' \\t\\n\\r\\f\\x0b\\u00a0') ~ '^[+-]?([0-9]{1,20}(\\.[0-9]{0,20})?|\\.[0-9]{1,20})([eE][+-]?[0-9]{1,3})?$'
                    THEN btrim(value #>> '{}', E' \\t\\n\\r\\f\\x0b\\u00a0')::numeric
                ELSE NULL
            END
        ) AS numeric_value
    FROM field_observations
    WHERE field_id IN (
        'climate_carbon_intensity',
        'financed_emissions_factor',
        'walk_score',
        'talk_score',
        'composite_risk_score'
    )
      AND value_state IN ('found', 'zero')
    ORDER BY company_id, field_id, period_end DESC NULLS LAST, created_at DESC, id DESC
),
climate_pivot AS (
    SELECT
        company_id,
        MAX(numeric_value) FILTER (WHERE field_id = 'climate_carbon_intensity')  AS waci_tco2e_per_eur_m,
        MAX(numeric_value) FILTER (WHERE field_id = 'financed_emissions_factor') AS financed_per_eur_m,
        MAX(numeric_value) FILTER (WHERE field_id = 'walk_score')                AS walk_score,
        MAX(numeric_value) FILTER (WHERE field_id = 'talk_score')                AS talk_score,
        MAX(numeric_value) FILTER (WHERE field_id = 'composite_risk_score')      AS composite_risk_score
    FROM latest_climate
    GROUP BY company_id
),
active_engagement AS (
    SELECT DISTINCT ON (company_uuid)
        company_uuid,
        engagement_id
    FROM stw_engagements
    WHERE company_uuid IS NOT NULL
      AND (
          case_status IN ('Active', 'Stalled')
          OR (case_status IS NULL AND lower(COALESCE(status, '')) IN ('open', 'stalled'))
      )
    ORDER BY
        company_uuid,
        updated_at DESC NULLS LAST,
        engagement_id DESC
)
SELECT
    hr.as_of                                                                                AS as_of,
    hr.company_id                                                                           AS company_id,
    co.name                                                                                 AS issuer_name,
    co.sector                                                                               AS sector,
    co.country                                                                              AS region,
    ROUND(COALESCE(hr.aggregated_eur, 0)::numeric, 2)                                       AS aggregated_eur,
    ROUND(COALESCE(hr.equity_eur, 0)::numeric, 2)                                           AS equity_eur,
    ROUND(COALESCE(hr.fixed_income_eur, 0)::numeric, 2)                                     AS fixed_income_eur,
    hr.portfolios_holding                                                                   AS portfolios_holding,
    hr.portfolio_ids                                                                        AS portfolio_ids,
    cp.waci_tco2e_per_eur_m                                                                 AS waci_tco2e_per_eur_m,
    ROUND(((COALESCE(hr.aggregated_eur, 0)::numeric / 1000000.0) * COALESCE(cp.financed_per_eur_m, 0))::numeric, 2)
                                                                                            AS financed_emissions_ktco2e,
    GREATEST(0::numeric, COALESCE(cp.talk_score, 0) - COALESCE(cp.walk_score, 0))           AS walk_talk_gap,
    cp.composite_risk_score                                                                 AS composite_risk_score,
    ae.engagement_id                                                                        AS active_engagement_id,
    (COALESCE(cp.composite_risk_score, 0) >= 72 AND ROUND(COALESCE(hr.aggregated_eur, 0)::numeric, 2) >= 105000000)
                                                                                            AS is_critical_hotspot
FROM holding_rollup hr
JOIN companies co ON co.id = hr.company_id
LEFT JOIN climate_pivot cp ON cp.company_id = hr.company_id
LEFT JOIN active_engagement ae ON ae.company_uuid = hr.company_id
"""

VIEWS = ("v_voice_layer_a_external", "v_voice_layer_a_internal_audit", "v_portfolio_issuer_risk_hotspots")


def upgrade() -> None:
    _extend_existing_tables()
    _create_new_tables()
    _link_objectives_to_new_tables()
    for fn_sql in TRIGGER_FUNCTIONS_SQL:
        _sql(fn_sql)
    for trigger, table, timing, function in TRIGGERS:
        _sql(f"CREATE TRIGGER {trigger}\n    {timing} ON {table}\n    FOR EACH ROW\n    EXECUTE FUNCTION {function}()")
    _seed_programmes()
    for view_sql in (VIEW_VOICE_LAYER_A_EXTERNAL_SQL, VIEW_VOICE_LAYER_A_INTERNAL_AUDIT_SQL,
                     VIEW_PORTFOLIO_ISSUER_RISK_HOTSPOTS_SQL):
        _sql(view_sql)


def downgrade() -> None:
    """Drops everything upgrade() added, without CASCADE; rows of the 8 existing tables stay."""
    for view in VIEWS:
        _sql(f"DROP VIEW {view}")
    for trigger, table, _, function in TRIGGERS:
        _sql(f"DROP TRIGGER {trigger} ON {table}")
        _sql(f"DROP FUNCTION {function}()")
    for table, name, _, target, _ in ADDED_FKS:
        if target.startswith("stw_programmes") or target.startswith("stw_objective_library"):
            _sql(f"ALTER TABLE {table} DROP CONSTRAINT {name}")
    for table in reversed(NEW_TABLES):
        op.drop_table(table)
    for name, _, _ in reversed(ADDED_INDEXES):
        _sql(f"DROP INDEX {name}")
    for table, name, _ in reversed(ADDED_CHECKS):
        _sql(f"ALTER TABLE {table} DROP CONSTRAINT {name}")
    for table, name, _, target, _ in reversed(ADDED_FKS):
        if not (target.startswith("stw_programmes") or target.startswith("stw_objective_library")):
            _sql(f"ALTER TABLE {table} DROP CONSTRAINT {name}")
    for table, column, _ in reversed(ADDED_COLUMNS):
        _sql(f'ALTER TABLE {table} DROP COLUMN "{column}"')
