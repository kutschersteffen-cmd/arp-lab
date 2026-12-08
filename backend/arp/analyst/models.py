"""Interfaces of the analyst agent (spec analyst-agent-lab). Slice B owns this file; slice D needs only these types."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel


class Evidence(BaseModel):
    doc_id: str
    page: int
    quote: str


class ThemeRef(BaseModel):
    catalog_id: str | None = None
    name: str = ""
    taxonomy_id: str | None = None
    taxonomy_version: int | None = None
    status: Literal["ratified", "draft", "missing"] = "missing"


class AnalystBrief(BaseModel):
    brief_id: str
    question: str
    language: str = "de"
    theme: ThemeRef
    include: list[str] = []
    exclude: list[str] = []
    base_universe: str = "msci_world"
    rating_questions: list[str] = []
    confirmed: bool = False


class UniverseMember(BaseModel):
    company_id: str  # ledger UUID
    name: str
    role: Literal["pure_play", "significant", "minor"]
    reason: str
    evidence: list[Evidence] = []
