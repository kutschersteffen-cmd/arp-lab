"""Load fixture F1 of spec stewardiq-portfolio-monitor-design into ARP_POSTGRES_DSN, for evaluator runs and demos
of the Portfolio Monitor without the demo pack. It EMPTIES these tables first (TRUNCATE ... CASCADE): holdings,
securities, portfolios, field_observations, stw_programme_assessments, stw_programme_expectations, stw_engagements,
stw_companies, companies. Never run it against a database whose data you want to keep.

Usage (from backend/):  python scripts/seed_portfolio_monitor_f1.py --yes
"""

from __future__ import annotations

import sys
import uuid

A, B, C = (str(uuid.UUID(int=i)) for i in (1, 2, 3))
TABLES = ("holdings", "securities", "portfolios", "field_observations", "stw_programme_assessments",
          "stw_programme_expectations", "stw_engagements", "stw_companies", "companies")

F1_SQL = [
    f"INSERT INTO companies (id, name, sector, country) VALUES ('{A}', 'Alpha Power', 'Utilities', 'DE'),"
    f" ('{B}', 'Beta Steel', 'Materials', 'FR'), ('{C}', 'Gamma Soft', 'Information Technology', 'US')",
    "INSERT INTO portfolios (portfolio_id, name, tags) VALUES ('P1', 'Fund One', '{}'), ('P2', 'Fund Two', '{}')",
    "INSERT INTO securities (security_id, name, asset_class, currency, company_uuid) VALUES"
    f" ('A-EQ', 'A eq', 'equity', 'EUR', '{A}'), ('A-BD', 'A bd', 'corporate_bond', 'EUR', '{A}'),"
    f" ('B-EQ', 'B eq', 'equity', 'EUR', '{B}'), ('C-EQ', 'C eq', 'equity', 'EUR', '{C}')",
    "INSERT INTO holdings (kind, portfolio_id, security_id, as_of_date, market_value_eur) VALUES"
    " ('portfolio', 'P1', 'A-EQ', '2026-06-30', 999000000), ('portfolio', 'P1', 'A-EQ', '2026-09-30', 100000000),"
    " ('portfolio', 'P1', 'B-EQ', '2026-09-30', 50000000), ('portfolio', 'P2', 'A-BD', '2026-09-30', 20000000),"
    " ('portfolio', 'P2', 'C-EQ', '2026-09-30', 30000000)",
    "INSERT INTO fields (field_id, kind) SELECT f, 'provider' FROM unnest(ARRAY['composite_risk_score',"
    "'climate_carbon_intensity','financed_emissions_factor','walk_score','talk_score']) f ON CONFLICT DO NOTHING",
    "INSERT INTO field_definitions (field_id, version, name, data_type, definition) SELECT f, 1, f, 'number', '{}'"
    " FROM unnest(ARRAY['composite_risk_score','climate_carbon_intensity','financed_emissions_factor','walk_score',"
    "'talk_score']) f ON CONFLICT DO NOTHING",
    "INSERT INTO field_observations (company_id, field_id, field_version, source_kind, value_state, canonical_value)"
    f" VALUES ('{A}', 'composite_risk_score', 1, 'provider', 'found', 80),"
    f" ('{A}', 'climate_carbon_intensity', 1, 'provider', 'found', 400),"
    f" ('{A}', 'financed_emissions_factor', 1, 'provider', 'found', 0.5),"
    f" ('{A}', 'walk_score', 1, 'provider', 'found', 30), ('{A}', 'talk_score', 1, 'provider', 'found', 50),"
    f" ('{B}', 'composite_risk_score', 1, 'provider', 'found', 50),"
    f" ('{B}', 'climate_carbon_intensity', 1, 'provider', 'found', 200),"
    f" ('{B}', 'financed_emissions_factor', 1, 'provider', 'found', 1.0)",
    f"INSERT INTO stw_companies (company_id, source, company_uuid) VALUES ('beta', 'test', '{B}')",
    "INSERT INTO stw_engagements (engagement_id, source, company_id, company_uuid, case_status)"
    f" VALUES ('ENG-B', 'test', 'beta', '{B}', 'Active')",
    "INSERT INTO stw_programme_expectations (expectation_id, programme_id, title, expectation_rule) VALUES"
    " ('E1', 'climate', 'E1', 'E1'), ('E2', 'climate', 'E2', 'E2')",
    "INSERT INTO stw_programme_assessments (assessment_id, company_uuid, expectation_id, status, assessed_at,"
    f" assessed_by) VALUES ('A1', '{A}', 'E1', 'Met', '2026-01-01', 'analyst'),"
    f" ('A2', '{A}', 'E1', 'Broken', '2026-02-01', 'analyst'), ('A3', '{A}', 'E2', 'Gap', '2026-02-01', 'analyst'),"
    f" ('A4', '{B}', 'E1', 'Partial', '2026-02-01', 'analyst')",
]



def main() -> int:
    if sys.argv[1:] != ["--yes"]:
        print(__doc__, file=sys.stderr)
        return 2
    from sqlalchemy import text

    from arp.config import get_settings
    from arp.db.session import require_dsn, transaction

    with transaction(require_dsn(get_settings())) as session:
        session.execute(text(f"TRUNCATE {', '.join(TABLES)} CASCADE"))
        for sql in F1_SQL:
            session.execute(text(sql))
    print("fixture F1 loaded: 3 issuers, 2 portfolios")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
