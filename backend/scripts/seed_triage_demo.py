"""Seed Triage Inbox demo items (spec `stewardiq-triage-inbox-design`): four to ratify, one already ratified.

    python scripts/seed_triage_demo.py --dsn postgresql+psycopg://arp:arp@localhost:5432/arp [--reset]

`--reset` first deletes every `tridemo_` row, so items ratified in a rehearsal are pending again. Idempotent: every key starts `tridemo_` and every insert is ON CONFLICT DO NOTHING. Items are proposed by
`demo.analyst`, so any other approver can ratify them.
"""

from __future__ import annotations

import argparse

from sqlalchemy import create_engine, pool, text

_INSERTS = (
    "INSERT INTO stw_companies (company_id, source, name, sector) VALUES "
    "('tridemo_hm', 'triage_demo', 'Heidelberg Materials AG', 'Construction Materials'), "
    "('tridemo_tk', 'triage_demo', 'thyssenkrupp AG', 'Steel') ON CONFLICT DO NOTHING",
    "INSERT INTO stw_engagements (engagement_id, source, company_id, theme, status, started_at) VALUES "
    "('tridemo_hm_e1', 'triage_demo', 'tridemo_hm', 'Cement decarbonisation and CCS roll-out', 'open', '2026-02-01'), "
    "('tridemo_tk_e1', 'triage_demo', 'tridemo_tk', 'Green steel transition plan', 'open', '2026-03-01') "
    "ON CONFLICT DO NOTHING",
    "INSERT INTO stw_objectives (objective_id, source, engagement_id, description) VALUES "
    "('tridemo_hm_o1', 'triage_demo', 'tridemo_hm_e1', 'Publish a dated CCS capex plan for the European plants'), "
    "('tridemo_tk_o1', 'triage_demo', 'tridemo_tk_e1', 'Set an interim 2030 target for the Duisburg DRI plant') "
    "ON CONFLICT DO NOTHING",
    "INSERT INTO stw_evidence_assessments (assessment_id, objective_id, engagement_id, assessment_date, assessed_by, "
    "investor_described_outputs, verifiable_outcomes, external_confounders, supporting_artifact_ref, influence_level, "
    "influence_rationale, validation_status, validator_name, validation_date, validator_comment) VALUES "
    "('tridemo_v1', 'tridemo_hm_o1', 'tridemo_hm_e1', '2026-10-14', 'demo.analyst', "
    "'Two letters and a board call asking for a dated CCS plan', 'CCS capex plan published at the capital markets day', "
    "'EU ETS price rise in the same quarter', 'board call notes 2026-09', 3, 'We asked for exactly this plan first', "
    "'Pending Review', NULL, NULL, NULL), "
    "('tridemo_v2', 'tridemo_tk_o1', 'tridemo_tk_e1', '2026-09-30', 'demo.analyst', "
    "'Lead engager in the coalition dialogue on the DRI plant', 'Interim target disclosed in the annual report', "
    "'State aid decision', 'coalition minutes 2026-06', 3, 'Coalition lead, target matches our ask', "
    "'Approved', 'demo.approver', '2026-10-02', 'Checked against the coalition minutes') ON CONFLICT DO NOTHING",
    "INSERT INTO stw_activities (activity_id, source, engagement_id, occurred_at, summary, logged_by, "
    "e6_interaction_type, workflow_status, channel) VALUES "
    "('tridemo_a1', 'triage_demo', 'tridemo_tk_e1', '2026-11-20', "
    "'Letter to the chair: we will vote against the board if no interim target is set by the AGM', 'demo.analyst', "
    "'advocacy_pressure', 'draft', 'Formal Letter'), "
    "('tridemo_a2', 'triage_demo', 'tridemo_hm_e1', '2026-11-25', "
    "'PM heard on the roadshow that the Padeswood CCS start slips to 2029', 'demo.analyst', "
    "'informational', 'draft', 'PM Voice Capture') ON CONFLICT DO NOTHING",
    "INSERT INTO stw_commitments (commitment_id, source, engagement_id, text, status, made_at, recorded_by) VALUES "
    "('tridemo_c1', 'triage_demo', 'tridemo_tk_e1', 'Publish a hydrogen sourcing strategy by Q3 2026', 'Broken', "
    "'2025-11-10', 'demo.analyst') ON CONFLICT DO NOTHING",
)
_RESET = (  # children first
    "DELETE FROM stw_validation_events WHERE assessment_id LIKE 'tridemo\\_%'",
    "DELETE FROM stw_evidence_assessments WHERE assessment_id LIKE 'tridemo\\_%'",
    "DELETE FROM stw_commitments WHERE commitment_id LIKE 'tridemo\\_%'",
    "DELETE FROM stw_activities WHERE activity_id LIKE 'tridemo\\_%'",
    "DELETE FROM stw_objectives WHERE objective_id LIKE 'tridemo\\_%'",
    "DELETE FROM stw_engagements WHERE engagement_id LIKE 'tridemo\\_%'",
    "DELETE FROM stw_companies WHERE company_id LIKE 'tridemo\\_%'",
)


def seed(dsn: str, *, reset: bool = False) -> int:
    engine = create_engine(dsn, poolclass=pool.NullPool)
    try:
        with engine.begin() as conn:
            for sql in (_RESET if reset else ()) + _INSERTS:
                conn.execute(text(sql))
    finally:
        engine.dispose()
    return 5


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dsn", required=True)
    parser.add_argument("--reset", action="store_true", help="delete the tridemo_ rows first")
    args = parser.parse_args()
    print(f"seeded {seed(args.dsn, reset=args.reset)} triage items")


if __name__ == "__main__":
    main()
