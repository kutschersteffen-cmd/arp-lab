"""Explorations: a question, the code written for it, and what the sandbox returned (spec agent-panel-code-mode,
Phase 4). Results stay `exploratory` until a person accepts them; nothing in the plan lane reads them."""
from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from arp import standins
from arp.agent import sandbox
from arp.agent.miniapp_html import (
    ATTRIBUTES,
    HTML_ELEMENTS,
    SVG_ATTRIBUTES,
    SVG_ELEMENTS,
    clean_miniapp_html,
    trim_asks,
)
from arp.config import Settings
from arp.core.auth import Principal
from arp.db.agent_models import AgentExploration
from arp.db.plan_models import AgentAsk
from arp.platform.llm.base import LLMClient
from arp.platform.semantic import openapi_sdk
from arp.platform.semantic.metrics import BUILTIN_METRICS, MetricDef
from arp.platform.semantic.ontology import compact_skeleton


def _out(row: AgentExploration) -> dict[str, Any]:
    out = {c.name: getattr(row, c.name) for c in row.__table__.columns}
    out["id"] = str(row.id)
    out["cost_usd"] = float(row.cost_usd or 0)
    out["label"] = "accepted" if row.accepted_at else "exploratory"
    out["turns"] = row.turns_json or []  # multi-turn only (hardened-execution-sandbox Slice 3)
    out["narrative_unverified"] = row.narrative_unverified or []
    out["warnings"] = out["turns"][-1].get("warnings", []) if out["turns"] else []
    return out


def _with_source_ask(s: Session, rows: list[AgentExploration]) -> list[dict[str, Any]]:
    """Each row as `_out` gives it, plus `source_ask: {question, thread_id}` of the ask it came from, or None."""
    ids = {r.source_ask_id for r in rows if r.source_ask_id}
    asks = {a.id: {"question": a.question, "thread_id": a.thread_id}
            for a in s.scalars(select(AgentAsk).where(AgentAsk.id.in_(ids)))} if ids else {}
    return [{**_out(r), "source_ask": asks.get(r.source_ask_id)} for r in rows]


def _uuid(exploration_id: str) -> uuid.UUID | None:
    try:
        return uuid.UUID(exploration_id)
    except ValueError:
        return None


RESULT_CONTEXT_BYTES = 20_000


def plan_context(exploration: dict[str, Any]) -> str:
    """What the planner reads about an accepted exploration (Phase 6): its id, question and result as compact JSON,
    cut to the longest prefix of whole characters that fits in 20 000 bytes as UTF-8, with a line saying so."""
    text = json.dumps(exploration["result"], ensure_ascii=False, separators=(",", ":"))
    raw = text.encode()
    if len(raw) > RESULT_CONTEXT_BYTES:  # "ignore" drops only the character the cut split; the rest is valid UTF-8
        text = raw[:RESULT_CONTEXT_BYTES].decode(errors="ignore") + f"\n(result truncated at {RESULT_CONTEXT_BYTES} bytes)"
    return f"From exploration {exploration['id']}, question: {exploration['question']}\nResult:\n{text}"


class ExplorationStore:
    def __init__(self, dsn: str):
        from arp.db.postgres import get_engine

        self.dsn = dsn  # AskStore checks a source_ask_id on it
        self.engine = get_engine(dsn)

    def add(self, *, question: str, code: str, run: dict[str, Any], model: str | None, cost_usd: float = 0.0,
            source_ask_id: str | None = None) -> dict:
        """Stores the exploration; `source_ask_id` is the ask whose `Explore` sent the question."""
        row = AgentExploration(
            id=uuid.uuid4(), question=question, code=code, status=run["status"], result=run["result"],
            error=run["error"], tool_calls=run["tool_calls"], breach=run.get("breach"), model=model, cost_usd=Decimal(repr(cost_usd)),
            created_at=datetime.now(UTC), source_ask_id=source_ask_id)
        with Session(self.engine, expire_on_commit=False) as s, s.begin():
            s.add(row)
        return self.get(str(row.id))

    def list(self) -> list[dict]:
        """Every exploration, newest first."""
        with Session(self.engine) as s:
            rows = s.scalars(select(AgentExploration).order_by(AgentExploration.created_at.desc())).all()
            return _with_source_ask(s, list(rows))

    def get(self, exploration_id: str) -> dict | None:
        key = _uuid(exploration_id)
        with Session(self.engine) as s:
            row = s.get(AgentExploration, key) if key else None
            return _with_source_ask(s, [row])[0] if row else None

    def accept(self, exploration_id: str, user_id: str) -> dict | None:
        """Marks the exploration accepted by `user_id`; a second accept keeps the first one's name and time."""
        key = _uuid(exploration_id)
        with Session(self.engine, expire_on_commit=False) as s, s.begin():
            row = s.get(AgentExploration, key, with_for_update=True) if key else None
            if row is None:
                return None
            if row.accepted_at is None:
                row.accepted_by, row.accepted_at = user_id, datetime.now(UTC)
        return self.get(exploration_id)

    def set_miniapp(self, exploration_id: str, html: str, asks: list[str]) -> dict | None:
        key = _uuid(exploration_id)
        with Session(self.engine, expire_on_commit=False) as s, s.begin():
            row = s.get(AgentExploration, key, with_for_update=True) if key else None
            if row is None:
                return None
            row.miniapp_html, row.miniapp_asks = html, asks
        return self.get(exploration_id)


class PythonExplorationCode(BaseModel):
    code: str = Field(description="A Python script that assigns the answer to RESULT.")


def _metric_line(m: MetricDef) -> str:
    unit = f" ({m.unit})" if m.unit else ""
    return f"- {m.field_id}: {m.name}{unit}, aggregation {m.aggregation_policy.value}"


# Spec code-mode-eval D4: what the model kept getting wrong, said once. Shared with the Quant Loop's system prompt.
SDK_RULES = """Call every function as `am_sdk.<name>(...)`: the bare names are not defined.

Built-in metrics (`metric_id` and field ids):
""" + "\n".join(_metric_line(m) for m in BUILTIN_METRICS) + """

SDK rules:
- `aggregate_holdings`: leave `aggregation` out (each metric has one policy; another raises); count holdings with
  `holding_count`. Portfolio ids come from `resolve_entities(query=<portfolio name or id>, kind="portfolio")` or from the
  group keys of `aggregate_holdings(metric_id="holding_count", group_by="portfolio_id")` with `portfolio_ids` left out
  (all portfolios). To find which portfolios hold a company pass `filters={"company_id": <uuid>}` and
  `group_by="portfolio_id"`. A filter takes one value per dimension.
- `query_facts` returns at most `limit` rows (default 500, up to 5000): pass `limit=5000` to read a field for all
  companies. `tp_*` metrics are the newest transition plan assessment per company.
- `search_sections`: filing passages as `hits` (`heading`, `page`, `doc_type`); `text` is the chunk, not the whole section.
  `query` takes web-search syntax (quotes, `-word`).
- `traverse_relations`: only `SUPPLIES_TO`, `PPA_SUPPLIES_TO`, `PARENT_OF` and `FLOWS_TO` can be traversed. Read holdings, sectors and themes with
  `aggregate_holdings`, `resolve_entities` and `query_themes`.
- `query_operations`: every issue it returns is open. An issue row has `source` (`check`, `feed`, `security_master`),
  `severity` (`block` or `warn`), `title`, `detail`, `subject` and `ref`; `subject` is the company name for `check`
  issues, which also carry `run_id`.
- `resolve_entities` answers `ambiguous` for any match that is not an exact id or name, even a single one: use the
  candidate whose name fits the question (the only one, if there is one); stop only on `not_found`.
- Rows carry company UUIDs; `resolve_entities(query=<uuid>)` returns that company's name, sector and country (one
  call each; mind the call limit)."""

PYTHON_SYSTEM = """You write Python that answers a question over ARP's data (spec hardened-execution-sandbox). It
runs in Pyodide with no network, no file system outside memory and no secrets, and with numpy, pandas, scipy,
statsmodels and pydantic available. ARP's data comes only from the functions of the module `am_sdk` (already imported)
declared below; each takes one dict of arguments (or keywords) and returns JSON-like dicts and lists. Call only those.

Rules:
- Assign the answer to the top-level variable `RESULT`. A pandas DataFrame becomes a list of records, numpy values plain
  numbers, dates ISO strings and NaN or Inf null. Keep it under 256 KB.
- At most 500 lines and 50 `am_sdk` calls. Do not loop forever: the run stops after 60 seconds.
- Do not import socket, subprocess, ssl, http, urllib, requests, httpx, ctypes, cffi, multiprocessing, js or pyodide.ffi.
- A function returns None when ARP has nothing for the arguments; handle None.
- Never invent figures: every number in RESULT comes from an `am_sdk` result or computation on one.
- The functions compute nothing with a model: pass canonical company UUIDs or typed ids (`ISIN:...`) to the analytical
  functions; call `resolve_entities` first to turn a name into one. A refused call raises with the rule it broke.

""" + SDK_RULES + """

ARP's ontology:
""" + compact_skeleton()


def build_prompt(question: str, retry: tuple[str, str] | None = None, failed: tuple[str, str] | None = None) -> str:
    """`retry` is the (code, error) that did not parse, `failed` the (code, error) of the last run that failed."""
    prompt = f"Functions available to your code:\n```python\n{openapi_sdk.artifacts()['am_sdk']}```\n\nQuestion: {question}"
    if retry:
        code, error = retry
        prompt += f"\n\nYour previous code did not parse:\n```python\n{code}\n```\nError: {error}\nWrite it again so it parses."
    if failed:
        code, error = failed
        prompt += (f"\n\nYour previous code:\n```python\n{code}\n```\nYour previous code failed when it ran:\n{error}\n"
                   "Write it again so it runs.")
    return prompt


async def write_code(settings: Settings, question: str, *, llm: LLMClient | None = None,
                     retry: tuple[str, str] | None = None, failed: tuple[str, str] | None = None,
                     attempt: int = 1) -> tuple[str, str, float]:
    """(code, model, cost) for the question from one model call, the `attempt`-th for it; `retry` and `failed` are
    the (code, error) that did not parse or did not run. With stand-ins, entry `attempt` of explore.json answers."""
    if settings.standins_dir is not None:
        return standins.exploration_code(settings.standins_dir, question, attempt), "stand-in", 0.0
    from arp.llm.factory import build_llm_client
    from arp.platform.cost_tracker import estimate_cost_usd

    llm = llm or build_llm_client(settings)
    out, usage = await llm.complete_structured(system=PYTHON_SYSTEM, prompt=build_prompt(question, retry, failed),
                                               output_model=PythonExplorationCode)
    model = usage.model or settings.llm_model
    return out.code, model, estimate_cost_usd(model, usage)


def _parse_error(checked: dict) -> str | None:
    error = checked.get("error") or ""
    return None if checked.get("ok") or not error.startswith("code does not parse") else error


MAX_RUN_RETRIES = 2


def _worth_a_rewrite(run: dict[str, Any]) -> bool:
    """A run that failed by its own code or a refused call; not a breach, a timeout or a sandbox that did not answer."""
    return run["status"] == "failed" and not run.get("breach") and not (run["error"] or "").startswith("sandbox at ")


async def run_question(settings: Settings, question: str, principal: Principal, *,
                       llm: LLMClient | None = None) -> tuple[str, str, float, dict[str, Any]]:
    """Writes Python for the question (one retry when it does not parse) and runs it in the sandbox; a run that
    failed gets the model's rewrite with its error, at most twice (spec code-mode-eval D5):
    (code, model, cost, run) of the last run, `run` as `sandbox.execute` returns it, cost of every model call."""
    attempts = 1
    code, model, cost = await write_code(settings, question, llm=llm)
    error = _parse_error(await sandbox.check(code, settings))
    if error:
        attempts = 2
        code, model, retry_cost = await write_code(settings, question, llm=llm, retry=(code, error), attempt=attempts)
        cost += retry_cost
        error = _parse_error(await sandbox.check(code, settings))
    if error:
        return code, model, cost, {"status": "failed", "result": None, "error": error, "tool_calls": [], "warnings": []}
    run = await sandbox.execute(code, principal, settings)
    for _ in range(MAX_RUN_RETRIES):
        if not _worth_a_rewrite(run):
            break
        try:
            new_code, new_model, new_cost = await write_code(settings, question, llm=llm, failed=(code, run["error"]),
                                                             attempt=attempts + 1)
        except Exception:  # noqa: BLE001 - a rewrite that cannot be had keeps the failed run
            break
        attempts, cost = attempts + 1, cost + new_cost
        if _parse_error(await sandbox.check(new_code, settings)):
            break
        code, model = new_code, new_model
        run = await sandbox.execute(code, principal, settings)
    return code, model, cost, run


async def explore(store: ExplorationStore, settings: Settings, question: str, principal: Principal, *,
                  llm: LLMClient | None = None, source_ask_id: str | None = None) -> dict:
    """Answers the question in the sandbox and stores the outcome, whatever it is. The run's `warnings` come
    with the answer only; they are not stored."""
    code, model, cost, run = await run_question(settings, question, principal, llm=llm)
    stored = store.add(question=question, code=code, run=run, model=model, cost_usd=cost, source_ask_id=source_ask_id)
    return {**stored, "warnings": run.get("warnings", [])}


class NotDone(Exception):
    """Only a done exploration can be shown as a mini-app."""


class MiniApp(BaseModel):
    html: str = Field(description="One HTML file with no scripts: markup and CSS only, the data written into it.")
    asks: list[str] = Field(description="Up to 5 follow-up questions a person may ask about this result.")


MINIAPP_SYSTEM = f"""You write a small web page (a "mini-app") that shows the result of an exploration of ARP's data,
and up to 5 follow-up questions a person may want to ask about it. Return them as `html` and `asks`.

The page runs no scripts and can reach nothing: write HTML and CSS only, with the data below written into the page.
Use tables, lists, <details> and inline SVG for charts. Before the page is shown, every element not listed here is
removed together with everything inside it, and every attribute not listed here is removed:
- HTML elements: {", ".join(sorted(HTML_ELEMENTS))}
- SVG elements: {", ".join(sorted(SVG_ELEMENTS))}
- Attributes: {", ".join(sorted(ATTRIBUTES))}; on SVG elements also {", ".join(sorted(SVG_ATTRIBUTES))}
So never wrap content in <main>, <section>, <article>, <header>, <footer> or <nav>: use <div>. No scripts, links
(<a>), forms, images, <iframe>, <meta>, <base> or external styles or fonts; style with <style> and style="...".

Rules:
- Show the data; you may sort it and chart it. Never compute a new figure and present it as an ARP figure: every number
  labelled as ARP's comes straight from the data.
- Set the page's own background and text colours, and keep it readable in a narrow column (about 360 px wide).
- Each follow-up question in `asks` stands alone, in one sentence, at most 200 characters; ARP shows them as buttons
  next to the page."""

MINIAPP_CONTEXT_BYTES = 20_000  # the same cut as the planner's exploration context


def miniapp_prompt(exploration: dict) -> str:
    data = json.dumps(exploration["result"], indent=1, default=str)
    if len(data.encode()) > MINIAPP_CONTEXT_BYTES:
        data = data.encode()[:MINIAPP_CONTEXT_BYTES].decode(errors="ignore") + "\n… (cut)"
    return f"Question: {exploration['question']}\n\nResult:\n```json\n{data}\n```"


async def write_miniapp(store: ExplorationStore, settings: Settings, exploration_id: str, *,
                        llm: LLMClient | None = None) -> dict | None:
    """One model call writes the exploration's mini-app: its HTML, cleaned, as `miniapp_html`, and its follow-up
    questions as `miniapp_asks`. None when there is no such exploration; raises NotDone for one that is not `done`."""
    found = store.get(exploration_id)
    if found is None:
        return None
    if found["status"] != "done":
        raise NotDone
    if settings.standins_dir is not None:
        html, asks = standins.miniapp(settings.standins_dir, found["question"])
    else:
        from arp.llm.factory import build_llm_client

        llm = llm or build_llm_client(settings)
        out, _ = await llm.complete_structured(system=MINIAPP_SYSTEM, prompt=miniapp_prompt(found), output_model=MiniApp)
        html, asks = out.html, out.asks
    return store.set_miniapp(exploration_id, clean_miniapp_html(html), trim_asks(asks))
