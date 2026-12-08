"""Assessment runs, four-eyes rating overrides and the CSV export (spec Screen 6, D10, D11, D12, D16).

A run evaluates the project's ratified scorecard (D10) over every company with inputs or Argus values (D21) and keeps the
result: one snapshot row plus one score row per company, whose `override` column holds the override proposals.
"""

from __future__ import annotations

import csv
import io
import uuid

from sqlalchemy import select

from arp.db.postgres_models import AssessmentIssuerScoreModel, AssessmentSnapshotModel
from arp.domains.transition.argus_values import project_companies
from arp.domains.transition.audit import company_audit
from arp.domains.transition.inputs import COMPANY_FIELDS
from arp.domains.transition.overlays import barrier_matrix, indicators
from arp.domains.transition.projects import get_project
from arp.domains.transition.scorecard.definition import ScorecardDefinition, scale_of
from arp.domains.transition.scorecard.engine import evaluate_scorecard
from arp.domains.transition.scorecards import latest_ratified
from arp.domains.transition.store import Forbidden, Invalid, NotFound, csv_text, now, tx

CSV_TAIL = ("abatement_on_l_or_m_tech_pct", "coverage_pct", "override_status")


def _rank_key(row: dict) -> tuple:
    """D11: composite descending (no score last), ties by company name ascending."""
    composite = row["composite"]
    return (composite is None, -(composite or 0.0), row["company"])


def run_assessment(project_id: str, by: str) -> dict:
    get_project(project_id)
    scorecard_id, version, definition = latest_ratified(project_id)
    stored = project_companies(project_id)
    matrix, items = barrier_matrix(project_id), indicators(project_id)
    audits = {ref: company_audit(project_id, ref, inputs, matrix, items) for ref, inputs in stored.items()}
    values = {ref: {**(inputs.get("indicators") or {}),
                    **{f: inputs.get(f) for f in COMPANY_FIELDS},
                    "abatement_on_l_or_m_tech_pct": audits[ref]["abatement_on_l_or_m_tech_pct"]}
              for ref, inputs in stored.items()}
    results = evaluate_scorecard(definition, values)
    rows = []
    for ref, result in results.items():
        audit = audits[ref]
        rows.append({**result, "issuer_ref": ref, "company": audit["company"], "sector": audit["sector"],
                     "abatement_on_l_or_m_tech_pct": audit["abatement_on_l_or_m_tech_pct"],
                     "coverage_pct": stored[ref].get("coverage_pct"),
                     "levers": [{"name": lv.get("name"), "verdict": lv["verdict"]} for lv in audit["levers"]]})
    rows.sort(key=_rank_key)
    assessment_id = f"asm_{uuid.uuid4().hex[:12]}"
    with tx() as session:
        session.add(AssessmentSnapshotModel(
            assessment_id=assessment_id, project_id=project_id, scorecard_id=scorecard_id, scorecard_version=version,
            payload={"definition": definition.model_dump(mode="json"), "created_by": by, "created_at": now()}))
        for rank, row in enumerate(rows, 1):
            session.add(AssessmentIssuerScoreModel(assessment_id=assessment_id, issuer_ref=row["issuer_ref"],
                                                   project_id=project_id, payload={**row, "rank": rank}))
    return get_assessment(project_id, assessment_id)


def _override_view(row: AssessmentIssuerScoreModel, letters: dict[str, str]) -> dict:
    """The row as served: a ratified override replaces the letter and grade; `override_status` follows the newest
    override."""
    out = dict(row.payload)
    proposals = (row.override or {}).get("proposals", [])
    ratified = sorted((p for p in proposals if p["status"] == "ratified"), key=lambda p: p["ratified_at"])
    out["computed_letter_rating"] = out["letter_rating"]
    if ratified:
        out["letter_rating"] = ratified[-1]["letter_rating"]
        out["stewardiq_grade"] = letters.get(out["letter_rating"], out["stewardiq_grade"])
    out["override_status"] = proposals[-1]["status"] if proposals else None
    out["overrides"] = proposals
    return out


def _snapshot(session, project_id: str, assessment_id: str) -> AssessmentSnapshotModel:
    snap = session.get(AssessmentSnapshotModel, assessment_id)
    if snap is None or snap.project_id != project_id:
        raise NotFound(f"unknown assessment {assessment_id}")
    return snap


def _letters(snap: AssessmentSnapshotModel) -> dict[str, str]:
    scale = scale_of(ScorecardDefinition.model_validate(snap.payload["definition"]))
    return {b.letter: b.stewardiq_grade for b in scale.bands}


def get_assessment(project_id: str, assessment_id: str) -> dict:
    get_project(project_id)
    with tx() as session:
        snap = _snapshot(session, project_id, assessment_id)
        letters = _letters(snap)
        rows = session.scalars(select(AssessmentIssuerScoreModel).where(
            AssessmentIssuerScoreModel.assessment_id == assessment_id))
        companies = sorted((_override_view(r, letters) for r in rows), key=lambda c: c["rank"])
        return {"assessment_id": assessment_id, "project_id": project_id, "scorecard_id": snap.scorecard_id,
                "scorecard_version": snap.scorecard_version, "created_at": snap.payload.get("created_at"),
                "created_by": snap.payload.get("created_by"),
                "groups": [g["id"] for g in snap.payload["definition"]["groups"]],
                "definition": snap.payload["definition"], "companies": companies}


def list_assessments(project_id: str) -> list[dict]:
    get_project(project_id)
    with tx() as session:
        snaps = session.scalars(select(AssessmentSnapshotModel).where(AssessmentSnapshotModel.project_id == project_id)
                                .order_by(AssessmentSnapshotModel.created_at.desc()))
        return [{"assessment_id": s.assessment_id, "scorecard_id": s.scorecard_id,
                 "scorecard_version": s.scorecard_version, "created_at": s.payload.get("created_at")} for s in snaps]


def _issuer(session, assessment_id: str, ref: str) -> AssessmentIssuerScoreModel:
    row = session.get(AssessmentIssuerScoreModel, (assessment_id, ref), with_for_update=True)
    if row is None:
        raise NotFound(f"{ref} is not in assessment {assessment_id}")
    return row


def propose_override(project_id: str, assessment_id: str, body: dict, by: str) -> dict:
    get_project(project_id)
    with tx() as session:
        snap = _snapshot(session, project_id, assessment_id)
        if body["letter_rating"] not in _letters(snap):
            raise Invalid(f"letter_rating {body['letter_rating']} is not on the scorecard's scale")
        row = _issuer(session, assessment_id, body["issuer_ref"])
        proposal = {"override_id": f"ovr_{uuid.uuid4().hex[:12]}", "issuer_ref": body["issuer_ref"],
                    "letter_rating": body["letter_rating"], "rationale": body["rationale"],
                    "evidence_url": body.get("evidence_url"), "status": "proposed", "proposed_by": by,
                    "proposed_at": now(), "ratified_by": None, "ratified_at": None}
        older = [{**p, "status": "superseded"} if p["status"] == "proposed" else p
                 for p in (row.override or {}).get("proposals", [])]  # one open proposal per company
        row.override = {"proposals": [*older, proposal]}
        return proposal


def ratify_override(project_id: str, assessment_id: str, override_id: str, by: str) -> dict:
    get_project(project_id)
    with tx() as session:
        _snapshot(session, project_id, assessment_id)
        rows = session.scalars(select(AssessmentIssuerScoreModel).where(
            AssessmentIssuerScoreModel.assessment_id == assessment_id).with_for_update())
        for row in rows:
            proposals = [dict(p) for p in (row.override or {}).get("proposals", [])]
            match = next((p for p in proposals if p["override_id"] == override_id), None)
            if match is None:
                continue
            if match["status"] != "proposed":
                raise Invalid(f"override {override_id} is {match['status']}")
            if match["proposed_by"] == by:  # D12
                raise Forbidden("four-eyes: the proposer cannot ratify their own override")
            match.update(status="ratified", ratified_by=by, ratified_at=now())
            row.override = {"proposals": proposals}
            return match
    raise NotFound(f"unknown override {override_id}")


def _cell(value) -> str:
    return "" if value is None else str(value)


def export_csv(project_id: str, assessment_id: str) -> str:
    """D16: header, then one line per company in rank order."""
    assessment = get_assessment(project_id, assessment_id)
    groups = assessment["groups"]
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(["rank", "issuer_ref", "company", "composite_score", "letter_rating", *groups, *CSV_TAIL])
    for c in assessment["companies"]:
        writer.writerow([c["rank"], csv_text(c["issuer_ref"]), csv_text(c["company"]), _cell(c["composite"]), _cell(c["letter_rating"]),
                         *(_cell(c["groups"].get(g, {}).get("score")) for g in groups),
                         *(_cell(c.get(f)) for f in CSV_TAIL)])
    return out.getvalue()
