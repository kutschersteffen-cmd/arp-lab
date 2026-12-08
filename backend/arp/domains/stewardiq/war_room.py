"""Issuer War-Room (spec `stewardiq-issuer-war-room-design`): everything StewardIQ holds on one registry company.

Read-only. The `0004_stewardiq_voice` tables and columns have no ORM classes, so every query is plain SQL.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import bindparam, text
from sqlalchemy.orm import Session


@dataclass(frozen=True)
class Barriers:
    """Transition Intel's barrier dataset, passed in by the API router so StewardIQ does not import Transition
    (whose facade imports StewardIQ): `sectors()` lists the sector names, `scores(sector=...)` their cells."""

    sectors: Callable[[], list[str]]
    scores: Callable[..., list]


NO_BARRIERS = Barriers(sectors=list, scores=lambda **_: [])


class UnknownCompany(LookupError):
    """The UUID names no `companies` row."""


KINDS = ("all", "dialogue", "commitment", "vote")
_STATUS_OF_ACTION = {
    "INCLUDE": "enrolled", "CONTINUE": "enrolled", "PROPOSE": "proposed",
    "TERMINATE": "exited", "REMOVE": "exited", "DECLINE_MONITOR": "exited",
}
_REGION_SHORT = {"European Union": "EU", "United States": "US", "China": "China"}
_COUNTS = {"open": ("open", "Monitoring"), "fulfilled": ("verified", "Fulfilled"), "broken": ("Broken", "missed")}


def _json(value):
    if isinstance(value, datetime | date):
        return value.isoformat()
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, uuid.UUID):
        return str(value)
    return value


def _rows(session: Session, sql: str, **params) -> list[dict]:
    stmt = text(sql)
    for name, value in params.items():
        if isinstance(value, list | tuple):
            stmt = stmt.bindparams(bindparam(name, expanding=True))
    return [{k: _json(v) for k, v in r.items()} for r in session.execute(stmt, params).mappings()]


def _company(session: Session, cuuid: uuid.UUID) -> dict:
    rows = _rows(session, "SELECT id, name, sector, country FROM companies WHERE id = :u", u=cuuid)
    if not rows:
        raise UnknownCompany(str(cuuid))
    return rows[0]


def _isins(session: Session, cuuid: uuid.UUID) -> list[str]:
    return [r["value"] for r in _rows(
        session, "SELECT value FROM company_identifiers WHERE company_id = :u AND scheme = 'ISIN' AND valid_to IS NULL",
        u=cuuid)]


def _stw_companies(session: Session, cuuid: uuid.UUID, isins: list[str]) -> list[str]:
    keys = [f"isin_{v}" for v in isins] or [""]
    return [r["company_id"] for r in _rows(
        session, "SELECT company_id FROM stw_companies WHERE company_uuid = :u OR company_id IN :keys", u=cuuid, keys=keys)]


def _engagements(session: Session, cuuid: uuid.UUID, stw: list[str]) -> list[dict]:
    return _rows(session, """
        SELECT engagement_id, theme, status, interaction_class, voice_eligible, collaboration_mode, coalition_role,
               max_allowed_influence, started_at
        FROM stw_engagements WHERE company_uuid = :u OR company_id IN :stw
        ORDER BY started_at NULLS LAST, engagement_id""", u=cuuid, stw=stw or [""])


def _by_engagement(session: Session, sql: str, eng_ids: list[str]) -> list[dict]:
    return _rows(session, sql, e=eng_ids) if eng_ids else []


def _programmes(session: Session, cuuid: uuid.UUID, objectives: list[dict]) -> list[dict]:
    latest = {r["programme_id"]: r["action"] for r in _rows(session, """
        SELECT DISTINCT ON (programme_id) programme_id, action FROM stw_programme_lifecycle_events
        WHERE company_uuid = :u ORDER BY programme_id, effective_at DESC, lifecycle_event_id DESC""", u=cuuid)}
    out = []
    for p in _rows(session, "SELECT programme_id, label FROM stw_programmes WHERE active ORDER BY programme_id"):
        n = sum(1 for o in objectives if o["programme_id"] == p["programme_id"])
        action = latest.get(p["programme_id"])
        status = _STATUS_OF_ACTION.get(action, "none") if action else ("enrolled" if n else "none")
        out.append({**p, "status": status, "objective_count": n})
    return out


def _watchdog(commitments: list[dict]) -> dict:
    counts = {"total": len(commitments)}
    counts.update({k: sum(1 for c in commitments if c["status"] in v) for k, v in _COUNTS.items()})
    return {"commitments": commitments, "counts": counts}


def _sector_barriers(session: Session, sector: str | None, src: Barriers) -> dict:
    known = {s.lower(): s for s in src.sectors()}
    wanted: set[str] = set()
    if sector:
        wanted |= {r["linked_barrier_sector"] for r in _rows(session, """
            SELECT linked_barrier_sector FROM stw_sector_material_risks
            WHERE lower(sector_code) = lower(:s) AND linked_barrier_sector IS NOT NULL""", s=sector)}
        wanted.add(sector)
    matched = sorted({known[w.lower()] for w in wanted if w.lower() in known})
    barriers = []
    for s in matched:
        for b in src.scores(sector=s):
            barriers.append({
                "code": b.code, "sector": b.sector, "region": _REGION_SHORT.get(b.region.value, b.region.value),
                "category": b.category.value, "criterion": b.criterion, "rating": b.rating.value,
                "confidence": b.confidence.value, "last_verified": b.last_verified,
            })
    barriers.sort(key=lambda b: (b["sector"], b["region"], b["code"]))
    return {"sector": matched[0] if matched else None, "barriers": barriers}


def _votes(session: Session, cuuid: uuid.UUID, stw: list[str], isins: list[str]) -> list[dict]:
    votes = _rows(session, """
        SELECT vd.decision_id, vm.meeting_date, vi.item_number, vi.description, vd.vote, vd.against_management,
               vd.decided_by, vi.item_id
        FROM vote_decisions vd JOIN vote_items vi ON vi.item_id = vd.item_id
        JOIN vote_meetings vm ON vm.meeting_id = vi.meeting_id
        WHERE vm.company_uuid = :u OR vm.company_id IN :stw OR vm.isin IN :isins
        ORDER BY vm.meeting_date DESC NULLS LAST, vi.item_number, vd.decision_id""",
        u=cuuid, stw=stw or [""], isins=isins or [""])
    links: dict[str, list[str]] = {}
    if votes:
        for r in _rows(session, "SELECT vote_item_id, objective_id FROM stw_objective_vote_links WHERE vote_item_id IN :i",
                       i=sorted({v["item_id"] for v in votes})):
            links.setdefault(r["vote_item_id"], []).append(r["objective_id"])
    for v in votes:
        v["linked_objective_ids"] = sorted(links.get(v.pop("item_id"), []))
    return votes


class _Issuer:
    """The rows that belong to one issuer (spec "Which rows belong to an issuer")."""

    def __init__(self, session: Session, cuuid: uuid.UUID) -> None:
        self.session, self.cuuid = session, cuuid
        self.company = _company(session, cuuid)
        self.isins = _isins(session, cuuid)
        self.stw = _stw_companies(session, cuuid, self.isins)
        self.engagements = _engagements(session, cuuid, self.stw)
        self.eng_ids = [e["engagement_id"] for e in self.engagements]

    def activities(self) -> list[dict]:
        return _by_engagement(self.session, """
            SELECT activity_id, occurred_at, summary, logged_by FROM stw_activities WHERE engagement_id IN :e""",
            self.eng_ids)

    def commitments(self) -> list[dict]:
        return _by_engagement(self.session, """
            SELECT commitment_id, engagement_id, text, status, watchdog_verdict, verified_doc_id, verified_xbrl_tag,
                   target_date, made_at, recorded_by
            FROM stw_commitments WHERE engagement_id IN :e ORDER BY made_at NULLS LAST, commitment_id""", self.eng_ids)

    def votes(self) -> list[dict]:
        return _votes(self.session, self.cuuid, self.stw, self.isins)


def war_room(session: Session, cuuid: uuid.UUID, barriers: Barriers = NO_BARRIERS) -> dict:
    iss = _Issuer(session, cuuid)
    objectives = _by_engagement(session, """
        SELECT objective_id, engagement_id, description, programme_id, objective_status, milestone_progress_pct
        FROM stw_objectives WHERE engagement_id IN :e ORDER BY engagement_id, objective_id""", iss.eng_ids)
    commitments = [{k: c[k] for k in c if k not in ("made_at", "recorded_by")} for c in iss.commitments()]
    identifiers = {r["scheme"]: r["value"] for r in _rows(
        session, "SELECT scheme, min(value) AS value FROM company_identifiers WHERE company_id = :u AND valid_to IS NULL "
        "GROUP BY scheme ORDER BY scheme",
        u=cuuid)}
    assessments = _rows(session, """
        SELECT DISTINCT ON (a.expectation_id) a.assessment_id, a.expectation_id, x.programme_id, a.status,
               a.source_kind, a.observed_value, a.assessed_at
        FROM stw_programme_assessments a JOIN stw_programme_expectations x ON x.expectation_id = a.expectation_id
        WHERE a.company_uuid = :u ORDER BY a.expectation_id, a.assessed_at DESC, a.assessment_id DESC""", u=cuuid)
    voice = _by_engagement(session, """
        SELECT assessment_id, objective_id, engagement_id, assessment_date, influence_level, validation_required,
               validation_status, assessed_by, validator_name
        FROM stw_evidence_assessments WHERE engagement_id IN :e
        ORDER BY assessment_date DESC, created_at DESC, assessment_id""", iss.eng_ids)
    c = iss.company
    return {
        "company_uuid": c["id"], "issuer_name": c["name"], "sector": c["sector"], "country": c["country"],
        "identifiers": identifiers,
        "programmes": _programmes(session, cuuid, objectives),
        "engagements": iss.engagements,
        "objectives": objectives,
        "watchdog": _watchdog(commitments),
        "programme_assessments": assessments,
        "voice_assessments": voice,
        "sector_barriers": _sector_barriers(session, c["sector"], barriers),
        "votes": [{k: v[k] for k in v if k != "decided_by"} for v in iss.votes()],
    }


def issuers(session: Session, q: str | None = None) -> list[dict]:
    """Registry companies with at least one linked engagement, by name."""
    rows = _rows(session, """
        WITH links AS (
            SELECT e.engagement_id, c.id AS company_uuid
            FROM stw_engagements e
            LEFT JOIN stw_companies s ON s.company_id = e.company_id
            LEFT JOIN company_identifiers ci
              ON ci.scheme = 'ISIN' AND ci.valid_to IS NULL AND 'isin_' || ci.value = e.company_id
            JOIN companies c ON c.id = e.company_uuid OR c.id = s.company_uuid OR c.id = ci.company_id
        )
        SELECT c.id AS company_uuid, c.name, c.sector, c.country, count(DISTINCT l.engagement_id) AS engagement_count
        FROM links l JOIN companies c ON c.id = l.company_uuid
        WHERE :q = '' OR c.name ILIKE '%' || :q || '%'
        GROUP BY c.id, c.name, c.sector, c.country
        ORDER BY c.name, c.id LIMIT 200""", q=(q or "").strip())
    return rows


def _item(id_, kind, occurred_at, summary, actor) -> dict:
    return {"id": id_, "kind": kind, "occurred_at": occurred_at, "summary": summary, "actor": actor}


def history(session: Session, cuuid: uuid.UUID, kind: str = "all") -> list[dict]:
    if kind not in KINDS:
        raise ValueError("kind must be one of: " + ", ".join(KINDS))
    iss = _Issuer(session, cuuid)
    items: list[dict] = []
    if kind in ("all", "dialogue"):
        items += [_item(a["activity_id"], "dialogue", a["occurred_at"], a["summary"], a["logged_by"])
                  for a in iss.activities()]
    if kind in ("all", "commitment"):
        items += [_item(c["commitment_id"], "commitment", c["made_at"], f"{c['status']}: {c['text']}", c["recorded_by"])
                  for c in iss.commitments()]
    if kind in ("all", "vote"):
        items += [_item(v["decision_id"], "vote", v["meeting_date"],
                        f"Item {v['item_number']}: {v['description']} ({v['vote']})", v["decided_by"])
                  for v in iss.votes()]
    items.sort(key=lambda i: i["id"])
    items.sort(key=lambda i: i["occurred_at"] or "", reverse=True)
    # nulls last: a stable second pass moves the undated items behind the dated ones
    items.sort(key=lambda i: i["occurred_at"] is None)
    return items


def brief(session: Session, cuuid: uuid.UUID, barriers: Barriers = NO_BARRIERS) -> str:
    w = war_room(session, cuuid, barriers)
    enrolled = [p["label"] for p in w["programmes"] if p["status"] == "enrolled"]
    n = w["watchdog"]["counts"]
    latest = w["voice_assessments"][0] if w["voice_assessments"] else None
    voice = (f"L{latest['influence_level']} {latest['validation_status']} ({latest['assessment_date']})"
             if latest else "none")
    lines = [
        f"# PM brief: {w['issuer_name']}",
        f"Sector: {w['sector'] or 'Unclassified'} | Country: {w['country'] or 'n/a'}",
        f"Programmes enrolled: {', '.join(enrolled) or 'none'}",
        f"Engagements: {len(w['engagements'])} ({sum(1 for e in w['engagements'] if e['voice_eligible'])} VOICE-eligible)",
        f"Commitments: {n['open']} open, {n['fulfilled']} fulfilled, {n['broken']} broken",
        f"Latest VOICE assessment: {voice}",
        f"Low-feasibility barriers: {sum(1 for b in w['sector_barriers']['barriers'] if b['rating'] == 'L')}",
        f"Votes against management: {sum(1 for v in w['votes'] if v['against_management'])} of {len(w['votes'])}",
    ]
    return "\n".join(lines) + "\n"
