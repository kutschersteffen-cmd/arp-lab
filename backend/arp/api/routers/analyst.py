"""Analyst agent API (spec analyst-agent-lab, slice B): a question becomes a brief the analyst can confirm or edit."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from arp.analyst.brief import BriefStore, new_brief
from arp.analyst.models import AnalystBrief
from arp.api.deps import get_llm_client, get_taxonomy_store, settings_dep
from arp.config import Settings
from arp.core.errors import NotConfigured
from arp.db.session import require_dsn
from arp.domains.rd_lab import public as rd_lab
from arp.domains.rd_lab.public import TaxonomyStore
from arp.platform.llm.base import LLMClient

router = APIRouter(prefix="/api/analyst", tags=["analyst"])


class BriefIn(BaseModel):
    question: str = Field(min_length=1)


class ConfirmIn(BaseModel):
    """Only the fields sent change; `confirmed` becomes true either way."""

    include: list[str] | None = None
    exclude: list[str] | None = None
    rating_questions: list[str] | None = None


def optional_llm() -> LLMClient | None:
    """The model for the theme fallback, or None where none is configured: a brief then resolves by the table only."""
    try:
        return get_llm_client()
    except NotConfigured:
        return None


def _briefs(settings: Settings) -> BriefStore:
    return BriefStore(require_dsn(settings))


@router.post("/briefs", response_model=AnalystBrief, status_code=201)
async def create_brief(
    body: BriefIn,
    settings: Settings = Depends(settings_dep),
    taxonomies: TaxonomyStore = Depends(get_taxonomy_store),
    llm: LLMClient | None = Depends(optional_llm),
) -> AnalystBrief:
    records = await run_in_threadpool(rd_lab.load_records, require_dsn(settings))
    brief = await new_brief(body.question, records, taxonomies, llm)
    _briefs(settings).save(brief)
    return brief


@router.get("/briefs", response_model=list[AnalystBrief])
def list_briefs(settings: Settings = Depends(settings_dep)) -> list[AnalystBrief]:
    """Every brief, newest first."""
    return _briefs(settings).list()


@router.get("/briefs/{brief_id}", response_model=AnalystBrief)
def get_brief(brief_id: str, settings: Settings = Depends(settings_dep)) -> AnalystBrief:
    brief = _briefs(settings).get(brief_id)
    if brief is None:
        raise HTTPException(404, "Unknown brief")
    return brief


@router.post("/briefs/{brief_id}/confirm", response_model=AnalystBrief)
def confirm_brief(brief_id: str, body: ConfirmIn, settings: Settings = Depends(settings_dep)) -> AnalystBrief:
    store = _briefs(settings)
    brief = store.get(brief_id)
    if brief is None:
        raise HTTPException(404, "Unknown brief")
    brief = brief.model_copy(update={**body.model_dump(exclude_none=True), "confirmed": True})
    store.save(brief)
    return brief
