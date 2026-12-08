"""Layer A: the FIR VOICE ledger, read straight from slice 1's views (spec D2, D3)."""

from __future__ import annotations

import csv
import io
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Literal

from sqlalchemy import text

from arp.db.session import transaction
from arp.domains.stewardiq.reporting.render import render_pdf

Audience = Literal["external", "internal_audit"]
VIEWS: dict[str, str] = {"external": "v_voice_layer_a_external", "internal_audit": "v_voice_layer_a_internal_audit"}
HELD_GATES = frozenset({"HELD - PENDING VALIDATION", "HELD - ROLE CAP EXCEEDED", "REVISION REQUESTED"})


def _cell(value: object) -> object:
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, (list, tuple)):
        return [str(v) for v in value]
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    return str(value)


def is_held(row: dict[str, Any]) -> bool:
    return row.get("reporting_gate_status") in HELD_GATES


def ledger(dsn: str, audience: Audience = "external") -> dict[str, Any]:
    view = VIEWS[audience]
    with transaction(dsn) as s:
        result = s.execute(text(f"SELECT * FROM {view} ORDER BY case_id, objective_id"))  # view name from VIEWS only
        columns = list(result.keys())
        rows = [{c: _cell(v) for c, v in zip(columns, r, strict=True)} for r in result.fetchall()]
        dialogues = int(s.execute(text("SELECT count(*) FROM stw_engagements WHERE NOT voice_eligible")).scalar() or 0)
    return {
        "audience": audience,
        "view": view,
        "columns": columns,
        "column_count": len(columns),
        "row_count": len(rows),
        "masked_l3_count": sum(1 for r in rows if is_held(r)),
        "excluded_dialogues_count": dialogues,
        "rows": rows,
    }


def to_csv(data: dict[str, Any]) -> str:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(data["columns"])
    for r in data["rows"]:
        writer.writerow(
            ";".join(v) if isinstance(v, list) else ("" if v is None else v) for v in (r[c] for c in data["columns"])
        )
    return buf.getvalue()


def to_pdf(data: dict[str, Any]) -> bytes:
    lines = [
        f"FIR VOICE Layer A ledger ({data['audience']})",
        f"Rows: {data['row_count']} | Columns: {data['column_count']} | Held: {data['masked_l3_count']}",
    ]
    for r in data["rows"]:
        level = r.get("reportable_influence_level")
        shown = "MASKED" if is_held(r) else ("n/a" if level is None else level)
        lines.append(
            f"{r.get('issuer_name')} | {r.get('objective_id')} | level {shown} | "
            f"{r.get('derived_voice_category')} | {r.get('reporting_gate_status')}"
        )
    return render_pdf(lines)
