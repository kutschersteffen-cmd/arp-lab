"""Drafting golden set (spec transition-intel-workbench slice 2, AC-45): the real drafting agents on fixed approved
source texts. Precision = kept fields that equal the expected value / kept fields that have an expected value."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

from arp.domains.transition.research import draft, normalise_target


def load_cases(path: Path) -> list[dict]:
    """Every `*.jsonl` file of `path` (or `path` itself), one `{"id", "kind", "target", "source_text", "expected"}`
    object per line."""
    files = sorted(path.glob("*.jsonl")) if path.is_dir() else [path]
    return [json.loads(line) for f in files for line in f.read_text(encoding="utf-8").splitlines() if line.strip()]


def matches(got, want) -> bool:
    if isinstance(want, bool) or isinstance(got, bool):
        return got == want
    if isinstance(want, (int, float)) and isinstance(got, (int, float)):
        return abs(got - want) <= max(0.5, abs(want) * 0.01)
    if isinstance(want, str) and isinstance(got, str):
        return got.strip().lower() == want.strip().lower()
    return got == want


async def run_case(case: dict, *, llm, fuzzy_threshold: float) -> dict:
    """`{"id", "correct", "kept", "expected", "misses"}` for one case; a model error counts as nothing kept."""
    target = normalise_target(case["kind"], case["target"])
    try:
        got = await draft(case["kind"], target, [("S1", case["source_text"])], llm=llm, fuzzy_threshold=fuzzy_threshold)
    except Exception as exc:  # one failing call must not hide the other cases' results
        return {"id": case["id"], "correct": 0, "kept": 0, "expected": len(case["expected"]), "misses": [str(exc)]}
    kept = {k: v for k, v in got["value"].items() if k in case["expected"]}
    misses = [f"{k}: got {kept[k]!r}, want {w!r}" for k, w in case["expected"].items()
              if k in kept and not matches(kept[k], w)]
    misses += [f"{k}: not kept" for k in case["expected"] if k not in kept]
    correct = sum(matches(kept[k], case["expected"][k]) for k in kept)
    return {"id": case["id"], "correct": correct, "kept": len(kept), "expected": len(case["expected"]), "misses": misses}


async def score(cases: list[dict], *, llm, fuzzy_threshold: float) -> tuple[float, float, list[dict]]:
    """(precision, coverage, per-case results); precision is 0.0 when no expected field was kept."""
    results = list(await asyncio.gather(*(run_case(c, llm=llm, fuzzy_threshold=fuzzy_threshold) for c in cases)))
    kept = sum(r["kept"] for r in results)
    expected = sum(r["expected"] for r in results)
    precision = sum(r["correct"] for r in results) / kept if kept else 0.0
    return precision, (kept / expected if expected else 0.0), results
