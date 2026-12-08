"""Versioned scorecard store (D10) and the preview endpoint's evaluation (D22). The store does not look the project
up: the transition router does, and ratings (ratings.py) keep their rows here under a project id of their own."""

from __future__ import annotations

import copy
import uuid
from typing import Any

from pydantic import ValidationError
from sqlalchemy import select

from arp.db.postgres_models import ScorecardModel
from arp.domains.transition.audit import company_audit
from arp.domains.transition.inputs import COMPANY_FIELDS, stored_inputs
from arp.domains.transition.overlays import barrier_matrix
from arp.domains.transition.projects import get_project
from arp.domains.transition.scorecard.definition import ScorecardDefinition, weight_error
from arp.domains.transition.scorecard.engine import evaluate_scorecard
from arp.domains.transition.store import Conflict, Invalid, NotFound, tx

COMPUTED_FIELDS = (*COMPANY_FIELDS, "abatement_on_l_or_m_tech_pct")


def parse_definition(raw: Any, *, for_save: bool) -> ScorecardDefinition:
    """422 (Invalid) on a bad definition; saving also needs group weights that sum to 100 (D9)."""
    try:
        definition = ScorecardDefinition.model_validate(raw)
    except ValidationError as exc:
        raise Invalid("; ".join(f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in exc.errors())) from None
    if for_save and (error := weight_error(definition)):
        raise Invalid(error)
    return definition


def _definition_of(body: dict) -> dict:
    """POST/PUT bodies carry the definition under `scorecard` (as preview does) or at the top level."""
    return body["scorecard"] if isinstance(body.get("scorecard"), dict) else {k: v for k, v in body.items() if k != "name"}


def _columns(definition: ScorecardDefinition) -> dict:
    data = definition.model_dump(mode="json")
    return {
        "groups_jsonb": [{k: v for k, v in g.items() if k != "indicators"} for g in data["groups"]],
        "indicator_rules_jsonb": {g["id"]: g["indicators"] for g in data["groups"]},
        "conditional_functions_jsonb": data["gates"],
        "rating_scale_jsonb": data["rating_scale"],
    }


def _definition(row: ScorecardModel) -> dict:
    gates = row.conditional_functions_jsonb or {}
    if gates.get("format") == 2:  # a rating of format 2 (spec rating-builder-2): the columns hold pillars and rules
        return {"pillars": row.groups_jsonb, "rules": gates["rules"], "rating_scale": row.rating_scale_jsonb,
                "provisional_below": gates["provisional_below"]}
    groups = [{**g, "indicators": row.indicator_rules_jsonb.get(g["id"], [])} for g in row.groups_jsonb]
    return {"groups": groups, "rating_scale": row.rating_scale_jsonb, "gates": row.conditional_functions_jsonb}


def _copy_of(row: ScorecardModel) -> dict:
    """The row's definition columns, for the next version."""
    if (row.conditional_functions_jsonb or {}).get("format") == 2:
        return {c: copy.deepcopy(getattr(row, c)) for c in ("groups_jsonb", "indicator_rules_jsonb",
                                                            "conditional_functions_jsonb", "rating_scale_jsonb")}
    return _columns(ScorecardDefinition.model_validate(_definition(row)))


def _version(row: ScorecardModel) -> dict:
    return {"version": row.version, "status": row.status, "definition": _definition(row),
            "created_by": row.created_by, "ratified_by": row.ratified_by}


def _rows(session, project_id: str, scorecard_id: str) -> list[ScorecardModel]:
    rows = list(session.scalars(select(ScorecardModel).where(
        ScorecardModel.project_id == project_id, ScorecardModel.scorecard_id == scorecard_id
    ).order_by(ScorecardModel.version)))
    if not rows:
        raise NotFound(f"unknown scorecard {scorecard_id}")
    return rows


def _summary(rows: list[ScorecardModel]) -> dict:
    latest = rows[-1]
    return {"id": latest.scorecard_id, "scorecard_id": latest.scorecard_id, "name": latest.name,
            "version": latest.version, "status": latest.status, "versions": [_version(r) for r in rows]}


def create_scorecard(project_id: str, body: dict, by: str, id_prefix: str = "sc", columns: dict | None = None) -> dict:
    """`columns` are the row's columns of an already validated definition (ratings of format 2); else `body` holds it."""
    columns = columns or _columns(parse_definition(_definition_of(body), for_save=True))
    with tx() as session:
        row = ScorecardModel(scorecard_id=f"{id_prefix}_{uuid.uuid4().hex[:12]}", version=1, project_id=project_id,
                             name=body.get("name") or "Scorecard", status="draft", created_by=by, **columns)
        session.add(row)
        session.flush()
        return _summary([row])


def list_scorecards(project_id: str) -> list[dict]:
    with tx() as session:
        rows = session.scalars(select(ScorecardModel).where(ScorecardModel.project_id == project_id)
                               .order_by(ScorecardModel.created_at, ScorecardModel.version))
        by_id: dict[str, list[ScorecardModel]] = {}
        for row in rows:
            by_id.setdefault(row.scorecard_id, []).append(row)
        return [_summary(versions) for versions in by_id.values()]


def get_scorecard(project_id: str, scorecard_id: str) -> dict:
    with tx() as session:
        return _summary(_rows(session, project_id, scorecard_id))


def new_version(project_id: str, scorecard_id: str, body: dict | None, by: str, columns: dict | None = None) -> dict:
    """A new draft `v + 1`: the body's definition (or `columns`, see create_scorecard), else a copy of the latest."""
    if columns is None and body:
        columns = _columns(parse_definition(_definition_of(body), for_save=True))
    with tx() as session:
        rows = _rows(session, project_id, scorecard_id)
        latest = rows[-1]
        columns = columns or _copy_of(latest)
        row = ScorecardModel(scorecard_id=scorecard_id, version=latest.version + 1, project_id=project_id,
                             name=(body or {}).get("name") or latest.name, status="draft", created_by=by, **columns)
        session.add(row)
        session.flush()
        return _version(row)


def _one(session, project_id: str, scorecard_id: str, version: int) -> ScorecardModel:
    row = next((r for r in _rows(session, project_id, scorecard_id) if r.version == version), None)
    if row is None:
        raise NotFound(f"scorecard {scorecard_id} has no version {version}")
    if row.status == "ratified":
        raise Conflict(f"scorecard version {version} is ratified")
    return row


def update_version(project_id: str, scorecard_id: str, version: int, body: dict, by: str,
                   columns: dict | None = None) -> dict:
    with tx() as session:
        row = _one(session, project_id, scorecard_id, version)
        columns = columns or _columns(parse_definition(_definition_of(body), for_save=True))
        for column, value in columns.items():
            setattr(row, column, value)
        row.name = body.get("name") or row.name
        return _version(row)


def ratify_version(project_id: str, scorecard_id: str, version: int, by: str) -> dict:
    with tx() as session:
        row = _one(session, project_id, scorecard_id, version)
        row.status, row.ratified_by = "ratified", by
        return _version(row)


def preview(project_id: str, body: dict) -> dict:
    """Evaluate an unsaved definition over `values`; company fields not given come from the stored inputs."""
    get_project(project_id)
    definition = parse_definition(body.get("scorecard"), for_save=False)
    values = body.get("values") or {}
    if not isinstance(values, dict) or not all(isinstance(v, dict) for v in values.values()):
        raise Invalid("values must map each company ref to an object of indicator values")
    return {"companies": evaluate_scorecard(definition, company_values(project_id, values))}


def company_values(project_id: str, values: dict[str, dict]) -> dict[str, dict]:
    """`values` per company, filled with the stored company fields and the audit's abatement share where not
    given (D22)."""
    stored = stored_inputs(project_id)
    matrix = None
    companies = {}
    for ref, given in values.items():
        saved = dict(stored.get(ref, {}))
        if saved.get("levers") and "abatement_on_l_or_m_tech_pct" not in given:
            matrix = matrix if matrix is not None else barrier_matrix(project_id)
            saved["abatement_on_l_or_m_tech_pct"] = company_audit(project_id, ref, saved, matrix, [])[
                "abatement_on_l_or_m_tech_pct"]
        companies[ref] = {**{f: saved.get(f) for f in COMPUTED_FIELDS if saved.get(f) is not None}, **given}
    return companies


def latest_ratified(project_id: str) -> tuple[str, int, ScorecardDefinition]:
    """D10: the highest ratified version of the project's most recently ratified scorecard. The table keeps no
    ratification time, so "most recently" is read as the scorecard whose newest ratified version was created
    last."""
    with tx() as session:
        rows = list(session.scalars(select(ScorecardModel).where(
            ScorecardModel.project_id == project_id, ScorecardModel.status == "ratified")))
        if not rows:
            raise Conflict("no ratified scorecard")
        newest = max(rows, key=lambda r: (r.created_at, r.version))
        best = max((r for r in rows if r.scorecard_id == newest.scorecard_id), key=lambda r: r.version)
        return best.scorecard_id, best.version, ScorecardDefinition.model_validate(_definition(best))
