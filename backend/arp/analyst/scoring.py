"""Scores analyst packages against eval cases (spec analyst-agent-lab, AC-2..4 and AC-19).

Reads the case file and one package JSON per case as plain dicts, so it needs nothing from the run code.
A package is matched to a case by file name: `<packages>/<case id>.json`. Companies match by name as written in
`data/holdings/MSCI_World.xlsx`, without legal forms and share classes (`norm`, `same_company`).
"""

from __future__ import annotations

import json
import math
import re
from pathlib import Path
from statistics import mean

import openpyxl

# Rating bands come as numbers (higher is better) or as letters, best first: the 7-band scale (AAA..CCC), the 5-band
# scale (A+..D) and plain letter grades all rank correctly in this one order.
LETTER_BANDS = ["AAA", "AA", "A+", "A", "A-", "BBB", "BB", "B+", "B", "B-", "CCC", "C+", "C", "C-", "D+", "D", "D-", "E", "F"]
MAX_METRICS = {"seconds", "cost_usd", "excluded_hits", "evidence_cov_na", "theme_run_seconds", "theme_run_cost_usd", "kalt_seconds", "kalt_cost_usd"}  # a gate fails when these go above the threshold
DEFAULT_THRESHOLDS = {"recall": 0.90, "role_acc": 0.80, "evidence_cov": 1.00, "spearman": 0.60, "seconds": 600, "cost_usd": 5.00}  # AC-19
# Legal forms and share classes the holdings workbook appends ("SIEMENS ENERGY N AG", "NIBE INDUSTRIER CLASS B"). Only
# stripped from the end of a name, so "Heineken Holding NV" stays distinct from "Heineken NV".
_TAIL = {
    "inc", "plc", "ag", "se", "sa", "nv", "ab", "asa", "oyj", "spa", "ltd", "limited", "co", "corp", "corporation", "company",
    "kk", "llc", "lp", "adr", "sdr", "ord", "ordinary", "registered", "reg", "pref", "preferred", "vz", "subordinate", "voting",
}


def norm(name: str) -> str:
    tokens = re.sub(r"[^\w ]", " ", re.sub(r"\([^)]*\)", " ", name.casefold().replace("&", " and "))).split()
    while tokens and (tokens[-1] in _TAIL or len(tokens[-1]) == 1 or tokens[-1] == "class"):
        tokens.pop()
    return " ".join(tokens)


def load_universe_names(path: Path) -> set[str]:
    """Normalised company names of a holdings workbook (data/holdings/MSCI_World.xlsx): the sheet's `Name` column."""
    sheet = openpyxl.load_workbook(path, read_only=True).worksheets[0]
    rows = sheet.iter_rows(values_only=True)
    header = next(r for r in rows if r and "Name" in r)
    column = header.index("Name")
    return {norm(r[column]) for r in rows if r[column]}


def load_cases(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def band_values(bands: dict[str, float | str]) -> dict[str, float]:
    """Numbers the rating sorts by: higher is better."""
    unknown = {b for b in bands.values() if isinstance(b, str) and b not in LETTER_BANDS}
    if unknown:
        raise ValueError(f"unknown rating bands {sorted(unknown)}: use numbers or letters from {', '.join(LETTER_BANDS)}")
    return {k: float(len(LETTER_BANDS) - LETTER_BANDS.index(b)) if isinstance(b, str) else float(b) for k, b in bands.items()}


def same_company(a: str, b: str) -> bool:
    """Normalised names are equal, or equal but for a truncated last word ("applied material" / "applied materials").
    A name with extra words is another company: Heineken Holding is not Heineken, SoftBank Group is not SoftBank."""
    if a == b:
        return True
    ta, tb = a.split(), b.split()
    if len(ta) != len(tb) or ta[:-1] != tb[:-1]:
        return False
    short, long_ = sorted((ta[-1], tb[-1]), key=len)
    return len(short) >= 5 and len(long_) - len(short) <= 2 and long_.startswith(short)


THEME_RUN_NEED = "theme_run_seconds and theme_run_cost_usd in the package trace"
NEEDS = {  # metrics that exist only when the input carries what they are computed from
    "theme_run_seconds": THEME_RUN_NEED, "theme_run_cost_usd": THEME_RUN_NEED, "kalt_seconds": THEME_RUN_NEED, "kalt_cost_usd": THEME_RUN_NEED,
    "recall_world": "an `index` map in every case", "recall_world_em": "an `index` map in every case",
    "recall_in_universe": "--universe",
}
_HOLDING = {"holding", "holdings", "reit"}  # dropped only by the looser second pass, see `resolve`


def loose(normalised: str) -> str:
    """A normalised name without trailing holding words ("asml holding" -> "asml", "equinix reit" -> "equinix")."""
    tokens = normalised.split()
    while len(tokens) > 1 and tokens[-1] in _HOLDING:
        tokens.pop()
    return " ".join(tokens)


def _targets(case: dict, company: str) -> list[str]:
    """Normalised names a package or workbook may carry for a case company: its workbook name (the case's `index` map) and its own."""
    entry = (case.get("index") or {}).get(company) or {}
    return [norm(n) for n in (entry.get("index_name"), company) if n]


def _refers_to(case: dict, company: str, name: str, strict: bool) -> bool:
    key = (lambda n: n) if strict else loose
    return any(same_company(key(t), key(name)) for t in _targets(case, company))


def resolve(case: dict, name: str) -> str | None:
    """The case company (core, edge or exclude) that a normalised name refers to. Exact names win over the looser match that
    ignores holding words, so Heineken NV and Heineken Holding NV stay two companies when the case lists both."""
    companies = [*case["core"], *case["edge"], *case["exclude"]]
    for strict in (True, False):
        found = next((c for c in companies if _refers_to(case, c, name, strict)), None)
        if found:
            return found
    return None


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


def _in_universe(case: dict, company: str, names: set[str]) -> bool:
    """A case company is among the normalised workbook `names`: exact first, then ignoring holding words."""
    return any(_refers_to(case, company, n, strict) for strict in (True, False) for n in names)


def _role_ok(case: dict, company: str | None, role: str) -> bool | None:
    """Core companies must be pure_play or significant, edge companies minor; None for companies the case does not grade."""
    if company in case["core"]:
        return role in ("pure_play", "significant")
    if company in case["edge"]:
        return role == "minor"
    return None


def _numeric_claims(package: dict) -> list[dict]:
    return [c for c in package.get("claims", []) if c.get("numbers")]


def _evidence_cov(package: dict) -> float | None:
    """Share of claim numbers whose claim has a `supported` verdict; None (n/a) when the package states no numbers."""
    verdicts = {v["claim_id"]: v["verdict"] for v in package.get("verdicts", [])}
    claims = _numeric_claims(package)
    total = sum(len(c["numbers"]) for c in claims)
    supported = sum(len(c["numbers"]) for c in claims if verdicts.get(c["claim_id"]) == "supported")
    return supported / total if total else None


def _spearman(case: dict, package: dict) -> float | None:
    """Expected top-10 order against the package's bands, over the top-10 companies the package rated; None below 3."""
    values = band_values(package.get("rating", {}).get("bands", {}))
    names = {m.get("company_id") or f"offledger:{m['name']}": resolve(case, norm(m["name"])) for m in package.get("universe", [])}  # a member's band key, as `UniverseMember.band_key`
    by_company = {names[key]: v for key, v in values.items() if names.get(key)}
    rated = [(i, by_company[c]) for i, c in enumerate(case["top10"]) if c in by_company]
    return spearman([-i for i, _ in rated], [b for _, b in rated]) if len(rated) >= 3 else None


def unreachable(case: dict, base_universe: set[str]) -> list[str]:
    """Core companies (names as written in the case) that are not in the base universe."""
    return [c for c in case["core"] if not _in_universe(case, c, base_universe)]


def _recall(companies: list[str], found: set[str | None]) -> float:
    return sum(c in found for c in companies) / len(companies) if companies else 0.0


def score(case: dict, package: dict, base_universe: set[str] | None = None) -> dict[str, float | None]:
    """`recall` is over the whole core list. A case with an `index` map ({company: {index: world|em|other, index_name}}) also
    gets `recall_world` and `recall_world_em`; with a `base_universe`, `recall_in_universe`, `reachable` and `core`."""
    members = package.get("universe", [])
    names = [resolve(case, norm(m["name"])) for m in members]  # by position: off-ledger members all have company_id None
    found = set(names)
    roles: dict[str, list[str]] = {}  # a company proposed more than once is graded once, right only if all its roles are
    for m, name in zip(members, names, strict=True):
        if name:
            roles.setdefault(name, []).append(m["role"])
    graded = [all(_role_ok(case, company, r) for r in rs) for company, rs in roles.items() if _role_ok(case, company, rs[0]) is not None]
    trace = package.get("trace", {})
    row: dict[str, float | None] = {
        "recall": _recall(case["core"], found),
        "excluded_hits": sum(c in found for c in case["exclude"]),
        "role_acc": sum(graded) / len(graded) if graded else 0.0,
        "evidence_cov": _evidence_cov(package),
        "numeric_claims": len(_numeric_claims(package)),
        "spearman": _spearman(case, package),
        "seconds": float(trace.get("seconds", 0)),
        "cost_usd": float(trace.get("cost_usd", 0)),
    }
    theme_run = {k: float(trace.get(k, package.get(k))) for k in ("theme_run_seconds", "theme_run_cost_usd")
                 if trace.get(k, package.get(k)) is not None}
    if len(theme_run) == 2:  # the package records what the theme run before the analyst run took and cost
        row |= theme_run
        row["kalt_seconds"] = row["seconds"] + row["theme_run_seconds"]
        row["kalt_cost_usd"] = row["cost_usd"] + row["theme_run_cost_usd"]
    if case.get("index"):
        in_index = {c: case["index"].get(c, {}).get("index") for c in case["core"]}
        row["recall_world"] = _recall([c for c, ix in in_index.items() if ix == "world"], found)
        row["recall_world_em"] = _recall([c for c, ix in in_index.items() if ix in ("world", "em")], found)
    if base_universe is not None:
        reachable = [c for c in case["core"] if _in_universe(case, c, base_universe)]
        row["recall_in_universe"] = _recall(reachable, found)
        row["reachable"], row["core"] = len(reachable), len(case["core"])
    return row


def _p90(values: list[float]) -> float:
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, math.ceil(0.9 * len(ordered)) - 1)]


def aggregate(rows: list[dict[str, float | None]]) -> dict[str, float | None]:
    """Over all cases: mean for quality, p90 for seconds and cost per run, sum for counts. A case whose spearman (fewer than
    3 top-10 companies rated) or evidence_cov (no numeric claims) is n/a is left out of that mean."""
    out: dict[str, float | None] = {k: mean(r[k] for r in rows) for k in ("recall", "role_acc")}
    for key in ("evidence_cov", "spearman"):  # a case with n/a is left out of the mean
        rated = [r[key] for r in rows if r[key] is not None]
        out[key] = mean(rated) if rated else None
    out["numeric_claims"] = sum(r["numeric_claims"] for r in rows)
    out["evidence_cov_na"] = sum(r["evidence_cov"] is None for r in rows)  # cases left out of the mean above
    out |= {k: _p90([r[k] for r in rows]) for k in ("seconds", "cost_usd")}
    if all("kalt_seconds" in r for r in rows):
        out |= {k: _p90([r[k] for r in rows]) for k in ("theme_run_seconds", "theme_run_cost_usd", "kalt_seconds", "kalt_cost_usd")}
    out["excluded_hits"] = sum(r["excluded_hits"] for r in rows)
    for key in ("recall_world", "recall_world_em", "recall_in_universe"):
        if all(key in r for r in rows):
            out[key] = mean(r[key] for r in rows)
    if all("reachable" in r for r in rows):
        out["reachable"], out["core"] = sum(r["reachable"] for r in rows), sum(r["core"] for r in rows)
    return out


def gate_failures(totals: dict[str, float | None], thresholds: dict[str, float], missing: list[str]) -> list[str]:
    for key in sorted(set(thresholds) - set(totals)):
        if key in NEEDS:
            raise ValueError(f"threshold {key!r} needs {NEEDS[key]}")
        raise ValueError(f"unknown threshold {key!r}: use one of {', '.join(sorted(set(totals) | set(NEEDS) - {'core', 'reachable'}))}")
    failures = [f"GATE FAIL {case}: no package" for case in missing]
    for key, limit in thresholds.items():
        value = totals[key]
        if value is None:
            failures.append(f"GATE FAIL {key} n/a")
        elif key in MAX_METRICS and round(value, 2) > limit:
            failures.append(f"GATE FAIL {key} {value:.2f} > {limit:.2f}")
        elif key not in MAX_METRICS and round(value, 2) < limit:
            failures.append(f"GATE FAIL {key} {value:.2f} < {limit:.2f}")
    na = int(totals.get("evidence_cov_na") or 0)
    if "evidence_cov" in thresholds and na and totals["evidence_cov"] is not None:  # the mean leaves those cases out
        failures.append(f"GATE FAIL evidence_cov n/a in {na} case(s)")
    return failures


def format_row(label: str, metrics: dict[str, float | None]) -> str:
    cells = []
    for key, value in metrics.items():
        if key == "core" or key.startswith("kalt_"):
            continue  # `core` is printed with `reachable`, `kalt_*` on the line below the row
        if key == "reachable":
            cells.append(f"reachable {int(value)}/{int(metrics['core'])}")
        elif value is None:
            cells.append(f"{key} n/a")
        else:
            cells.append(f"{key} {int(value) if key in ('excluded_hits', 'numeric_claims', 'evidence_cov_na') else format(value, '.2f')}")
    return f"{label:<15} " + "  ".join(cells)


def format_cold(metrics: dict[str, float | None]) -> str:
    """The cold path next to the gated warm one: theme run plus analyst run. Empty when the package has no theme run numbers."""
    if "kalt_seconds" not in metrics:
        return ""
    return f"  kalt = Themenlauf + Analystenlauf: seconds {metrics['kalt_seconds']:.2f}  cost_usd {metrics['kalt_cost_usd']:.2f}"
