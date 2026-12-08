"""Ratings: named, versioned scorecards over Argus fields, outside any Transition project (spec rating-builder).

A rating version is a `scorecards` row with project_id `RATINGS`; storage, versions and ratification are the
scorecard store's. This module owns what is specific to ratings: which Argus fields can be metrics, the extra
definition rules, the values fed to the engine, and the result and CSV formats.
"""

from __future__ import annotations

import csv
import io
import math
import uuid
from typing import Any

from pydantic import BaseModel, ValidationError
from sqlalchemy import func, select

from arp.config import get_settings
from arp.db import models as m
from arp.db.json_document_repo import JsonDocumentRepo
from arp.db.session import require_dsn
from arp.domains.transition.argus_values import COUNTED, argus_companies, citations
from arp.domains.transition.inputs import COMPANY_FIELDS
from arp.domains.transition.ratings_engine import Definition2, evaluate, metrics_of, sorted_bands
from arp.domains.transition.scorecard.definition import IndicatorSpec, ScorecardDefinition, scale_of
from arp.domains.transition.scorecard.engine import evaluate_scorecard, rule_output, top_points
from arp.domains.transition.scorecards import (
    create_scorecard,
    get_scorecard,
    list_scorecards,
    parse_definition,
    ratify_version,
)
from arp.domains.transition.scorecards import new_version as new_scorecard_version
from arp.domains.transition.scorecards import update_version as update_scorecard_version
from arp.domains.transition.store import Forbidden, Invalid, NotFound, csv_text, tx

RATINGS = "ratings"  # project_id of the rows kept in `scorecards`: not a Transition project, so no project check
_METRIC_TYPES = ("number", "currency_amount", "percentage", "boolean", "enum")
_CITATION_KEYS = ("quote", "page", "title", "doc_id")
OVERRIDES_NAMESPACE = "ratings"


def _suggested_rule(data_type: str, allowed_values: list[str] | None) -> dict:
    """The rule a field's data type implies; numeric fields get no thresholds, those are the analyst's."""
    if data_type == "boolean":
        return {"type": "yes_no"}
    if data_type == "enum":
        return {"type": "enum", "map": {value: 0 for value in allowed_values or []}}
    return {"type": "scale", "bands": []}


def _usable(d: m.FieldDefinition) -> bool:
    """A metric data type; an enum needs allowed values, else there is no rule to suggest."""
    if d.data_type == "enum":
        return bool((d.definition or {}).get("allowed_values"))
    return d.data_type in _METRIC_TYPES


def _entry(field_id: str, d: m.FieldDefinition, companies: int) -> dict:
    allowed = (d.definition or {}).get("allowed_values") if d.data_type == "enum" else None
    return {"field_id": field_id, "name": d.name, "data_type": d.data_type, "unit": d.unit, "allowed_values": allowed,
            "companies_with_value": companies, "suggested_rule": _suggested_rule(d.data_type, allowed)}


def fields() -> list[dict]:
    """Every live Argus field of a metric data type that has a counted current fact, with how many companies have one."""
    fact, definition = m.CompanyFact, m.FieldDefinition
    with tx() as s:
        counts = dict(s.execute(
            select(fact.field_id, func.count(func.distinct(fact.company_id)))
            .where(fact.valid_to.is_(None), fact.status.in_(COUNTED)).group_by(fact.field_id)).all())
        live = select(m.Field.field_id).where(m.Field.retired_at.is_(None), m.Field.field_id.in_(counts))
        # a released definition wins over a draft one; later rows overwrite earlier ones
        latest = {d.field_id: d for d in s.scalars(
            select(definition).where(definition.field_id.in_(live))
            .order_by(definition.field_id, definition.released_at.is_not(None), definition.version))}
        entries = [_entry(fid, d, counts[fid]) for fid, d in latest.items() if _usable(d)]
    return sorted(entries, key=lambda e: (e["name"].lower(), e["field_id"]))


def values_of(company_ids: list[str], field_ids: list[str]) -> dict[str, dict[str, Any]]:
    """company id -> {field id: counted Argus value}, for the given companies that have at least one."""
    ids = [uuid.UUID(c) for c in company_ids]
    with tx() as s:
        isins = dict(s.execute(select(m.CompanyIdentifier.company_id, m.CompanyIdentifier.value).where(
            m.CompanyIdentifier.company_id.in_(ids), m.CompanyIdentifier.scheme == m.IdScheme.ISIN,
            m.CompanyIdentifier.valid_to.is_(None))).all())
    argus = argus_companies(field_ids)
    refs = {str(c): f"isin_{isins[c]}" if c in isins else str(c) for c in ids}
    return {c: argus[ref]["indicators"] for c, ref in refs.items() if ref in argus}


def create_prepared(definition: Definition2, name: str, by: str) -> dict:
    """Saves a format-2 definition built in code. Its rule fields need not be Argus fields (the analyst agent's
    theme exposure is none), which `_checked2` would refuse."""
    _check_weights(definition)
    _check_sums(definition)
    return create_scorecard(RATINGS, {"name": name}, by, id_prefix="rt", columns=_columns2(definition))


def _specs(definition: ScorecardDefinition) -> list[IndicatorSpec]:
    return [spec for group in definition.groups for spec in group.indicators]


def _check_rules(definition: ScorecardDefinition) -> None:
    """422 on what ratings do not support: conditional rules, caps, one field twice, fractional band minimums."""
    seen: set[str] = set(COMPANY_FIELDS)  # the engine reads these names from the company, never from a metric
    for group in definition.groups:
        if group.cap is not None:
            raise Invalid("group caps are not available for ratings")
        for spec in group.indicators:
            if spec.rule.type == "conditional":
                raise Invalid("conditional rules are not available for ratings")
            if spec.id in COMPANY_FIELDS:
                raise Invalid(f"field {spec.id} cannot be a rating metric")
            if spec.id in seen:
                raise Invalid(f"field {spec.id} is used more than once")
            seen.add(spec.id)
    if any(b.min is not None and not float(b.min).is_integer() for b in scale_of(definition).bands):
        raise Invalid("band minimums must be whole numbers")


def _normalise(definition: ScorecardDefinition) -> None:
    """Defaults and gates ratings fix: a missing metric is reweighted, and the transition-only gates are off."""
    for spec in _specs(definition):
        if "missing_policy" not in spec.model_fields_set:
            spec.missing_policy = "reweight"
    gates = definition.gates
    gates.redline_cap = gates.flag_penalty = gates.divergence_tag = False


def _validated(model: type[BaseModel], raw: dict) -> Any:
    try:
        return model.model_validate(raw)
    except ValidationError as exc:
        raise Invalid("; ".join(f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in exc.errors())) from None


def _check_weights(definition: Definition2) -> None:
    """Weights are whole numbers; on save each level sums to 100."""
    levels = [definition.pillars, *(p.themes for p in definition.pillars), *(t.metrics for p in definition.pillars
                                                                             for t in p.themes)]
    if not all(float(x.weight).is_integer() for level in levels for x in level):
        raise Invalid("weights must be whole numbers")


def _check_sums(definition: Definition2) -> None:
    if (total := sum(p.weight for p in definition.pillars)) != 100:
        raise Invalid(f"pillar weights sum to {total:g}, must be 100")
    for p in definition.pillars:
        if (total := sum(t.weight for t in p.themes)) != 100:
            raise Invalid(f"theme weights in pillar {p.id} sum to {total:g}, must be 100")


def _check_rule(number: int, rule: Any, fields_by_id: dict[str, dict], letters: list[str]) -> None:
    entry = fields_by_id.get(rule.field_id)
    if entry is None:
        raise Invalid(f"rule {number}: unknown field {rule.field_id}")
    kind = entry["data_type"]
    if kind in ("boolean", "enum") and rule.op != "=":
        raise Invalid(f'rule {number}: only "=" works for a yes/no or list field')
    expected = {"boolean": bool, "enum": str}.get(kind, float)  # pydantic has already made a number a float
    if type(rule.value) is not expected:
        raise Invalid(f"rule {number}: the value does not fit the field's type ({kind})")
    if rule.type == "cap" and rule.at_most not in letters:
        raise Invalid(f"letter {rule.at_most} is not on this rating's scale")


def _checked2(raw: dict, *, for_save: bool) -> Definition2:
    """A format-2 definition (spec rating-builder-2) that fits the schema, the rating rules and the field list."""
    definition = _validated(Definition2, raw)
    _check_weights(definition)
    if any(b.min is not None and not float(b.min).is_integer() for b in sorted_bands(definition.rating_scale)):
        raise Invalid("band minimums must be whole numbers")
    pillar_ids = [p.id for p in definition.pillars]
    if dup := next((i for i in pillar_ids if pillar_ids.count(i) > 1), None):
        raise Invalid(f"pillar id {dup} is used more than once")
    for p in definition.pillars:
        theme_ids = [t.id for t in p.themes]
        if dup := next((i for i in theme_ids if theme_ids.count(i) > 1), None):
            raise Invalid(f"theme id {dup} is used more than once in pillar {p.id}")
    seen: set[str] = set()
    for metric in metrics_of(definition):
        if metric.field_id in seen:
            raise Invalid(f"field {metric.field_id} is used more than once")
        seen.add(metric.field_id)
    if for_save:
        _check_sums(definition)
    ranked = [metric.field_id for metric in metrics_of(definition) if metric.rule.type == "rank"]
    if definition.rules or ranked:
        fields_by_id = {f["field_id"]: f for f in fields()}  # one query for the rank and the rule checks
        for field_id in ranked:
            if fields_by_id.get(field_id, {}).get("data_type") in ("boolean", "enum"):
                raise Invalid(f"field {field_id}: rank needs a number field")
        letters = [b.letter for b in sorted_bands(definition.rating_scale)]
        for number, rule in enumerate(definition.rules, 1):
            _check_rule(number, rule, fields_by_id, letters)
    return definition


def _checked(body: dict, *, for_save: bool) -> ScorecardDefinition | Definition2:
    """The body's `definition`, validated against its format and the rating rules, normalised."""
    if "scorecard" in body or not isinstance(body.get("definition"), dict):
        raise Invalid("body must be {name, definition}")
    if "pillars" in body["definition"]:
        return _checked2(body["definition"], for_save=for_save)
    definition = parse_definition(body["definition"], for_save=for_save)
    _check_rules(definition)
    _normalise(definition)
    return definition


def _sourced(values: dict, specs: list[IndicatorSpec]) -> int:
    """How many metrics the engine can score from this company's values."""
    return sum(rule_output(spec, values) is not None for spec in specs)


def _coverage(sourced: int, total: int) -> int:
    return 100 * sourced // total


def _letter(definition: ScorecardDefinition, score: int) -> str:
    """The first band, best first, whose minimum the whole-number score reaches; so score and letter agree."""
    bands = sorted(scale_of(definition).bands, key=lambda b: float("-inf") if b.min is None else b.min, reverse=True)
    return next((b.letter for b in bands if b.min is None or score >= b.min), bands[-1].letter)


def _metric(field_id: str, top: float, company: dict, points: float | None, cites: dict[int, dict]) -> dict:
    if points is None:  # no value, or one the rule cannot score
        return {"value": None, "points": None, "max_points": top, "missing": True, "status": None, "citation": None}
    fact = company["argus"].get(field_id) or {}  # a what-if value has no stored fact
    cite = cites.get(fact.get("observation_id"))
    return {"value": company["indicators"][field_id], "points": points, "max_points": top, "missing": False,
            "status": fact.get("status"), "citation": {k: cite[k] for k in _CITATION_KEYS} if cite else None}


def _row(ref: str, company: dict, result: dict, definition: ScorecardDefinition, cites: dict[int, dict],
         sourced: int) -> dict:
    specs = _specs(definition)
    points = {sid: out["output"] for g in result["groups"].values() for sid, out in g["indicators"].items()}
    composite = result["composite"]
    score = None if composite is None else math.floor(composite)
    return {
        "issuer_ref": ref, "company": company["company"], "score": score,
        "letter": None if score is None else _letter(definition, score),
        "coverage_pct": _coverage(sourced, len(specs)), "sourced": sourced, "indicators_total": len(specs),
        "provisional": result["provisional"],
        "groups": {gid: None if g["score"] is None else math.floor(g["score"]) for gid, g in result["groups"].items()},
        "indicators": {spec.id: _metric(spec.id, top_points(spec), company, points[spec.id], cites) for spec in specs},
    }


def _companies(definition: ScorecardDefinition, with_citations: bool) -> list[dict]:
    """One row per company with a counted value for any metric, best score first, unscored last."""
    specs = _specs(definition)
    enums = frozenset(spec.id for spec in specs if spec.rule.type == "enum")  # "yes" must reach the map as "yes"
    argus = argus_companies([spec.id for spec in specs], enums)
    sourced = {ref: _sourced(c["indicators"], specs) for ref, c in argus.items()}
    engine_in = {ref: {**c["indicators"], "coverage_pct": _coverage(sourced[ref], len(specs))}
                 for ref, c in argus.items()}
    results = evaluate_scorecard(definition, engine_in)
    ids = [a["observation_id"] for c in argus.values() for a in c["argus"].values()]
    cites = citations(ids, primary_only=True) if with_citations else {}
    rows = [_row(ref, argus[ref], results[ref], definition, cites, sourced[ref]) for ref in argus]
    return sorted(rows, key=lambda r: (r["score"] is None, -(r["score"] or 0), r["company"] or ""))


def _covered2(definition: Definition2) -> dict[str, dict]:
    """issuer ref -> Argus entry for the companies with a counted value for at least one metric; rule fields ride
    along in `indicators` but make no company covered."""
    metric_ids = [m.field_id for m in metrics_of(definition)]
    enums = frozenset(m.field_id for m in metrics_of(definition) if m.rule.type == "enum") | frozenset(
        r.field_id for r in definition.rules if isinstance(r.value, str))  # "yes" must stay "yes"; a text rule value means an enum field (checked on save)
    argus = argus_companies(list(dict.fromkeys([*metric_ids, *(r.field_id for r in definition.rules)])), enums)
    return {ref: c for ref, c in argus.items() if any(fid in c["indicators"] for fid in metric_ids)}


def _rows2(definition: Definition2, covered: dict[str, dict], with_citations: bool,
           overrides: dict[str, dict] | None = None) -> list[dict]:
    """One row per covered company, best score first, unscored last; an approved override sets the final letter."""
    overrides = overrides or {}
    results = evaluate(definition, {ref: c["indicators"] for ref, c in covered.items()})
    ids = [a["observation_id"] for c in covered.values() for a in c["argus"].values() if a["observation_id"]]
    cites = citations(ids, primary_only=True) if with_citations else {}
    total = len(metrics_of(definition))
    rows = []
    for ref, company in covered.items():
        r = results[ref]
        coverage = _coverage(r["sourced"], total)
        override = overrides.get(ref)
        approved = override is not None and override["status"] == "approved"
        rows.append({
            "issuer_ref": ref, "company": company["company"], "score": r["score"],
            "letter": override["letter"] if approved else r["calc_letter"],
            "calc_letter": r["calc_letter"], "coverage_pct": coverage, "sourced": r["sourced"],
            "indicators_total": total, "provisional": coverage < definition.provisional_below,
            "pillars": r["pillars"], "rules_applied": r["rules_applied"], "override": override,
            "indicators": {fid: _metric(fid, x["max_points"], company, x["points"], cites)
                           for fid, x in r["metrics"].items()}})
    return sorted(rows, key=lambda r: (r["score"] is None, -(r["score"] or 0), r["company"] or ""))


def _envelope(definition: ScorecardDefinition | Definition2, rating_id: str | None = None, version: int | None = None,
              status: str | None = None, with_citations: bool = True) -> dict:
    """Saved versions (rating_id given) carry their overrides; a preview has none."""
    if isinstance(definition, Definition2):
        overrides = _overrides(rating_id, version) if rating_id else {}
        rows = _rows2(definition, _covered2(definition), with_citations, overrides)
    else:
        rows = _companies(definition, with_citations)
    return {"rating_id": rating_id, "version": version, "status": status, "companies": rows}


def preview(body: dict) -> dict:
    """Results of an unsaved definition over today's values; weights need not sum to 100."""
    return _envelope(_checked(body, for_save=False))


def _parsed(stored: dict) -> ScorecardDefinition | Definition2:
    return Definition2.model_validate(stored) if "pillars" in stored else ScorecardDefinition.model_validate(stored)


def _stored(rating_id: str, version: int) -> tuple[ScorecardDefinition | Definition2, dict]:
    summary = get_scorecard(RATINGS, rating_id)
    row = next((v for v in summary["versions"] if v["version"] == version), None)
    if row is None:
        raise NotFound(f"rating {rating_id} has no version {version}")
    return _parsed(row["definition"]), row


def _columns2(definition: Definition2) -> dict:
    """The scorecards columns of a format-2 version; only what the body set is kept, so a read returns what was saved."""
    data = definition.model_dump(mode="json", exclude_unset=True)
    return {"groups_jsonb": data["pillars"], "indicator_rules_jsonb": {},
            "conditional_functions_jsonb": {"format": 2, "rules": data.get("rules", []),
                                            "provisional_below": definition.provisional_below},
            "rating_scale_jsonb": definition.model_dump(mode="json")["rating_scale"]}


def _payload(body: dict, *, name_required: bool = False) -> tuple[dict, dict | None]:
    """The body as the scorecard store takes it: its name and the checked, normalised definition (a format-2
    definition travels as ready-made columns)."""
    name = body.get("name")
    if name is None and not name_required:
        stored = None
    elif isinstance(name, str) and name.strip():
        stored = name.strip()
    else:
        raise Invalid("name is required")
    definition = _checked(body, for_save=True)
    if isinstance(definition, Definition2):
        return {"name": stored}, _columns2(definition)
    return {"name": stored, "scorecard": definition.model_dump(mode="json")}, None


def create(body: dict, by: str) -> dict:
    payload, columns = _payload(body, name_required=True)
    return create_scorecard(RATINGS, payload, by, id_prefix="rt", columns=columns)


def list_ratings() -> list[dict]:
    """Newest first."""
    return list_scorecards(RATINGS)[::-1]


def get(rating_id: str) -> dict:
    return get_scorecard(RATINGS, rating_id)


def new_version(rating_id: str, body: dict | None, by: str) -> dict:
    """A new draft: the body's definition, else a copy of the latest version's."""
    has_definition = bool(body) and bool(body.keys() - {"name"})
    payload, columns = _payload(body) if has_definition else (None, None)
    return new_scorecard_version(RATINGS, rating_id, payload, by, columns=columns)


def update_version(rating_id: str, version: int, body: dict, by: str) -> dict:
    """Validates before it looks at the version's status: a bad body is a 422 even on a ratified version."""
    payload, columns = _payload(body)
    return update_scorecard_version(RATINGS, rating_id, version, payload, by, columns=columns)


def ratify(rating_id: str, version: int, by: str) -> dict:
    return ratify_version(RATINGS, rating_id, version, by)


def results(rating_id: str, version: int) -> dict:
    """A saved version over today's values."""
    definition, row = _stored(rating_id, version)
    return _envelope(definition, rating_id, version, row["status"])


def what_if(rating_id: str, version: int, body: dict) -> dict:
    """One company's result with the given values in place of its stored ones; ranks are recomputed."""
    definition, _ = _stored(rating_id, version)
    if not isinstance(definition, Definition2):
        raise Invalid("what-if needs a rating of format 2")
    values = body.get("values")
    if not isinstance(values, dict):
        raise Invalid("body must be {issuer_ref, values}")
    covered = _covered2(definition)
    ref = body.get("issuer_ref")
    if ref not in covered:
        raise NotFound(f"no company {ref} in rating {rating_id}")
    known = {m.field_id for m in metrics_of(definition)} | {r.field_id for r in definition.rules}
    if unknown := next((f for f in values if f not in known), None):
        raise Invalid(f"field {unknown} is not a metric or rule field of this rating")
    company = covered[ref]
    covered[ref] = {**company, "indicators": {**company["indicators"], **values},
                    "argus": {k: v for k, v in company["argus"].items() if k not in values}}
    return next(r for r in _rows2(definition, covered, True) if r["issuer_ref"] == ref)


def diff(rating_id: str, version: int, against: int) -> dict:
    """The companies whose final letter in `version` differs from the one in `against`, by company name."""
    rows = {v: {r["issuer_ref"]: r for r in _envelope(_stored(rating_id, v)[0], rating_id, v, with_citations=False)["companies"]}
            for v in (version, against)}
    changed = []
    for ref in rows[version].keys() | rows[against].keys():
        new, old = rows[version].get(ref, {}), rows[against].get(ref, {})
        if new.get("letter") != old.get("letter"):
            changed.append({"issuer_ref": ref, "company": (new or old)["company"], "from": old.get("letter"),
                            "to": new.get("letter"), "score_from": old.get("score"), "score_to": new.get("score")})
    return {"against": against, "changed": sorted(changed, key=lambda c: (c["company"] or "", c["issuer_ref"]))}


def by_company(issuer_ref: str) -> list[dict]:
    """The latest ratified version of every rating that covers the company, by rating name."""
    out = []
    for rating in list_scorecards(RATINGS):
        ratified = [v for v in rating["versions"] if v["status"] == "ratified"]
        if not ratified:
            continue
        latest = max(ratified, key=lambda v: v["version"])
        rows = _envelope(_parsed(latest["definition"]), rating["id"], latest["version"], with_citations=False)["companies"]
        if row := next((r for r in rows if r["issuer_ref"] == issuer_ref), None):
            out.append({"rating_id": rating["id"], "name": rating["name"], "version": latest["version"],
                        "letter": row["letter"], "score": row["score"], "provisional": row["provisional"]})
    return sorted(out, key=lambda e: e["name"])


def _docs() -> JsonDocumentRepo:
    return JsonDocumentRepo(require_dsn(get_settings()), OVERRIDES_NAMESPACE)


def _doc_key(rating_id: str, version: int) -> str:
    return f"rating_overrides:{rating_id}:{version}"


def _overrides(rating_id: str, version: int) -> dict[str, dict]:
    """issuer ref -> override of that version."""
    return _docs().get(_doc_key(rating_id, version)) or {}


def propose_override(rating_id: str, version: int, body: dict, by: str) -> dict:
    """Records (or replaces) the company's override as `proposed`; it counts once another user approves it."""
    ref, letter, reason = body.get("issuer_ref"), body.get("letter"), body.get("reason")
    if not isinstance(reason, str) or not reason.strip():
        raise Invalid("an override needs a reason")
    definition, _ = _stored(rating_id, version)
    if not isinstance(definition, Definition2):
        raise Invalid("overrides need a rating of format 2")
    if not isinstance(ref, str) or ref not in _covered2(definition):
        raise NotFound(f"no company {ref} in rating {rating_id}")
    if letter not in [b.letter for b in sorted_bands(definition.rating_scale)]:
        raise Invalid(f"letter {letter} is not on this rating's scale")
    override = {"letter": letter, "reason": reason.strip(), "proposed_by": by, "status": "proposed",
                "approved_by": None}
    _docs().update(_doc_key(rating_id, version), lambda doc: {**(doc or {}), ref: override})
    return override


def approve_override(rating_id: str, version: int, issuer_ref: str, by: str) -> dict:
    _stored(rating_id, version)

    def approve(doc: dict | None) -> dict:
        override = (doc or {}).get(issuer_ref)
        if override is None:
            raise NotFound(f"no override for {issuer_ref} in rating {rating_id} version {version}")
        if override["proposed_by"] == by:
            raise Forbidden("the proposer cannot approve their own override")
        if override["status"] == "approved":
            return doc
        return {**doc, issuer_ref: {**override, "status": "approved", "approved_by": by}}

    return _docs().update(_doc_key(rating_id, version), approve)[issuer_ref]


def remove_override(rating_id: str, version: int, issuer_ref: str) -> None:
    _stored(rating_id, version)

    def remove(doc: dict | None) -> dict:
        if issuer_ref not in (doc or {}):
            raise NotFound(f"no override for {issuer_ref} in rating {rating_id} version {version}")
        return {k: v for k, v in doc.items() if k != issuer_ref}

    _docs().update(_doc_key(rating_id, version), remove)


def _cell(value: Any) -> str:
    """Empty for null, `true`/`false` for booleans, a whole number without a decimal point, else repr of the float;
    text is defused against spreadsheet formulas."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        return str(int(value)) if value.is_integer() else repr(value)
    return csv_text(value)


def results_csv(rating_id: str, version: int) -> str:
    definition, row = _stored(rating_id, version)
    result = _envelope(definition, rating_id, version, row["status"], with_citations=False)
    ids = [m.field_id for m in metrics_of(definition)] if isinstance(definition, Definition2) \
        else [spec.id for spec in _specs(definition)]
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    two = isinstance(definition, Definition2)
    writer.writerow(["company", "issuer_ref", "score", "letter", *(["calc_letter"] if two else []), "coverage_pct",
                     "provisional", "rating_version", "rating_status",
                     *(c for sid in ids for c in (sid, f"{sid}_points"))])
    for row in result["companies"]:
        head = [row["company"], row["issuer_ref"], row["score"], row["letter"], *([row["calc_letter"]] if two else []),
                row["coverage_pct"], row["provisional"], result["version"], result["status"]]
        metrics = [row["indicators"][sid][key] for sid in ids for key in ("value", "points")]
        writer.writerow([_cell(v) for v in (*head, *metrics)])
    return out.getvalue()
