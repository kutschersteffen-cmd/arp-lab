"""`arp db companies link`: fills the empty registry references of vote, security, holding and engagement rows
(spec company-data-model, slice 2). Never overwrites a filled reference."""

from __future__ import annotations

from sqlalchemy import text
from sqlalchemy.orm import Session


def _from_isin(table: str) -> str:
    """Fills `table.company_uuid` from the active ISIN alias that equals the row's ISIN (spaces and case ignored)."""
    return f"""UPDATE {table} SET company_uuid = ci.company_id FROM company_identifiers ci
        WHERE {table}.company_uuid IS NULL AND ci.scheme = 'ISIN' AND ci.valid_to IS NULL
          AND ci.value = upper(regexp_replace({table}.isin, '\\s', '', 'g'))"""


# (label, SQL). Each statement fills one column from the row it hangs on; order matters, a later one reads an earlier fill.
_STEPS: tuple[tuple[str, str], ...] = (
    ("vote meetings", _from_isin("vote_meetings")),
    ("vote items", """UPDATE vote_items SET company_uuid = m.company_uuid FROM vote_meetings m
        WHERE vote_items.company_uuid IS NULL AND m.meeting_id = vote_items.meeting_id AND m.company_uuid IS NOT NULL"""),
    ("vote decisions", """UPDATE vote_decisions SET company_uuid = i.company_uuid FROM vote_items i
        WHERE vote_decisions.company_uuid IS NULL AND i.item_id = vote_decisions.item_id AND i.company_uuid IS NOT NULL"""),
    ("securities", _from_isin("securities")),
    ("holdings", """UPDATE holdings SET company_id = s.company_uuid FROM securities s
        WHERE holdings.company_id IS NULL AND s.security_id = holdings.security_id AND s.company_uuid IS NOT NULL"""),
    ("engagements", """UPDATE stw_engagements SET company_uuid = c.company_uuid FROM stw_companies c
        WHERE stw_engagements.company_uuid IS NULL AND c.company_id = stw_engagements.company_id
          AND c.company_uuid IS NOT NULL"""),
)


def link_references(session: Session) -> str:
    """Runs every step in the caller's transaction; returns the one-line count report."""
    counts = [f"{session.execute(text(sql)).rowcount} {label}" for label, sql in _STEPS]
    return ", ".join(counts) + " linked"
