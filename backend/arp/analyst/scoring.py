"""Scores analyst packages against eval cases (spec analyst-agent-lab, AC-2..4 and AC-19).

Reads the case file and one package JSON per case as plain dicts, so it needs nothing from the run code.
A package is matched to a case by file name: `<packages>/<case id>.json`. Companies match by normalised name; core companies outside the base universe are `unreachable`, not misses.
"""

from __future__ import annotations

import json
import math
import re
from pathlib import Path
from statistics import mean

import openpyxl

# Rating bands come as numbers (higher is better) or as letter grades, best first.
LETTER_BANDS = ["A+", "A", "A-", "B+", "B", "B-", "C+", "C", "C-", "D+", "D", "D-", "E", "F"]
MAX_METRICS = {"seconds", "cost_usd", "excluded_hits"}  # a gate fails when these go above the threshold
_LEGAL_SUFFIX = re.compile(r"\b(inc|corp|corporation|plc|ag|se|sa|nv|ltd|limited|co|company|holdings?|group)\b")


def norm(name: str) -> str:
    return " ".join(_LEGAL_SUFFIX.sub(" ", re.sub(r"[^\w ]", " ", name.casefold().replace("&", " and "))).split())


def load_universe_names(path: Path) -> set[str]:
    """Normalised company names of a holdings workbook (data/holdings/MSCI_World.xlsx): the sheet's `Name` column."""
    sheet = openpyxl.load_workbook(path, read_only=True).worksheets[0]
    rows = sheet.iter_rows(values_only=True)
    header = next(r for r in rows if r and "Name" in r)
    column = header.index("Name")
    return {norm(r[column]) for r in rows if r[column]}


def load_cases(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def band_value(band: float | str) -> float:
    """A number the rating sorts by: higher is better."""
    if isinstance(band, (int, float)):
        return float(band)
    if band in LETTER_BANDS:
        return float(len(LETTER_BANDS) - LETTER_BANDS.index(band))
    raise ValueError(f"unknown rating band {band!r}: use a number or one of {', '.join(LETTER_BANDS)}")


def _ranks(values: list[float]) -> list[float]:
    """1-based ranks, ties share the average rank."""
    order = sorted(range(len(values)), key=lambda i: values[i])
    ranks = [0.0] * len(values)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and values[order[j + 1]] == values[order[i]]:
            j += 1
        for k in range(i, j + 1):
            ranks[order[k]] = (i + j) / 2 + 1
        i = j + 1
    return ranks


def spearman(xs: list[float], ys: list[float]) -> float:
    """Rank correlation; 0.0 when fewer than 3 pairs or one side has no spread."""
    if len(xs) < 3:
        return 0.0
    rx, ry = _ranks(xs), _ranks(ys)
    mx, my = mean(rx), mean(ry)
    num = sum((a - mx) * (b - my) for a, b in zip(rx, ry, strict=True))
    den = math.sqrt(sum((a - mx) ** 2 for a in rx) * sum((b - my) ** 2 for b in ry))
    return num / den if den else 0.0


def _role_ok(case: dict, name: str, role: str) -> bool | None:
    """Core companies must be pure_play or significant, edge companies minor; None for companies the case does not grade."""
    if name in {norm(c) for c in case["core"]}:
        return role in ("pure_play", "significant")
    if name in {norm(c) for c in case["edge"]}:
        return role == "minor"
    return None


def _evidence_cov(package: dict) -> float:
    """Share of claim numbers whose claim has a `supported` verdict; 0.0 when the package states no numbers."""
    verdicts = {v["claim_id"]: v["verdict"] for v in package.get("verdicts", [])}
    total = supported = 0
    for claim in package.get("claims", []):
        total += len(claim.get("numbers", []))
        if verdicts.get(claim["claim_id"]) == "supported":
            supported += len(claim.get("numbers", []))
    return supported / total if total else 0.0


def _spearman(case: dict, package: dict, names: dict[str, str]) -> float:
    """Expected top-10 order against the package's bands, over the top-10 companies the package rated."""
    bands = {names[cid]: band_value(b) for cid, b in package.get("rating", {}).get("bands", {}).items() if cid in names}
    rated = [(i, bands[norm(c)]) for i, c in enumerate(case["top10"]) if norm(c) in bands]
    return spearman([-i for i, _ in rated], [b for _, b in rated])


def score(case: dict, package: dict, base_universe: set[str] | None = None) -> dict[str, float]:
    """Recall counts only core companies in `base_universe` (all of them when None); the rest are `unreachable`."""
    members = package.get("universe", [])
    names = {m["company_id"]: norm(m["name"]) for m in members}
    found = set(names.values())
    core = {norm(c) for c in case["core"]}
    reachable = core if base_universe is None else core & base_universe
    graded = [ok for m in members if (ok := _role_ok(case, norm(m["name"]), m["role"])) is not None]
    trace = package.get("trace", {})
    return {
        "recall": len(reachable & found) / len(reachable) if reachable else 0.0,
        "unreachable": len(core - reachable),
        "excluded_hits": len(found & {norm(c) for c in case["exclude"]}),
        "role_acc": sum(graded) / len(graded) if graded else 0.0,
        "evidence_cov": _evidence_cov(package),
        "spearman": _spearman(case, package, names),
        "seconds": float(trace.get("seconds", 0)),
        "cost_usd": float(trace.get("cost_usd", 0)),
    }


def _p90(values: list[float]) -> float:
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, math.ceil(0.9 * len(ordered)) - 1)]


def aggregate(rows: list[dict[str, float]]) -> dict[str, float]:
    """Over all cases: mean for quality, p90 for seconds and cost per run, sum for excluded hits."""
    out = {k: mean(r[k] for r in rows) for k in ("recall", "role_acc", "evidence_cov", "spearman")}
    out |= {k: _p90([r[k] for r in rows]) for k in ("seconds", "cost_usd")}
    out["excluded_hits"] = sum(r["excluded_hits"] for r in rows)
    out["unreachable"] = sum(r["unreachable"] for r in rows)
    return out


def gate_failures(totals: dict[str, float], thresholds: dict[str, float], missing: list[str]) -> list[str]:
    failures = [f"GATE FAIL {case}: no package" for case in missing]
    for key, limit in thresholds.items():
        value = totals[key]
        if key in MAX_METRICS and round(value, 2) > limit:
            failures.append(f"GATE FAIL {key} {value:.2f} > {limit:.2f}")
        elif key not in MAX_METRICS and round(value, 2) < limit:
            failures.append(f"GATE FAIL {key} {value:.2f} < {limit:.2f}")
    return failures


def format_row(label: str, metrics: dict[str, float]) -> str:
    ints = {"excluded_hits", "unreachable"}
    cells = [f"{k} {int(v) if k in ints else format(v, '.2f')}" for k, v in metrics.items()]
    return f"{label:<16}" + "  ".join(cells)
