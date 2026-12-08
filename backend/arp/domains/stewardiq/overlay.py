"""Client Overlay (spec stewardiq-client-overlay-design): client mandates from portfolio tags, one mandate's view
of the house engagement record, and client exceptions in `stw_client_exceptions` (SQL only, no ORM class).

No HTTP here: routers map the errors below to 404, 409 and 422.
"""

from __future__ import annotations

import json
import re
from datetime import UTC, datetime

from sqlalchemy import text

from arp.db.session import transaction
from arp.schemas.common import new_id
from arp.stewardship.monitoring import OPEN
from arp.stewardship.worklist import fund_holdings

HOUSE = "house"
HOUSE_LABEL = "House"
EXCEPTION_TYPES = ("exclusion_list", "programme_override", "threshold_override", "reporting_overlay")
LIVE = ("open", "acknowledged", "pending", "active")
_CID = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")
_COLUMNS = (
    "exception_id, client_id, legacy_company_id, exception_type, theme, note, status, decision, "
    "extension_metadata->>'created_by' AS created_by, decided_by, decided_at, created_at"
)


class UnknownMandate(LookupError):
    pass


class UnknownException(LookupError):
    pass


class AlreadyDecided(Exception):
    pass


def _client_ids(tags: list[str]) -> list[str]:
    out = []
    for tag in tags:
        if tag.startswith("client:") and (cid := tag[7:].strip().lower()) != HOUSE and _CID.match(cid):
            out.append(cid)
    return out


def _mandate_portfolios(store) -> dict[str, dict]:
    """mandate id -> {"label", "kind", "portfolio_ids"}: the house first, then client mandates by id."""
    portfolios = sorted(store.list_portfolios(), key=lambda p: p.portfolio_id)
    out = {HOUSE: {"label": HOUSE_LABEL, "kind": "house", "portfolio_ids": [p.portfolio_id for p in portfolios]}}
    clients: dict[str, dict] = {}
    for p in portfolios:
        for cid in _client_ids(p.tags):
            m = clients.setdefault(cid, {"label": None, "kind": "client", "portfolio_ids": []})
            if p.portfolio_id not in m["portfolio_ids"]:
                m["portfolio_ids"].append(p.portfolio_id)
            if m["label"] is None:
                m["label"] = next((t[12:].strip() for t in p.tags if t.startswith("client_name:") and t[12:].strip()), None)
    for cid in sorted(clients):
        out[cid] = clients[cid] | {"label": clients[cid]["label"] or cid}
    return out


def _holdings(store, funds: dict[str, dict], portfolio_ids: list[str]) -> tuple[list[dict], float]:
    exposure: dict[str, float] = {}
    for pid in portfolio_ids:
        for cid, (mv, _equity) in funds.get(pid, {}).get("companies", {}).items():
            exposure[cid] = exposure.get(cid, 0.0) + mv
    held = {cid: v for cid, v in exposure.items() if v > 0}
    total = sum(held.values())
    rows = []
    for cid, v in sorted(held.items(), key=lambda kv: (-kv[1], kv[0])):
        company = store.get_company(cid)
        rows.append(
            {
                "company_id": cid,
                "name": company.name if company is not None and company.name else cid,
                "exposure_eur": round(v, 2),
                "weight_pct": round(v / total * 100, 2) if total else 0.0,
            }
        )
    return rows, round(total, 2)


def list_mandates(store) -> list[dict]:
    funds = fund_holdings(store)
    out = []
    for mid, m in _mandate_portfolios(store).items():
        rows, aum = _holdings(store, funds, m["portfolio_ids"])
        out.append({"mandate_id": mid, **m, "aum_eur": aum, "company_count": len(rows)})
    return out


def _mandate(store, mandate_id: str) -> dict:
    if (m := _mandate_portfolios(store).get(mandate_id)) is None:
        raise UnknownMandate(mandate_id)
    return m


def _iso(value: datetime | None) -> str | None:
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z") if value is not None else None


def _exception(row) -> dict:
    r = dict(row._mapping)
    return {
        "exception_id": r["exception_id"],
        "client_id": r["client_id"],
        "company_id": r["legacy_company_id"],
        "exception_type": r["exception_type"],
        "theme": r["theme"],
        "note": r["note"],
        "status": r["status"],
        "decision": r["decision"],
        "created_by": r["created_by"],
        "decided_by": r["decided_by"],
        "decided_at": _iso(r["decided_at"]),
        "created_at": _iso(r["created_at"]),
    }


def _list_exceptions(dsn: str, client_id: str) -> list[dict]:
    with transaction(dsn) as s:
        rows = s.execute(
            text(
                f"SELECT {_COLUMNS} FROM stw_client_exceptions WHERE client_id = :c ORDER BY created_at DESC, exception_id DESC"
            ),
            {"c": client_id},
        ).all()
    return [_exception(r) for r in rows]


def list_exceptions(store, dsn: str, mandate_id: str) -> list[dict]:
    if mandate_id == HOUSE:
        raise UnknownMandate(mandate_id)
    _mandate(store, mandate_id)
    return _list_exceptions(dsn, mandate_id)


def overlay(store, dsn: str, records, mandate_id: str) -> dict:
    """The mandate's holdings with house engagement coverage and its exceptions. `records`: every engagement record."""
    m = _mandate(store, mandate_id)
    rows, aum = _holdings(store, fund_holdings(store), m["portfolio_ids"])
    open_issues = {r.company_id: sum(1 for i in r.issues if i.status in OPEN) for r in records}
    exceptions = [] if mandate_id == HOUSE else _list_exceptions(dsn, mandate_id)
    live: dict[str, int] = {}
    for e in exceptions:
        if e["status"] in LIVE and e["company_id"]:
            live[e["company_id"]] = live.get(e["company_id"], 0) + 1
    for row in rows:
        n = open_issues.get(row["company_id"], 0)
        row |= {"engaged": n > 0, "open_issues": n, "live_exceptions": live.get(row["company_id"], 0)}
    following = sum(1 for row in rows if row["live_exceptions"] == 0)
    return {
        "mandate_id": mandate_id,
        **m,
        "aum_eur": aum,
        "company_count": len(rows),
        "engaged_count": sum(1 for row in rows if row["engaged"]),
        "live_exception_count": sum(1 for e in exceptions if e["status"] in LIVE),
        "house_view_pct": round(following / len(rows) * 100, 1) if rows else 100.0,
        "holdings": rows,
        "exceptions": exceptions,
    }


def create_exception(
    store, dsn: str, mandate_id: str, *, company_id: str, exception_type: str, note: str, theme: str | None, created_by: str
) -> dict:
    if mandate_id == HOUSE:
        raise UnknownMandate(mandate_id)
    m = _mandate(store, mandate_id)
    if not (note := note.strip()):
        raise ValueError("Note must not be blank")
    rows, _ = _holdings(store, fund_holdings(store), m["portfolio_ids"])
    if company_id not in {r["company_id"] for r in rows}:
        raise ValueError(f"Company {company_id} is not held by mandate {mandate_id}")
    exception_id = new_id("cexc")
    with transaction(dsn) as s:
        s.execute(
            text(
                "INSERT INTO stw_client_exceptions (exception_id, source, client_id, client_name, legacy_company_id, "
                "exception_type, theme, note, status, decision, extension_metadata) VALUES (:id, 'app', :c, :name, "
                ":company, :type, :theme, :note, 'open', 'pending', CAST(:meta AS jsonb))"
            ),
            {
                "id": exception_id,
                "c": mandate_id,
                "name": m["label"],
                "company": company_id,
                "type": exception_type,
                "theme": theme,
                "note": note,
                "meta": json.dumps({"created_by": created_by}),
            },
        )
        row = s.execute(
            text(f"SELECT {_COLUMNS} FROM stw_client_exceptions WHERE exception_id = :id"), {"id": exception_id}
        ).one()
    return _exception(row)


def get_exception(store, dsn: str, mandate_id: str, exception_id: str) -> dict:
    """The mandate's exception, else UnknownMandate / UnknownException."""
    if mandate_id == HOUSE:
        raise UnknownMandate(mandate_id)
    _mandate(store, mandate_id)
    with transaction(dsn) as s:
        row = s.execute(
            text(f"SELECT {_COLUMNS} FROM stw_client_exceptions WHERE exception_id = :id AND client_id = :c"),
            {"id": exception_id, "c": mandate_id},
        ).one_or_none()
    if row is None:
        raise UnknownException(exception_id)
    return _exception(row)


def decide_exception(dsn: str, exception_id: str, decision: str, decided_by: str) -> dict:
    """Adopt or decline a pending exception; AlreadyDecided when it is not pending any more (a race included)."""
    status = "active" if decision == "adopt" else "dismissed"
    with transaction(dsn) as s:
        row = s.execute(
            text(
                "UPDATE stw_client_exceptions SET decision = :d, status = :st, decided_by = :by, decided_at = now() "
                f"WHERE exception_id = :id AND decision = 'pending' RETURNING {_COLUMNS}"
            ),
            {"d": decision, "st": status, "by": decided_by, "id": exception_id},
        ).one_or_none()
    if row is None:
        raise AlreadyDecided(f"Exception {exception_id} is already decided")
    return _exception(row)
