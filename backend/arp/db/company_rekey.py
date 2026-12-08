"""Links legacy-keyed rows to the registry company (`companies.id`).

Tables that predate the registry keep their legacy keys (issuer key and scheme, ISIN, universe id) and carry the
registry company in a column of their own, NULL until a company matches. `arp db init-postgres` runs
`rekey_company_ids` after every upgrade; run it again once new companies exist.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from sqlalchemy import Connection

# Legacy-keyed tables: table -> (registry-company column, then the columns naming the company:
# issuer key, issuer scheme, ISIN, universe id). fact_events copies from its published fact.
_REKEYED: dict[str, tuple[str, str | None, str | None, str | None, str | None]] = {
    "holdings": ("company_id", "issuer_key", "issuer_scheme", "isin", None),
    "securities": ("company_uuid", None, None, "isin", "company_id"),
    "security_resolutions": ("company_uuid", None, None, None, "company_id"),
    "releases": ("company_id", "issuer_key", "issuer_scheme", None, None),
    "published_facts": ("company_id", "issuer_key", "issuer_scheme", None, None),
}
_REKEY_ARGS = ("issuer_key", "issuer_scheme", "isin", "universe_id")


def rekey_company_ids(conn: Connection) -> None:
    """Sets the registry company on every legacy-keyed row that has none yet (rules:
    `arp.db.companies.company_for`). Rows that match nothing keep NULL; `arp db check-postgres` counts them.
    Re-runnable."""
    from sqlalchemy import text
    from sqlalchemy.orm import Session

    from arp.db.companies import company_for

    session = Session(bind=conn)
    for table, (target, *sources) in _REKEYED.items():
        cols = {arg: col for arg, col in zip(_REKEY_ARGS, sources, strict=True) if col}
        where = " AND ".join(f"{col} IS NOT DISTINCT FROM :{arg}" for arg, col in cols.items())
        # ponytail: one lookup and one UPDATE per distinct key; a set-based UPDATE if tables grow past ~1e5 keys
        for row in conn.execute(text(f"SELECT DISTINCT {', '.join(cols.values())} FROM {table} WHERE {target} IS NULL")):
            args = dict(zip(cols, row, strict=True))
            company = company_for(session, **args)
            if company is not None:
                conn.execute(
                    text(f"UPDATE {table} SET {target} = :company WHERE {target} IS NULL AND {where}"),
                    {"company": company, **args},
                )
    conn.execute(text(
        "UPDATE fact_events e SET company_id = f.company_id FROM published_facts f"
        " WHERE e.company_id IS NULL AND f.fact_id = e.fact_id AND f.company_id IS NOT NULL"
    ))
    session.close()


def unmatched_company_rows(conn: Connection) -> dict[str, int]:
    """Legacy-keyed rows no company matched yet, per table (tables with none are left out)."""
    from sqlalchemy import inspect, text

    inspector = inspect(conn)
    out = {}
    for table, target in sorted([(t, cols[0]) for t, cols in _REKEYED.items()] + [("fact_events", "company_id")]):
        if inspector.has_table(table) and target in {c["name"] for c in inspector.get_columns(table)}:
            n = conn.execute(text(f"SELECT count(*) FROM {table} WHERE {target} IS NULL")).scalar()
            if n:
                out[table] = n
    return out
