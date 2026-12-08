"""Approval rules: who may approve something another person wrote (four-eyes, rule R1).

Pure functions, no HTTP: routers map ``ApprovalRefused`` to a 403.
"""

from __future__ import annotations

from collections.abc import Iterable

from arp.core.auth import ROLE_RANK

MSG_BLANK = "Approval needs a signed-in person"
MSG_MODEL = "Rule R1: the reserved actor 'model' cannot approve"
MSG_ROLE = "Requires role 'approver' for {action}"
MSG_SAME = "Four-eyes rule: {action} needs an approver who is not an author"

_RESERVED = "model"


class ApprovalRefused(Exception):
    """Raised with one of the MSG_* messages as its only argument."""


def normalize_actor_id(raw: str | None) -> str:
    actor = (raw or "").strip().lower()
    if not actor:
        raise ApprovalRefused(MSG_BLANK)
    if actor == _RESERVED:
        raise ApprovalRefused(MSG_MODEL)
    return actor


def check_approval(*, authors: Iterable[str], approver_id: str, approver_role: str, action: str) -> str:
    """Return the approver's normalized id, or raise ApprovalRefused."""
    approver = normalize_actor_id(approver_id)
    if ROLE_RANK.get(approver_role, -1) < ROLE_RANK["approver"]:
        raise ApprovalRefused(MSG_ROLE.format(action=action))
    if approver in {(a or "").strip().lower() for a in authors}:
        raise ApprovalRefused(MSG_SAME.format(action=action))
    return approver
