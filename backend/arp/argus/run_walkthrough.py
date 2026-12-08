"""The run-wide walkthrough: what a whole extraction run cost in time, tokens and money, and where each value spent it.

Read from what the run stored: the manifest, the results rows, each company's trace (seconds per graph node, per
value) and the step tally (seconds per node, per company). Nothing is recomputed."""

from __future__ import annotations

from datetime import datetime

from arp.argus.progress import STAGES
from arp.job_runtime.step_tally import step_counts
from arp.job_runtime.trace import read_trace

_STEP_NAMES = {name: nodes for name, nodes in STAGES}


def _seconds(started: str, ended: str) -> float:
    return max(0.0, (datetime.fromisoformat(ended) - datetime.fromisoformat(started)).total_seconds())


def run_walkthrough(run_store, run_id: str) -> dict | None:
    """None when the run does not exist."""
    m = run_store.load_manifest(run_id)
    if m is None:
        return None
    cells, disagreed, reads = [], 0, {}
    for rec in run_store.read_results(run_id):
        company_id = rec.get("company_id")
        trace = (read_trace(run_store, run_id, company_id) or {}).get("fields", {}) if company_id else {}
        tally = step_counts(run_store, run_id, company_id)[0].get("seconds") or {}
        reads[company_id] = round(sum(tally.get(n, 0) for n in _STEP_NAMES["read"]), 2) if tally else None
        for f in rec.get("fields") or []:
            if "verifier_disagrees" in [str(r) for r in f.get("review_reasons") or []]:
                disagreed += 1
            seconds = (trace.get(f.get("field_id")) or {}).get("seconds") or {}
            cells.append({
                "field": f.get("field_name") or f.get("field_id"), "field_id": f.get("field_id"), "company_id": company_id,
                "company": rec.get("name"), "period_end": f.get("period_end"), "seconds": round(sum(seconds.values()), 2),
                "steps": {name: round(sum(seconds.get(n, 0) for n in nodes), 2) for name, nodes in STAGES if name != "read"},
            })
    return {
        "run_id": run_id, "values": len(cells), "seconds": round(_seconds(m.created_at, m.updated_at)),
        "tokens": m.input_tokens + m.output_tokens, "cost_usd": m.estimated_cost_usd, "disagreed": disagreed,
        "cells": cells, "reads": reads,
    }
