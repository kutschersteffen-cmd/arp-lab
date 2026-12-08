"""Project overlays on the bundled barrier matrix, pathways and indicators (D2, D4, D23).

Every overlay row keeps the ratified `live` value (NULL while the bundled one stands), at most one open
`proposed` value and an append-only `history`. A `PUT` only ever writes the proposal; only `ratify`, which the
router lets an `approver` call, makes it live (N1). The bundled data files are never written (N2).
"""

from __future__ import annotations

import re
from typing import Any

from pydantic import TypeAdapter, ValidationError
from sqlalchemy import select

from arp.db.postgres_models import (
    BarrierCellAssessmentModel,
    ProjectBarrierCriterionModel,
    ProjectBenchmarkModel,
    ProjectIndicatorModel,
)
from arp.domains.transition.projects import FLAGSHIP, get_project
from arp.domains.transition.store import Conflict, Invalid, NotFound, now, tx
from arp.schemas.rules import RequiresRule, SeriesRule, ThresholdRule
from arp.schemas.transition_barrier import CRITERION_CODE_PATTERN, Region
from arp.transition_barrier.dataset import current_scores, load_criteria
from arp.transition_data.benchmarks import load_benchmarks
from arp.transition_plan.indicators import load_indicators

ANALYST = "analyst_assessment"
_RULES = TypeAdapter(list[RequiresRule | ThresholdRule | SeriesRule])


# --- generic overlay mechanics ---------------------------------------------------------------------------


def _entry(origin: str, previous: Any, value: Any, by: str | None, rationale: str | None = None,
           approved_sources: list | None = None) -> dict:
    return {"origin": origin, "previous_value": previous, "value": value, "approved_sources": approved_sources or [],
            "rationale": rationale, "by": by, "at": now()}


def _propose(session, model, key: dict, bundled: dict | None, value: dict, by: str, *, origin: str = ANALYST,
             rationale: str | None = None, approved_sources: list | None = None) -> None:
    """Create or replace the one open proposal; the live value stays as it is."""
    row = session.get(model, tuple(key.values()))
    if row is None:
        row = model(**key, live=None, proposed=None, history=[_entry("bundled", None, bundled, None)] if bundled else [])
        session.add(row)
    current = row.live if row.live is not None else bundled
    row.proposed = {"value": value, "origin": origin, "by": by, "at": now(), "rationale": rationale,
                    "approved_sources": approved_sources or []}
    row.history = [*row.history, _entry(origin, current, value, by, rationale, approved_sources)]


def _ratify(session, model, key: dict, bundled: dict | None, by: str) -> None:
    row = session.get(model, tuple(key.values()))
    if row is None or row.proposed is None:
        raise Conflict("nothing proposed to ratify")
    previous = row.live if row.live is not None else bundled
    proposal = row.proposed
    row.live, row.proposed = proposal["value"], None
    row.history = [*row.history, _entry("ratified", previous, row.live, by, proposal.get("rationale"),
                                        proposal.get("approved_sources"))]


def _status(row) -> str:
    if row is not None and row.proposed is not None:
        return "proposed"
    if row is not None and row.live is not None:
        return "ratified"
    return "bundled"


def _view(row, bundled: dict | None) -> tuple[dict, dict | None]:
    """(value shown as live, proposal flattened for the response or None)."""
    live = row.live if row is not None and row.live is not None else bundled
    proposed = None
    if row is not None and row.proposed is not None:
        p = row.proposed
        proposed = {**p["value"], **{k: p.get(k) for k in ("origin", "by", "at", "approved_sources")}}
    return live or {}, proposed


def _history(row, bundled: dict | None) -> list[dict]:
    if row is not None:
        return list(row.history)
    return [_entry("bundled", None, bundled, None)] if bundled else []


# --- barrier cells and criteria ----------------------------------------------------------------------------


def _region(region: str) -> str:
    if region not in {r.value for r in Region}:
        raise NotFound(f"unknown region {region}")
    return region


def _bundled_cells() -> dict[tuple[str, str], Any]:
    return {(s.code, s.region.value): s for s in current_scores()}


def _cell_value(score) -> dict:
    return {"rating": score.rating.value, "confidence": score.confidence.value, "evidence": score.evidence,
            "rationale": None}


def _criterion_value(c) -> dict:
    return {"code": c.code, "sector": c.sector, "category": c.category.value, "criterion": c.criterion,
            "pillar": c.category.value}


def barrier_matrix(project_id: str) -> dict:
    get_project(project_id)
    scores = _bundled_cells()
    with tx() as session:
        cells = {(r.code, r.region): r for r in session.scalars(
            select(BarrierCellAssessmentModel).where(BarrierCellAssessmentModel.project_id == project_id))}
        crits = list(session.scalars(
            select(ProjectBarrierCriterionModel).where(ProjectBarrierCriterionModel.project_id == project_id)))
        grid: dict[str, dict[str, dict]] = {}
        for key in [*scores, *(k for k in cells if k not in scores)]:
            score, row = scores.get(key), cells.get(key)
            bundled = _cell_value(score) if score is not None else None
            live, proposed = _view(row, bundled)
            base = score.model_dump(mode="json") if score is not None else {"code": key[0], "region": key[1]}
            grid.setdefault(key[0], {})[key[1]] = {**base, **live, "rating": live.get("rating"),
                                                    "status": _status(row), "proposed": proposed}
        criteria = [{**_criterion_value(c), "status": "bundled", "proposed": None} for c in load_criteria()]
        for row in crits:
            live, proposed = _view(row, None)
            criteria.append({**(live or row.proposed["value"]), "status": _status(row), "proposed": proposed})
    return {"project_id": project_id, "regions": [r.value for r in Region], "criteria": criteria, "cells": grid}


def _known_criterion(session, project_id: str, code: str) -> bool:
    return session.get(ProjectBarrierCriterionModel, (project_id, code)) is not None


def propose_cell(project_id: str, code: str, region: str, value: dict, by: str, *, origin: str = ANALYST,
                 approved_sources: list | None = None) -> dict:
    get_project(project_id)
    region = _region(region)
    score = _bundled_cells().get((code, region))
    with tx() as session:
        if score is None and not _known_criterion(session, project_id, code):
            raise NotFound(f"unknown cell {code} / {region}")
        bundled = _cell_value(score) if score is not None else None
        key = {"project_id": project_id, "code": code, "region": region}
        merged = {**(bundled or {}), **{k: v for k, v in value.items() if v is not None}}
        _propose(session, BarrierCellAssessmentModel, key, bundled, merged, by, origin=origin,
                 rationale=value.get("rationale"), approved_sources=approved_sources)
    return cell(project_id, code, region)


def ratify_cell(project_id: str, code: str, region: str, by: str) -> dict:
    get_project(project_id)
    region = _region(region)
    score = _bundled_cells().get((code, region))
    with tx() as session:
        key = {"project_id": project_id, "code": code, "region": region}
        _ratify(session, BarrierCellAssessmentModel, key, _cell_value(score) if score is not None else None, by)
    return cell(project_id, code, region)


def cell(project_id: str, code: str, region: str) -> dict:
    found = barrier_matrix(project_id)["cells"].get(code, {}).get(region)
    if found is None:
        raise NotFound(f"unknown cell {code} / {region}")
    return found


def cell_history(project_id: str, code: str, region: str) -> list[dict]:
    get_project(project_id)
    region = _region(region)
    score = _bundled_cells().get((code, region))
    with tx() as session:
        row = session.get(BarrierCellAssessmentModel, (project_id, code, region))
        if row is None and score is None:
            raise NotFound(f"unknown cell {code} / {region}")
        return _history(row, _cell_value(score) if score is not None else None)


def propose_criterion(project_id: str, value: dict, by: str) -> dict:
    get_project(project_id)
    code = value["code"]
    if not re.match(CRITERION_CODE_PATTERN, code):
        raise Invalid(f"criterion code {code} does not match {CRITERION_CODE_PATTERN}")
    if any(c.code == code for c in load_criteria()):
        raise Conflict(f"criterion {code} is bundled")
    with tx() as session:
        if _known_criterion(session, project_id, code):
            raise Conflict(f"criterion {code} exists")
        _propose(session, ProjectBarrierCriterionModel, {"project_id": project_id, "code": code}, None, value, by)
    return next(c for c in barrier_matrix(project_id)["criteria"] if c["code"] == code)


def ratify_criterion(project_id: str, code: str, by: str) -> dict:
    get_project(project_id)
    with tx() as session:
        _ratify(session, ProjectBarrierCriterionModel, {"project_id": project_id, "code": code}, None, by)
    return next(c for c in barrier_matrix(project_id)["criteria"] if c["code"] == code)


# --- sector pathways ---------------------------------------------------------------------------------------


def _bundled_pathways() -> dict[str, dict]:
    b = load_benchmarks()
    prices = [s.model_dump(mode="json") for s in b.scenario_prices]
    return {
        name: {"low_carbon_capex_pct": e.capex.value, "rd_tests": [t.model_dump(mode="json") for t in e.rnd_tests],
               "redlines": [r.model_dump(mode="json") for r in e.redlines],
               "delivery_kpis": [k.model_dump(mode="json") for k in e.delivery_kpis], "scenario_prices": prices}
        for name, e in b.sectors.items()
    }


def pathways(project_id: str) -> list[dict]:
    get_project(project_id)
    bundled = _bundled_pathways()
    with tx() as session:
        rows = {r.sector: r for r in session.scalars(
            select(ProjectBenchmarkModel).where(ProjectBenchmarkModel.project_id == project_id))}
        out = []
        for sector, value in bundled.items():
            live, proposed = _view(rows.get(sector), value)
            out.append({"sector": sector, **live, "status": _status(rows.get(sector)), "proposed": proposed})
        return out


def _pathway(project_id: str, sector: str) -> dict:
    return next(p for p in pathways(project_id) if p["sector"] == sector)


def propose_pathway(project_id: str, sector: str, value: dict, by: str, *, origin: str = ANALYST,
                    approved_sources: list | None = None) -> dict:
    get_project(project_id)
    bundled = _bundled_pathways().get(sector)
    if bundled is None:
        raise NotFound(f"unknown sector {sector}")
    with tx() as session:
        row = session.get(ProjectBenchmarkModel, (project_id, sector))
        current = row.live if row is not None and row.live is not None else bundled
        merged = {**current, **{k: v for k, v in value.items() if v is not None}}
        _propose(session, ProjectBenchmarkModel, {"project_id": project_id, "sector": sector}, bundled, merged, by,
                 origin=origin, approved_sources=approved_sources)
    return _pathway(project_id, sector)


def ratify_pathway(project_id: str, sector: str, by: str) -> dict:
    get_project(project_id)
    bundled = _bundled_pathways().get(sector)
    if bundled is None:
        raise NotFound(f"unknown sector {sector}")
    with tx() as session:
        _ratify(session, ProjectBenchmarkModel, {"project_id": project_id, "sector": sector}, bundled, by)
    return _pathway(project_id, sector)


# --- plan indicators ---------------------------------------------------------------------------------------


def indicator_id(identifier: str) -> str:
    """The preset `field_id` of a bundled indicator: `A_ambition_4` -> `tp_a_ambition_4`,
    `A_fossil fuels_50` -> `tp_a_fossil_fuels_50` (D1)."""
    return "tp_" + identifier.lower().replace(" ", "_")


def _bundled_indicators(theme: str) -> dict[str, dict]:
    if theme != FLAGSHIP:
        return {}  # N4: other themes start with zero indicators; any climate_transition project gets them (AC-94)
    return {
        indicator_id(i.identifier): {"identifier": i.identifier, "category": i.category.value,
                                     "classification": i.walk_or_talk.value, "data_type": "boolean",
                                     "question": i.question, "guideline": i.guideline, "rules": []}
        for i in load_indicators()
    }


def _indicator_rows(session, project_id: str) -> dict[str, ProjectIndicatorModel]:
    return {r.indicator_id: r for r in session.scalars(
        select(ProjectIndicatorModel).where(ProjectIndicatorModel.project_id == project_id))}


def indicators(project_id: str) -> list[dict]:
    bundled = _bundled_indicators(get_project(project_id)["theme"])
    out = []
    with tx() as session:
        rows = _indicator_rows(session, project_id)
        for iid in [*bundled, *(k for k in rows if k not in bundled)]:
            row = rows.get(iid)
            live, proposed = _view(row, bundled.get(iid))
            shown = live or (row.proposed["value"] if row is not None and row.proposed else {})
            out.append({"id": iid, "field_id": iid, "identifier": None, **shown, "status": _status(row),
                        "has_bundled": iid in bundled, "proposed": proposed})
    return out


def _check_rules(rules: list[dict] | None, known: set[str], iid: str) -> list[dict] | None:
    if rules is None:
        return None
    for rule in rules:
        if rule.get("kind") == "requires" and rule.get("field") not in known:
            raise Invalid(f"RequiresRule references unknown indicator {rule.get('field')}")
    filled = [{"rule_id": f"{iid}_rule_{n}", **r} for n, r in enumerate(rules, 1)]
    try:
        return [r.model_dump(mode="json") for r in _RULES.validate_python(filled)]
    except ValidationError as exc:
        raise Invalid("; ".join(f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in exc.errors())) from None


def propose_indicator(project_id: str, iid: str, value: dict, by: str, *, new: bool = False,
                      origin: str = ANALYST, approved_sources: list | None = None) -> dict:
    bundled = _bundled_indicators(get_project(project_id)["theme"])
    with tx() as session:
        rows = _indicator_rows(session, project_id)
        exists = iid in bundled or iid in rows
        if new and exists:
            raise Conflict(f"indicator {iid} exists")
        if not new and not exists:
            raise NotFound(f"unknown indicator {iid}")
        row = rows.get(iid)
        current = (row.live if row is not None and row.live is not None else bundled.get(iid)) or {
            "identifier": None, "category": None, "classification": None, "data_type": "boolean", "question": "",
            "guideline": "", "rules": []}
        given = {k: v for k, v in value.items() if v is not None}
        given["rules"] = _check_rules(value.get("rules"), set(bundled) | set(rows) | {iid}, iid)
        merged = {**current, **{k: v for k, v in given.items() if v is not None}}
        _propose(session, ProjectIndicatorModel, {"project_id": project_id, "indicator_id": iid}, bundled.get(iid),
                 merged, by, origin=origin, approved_sources=approved_sources)
    return next(i for i in indicators(project_id) if i["id"] == iid)


def ratify_indicator(project_id: str, iid: str, by: str) -> dict:
    bundled = _bundled_indicators(get_project(project_id)["theme"])
    with tx() as session:
        _ratify(session, ProjectIndicatorModel, {"project_id": project_id, "indicator_id": iid}, bundled.get(iid), by)
    return next(i for i in indicators(project_id) if i["id"] == iid)
