"""Evidence and action-barrier audit per company (spec Screen 4, D3, D13, D21).

Section A matches each decarbonisation lever to the live barrier ratings of its region and classifies it;
Section B lines up every active plan indicator with the company's value: an analyst input, or an Argus fact with
its review status and cited passage. Reads the project's live matrix and indicators, so a ratified overlay shows
up at once. This module owns the D13 lever verdicts; Plan Analysis and the company page reuse `lever_rows`.
"""

from __future__ import annotations

from typing import Any

from arp.domains.transition.argus_values import citations, project_companies
from arp.domains.transition.overlays import barrier_matrix, indicators
from arp.domains.transition.store import NotFound

BARRIER_TYPES = {"Technology": "tech", "Regulation": "regulatory", "Demand & Economics": "demand"}  # D3
_RANK = {"L": 0, "M": 1, "H": 2}
_YES = {"YES", "Y", "TRUE", "1"}


def lowest_barrier(matrix: dict, criteria: list[dict], sector: str | None, category: str, region: str | None) -> dict | None:
    """The lowest-rated live cell of `sector`'s `category` criteria in `region` (L < M < H)."""
    found = []
    for c in criteria:
        if c["sector"] == sector and c["category"] == category:
            rating = matrix.get(c["code"], {}).get(region or "", {}).get("rating")
            if rating in _RANK:
                found.append({"criterion_code": c["code"], "rating": rating})
    return min(found, key=lambda f: _RANK[f["rating"]]) if found else None


def _tech(matrix: dict, criteria: list[dict], lever: dict, sector: str | None, region: str | None) -> dict | None:
    code = lever.get("criterion_code")
    if not code:
        return lowest_barrier(matrix, criteria, sector, "Technology", region)
    rating = matrix.get(code, {}).get(region or "", {}).get("rating")
    return {"criterion_code": code, "rating": rating} if rating in _RANK else None


def verdict(lever: dict, tech_rating: str | None) -> str:
    """D13, in order: unfunded or delayed, then the Tech barrier rating."""
    allocated, needed = lever.get("capex_allocated"), lever.get("capex_needed")
    unfunded = allocated is not None and bool(needed) and allocated / needed < 1.0
    if lever.get("status") == "Delayed" or unfunded:
        return "unfunded_delayed"
    if tech_rating in ("M", "L"):
        return "tech_barrier_dependent"
    return "credible" if tech_rating == "H" else "no_barrier_match"


def abatement_on_l_or_m_tech(levers: list[dict]) -> float | None:
    """D13: share of promised abatement whose matched Tech barrier is `M` or `L`; None without levers."""
    if not levers:
        return None
    total = sum(lv.get("promised_abatement_share") or 0.0 for lv in levers)
    at_risk = sum(lv.get("promised_abatement_share") or 0.0 for lv in levers if lv["tech_rating"] in ("M", "L"))
    return round(at_risk / total * 100, 1) if total else 0.0


def _is_yes(value: Any) -> bool:
    return value is True or str(value).strip().upper() in _YES


def _rule_check(item: dict, values: dict) -> str | None:
    """`requires` rules only: a YES whose parent is not YES fails (the bundled presets' REQUIRES_YES meaning)."""
    requires = [r for r in item.get("rules") or [] if r.get("kind") == "requires"]
    if not requires or not _is_yes(values.get(item["id"])):
        return None
    return "pass" if all(_is_yes(values.get(r["field"])) for r in requires) else "fail"


def _section_b(items: list[dict], values: dict, argus: dict, cited: dict[int, dict]) -> list[dict]:
    """`argus`: field id -> {status, observation_id} of the Argus facts behind `values` (analyst fields absent)."""
    rows = []
    for item in items:
        if not (item["has_bundled"] or item["status"] == "ratified"):
            continue  # an analyst-added indicator counts once ratified
        value = values.get(item["id"])
        missing = value is None or (isinstance(value, str) and value.strip().upper() == "N/A")
        fact = argus.get(item["id"])
        status = "missing" if missing else (fact["status"] if fact else "analyst_assessment")
        rows.append({"id": item["id"], "identifier": item.get("identifier"), "category": item.get("category"),
                     "classification": item.get("classification"), "value": value,
                     "review_status": status, "rule_check": None if missing else _rule_check(item, values),
                     "evidence": cited.get(fact["observation_id"]) if fact and not missing else None})
    return rows


def lever_rows(inputs: dict, matrix: dict) -> tuple[list[dict], float | None]:
    """Each lever with its matched barriers and D13 verdict, and `abatement_on_l_or_m_tech_pct`."""
    cells = matrix["cells"]
    criteria = [c for c in matrix["criteria"] if c["status"] != "proposed"]
    sector, home = inputs.get("sector"), inputs.get("region")
    levers = []
    for lever in inputs.get("levers") or []:
        region = lever.get("region") or home
        tech = _tech(cells, criteria, lever, sector, region)
        barriers = {"tech": tech, "regulatory": lowest_barrier(cells, criteria, sector, "Regulation", region),
                    "demand": lowest_barrier(cells, criteria, sector, "Demand & Economics", region)}
        allocated, needed = lever.get("capex_allocated"), lever.get("capex_needed")
        rating = tech["rating"] if tech else None
        levers.append({**lever, "region": region, "barriers": barriers, "tech_rating": rating,
                       "matched_criterion": tech["criterion_code"] if tech else lever.get("criterion_code"),
                       "funding_ratio": round(allocated / needed, 3) if allocated is not None and needed else None,
                       "verdict": verdict(lever, rating)})
    return levers, abatement_on_l_or_m_tech(levers)


def company_audit(project_id: str, ref: str, inputs: dict, matrix: dict | None = None,
                  items: list[dict] | None = None, cited: dict[int, dict] | None = None) -> dict:
    """The audit of one company from its merged inputs (`project_companies`); `matrix` and `items` (the project's
    indicators) let a caller audit many companies on one read of each. `cited` holds the Argus citations Section B
    shows; batch callers leave it out."""
    matrix = matrix if matrix is not None else barrier_matrix(project_id)
    items = items if items is not None else indicators(project_id)
    levers, at_risk = lever_rows(inputs, matrix)
    return {"issuer_ref": ref, "company": inputs.get("company") or ref, "sector": inputs.get("sector"),
            "region": inputs.get("region"), "levers": levers, "abatement_on_l_or_m_tech_pct": at_risk,
            "indicators": _section_b(items, inputs.get("indicators") or {}, inputs.get("argus") or {}, cited or {})}


def evidence_audit(project_id: str, ref: str) -> dict:
    inputs = project_companies(project_id).get(ref)
    if inputs is None:
        raise NotFound(f"unknown company {ref}")
    facts = (inputs.get("argus") or {}).values()
    return company_audit(project_id, ref, inputs, cited=citations([f["observation_id"] for f in facts]))
