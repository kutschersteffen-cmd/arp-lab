"""Plan Analysis (Screen 1): the project's companies with their live dimension cells, and one company's page.

Everything is read at request time from the company inputs and Argus values (D21) and the project's live overlays, so a ratified
barrier cell or pathway shows on the next read (spec transition-intel-workbench §2, Screen 1; D13, D21). Lever verdicts come
from the evidence audit (`audit.lever_rows`).
"""

from __future__ import annotations

from arp.domains.argus.public import PRESETS
from arp.domains.transition.argus_values import TRANSITION_PRESETS, project_companies
from arp.domains.transition.audit import lever_rows, lowest_barrier
from arp.domains.transition.overlays import barrier_matrix, indicators, pathways
from arp.domains.transition.store import NotFound

COVERAGE_PRESETS = TRANSITION_PRESETS
_CAPEX_RY = "tc_lowcarbon_capex_share_pct"
_CAPEX_RY1 = "tc_lowcarbon_capex_share_pct_planned"


def _known(v) -> bool:
    return v is not None and v != "N/A" and v != ""


def _preset_fields() -> dict[str, list[str]]:
    return {pid: [f.field_id for f in PRESETS[pid]().fields] for pid in COVERAGE_PRESETS}


def _coverage(values: dict, given: float | None, preset_fields: dict[str, list[str]]) -> dict:
    presets = {}
    for pid, fields in preset_fields.items():
        have = [f for f in fields if _known(values.get(f))]
        presets[pid] = {"pct": round(100 * len(have) / len(fields), 1) if fields else 0.0,
                        "missing": [f for f in fields if f not in have]}
    pct = given if given is not None else round(sum(p["pct"] for p in presets.values()) / len(presets), 1)
    return {"pct": pct, "presets": presets}


def _sector_barriers(matrix: dict, sector: str | None) -> list[dict]:
    out = []
    for c in matrix["criteria"]:
        if c.get("sector") != sector:
            continue
        cells = matrix["cells"].get(c["code"], {})
        out.append({"code": c["code"], "criterion": c.get("criterion"), "category": c.get("category"),
                    "regions": {r: {"rating": cell.get("rating"), "status": cell.get("status"),
                                    "proposed_rating": (cell.get("proposed") or {}).get("rating")}
                                for r, cell in cells.items()}})
    return out


def _walk_talk(inputs: dict, kinds: dict[str, str]) -> dict:
    """The given walk/talk %, else the share of walk (talk) indicators answered Yes."""
    values = inputs.get("indicators") or {}
    out = {}
    for kind in ("walk", "talk"):
        given = inputs.get(f"{kind}_pct")
        ids = [i for i, k in kinds.items() if k == kind]
        answered = [values[i] for i in ids if isinstance(values.get(i), bool)]
        out[f"{kind}_pct"] = given if given is not None else (
            round(100 * sum(answered) / len(ids), 1) if answered and ids else None)
    return out


def _kinds(project_id: str) -> dict[str, str]:
    return {i["id"]: i.get("classification") for i in indicators(project_id)}


def _company_row(ref: str, inputs: dict, matrix: dict, paths: dict[str, dict], preset_fields: dict,
                 kinds: dict[str, str]) -> dict:
    values = inputs.get("indicators") or {}
    sector, region = inputs.get("sector"), inputs.get("region")
    pathway = paths.get(sector or "")
    actual = values.get(_CAPEX_RY)
    bench = pathway.get("low_carbon_capex_pct") if pathway else None
    gap = round(actual - bench, 1) if isinstance(actual, int | float) and bench is not None else None
    levers, at_risk = lever_rows(inputs, matrix)
    live = [c for c in matrix["criteria"] if c["status"] != "proposed"]
    tech = lowest_barrier(matrix["cells"], live, sector, "Technology", region)
    return {
        "issuer_ref": ref, "company": inputs.get("company") or ref, "sector": sector, "region": region,
        "walk_talk": _walk_talk(inputs, kinds),
        "origin": inputs.get("origin", "analyst_assessment"),
        "capex": {"actual_pct": actual, "benchmark_pct": bench, "gap_pp": gap,
                  "benchmark_status": pathway.get("status") if pathway else None},
        "redlines": {"breached": inputs.get("redlines_breached") or 0, "flags": inputs.get("consistency_flags") or 0,
                     "barrier_rating": tech["rating"] if tech else None},
        "abatement_on_l_or_m_tech_pct": at_risk,
        "coverage": _coverage(values, inputs.get("coverage_pct"), preset_fields),
        "_levers": levers,
    }


def _avg(xs: list) -> float | None:
    xs = [x for x in xs if isinstance(x, int | float)]
    return round(sum(xs) / len(xs), 1) if xs else None


def plan_analysis(project_id: str) -> dict:
    """Landing matrix: stat tiles and one row per company with inputs."""
    matrix, preset_fields = barrier_matrix(project_id), _preset_fields()
    paths = {p["sector"]: p for p in pathways(project_id)}
    kinds = _kinds(project_id)
    every = project_companies(project_id, [f for fs in preset_fields.values() for f in fs])
    rows = [_company_row(ref, inp, matrix, paths, preset_fields, kinds) for ref, inp in every.items()]
    for r in rows:
        r.pop("_levers")
    rows.sort(key=lambda r: r["company"].lower())
    return {
        "project_id": project_id,
        "tiles": {
            "in_scope": len(rows),
            "avg_walk_pct": _avg([r["walk_talk"]["walk_pct"] for r in rows]),
            "avg_talk_pct": _avg([r["walk_talk"]["talk_pct"] for r in rows]),
            "redline_breaches": sum(r["redlines"]["breached"] for r in rows),
            "avg_coverage_pct": _avg([r["coverage"]["pct"] for r in rows]),
        },
        "sectors": sorted({r["sector"] for r in rows if r["sector"]}),
        "companies": rows,
    }


def company_detail(project_id: str, ref: str) -> dict:
    """One company's page: the landing row plus everything its five tabs show."""
    matrix, preset_fields = barrier_matrix(project_id), _preset_fields()
    every = project_companies(project_id, [f for fs in preset_fields.values() for f in fs])
    inputs = every.get(ref)
    if inputs is None:
        raise NotFound(f"no inputs or Argus values for company {ref}")
    paths = {p["sector"]: p for p in pathways(project_id)}
    row = _company_row(ref, inputs, matrix, paths, preset_fields, _kinds(project_id))
    values = inputs.get("indicators") or {}
    pathway = paths.get(inputs.get("sector") or "") or {}
    plan = [{k: i.get(k) for k in ("id", "identifier", "category", "classification", "question", "guideline", "status")}
            | {"answer": values.get(i["id"])} for i in indicators(project_id)]
    redlines = [{**r, "status": ("BREACHED" if values.get(r.get("fact")) is True else
                                 "PASS" if values.get(r.get("fact")) is False else "NO_DATA")}
                for r in pathway.get("redlines") or []]
    return {
        **{k: v for k, v in row.items() if k != "_levers"},
        "walk_talk_indicators": plan,
        "capex_detail": {
            "ry_pct": values.get(_CAPEX_RY), "ry1_pct": values.get(_CAPEX_RY1),
            "benchmark": {"low_carbon_capex_pct": pathway.get("low_carbon_capex_pct"), "status": pathway.get("status"),
                          "proposed": pathway.get("proposed")},
            "rd_tests": [{**t, "company_value": values.get(t.get("numerator"))} for t in pathway.get("rd_tests") or []],
            "delivery_kpis": [{**k, "company_value": values.get(k.get("field_id"))}
                              for k in pathway.get("delivery_kpis") or []],
        },
        "redline_checks": redlines,
        "internal_carbon_price": values.get("ta_assumed_carbon_price"),
        "scenario_prices": pathway.get("scenario_prices") or [],
        "barrier_exposure": _sector_barriers(matrix, inputs.get("sector")),
        "levers": row["_levers"],
        "companies": sorted(({"issuer_ref": r, "company": i.get("company") or r}
                             for r, i in every.items()), key=lambda c: c["company"].lower()),
    }
