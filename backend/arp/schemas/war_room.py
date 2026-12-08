"""Response models of the Issuer War-Room (spec `stewardiq-issuer-war-room-design`)."""

from __future__ import annotations

from pydantic import BaseModel


class WarRoomIssuerRow(BaseModel):
    company_uuid: str
    name: str
    sector: str | None
    country: str | None
    engagement_count: int


class WarRoomIssuerList(BaseModel):
    issuers: list[WarRoomIssuerRow]


class WarRoomProgrammeChip(BaseModel):
    programme_id: str
    label: str
    status: str
    objective_count: int


class WarRoomEngagement(BaseModel):
    engagement_id: str
    theme: str | None
    status: str | None
    interaction_class: str
    voice_eligible: bool
    collaboration_mode: str
    coalition_role: str
    max_allowed_influence: int
    started_at: str | None


class WarRoomObjective(BaseModel):
    objective_id: str
    engagement_id: str
    description: str | None
    programme_id: str | None
    objective_status: str | None
    milestone_progress_pct: float


class WarRoomWatchdogCommitment(BaseModel):
    commitment_id: str
    engagement_id: str
    text: str
    status: str
    watchdog_verdict: str | None
    verified_doc_id: str | None
    verified_xbrl_tag: str | None
    target_date: str | None


class WarRoomWatchdogCounts(BaseModel):
    total: int
    open: int
    fulfilled: int
    broken: int


class WarRoomWatchdog(BaseModel):
    commitments: list[WarRoomWatchdogCommitment]
    counts: WarRoomWatchdogCounts


class WarRoomProgrammeAssessment(BaseModel):
    assessment_id: str
    expectation_id: str
    programme_id: str
    status: str
    source_kind: str
    observed_value: str | None
    assessed_at: str


class WarRoomVoiceAssessment(BaseModel):
    assessment_id: str
    objective_id: str
    engagement_id: str
    assessment_date: str
    influence_level: int
    validation_required: bool
    validation_status: str
    assessed_by: str
    validator_name: str | None


class WarRoomBarrierCell(BaseModel):
    code: str
    sector: str
    region: str
    category: str
    criterion: str
    rating: str
    confidence: str
    last_verified: str | None


class WarRoomSectorBarriers(BaseModel):
    sector: str | None
    barriers: list[WarRoomBarrierCell]


class WarRoomVote(BaseModel):
    decision_id: str
    meeting_date: str | None
    item_number: str | None
    description: str | None
    vote: str
    against_management: bool | None
    linked_objective_ids: list[str]


class WarRoom(BaseModel):
    company_uuid: str
    issuer_name: str
    sector: str | None
    country: str | None
    identifiers: dict[str, str]
    programmes: list[WarRoomProgrammeChip]
    engagements: list[WarRoomEngagement]
    objectives: list[WarRoomObjective]
    watchdog: WarRoomWatchdog
    programme_assessments: list[WarRoomProgrammeAssessment]
    voice_assessments: list[WarRoomVoiceAssessment]
    sector_barriers: WarRoomSectorBarriers
    votes: list[WarRoomVote]


class WarRoomHistoryItem(BaseModel):
    id: str
    kind: str
    occurred_at: str | None
    summary: str | None
    actor: str | None


class WarRoomIssuerHistory(BaseModel):
    items: list[WarRoomHistoryItem]
