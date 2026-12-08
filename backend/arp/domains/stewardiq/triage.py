"""Triage Inbox (spec `stewardiq-triage-inbox-design`): one queue of four-eyes checkpoints and their ratification.

Raw SQL on purpose: the slice 1 tables and columns have no ORM classes (`0004_stewardiq_voice`, D1).
"""

from __future__ import annotations

import secrets
from dataclasses import dataclass
from typing import Literal

from sqlalchemy import text
from sqlalchemy.orm import Session

from arp.domains.stewardiq.rbac import check_approval

Status = Literal["pending", "ratified", "all"]


class UnknownTriageItem(LookupError):
    pass


class AlreadyRatified(Exception):
    pass


@dataclass(frozen=True)
class _Category:
    key: str
    label: str
    prefix: str
    action: str
    title: str
    select: str  # columns: raw_id, engagement_id, detail, proposed_by, ratified_by, pending
    where: str


_ISSUER = (
    "COALESCE(c.name, e.company_id) AS issuer_name FROM {table} x "
    "JOIN stw_engagements e ON e.engagement_id = x.engagement_id "
    "LEFT JOIN stw_companies c ON c.company_id = e.company_id"
)
_ACTIVITY_COLS = (
    "x.activity_id AS raw_id, x.engagement_id, COALESCE(x.summary, '') AS detail, x.logged_by AS proposed_by, "
    "x.approved_by AS ratified_by, x.workflow_status = 'draft' AS pending, "
)

CATEGORIES: tuple[_Category, ...] = (
    _Category(
        "voice_l3_validation", "VOICE L3+ validation", "voice", "VOICE L3+ validation", "VOICE L{level} validation",
        "x.assessment_id AS raw_id, x.engagement_id, x.investor_described_outputs AS detail, x.influence_level AS level, "
        "x.assessed_by AS proposed_by, x.validator_name AS ratified_by, "
        "x.validation_status IN ('Pending Review', 'Revision Requested') AS pending, "
        + _ISSUER.format(table="stw_evidence_assessments"),
        "x.influence_level >= 3 AND x.validation_status IN ('Pending Review', 'Revision Requested', 'Approved')",
    ),
    _Category(
        "e6_outreach_advocacy", "E6 advocacy outreach", "e6", "advocacy outreach approval", "Advocacy outreach",
        _ACTIVITY_COLS + _ISSUER.format(table="stw_activities"),
        "x.e6_interaction_type = 'advocacy_pressure'",
    ),
    _Category(
        "zero_form_capture", "PM voice capture", "capture", "PM voice capture approval", "PM voice capture",
        _ACTIVITY_COLS + _ISSUER.format(table="stw_activities"),
        "x.channel = 'PM Voice Capture' AND x.e6_interaction_type <> 'advocacy_pressure'",
    ),
    _Category(
        "broken_commitment", "Broken commitment", "commitment", "broken commitment confirmation", "Broken commitment",
        "x.commitment_id AS raw_id, x.engagement_id, x.text AS detail, x.recorded_by AS proposed_by, "
        "x.verified_by AS ratified_by, x.verified_by IS NULL AS pending, "
        + _ISSUER.format(table="stw_commitments"),
        "x.status IN ('Broken', 'missed')",
    ),
)
_BY_PREFIX = {c.prefix: c for c in CATEGORIES}
_ID_COLUMN = {"voice": "assessment_id", "e6": "activity_id", "capture": "activity_id", "commitment": "commitment_id"}


def _item(cat: _Category, row) -> dict:
    title = cat.title.format(level=row.get("level")) if cat.prefix == "voice" else cat.title
    return {
        "id": f"{cat.prefix}:{row['raw_id']}",
        "category": cat.key,
        "category_label": cat.label,
        "status": "pending" if row["pending"] else "ratified",
        "title": f"{title}: {(row['detail'] or '')[:100]}",
        "issuer_name": row["issuer_name"],
        "engagement_id": row["engagement_id"],
        "proposed_by": row["proposed_by"],
        "ratified_by": None if row["pending"] else row["ratified_by"],
    }


def _rows(session: Session, cat: _Category, extra: str = "", params: dict | None = None) -> list[dict]:
    sql = f"SELECT {cat.select} WHERE {cat.where}{extra}"
    return [dict(r) for r in session.execute(text(sql), params or {}).mappings()]


def queue(session: Session, status: Status = "pending") -> dict:
    """Every item of the four categories, in category order then id; counts are over the whole queue."""
    items = [i for cat in CATEGORIES for i in sorted((_item(cat, r) for r in _rows(session, cat)), key=lambda i: i["id"])]
    pending = sum(1 for i in items if i["status"] == "pending")
    shown = items if status == "all" else [i for i in items if i["status"] == status]
    return {
        "status": status,
        "count": len(shown),
        "pending_count": pending,
        "ratified_count": len(items) - pending,
        "items": shown,
    }


def get_item(session: Session, item_id: str) -> tuple[_Category, dict]:
    prefix, sep, raw_id = item_id.partition(":")
    cat = _BY_PREFIX.get(prefix) if sep else None
    if cat is None:
        raise UnknownTriageItem(item_id)
    rows = _rows(session, cat, f" AND x.{_ID_COLUMN[prefix]} = :raw_id", {"raw_id": raw_id})
    if not rows:
        raise UnknownTriageItem(item_id)
    return cat, rows[0]


def ratify(session: Session, item_id: str, *, user_id: str, role: str, comment: str = "") -> dict:
    """Ratify one item (D5): 404 → four-eyes → already ratified, then write the decision to the item's own row.

    Raises UnknownTriageItem, ApprovalRefused or AlreadyRatified."""
    cat, row = get_item(session, item_id)
    check_approval(authors=[row["proposed_by"] or ""], approver_id=user_id, approver_role=role, action=cat.action)
    if not row["pending"]:
        raise AlreadyRatified(item_id)
    params = {"raw_id": row["raw_id"], "who": user_id}
    if cat.prefix == "voice":
        note = comment if comment.strip() else "Approved via Triage Inbox"
        old = session.execute(
            text(
                "UPDATE stw_evidence_assessments x SET validation_status = 'Approved', validator_name = :who, "
                "validation_date = now(), validator_comment = :note FROM stw_evidence_assessments o "
                "WHERE x.assessment_id = :raw_id AND o.assessment_id = x.assessment_id "
                "AND x.validation_status IN ('Pending Review', 'Revision Requested') RETURNING o.validation_status"
            ),
            {**params, "note": note},
        ).scalar_one_or_none()
        if old is None:
            raise AlreadyRatified(item_id)
        session.execute(
            text(
                "INSERT INTO stw_validation_events (event_id, assessment_id, from_status, to_status, actor, comment) "
                "VALUES (:eid, :raw_id, :old, 'Approved', :who, :note)"
            ),
            {**params, "eid": f"val_{secrets.token_hex(6)}", "old": old, "note": note},
        )
    else:
        table, key, sets, pending = (
            ("stw_activities", "activity_id", "workflow_status = 'approved', approved_by = :who, approved_at = now()",
             "workflow_status = 'draft'")
            if cat.prefix in ("e6", "capture")
            else ("stw_commitments", "commitment_id", "verified_by = :who, verified_at = now()", "verified_by IS NULL")
        )
        done = session.execute(text(f"UPDATE {table} SET {sets} WHERE {key} = :raw_id AND {pending}"), params)
        if done.rowcount == 0:
            raise AlreadyRatified(item_id)
    return _item(*get_item(session, item_id))
