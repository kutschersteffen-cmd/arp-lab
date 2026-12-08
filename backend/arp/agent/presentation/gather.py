"""Gathering: a Present brief plus its sources become one house-deck `ReportRequest` (spec presentation-agent, slice 1).

Every figure brought in lands in `datasets` or `qualitative_notes` with its source named, so `lint_deck` and
`check_figures` check the whole deck. The only capabilities run are the three reads in `READS`, at most `MAX_READS`.
"""
from __future__ import annotations

import json
from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field, StringConstraints, ValidationError

from arp.agent import sandbox
from arp.agent.presentation.sources import Source, SourceKind
from arp.analyst.deck import deck_notes, source_rows, supported_claims, universe_rows
from arp.analyst.models import AnalystPackage
from arp.core.auth import Principal
from arp.platform.llm.base import LLMClient, LLMUsage
from arp.reporting.datasets import _build_dataset
from arp.schemas.reporting import (
    SOURCES_PREFIX,
    DeckSettings,
    LayoutInstructions,
    OutputFormat,
    QuantitativeDataset,
    ReportImageIn,
    ReportRequest,
    RunRef,
)

READS = ("aggregate_holdings", "query_facts", "query_operations")  # the semantic layer's reads (spec D3, after #68 slice 4)
MAX_READS = 4
TITLE_CHARS = 80
_SCALAR = (str, int, float, bool, type(None))


class PresentationSource(BaseModel):
    kind: SourceKind
    id: str


class PresentationIn(BaseModel):
    prompt: Annotated[str, StringConstraints(min_length=1, max_length=4000)]
    profile: Literal["executive", "client_pitch", "committee", "workshop"] | None = None
    purpose: Literal["recommendation", "review", "process", "briefing"] | None = None
    detail: Literal["concise", "balanced", "comprehensive"] | None = None
    max_slides: int | None = Field(default=None, ge=3, le=25)
    theme: Literal["light", "dark"] | None = None
    template_id: str | None = None
    run_refs: list[RunRef] = Field(default_factory=list)
    datasets: list[QuantitativeDataset] = Field(default_factory=list)
    images: list[ReportImageIn] = Field(default_factory=list)
    source: PresentationSource | None = None


class GatherRead(BaseModel):
    capability_id: str
    args: dict[str, Any] = Field(default_factory=dict)


class GatherPlan(BaseModel):
    """The model's choice of read calls for a deck brief."""

    reads: list[GatherRead] = Field(default_factory=list)


_SYSTEM = f"""You help draft a presentation from ARP's own data. Given a deck brief and the data already gathered for
it, name the read calls that would add figures the deck needs, or none. You may only use these capabilities, at most
{MAX_READS} calls in all:
- aggregate_holdings, args {{"metric_id": "<metric id>", "group_by": null | "sector" | "country" | "company_id" | ...}}
- query_facts, args {{"field_ids": ["<field id>", ...], "company_ids": ["<company id>", ...] | null}}
- query_operations, args {{"target": "issues" | "outputs" | "feeds", "contains": "<text>" | null}}
Answer {{"reads": []}} when the gathered data already covers the brief."""


def brief_title(prompt: str) -> str:
    """The prompt's first line, cut to 80 characters."""
    return (prompt.strip().splitlines() or [""])[0][:TITLE_CHARS]


def _cell(v: Any) -> Any:
    return v if isinstance(v, _SCALAR) else json.dumps(v, ensure_ascii=False)


def _dataset(dataset_id: str, rows: list[dict]) -> QuantitativeDataset:
    header = list(dict.fromkeys(k for r in rows for k in r))
    ds = _build_dataset(dataset_id, header, [[_cell(r.get(h)) for h in header] for r in rows])
    ds.dataset_id = dataset_id
    return ds


def _rows(value: Any) -> list[dict] | None:
    """`value["rows"]` when it is a list of 1 or more dicts, else None."""
    rows = value.get("rows") if isinstance(value, dict) else None
    return rows if isinstance(rows, list) and rows and all(isinstance(r, dict) for r in rows) else None


def _text(head: str, value: Any) -> str:
    return f"{head}\n{value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)}"


class _Gathered:
    def __init__(self, body: PresentationIn) -> None:
        self.datasets = list(body.datasets)
        self.notes: list[str] = []
        self.run_refs = list(body.run_refs)

    def add_value(self, dataset_id: str, head: str, value: Any) -> None:
        rows = _rows(value)
        if rows is not None:
            self.datasets.append(_dataset(dataset_id, rows))
        else:
            self.notes.append(_text(head, value))

    def add_block(self, block: dict) -> None:
        bid, kind, source = block["id"], block["kind"], block["source"]
        if kind == "table" and isinstance(source, dict) and "live" in source:
            self.notes.append(f"Source: board {bid} (live table, not imported)")
        elif kind == "table" and isinstance(source, dict) and isinstance(source.get("rows"), list):
            cols = source.get("columns") or []
            self.datasets.append(_dataset(f"board_{bid}", [dict(zip(cols, row, strict=False)) for row in source["rows"]]))
        elif kind == "chart" and (values := _chart_values(source)):
            self.datasets.append(_dataset(f"board_{bid}", values))
        else:
            self.notes.append(_text(f"Source: board {bid}", source))

    def add_analyst_package(self, package: AnalystPackage) -> None:
        """Supported claims as notes, the universe and its sources as tables; the `sources` table becomes the closing slide."""
        claims = supported_claims(package)
        self.notes.append(deck_notes(package, claims))
        for dataset_id, rows in (("universe", universe_rows(package)),
                                 (f"{SOURCES_PREFIX}_{package.run_id}", source_rows(package, claims))):
            if rows:
                self.datasets.append(_dataset(dataset_id, rows))

    def add_source(self, source: Source) -> None:
        if source.kind == "ask":
            self.notes.append(_text(f"Source: ask {source.id}", source.answer or ""))
        elif source.kind == "exploration":
            self.add_value(f"exploration_{source.id}", f"Source: exploration {source.id}", source.result)
        elif source.kind == "analyst_run":
            self.add_analyst_package(source.package)
        else:
            known = {r.ref_id for r in self.run_refs}
            self.run_refs += [RunRef(kind="run", ref_id=r) for r in dict.fromkeys(source.run_ids) if r not in known]
        for block in source.blocks:
            self.add_block(block)


def _chart_values(source: Any) -> list[dict] | None:
    data = source.get("data") if isinstance(source, dict) else None
    values = data.get("values") if isinstance(data, dict) else None
    rows = [v for v in values if isinstance(v, dict)] if isinstance(values, list) else []
    return rows or None


async def _read(capability_id: str, args: dict, principal: Principal) -> Any:
    try:
        model = sandbox.sandbox_capabilities()[capability_id].input_model.model_validate(args)
        return await sandbox.call_capability(capability_id, model, principal)
    except ValidationError as exc:
        return f"(read not run: {exc.errors(include_input=False)[0]['msg']})"
    except Exception as exc:  # noqa: BLE001 -- the deck names the failed read instead of losing the whole brief
        return f"(read failed: {type(exc).__name__})"


async def _plan_reads(body: PresentationIn, g: _Gathered, llm: LLMClient, principal: Principal) -> LLMUsage:
    have = ", ".join(d.dataset_id for d in g.datasets) or "none"
    prompt = f"Deck brief:\n{body.prompt}\n\nDatasets gathered: {have}\nRuns referenced: {len(g.run_refs)}"
    plan, usage = await llm.complete_structured(system=_SYSTEM, prompt=prompt, output_model=GatherPlan)
    counts: dict[str, int] = {}
    for read in [r for r in plan.reads if r.capability_id in READS][:MAX_READS]:
        n = counts[read.capability_id] = counts.get(read.capability_id, 0) + 1
        value = await _read(read.capability_id, read.args, principal)
        g.add_value(f"{read.capability_id}_{n}", f"Source: {read.capability_id} {n}", value)
    return usage


async def gather(body: PresentationIn, source: Source | None, llm: LLMClient, principal: Principal) -> tuple[ReportRequest, LLMUsage]:
    """The house-deck request for `body`: its own datasets and run refs, then the source's, its Board blocks', and the
    answers of the read calls the model names (one `GatherPlan` call)."""
    g = _Gathered(body)
    if source is not None:
        g.add_source(source)
    usage = await _plan_reads(body, g, llm, principal)
    deck = DeckSettings(**{k: v for k in ("profile", "purpose", "detail", "max_slides") if (v := getattr(body, k)) is not None})
    request = ReportRequest(
        title=brief_title(body.prompt), goal=body.prompt, qualitative_notes="\n\n".join(g.notes),
        datasets=g.datasets, run_refs=g.run_refs, deck=deck, images=list(body.images), template_id=body.template_id,
        layout=LayoutInstructions(output_format=OutputFormat.HOUSE_DECK, theme=body.theme or "light"),
    )
    return request, usage
