"""Interfaces of the analyst package (spec analyst-agent-lab). Slice B owns this file; E adds only what it needs."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class Evidence(BaseModel):
    doc_id: str
    page: int
    quote: str


class Claim(BaseModel):
    claim_id: str
    text: str
    numbers: list[float] = Field(default_factory=list)
    evidence: list[Evidence] = Field(default_factory=list)


class ClaimVerdict(BaseModel):
    claim_id: str
    verdict: Literal["supported", "unsupported", "no_evidence"]
    reason: str
