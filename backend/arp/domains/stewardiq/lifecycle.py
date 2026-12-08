"""Selection Workbench: programme lifecycle reviews and house expectations (spec stewardiq-selection-workbench-design).

Plain SQL over slice 1's tables (no ORM classes for them). Functions take a Session; routers own transactions and
HTTP. Validation failures raise ``LifecycleError`` with the spec's exact message.
"""

from __future__ import annotations

import json
import secrets
import uuid
from datetime import datetime
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.orm import Session

EXIT_REASON_CODES = (
    "below_threshold_divested",
    "consolidated",
    "exclusion_referral",
    "objectives_met",
    "unresponsive_exhausted",
)
ACTIVE_ACTIONS = ("INCLUDE", "CONTINUE")
FOUR_EYES_ACTIONS = ("INCLUDE", "TERMINATE")
OPEN_STATUSES = ("Staged", "Pending_Four_Eyes")
QUEUES = ("all", "inclusion", "continuation", "staged")
DEFAULT_EXPECTATIONS = Path(__file__).parent / "data" / "default_expectations.json"


class LifecycleError(Exception):
    """A rule violation; ``args[0]`` is the message the API returns."""


def _hex_id(prefix: str) -> str:
    return f"{prefix}_{secrets.token_hex(6)}"


def _iso(v: datetime | None) -> str | None:
    return v.isoformat() if v is not None else None


# --- programmes and expectations ------------------------------------------------------------------------------


def _expectation(r) -> dict:
    return {
        "expectation_id": r.expectation_id,
        "programme_id": r.programme_id,
        "title": r.title,
        "expectation_rule": r.expectation_rule,
        "ambition_level": r.ambition_level,
        "display_order": r.display_order,
    }


def list_programmes(s: Session) -> list[dict]:
    progs = s.execute(
        text("SELECT programme_id, label, description FROM stw_programmes WHERE active ORDER BY programme_id")
    ).all()
    exps = s.execute(
        text(
            "SELECT expectation_id, programme_id, title, expectation_rule, ambition_level, display_order "
            "FROM stw_programme_expectations WHERE active ORDER BY display_order, expectation_id"
        )
    ).all()
    by_prog: dict[str, list[dict]] = {}
    for e in exps:
        by_prog.setdefault(e.programme_id, []).append(_expectation(e))
    return [
        {"programme_id": p.programme_id, "label": p.label, "description": p.description,
         "expectations": by_prog.get(p.programme_id, [])}
        for p in progs
    ]


def _programme_active(s: Session, programme_id: str) -> bool:
    return bool(s.execute(
        text("SELECT 1 FROM stw_programmes WHERE programme_id = :p AND active"), {"p": programme_id}
    ).first())


def add_expectation(s: Session, programme_id: str, title: str, rule: str, ambition_level: str) -> dict:
    if not title.strip() or not rule.strip():
        raise LifecycleError("title and expectation_rule must not be blank")
    if not _programme_active(s, programme_id):
        raise KeyError(f"Unknown programme {programme_id}")
    order = s.execute(
        text("SELECT COALESCE(MAX(display_order), 0) + 1 FROM stw_programme_expectations WHERE programme_id = :p"),
        {"p": programme_id},
    ).scalar_one()
    row = s.execute(
        text(
            "INSERT INTO stw_programme_expectations "
            "(expectation_id, programme_id, title, expectation_rule, ambition_level, display_order) "
            "VALUES (:e, :p, :t, :r, :a, :o) "
            "RETURNING expectation_id, programme_id, title, expectation_rule, ambition_level, display_order"
        ),
        {"e": _hex_id("exp"), "p": programme_id, "t": title, "r": rule, "a": ambition_level, "o": order},
    ).one()
    return _expectation(row)


def seed_expectations(s: Session, path: Path = DEFAULT_EXPECTATIONS) -> tuple[int, int]:
    """Insert the default expectations; returns (inserted, already present)."""
    rows = json.loads(path.read_text(encoding="utf-8"))
    inserted = 0
    for r in rows:
        res = s.execute(
            text(
                "INSERT INTO stw_programme_expectations "
                "(expectation_id, programme_id, title, expectation_rule, ambition_level, display_order) "
                "VALUES (:expectation_id, :programme_id, :title, :expectation_rule, :ambition_level, :display_order) "
                "ON CONFLICT (expectation_id) DO NOTHING"
            ),
            r,
        )
        inserted += res.rowcount
    return inserted, len(rows) - inserted


# --- companies, exposure, active programmes --------------------------------------------------------------------

_EXPOSURE_SQL = """
SELECT h.company_id, ROUND(SUM(COALESCE(h.market_value_eur, 0))::numeric, 2) AS eur
FROM holdings h
JOIN (SELECT portfolio_id, MAX(as_of_date) AS d FROM holdings WHERE kind = 'portfolio' GROUP BY portfolio_id) l
  ON l.portfolio_id = h.portfolio_id AND l.d = h.as_of_date
WHERE h.kind = 'portfolio' AND h.company_id IS NOT NULL
GROUP BY h.company_id
"""

_LATEST_EVENTS_SQL = """
SELECT DISTINCT ON (company_uuid, programme_id) company_uuid, programme_id, action
FROM stw_programme_lifecycle_events
WHERE company_uuid IS NOT NULL {where}
ORDER BY company_uuid, programme_id, effective_at DESC, lifecycle_event_id DESC
"""

_OPEN_REVIEWS_SQL = """
SELECT review_id, company_uuid, review_type, review_status, analyst_id, four_eyes_required, interaction_class,
       coalition_role, rationale_memo, exposure_eur_snapshot, extension_metadata, created_at
FROM stw_selection_reviews
WHERE review_status IN ('Staged', 'Pending_Four_Eyes') AND company_uuid IS NOT NULL {where}
"""


def company_exists(s: Session, company_uuid: uuid.UUID) -> bool:
    return bool(s.execute(text("SELECT 1 FROM companies WHERE id = :c"), {"c": company_uuid}).first())


def company_name(s: Session, company_uuid: uuid.UUID) -> str | None:
    return s.execute(text("SELECT name FROM companies WHERE id = :c"), {"c": company_uuid}).scalar()


def active_programmes(s: Session, company_uuid: uuid.UUID | None = None) -> dict[str, list[str]]:
    where, params = ("AND company_uuid = :c", {"c": company_uuid}) if company_uuid else ("", {})
    out: dict[str, list[str]] = {}
    for r in s.execute(text(_LATEST_EVENTS_SQL.format(where=where)), params):
        if r.action in ACTIVE_ACTIONS:
            out.setdefault(str(r.company_uuid), []).append(r.programme_id)
    return {k: sorted(v) for k, v in out.items()}


def _review(r) -> dict:
    return {
        "review_id": r.review_id,
        "company_uuid": str(r.company_uuid),
        "review_type": r.review_type,
        "review_status": r.review_status,
        "analyst_id": r.analyst_id,
        "four_eyes_required": r.four_eyes_required,
        "interaction_class": r.interaction_class,
        "coalition_role": r.coalition_role,
        "rationale_memo": r.rationale_memo,
        "exposure_eur_snapshot": float(r.exposure_eur_snapshot),
        "actions": list((r.extension_metadata or {}).get("actions", [])),
        "created_at": _iso(r.created_at),
    }


def open_reviews(s: Session, company_uuid: uuid.UUID | None = None) -> dict[str, dict]:
    where, params = ("AND company_uuid = :c", {"c": company_uuid}) if company_uuid else ("", {})
    rows = s.execute(text(_OPEN_REVIEWS_SQL.format(where=where) + " ORDER BY created_at, review_id"), params)
    return {str(r.company_uuid): _review(r) for r in rows}


def _review_summary(rev: dict | None) -> dict | None:
    if rev is None:
        return None
    return {k: rev[k] for k in ("review_id", "review_status", "analyst_id", "four_eyes_required")} | {
        "action_count": len(rev["actions"])
    }


def _candidates(s: Session, company_uuid: uuid.UUID | None = None) -> list[dict]:
    exposure = {str(r.company_id): float(r.eur) for r in s.execute(text(_EXPOSURE_SQL))}
    active = active_programmes(s, company_uuid)
    reviews = open_reviews(s, company_uuid)
    sql = "SELECT id, name, sector, country FROM companies"
    params = {}
    if company_uuid:
        sql, params = sql + " WHERE id = :c", {"c": company_uuid}
    rows = []
    for c in s.execute(text(sql), params):
        cid = str(c.id)
        rows.append({
            "company_uuid": cid,
            "name": c.name,
            "sector": c.sector,
            "country": c.country,
            "exposure_eur": exposure.get(cid, 0.0),
            "active_programmes": active.get(cid, []),
            "open_review": _review_summary(reviews.get(cid)),
        })
    rows.sort(key=lambda r: (-r["exposure_eur"], r["name"] or "", r["company_uuid"]))
    return rows


def _in_queue(c: dict, queue: str) -> bool:
    if queue == "inclusion":
        return not c["active_programmes"]
    if queue == "continuation":
        return bool(c["active_programmes"])
    if queue == "staged":
        return c["open_review"] is not None
    return True


def list_candidates(s: Session, queue: str = "all", search: str = "", limit: int = 200) -> list[dict]:
    if queue not in QUEUES:
        raise LifecycleError(f"queue must be one of: {', '.join(QUEUES)}")
    needle = search.strip().lower()
    rows = [c for c in _candidates(s) if _in_queue(c, queue) and needle in (c["name"] or "").lower()]
    return rows[:limit]


# --- dossier and assessments ------------------------------------------------------------------------------------


def _event(r) -> dict:
    return {
        "lifecycle_event_id": r.lifecycle_event_id,
        "programme_id": r.programme_id,
        "action": r.action,
        "exit_reason_code": r.exit_reason_code,
        "actor_id": r.actor_id,
        "validator_id": r.validator_id,
        "review_id": r.review_id,
        "effective_at": _iso(r.effective_at),
    }


def _latest_assessments(s: Session, company_uuid: uuid.UUID) -> dict[str, dict]:
    rows = s.execute(
        text(
            "SELECT DISTINCT ON (expectation_id) expectation_id, status, observed_value, assessment_summary, "
            "assessed_by, assessed_at FROM stw_programme_assessments WHERE company_uuid = :c "
            "ORDER BY expectation_id, assessed_at DESC, assessment_id DESC"
        ),
        {"c": company_uuid},
    )
    return {
        r.expectation_id: {"status": r.status, "observed_value": r.observed_value,
                           "assessment_summary": r.assessment_summary, "assessed_by": r.assessed_by,
                           "assessed_at": _iso(r.assessed_at)}
        for r in rows
    }


_NO_DATA = {"status": "No Data", "observed_value": None, "assessment_summary": None, "assessed_by": None,
            "assessed_at": None}


def dossier(s: Session, company_uuid: uuid.UUID) -> dict:
    company = _candidates(s, company_uuid)[0]
    latest = _latest_assessments(s, company_uuid)
    active = set(company["active_programmes"])
    programmes = [
        {"programme_id": p["programme_id"], "label": p["label"], "active": p["programme_id"] in active,
         "expectations": [e | latest.get(e["expectation_id"], _NO_DATA) for e in p["expectations"]]}
        for p in list_programmes(s)
    ]
    history = [
        _event(r)
        for r in s.execute(
            text(
                "SELECT lifecycle_event_id, programme_id, action, exit_reason_code, actor_id, validator_id, review_id, "
                "effective_at FROM stw_programme_lifecycle_events WHERE company_uuid = :c "
                "ORDER BY effective_at DESC, lifecycle_event_id DESC"
            ),
            {"c": company_uuid},
        )
    ]
    return {"company": company, "programmes": programmes, "history": history,
            "open_review": open_reviews(s, company_uuid).get(str(company_uuid))}


def record_assessment(s: Session, company_uuid: uuid.UUID, expectation_id: str, status: str,
                      observed_value: str | None, summary: str | None, actor: str) -> dict:
    known = s.execute(
        text("SELECT 1 FROM stw_programme_expectations WHERE expectation_id = :e AND active"), {"e": expectation_id}
    ).first()
    if not known:
        raise KeyError(f"Unknown expectation {expectation_id}")
    r = s.execute(
        text(
            "INSERT INTO stw_programme_assessments (assessment_id, company_uuid, expectation_id, status, source_kind, "
            "observed_value, assessment_summary, assessed_by) VALUES (:a, :c, :e, :st, 'MANUAL', :o, :su, :by) "
            "RETURNING assessment_id, expectation_id, status, source_kind, observed_value, assessment_summary, "
            "assessed_by, assessed_at"
        ),
        {"a": _hex_id("pas"), "c": company_uuid, "e": expectation_id, "st": status, "o": observed_value,
         "su": summary, "by": actor},
    ).one()
    return {"assessment_id": r.assessment_id, "expectation_id": r.expectation_id, "status": r.status,
            "source_kind": r.source_kind, "observed_value": r.observed_value,
            "assessment_summary": r.assessment_summary, "assessed_by": r.assessed_by,
            "assessed_at": _iso(r.assessed_at)}


# --- staging and ratification ------------------------------------------------------------------------------------


def _check_known(s: Session, a: dict) -> None:
    """Check 3 of the spec's D5."""
    if not _programme_active(s, a["programme_id"]):
        raise LifecycleError(f"Unknown programme {a['programme_id']}")


def _check_active(a: dict, active: set[str]) -> None:
    """Checks 6 and 7 of D5."""
    pid, act = a["programme_id"], a["action"]
    if act in ("INCLUDE", "DECLINE_MONITOR") and pid in active:
        raise LifecycleError(f"Programme {pid} is already active for this company")
    if act in ("CONTINUE", "TERMINATE") and pid not in active:
        raise LifecycleError(f"Programme {pid} is not active for this company")


def _check_fields(a: dict) -> None:
    """Checks 4 and 5 of D5."""
    if a["action"] == "TERMINATE" and a.get("exit_reason_code") not in EXIT_REASON_CODES:
        raise LifecycleError(f"TERMINATE needs exit_reason_code, one of: {', '.join(EXIT_REASON_CODES)}")
    if a["action"] == "DECLINE_MONITOR" and not (a.get("non_selection_rationale") or "").strip():
        raise LifecycleError("DECLINE_MONITOR needs a non_selection_rationale")


def _check_promoted(s: Session, a: dict) -> None:
    """Check 8 of D5."""
    for eid in a.get("promoted_expectation_ids") or []:
        ok = s.execute(
            text("SELECT 1 FROM stw_programme_expectations WHERE expectation_id = :e AND programme_id = :p AND active"),
            {"e": eid, "p": a["programme_id"]},
        ).first()
        if not ok:
            raise LifecycleError(f"Expectation {eid} does not belong to programme {a['programme_id']}")


def validate_actions(s: Session, company_uuid: uuid.UUID, actions: list[dict]) -> None:
    if not actions:
        raise LifecycleError("At least one lifecycle action is required")
    seen: set[str] = set()
    for a in actions:
        if a["programme_id"] in seen:
            raise LifecycleError(f"Programme {a['programme_id']} appears twice")
        seen.add(a["programme_id"])
    active = set(active_programmes(s, company_uuid).get(str(company_uuid), []))
    for a in actions:
        _check_known(s, a)
        _check_fields(a)
        _check_active(a, active)
        _check_promoted(s, a)


def stage_review(s: Session, company_uuid: uuid.UUID, *, actions: list[dict], analyst_id: str, review_type: str,
                 interaction_class: str, coalition_role: str, rationale_memo: str) -> dict:
    s.execute(text("SELECT pg_advisory_xact_lock(hashtext(:k))"), {"k": f"stw_selection:{company_uuid}"})
    validate_actions(s, company_uuid, actions)
    four_eyes = any(a["action"] in FOUR_EYES_ACTIONS for a in actions)
    exposure = _candidates(s, company_uuid)[0]["exposure_eur"]
    s.execute(
        text("DELETE FROM stw_selection_reviews WHERE company_uuid = :c AND review_status IN "
             "('Staged', 'Pending_Four_Eyes')"),
        {"c": company_uuid},
    )
    s.execute(
        text(
            "INSERT INTO stw_selection_reviews (review_id, source, company_uuid, scope, review_type, "
            "exposure_eur_snapshot, policy_version, interaction_class, coalition_role, rationale_memo, analyst_id, "
            "four_eyes_required, review_status, extension_metadata) VALUES (:r, 'app', :c, 'house', :rt, :x, 'v0', "
            ":ic, :cr, :m, :an, :fe, :st, CAST(:meta AS jsonb))"
        ),
        {"r": _hex_id("rev"), "c": company_uuid, "rt": review_type, "x": exposure, "ic": interaction_class,
         "cr": coalition_role, "m": rationale_memo, "an": analyst_id, "fe": four_eyes,
         "st": "Pending_Four_Eyes" if four_eyes else "Staged", "meta": json.dumps({"actions": actions})},
    )
    return open_reviews(s, company_uuid)[str(company_uuid)]


def withdraw_review(s: Session, company_uuid: uuid.UUID) -> int:
    return s.execute(
        text("DELETE FROM stw_selection_reviews WHERE company_uuid = :c AND review_status IN "
             "('Staged', 'Pending_Four_Eyes')"),
        {"c": company_uuid},
    ).rowcount


def ratify_review(s: Session, company_uuid: uuid.UUID, review: dict, ratifier: str) -> dict:
    """Write the review's lifecycle events and mark it ratified (D8). The caller ran the four-eyes check."""
    still_open = s.execute(  # row lock: a second ratify waits, then finds the review no longer open
        text("SELECT 1 FROM stw_selection_reviews WHERE review_id = :r AND review_status IN "
             "('Staged', 'Pending_Four_Eyes') FOR UPDATE"),
        {"r": review["review_id"]},
    ).first()
    if not still_open:
        raise LifecycleError(f"No open review for company {company_uuid}")
    active = set(active_programmes(s, company_uuid).get(str(company_uuid), []))
    for a in review["actions"]:
        _check_known(s, a)
        _check_active(a, active)
    name = company_name(s, company_uuid)
    analyst = review["analyst_id"]
    validator = ratifier if ratifier != analyst else None
    events = []
    for n, a in enumerate(review["actions"]):
        r = s.execute(
            text(
                "INSERT INTO stw_programme_lifecycle_events (lifecycle_event_id, source, review_id, company_uuid, "
                "company_name, programme_id, action, exit_reason_code, non_selection_rationale, "
                "promoted_expectation_ids, actor_id, validator_id, effective_at) "
                "VALUES (:id, 'app', :rv, :c, :n, :p, :a, :x, :ns, :pe, :actor, :val, "
                "now() + make_interval(secs => :seq * 0.000001)) "
                "RETURNING lifecycle_event_id, programme_id, action, exit_reason_code, actor_id, "
                "validator_id, review_id, effective_at"
            ),
            {"id": _hex_id("lce"), "rv": review["review_id"], "c": company_uuid, "n": name, "p": a["programme_id"],
             "a": a["action"], "x": a.get("exit_reason_code"), "ns": a.get("non_selection_rationale"),
             "pe": list(a.get("promoted_expectation_ids") or []), "actor": analyst, "val": validator, "seq": n},
        ).one()
        events.append(_event(r))
    s.execute(
        text("UPDATE stw_selection_reviews SET review_status = 'Ratified', ratified_by = :by, ratified_at = now() "
             "WHERE review_id = :r"),
        {"by": ratifier, "r": review["review_id"]},
    )
    return {"review_id": review["review_id"], "review_status": "Ratified", "ratified_by": ratifier, "events": events}
