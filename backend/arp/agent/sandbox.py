"""The backend's side of the sandbox lane (spec agent-panel-code-mode, Phase 4; agent-semantic-layer-ontology D16):
per-execution tool tokens, the sandbox lane's semantic read primitives as the tool route calls them, and the client
for the `sandbox/` service.

A token is a random string sent to the sandbox's host worker only, never into the isolate. Its SHA-256, capability
list, expiry and calls live in Postgres (`sandbox_executions`, `sandbox_execution_calls`), so any API process can
serve the sandbox's calls; `reserve_call` raises the call count in one `UPDATE`, so parallel calls cannot overrun it.
"""
from __future__ import annotations

import hashlib
import json
import secrets
import uuid
from dataclasses import dataclass, field
from typing import Any

import httpx
from pydantic import BaseModel
from sqlalchemy import text

from arp.config import Settings, get_settings
from arp.core.auth import Principal
from arp.db.engine import get_engine
from arp.db.session import require_dsn
from arp.platform.agent.catalog import Capability, catalog
from arp.platform.semantic import openapi_sdk, registry
from arp.platform.semantic import query_engine as qe
from arp.platform.semantic.metrics import InvalidAggregationError
from arp.retrieval.section_search import search_sections

CALL_LIMIT = 50
CALL_LIMIT_ERROR = f"capability call limit {CALL_LIMIT} exceeded"
CHECK_TIMEOUT_SECONDS = 45
# Above a run's 60 s wall time (spec hardened-execution-sandbox) plus a cold Pyodide start when no warm one waits.
PY_SANDBOX_TIMEOUT_SECONDS = 150
PRUNE_GRACE = "5 minutes"  # expired rows are kept this long, so an execution that ran past its expiry still logs
EXPLORATION_KEEP = "1 day"  # a multi-turn turn's rows are kept this long: they count toward its exploration's budget


@dataclass
class Execution:
    key: str  # sha256 of the token
    capabilities: frozenset[str]
    principal: Principal
    tool_calls: list[dict] = field(default_factory=list)  # [{capability_id, args, result_bytes}], filled by release
    breach: str | None = None


def sandbox_capabilities() -> dict[str, Capability]:
    return {c.id: c for c in catalog() if c.lane == "sandbox"}


class TokenGone(LookupError):
    """The token expired or was released between the check and the call."""


class CapabilityRefused(Exception):
    """A primitive refused its arguments: HTTP `status` with `message` (as its `agent-semantic` route answers)."""

    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status, self.message = status, message


def _key(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _engine(settings: Settings | None = None):
    return get_engine(require_dsn(settings or get_settings()))


def mint_token(capabilities: list[str], principal: Principal, settings: Settings | None = None,
               *, exploration_id: uuid.UUID | None = None, call_limit: int | None = None) -> str:
    """A fresh token for `capabilities`, valid `sandbox_py_token_seconds`, allowing `call_limit` calls (default CALL_LIMIT); prunes released and long-expired rows. A
    multi-turn turn passes its `exploration_id`: its rows are kept for EXPLORATION_KEEP, so the exploration's call
    count spans its turns."""
    settings = settings or get_settings()
    token = secrets.token_urlsafe(32)
    with _engine(settings).begin() as conn:
        conn.execute(text(
            f"DELETE FROM sandbox_executions WHERE (exploration_id IS NULL AND (released_at IS NOT NULL "
            f"OR expires_at < now() - interval '{PRUNE_GRACE}')) OR created_at < now() - interval '{EXPLORATION_KEEP}'"))
        conn.execute(text(
            "INSERT INTO sandbox_executions (token_sha256, principal_json, capabilities, expires_at, exploration_id, "
            "call_limit) VALUES (:k, CAST(:p AS jsonb), :caps, now() + make_interval(secs => :secs), :eid, :lim)"
        ), {"k": _key(token), "p": principal.model_dump_json(), "caps": list(capabilities),
            "secs": settings.sandbox_py_token_seconds, "eid": exploration_id, "lim": call_limit})
    return token


def exploration_call_count(exploration_id: uuid.UUID) -> int:
    """Tool calls made so far by every turn of the exploration (its `sandbox_execution_calls` rows)."""
    with _engine().connect() as conn:
        return conn.execute(text(
            "SELECT count(*) FROM sandbox_execution_calls c JOIN sandbox_executions e USING (token_sha256) "
            "WHERE e.exploration_id = :eid"), {"eid": exploration_id}).scalar_one()


def execution_for(token: str) -> Execution | None:
    """The token's execution, or None when it is unknown, expired or released."""
    key = _key(token)
    with _engine().connect() as conn:
        row = conn.execute(text(
            "SELECT capabilities, principal_json, breach FROM sandbox_executions "
            "WHERE token_sha256 = :k AND released_at IS NULL AND expires_at >= now()"), {"k": key}).first()
    if row is None:
        return None
    return Execution(key, frozenset(row.capabilities), Principal.model_validate(row.principal_json), breach=row.breach)


def release(token: str) -> Execution | None:
    """Marks the execution released and returns it with its calls in order; None when unknown or already released."""
    key = _key(token)
    with _engine().begin() as conn:
        row = conn.execute(text(
            "UPDATE sandbox_executions SET released_at = now() WHERE token_sha256 = :k AND released_at IS NULL "
            "RETURNING capabilities, principal_json, breach"), {"k": key}).first()
        if row is None:
            return None
        calls = conn.execute(text(
            "SELECT capability_id, args, result_bytes FROM sandbox_execution_calls WHERE token_sha256 = :k "
            "ORDER BY id"), {"k": key}).all()
    return Execution(key, frozenset(row.capabilities), Principal.model_validate(row.principal_json),
                     [{"capability_id": c.capability_id, "args": c.args, "result_bytes": c.result_bytes} for c in calls],
                     row.breach)


def reserve_call(execution: Execution, capability_id: str, args: Any) -> int | None:
    """The call's row id, or None once the execution has made its call limit (CALL_LIMIT unless minted with another),
    which marks the breach. Raises TokenGone when the token expired or was released meanwhile."""
    params = {"k": execution.key, "cap": capability_id, "args": None if args is None else json.dumps(args),
              "limit": CALL_LIMIT}
    with _engine().begin() as conn:
        call_id = conn.execute(text(
            "WITH up AS (UPDATE sandbox_executions SET call_count = call_count + 1 WHERE token_sha256 = :k "
            "AND call_count < COALESCE(call_limit, :limit) AND released_at IS NULL AND expires_at >= now() "
            "RETURNING token_sha256) "
            "INSERT INTO sandbox_execution_calls (token_sha256, capability_id, args) "
            "SELECT token_sha256, :cap, CAST(:args AS jsonb) FROM up RETURNING id"), params).scalar()
        if call_id is not None:
            return call_id
        breach = conn.execute(text(
            "UPDATE sandbox_executions SET breach = COALESCE(breach, "
            "'capability call limit ' || COALESCE(call_limit, :limit) || ' exceeded') WHERE token_sha256 = :k "
            "AND call_count >= COALESCE(call_limit, :limit) AND released_at IS NULL AND expires_at >= now() "
            "RETURNING breach"), params).scalar()
    if breach is None:
        raise TokenGone(capability_id)
    execution.breach = execution.breach or breach
    return None


def record_result_bytes(call_id: int, nbytes: int) -> None:
    with _engine().begin() as conn:
        conn.execute(text("UPDATE sandbox_execution_calls SET result_bytes = :n WHERE id = :id"),
                     {"n": nbytes, "id": call_id})


def _describe_ontology(args, _principal):
    settings = get_settings()
    vc = settings.value_chain_dir
    return qe.describe_ontology(args, value_chain_built=vc is not None and (vc / "manifest.json").is_file())


# operation_id -> the query_engine handler its `agent-semantic` route calls, as (args, principal) -> response model
PRIMITIVES = {
    "describe_ontology": _describe_ontology,
    "search_metrics": lambda args, _p: qe.search_metrics(args),
    "resolve_entities": lambda args, _p: qe.resolve_entities(args),
    "query_facts": qe.query_facts,
    "aggregate_holdings": qe.aggregate_holdings,
    "query_stewardship": qe.query_stewardship,
    "query_operations": lambda args, _p: qe.query_operations(args),
    "traverse_relations": lambda args, _p: qe.traverse_relations(args, registry.get("RelationSource")),
    "query_themes": lambda args, _p: qe.query_themes(args, registry.get("ThemeSource")),
    "query_theme_graph": lambda args, _p: registry.get("ThemeSource").query_theme_graph(args),
    "search_sections": lambda args, _p: search_sections(args),
}
_UNPROCESSABLE = (InvalidAggregationError, qe.UnresolvedEntityReference, qe.UnknownMetricError,
                  qe.SemanticQueryError)


async def call_capability(capability_id: str, args: BaseModel, principal: Principal) -> Any:
    """Runs one zero-LLM semantic primitive as the execution's principal and returns its JSON value. Raises
    CapabilityRefused with the route's status and message when the primitive refuses the arguments."""
    from starlette.concurrency import run_in_threadpool

    handler = PRIMITIVES.get(capability_id)
    if handler is None:
        raise LookupError(capability_id)
    try:
        out = await run_in_threadpool(handler, args, principal)
    except qe.SemanticAccessError as exc:
        raise CapabilityRefused(403, str(exc)) from None
    except qe.UnknownEntityError as exc:
        raise CapabilityRefused(404, str(exc)) from None
    except _UNPROCESSABLE as exc:
        raise CapabilityRefused(422, str(exc)) from None
    return out.model_dump(mode="json")


def _headers(settings: Settings) -> dict[str, str]:
    return {"X-Sandbox-Secret": settings.sandbox_shared_secret} if settings.sandbox_shared_secret else {}


async def check(code: str, settings: Settings | None = None) -> dict[str, Any]:
    """The sandbox's code check, `{ok, error}`; a sandbox that does not answer passes the code on to `execute`, which
    then reports that it did not answer."""
    settings = settings or get_settings()
    try:
        async with httpx.AsyncClient(timeout=CHECK_TIMEOUT_SECONDS) as client:
            res = await client.post(f"{settings.sandbox_url.rstrip('/')}/check", json={"code": code, "tier": "python"},
                                    headers=_headers(settings))
        res.raise_for_status()
        out = res.json()
        return {"ok": bool(out["ok"]), "error": out.get("error")}
    except (httpx.HTTPError, ValueError, KeyError, TypeError):
        return {"ok": True, "error": None}


async def execute(code: str, principal: Principal, settings: Settings | None = None, *,
                  exploration_id: uuid.UUID | None = None, call_limit: int | None = None,
                  max_result_bytes: int | None = None) -> dict[str, Any]:
    """Runs the Python `code` in the sandbox with a fresh token for the sandbox lane. Returns
    {status, result, error, tool_calls, warnings, breach}; the code gets the generated `am_sdk.py` with it.
    `breach` is the proxy's (an unlisted operation) or null; a call-limit breach fails the run but is not reported
    there. `exploration_id` and `call_limit` go to `mint_token`; `max_result_bytes` (a multi-turn turn's 2 MB)
    replaces the sandbox's 256 KB result cap."""
    settings = settings or get_settings()
    from starlette.concurrency import run_in_threadpool

    ids = sorted(sandbox_capabilities())
    token = await run_in_threadpool(lambda: mint_token(ids, principal, settings,
                                                       exploration_id=exploration_id, call_limit=call_limit))
    body = {"code": code, "tier": "python", "token": token, "capabilities": ids,
            "sdk": openapi_sdk.artifacts()["am_sdk"]}
    if max_result_bytes:
        body["max_result_bytes"] = max_result_bytes
    warnings: list[str] = []
    breach = None
    try:
        try:
            async with httpx.AsyncClient(timeout=PY_SANDBOX_TIMEOUT_SECONDS) as client:
                res = await client.post(f"{settings.sandbox_url.rstrip('/')}/execute", headers=_headers(settings),
                                        json=body)
            res.raise_for_status()
            out = res.json()
            status, result, error, breach = out["status"], out.get("result"), out.get("error"), out.get("breach")
            warnings = [str(w) for w in out.get("warnings") or []]
        except (httpx.HTTPError, ValueError, KeyError) as exc:
            status, result, error = "failed", None, f"sandbox at {settings.sandbox_url} did not answer: {type(exc).__name__}"
            if isinstance(exc, httpx.HTTPStatusError) and exc.response.status_code == 429:
                error = f"sandbox at {settings.sandbox_url} is busy (too many code runs at once); try again in a moment"
    finally:
        execution = await run_in_threadpool(release, token)
    calls = execution.tool_calls if execution else []
    if execution and execution.breach and status != "timeout":
        status, result, error = "failed", None, execution.breach
    if status != "done":
        result = None
    return {"status": status, "result": result, "error": error, "tool_calls": calls, "warnings": warnings,
            "breach": breach}


def result_bytes(value: Any) -> int:
    return len(json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))  # as JSONResponse sends it
