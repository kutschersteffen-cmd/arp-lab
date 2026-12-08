"""Bottom-up scorecard evaluation (spec Screen 5, D6, D7, D8, D18, D19). Pure: no I/O.

Indicator rule -> output; outputs -> weighted group sum -> normalised group score -> group cap; groups ->
composite (weights re-scaled over the groups that have a score) -> company gates -> letter rating.
"""

from __future__ import annotations

from typing import Any

from arp.domains.transition.scorecard import ast
from arp.domains.transition.scorecard.definition import (
    CustomScale,
    GroupSpec,
    IndicatorSpec,
    ScorecardDefinition,
    scale_of,
)

_YES = {"YES", "Y", "TRUE", "1"}
_NO = {"NO", "N", "FALSE", "0"}
_BAND_OPS = {">=": lambda x, v: x >= v, ">": lambda x, v: x > v, "=": lambda x, v: x == v,
             "<=": lambda x, v: x <= v, "<": lambda x, v: x < v}
FLAG_PENALTY, MAX_PENALTY, DIVERGENCE_PP, PROVISIONAL_BELOW = 5.0, 20.0, 30.0, 50.0


def _precise(x: float | None) -> float | None:
    """Drop float noise (84.9 * 100 / 100) before bands and caps compare; far finer than the 1-decimal output."""
    return None if x is None else round(x, 9)


def _yes_no(value: Any) -> float | None:
    if isinstance(value, bool):
        return 1.0 if value else 0.0
    text = str(value).strip().upper()
    return 1.0 if text in _YES else 0.0 if text in _NO else None


def top_points(spec: IndicatorSpec) -> float:
    """The most the rule can give: the weighted maximum of `pct_of_max` counts it."""
    rule = spec.rule
    if rule.type == "conditional":
        return ast.max_output(rule.ast)
    if rule.type == "enum":
        return max(rule.map.values())
    if rule.type == "scale":
        return max(b.score for b in rule.bands)
    return 1.0


def rule_output(spec: IndicatorSpec, values: dict[str, Any]) -> float | None:
    """The rule's output, or None when the indicator is missing (D6)."""
    rule = spec.rule
    if rule.type == "conditional":  # reads its own refs; never "missing" as a whole
        out = ast.evaluate(rule.ast, values)
        number = 1.0 if out is True else 0.0 if out in (False, None) else ast.number(out)
        return number if number is not None else 0.0
    value = values.get(spec.id)
    if ast.missing(value):
        return None
    if rule.type == "yes_no":
        return _yes_no(value)
    if rule.type == "enum":
        return rule.map.get(str(value), 0.0)
    x = ast.number(value)
    if x is None:
        return None
    return next((b.score for b in rule.bands if _BAND_OPS[b.op](x, b.value)), 0.0)


def _group_sum(group: GroupSpec, values: dict[str, Any]) -> tuple[float | None, float, dict]:
    """(weighted sum, weighted maximum, per-indicator outputs); sum None when an `exclude` indicator is missing."""
    total = maximum = 0.0
    outputs: dict[str, dict] = {}
    excluded = False
    for spec in group.indicators:
        out = rule_output(spec, values)
        outputs[spec.id] = {"output": out}
        if out is None and spec.missing_policy == "exclude":
            excluded = True
        if out is None and spec.missing_policy != "score_0":
            continue
        total += spec.weight * (out or 0.0)
        maximum += spec.weight * top_points(spec)
    return (None if excluded else total), maximum, outputs


def _normalise(group: GroupSpec, sums: dict[str, tuple[float | None, float]]) -> dict[str, float | None]:
    if group.normalisation == "raw_weighted_sum":
        return {ref: s for ref, (s, _) in sums.items()}
    if group.normalisation == "pct_of_max":
        return {ref: (s / m * 100 if s is not None and m > 0 else None) for ref, (s, m) in sums.items()}
    present = [s for s, _ in sums.values() if s is not None]
    low, high = (min(present), max(present)) if present else (0.0, 0.0)
    return {ref: (None if s is None else 50.0 if high == low else (s - low) / (high - low) * 100)
            for ref, (s, _) in sums.items()}


def _letter(scale: CustomScale, composite: float) -> int:
    """Index into `scale.bands` sorted best first; lower bounds inclusive, a band without one catches the rest."""
    for i, band in enumerate(scale.bands):
        if band.min is None or composite >= band.min:
            return i
    return len(scale.bands) - 1


def _company(definition: ScorecardDefinition, scale: CustomScale, values: dict, groups: dict[str, dict]) -> dict:
    gates = definition.gates
    weighted = [(g.weight, groups[g.id]["score"]) for g in definition.groups if groups[g.id]["score"] is not None]
    weight = sum(w for w, _ in weighted)
    composite = _precise(sum(w * s for w, s in weighted) / weight) if weight > 0 else None
    flags = ast.number(values.get("consistency_flags")) or 0
    if composite is not None and gates.flag_penalty and flags > 0:
        composite = max(0.0, composite - min(FLAG_PENALTY * flags, MAX_PENALTY))
    letter = grade = None
    if composite is not None:
        band = _letter(scale, composite)
        cap = next((i for i, b in enumerate(scale.bands) if b.letter == scale.redline_cap_band), None)
        if gates.redline_cap and cap is not None and (ast.number(values.get("redlines_breached")) or 0) > 0:
            band = max(band, cap)
        letter, grade = scale.bands[band].letter, scale.bands[band].stewardiq_grade
    walk, talk = ast.number(values.get("walk_pct")), ast.number(values.get("talk_pct"))
    coverage = ast.number(values.get("coverage_pct"))
    diverges = gates.divergence_tag and walk is not None and talk is not None and abs(walk - talk) > DIVERGENCE_PP
    return {
        "groups": {gid: {"score": None if g["score"] is None else round(g["score"], 1), "indicators": g["indicators"]}
                   for gid, g in groups.items()},
        "composite": None if composite is None else round(composite, 1),
        "letter_rating": letter,
        "stewardiq_grade": grade,
        "tags": ["walk_talk_divergence"] if diverges else [],
        "provisional": bool(gates.provisional and coverage is not None and coverage < PROVISIONAL_BELOW),
    }


def evaluate_scorecard(definition: ScorecardDefinition, companies: dict[str, dict[str, Any]]) -> dict[str, dict]:
    """company ref -> the D22 per-company result. `companies[ref]` holds indicator values and the company
    fields (`redlines_breached`, `consistency_flags`, `walk_pct`, `talk_pct`, `coverage_pct`,
    `abatement_on_l_or_m_tech_pct`); `peer_min_max` compares the companies passed together."""
    scale = CustomScale(redline_cap_band=scale_of(definition).redline_cap_band,
                        bands=sorted(scale_of(definition).bands, key=lambda b: float("-inf") if b.min is None else b.min,
                                     reverse=True))
    per_company: dict[str, dict[str, dict]] = {ref: {} for ref in companies}
    for group in definition.groups:
        sums, outputs = {}, {}
        for ref, values in companies.items():
            total, maximum, outputs[ref] = _group_sum(group, values)
            sums[ref] = (total, maximum)
        for ref, score in _normalise(group, sums).items():
            score = _precise(score)
            if score is not None and group.cap is not None and ast.evaluate(group.cap.when, companies[ref]):
                score = min(score, group.cap.cap)
            per_company[ref][group.id] = {"score": score, "indicators": outputs[ref]}
    return {ref: _company(definition, scale, companies[ref], per_company[ref]) for ref in companies}
