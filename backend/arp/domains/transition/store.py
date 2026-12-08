"""Transactions and errors shared by the Transition Intel workbench modules."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime

from sqlalchemy.orm import Session

from arp.config import get_settings
from arp.db.engine import get_engine
from arp.db.session import require_dsn


class WorkbenchError(Exception):
    """An error the API returns as `status_code` with `str(self)` as the detail."""

    status_code = 400


class Forbidden(WorkbenchError):
    status_code = 403


class NotFound(WorkbenchError):
    status_code = 404


class Conflict(WorkbenchError):
    status_code = 409


class Invalid(WorkbenchError):
    status_code = 422


class Unsupported(WorkbenchError):
    status_code = 415


@contextmanager
def tx() -> Iterator[Session]:
    with Session(get_engine(require_dsn(get_settings()))) as session, session.begin():
        yield session


def now() -> str:
    return datetime.now(UTC).isoformat()


def csv_text(value: object) -> str:
    """A free-text CSV cell, defused against spreadsheet formula injection (OWASP): a leading `=`, `+`, `-`, `@`,
    tab or CR gets a `'`."""
    text = "" if value is None else str(value)
    return "'" + text if text[:1] in ("=", "+", "-", "@", "\t", "\r") else text
