"""What an extraction run hands out when it ends: the CSV and Excel exports, and the documents it read.

`outputs` on the start request picks what a run writes (`database` is the facts, see `batch_runner`; `excel` and `csv`
are the files in this module). The API serves the same files on request. Spec: argus-run-backend, slice 6.
"""

from __future__ import annotations

import csv
import io
import json
from typing import Literal

from arp.config import Settings
from arp.core.atomic_io import atomic_write_bytes, atomic_write_text
from arp.job_runtime.review_queue import effective_decisions
from arp.retrieval.index import EMBED_MODEL, indexed_content_keys
from arp.retrieval.sections import CHUNKER_VERSION
from arp.schemas.review import results_field_key
from arp.storage.run_store import RunStore

RunOutput = Literal["database", "excel", "csv"]

CSV_HEADER = [
    "company_id", "ticker", "name", "field_name", "value", "confidence", "grounded", "needs_review", "verifier_notes",
    "value_state", "unit", "canonical_value", "canonical_unit", "period_start", "period_end", "basis", "review_status",
]


def reviewed_value(record: dict, f: dict, decided: dict[str, dict], queued: dict[str, dict], decided_keys: set[str]) -> tuple[object, object, str]:
    """A field's value and canonical value as an export may carry them, and its review status. A value is held back
    while a person still has to decide on it: it was routed to review or hold, has a review item in the run's queue
    (a conflict with an accepted fact, say) or has a decision row. It leaves the app once a person approved it (as
    corrected, when it was corrected); a kept conflict exports the accepted value. Anything else is exported as it is."""
    key = results_field_key(record, f)
    if f.get("route") not in ("review", "hold") and key not in queued and key not in decided_keys:
        return f["value"], f.get("canonical_value"), ""
    decision = decided.get(key)
    kind = decision["decision"] if decision else "awaiting review"
    if kind == "approve":
        return f["value"], f.get("canonical_value"), kind
    if kind in ("correct", "edit"):
        corrected = decision.get("corrected_value") or decision.get("edited_value") or {}
        return corrected.get("value"), None, kind  # the canonical value belonged to the value that was replaced
    row = queued.get(key)
    if kind == "reject" and row and row.get("kind") == "conflict" and "accepted" in row:
        return row["accepted"].get("value"), None, kind
    return None, None, kind


def _fields(run_store: RunStore, run_id: str):
    """Every field of the run's results with its value as an export may show it: (record, field, value, canonical, status)."""
    decided = effective_decisions(run_store, run_id)
    queued = {r["item_key"]: r for r in run_store.read_review_queue(run_id) if r.get("item_key")}
    decided_keys = {d["item_key"] for d in run_store.read_decisions(run_id)}
    for record in run_store.read_results(run_id):
        for f in record.get("fields", []):
            yield (record, f, *reviewed_value(record, f, decided, queued, decided_keys))


def csv_rows(run_store: RunStore, run_id: str) -> list[list]:
    return [
        [record["company_id"], record.get("ticker"), record["name"], f["field_name"], value,
         f["confidence"], f["grounded"], record["needs_review"], f.get("verifier_notes"),
         f.get("value_state"), f.get("unit"), canonical, f.get("canonical_unit"),
         f.get("period_start"), f.get("period_end"), f.get("basis"), status]
        for record, f, value, canonical, status in _fields(run_store, run_id)
    ]


def extraction_csv(run_store: RunStore, run_id: str) -> str:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(CSV_HEADER)
    writer.writerows(csv_rows(run_store, run_id))
    return buf.getvalue()


def extraction_xlsx(run_store: RunStore, run_id: str) -> bytes:
    """Three sheets: `Values` (one row per company and field), `Citations` (one row per citation) and `Review` (the queue)."""
    from openpyxl import Workbook

    workbook = Workbook()
    values = workbook.active
    values.title = "Values"
    values.append(["company", "field", "period", "value", "unit", "confidence", "status", "review reason"])
    citations = workbook.create_sheet("Citations")
    citations.append(["company", "field", "doc_id", "page", "chunk_id", "quote"])
    for record, f, value, _canonical, status in _fields(run_store, run_id):
        period = f.get("period_end") or f.get("period_text")
        reasons = ", ".join(str(r) for r in f.get("review_reasons", []))
        values.append([record["name"], f["field_name"], period, value, f.get("unit"), f["confidence"],
                       status or f.get("route") or "", reasons])
        for c in f.get("citations", []):
            citations.append([record["name"], f["field_name"], c["doc_id"], c.get("page"), c.get("chunk_id"), c["quote"]])
    review = workbook.create_sheet("Review")
    review.append(["item_key", "company", "field", "period", "reasons"])
    for row in run_store.read_review_queue(run_id):
        review.append([row.get("item_key"), row.get("name"), row.get("field_id"), row.get("period_end"),
                       ", ".join(row.get("reason_codes", []))])
    buf = io.BytesIO()
    workbook.save(buf)
    return buf.getvalue()


def write_outputs(run_store: RunStore, run_id: str, outputs: list[str]) -> None:
    """`excel` and `csv` as files in the run folder; `database` is written per company while the run goes."""
    run_dir = run_store.run_dir(run_id)
    if "excel" in outputs:
        atomic_write_bytes(run_dir / "export.xlsx", extraction_xlsx(run_store, run_id))
    if "csv" in outputs:
        atomic_write_bytes(run_dir / "export.csv", extraction_csv(run_store, run_id).encode())  # bytes: keep the CSV line ends


def documents_read(run_store: RunStore, run_id: str, settings: Settings) -> list[dict]:
    """Every document the run's companies were read from, with the versions of its stored index."""
    read = {d["doc_id"]: d for record in run_store.read_results(run_id) for d in record.get("documents", [])}
    keys = indexed_content_keys(settings, list(read))
    out = []
    for doc_id, d in read.items():
        version = d.get("parser_version") or "none"  # how the index keys a document without one
        content_key = keys.get((doc_id, version))
        out.append({"doc_id": doc_id, "content_key": content_key or d.get("content_key"), "parser_version": version,
                    "chunker_version": CHUNKER_VERSION, "embed_model": EMBED_MODEL, "indexed": content_key is not None})
    return out


def write_documents(run_store: RunStore, run_id: str, settings: Settings) -> None:
    """`documents.json` in the run folder; `GET /api/runs/{id}` serves it as the manifest's `documents`."""
    # atomic: GET /api/runs/{id} may read it while it is written
    atomic_write_text(run_store.run_dir(run_id) / "documents.json", json.dumps(documents_read(run_store, run_id, settings)))


def read_documents(run_store: RunStore, run_id: str) -> list[dict]:
    path = run_store.run_dir(run_id) / "documents.json"
    return json.loads(path.read_text()) if path.exists() else []
