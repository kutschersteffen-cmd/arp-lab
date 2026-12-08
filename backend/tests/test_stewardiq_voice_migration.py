"""stewardiq-voice-schema-design: the `unit` rows of slice 1 (Alembic revision `0004_stewardiq_voice`).

Each test that needs Postgres creates its own database on ARP_TEST_POSTGRES_DSN's server, so the shared test
database never sits at `0004` (D2). Skipped without ARP_TEST_POSTGRES_DSN, except the rows that need no database.
"""

from __future__ import annotations

import os
import subprocess
import sys
import uuid
from contextlib import contextmanager
from pathlib import Path

import pytest
from alembic import command
from sqlalchemy import create_engine, make_url, pool, text
from sqlalchemy.exc import IntegrityError
from typer.testing import CliRunner

DSN = os.environ.get("ARP_TEST_POSTGRES_DSN")
needs_pg = pytest.mark.skipif(not DSN, reason="ARP_TEST_POSTGRES_DSN not set -- opt-in Postgres integration test")
BACKEND = Path(__file__).resolve().parents[1]
REPO = BACKEND.parent
HEAD = "0004_stewardiq_voice"  # the revision this spec adds; later revisions chain on it
SEM = "0005_transition_workbench"
NEW_TABLES = (
    "stw_programmes", "stw_objective_library", "stw_programme_expectations", "stw_programme_assessments",
    "stw_sector_material_risks", "stw_evidence_assessments", "stw_validation_events", "stw_objective_vote_links",
    "stw_selection_reviews", "stw_programme_lifecycle_events", "stw_client_exceptions", "stw_report_runs",
)
EXTENDED_TABLES = (
    "stw_companies", "stw_engagements", "stw_objectives", "stw_activities", "stw_commitments",
    "vote_meetings", "vote_items", "vote_decisions",
)
VIEWS = ("v_voice_layer_a_external", "v_voice_layer_a_internal_audit", "v_portfolio_issuer_risk_hotspots")
FUNCTIONS = (
    "enforce_stw_evidence_role_cap", "enforce_stw_engagement_role_cap_downgrade",
    "enforce_stw_objective_engagement_reparent",
)
TRIGGERS = (
    "trg_stw_evidence_role_cap", "trg_stw_engagement_role_cap_downgrade", "trg_stw_objective_engagement_reparent",
)
COLUMNS_SQL = (
    "SELECT column_name, data_type, is_nullable, column_default, is_generated FROM information_schema.columns "
    "WHERE table_schema = current_schema() AND table_name = :t ORDER BY ordinal_position"
)

NEW_TABLE_COLUMNS = {  # AC-6: (column_name, data_type, is_nullable, column_default, is_generated)
    "stw_programmes": [
        ('programme_id', 'text', 'NO', None, 'NEVER'),
        ('label', 'text', 'NO', None, 'NEVER'),
        ('description', 'text', 'YES', None, 'NEVER'),
        ('fir_theme', 'text', 'YES', None, 'NEVER'),
        ('built_in', 'boolean', 'NO', 'false', 'NEVER'),
        ('active', 'boolean', 'NO', 'true', 'NEVER'),
        ('created_by', 'text', 'YES', None, 'NEVER'),
        ('created_at', 'timestamp with time zone', 'NO', 'now()', 'NEVER'),
        ('extension_metadata', 'jsonb', 'NO', "'{}'::jsonb", 'NEVER'),
    ],
    "stw_objective_library": [
        ('library_code', 'text', 'NO', None, 'NEVER'),
        ('esg_pillar', 'text', 'NO', None, 'NEVER'),
        ('esg_theme', 'text', 'NO', None, 'NEVER'),
        ('default_ambition', 'text', 'NO', None, 'NEVER'),
        ('default_expectation', 'text', 'NO', None, 'NEVER'),
        ('linked_field_ids', 'ARRAY', 'NO', "'{}'::text[]", 'NEVER'),
        ('active', 'boolean', 'NO', 'true', 'NEVER'),
        ('extension_metadata', 'jsonb', 'NO', "'{}'::jsonb", 'NEVER'),
    ],
    "stw_programme_expectations": [
        ('expectation_id', 'text', 'NO', None, 'NEVER'),
        ('programme_id', 'text', 'NO', None, 'NEVER'),
        ('library_code', 'text', 'YES', None, 'NEVER'),
        ('title', 'text', 'NO', None, 'NEVER'),
        ('expectation_rule', 'text', 'NO', None, 'NEVER'),
        ('ambition_level', 'text', 'NO', "'Operational'::text", 'NEVER'),
        ('extraction_schema_id', 'text', 'YES', None, 'NEVER'),
        ('extraction_schema_version', 'integer', 'YES', None, 'NEVER'),
        ('linked_field_id', 'text', 'YES', None, 'NEVER'),
        ('display_order', 'smallint', 'NO', '1', 'NEVER'),
        ('active', 'boolean', 'NO', 'true', 'NEVER'),
        ('extension_metadata', 'jsonb', 'NO', "'{}'::jsonb", 'NEVER'),
    ],
    "stw_programme_assessments": [
        ('assessment_id', 'text', 'NO', None, 'NEVER'),
        ('company_uuid', 'uuid', 'NO', None, 'NEVER'),
        ('expectation_id', 'text', 'NO', None, 'NEVER'),
        ('status', 'text', 'NO', None, 'NEVER'),
        ('source_kind', 'text', 'NO', "'EXTRACTION'::text", 'NEVER'),
        ('observed_value', 'text', 'YES', None, 'NEVER'),
        ('assessment_summary', 'text', 'YES', None, 'NEVER'),
        ('extraction_run_id', 'text', 'YES', None, 'NEVER'),
        ('source_document_id', 'text', 'YES', None, 'NEVER'),
        ('citation_ids', 'ARRAY', 'NO', "'{}'::text[]", 'NEVER'),
        ('assessed_at', 'timestamp with time zone', 'NO', 'now()', 'NEVER'),
        ('assessed_by', 'text', 'NO', None, 'NEVER'),
        ('extension_metadata', 'jsonb', 'NO', "'{}'::jsonb", 'NEVER'),
    ],
    "stw_sector_material_risks": [
        ('sector_risk_id', 'text', 'NO', None, 'NEVER'),
        ('sector_code', 'text', 'NO', None, 'NEVER'),
        ('risk_pillar', 'text', 'NO', None, 'NEVER'),
        ('risk_title', 'text', 'NO', None, 'NEVER'),
        ('materiality_level', 'text', 'NO', None, 'NEVER'),
        ('rationale', 'text', 'NO', None, 'NEVER'),
        ('linked_barrier_sector', 'text', 'YES', None, 'NEVER'),
        ('policy_version', 'text', 'NO', "'v1'::text", 'NEVER'),
        ('extension_metadata', 'jsonb', 'NO', "'{}'::jsonb", 'NEVER'),
    ],
    "stw_evidence_assessments": [
        ('assessment_id', 'text', 'NO', None, 'NEVER'),
        ('objective_id', 'text', 'NO', None, 'NEVER'),
        ('engagement_id', 'text', 'NO', None, 'NEVER'),
        ('assessment_date', 'date', 'NO', None, 'NEVER'),
        ('assessed_by', 'text', 'NO', None, 'NEVER'),
        ('investor_described_outputs', 'text', 'NO', None, 'NEVER'),
        ('company_acknowledgment', 'text', 'YES', None, 'NEVER'),
        ('verifiable_outcomes', 'text', 'NO', None, 'NEVER'),
        ('external_confounders', 'text', 'NO', "''::text", 'NEVER'),
        ('supporting_artifact_ref', 'text', 'NO', None, 'NEVER'),
        ('grounded_document_id', 'text', 'YES', None, 'NEVER'),
        ('influence_level', 'smallint', 'NO', None, 'NEVER'),
        ('influence_rationale', 'text', 'NO', None, 'NEVER'),
        ('validation_required', 'boolean', 'NO', None, 'ALWAYS'),
        ('validation_status', 'text', 'NO', "'Pending Review'::text", 'NEVER'),
        ('validator_name', 'text', 'YES', None, 'NEVER'),
        ('validation_date', 'timestamp with time zone', 'YES', None, 'NEVER'),
        ('validator_comment', 'text', 'YES', None, 'NEVER'),
        ('extension_metadata', 'jsonb', 'NO', "'{}'::jsonb", 'NEVER'),
        ('created_at', 'timestamp with time zone', 'NO', 'now()', 'NEVER'),
    ],
    "stw_validation_events": [
        ('event_id', 'text', 'NO', None, 'NEVER'),
        ('assessment_id', 'text', 'NO', None, 'NEVER'),
        ('from_status', 'text', 'NO', None, 'NEVER'),
        ('to_status', 'text', 'NO', None, 'NEVER'),
        ('actor', 'text', 'NO', None, 'NEVER'),
        ('comment', 'text', 'YES', None, 'NEVER'),
        ('occurred_at', 'timestamp with time zone', 'NO', 'now()', 'NEVER'),
    ],
    "stw_objective_vote_links": [
        ('objective_id', 'text', 'NO', None, 'NEVER'),
        ('vote_item_id', 'text', 'NO', None, 'NEVER'),
        ('link_type', 'text', 'NO', None, 'NEVER'),
        ('link_note', 'text', 'YES', None, 'NEVER'),
        ('created_at', 'timestamp with time zone', 'NO', 'now()', 'NEVER'),
    ],
    "stw_selection_reviews": [
        ('review_id', 'text', 'NO', None, 'NEVER'),
        ('source', 'text', 'NO', "'app'::text", 'NEVER'),
        ('external_id', 'text', 'YES', None, 'NEVER'),
        ('company_uuid', 'uuid', 'YES', None, 'NEVER'),
        ('legacy_issuer_id', 'text', 'YES', None, 'NEVER'),
        ('cycle', 'text', 'YES', None, 'NEVER'),
        ('scope', 'text', 'NO', "'house'::text", 'NEVER'),
        ('review_type', 'text', 'NO', "'initial_inclusion'::text", 'NEVER'),
        ('exposure_eur_snapshot', 'numeric', 'NO', '0.00', 'NEVER'),
        ('policy_version', 'text', 'NO', "'v0'::text", 'NEVER'),
        ('weights_version', 'integer', 'YES', None, 'NEVER'),
        ('interaction_class', 'text', 'NO', "'Engagement'::text", 'NEVER'),
        ('coalition_role', 'text', 'NO', "'N/A (Individual)'::text", 'NEVER'),
        ('capacity_impact_json', 'jsonb', 'NO', "'{}'::jsonb", 'NEVER'),
        ('overlay_conflict_flags', 'jsonb', 'NO', "'[]'::jsonb", 'NEVER'),
        ('rationale_memo', 'text', 'NO', "''::text", 'NEVER'),
        ('analyst_id', 'text', 'NO', None, 'NEVER'),
        ('four_eyes_required', 'boolean', 'NO', 'false', 'NEVER'),
        ('ratified_by', 'text', 'YES', None, 'NEVER'),
        ('ratified_at', 'timestamp with time zone', 'YES', None, 'NEVER'),
        ('review_status', 'text', 'NO', "'Draft'::text", 'NEVER'),
        ('created_at', 'timestamp with time zone', 'NO', 'now()', 'NEVER'),
        ('extension_metadata', 'jsonb', 'NO', "'{}'::jsonb", 'NEVER'),
    ],
    "stw_programme_lifecycle_events": [
        ('lifecycle_event_id', 'text', 'NO', None, 'NEVER'),
        ('source', 'text', 'NO', "'app'::text", 'NEVER'),
        ('external_id', 'text', 'YES', None, 'NEVER'),
        ('review_id', 'text', 'YES', None, 'NEVER'),
        ('company_uuid', 'uuid', 'YES', None, 'NEVER'),
        ('legacy_issuer_id', 'text', 'YES', None, 'NEVER'),
        ('company_name', 'text', 'YES', None, 'NEVER'),
        ('programme_id', 'text', 'NO', None, 'NEVER'),
        ('action', 'text', 'NO', None, 'NEVER'),
        ('exit_reason_code', 'text', 'YES', None, 'NEVER'),
        ('non_selection_rationale', 'text', 'YES', None, 'NEVER'),
        ('promoted_expectation_ids', 'ARRAY', 'NO', "'{}'::text[]", 'NEVER'),
        ('citation_ids', 'ARRAY', 'NO', "'{}'::text[]", 'NEVER'),
        ('actor_id', 'text', 'NO', None, 'NEVER'),
        ('validator_id', 'text', 'YES', None, 'NEVER'),
        ('effective_at', 'timestamp with time zone', 'NO', 'now()', 'NEVER'),
        ('extension_metadata', 'jsonb', 'NO', "'{}'::jsonb", 'NEVER'),
    ],
    "stw_client_exceptions": [
        ('exception_id', 'text', 'NO', None, 'NEVER'),
        ('source', 'text', 'NO', "'app'::text", 'NEVER'),
        ('external_id', 'text', 'YES', None, 'NEVER'),
        ('client_id', 'text', 'NO', None, 'NEVER'),
        ('client_name', 'text', 'YES', None, 'NEVER'),
        ('portfolio_id', 'text', 'YES', None, 'NEVER'),
        ('company_uuid', 'uuid', 'YES', None, 'NEVER'),
        ('legacy_company_id', 'text', 'YES', None, 'NEVER'),
        ('engagement_id', 'text', 'YES', None, 'NEVER'),
        ('domain', 'text', 'YES', None, 'NEVER'),
        ('subject_id', 'text', 'YES', None, 'NEVER'),
        ('kind', 'text', 'YES', None, 'NEVER'),
        ('detail', 'jsonb', 'NO', "'{}'::jsonb", 'NEVER'),
        ('status', 'text', 'NO', "'open'::text", 'NEVER'),
        ('exception_type', 'text', 'NO', None, 'NEVER'),
        ('theme', 'text', 'YES', None, 'NEVER'),
        ('decision', 'text', 'NO', "'pending'::text", 'NEVER'),
        ('rule_payload', 'jsonb', 'NO', "'{}'::jsonb", 'NEVER'),
        ('note', 'text', 'NO', "''::text", 'NEVER'),
        ('decided_by', 'text', 'YES', None, 'NEVER'),
        ('decided_at', 'timestamp with time zone', 'YES', None, 'NEVER'),
        ('created_at', 'timestamp with time zone', 'NO', 'now()', 'NEVER'),
        ('extension_metadata', 'jsonb', 'NO', "'{}'::jsonb", 'NEVER'),
    ],
    "stw_report_runs": [
        ('report_run_id', 'text', 'NO', "('rep_'::text || substr(md5(((random())::text || (clock_timestamp())::text)), 1, 12))", 'NEVER'),
        ('report_id', 'text', 'YES', None, 'NEVER'),
        ('client_id', 'text', 'YES', None, 'NEVER'),
        ('portfolio_ids', 'ARRAY', 'NO', "'{}'::text[]", 'NEVER'),
        ('period_start', 'date', 'YES', None, 'NEVER'),
        ('period_end', 'date', 'YES', None, 'NEVER'),
        ('as_of', 'date', 'YES', None, 'NEVER'),
        ('status', 'text', 'NO', "'draft'::text", 'NEVER'),
        ('report_layer', 'text', 'NO', "'layer_a_external'::text", 'NEVER'),
        ('framework', 'text', 'YES', None, 'NEVER'),
        ('audience', 'text', 'NO', "'external'::text", 'NEVER'),
        ('anonymised', 'boolean', 'NO', 'false', 'NEVER'),
        ('toggles_json', 'jsonb', 'NO', "'{}'::jsonb", 'NEVER'),
        ('row_count', 'integer', 'NO', '0', 'NEVER'),
        ('masked_l3_count', 'integer', 'NO', '0', 'NEVER'),
        ('e8_style_status', 'text', 'NO', "'not_applicable'::text", 'NEVER'),
        ('e8_style_flags', 'jsonb', 'NO', "'[]'::jsonb", 'NEVER'),
        ('e8_cleared_by', 'text', 'YES', None, 'NEVER'),
        ('e8_cleared_at', 'timestamp with time zone', 'YES', None, 'NEVER'),
        ('e8_clearance_note', 'text', 'YES', None, 'NEVER'),
        ('export_format', 'text', 'NO', "'json'::text", 'NEVER'),
        ('artifact_uri', 'text', 'YES', None, 'NEVER'),
        ('content_sha256', 'text', 'YES', None, 'NEVER'),
        ('generated_by', 'text', 'NO', "'system'::text", 'NEVER'),
        ('approved_by', 'text', 'YES', None, 'NEVER'),
        ('ratified_by', 'text', 'YES', None, 'NEVER'),
        ('ratified_at', 'timestamp with time zone', 'YES', None, 'NEVER'),
        ('created_at', 'timestamp with time zone', 'NO', 'now()', 'NEVER'),
        ('extension_metadata', 'jsonb', 'NO', "'{}'::jsonb", 'NEVER'),
    ],
}
ADDED_TABLE_COLUMNS = {  # AC-7: appended after each table's 0003 columns, same tuple shape
    "stw_companies": [
        ('company_uuid', 'uuid', 'YES', None, 'NEVER'),
    ],
    "stw_engagements": [
        ('company_uuid', 'uuid', 'YES', None, 'NEVER'),
        ('interaction_class', 'text', 'NO', "'Engagement'::text", 'NEVER'),
        ('voice_eligible', 'boolean', 'NO', None, 'ALWAYS'),
        ('selection_date', 'date', 'YES', None, 'NEVER'),
        ('selection_rule_ref', 'text', 'YES', None, 'NEVER'),
        ('materiality_tier', 'text', 'YES', None, 'NEVER'),
        ('collaboration_mode', 'text', 'NO', "'Individual'::text", 'NEVER'),
        ('coalition_name', 'text', 'YES', None, 'NEVER'),
        ('coalition_role', 'text', 'NO', "'N/A (Individual)'::text", 'NEVER'),
        ('max_allowed_influence', 'smallint', 'NO', None, 'ALWAYS'),
        ('lead_engager', 'text', 'YES', None, 'NEVER'),
        ('pm_owner', 'text', 'YES', None, 'NEVER'),
        ('case_open_date', 'date', 'YES', None, 'NEVER'),
        ('case_close_date', 'date', 'YES', None, 'NEVER'),
        ('case_status', 'text', 'YES', None, 'NEVER'),
        ('schema_version', 'text', 'NO', "'1.0'::text", 'NEVER'),
        ('extension_metadata', 'jsonb', 'NO', "'{}'::jsonb", 'NEVER'),
        ('created_at', 'timestamp with time zone', 'YES', 'now()', 'NEVER'),
        ('updated_at', 'timestamp with time zone', 'YES', 'now()', 'NEVER'),
    ],
    "stw_objectives": [
        ('programme_id', 'text', 'YES', None, 'NEVER'),
        ('library_code', 'text', 'YES', None, 'NEVER'),
        ('esg_pillar', 'text', 'YES', None, 'NEVER'),
        ('esg_theme', 'text', 'YES', None, 'NEVER'),
        ('ambition_level', 'text', 'YES', None, 'NEVER'),
        ('house_expectation', 'text', 'NO', "''::text", 'NEVER'),
        ('current_milestone', 'text', 'YES', None, 'NEVER'),
        ('current_performance', 'text', 'YES', None, 'NEVER'),
        ('milestone_progress_pct', 'numeric', 'NO', '0.00', 'NEVER'),
        ('objective_status', 'text', 'YES', None, 'NEVER'),
        ('extension_metadata', 'jsonb', 'NO', "'{}'::jsonb", 'NEVER'),
        ('created_at', 'timestamp with time zone', 'YES', 'now()', 'NEVER'),
    ],
    "stw_activities": [
        ('activity_date', 'date', 'YES', None, 'NEVER'),
        ('channel', 'text', 'YES', None, 'NEVER'),
        ('company_counterparty_level', 'text', 'YES', None, 'NEVER'),
        ('participants', 'text', 'YES', None, 'NEVER'),
        ('company_receptiveness', 'text', 'YES', None, 'NEVER'),
        ('e6_interaction_type', 'text', 'NO', "'informational'::text", 'NEVER'),
        ('workflow_status', 'text', 'NO', "'draft'::text", 'NEVER'),
        ('approved_by', 'text', 'YES', None, 'NEVER'),
        ('approved_at', 'timestamp with time zone', 'YES', None, 'NEVER'),
        ('document_id', 'text', 'YES', None, 'NEVER'),
        ('citation_ids', 'ARRAY', 'NO', "'{}'::text[]", 'NEVER'),
        ('provenance', 'jsonb', 'NO', "'{}'::jsonb", 'NEVER'),
        ('extension_metadata', 'jsonb', 'NO', "'{}'::jsonb", 'NEVER'),
        ('created_at', 'timestamp with time zone', 'YES', 'now()', 'NEVER'),
    ],
    "stw_commitments": [
        ('source_activity_id', 'text', 'YES', None, 'NEVER'),
        ('watchdog_verdict', 'text', 'YES', None, 'NEVER'),
        ('verified_doc_id', 'text', 'YES', None, 'NEVER'),
        ('verified_xbrl_tag', 'text', 'YES', None, 'NEVER'),
        ('verified_by', 'text', 'YES', None, 'NEVER'),
        ('verified_at', 'timestamp with time zone', 'YES', None, 'NEVER'),
        ('extension_metadata', 'jsonb', 'NO', "'{}'::jsonb", 'NEVER'),
    ],
    "vote_meetings": [
        ('company_uuid', 'uuid', 'YES', None, 'NEVER'),
        ('source_accession', 'text', 'YES', None, 'NEVER'),
    ],
    "vote_items": [
        ('company_uuid', 'uuid', 'YES', None, 'NEVER'),
    ],
    "vote_decisions": [
        ('company_uuid', 'uuid', 'YES', None, 'NEVER'),
        ('for_against_management', 'text', 'YES', None, 'NEVER'),
        ('source_accession', 'text', 'YES', None, 'NEVER'),
    ],
}


def _latest_head() -> str:
    """The head of the revision chain: this revision's spec fixes `0004`, later specs chain more revisions on it."""
    from alembic.script import ScriptDirectory

    from arp.db.migrations import alembic_config

    return ScriptDirectory.from_config(alembic_config("postgresql+psycopg://u:p@127.0.0.1:1/none")).get_current_head()


@contextmanager
def _database(rev: str | None = "head"):
    """A new, empty database on the test server, upgraded to `rev` (None: left empty). Dropped afterwards."""
    from arp.db.migrations import alembic_config

    name = f"arp_s1_{uuid.uuid4().hex[:10]}"
    admin = create_engine(DSN, poolclass=pool.NullPool, isolation_level="AUTOCOMMIT")
    dsn = make_url(DSN).set(database=name).render_as_string(hide_password=False)
    with admin.connect() as conn:
        conn.execute(text(f"CREATE DATABASE {name}"))
    try:
        if rev:
            command.upgrade(alembic_config(dsn), rev)
        yield dsn
    finally:
        with admin.connect() as conn:
            conn.execute(text(f"DROP DATABASE IF EXISTS {name} WITH (FORCE)"))
        admin.dispose()


def _rows(dsn: str, sql: str, **params) -> list[tuple]:
    engine = create_engine(dsn, poolclass=pool.NullPool)
    try:
        with engine.connect() as conn:
            return [tuple(r) for r in conn.execute(text(sql), params)]
    finally:
        engine.dispose()


def _columns(dsn: str, table: str) -> list[tuple]:
    return _rows(dsn, COLUMNS_SQL, t=table)


def _cli(monkeypatch, dsn: str, *args: str):
    from arp.cli.db import db_app
    from arp.config import get_settings

    monkeypatch.setenv("ARP_POSTGRES_DSN", dsn)
    get_settings.cache_clear()
    try:
        return CliRunner().invoke(db_app, list(args))
    finally:
        get_settings.cache_clear()


def _snapshot(dsn: str) -> dict:
    """AC-28: columns, constraint names and index names of the 8 extended tables."""
    return {
        table: (
            _columns(dsn, table),
            sorted(r[0] for r in _rows(dsn, "SELECT conname FROM pg_constraint WHERE conrelid = CAST(:t AS regclass)",
                                       t=table)),
            sorted(r[0] for r in _rows(dsn, "SELECT indexname FROM pg_indexes WHERE schemaname = current_schema() "
                                            "AND tablename = :t", t=table)),
        )
        for table in EXTENDED_TABLES
    }


@pytest.fixture(scope="module")
def head_db():
    with _database("head") as dsn:
        yield dsn


@pytest.fixture(scope="module")
def sem_db():
    with _database(SEM) as dsn:
        yield dsn


@needs_pg
def test_ac1_current_prints_head(head_db, monkeypatch):
    result = _cli(monkeypatch, head_db, "current")
    assert result.exit_code == 0, result.output
    assert result.output.strip() == _latest_head()


@needs_pg
def test_ac3_ac4_init_postgres_upgrades_an_empty_database_to_head(monkeypatch):
    with _database(None) as dsn:
        first = _cli(monkeypatch, dsn, "init-postgres")
        assert first.exit_code == 0, first.output
        assert first.output.splitlines()[-1] == f"  Alembic revision: {_latest_head()}"

        again = _cli(monkeypatch, dsn, "init-postgres")
        assert again.exit_code == 0, again.output
        assert again.output.splitlines()[-1] == f"  Alembic revision: {_latest_head()}"


@needs_pg
def test_ac6_new_tables_have_exactly_the_spec_columns(head_db):
    assert set(NEW_TABLE_COLUMNS) == set(NEW_TABLES)
    for table in NEW_TABLES:
        assert _columns(head_db, table) == NEW_TABLE_COLUMNS[table], table


@needs_pg
def test_ac7_existing_tables_keep_their_columns_then_get_the_added_ones(head_db, sem_db):
    assert set(ADDED_TABLE_COLUMNS) == set(EXTENDED_TABLES)
    assert sum(len(cols) for cols in ADDED_TABLE_COLUMNS.values()) == 59
    for table in EXTENDED_TABLES:
        assert _columns(head_db, table) == _columns(sem_db, table) + ADDED_TABLE_COLUMNS[table], table


@needs_pg
def test_ac26_rows_outside_the_new_lists_survive_the_upgrade():
    from arp.db.migrations import alembic_config

    with _database(SEM) as dsn:
        engine = create_engine(dsn, poolclass=pool.NullPool)
        try:
            with engine.begin() as conn:
                conn.execute(text("INSERT INTO stw_companies (company_id, source) VALUES ('ac26co', 't')"))
                conn.execute(text("INSERT INTO stw_engagements (engagement_id, source, company_id) "
                                  "VALUES ('ac26e', 't', 'ac26co')"))
                conn.execute(text("INSERT INTO stw_objectives (objective_id, source, engagement_id, status) "
                                  "VALUES ('ac26o', 't', 'ac26e', 'legacy')"))
                conn.execute(text("INSERT INTO stw_commitments (commitment_id, source, engagement_id, text, status) "
                                  "VALUES ('ac26c', 't', 'ac26e', 't', 'legacy')"))
            command.upgrade(alembic_config(dsn), "head")
            with engine.connect() as conn:
                assert conn.execute(text("SELECT status FROM stw_objectives WHERE objective_id = 'ac26o'")).scalar() \
                    == "legacy"
                assert conn.execute(text("SELECT status FROM stw_commitments WHERE commitment_id = 'ac26c'")).scalar() \
                    == "legacy"
            with pytest.raises(IntegrityError) as err, engine.begin() as conn:
                conn.execute(text("INSERT INTO stw_commitments (commitment_id, source, engagement_id, text, status) "
                                  "VALUES ('ac26c2', 't', 'ac26e', 't', 'legacy')"))
            assert err.value.orig.sqlstate == "23514"
            assert err.value.orig.diag.constraint_name == "ck_stw_commitments_status"
        finally:
            engine.dispose()


@needs_pg
def test_ac27_ac28_downgrade_removes_everything_the_revision_added(monkeypatch):
    from arp.db.migrations import alembic_config

    with _database(SEM) as dsn:
        before = _snapshot(dsn)
        command.upgrade(alembic_config(dsn), HEAD)
        command.downgrade(alembic_config(dsn), "-1")

        result = _cli(monkeypatch, dsn, "current")
        assert result.exit_code == 0 and result.output.strip() == SEM
        names = list(NEW_TABLES) + list(VIEWS)
        assert _rows(dsn, "SELECT relname FROM pg_class WHERE relname = ANY(:n)", n=names) == []
        assert _rows(dsn, "SELECT proname FROM pg_proc WHERE proname = ANY(:n)", n=list(FUNCTIONS)) == []
        assert _rows(dsn, "SELECT tgname FROM pg_trigger WHERE tgname = ANY(:n)", n=list(TRIGGERS)) == []
        assert _snapshot(dsn) == before


def test_ac29_orm_declares_the_0004_tables():
    """Superseded by postgres-only-state AC-33: the ORM now declares the 0004 tables (it used to leave them out)."""
    probe = ("import arp.db.models; from arp.db.postgres_models import Base; "
             f"print(sorted(set(Base.metadata.tables) & {set(NEW_TABLES)!r}))")
    out = subprocess.run([sys.executable, "-c", probe], cwd=BACKEND, capture_output=True, text=True, check=True)
    assert out.stdout.strip() == str(sorted(NEW_TABLES))


@needs_pg
def test_ac49_check_postgres_still_current(head_db, monkeypatch):
    result = _cli(monkeypatch, head_db, "check-postgres")
    assert result.exit_code == 0, result.output
    assert result.output.splitlines()[-1].startswith("Current --")


def test_ac50_offline_sql_needs_no_database():
    env = {**os.environ, "ARP_POSTGRES_DSN": "postgresql+psycopg://u:p@127.0.0.1:1/none"}
    out = subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head", "--sql"], cwd=BACKEND, env=env,
                         capture_output=True, text=True)
    assert out.returncode == 0, out.stderr
    for marker in ("CREATE OR REPLACE VIEW v_voice_layer_a_external", "CREATE TRIGGER trg_stw_evidence_role_cap",
                   "INSERT INTO stw_programmes"):
        assert marker in out.stdout


def test_ac52_stewardiq_frontend_runs_the_backend_job():
    script = REPO / ".github" / "scripts" / "ci_changes.py"
    assert subprocess.run([sys.executable, str(script), "--selftest"], capture_output=True).returncode == 0
    sys.path.insert(0, str(script.parent))
    try:
        import ci_changes
    finally:
        sys.path.remove(str(script.parent))
    got = ci_changes.jobs(["frontend/src/features/stewardiq/x.tsx"])
    assert got["backend"] is True and got["frontend"] is True
