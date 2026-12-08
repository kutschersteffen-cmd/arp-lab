"""Semantic layer Slice 1 data and column fixes (spec agent-semantic-layer-ontology): the released schema
`sch_transition_capex_v1` and the NOT NULL default of `companies.is_restricted`.

Used by Alembic revision `0003_semantic_layer_slice1`."""

from __future__ import annotations

import json

import sqlalchemy as sa
from sqlalchemy.sql.elements import TextClause

CAPEX_SCHEMA_ID = "sch_transition_capex_v1"
CAPEX_FIELDS = (
    ("tp_aligned_capex_eur", "Aligned CapEx (EUR)",
     "Capital expenditure aligned with the company's transition plan for the fiscal year, in EUR."),
    ("tp_total_capex_eur", "Total CapEx (EUR)", "Total capital expenditure for the fiscal year, in EUR."),
)
_RELEASED_AT = "2026-11-28T00:00:00+00:00"

# companies.is_restricted (MNPI flag, D15) is NOT NULL DEFAULT false; revision 0003 runs these three after adding the
# column; each is safe to repeat.
IS_RESTRICTED_STATEMENTS = (
    "UPDATE companies SET is_restricted = false WHERE is_restricted IS NULL",
    "ALTER TABLE companies ALTER COLUMN is_restricted SET DEFAULT false",
    "ALTER TABLE companies ALTER COLUMN is_restricted SET NOT NULL",
)


def _field_body(field_id: str, name: str, description: str) -> dict:
    return {
        "field_id": field_id, "name": name, "description": description, "data_type": "currency_amount",
        "unit": "EUR", "extraction_instructions": "Report the amount in EUR for the fiscal year under its period_end.",
        "allowed_values": None, "required": True, "version": 1, "effective_from": "2026-11-28",
        "status": "released", "xbrl_tags": [], "check_config": {"non_negative": True}, "high_risk": False,
    }


def capex_schema_statements() -> list[TextClause]:
    """The idempotent INSERTs (ON CONFLICT DO NOTHING) that seed the released schema, in dependency order."""
    bodies = [_field_body(*f) for f in CAPEX_FIELDS]
    schema = {
        "schema_id": CAPEX_SCHEMA_ID, "name": "Transition CapEx (EUR)",
        "description": "Aligned and total CapEx in EUR, the inputs of the aligned_capex_share metric.",
        "fields": bodies, "created_at": _RELEASED_AT, "version": 1, "release_flag": True,
        "released_by": "migration:0003_semantic_layer_slice1", "released_at": _RELEASED_AT,
    }
    stmts: list[TextClause] = []
    for body in bodies:
        stmts.append(sa.text(
            "INSERT INTO fields (field_id, kind) VALUES (:fid, 'extracted') ON CONFLICT (field_id) DO NOTHING"
        ).bindparams(fid=body["field_id"]))
        stmts.append(sa.text(
            "INSERT INTO field_definitions (field_id, version, name, data_type, unit, definition, effective_from, "
            "released_at) VALUES (:fid, 1, :name, 'currency_amount', 'EUR', CAST(:body AS jsonb), DATE '2026-11-28', "
            "CAST(:at AS timestamptz)) ON CONFLICT (field_id, version) DO NOTHING"
        ).bindparams(fid=body["field_id"], name=body["name"], body=json.dumps(body), at=_RELEASED_AT))
    stmts.append(sa.text(
        "INSERT INTO data_schemas (schema_id, version, name, released_at, released_by, release_flag, saved_at, body) "
        "VALUES (:sid, 1, :name, CAST(:at AS timestamptz), :by, true, CAST(:at AS timestamptz), CAST(:body AS jsonb)) "
        "ON CONFLICT (schema_id, version) DO NOTHING"
    ).bindparams(sid=CAPEX_SCHEMA_ID, name=schema["name"], at=_RELEASED_AT, by=schema["released_by"],
                 body=json.dumps(schema)))
    for body in bodies:
        stmts.append(sa.text(
            "INSERT INTO data_schema_fields (schema_id, schema_version, field_id, field_version) "
            "VALUES (:sid, 1, :fid, 1) ON CONFLICT ON CONSTRAINT uq_data_schema_fields DO NOTHING"
        ).bindparams(sid=CAPEX_SCHEMA_ID, fid=body["field_id"]))
    return stmts
