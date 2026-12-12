"""The interfaces of the analyst agent (spec analyst-agent-lab). Slice B wrote them first; later slices only extend them."""

from __future__ import annotations

from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, Field

from arp.schemas.common import new_id, now_iso


class ThemeStatus(StrEnum):
    RATIFIED = "ratified"
    DRAFT = "draft"
    MISSING = "missing"


class Role(StrEnum):
    PURE_PLAY = "pure_play"
    SIGNIFICANT = "significant"
    MINOR = "minor"


class Verdict(StrEnum):
    SUPPORTED = "supported"
    UNSUPPORTED = "unsupported"
    NO_EVIDENCE = "no_evidence"


class Evidence(BaseModel):
    doc_id: str
    page: int
    quote: str
    kind: str = "passage"  # "segment": a revenue-breakdown passage the rating reads the theme share from


class BriefTheme(BaseModel):
    """The catalog theme a question resolved to. `missing` means no catalog candidate matched."""

    catalog_id: str | None = None
    name: str | None = None
    taxonomy_id: str | None = None
    taxonomy_version: int | None = None
    status: ThemeStatus = ThemeStatus.MISSING


class AnalystBrief(BaseModel):
    brief_id: str = Field(default_factory=lambda: new_id("brief"))
    question: str
    language: str
    theme: BriefTheme
    include: list[str] = Field(default_factory=list)
    exclude: list[str] = Field(default_factory=list)
    base_universe: str = "global"  # global listed companies incl. small caps (spec D3)
    rating_questions: list[str] = Field(default_factory=list)
    confirmed: bool = False
    created_at: str = Field(default_factory=now_iso)
    prep_calls: int = 0  # model calls the brief itself made (theme pick, narrowing) and their list-price cost;
    prep_cost_usd: float = 0.0  # the run adds both to its own meter


class ThemeShare(BaseModel):
    """The share of revenue the theme makes, read from a segment passage: counts as measured only with the quote it is based on."""

    percent: float
    doc_id: str
    page: int
    quote: str


class UniverseMember(BaseModel):
    company_id: str | None = None  # ledger UUID; None for a company outside the ledger (spec D3)
    name: str
    role: Role
    reason: str  # one sentence
    evidence: list[Evidence] = Field(default_factory=list)
    in_ledger: bool = True
    index: Literal["world", "em", "other"] = "world"
    isin: str | None = None
    ticker: str | None = None
    country: str | None = None
    source: Literal["theme_run", "proposal"] = "theme_run"  # where the member came from: only a proposal can be dropped by the role judgement
    theme_share: ThemeShare | None = None  # set by the rating step (`measure.measure_shares`); None = estimate

    @property
    def band_key(self) -> str:
        """Where the rating files this member: its ledger id, else `offledger:<name>` (a member off the ledger has no id)."""
        return self.company_id or f"offledger:{self.name}"


class Claim(BaseModel):
    claim_id: str
    text: str
    numbers: list[float] = Field(default_factory=list)
    evidence: list[Evidence] = Field(default_factory=list)


class ClaimVerdict(BaseModel):
    claim_id: str
    verdict: Verdict
    reason: str


class Rating(BaseModel):
    scorecard_id: str
    bands: dict[str, str] = Field(default_factory=dict)  # company_id -> band
    drivers: dict[str, list[str]] = Field(default_factory=dict)  # company_id -> drivers
    ranks: dict[str, int] = Field(default_factory=dict)  # band key -> place, 1 = best: bands first, then measured before estimated share


class TraceStep(BaseModel):
    name: str
    status: str
    seconds: float
    model_calls: int
    cost_usd: float


class Trace(BaseModel):
    steps: list[TraceStep] = Field(default_factory=list)
    seconds: float = 0.0
    cost_usd: float = 0.0
    # Only on a cold path (the theme run was started after the brief): what building the theme run took. Not in `seconds` or
    # `cost_usd`, which are the analyst run's own and what the budgets count.
    theme_run_seconds: float | None = None
    theme_run_cost_usd: float | None = None


class RunBudget(BaseModel):
    """What one run may spend (slice C): it stops starting steps once either is used up."""

    time_budget_s: float = 600.0
    cost_budget_usd: float = 5.0


class AnalystPackage(BaseModel):
    run_id: str
    brief: AnalystBrief
    budget: RunBudget = Field(default_factory=RunBudget)
    started_at: str = Field(default_factory=now_iso)
    universe: list[UniverseMember] = Field(default_factory=list)
    rating: Rating | None = None
    claims: list[Claim] = Field(default_factory=list)
    verdicts: list[ClaimVerdict] = Field(default_factory=list)
    report_id: str | None = None
    open_points: list[str] = Field(default_factory=list)
    trace: Trace = Field(default_factory=Trace)
    status: Literal["running", "complete", "partial", "failed"] = "partial"
    partial_reason: str | None = None
