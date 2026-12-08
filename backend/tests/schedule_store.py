"""In-memory stand-in for the `schedules` JsonDocumentRepo, with its versions."""

from __future__ import annotations

from typing import Any


class FakeScheduleStore:
    def __init__(self) -> None:
        self.rows: dict[str, tuple[dict[str, Any], int]] = {}
        self.reads = 0

    def get_with_version(self, doc_key: str) -> tuple[dict[str, Any], int] | None:
        self.reads += 1
        found = self.rows.get(doc_key)
        return (dict(found[0]), found[1]) if found else None

    def put(self, doc_key: str, payload: dict[str, Any]) -> int:
        version = self.rows[doc_key][1] + 1 if doc_key in self.rows else 1
        self.rows[doc_key] = (dict(payload), version)
        return version
