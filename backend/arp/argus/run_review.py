"""The run review: after an Argus run, every value sorted into clean (only needs a yes), to look at, and not reported.

A value is one results row: company, field, period. Clean means the value exists, its confidence reaches the run's
review threshold, it is grounded with no other review reason (the second model did not disagree), and it waits as an open review item that bulk accept takes
(pending, not high-risk, no failing check). The review is saved in the run's folder; the model only words the summary."""

from __future__ import annotations

import asyncio
import logging
import threading
from datetime import UTC, datetime, timedelta
from typing import Literal

from pydantic import BaseModel

from arp.argus.assist_text import assist_message
from arp.argus.flows import FlowStore
from arp.config import Settings
from arp.core.atomic_io import atomic_write_text, read_text_utf8
from arp.core.auth import Principal
from arp.db.session import require_dsn
from arp.extraction.steps import StepSettings
from arp.review.context import build_context
from arp.review.items import list_open_items
from arp.schemas.common import JobStatus, now_iso
from arp.schemas.review import results_field_key
from arp.storage.run_store import RunStore

logger = logging.getLogger(__name__)
REVIEW_FILE = "argus_review.json"
STALE_AFTER = timedelta(minutes=15)  # a review still "running" after this lost its thread (a restart)
_SYSTEM = Principal(user_id="system", name="system", role="analyst")
# Route reasons (arp/extraction/routing.py) that still leave a value as "only needs a yes".
_YES_ROUTE_REASONS = {"below_auto_accept_min", "first_audit_pending", "unreleased_version"}
_REASON_LABELS = {"conflict": "Conflict", "quarantined_document": "Document check"}


class LookAtItem(BaseModel):
    company: str
    field: str
    value: str | float | bool | None
    why: str
    item_key: str


class CleanItem(BaseModel):
    item_key: str
    context_etag: str


class RunReview(BaseModel):
    run_id: str
    status: Literal["none", "running", "done", "failed"] = "none"
    values: int = 0
    clean: int = 0
    look_at: int = 0
    not_reported: int = 0
    settled: int = 0  # has a value but no open review item: auto-accepted or already decided
    summary: str = ""
    template: str = ""
    look_at_items: list[LookAtItem] = []
    clean_items: list[CleanItem] = []
    started_at: str | None = None
    error: str | None = None


def reason_label(kind: str) -> str:
    """The reason an open item waits, as the Needs-you list words it."""
    return _REASON_LABELS.get(kind, "Awaiting review")


def read_review(run_store: RunStore, run_id: str) -> RunReview:
    path = run_store.run_dir(run_id) / REVIEW_FILE
    if not path.is_file():
        return RunReview(run_id=run_id)
    review = RunReview.model_validate_json(read_text_utf8(path))
    if review.status == "running" and datetime.now(UTC) - datetime.fromisoformat(review.started_at or now_iso()) > STALE_AFTER:
        return review.model_copy(update={"status": "failed", "error": "The review was interrupted."})
    return review


def _save(run_store: RunStore, review: RunReview) -> None:
    atomic_write_text(run_store.run_dir(review.run_id) / REVIEW_FILE, review.model_dump_json(indent=2))


def _threshold(run_store: RunStore, run_id: str, params: dict, settings: Settings) -> float:
    """The confidence below which the run sent a value to review: its profile's `send_below_score`."""
    if (own := (params.get("settings") or {}).get("confidence_review_threshold")) is not None:
        return float(own)
    path = run_store.run_dir(run_id) / "step_settings.json"
    if path.is_file() and (saved := StepSettings.model_validate_json(read_text_utf8(path)).confidence_review_threshold) is not None:
        return saved
    return settings.confidence_review_threshold


def _only_needs_a_yes(f: dict) -> bool:
    """The routing kept this value for a person for no reason beyond the score: grounded, the second model did not
    disagree, no other review reason, and a route reason only of the score band or a first audit still pending."""
    return (f.get("grounded") is not False and not f.get("review_reasons")
            and set(f.get("route_reasons") or ()) <= _YES_ROUTE_REASONS)


def template_text(values: int, clean: int, look_at: int, not_reported: int, settled: int) -> str:
    text = f"{clean} of {values} values are clean, {look_at} need a look and {not_reported} were not reported."
    return f"{text} {settled} are already settled." if settled else text


def sort_values(run_store: RunStore, run_id: str, settings: Settings) -> RunReview:
    """The counts and lists of the review, from the run's results and its open review items."""
    manifest = run_store.load_manifest(run_id)
    threshold = _threshold(run_store, run_id, manifest.params if manifest else {}, settings)
    open_items = {i.item_key: i for i in list_open_items(run_store, _SYSTEM, run_id=run_id)}
    clean: list[CleanItem] = []
    look_at: list[tuple[float, LookAtItem]] = []
    values = not_reported = settled = 0
    for record in run_store.read_results(run_id):
        for f in record.get("fields", []):
            values += 1
            if f.get("value") is None:
                not_reported += 1
                continue
            item = open_items.get(results_field_key(record, f))
            if item is None:
                settled += 1
                continue
            confidence = f.get("confidence") or 0.0
            etag = None
            if (item.kind.value == "value" and item.state == "pending" and not item.escalated and not item.high_risk
                    and confidence >= threshold and _only_needs_a_yes(f)):
                bundle = build_context(run_store, run_id, item.item_key, _SYSTEM, settings=settings, content_store=None)
                etag = bundle["etag"] if bundle and not bundle["failed_checks"] else None  # bulk accept refuses a failing check
            if etag:
                clean.append(CleanItem(item_key=item.item_key, context_etag=etag))
            else:
                look_at.append((confidence, LookAtItem(
                    company=record.get("name") or record.get("company_id") or "", field=f.get("field_name") or f["field_id"],
                    value=f.get("value"), why=reason_label(item.kind.value), item_key=item.item_key)))
    look_at.sort(key=lambda pair: pair[0])
    return RunReview(
        run_id=run_id, status="done", values=values, clean=len(clean), look_at=len(look_at), not_reported=not_reported,
        settled=settled, template=template_text(values, len(clean), len(look_at), not_reported, settled),
        look_at_items=[i for _, i in look_at], clean_items=clean)


async def compute_review(run_store: RunStore, run_id: str, settings: Settings, started_at: str) -> RunReview:
    review = await asyncio.to_thread(sort_values, run_store, run_id, settings)
    facts = {"values": review.values, "clean": review.clean, "look_at": review.look_at, "not_reported": review.not_reported,
             "settled": review.settled, "first_to_look_at": [f"{i.company}: {i.field}" for i in review.look_at_items[:3]]}
    summary = await assist_message(settings, facts, review.template)
    return review.model_copy(update={"summary": summary, "started_at": started_at})


def _work(run_store: RunStore, run_id: str, settings: Settings, started_at: str) -> None:
    try:
        review = asyncio.run(compute_review(run_store, run_id, settings, started_at))
    except Exception as exc:  # noqa: BLE001 - the page shows it; nobody awaits this thread
        logger.exception("run review of %s failed", run_id)
        review = RunReview(run_id=run_id, status="failed", started_at=started_at, error=f"{type(exc).__name__}: {exc}")
    _save(run_store, review)


def start_review(run_store: RunStore, run_id: str, settings: Settings) -> None:
    """Marks the review running and computes it in a background thread; a review already running is left alone."""
    with run_store.lock(run_id):
        if read_review(run_store, run_id).status == "running":
            return
        started_at = now_iso()
        _save(run_store, RunReview(run_id=run_id, status="running", started_at=started_at))
    threading.Thread(target=_work, args=(run_store, run_id, settings, started_at), daemon=True, name=f"review-{run_id}").start()


def _from_flow(settings: Settings, run_id: str) -> bool:
    return any(f.run_id == run_id for f in FlowStore(require_dsn(settings), settings.runs_dir / "_flows").list())


def review_after_run(run_store: RunStore, run_id: str, settings: Settings) -> None:
    """Called when a run ends: an Argus run whose profile has `run_review` on gets its review without a request.
    Profile settings stored on the run (`params.run_review`); a run without them reads as on."""
    try:
        manifest = run_store.load_manifest(run_id)
        if manifest is None or manifest.run_type != "extraction" or manifest.status not in (JobStatus.COMPLETED, JobStatus.PARTIALLY_COMPLETED):
            return
        if manifest.params.get("run_review", True) and _from_flow(settings, run_id):
            start_review(run_store, run_id, settings)
    except Exception:  # noqa: BLE001 - the run itself is done; a missing review must not fail it
        logger.exception("could not start the run review of %s", run_id)

