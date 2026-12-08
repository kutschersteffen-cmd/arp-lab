"""Layer B report runs in `stw_report_runs`: draft, four-eyes ratify, export (spec D9 to D11)."""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import text

from arp.db.session import transaction
from arp.domains.stewardiq.rbac import check_approval, normalize_actor_id
from arp.domains.stewardiq.reporting.layer_a import is_held, ledger
from arp.domains.stewardiq.reporting.layer_b import DEFAULT_TOGGLES, e8
from arp.domains.stewardiq.reporting.render import render_markdown_pdf, render_markdown_pptx

ACTION = "ratifying a Layer B report"
_COLS = (
    "report_run_id, framework, status, generated_by, created_at, ratified_by, ratified_at, e8_style_status, "
    "e8_style_flags, anonymised, content_sha256, extension_metadata->>'markdown' AS markdown"
)
MEDIA = {
    "md": "text/markdown; charset=utf-8",
    "pdf": "application/pdf",
    "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
}


class RunNotFound(LookupError):
    pass


class RunConflict(Exception):
    pass


class StyleGateBlocked(ValueError):
    pass


def _run(row: Any, full: bool) -> dict[str, Any]:
    flags = row.e8_style_flags or []
    out = {
        "report_run_id": row.report_run_id,
        "framework": row.framework,
        "status": row.status,
        "generated_by": row.generated_by,
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "ratified_by": row.ratified_by,
        "ratified_at": row.ratified_at.isoformat() if row.ratified_at else None,
        "e8_style_status": row.e8_style_status,
        "flag_count": len(flags),
        "anonymised": row.anonymised,
        "content_sha256": row.content_sha256,
    }
    if full:
        out |= {"markdown": row.markdown or "", "e8_flags": flags}
    return out


def _get(s, run_id: str):
    row = s.execute(
        text(f"SELECT {_COLS} FROM stw_report_runs WHERE report_run_id = :id AND report_layer = 'layer_b_narrative'"),
        {"id": run_id},
    ).first()
    if row is None:
        raise RunNotFound(f"Unknown report run {run_id}")
    return row


def list_runs(dsn: str) -> list[dict[str, Any]]:
    with transaction(dsn) as s:
        rows = s.execute(
            text(f"SELECT {_COLS} FROM stw_report_runs WHERE report_layer = 'layer_b_narrative' "
                 "ORDER BY created_at DESC, report_run_id DESC LIMIT 50")
        ).all()
    return [_run(r, full=False) for r in rows]


def get_run(dsn: str, run_id: str) -> dict[str, Any]:
    with transaction(dsn) as s:
        return _run(_get(s, run_id), full=True)


def save_draft(
    dsn: str, *, framework: str, toggles: dict[str, bool], markdown: str, author: str, blocklist: dict
) -> dict[str, Any]:
    generated_by = normalize_actor_id(author)
    merged = {**DEFAULT_TOGGLES, **toggles}
    rows = ledger(dsn, "external")["rows"]
    status, flags = e8(markdown, blocklist)
    params = {
        "framework": framework,
        "toggles": json.dumps(merged),
        "anonymised": merged["anonymise"],
        "row_count": len(rows),
        "masked": sum(1 for r in rows if is_held(r)),
        "e8": status,
        "flags": json.dumps(flags),
        "sha": hashlib.sha256(markdown.encode("utf-8")).hexdigest(),
        "by": generated_by,
        "meta": json.dumps({"markdown": markdown}),
    }
    with transaction(dsn) as s:
        run_id = s.execute(
            text(
                "INSERT INTO stw_report_runs (status, report_layer, framework, audience, anonymised, toggles_json, "
                "row_count, masked_l3_count, e8_style_status, e8_style_flags, export_format, content_sha256, "
                "generated_by, extension_metadata) VALUES ('draft', 'layer_b_narrative', :framework, 'external', "
                ":anonymised, CAST(:toggles AS jsonb), :row_count, :masked, :e8, CAST(:flags AS jsonb), 'md', :sha, "
                ":by, CAST(:meta AS jsonb)) RETURNING report_run_id"
            ),
            params,
        ).scalar_one()
        return _run(_get(s, run_id), full=True)


def ratify(dsn: str, run_id: str, *, approver_id: str, approver_role: str, blocklist: dict) -> dict[str, Any]:
    """404, 409, four-eyes (ApprovalRefused), then the E8 gate on today's blocklist (spec D10)."""
    with transaction(dsn) as s:
        row = _get(s, run_id)
        if row.status == "ratified":
            raise RunConflict(f"Report run {run_id} is already ratified")
        approver = check_approval(
            authors=[row.generated_by], approver_id=approver_id, approver_role=approver_role, action=ACTION
        )
        status, flags = e8(row.markdown or "", blocklist)
        if status == "flagged":
            raise StyleGateBlocked(
                f"E8 style gate: {len(flags)} flagged phrase(s); edit the text and save a new draft before ratifying"
            )
        done = s.execute(
            text(
                "UPDATE stw_report_runs SET status = 'ratified', ratified_by = :a, approved_by = :a, ratified_at = :t, "
                "e8_style_status = 'clean', e8_style_flags = '[]'::jsonb WHERE report_run_id = :id AND status = 'draft'"
            ),
            {"a": approver, "t": datetime.now(UTC), "id": run_id},
        )
        if done.rowcount == 0:  # a concurrent ratify won the race
            raise RunConflict(f"Report run {run_id} is already ratified")
        return _run(_get(s, run_id), full=False)


def export(dsn: str, run_id: str, fmt: str) -> tuple[bytes, str, str]:
    """(body, media type, filename) of a ratified run."""
    run = get_run(dsn, run_id)
    if run["status"] != "ratified":
        raise RunConflict("Only a ratified report can be exported")
    md = run["markdown"]
    body = md.encode("utf-8") if fmt == "md" else render_markdown_pdf(md) if fmt == "pdf" else render_markdown_pptx(md)
    return body, MEDIA[fmt], f"voice_layer_b_{run['framework']}_{run_id}.{fmt}"
