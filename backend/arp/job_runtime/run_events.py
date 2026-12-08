"""A run's live log: one JSON line per event in `live_log.jsonl` of the run folder, shown on Argus step 4.

A log line must never fail a run, so a write that cannot be made is dropped."""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime

from arp.storage.run_store import RunStore

logger = logging.getLogger(__name__)
_FILE = "live_log.jsonl"


def log_event(run_store: RunStore, run_id: str, company: str, text: str) -> None:
    line = json.dumps({"at": datetime.now(UTC).isoformat(), "company": company, "text": text})
    try:
        with (run_store.run_dir(run_id) / _FILE).open("a", encoding="utf-8") as f:
            f.write(line + "\n")
    except OSError as exc:
        logger.warning("run %s: log line dropped: %s", run_id, exc)


def outcome_text(row: dict) -> str:
    """`done · n of m values` for an extraction row (n with a value, m all its fields), else `done`."""
    fields = row.get("fields")
    if not isinstance(fields, list):
        return "done"
    found = sum(1 for f in fields if isinstance(f, dict) and f.get("value") is not None)
    return f"done · {found} of {len(fields)} values"


def read_events(run_store: RunStore, run_id: str, after: int = 0) -> tuple[list[dict], int]:
    """The events after the first `after` lines, in file order, and the count of lines now (the next `after`)."""
    path = run_store.run_dir(run_id) / _FILE
    if not path.exists():
        return [], 0
    events: list[dict] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            events.append(json.loads(line))
        except json.JSONDecodeError:
            events.append({"at": "", "company": "", "text": ""})  # keeps the numbering of the lines
    return events[max(after, 0):], len(events)
