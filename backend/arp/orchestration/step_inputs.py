"""Typed inputs of the six plan steps a plan may use (spec agent-panel-code-mode)."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict


class _Step(BaseModel):
    model_config = ConfigDict(extra="forbid")


class UniverseBuild(_Step):
    taxonomy_id: str  # a ratified Taxonomy Library entry whose schema is released
    source: str  # the starting company universe: a CSV or JSON file path


class DocumentDiscovery(_Step):
    universe_run_id: str
    doc_types: list[str] | None = None
    companies: list[str] | None = None


class Extraction(_Step):
    universe_run_id: str
    schema_id: str
    companies: list[str] | None = None


class XbrlFacts(_Step):
    universe_run_id: str
    companies: list[str] | None = None
    market: str = "auto"


class ReportRender(_Step):
    source_ids: list[str]
    template_id: str | None = None
    title: str = "Research plan report"
    goal: str = ""
    qualitative_notes: str = ""
    profile: Literal["executive", "client_pitch", "committee", "workshop"] = "committee"
    purpose: Literal["recommendation", "review", "process", "briefing"] = "recommendation"
    detail: Literal["concise", "balanced", "comprehensive"] = "balanced"
    theme: Literal["light", "dark"] = "light"


class IdentityResolution(_Step):
    universe_run_id: str
    companies: list[str] | None = None
