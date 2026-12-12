"""Slice D of the analyst agent: a Rating Builder 2 scorecard from a brief and a universe (spec analyst-agent-lab).

What moves a band, by weight: how much of the company's revenue the theme makes (from a segment figure, else a quoted
"N % of revenue", else estimated from the role), the ledger's STRATA figures (growth, capex and R&D intensity), Argus
fields where the universe has them, and the role as a tiebreaker. A company without any figure is capped one band below
the top, so neither a role nor an estimate alone makes a best name; a `minor` member is capped the same way. A member
without a citation (kein Beleg = kein Zitat: no evidence passage at all, supported or not, since rating runs before the
claim check) and one outside the ledger (rated on its theme share alone, "ohne Kennzahlen") get at most BBB, unless
its theme share is measured: from a segment figure, a quoted share, or a segment passage the model read with its quote.
Inside a band, members with a measured share come before those with an estimate (`Rating.ranks`).
"""

from __future__ import annotations

from arp.analyst.exposure import exposure_of, ledger_values, load_points, theme_terms
from arp.analyst.models import AnalystBrief, Rating, UniverseMember
from arp.domains.transition.public import ratings

EXPOSURE = "theme_exposure"  # percent of revenue; not an Argus field: `rate` hands the engine all the values it reads
ROLE = "theme_role"
FIGURES = "figures_found"  # how many figures (ledger and Argus) the company has
EVIDENCE = "evidence_found"  # how many passages cite the member, a measured share with its quote counting as one (rating runs before the claim check, so a passage need not be supported)
LEDGER_OR_MEASURED = "ledger_or_measured"  # 1.0 for a ledger member or one with a measured theme share, else 0.0
ROLE_POINTS = {"pure_play": 3, "significant": 2, "minor": 1}
EXPOSURE_BANDS = [{"op": ">=", "value": 50, "score": 3}, {"op": ">=", "value": 20, "score": 2},
                  {"op": ">=", "value": 5, "score": 1}]
LEDGER_METRICS = {"ledger_growth": "Umsatzwachstum", "ledger_capex_pct": "Capex-Quote", "ledger_rnd_pct": "F&E-Quote"}
WEIGHTS = {True: (60, 20, 15, 5), False: (65, 30, 0, 5)}  # with / without Argus fields: exposure, ledger, argus, role
# cap rules, in rule order: (field, op, value, band index the cap allows at most, reason shown in a driver); index 1 is
# the second best band, 3 is BBB on the 7-band scale
CAPS = [(ROLE, "=", "minor", 1, "Rolle minor"), (FIGURES, "<", 1.0, 1, "keine Kennzahlen im Ledger oder in Argus"),
        (EVIDENCE, "<", 1.0, 3, "kein Beleg = kein Zitat"), (LEDGER_OR_MEASURED, "<", 1.0, 3, "Firma nicht im Ledger (ohne Kennzahlen), Themenanteil nicht gemessen")]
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
    """The Argus fields to rate on, the members' values for them, and the notes. Default: the numeric fields most members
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
    if fields and field_ids is None:
        names = ", ".join(f"{f['name']} ({'niedriger' if _better(f) == 'lower' else 'höher'} ist besser)" for f in fields)
        notes.append(f"Argus-Felder automatisch gewählt: {names}")
    return fields, values, notes


def _definition(fields: list[dict]) -> ratings.Definition2:
    letters = [b.letter for b in ratings.sorted_bands("7_band")]
    w_exposure, w_ledger, w_argus, w_role = WEIGHTS[bool(fields)]

    def pillar(pid: str, name: str, weight: int, metrics: list[dict]) -> dict:
        return {"id": pid, "name": name, "weight": weight, "themes": [{"id": pid, "name": name, "weight": 100, "metrics": metrics}]}

    ranked = {"type": "rank", "better": "higher"}
    pillars = [
        pillar("exposure", "Themenanteil am Umsatz", w_exposure, [
            {"field_id": EXPOSURE, "weight": 1, "missing_policy": "score_0", "rule": {"type": "scale", "bands": EXPOSURE_BANDS}}]),
        pillar("ledger", "Ledger-Kennzahlen", w_ledger, [
            {"field_id": f, "weight": 1, "missing_policy": "score_0", "rule": ranked} for f in LEDGER_METRICS]),
        *([pillar("argus", "Argus-Kennzahlen", w_argus, [_metric(f) for f in fields])] if fields else []),
        pillar("role", "Rolle (Tiebreaker)", w_role, [
            {"field_id": ROLE, "weight": 1, "rule": {"type": "enum", "map": ROLE_POINTS}}])]
    rules = [{"type": "cap", "field_id": f, "op": op, "value": value, "at_most": letters[level]} for f, op, value, level, _ in CAPS]
    return ratings.Definition2.model_validate({"pillars": pillars, "rules": rules})


def _drivers(result: dict, exposure: str, names: dict[str, str]) -> list[str]:
    out = [exposure]
    out += [f"{names[fid]}: {x['points']:g}/{x['max_points']:g}" for fid, x in result["metrics"].items()
            if fid in names and (x["points"] or 0) > 0]
    reasons = [reason for *_, reason in CAPS]  # rule numbers count from 1
    out += [f"Obergrenze {r['to']} wegen {reasons[r['rule'] - 1]}" for r in result["rules_applied"] if r["type"] == "cap"]
    return out


def _ranks(results: dict[str, dict], shares: dict[str, tuple[float, bool]]) -> dict[str, int]:
    """Places 1..n over all members: the band first, then a measured theme share before an estimated one, then the larger
    share, then the score (a member the engine could not score comes last in its band)."""
    letters = [b.letter for b in ratings.sorted_bands("7_band")]

    def order(key: str) -> tuple:
        share, measured = shares[key]
        letter = results[key]["calc_letter"]
        return (letters.index(letter) if letter in letters else len(letters), not measured, -share, -(results[key]["score"] or 0))
    return {key: place for place, key in enumerate(sorted(results, key=order), 1)}


def rate(brief: AnalystBrief, universe: list[UniverseMember], field_ids: list[str] | None = None) -> RatingResult:
    """Saves the scorecard "Analyst: <theme>" (a draft, project_id "ratings") and rates every member of the universe.
    The bands are filed by `member.band_key`; a member off the ledger has no figures, so it is rated on its theme share
    and capped at BBB."""
    ids = [u.company_id for u in universe if u.company_id]
    fields, argus, notes = _chosen(ids, field_ids)
    points, terms = load_points(ids), theme_terms(brief.theme.name, brief.include)
    companies: dict[str, dict] = {}
    exposure: dict[str, str] = {}
    shares: dict[str, tuple[float, bool]] = {}
    measured = 0
    for u in universe:
        share, exposure[u.band_key], was_measured = exposure_of(u.role.value, points.get(u.company_id, []), u.evidence, terms, u.theme_share)
        measured += was_measured
        shares[u.band_key] = (share, was_measured)
        figures = {**ledger_values(points.get(u.company_id, [])), **argus.get(u.company_id, {})}
        companies[u.band_key] = {**figures, EXPOSURE: share, ROLE: u.role.value, FIGURES: float(len(figures)),
                                 EVIDENCE: float(sum(e.kind != "segment" for e in u.evidence) + bool(u.theme_share)),  # a segment hit cites nothing until its share is read
                                 LEDGER_OR_MEASURED: float(bool(u.company_id) or was_measured)}
    definition = _definition(fields)
    results = ratings.evaluate(definition, companies)
    names = {f["field_id"]: f["name"] for f in fields} | LEDGER_METRICS
    saved = ratings.create_prepared(definition, f"Analyst: {brief.theme.name or brief.question}", _BY)
    notes.append("Segmente werden über Wörter des Themas gefunden (z. B. grid, storage); das kann Versorgersegmente treffen")
    notes.append(f"Themenanteil aus Segment- oder Belegzahlen für {measured} von {len(universe)} Firmen, der Rest aus der Rolle geschätzt")
    return RatingResult(
        scorecard_id=saved["scorecard_id"],
        bands={c: results[c]["calc_letter"] for c in companies},
        drivers={c: _drivers(results[c], exposure[c], names) for c in companies},
        ranks=_ranks(results, shares),
        notes=notes)
