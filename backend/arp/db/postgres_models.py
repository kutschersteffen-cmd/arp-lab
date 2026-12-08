"""SQLAlchemy ORM models for the Postgres tables outside the company foundation (that one is
arp/db/models.py, on the same `Base`): portfolios, securities, holdings and security resolutions
(arp/storage/postgres_portfolio_store.py), chunk embeddings (pgvector),
published facts/releases/events (arp/publish/facts.py) and the BI-published rows.

`legacy_companies` is the portfolio store's company table, keyed by universe id; it is not the
registry (`companies`). Tables that predate the registry keep their legacy keys (issuer_key/
issuer_scheme, universe id) and carry the registry company in `company_id` (`company_uuid` where
`company_id` already holds the universe id), set by the live writers and backfilled by `rekey_company_ids`
(arp/db/company_rekey.py).

Tables earlier versions wrote and no model defines any more (`company_records`,
`legacy_company_facts`, `document_registry`, `index_checkpoints`, `engagement_issues`,
`engagement_commitments`) are never dropped by this code:
`arp db import` reads `document_registry`. docs/INSTALLATION.md gives the manual DROP once
`arp db verify` is clean.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Computed,
    Date,
    DateTime,
    FetchedValue,
    Float,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    Numeric,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy import text as sql_text
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, TSVECTOR
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


def _company_ref(table: str, column: str = "company_id") -> Mapped[uuid.UUID | None]:
    """The registry company (`companies.id`) a legacy-keyed row belongs to. NULL until
    `rekey_company_ids` (`arp db init-postgres`) matches it."""
    return mapped_column(Uuid, ForeignKey("companies.id", name=f"fk_{table}_{column}"), nullable=True)


class PortfolioModel(Base):
    __tablename__ = "portfolios"

    portfolio_id: Mapped[str] = mapped_column(String, primary_key=True)
    name: Mapped[str] = mapped_column(String)
    tags: Mapped[list[str]] = mapped_column(ARRAY(String), default=list)


class CompanyModel(Base):
    __tablename__ = "legacy_companies"

    company_id: Mapped[str] = mapped_column(String, primary_key=True)
    name: Mapped[str] = mapped_column(String)
    ticker: Mapped[str | None] = mapped_column(String, nullable=True)
    website: Mapped[str | None] = mapped_column(String, nullable=True)
    cik: Mapped[str | None] = mapped_column(String, nullable=True)
    country: Mapped[str | None] = mapped_column(String, nullable=True)
    sector: Mapped[str | None] = mapped_column(String, nullable=True)
    isic_code: Mapped[str | None] = mapped_column(String, nullable=True)
    nace_code: Mapped[str | None] = mapped_column(String, nullable=True)
    nace_rev: Mapped[str | None] = mapped_column(String, nullable=True)
    gics_code: Mapped[str | None] = mapped_column(String, nullable=True)


class LinkRuleModel(Base):
    """Value-chain link rules (arp/research/value_chain/links.py), one per subject; parts hold EXIOBASE sector names or
    region + sector names, never node ids."""

    __tablename__ = "value_chain_link_rules"

    subject: Mapped[str] = mapped_column(String, primary_key=True)
    kind: Mapped[str] = mapped_column(String)
    parts: Mapped[list] = mapped_column(JSONB)
    set_by: Mapped[str] = mapped_column(String)
    set_at: Mapped[str] = mapped_column(String)


class SecurityModel(Base):
    __tablename__ = "securities"

    security_id: Mapped[str] = mapped_column(String, primary_key=True)
    isin: Mapped[str | None] = mapped_column(String, nullable=True)
    name: Mapped[str] = mapped_column(String)
    asset_class: Mapped[str] = mapped_column(String)
    currency: Mapped[str] = mapped_column(String)
    company_id: Mapped[str | None] = mapped_column(ForeignKey("legacy_companies.company_id"), nullable=True)
    # `company_id` above is the universe id (legacy_companies); this is the registry company.
    company_uuid: Mapped[uuid.UUID | None] = _company_ref("securities", "company_uuid")


class SecurityResolutionModel(Base):
    """No FK to `securities`/`companies` deliberately: entity resolution
    (arp/portfolio/entity_resolution.py) can run against a custodian
    feed's SecurityRef before or independently of that security ever
    being persisted via save_security, matching the file-based
    PortfolioStore's equivalent lack of referential-integrity enforcement
    -- an FK here would reject a legitimate resolution result."""

    __tablename__ = "security_resolutions"

    security_id: Mapped[str] = mapped_column(String, primary_key=True)
    company_id: Mapped[str | None] = mapped_column(String, nullable=True)
    confidence: Mapped[float] = mapped_column(Float)
    method: Mapped[str] = mapped_column(String)
    needs_review: Mapped[bool] = mapped_column(default=False)
    resolved_at: Mapped[str] = mapped_column(String)
    company_uuid: Mapped[uuid.UUID | None] = _company_ref("security_resolutions", "company_uuid")


class HoldingModel(Base):
    """One position: one security, held by one index or portfolio
    (`kind`; `portfolio_id` holds the holder id), as of one date.
    Immutable once written, matching arp/schemas/portfolio.py::Holding's
    own contract -- a correction is a new snapshot (new as_of_date or a
    superseding row), never an UPDATE of an existing one."""

    __tablename__ = "holdings"
    __table_args__ = (
        UniqueConstraint("kind", "portfolio_id", "security_id", "as_of_date", name="uq_holdings_kind_holder_security_date"),
        Index("ix_holdings_as_of_date_portfolio", "as_of_date", "portfolio_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    kind: Mapped[str] = mapped_column(String, default="portfolio", server_default="portfolio")
    # Holds Holding.holder_id (an index or a portfolio), so no FK to portfolios.
    portfolio_id: Mapped[str] = mapped_column(String)
    security_id: Mapped[str] = mapped_column(ForeignKey("securities.security_id"))
    as_of_date: Mapped[str] = mapped_column(String)
    isin: Mapped[str | None] = mapped_column(String, nullable=True)
    issuer_key: Mapped[str | None] = mapped_column(String, nullable=True)
    issuer_scheme: Mapped[str | None] = mapped_column(String, nullable=True)
    source: Mapped[str | None] = mapped_column(String, nullable=True)
    source_ref: Mapped[str | None] = mapped_column(String, nullable=True)
    currency: Mapped[str | None] = mapped_column(String, nullable=True)
    quantity: Mapped[float | None] = mapped_column(Float, nullable=True)
    price: Mapped[float | None] = mapped_column(Float, nullable=True)
    market_value: Mapped[float | None] = mapped_column(Float, nullable=True)
    fx_rate_to_eur: Mapped[float | None] = mapped_column(Float, nullable=True)
    market_value_eur: Mapped[float | None] = mapped_column(Float, nullable=True)
    shares: Mapped[float | None] = mapped_column(Float, nullable=True)
    free_float: Mapped[float | None] = mapped_column(Float, nullable=True)
    weight_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    company_id: Mapped[uuid.UUID | None] = _company_ref("holdings")


class ChunkEmbeddingModel(Base):
    """The chunk-embeddings cache (pgvector; arp/storage/postgres_embeddings.py, used by
    DocumentContentStore): keyed by chunk_id + embed_model, computed once and reused by every later
    run/field/activity that selects from this chunk. The vector is untyped, so each embed model's rows
    keep their own dimension (384 for MiniLM, 1024 for e5-large and bge-m3).
    """

    __tablename__ = "chunk_embeddings"

    chunk_id: Mapped[str] = mapped_column(String, primary_key=True)
    embed_model: Mapped[str] = mapped_column(String, primary_key=True)
    embedding = mapped_column(Vector())


class ReleaseModel(Base):
    """One publication of a source document for an issuer in a run (E17).
    `published_by` / `withdrawn_by` are internal user ids and never served."""

    __tablename__ = "releases"
    __table_args__ = (Index("ix_releases_doc", "doc_id"), Index("ix_releases_run", "run_id"))

    release_id: Mapped[str] = mapped_column(String, primary_key=True)
    doc_id: Mapped[str] = mapped_column(String)
    content_key: Mapped[str] = mapped_column(String)
    storage_uri: Mapped[str] = mapped_column(String)
    issuer_key: Mapped[str] = mapped_column(String)
    issuer_scheme: Mapped[str] = mapped_column(String)
    run_id: Mapped[str] = mapped_column(String)
    published_at: Mapped[str] = mapped_column(String)
    published_by: Mapped[str] = mapped_column(String)
    published_by_role: Mapped[str] = mapped_column(String)
    withdrawn_at: Mapped[str | None] = mapped_column(String, nullable=True)
    withdrawal_reason: Mapped[str | None] = mapped_column(String, nullable=True)
    withdrawn_by: Mapped[str | None] = mapped_column(String, nullable=True)
    company_id: Mapped[uuid.UUID | None] = _company_ref("releases")


class PublishedFactModel(Base):
    """Insert-only versioned published fact (E72): a change closes the
    current row (`valid_to`, `superseded_by`) and inserts the next version."""

    __tablename__ = "published_facts"
    __table_args__ = (
        UniqueConstraint(
            "issuer_key", "field_id", "period_end", "basis", "version", name="uq_published_facts_key_version"
        ),
        Index("ix_published_facts_current", "issuer_key", "field_id", "period_end", "basis", "valid_to"),
        Index("ix_published_facts_valid_from", "valid_from"),
        # Not unique: publishing joins one company's chains across issuer keys through it
        # (PublishStore.current), but chains published under two keys before that share version numbers.
        Index("ix_published_facts_company_key", "company_id", "field_id", "period_end", "basis"),
    )

    fact_id: Mapped[str] = mapped_column(String, primary_key=True)
    issuer_key: Mapped[str] = mapped_column(String)
    issuer_scheme: Mapped[str] = mapped_column(String)
    field_id: Mapped[str] = mapped_column(String)
    period_end: Mapped[str] = mapped_column(String)
    basis: Mapped[str] = mapped_column(String, default="")
    value: Mapped[object] = mapped_column(JSONB)
    unit: Mapped[str | None] = mapped_column(String, nullable=True)
    canonical_value: Mapped[float | None] = mapped_column(Float, nullable=True)
    canonical_unit: Mapped[str | None] = mapped_column(String, nullable=True)
    state: Mapped[str] = mapped_column(String)
    citation: Mapped[dict] = mapped_column(JSONB)
    source_run_id: Mapped[str] = mapped_column(String)
    observed_at: Mapped[str] = mapped_column(String)
    item_key: Mapped[str] = mapped_column(String)
    restated: Mapped[bool] = mapped_column(default=False)
    restated_by_doc_id: Mapped[str | None] = mapped_column(String, nullable=True)
    version: Mapped[int] = mapped_column()
    valid_from: Mapped[str] = mapped_column(String)
    valid_to: Mapped[str | None] = mapped_column(String, nullable=True)
    superseded_by: Mapped[str | None] = mapped_column(ForeignKey("published_facts.fact_id"), nullable=True)
    reconfirmed_at: Mapped[str | None] = mapped_column(String, nullable=True)
    release_id: Mapped[str] = mapped_column(ForeignKey("releases.release_id"))
    restored_from: Mapped[str | None] = mapped_column(String, nullable=True)
    company_id: Mapped[uuid.UUID | None] = _company_ref("published_facts")


class FactEventModel(Base):
    """Outbox of fact changes, ordered by the autoincrement `event_id`."""

    __tablename__ = "fact_events"
    __table_args__ = (Index("ix_fact_events_at", "at"),)

    event_id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    event_type: Mapped[str] = mapped_column(String)
    fact_id: Mapped[str] = mapped_column(String)
    issuer_key: Mapped[str] = mapped_column(String)
    field_id: Mapped[str] = mapped_column(String)
    period_end: Mapped[str] = mapped_column(String)
    basis: Mapped[str] = mapped_column(String)
    release_id: Mapped[str] = mapped_column(String)
    at: Mapped[str] = mapped_column(String)
    company_id: Mapped[uuid.UUID | None] = _company_ref("fact_events")


# Stewardship engagements and the vote ledger. Every table has `source` + `external_id` (unique
# together). `target_date` stays Text: the API and old files hold free-form ISO strings;
# every real timestamp is timestamptz.
STEWARDSHIP_TABLES = (
    "stw_companies",
    "stw_engagements",
    "stw_objectives",
    "stw_activities",
    "stw_commitments",
    "stw_contacts",
    "stw_transitions",
    "stw_events",
    "vote_meetings",
    "vote_items",
    "vote_decisions",
)


def _src() -> Mapped[str]:
    return mapped_column(Text, nullable=False, default="app")


def _ext() -> Mapped[str | None]:
    return mapped_column(Text, nullable=True)


def _ts() -> Mapped[datetime | None]:
    return mapped_column(DateTime(timezone=True), nullable=True)


def _text() -> Mapped[str | None]:
    return mapped_column(Text, nullable=True)


def _fk(table: str, column: str, nullable: bool = False) -> Mapped[str]:
    return mapped_column(Text, ForeignKey(f"{table}.{column}"), nullable=nullable)


def _src_unique(table: str) -> UniqueConstraint:
    return UniqueConstraint("source", "external_id", name=f"uq_{table}_source_external_id")


class StwCompanyModel(Base):
    __tablename__ = "stw_companies"
    __table_args__ = (
        _src_unique(__tablename__),
        Index("ix_stw_companies_company_uuid", "company_uuid"),
    )

    company_id: Mapped[str] = mapped_column(Text, primary_key=True)
    source: Mapped[str] = _src()
    external_id: Mapped[str | None] = _ext()
    name: Mapped[str | None] = _text()
    sector: Mapped[str | None] = _text()
    created_at: Mapped[datetime | None] = _ts()
    updated_at: Mapped[datetime | None] = _ts()
    company_uuid: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("companies.id", name="fk_stw_companies_company_uuid"), nullable=True)


class StwEngagementModel(Base):
    __tablename__ = "stw_engagements"
    __table_args__ = (
        _src_unique(__tablename__),
        Index("ix_stw_engagements_company_id", "company_id"),
        Index("ix_stw_engagements_company_uuid", "company_uuid"),
        Index("ix_stw_engagements_voice_eligible", "voice_eligible"),
    )

    engagement_id: Mapped[str] = mapped_column(Text, primary_key=True)
    source: Mapped[str] = _src()
    external_id: Mapped[str | None] = _ext()
    company_id: Mapped[str] = _fk("stw_companies", "company_id")
    theme: Mapped[str | None] = _text()
    fir_theme: Mapped[str | None] = _text()
    esg_pillars: Mapped[list[str]] = mapped_column(ARRAY(Text), default=list, server_default="{}")
    rationale: Mapped[str | None] = _text()
    engager_role: Mapped[str | None] = _text()
    started_at: Mapped[datetime | None] = _ts()
    status: Mapped[str | None] = _text()
    severity: Mapped[str | None] = _text()
    trigger_source: Mapped[str | None] = _text()
    source_detail: Mapped[str | None] = _text()
    milestone_stage: Mapped[str | None] = _text()
    escalation_stage: Mapped[str | None] = _text()
    tags: Mapped[list[str]] = mapped_column(ARRAY(Text), default=list, server_default="{}")
    planned_meeting_date: Mapped[date | None] = mapped_column(Date, nullable=True)  # spec stewardship-cockpit
    company_uuid: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("companies.id", name="fk_stw_engagements_company_uuid"), nullable=True)
    interaction_class: Mapped[str] = mapped_column(Text, server_default=sql_text("'Engagement'"))
    voice_eligible: Mapped[bool] = mapped_column(Boolean, Computed("interaction_class = 'Engagement'", persisted=True))
    selection_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    selection_rule_ref: Mapped[str | None] = mapped_column(Text, nullable=True)
    materiality_tier: Mapped[str | None] = mapped_column(Text, nullable=True)
    collaboration_mode: Mapped[str] = mapped_column(Text, server_default=sql_text("'Individual'"))
    coalition_name: Mapped[str | None] = mapped_column(Text, nullable=True)
    coalition_role: Mapped[str] = mapped_column(Text, server_default=sql_text("'N/A (Individual)'"))
    max_allowed_influence: Mapped[int] = mapped_column(
        SmallInteger,
        Computed(
            "CASE WHEN coalition_role = 'Passive Signatory' THEN 2 WHEN coalition_role = 'Active Participant' THEN 4 ELSE 5 END",
            persisted=True,
        ),
    )
    lead_engager: Mapped[str | None] = mapped_column(Text, nullable=True)
    pm_owner: Mapped[str | None] = mapped_column(Text, nullable=True)
    case_open_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    case_close_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    case_status: Mapped[str | None] = mapped_column(Text, nullable=True)
    schema_version: Mapped[str] = mapped_column(Text, server_default=sql_text("'1.0'"))
    extension_metadata: Mapped[dict] = mapped_column(JSONB, server_default=sql_text("'{}'::jsonb"))
    created_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, server_default=sql_text("now()"))
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, server_default=sql_text("now()"))


class StwObjectiveModel(Base):
    __tablename__ = "stw_objectives"
    __table_args__ = (
        _src_unique(__tablename__),
        Index("ix_stw_objectives_engagement_id", "engagement_id"),
        Index("ix_stw_objectives_programme_id", "programme_id"),
        Index("ix_stw_objectives_library_code", "library_code"),
    )

    objective_id: Mapped[str] = mapped_column(Text, primary_key=True)
    source: Mapped[str] = _src()
    external_id: Mapped[str | None] = _ext()
    engagement_id: Mapped[str] = _fk("stw_engagements", "engagement_id")
    description: Mapped[str | None] = _text()
    objective_type: Mapped[str | None] = _text()
    status: Mapped[str | None] = _text()
    result: Mapped[str | None] = _text()
    receptiveness: Mapped[str | None] = _text()
    escalated: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    follows_objective_id: Mapped[str | None] = _fk("stw_objectives", "objective_id", nullable=True)
    started_at: Mapped[datetime | None] = _ts()
    target_date: Mapped[str | None] = _text()
    closed_at: Mapped[datetime | None] = _ts()
    outcome: Mapped[str | None] = _text()
    influence_level: Mapped[str | None] = _text()
    influence_evidence: Mapped[str | None] = _text()
    evidence_url: Mapped[str | None] = _text()
    proof_statement: Mapped[str | None] = _text()
    programme_id: Mapped[str | None] = mapped_column(Text, ForeignKey("stw_programmes.programme_id", name="fk_stw_objectives_programme_id"), nullable=True)
    library_code: Mapped[str | None] = mapped_column(Text, ForeignKey("stw_objective_library.library_code", name="fk_stw_objectives_library_code"), nullable=True)
    esg_pillar: Mapped[str | None] = mapped_column(Text, nullable=True)
    esg_theme: Mapped[str | None] = mapped_column(Text, nullable=True)
    ambition_level: Mapped[str | None] = mapped_column(Text, nullable=True)
    house_expectation: Mapped[str] = mapped_column(Text, server_default=sql_text("''"))
    current_milestone: Mapped[str | None] = mapped_column(Text, nullable=True)
    current_performance: Mapped[str | None] = mapped_column(Text, nullable=True)
    milestone_progress_pct: Mapped[Decimal] = mapped_column(Numeric(5, 2), server_default=sql_text("0.00"))
    objective_status: Mapped[str | None] = mapped_column(Text, nullable=True)
    extension_metadata: Mapped[dict] = mapped_column(JSONB, server_default=sql_text("'{}'::jsonb"))
    created_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, server_default=sql_text("now()"))


class StwActivityModel(Base):
    __tablename__ = "stw_activities"
    __table_args__ = (
        _src_unique(__tablename__),
        Index("ix_stw_activities_engagement_id", "engagement_id"),
        Index("ix_stw_activities_objective_id", "objective_id"),
        Index("ix_stw_activities_e6_status", "e6_interaction_type", "workflow_status"),
    )

    activity_id: Mapped[str] = mapped_column(Text, primary_key=True)
    source: Mapped[str] = _src()
    external_id: Mapped[str | None] = _ext()
    engagement_id: Mapped[str] = _fk("stw_engagements", "engagement_id")
    objective_id: Mapped[str | None] = _fk("stw_objectives", "objective_id", nullable=True)
    occurred_at: Mapped[datetime | None] = _ts()
    type: Mapped[str] = mapped_column(Text, default="other", server_default="other")  # today's CorrespondenceEntry.type
    activity_type: Mapped[str | None] = _text()
    interaction_type: Mapped[str | None] = _text()
    is_initiation: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    summary: Mapped[str | None] = _text()
    doc_ref: Mapped[str | None] = _text()
    logged_by: Mapped[str | None] = _text()
    activity_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    channel: Mapped[str | None] = mapped_column(Text, nullable=True)
    company_counterparty_level: Mapped[str | None] = mapped_column(Text, nullable=True)
    participants: Mapped[str | None] = mapped_column(Text, nullable=True)
    company_receptiveness: Mapped[str | None] = mapped_column(Text, nullable=True)
    e6_interaction_type: Mapped[str] = mapped_column(Text, server_default=sql_text("'informational'"))
    workflow_status: Mapped[str] = mapped_column(Text, server_default=sql_text("'draft'"))
    approved_by: Mapped[str | None] = mapped_column(Text, nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    document_id: Mapped[str | None] = mapped_column(Text, ForeignKey("documents.doc_id", name="fk_stw_activities_document_id"), nullable=True)
    citation_ids: Mapped[list[str]] = mapped_column(ARRAY(Text), server_default=sql_text("'{}'::text[]"))
    provenance: Mapped[dict] = mapped_column(JSONB, server_default=sql_text("'{}'::jsonb"))
    extension_metadata: Mapped[dict] = mapped_column(JSONB, server_default=sql_text("'{}'::jsonb"))
    created_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, server_default=sql_text("now()"))


class StwCommitmentModel(Base):
    __tablename__ = "stw_commitments"
    __table_args__ = (_src_unique(__tablename__), Index("ix_stw_commitments_engagement_id", "engagement_id"))

    commitment_id: Mapped[str] = mapped_column(Text, primary_key=True)
    source: Mapped[str] = _src()
    external_id: Mapped[str | None] = _ext()
    engagement_id: Mapped[str] = _fk("stw_engagements", "engagement_id")
    objective_id: Mapped[str | None] = _fk("stw_objectives", "objective_id", nullable=True)
    text: Mapped[str] = mapped_column(Text)
    made_at: Mapped[datetime | None] = _ts()
    target_date: Mapped[str | None] = _text()
    recorded_by: Mapped[str | None] = _text()
    status: Mapped[str] = mapped_column(Text, default="open", server_default="open")
    validated_by: Mapped[str | None] = _text()
    validated_at: Mapped[datetime | None] = _ts()
    evidence: Mapped[str | None] = _text()
    proof_statement: Mapped[str | None] = _text()
    source_activity_id: Mapped[str | None] = mapped_column(
        Text, ForeignKey("stw_activities.activity_id", name="fk_stw_commitments_source_activity_id", ondelete="SET NULL"), nullable=True
    )
    watchdog_verdict: Mapped[str | None] = mapped_column(Text, nullable=True)
    verified_doc_id: Mapped[str | None] = mapped_column(Text, ForeignKey("documents.doc_id", name="fk_stw_commitments_verified_doc_id"), nullable=True)
    verified_xbrl_tag: Mapped[str | None] = mapped_column(Text, nullable=True)
    verified_by: Mapped[str | None] = mapped_column(Text, nullable=True)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    extension_metadata: Mapped[dict] = mapped_column(JSONB, server_default=sql_text("'{}'::jsonb"))


class StwContactModel(Base):
    __tablename__ = "stw_contacts"
    __table_args__ = (_src_unique(__tablename__), Index("ix_stw_contacts_company_id", "company_id"))

    contact_id: Mapped[str] = mapped_column(Text, primary_key=True)
    source: Mapped[str] = _src()
    external_id: Mapped[str | None] = _ext()
    company_id: Mapped[str] = _fk("stw_companies", "company_id")
    name: Mapped[str] = mapped_column(Text)
    role: Mapped[str | None] = _text()
    email: Mapped[str | None] = _text()
    phone: Mapped[str | None] = _text()
    last_contacted_at: Mapped[datetime | None] = _ts()


class StwTransitionModel(Base):
    __tablename__ = "stw_transitions"
    __table_args__ = (_src_unique(__tablename__), Index("ix_stw_transitions_engagement_id", "engagement_id"))

    transition_id: Mapped[str] = mapped_column(Text, primary_key=True)
    source: Mapped[str] = _src()
    external_id: Mapped[str | None] = _ext()
    engagement_id: Mapped[str] = _fk("stw_engagements", "engagement_id")
    kind: Mapped[str] = mapped_column(Text)  # milestone | escalation
    stage: Mapped[str | None] = _text()
    changed_at: Mapped[datetime | None] = _ts()
    decided_by: Mapped[str | None] = _text()
    reason: Mapped[str | None] = _text()


class StwEventModel(Base):
    __tablename__ = "stw_events"
    __table_args__ = (_src_unique(__tablename__), Index("ix_stw_events_company_id", "company_id"))

    event_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    source: Mapped[str] = _src()
    external_id: Mapped[str | None] = _ext()
    company_id: Mapped[str | None] = _text()  # no FK: the log outlives the company row
    event_type: Mapped[str] = mapped_column(Text)
    detail: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    at: Mapped[datetime | None] = _ts()


# Watch list (spec stewardship-commitment-loop). Kept out of STEWARDSHIP_TABLES, whose size a test pins.
WATCH_TABLES = ("stw_watch_topics", "stw_evidence_suggestions")


class StwWatchTopicModel(Base):
    __tablename__ = "stw_watch_topics"
    __table_args__ = (_src_unique(__tablename__), Index("ix_stw_watch_topics_engagement_id", "engagement_id"))

    topic_id: Mapped[str] = mapped_column(Text, primary_key=True)
    source: Mapped[str] = _src()
    external_id: Mapped[str | None] = _ext()
    engagement_id: Mapped[str] = _fk("stw_engagements", "engagement_id")
    question: Mapped[str] = mapped_column(Text)
    proof_statement: Mapped[str | None] = _text()
    target_date: Mapped[str | None] = _text()
    status: Mapped[str] = mapped_column(Text, default="open", server_default="open")
    created_by: Mapped[str | None] = _text()
    created_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), server_default=func.now())
    closed_by: Mapped[str | None] = _text()
    closed_at: Mapped[datetime | None] = _ts()


class StwEvidenceSuggestionModel(Base):
    __tablename__ = "stw_evidence_suggestions"
    __table_args__ = (
        _src_unique(__tablename__),
        Index("ix_stw_evidence_suggestions_company_id", "company_id"),
        Index(
            "uq_stw_evidence_suggestions_item_doc",
            "item_kind",
            "item_id",
            "doc_id",
            unique=True,
            postgresql_where=sql_text("kind = 'evidence'"),
        ),
        Index(
            "uq_stw_evidence_suggestions_activity_quote",
            "activity_id",
            "quote",
            unique=True,
            postgresql_where=sql_text("kind = 'new_commitment'"),
        ),
    )

    suggestion_id: Mapped[str] = mapped_column(Text, primary_key=True)
    source: Mapped[str] = _src()
    external_id: Mapped[str | None] = _ext()
    kind: Mapped[str] = mapped_column(Text)  # evidence | new_commitment
    company_id: Mapped[str] = _fk("stw_companies", "company_id")
    engagement_id: Mapped[str] = _fk("stw_engagements", "engagement_id")
    item_kind: Mapped[str | None] = _text()
    item_id: Mapped[str | None] = _text()
    activity_id: Mapped[str | None] = _fk("stw_activities", "activity_id", nullable=True)
    verdict: Mapped[str | None] = _text()
    text: Mapped[str | None] = _text()
    proof_statement: Mapped[str | None] = _text()
    target_date: Mapped[str | None] = _text()
    doc_id: Mapped[str | None] = _text()
    doc_type: Mapped[str | None] = _text()
    doc_title: Mapped[str | None] = _text()
    quote: Mapped[str] = mapped_column(Text)
    page: Mapped[int | None] = mapped_column(Integer, nullable=True)
    reason: Mapped[str | None] = _text()
    status: Mapped[str] = mapped_column(Text, default="pending", server_default="pending")
    created_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), server_default=func.now())
    decided_by: Mapped[str | None] = _text()
    decided_at: Mapped[datetime | None] = _ts()
    reject_reason: Mapped[str | None] = _text()
    created_commitment_id: Mapped[str | None] = _text()


# StewardIQ voice tables (Alembic 0004_stewardiq_voice): declared here so the ORM matches the database. 0004 stays the
# only place that creates them, with their CHECKs, triggers, views and server defaults; none of those are repeated here.
class StwProgrammeModel(Base):
    __tablename__ = "stw_programmes"

    programme_id: Mapped[str] = mapped_column(Text, primary_key=True)
    label: Mapped[str] = mapped_column(Text)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    fir_theme: Mapped[str | None] = mapped_column(Text, nullable=True)
    built_in: Mapped[bool] = mapped_column(Boolean)
    active: Mapped[bool] = mapped_column(Boolean)
    created_by: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    extension_metadata: Mapped[dict] = mapped_column(JSONB)


class StwObjectiveLibraryModel(Base):
    __tablename__ = "stw_objective_library"

    library_code: Mapped[str] = mapped_column(Text, primary_key=True)
    esg_pillar: Mapped[str] = mapped_column(Text)
    esg_theme: Mapped[str] = mapped_column(Text)
    default_ambition: Mapped[str] = mapped_column(Text)
    default_expectation: Mapped[str] = mapped_column(Text)
    linked_field_ids: Mapped[list[str]] = mapped_column(ARRAY(Text))
    active: Mapped[bool] = mapped_column(Boolean)
    extension_metadata: Mapped[dict] = mapped_column(JSONB)


class StwProgrammeExpectationModel(Base):
    __tablename__ = "stw_programme_expectations"
    __table_args__ = (
        Index("ix_stw_programme_expectations_field_id", "linked_field_id"),
        Index("ix_stw_programme_expectations_programme_id", "programme_id"),
    )

    expectation_id: Mapped[str] = mapped_column(Text, primary_key=True)
    programme_id: Mapped[str] = mapped_column(
        Text,
        ForeignKey("stw_programmes.programme_id", name="fk_stw_programme_expectations_programme_id"),
    )
    library_code: Mapped[str | None] = mapped_column(
        Text,
        ForeignKey("stw_objective_library.library_code", name="fk_stw_programme_expectations_library_code"),
        nullable=True,
    )
    title: Mapped[str] = mapped_column(Text)
    expectation_rule: Mapped[str] = mapped_column(Text)
    ambition_level: Mapped[str] = mapped_column(Text)
    extraction_schema_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    extraction_schema_version: Mapped[int | None] = mapped_column(Integer, nullable=True)
    linked_field_id: Mapped[str | None] = mapped_column(
        Text,
        ForeignKey("fields.field_id", name="fk_stw_programme_expectations_linked_field_id"),
        nullable=True,
    )
    display_order: Mapped[int] = mapped_column(SmallInteger)
    active: Mapped[bool] = mapped_column(Boolean)
    extension_metadata: Mapped[dict] = mapped_column(JSONB)


class StwProgrammeAssessmentModel(Base):
    __tablename__ = "stw_programme_assessments"
    __table_args__ = (
        Index("ix_stw_programme_assessments_company_exp", "company_uuid", "expectation_id", "assessed_at"),
        Index("ix_stw_programme_assessments_expectation_id", "expectation_id"),
    )

    assessment_id: Mapped[str] = mapped_column(Text, primary_key=True)
    company_uuid: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("companies.id", name="fk_stw_programme_assessments_company_uuid"),
    )
    expectation_id: Mapped[str] = mapped_column(
        Text,
        ForeignKey("stw_programme_expectations.expectation_id", name="fk_stw_programme_assessments_expectation_id"),
    )
    status: Mapped[str] = mapped_column(Text)
    source_kind: Mapped[str] = mapped_column(Text)
    observed_value: Mapped[str | None] = mapped_column(Text, nullable=True)
    assessment_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    extraction_run_id: Mapped[str | None] = mapped_column(
        Text,
        ForeignKey("runs.run_id", name="fk_stw_programme_assessments_run_id"),
        nullable=True,
    )
    source_document_id: Mapped[str | None] = mapped_column(
        Text,
        ForeignKey("documents.doc_id", name="fk_stw_programme_assessments_doc_id"),
        nullable=True,
    )
    citation_ids: Mapped[list[str]] = mapped_column(ARRAY(Text))
    assessed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    assessed_by: Mapped[str] = mapped_column(Text)
    extension_metadata: Mapped[dict] = mapped_column(JSONB)


class StwSectorMaterialRiskModel(Base):
    __tablename__ = "stw_sector_material_risks"
    __table_args__ = (
        Index("ix_stw_sector_material_risks_sector", "sector_code", "risk_pillar"),
    )

    sector_risk_id: Mapped[str] = mapped_column(Text, primary_key=True)
    sector_code: Mapped[str] = mapped_column(Text)
    risk_pillar: Mapped[str] = mapped_column(Text)
    risk_title: Mapped[str] = mapped_column(Text)
    materiality_level: Mapped[str] = mapped_column(Text)
    rationale: Mapped[str] = mapped_column(Text)
    linked_barrier_sector: Mapped[str | None] = mapped_column(Text, nullable=True)
    policy_version: Mapped[str] = mapped_column(Text)
    extension_metadata: Mapped[dict] = mapped_column(JSONB)


class StwEvidenceAssessmentModel(Base):
    __tablename__ = "stw_evidence_assessments"
    __table_args__ = (
        Index("ix_stw_evidence_assessments_engagement_id", "engagement_id"),
        Index("ix_stw_evidence_assessments_objective_latest", "objective_id", "assessment_date", "created_at"),
    )

    assessment_id: Mapped[str] = mapped_column(Text, primary_key=True)
    objective_id: Mapped[str] = mapped_column(
        Text,
        ForeignKey("stw_objectives.objective_id", name="fk_stw_evidence_assessments_objective_id", ondelete="CASCADE"),
    )
    engagement_id: Mapped[str] = mapped_column(
        Text,
        ForeignKey("stw_engagements.engagement_id", name="fk_stw_evidence_assessments_engagement_id", ondelete="CASCADE"),
    )
    assessment_date: Mapped[date] = mapped_column(Date)
    assessed_by: Mapped[str] = mapped_column(Text)
    investor_described_outputs: Mapped[str] = mapped_column(Text)
    company_acknowledgment: Mapped[str | None] = mapped_column(Text, nullable=True)
    verifiable_outcomes: Mapped[str] = mapped_column(Text)
    external_confounders: Mapped[str] = mapped_column(Text)
    supporting_artifact_ref: Mapped[str] = mapped_column(Text)
    grounded_document_id: Mapped[str | None] = mapped_column(
        Text,
        ForeignKey("documents.doc_id", name="fk_stw_evidence_assessments_doc_id"),
        nullable=True,
    )
    influence_level: Mapped[int] = mapped_column(SmallInteger)
    influence_rationale: Mapped[str] = mapped_column(Text)
    validation_required: Mapped[bool] = mapped_column(Boolean, Computed("influence_level >= 3", persisted=True))
    validation_status: Mapped[str] = mapped_column(Text)
    validator_name: Mapped[str | None] = mapped_column(Text, nullable=True)
    validation_date: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    validator_comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    extension_metadata: Mapped[dict] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class StwValidationEventModel(Base):
    __tablename__ = "stw_validation_events"
    __table_args__ = (
        Index("ix_stw_validation_events_assessment_id", "assessment_id", "occurred_at"),
    )

    event_id: Mapped[str] = mapped_column(Text, primary_key=True)
    assessment_id: Mapped[str] = mapped_column(
        Text,
        ForeignKey("stw_evidence_assessments.assessment_id", name="fk_stw_validation_events_assessment_id", ondelete="CASCADE"),
    )
    from_status: Mapped[str] = mapped_column(Text)
    to_status: Mapped[str] = mapped_column(Text)
    actor: Mapped[str] = mapped_column(Text)
    comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class StwObjectiveVoteLinkModel(Base):
    __tablename__ = "stw_objective_vote_links"
    __table_args__ = (
        Index("ix_stw_objective_vote_links_vote_item_id", "vote_item_id"),
    )

    objective_id: Mapped[str] = mapped_column(
        Text,
        ForeignKey("stw_objectives.objective_id", name="fk_stw_obj_vote_links_objective_id", ondelete="CASCADE"),
        primary_key=True,
    )
    vote_item_id: Mapped[str] = mapped_column(
        Text,
        ForeignKey("vote_items.item_id", name="fk_stw_obj_vote_links_item_id", ondelete="CASCADE"),
        primary_key=True,
    )
    link_type: Mapped[str] = mapped_column(Text)
    link_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class StwSelectionReviewModel(Base):
    __tablename__ = "stw_selection_reviews"
    __table_args__ = (
        _src_unique(__tablename__),
        Index("ix_stw_selection_reviews_company_uuid", "company_uuid"),
        Index("ix_stw_selection_reviews_cycle_scope", "cycle", "scope"),
        Index("ix_stw_selection_reviews_status", "review_status"),
    )

    review_id: Mapped[str] = mapped_column(Text, primary_key=True)
    source: Mapped[str] = mapped_column(Text)
    external_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    company_uuid: Mapped[uuid.UUID | None] = mapped_column(
        Uuid,
        ForeignKey("companies.id", name="fk_stw_selection_reviews_company_uuid"),
        nullable=True,
    )
    legacy_issuer_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    cycle: Mapped[str | None] = mapped_column(Text, nullable=True)
    scope: Mapped[str] = mapped_column(Text)
    review_type: Mapped[str] = mapped_column(Text)
    exposure_eur_snapshot: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    policy_version: Mapped[str] = mapped_column(Text)
    weights_version: Mapped[int | None] = mapped_column(Integer, nullable=True)
    interaction_class: Mapped[str] = mapped_column(Text)
    coalition_role: Mapped[str] = mapped_column(Text)
    capacity_impact_json: Mapped[dict] = mapped_column(JSONB)
    overlay_conflict_flags: Mapped[list] = mapped_column(JSONB)
    rationale_memo: Mapped[str] = mapped_column(Text)
    analyst_id: Mapped[str] = mapped_column(Text)
    four_eyes_required: Mapped[bool] = mapped_column(Boolean)
    ratified_by: Mapped[str | None] = mapped_column(Text, nullable=True)
    ratified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    review_status: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    extension_metadata: Mapped[dict] = mapped_column(JSONB)


class StwProgrammeLifecycleEventModel(Base):
    __tablename__ = "stw_programme_lifecycle_events"
    __table_args__ = (
        _src_unique(__tablename__),
        Index("ix_stw_lifecycle_company_prog", "company_uuid", "programme_id", "effective_at"),
        Index("ix_stw_lifecycle_review_id", "review_id"),
    )

    lifecycle_event_id: Mapped[str] = mapped_column(Text, primary_key=True)
    source: Mapped[str] = mapped_column(Text)
    external_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    review_id: Mapped[str | None] = mapped_column(
        Text,
        ForeignKey("stw_selection_reviews.review_id", name="fk_stw_lifecycle_review_id", ondelete="RESTRICT"),
        nullable=True,
    )
    company_uuid: Mapped[uuid.UUID | None] = mapped_column(
        Uuid,
        ForeignKey("companies.id", name="fk_stw_programme_lifecycle_events_company_uuid"),
        nullable=True,
    )
    legacy_issuer_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    company_name: Mapped[str | None] = mapped_column(Text, nullable=True)
    programme_id: Mapped[str] = mapped_column(
        Text,
        ForeignKey("stw_programmes.programme_id", name="fk_stw_lifecycle_programme_id"),
    )
    action: Mapped[str] = mapped_column(Text)
    exit_reason_code: Mapped[str | None] = mapped_column(Text, nullable=True)
    non_selection_rationale: Mapped[str | None] = mapped_column(Text, nullable=True)
    promoted_expectation_ids: Mapped[list[str]] = mapped_column(ARRAY(Text))
    citation_ids: Mapped[list[str]] = mapped_column(ARRAY(Text))
    actor_id: Mapped[str] = mapped_column(Text)
    validator_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    effective_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    extension_metadata: Mapped[dict] = mapped_column(JSONB)


class StwClientExceptionModel(Base):
    __tablename__ = "stw_client_exceptions"
    __table_args__ = (
        _src_unique(__tablename__),
        Index("ix_stw_client_exceptions_client_company", "client_id", "company_uuid"),
        Index("ix_stw_client_exceptions_engagement", "engagement_id"),
    )

    exception_id: Mapped[str] = mapped_column(Text, primary_key=True)
    source: Mapped[str] = mapped_column(Text)
    external_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    client_id: Mapped[str] = mapped_column(Text)
    client_name: Mapped[str | None] = mapped_column(Text, nullable=True)
    portfolio_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    company_uuid: Mapped[uuid.UUID | None] = mapped_column(
        Uuid,
        ForeignKey("companies.id", name="fk_stw_client_exceptions_company_uuid"),
        nullable=True,
    )
    legacy_company_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    engagement_id: Mapped[str | None] = mapped_column(
        Text,
        ForeignKey("stw_engagements.engagement_id", name="fk_stw_client_exceptions_engagement_id", ondelete="SET NULL"),
        nullable=True,
    )
    domain: Mapped[str | None] = mapped_column(Text, nullable=True)
    subject_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    kind: Mapped[str | None] = mapped_column(Text, nullable=True)
    detail: Mapped[dict] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(Text)
    exception_type: Mapped[str] = mapped_column(Text)
    theme: Mapped[str | None] = mapped_column(Text, nullable=True)
    decision: Mapped[str] = mapped_column(Text)
    rule_payload: Mapped[dict] = mapped_column(JSONB)
    note: Mapped[str] = mapped_column(Text)
    decided_by: Mapped[str | None] = mapped_column(Text, nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    extension_metadata: Mapped[dict] = mapped_column(JSONB)


class StwReportRunModel(Base):
    __tablename__ = "stw_report_runs"
    __table_args__ = (
        Index("ix_stw_report_runs_client_created", "client_id", "created_at"),
        Index("ix_stw_report_runs_layer", "report_layer", "created_at"),
    )

    report_run_id: Mapped[str] = mapped_column(Text, primary_key=True)
    report_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    client_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    portfolio_ids: Mapped[list[str]] = mapped_column(ARRAY(Text))
    period_start: Mapped[date | None] = mapped_column(Date, nullable=True)
    period_end: Mapped[date | None] = mapped_column(Date, nullable=True)
    as_of: Mapped[date | None] = mapped_column(Date, nullable=True)
    status: Mapped[str] = mapped_column(Text)
    report_layer: Mapped[str] = mapped_column(Text)
    framework: Mapped[str | None] = mapped_column(Text, nullable=True)
    audience: Mapped[str] = mapped_column(Text)
    anonymised: Mapped[bool] = mapped_column(Boolean)
    toggles_json: Mapped[dict] = mapped_column(JSONB)
    row_count: Mapped[int] = mapped_column(Integer)
    masked_l3_count: Mapped[int] = mapped_column(Integer)
    e8_style_status: Mapped[str] = mapped_column(Text)
    e8_style_flags: Mapped[dict] = mapped_column(JSONB)
    e8_cleared_by: Mapped[str | None] = mapped_column(Text, nullable=True)
    e8_cleared_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    e8_clearance_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    export_format: Mapped[str] = mapped_column(Text)
    artifact_uri: Mapped[str | None] = mapped_column(Text, nullable=True)
    content_sha256: Mapped[str | None] = mapped_column(Text, nullable=True)
    generated_by: Mapped[str] = mapped_column(Text)
    approved_by: Mapped[str | None] = mapped_column(Text, nullable=True)
    ratified_by: Mapped[str | None] = mapped_column(Text, nullable=True)
    ratified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    extension_metadata: Mapped[dict] = mapped_column(JSONB)


class VoteMeetingModel(Base):
    __tablename__ = "vote_meetings"
    __table_args__ = (
        _src_unique(__tablename__),
        Index("ix_vote_meetings_company_id", "company_id"),
        Index("ix_vote_meetings_company_uuid", "company_uuid"),
    )

    meeting_id: Mapped[str] = mapped_column(Text, primary_key=True)
    source: Mapped[str] = _src()
    external_id: Mapped[str | None] = _ext()
    company_id: Mapped[str | None] = _fk("stw_companies", "company_id", nullable=True)
    issuer_name: Mapped[str | None] = _text()
    isin: Mapped[str | None] = _text()
    cusip: Mapped[str | None] = _text()
    meeting_date: Mapped[datetime | None] = _ts()
    meeting_type: Mapped[str | None] = _text()
    company_uuid: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("companies.id", name="fk_vote_meetings_company_uuid"), nullable=True)
    source_accession: Mapped[str | None] = mapped_column(Text, nullable=True)


class VoteItemModel(Base):
    __tablename__ = "vote_items"
    __table_args__ = (
        _src_unique(__tablename__),
        Index("ix_vote_items_meeting_id", "meeting_id"),
        Index("ix_vote_items_company_uuid", "company_uuid"),
    )

    item_id: Mapped[str] = mapped_column(Text, primary_key=True)
    source: Mapped[str] = _src()
    external_id: Mapped[str | None] = _ext()
    meeting_id: Mapped[str] = _fk("vote_meetings", "meeting_id")
    item_number: Mapped[str | None] = _text()
    description: Mapped[str | None] = _text()
    categories: Mapped[list[str]] = mapped_column(ARRAY(Text), default=list, server_default="{}")
    proponent: Mapped[str | None] = _text()
    management_recommendation: Mapped[str | None] = _text()
    company_uuid: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("companies.id", name="fk_vote_items_company_uuid"), nullable=True)


class VoteDecisionModel(Base):
    __tablename__ = "vote_decisions"
    __table_args__ = (
        _src_unique(__tablename__),
        Index("ix_vote_decisions_item_id", "item_id"),
        Index("ix_vote_decisions_source_accession", "source_accession"),
    )

    decision_id: Mapped[str] = mapped_column(Text, primary_key=True)
    source: Mapped[str] = _src()
    external_id: Mapped[str | None] = _ext()
    item_id: Mapped[str] = _fk("vote_items", "item_id")
    vote: Mapped[str] = mapped_column(Text)
    vote_label: Mapped[str | None] = _text()
    against_management: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    shares_voted: Mapped[float | None] = mapped_column(Float, nullable=True)
    rationale: Mapped[str | None] = _text()
    decided_by: Mapped[str | None] = _text()
    decided_at: Mapped[datetime | None] = _ts()
    run_id: Mapped[str | None] = _text()
    company_uuid: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("companies.id", name="fk_vote_decisions_company_uuid"), nullable=True)
    for_against_management: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_accession: Mapped[str | None] = mapped_column(Text, nullable=True)


class SignalItemModel(Base):
    """The Theme Radar signal store (arp/emerging_themes/signal_store.py): every item an Emerging Themes
    scan fetched, once per content hash."""

    __tablename__ = "signal_items"

    content_hash: Mapped[str] = mapped_column(String, primary_key=True)
    source: Mapped[str] = mapped_column(String, nullable=False)
    source_type: Mapped[str] = mapped_column(String, nullable=False)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    url: Mapped[str] = mapped_column(Text, nullable=False)
    raw_entity_names: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    published_at_is_estimated: Mapped[bool] = mapped_column(Boolean, nullable=False)
    item_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class SignalScanModel(Base):
    """One recorded Emerging Themes scan (light or full), including Radar health metrics."""

    __tablename__ = "signal_scans"

    scan_id: Mapped[str] = mapped_column(String, primary_key=True)
    kind: Mapped[str] = mapped_column(String, nullable=False)
    run_id: Mapped[str | None] = mapped_column(String, nullable=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    finished_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    items_fetched: Mapped[dict[str, int]] = mapped_column(JSONB, nullable=False, default=dict)
    items_new: Mapped[dict[str, int]] = mapped_column(JSONB, nullable=False, default=dict)
    fetch_failures: Mapped[dict[str, int] | None] = mapped_column(
        JSONB, nullable=True, default=dict, server_default=sql_text("'{}'::jsonb")
    )
    lag_hours: Mapped[dict[str, float | None] | None] = mapped_column(
        JSONB, nullable=True, default=dict, server_default=sql_text("'{}'::jsonb")
    )
    unclustered_share: Mapped[float | None] = mapped_column(Float, nullable=True)


# Transition Intel workbench (arp/domains/transition/, spec transition-intel-workbench §4). Every table carries
# `project_id`. An overlay row holds the ratified `live` value (NULL: still bundled), the one open `proposed`
# value and the append-only `history` (D2, D4).


class AssessmentProjectModel(Base):
    __tablename__ = "assessment_projects"

    project_id: Mapped[str] = mapped_column(String, primary_key=True)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    theme: Mapped[str] = mapped_column(String, nullable=False)
    created_by: Mapped[str | None] = mapped_column(String, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


class ResearchSessionModel(Base):
    __tablename__ = "research_sessions"

    session_id: Mapped[str] = mapped_column(String, primary_key=True)
    project_id: Mapped[str] = mapped_column(String, nullable=False, index=True)
    payload: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


class ProjectBarrierCriterionModel(Base):
    __tablename__ = "project_barrier_criteria"

    project_id: Mapped[str] = mapped_column(String, primary_key=True)
    code: Mapped[str] = mapped_column(String, primary_key=True)
    live: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    proposed: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    history: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)


class BarrierCellAssessmentModel(Base):
    __tablename__ = "barrier_cell_assessments"

    project_id: Mapped[str] = mapped_column(String, primary_key=True)
    code: Mapped[str] = mapped_column(String, primary_key=True)
    region: Mapped[str] = mapped_column(String, primary_key=True)
    live: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    proposed: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    history: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)


class ProjectBenchmarkModel(Base):
    __tablename__ = "project_benchmarks"

    project_id: Mapped[str] = mapped_column(String, primary_key=True)
    sector: Mapped[str] = mapped_column(String, primary_key=True)
    live: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    proposed: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    history: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)


class ProjectIndicatorModel(Base):
    __tablename__ = "project_indicators"

    project_id: Mapped[str] = mapped_column(String, primary_key=True)
    indicator_id: Mapped[str] = mapped_column(String, primary_key=True)
    live: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    proposed: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    history: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)


class ScorecardModel(Base):
    """One version of a bottom-up scorecard; `status` is `draft` or `ratified` (D10)."""

    __tablename__ = "scorecards"

    scorecard_id: Mapped[str] = mapped_column(String, primary_key=True)
    version: Mapped[int] = mapped_column(Integer, primary_key=True)
    project_id: Mapped[str] = mapped_column(String, nullable=False, index=True)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String, nullable=False)
    indicator_rules_jsonb: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    groups_jsonb: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    conditional_functions_jsonb: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    rating_scale_jsonb: Mapped[dict | str] = mapped_column(JSONB, nullable=False)
    created_by: Mapped[str | None] = mapped_column(String, nullable=True)
    ratified_by: Mapped[str | None] = mapped_column(String, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


class AssessmentSnapshotModel(Base):
    __tablename__ = "assessment_snapshots"

    assessment_id: Mapped[str] = mapped_column(String, primary_key=True)
    project_id: Mapped[str] = mapped_column(String, nullable=False, index=True)
    scorecard_id: Mapped[str] = mapped_column(String, nullable=False)
    scorecard_version: Mapped[int] = mapped_column(Integer, nullable=False)
    payload: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


class AssessmentIssuerScoreModel(Base):
    __tablename__ = "assessment_issuer_scores"

    assessment_id: Mapped[str] = mapped_column(String, primary_key=True)
    issuer_ref: Mapped[str] = mapped_column(String, primary_key=True)
    project_id: Mapped[str] = mapped_column(String, nullable=False, index=True)
    payload: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    override: Mapped[dict | None] = mapped_column(JSONB, nullable=True)


class AssessmentHandoffModel(Base):
    __tablename__ = "assessment_handoffs"

    handoff_id: Mapped[str] = mapped_column(String, primary_key=True)
    project_id: Mapped[str] = mapped_column(String, nullable=False, index=True)
    assessment_id: Mapped[str] = mapped_column(String, nullable=False)
    kind: Mapped[str] = mapped_column(String, nullable=False)
    payload: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


class CustomArgusPresetModel(Base):
    __tablename__ = "custom_argus_presets"

    schema_id: Mapped[str] = mapped_column(String, primary_key=True)
    project_id: Mapped[str] = mapped_column(String, nullable=False, index=True)
    schema_jsonb: Mapped[dict] = mapped_column(JSONB, nullable=False)
    published_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


class CompanyInputModel(Base):
    """Analyst-entered company facts, indicator values and levers (D21); live on save."""

    __tablename__ = "company_inputs"

    project_id: Mapped[str] = mapped_column(String, primary_key=True)
    issuer_ref: Mapped[str] = mapped_column(String, primary_key=True)
    payload: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    updated_by: Mapped[str | None] = mapped_column(String, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


# Theme knowledge graph (arp/domains/rd_lab/theme_graph.py, spec theme-knowledge-graph, Alembic 0008_theme_graph):
# one graph per taxonomy version. Nodes, edges and knowledge entries share the provenance columns below.

_GRAPH_STATUSES = "status IN ('proposed', 'approved', 'rejected')"


class _GraphItemMixin:
    """What every node, edge and entry carries: sources, status, proposer, reviewer, methodology version, validity window."""

    sources: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    status: Mapped[str] = mapped_column(String, nullable=False)
    proposer: Mapped[dict] = mapped_column(JSONB, nullable=False)
    proposed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    reviewed_by: Mapped[str | None] = mapped_column(String, nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    review_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    methodology_version: Mapped[str] = mapped_column(String(40), nullable=False)
    effective_from: Mapped[date | None] = mapped_column(Date, nullable=True)
    effective_to: Mapped[date | None] = mapped_column(Date, nullable=True)


class ThemeGraphModel(Base):
    __tablename__ = "theme_graphs"

    taxonomy_id: Mapped[str] = mapped_column(String, primary_key=True)
    taxonomy_version: Mapped[int] = mapped_column(Integer, primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    created_by: Mapped[str] = mapped_column(String, nullable=False)
    copied_from_version: Mapped[int | None] = mapped_column(Integer, nullable=True)


class ThemeGraphNodeModel(_GraphItemMixin, Base):
    __tablename__ = "theme_graph_nodes"
    __table_args__ = (
        ForeignKeyConstraint(["taxonomy_id", "taxonomy_version"],
                             ["theme_graphs.taxonomy_id", "theme_graphs.taxonomy_version"]),
        Index("uq_theme_graph_nodes_activity", "taxonomy_id", "taxonomy_version", "activity_id", unique=True,
              postgresql_where=sql_text("activity_id IS NOT NULL AND status <> 'rejected'")),
        CheckConstraint(_GRAPH_STATUSES, name="ck_theme_graph_nodes_status"),
        CheckConstraint("kind IN ('Theme', 'SubTheme', 'BusinessActivity', 'ProductTechnology', 'InputMaterial', "
                        "'Application')", name="ck_theme_graph_nodes_kind"),
    )

    taxonomy_id: Mapped[str] = mapped_column(String, primary_key=True)
    taxonomy_version: Mapped[int] = mapped_column(Integer, primary_key=True)
    node_id: Mapped[str] = mapped_column(String, primary_key=True)
    kind: Mapped[str] = mapped_column(String, nullable=False)
    name: Mapped[str] = mapped_column(Text, nullable=False)  # the API caps proposals at 200; `init` copies taxonomy names as they are
    definition: Mapped[str] = mapped_column(Text, nullable=False, default="")
    synonyms: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    abbreviations: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    translations: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    industry_codes: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    external_ids: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    activity_id: Mapped[str | None] = mapped_column(String, nullable=True)


class ThemeGraphEdgeModel(_GraphItemMixin, Base):
    __tablename__ = "theme_graph_edges"
    __table_args__ = (
        ForeignKeyConstraint(["taxonomy_id", "taxonomy_version", "from_node_id"],
                             ["theme_graph_nodes.taxonomy_id", "theme_graph_nodes.taxonomy_version",
                              "theme_graph_nodes.node_id"]),
        ForeignKeyConstraint(["taxonomy_id", "taxonomy_version", "to_node_id"],
                             ["theme_graph_nodes.taxonomy_id", "theme_graph_nodes.taxonomy_version",
                              "theme_graph_nodes.node_id"]),
        UniqueConstraint("taxonomy_id", "taxonomy_version", "relation", "from_node_id", "to_node_id",
                         name="uq_theme_graph_edges_triple"),
        CheckConstraint(_GRAPH_STATUSES, name="ck_theme_graph_edges_status"),
    )

    taxonomy_id: Mapped[str] = mapped_column(String, primary_key=True)
    taxonomy_version: Mapped[int] = mapped_column(Integer, primary_key=True)
    edge_id: Mapped[str] = mapped_column(String, primary_key=True)
    relation: Mapped[str] = mapped_column(String, nullable=False)
    from_node_id: Mapped[str] = mapped_column(String, nullable=False)
    to_node_id: Mapped[str] = mapped_column(String, nullable=False)
    specificity: Mapped[str | None] = mapped_column(String, nullable=True)
    dependency: Mapped[str | None] = mapped_column(String, nullable=True)
    substitutability: Mapped[str | None] = mapped_column(String, nullable=True)
    geography: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)


class BomModel(Base):
    """One bill of materials of a `ProductTechnology` node of a theme graph (spec strata-electrolyser-pilot, slice 2)."""

    __tablename__ = "boms"
    __table_args__ = (
        ForeignKeyConstraint(["taxonomy_id", "taxonomy_version", "node_id"],
                             ["theme_graph_nodes.taxonomy_id", "theme_graph_nodes.taxonomy_version",
                              "theme_graph_nodes.node_id"]),
        UniqueConstraint("taxonomy_id", "taxonomy_version", "node_id", name="uq_boms_node"),
    )

    bom_id: Mapped[str] = mapped_column(String, primary_key=True)
    taxonomy_id: Mapped[str] = mapped_column(String, nullable=False)
    taxonomy_version: Mapped[int] = mapped_column(Integer, nullable=False)
    node_id: Mapped[str] = mapped_column(String, nullable=False)
    label: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    created_by: Mapped[str | None] = mapped_column(String, nullable=True)


class BomLineModel(Base):
    """One sourced number of a bill of materials: capex, a material quantity or a cost share, reviewed on its own."""

    __tablename__ = "bom_lines"
    __table_args__ = (
        UniqueConstraint("bom_id", "position", name="uq_bom_lines_position"),
        CheckConstraint("kind IN ('capex', 'material', 'cost_share')", name="ck_bom_lines_kind"),
        CheckConstraint("status IN ('proposed', 'approved', 'rejected')", name="ck_bom_lines_status"),
        CheckConstraint("low IS NOT NULL OR central IS NOT NULL OR high IS NOT NULL", name="ck_bom_lines_number"),
        CheckConstraint("(low IS NULL OR central IS NULL OR low <= central) AND "
                        "(central IS NULL OR high IS NULL OR central <= high) AND "
                        "(low IS NULL OR high IS NULL OR low <= high)", name="ck_bom_lines_order"),
    )

    line_id: Mapped[str] = mapped_column(String, primary_key=True)
    bom_id: Mapped[str] = mapped_column(ForeignKey("boms.bom_id"), nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    kind: Mapped[str] = mapped_column(String, nullable=False)
    component: Mapped[str | None] = mapped_column(Text, nullable=True)
    component_node_id: Mapped[str | None] = mapped_column(String, nullable=True)
    low: Mapped[Decimal | None] = mapped_column(Numeric, nullable=True)
    central: Mapped[Decimal | None] = mapped_column(Numeric, nullable=True)
    high: Mapped[Decimal | None] = mapped_column(Numeric, nullable=True)
    unit: Mapped[str] = mapped_column(Text, nullable=False)
    year: Mapped[int] = mapped_column(Integer, nullable=False)
    note: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    source: Mapped[dict] = mapped_column(JSONB, nullable=False)
    status: Mapped[str] = mapped_column(String, nullable=False, default="proposed", server_default="proposed")
    proposed_by: Mapped[str | None] = mapped_column(String, nullable=True)
    proposed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    reviewed_by: Mapped[str | None] = mapped_column(String, nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    review_reason: Mapped[str | None] = mapped_column(Text, nullable=True)


class PortfolioEventModel(Base):
    """One line of an append-only portfolio log (spec postgres-only-state, slice 3). `stream` is `alert` (scope_id =
    the alert scope), `governance`, `holdings_audit`, `news` or `risk_flag` (company_id); `payload` is the JSON object
    the file line held. Read back in `id` order, which is the order lines were appended."""

    __tablename__ = "portfolio_events"
    __table_args__ = (
        Index("ix_portfolio_events_scope", "stream", "scope_id", "id"),
        Index("ix_portfolio_events_company", "stream", "company_id", "id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    stream: Mapped[str] = mapped_column(Text, nullable=False)
    scope_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    company_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    payload: Mapped[dict] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


class HoldingsRevisionModel(Base):
    """A write-once corrected holdings list of one holder and date (`holdings` = the `Holding` objects)."""

    __tablename__ = "holdings_revisions"

    kind: Mapped[str] = mapped_column(Text, primary_key=True)
    holder_id: Mapped[str] = mapped_column(Text, primary_key=True)
    as_of_date: Mapped[str] = mapped_column(Text, primary_key=True)
    revision: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    holdings: Mapped[list] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


class PortfolioObservationModel(Base):
    """One appended data-point observation (`payload` = the JSON line the file held), read back in `id` order."""

    __tablename__ = "portfolio_observations"
    __table_args__ = (Index("ix_portfolio_observations_pair", "company_id", "field_id", "id"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    company_id: Mapped[str] = mapped_column(Text, nullable=False)
    field_id: Mapped[str] = mapped_column(Text, nullable=False)
    observed_at: Mapped[str] = mapped_column(Text, nullable=False)
    source: Mapped[str] = mapped_column(Text, nullable=False)
    payload: Mapped[dict] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


class ThemeKnowledgeEntryModel(_GraphItemMixin, Base):
    """A boundary case, metric pattern or reference company next to the graph (written from slice 3)."""

    __tablename__ = "theme_knowledge_entries"
    __table_args__ = (
        ForeignKeyConstraint(["taxonomy_id", "taxonomy_version"],
                             ["theme_graphs.taxonomy_id", "theme_graphs.taxonomy_version"]),
        ForeignKeyConstraint(["taxonomy_id", "taxonomy_version", "node_id"],
                             ["theme_graph_nodes.taxonomy_id", "theme_graph_nodes.taxonomy_version",
                              "theme_graph_nodes.node_id"]),
        CheckConstraint(_GRAPH_STATUSES, name="ck_theme_knowledge_entries_status"),
        CheckConstraint("kind IN ('boundary_case', 'metric_pattern', 'reference_company')",
                        name="ck_theme_knowledge_entries_kind"),
    )

    taxonomy_id: Mapped[str] = mapped_column(String, primary_key=True)
    taxonomy_version: Mapped[int] = mapped_column(Integer, primary_key=True)
    entry_id: Mapped[str] = mapped_column(String, primary_key=True)
    kind: Mapped[str] = mapped_column(String, nullable=False)
    node_id: Mapped[str | None] = mapped_column(String, nullable=True)
    body: Mapped[dict] = mapped_column(JSONB, nullable=False)


# Stored document index (arp/retrieval/index.py, spec central-evidence-pipeline slice 2, Alembic 0011_document_index):
# a document is cut into sections and chunks once. Sections belong to a parsed text (content_key + parser_version),
# chunks to a document, so two documents with the same bytes share their sections.


class DocumentSectionModel(Base):
    __tablename__ = "document_sections"
    __table_args__ = (
        UniqueConstraint("content_key", "parser_version", "ordinal", name="uq_document_sections_ordinal"),
        CheckConstraint("kind IN ('text', 'table')", name="ck_document_sections_kind"),
    )

    section_id: Mapped[str] = mapped_column(String, primary_key=True)  # sec_<content_key>_<parser_version>_<ordinal>
    content_key: Mapped[str] = mapped_column(String, nullable=False)
    parser_version: Mapped[str] = mapped_column(String, nullable=False)
    ordinal: Mapped[int] = mapped_column(Integer, nullable=False)
    heading: Mapped[str] = mapped_column(Text, nullable=False)
    heading_path: Mapped[list] = mapped_column(JSONB, nullable=False)
    role: Mapped[str] = mapped_column(Text, nullable=False)
    level: Mapped[int] = mapped_column(Integer, nullable=False)
    kind: Mapped[str] = mapped_column(String, nullable=False)
    char_start: Mapped[int] = mapped_column(Integer, nullable=False)
    char_end: Mapped[int] = mapped_column(Integer, nullable=False)
    page_start: Mapped[int] = mapped_column(Integer, nullable=False)
    page_end: Mapped[int] = mapped_column(Integer, nullable=False)


class DocumentChunkModel(Base):
    __tablename__ = "document_chunks"
    __table_args__ = (
        Index("ix_document_chunks_tsv", "tsv", postgresql_using="gin"),
        Index("ix_document_chunks_doc", "doc_id", "parser_version", "chunker_version"),
        Index("ix_document_chunks_company", "company_id"),
        Index("ix_document_chunks_section", "section_id"),
    )

    chunk_id: Mapped[str] = mapped_column(String, primary_key=True)
    doc_id: Mapped[str] = mapped_column(String, nullable=False)
    company_id: Mapped[str] = mapped_column(String, nullable=False)
    doc_type: Mapped[str] = mapped_column(String, nullable=False)
    content_key: Mapped[str] = mapped_column(String, nullable=False)
    parser_version: Mapped[str] = mapped_column(String, nullable=False)
    chunker_version: Mapped[str] = mapped_column(String, nullable=False)
    section_id: Mapped[str] = mapped_column(ForeignKey("document_sections.section_id"), nullable=False)
    char_start: Mapped[int] = mapped_column(Integer, nullable=False)
    char_end: Mapped[int] = mapped_column(Integer, nullable=False)
    page: Mapped[int] = mapped_column(Integer, nullable=False)
    token_count: Mapped[int] = mapped_column(Integer, nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    tsv = mapped_column(TSVECTOR, Computed("to_tsvector('simple', text)", persisted=True))


class SectionHitModel(Base):
    """Insert-only: one confirmed value's citation fell in this section (written from slice 6)."""

    __tablename__ = "section_hits"
    __table_args__ = (Index("ix_section_hits_field", "field_id", "doc_type", "role"),
                      Index("ix_section_hits_observation", "observation_id", "section_id"))

    hit_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    field_id: Mapped[str] = mapped_column(String, nullable=False)
    doc_type: Mapped[str] = mapped_column(String, nullable=False)
    role: Mapped[str] = mapped_column(Text, nullable=False)
    doc_id: Mapped[str] = mapped_column(String, nullable=False)
    section_id: Mapped[str] = mapped_column(String, nullable=False)
    observation_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


# The stw_* tables keep their defaults in the database. Without this the ORM would send NULL for a column it was not
# given, and Postgres would refuse it; with it the column is left out of the INSERT and the database default applies.
for _table in Base.metadata.tables.values():
    if _table.name.startswith(("stw_", "vote_")):
        for _column in _table.columns:
            if not (_column.nullable or _column.primary_key or _column.server_default or _column.default or _column.computed):
                _column.server_default = FetchedValue()
