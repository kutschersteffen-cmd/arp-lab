"""Slice D of the analyst agent: a Rating Builder 2 scorecard from a brief and a universe (spec analyst-agent-lab).

Two pillars, each worth 50: theme exposure (the member's role) and, when Argus fields are used, how the company
ranks on them. A company with no value for those fields scores 0 on them, so a role alone never reaches the top.
A `minor` member is also capped one band below the top.
"""

from __future__ import annotations

from arp.analyst.models import AnalystBrief, Rating, UniverseMember
from arp.domains.transition.public import ratings

EXPOSURE = "theme_exposure"  # not an Argus field: the engine reads it from the values `rate` hands it
ROLE_POINTS = {"pure_play": 3, "significant": 2, "minor": 1}
_NUMBERS = ("number", "currency_amount", "percentage")
_DEFAULT_FIELDS = 3
_LOWER_IS_BETTER = ("emission", "ghg", "co2", "carbon", "intensity", "debt", "leverage", "liabilit", "waste", "fine")
_BY = "analyst-agent"


class RatingResult(Rating):
    notes: list[str] = []  # for the package's open points


def _better(field: dict) -> str:
    """"lower" for fields named like emissions or debt, else "higher": a guess the note on the result admits to."""
    text = f"{field['field_id']} {field['name']}".lower()
    return "lower" if any(word in text for word in _LOWER_IS_BETTER) else "higher"


def _metric(field: dict) -> dict:
    """Numbers are ranked inside the universe, yes/no fields score 0 or 1; a missing value scores 0."""
    rule = {"type": "yes_no"} if field["data_type"] == "boolean" else {"type": "rank", "better": _better(field)}
    return {"field_id": field["field_id"], "weight": 1, "missing_policy": "score_0", "rule": rule}


def _chosen(company_ids: list[str], field_ids: list[str] | None) -> tuple[list[dict], dict[str, dict], list[str]]:
    """The fields to rate on, the members' values for them, and the notes. Default: the numeric fields most members
    have a value for (at least two, else there is nothing to rank)."""
    offered = {f["field_id"]: f for f in ratings.fields() if f["data_type"] in (*_NUMBERS, "boolean")}
    if field_ids is not None and (bad := [i for i in field_ids if i not in offered]):
        raise ValueError(f"not usable as rating fields: {', '.join(bad)}")
    wanted = field_ids if field_ids is not None else [i for i, f in offered.items() if f["data_type"] in _NUMBERS]
    values = ratings.values_of(company_ids, wanted) if wanted else {}
    if field_ids is None:
        coverage = {i: sum(i in v for v in values.values()) for i in wanted}
        wanted = sorted((i for i in wanted if coverage[i] >= 2), key=lambda i: -coverage[i])[:_DEFAULT_FIELDS]
    fields = [offered[i] for i in wanted]
    notes = ["Bänder gelten nur im Paket (Rating Builder rankt über alle Argus-Firmen)"]
    if field_ids is None:
        names = ", ".join(f"{f['name']} ({'niedriger' if _better(f) == 'lower' else 'höher'} ist besser)" for f in fields)
        notes.append(f"Rating-Felder automatisch gewählt: {names}" if fields else "Keine Argus-Felder mit Werten im Universum: Bänder nur nach Rolle")
    return fields, values, notes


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
    scored = [(fid, x) for fid, x in result["metrics"].items() if fid != EXPOSURE and x["points"] is not None]
    out += [f"{names[fid]}: {x['points']:g}/{x['max_points']:g}" for fid, x in scored]
    if len(result["metrics"]) > 1 and not scored:
        out.append("keine Argus-Werte")
    out += [f"Obergrenze {r['to']} wegen Rolle {role}" for r in result["rules_applied"] if r["type"] == "cap"]
    return out


def rate(brief: AnalystBrief, universe: list[UniverseMember], field_ids: list[str] | None = None) -> RatingResult:
    """Saves the scorecard "Analyst: <theme>" (a draft, project_id "ratings") and rates every ledger member of the
    universe; a member without a company id (off the ledger) gets no band."""
    members = [u for u in universe if u.company_id]
    fields, values, notes = _chosen([u.company_id for u in members], field_ids)
    definition = _definition(fields)
    companies = {u.company_id: {**values.get(u.company_id, {}), EXPOSURE: u.role.value} for u in members}
    results = ratings.evaluate(definition, companies)
    names = {f["field_id"]: f["name"] for f in fields} | {EXPOSURE: "Themenbezug"}
    saved = ratings.create_prepared(definition, f"Analyst: {brief.theme.name or brief.question}", _BY)
    return RatingResult(
        scorecard_id=saved["scorecard_id"],
        bands={u.company_id: results[u.company_id]["calc_letter"] for u in members},
        drivers={u.company_id: _drivers(results[u.company_id], u.role.value, names) for u in members},
        notes=notes)
