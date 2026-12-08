"""Slice D of the analyst agent: a Rating Builder 2 scorecard from a brief and a universe (spec analyst-agent-lab).

Two pillars, each worth 50: theme exposure (the member's role) and, when Argus fields are given, how the company
ranks on them. A `minor` member is capped one band below the top, so a peripheral company is never the best name.
"""

from __future__ import annotations

from pydantic import BaseModel

from arp.analyst.models import AnalystBrief, UniverseMember
from arp.domains.transition.public import ratings

EXPOSURE = "theme_exposure"  # not an Argus field: the engine reads it from the values `rate` hands it
ROLE_POINTS = {"pure_play": 3, "significant": 2, "minor": 1}
_NUMBERS = ("number", "currency_amount", "percentage")
_DEFAULT_FIELDS = 3
_BY = "analyst-agent"


class RatingResult(BaseModel):
    scorecard_id: str
    bands: dict[str, str]  # company_id -> letter
    drivers: dict[str, list[str]]  # company_id -> what moved the letter
    notes: list[str] = []  # for the package's open points


def _metric(field: dict) -> dict:
    """Numbers are ranked inside the universe, yes/no fields score 0 or 1; a rank assumes higher is better."""
    rule = {"type": "yes_no"} if field["data_type"] == "boolean" else {"type": "rank", "better": "higher"}
    return {"field_id": field["field_id"], "weight": 1, "rule": rule}


def _chosen(field_ids: list[str] | None) -> tuple[list[dict], list[str]]:
    """The fields to rate on and the notes about that choice. Default: the numeric fields most companies have."""
    offered = {f["field_id"]: f for f in ratings.fields() if f["data_type"] in (*_NUMBERS, "boolean")}
    if field_ids is None:
        best = sorted((f for f in offered.values() if f["data_type"] in _NUMBERS),
                      key=lambda f: -f["companies_with_value"])[:_DEFAULT_FIELDS]
        notes = [f"Rating-Felder automatisch gewählt, höher ist besser: {', '.join(f['name'] for f in best)}"] if best else []
        return best, notes
    if missing := [i for i in field_ids if i not in offered]:
        raise ValueError(f"not usable as rating fields: {', '.join(missing)}")
    return [offered[i] for i in field_ids], []


def _definition(fields: list[dict]) -> ratings.Definition2:
    letters = [b.letter for b in ratings.sorted_bands("7_band")]
    exposure = {"id": "exposure", "name": "Themenbezug", "weight": 100 if not fields else 50, "themes": [
        {"id": "role", "name": "Rolle im Thema", "weight": 100, "metrics": [
            {"field_id": EXPOSURE, "weight": 1, "rule": {"type": "enum", "map": ROLE_POINTS}}]}]}
    pillars = [exposure]
    if fields:
        pillars.append({"id": "fundamentals", "name": "Kennzahlen", "weight": 50, "themes": [
            {"id": "argus", "name": "Argus-Kennzahlen", "weight": 100, "metrics": [_metric(f) for f in fields]}]})
    cap = {"type": "cap", "field_id": EXPOSURE, "op": "=", "value": "minor", "at_most": letters[1]}
    return ratings.Definition2.model_validate({"pillars": pillars, "rules": [cap]})


def _drivers(result: dict, role: str, names: dict[str, str]) -> list[str]:
    out = [f"Rolle {role}: {result['metrics'][EXPOSURE]['points']:g}/{result['metrics'][EXPOSURE]['max_points']:g}"]
    out += [f"{names[fid]}: {x['points']:g}/{x['max_points']:g}" for fid, x in result["metrics"].items()
            if fid != EXPOSURE and x["points"] is not None]
    out += [f"Obergrenze {r['to']} wegen Rolle {role}" for r in result["rules_applied"] if r["type"] == "cap"]
    return out


def rate(brief: AnalystBrief, universe: list[UniverseMember], field_ids: list[str] | None = None) -> RatingResult:
    """Saves the scorecard "Analyst: <theme>" (a draft, project_id "ratings") and rates every member of the universe."""
    fields, notes = _chosen(field_ids)
    definition = _definition(fields)
    values = ratings.values_of([u.company_id for u in universe], [f["field_id"] for f in fields]) if fields else {}
    companies = {u.company_id: {**values.get(u.company_id, {}), EXPOSURE: u.role} for u in universe}
    results = ratings.evaluate(definition, companies)
    names = {f["field_id"]: f["name"] for f in fields} | {EXPOSURE: "Themenbezug"}
    saved = ratings.create_prepared(definition, f"Analyst: {brief.theme.name}", _BY)
    return RatingResult(
        scorecard_id=saved["scorecard_id"],
        bands={u.company_id: results[u.company_id]["calc_letter"] for u in universe},
        drivers={u.company_id: _drivers(results[u.company_id], u.role, names) for u in universe},
        notes=notes)
