"""Seed the Issuer War-Room demo issuers RWE AG and BASF SE (spec `stewardiq-issuer-war-room-design`, Demo data).

    python scripts/seed_war_room_demo.py --dsn postgresql+psycopg://arp:arp@localhost:5432/arp

Idempotent: every new key starts `wrdemo_` and every insert is ON CONFLICT DO NOTHING.
"""

from __future__ import annotations

import argparse

from sqlalchemy import create_engine, pool, text

ISSUERS = (
    {"slug": "rwe", "name": "RWE AG", "sector": "Power & Utilities", "country": "DE", "isin": "DE0007037129",
     "theme": "Coal phase-out and 1.5C capex alignment",
     "objectives": ("Commit to a 2030 coal exit in Germany", "Align capex plan with a 1.5C pathway"),
     "commitments": (("open", "Publish an SBTi-validated 2030 target"),
                     ("verified", "Disclose green capex share in the annual report")),
     "activity": "Call with the CFO on the 2030 capex plan"},
    {"slug": "basf", "name": "BASF SE", "sector": "Chemicals", "country": "DE", "isin": "DE000BASF111",
     "theme": "Scope 3 reduction in the chemicals value chain",
     "objectives": ("Set a scope 3 reduction target", "Report on low-carbon steam cracker pilots"),
     "commitments": (("open", "Publish a scope 3 category 1 target"),
                     ("verified", "Report electrified cracker pilot results")),
     "activity": "Meeting with the head of sustainability on scope 3"},
)

_COMPANY = "SELECT id FROM companies WHERE name = :name ORDER BY id LIMIT 1"
_INSERTS = (
    "INSERT INTO stw_companies (company_id, source, name, sector, company_uuid, created_at, updated_at) "
    "VALUES (:sc, 'war_room_demo', :name, :sector, :u, now(), now()) ON CONFLICT DO NOTHING",
    "INSERT INTO stw_engagements (engagement_id, source, company_id, company_uuid, theme, status, started_at) "
    "VALUES (:e, 'war_room_demo', :sc, :u, :theme, 'open', '2026-02-01') ON CONFLICT DO NOTHING",
    # objective_type and status: the engagement record model (Objective) requires them, else the worklist and
    # /api/engagement/records fail; the DO UPDATE repairs rows an earlier seed run wrote without them.
    "INSERT INTO stw_objectives (objective_id, source, engagement_id, description, programme_id, objective_status, "
    "objective_type, status) "
    "VALUES (:e || '_o1', 'war_room_demo', :e, :o1, 'climate', 'In Progress', 'strategic', 'in_progress'), "
    "(:e || '_o2', 'war_room_demo', :e, :o2, 'climate', 'Initiated', 'operational', 'initiated') "
    "ON CONFLICT (objective_id) DO UPDATE SET objective_type = EXCLUDED.objective_type, status = EXCLUDED.status "
    "WHERE stw_objectives.objective_type IS NULL",
    "INSERT INTO stw_commitments (commitment_id, source, engagement_id, text, status, made_at, recorded_by) "
    "VALUES (:e || '_c1', 'war_room_demo', :e, :c1t, :c1s, '2026-04-01', 'demo.analyst'), "
    "(:e || '_c2', 'war_room_demo', :e, :c2t, :c2s, '2026-03-15', 'demo.analyst') "
    # the engagement record model knows only open/verified/missed; repairs an earlier run's 'Fulfilled'
    "ON CONFLICT (commitment_id) DO UPDATE SET status = EXCLUDED.status WHERE stw_commitments.status = 'Fulfilled'",
    "INSERT INTO stw_activities (activity_id, source, engagement_id, occurred_at, summary, logged_by) "
    "VALUES (:e || '_a1', 'war_room_demo', :e, '2026-03-01', :act, 'demo.analyst') ON CONFLICT DO NOTHING",
    "INSERT INTO stw_evidence_assessments (assessment_id, objective_id, engagement_id, assessment_date, assessed_by, "
    "investor_described_outputs, verifiable_outcomes, supporting_artifact_ref, influence_level, influence_rationale, "
    "validation_status) VALUES (:e || '_v1', :e || '_o1', :e, '2026-05-02', 'demo.analyst', "
    "'Letter and two meetings on the target', 'Target announced at the capital markets day', 'meeting notes 2026-03', "
    "2, 'Company acknowledged our input', 'Not Required') ON CONFLICT DO NOTHING",
    "INSERT INTO stw_programme_lifecycle_events (lifecycle_event_id, source, company_uuid, company_name, programme_id, "
    "action, actor_id, effective_at) VALUES (:e || '_l1', 'war_room_demo', :u, :name, 'climate', 'INCLUDE', "
    "'demo.analyst', '2026-01-15') ON CONFLICT DO NOTHING",
)


def _company_uuid(conn, issuer: dict):
    found = conn.execute(text(_COMPANY), {"name": issuer["name"]}).scalar()
    if found is not None:
        return found
    cuuid = conn.execute(text(
        "INSERT INTO companies (name, sector, country) VALUES (:name, :sector, :country) RETURNING id"), issuer).scalar()
    conn.execute(text(
        "INSERT INTO company_identifiers (company_id, scheme, value) SELECT :u, 'ISIN', :isin "
        "WHERE NOT EXISTS (SELECT 1 FROM company_identifiers WHERE scheme = 'ISIN' AND value = :isin AND valid_to IS NULL)"),
        {"u": cuuid, "isin": issuer["isin"]})
    return cuuid


def seed(dsn: str) -> int:
    engine = create_engine(dsn, poolclass=pool.NullPool)
    try:
        with engine.begin() as conn:
            for issuer in ISSUERS:
                (c1s, c1t), (c2s, c2t) = issuer["commitments"]
                params = {
                    **issuer, "u": _company_uuid(conn, issuer), "sc": f"wrdemo_{issuer['slug']}",
                    "e": f"wrdemo_{issuer['slug']}_e1", "o1": issuer["objectives"][0], "o2": issuer["objectives"][1],
                    "c1s": c1s, "c1t": c1t, "c2s": c2s, "c2t": c2t, "act": issuer["activity"],
                }
                for sql in _INSERTS:
                    conn.execute(text(sql), params)
    finally:
        engine.dispose()
    return len(ISSUERS)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dsn", required=True)
    print(f"seeded {seed(parser.parse_args().dsn)} issuers")


if __name__ == "__main__":
    main()
