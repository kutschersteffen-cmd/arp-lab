"""ORM models for Agent explorations, the Agent Board (`agent_explorations`, `agent_board_blocks`,
`agent_board_versions`) and the sandbox execution tokens (`sandbox_executions`, `sandbox_execution_calls`), and
the multi-turn loop's `agent_artifacts`."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import BigInteger, DateTime, ForeignKey, Index, Integer, Numeric, Text, Uuid, func
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column

from arp.db.postgres_models import Base


class AgentExploration(Base):
    __tablename__ = "agent_explorations"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    question: Mapped[str] = mapped_column(Text)
    code: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text)  # done | failed | timeout
    result: Mapped[object | None] = mapped_column(JSONB(none_as_null=True), nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    tool_calls: Mapped[list] = mapped_column(JSONB)  # [{capability_id, args, result_bytes}]
    model: Mapped[str | None] = mapped_column(Text, nullable=True)
    cost_usd: Mapped[Decimal] = mapped_column(Numeric, default=0, server_default="0")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    accepted_by: Mapped[str | None] = mapped_column(Text, nullable=True)
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    source_ask_id: Mapped[str | None] = mapped_column(Text, ForeignKey("agent_asks.id"), nullable=True)  # Phase 7, D11
    miniapp_html: Mapped[str | None] = mapped_column(Text, nullable=True)  # Phase 5: written by "Show as mini-app"
    miniapp_asks: Mapped[list | None] = mapped_column(JSONB(none_as_null=True), nullable=True)  # its follow-up questions
    # spec hardened-execution-sandbox Slice 3: the multi-turn loop (null on single-turn explorations)
    final_artifact_id: Mapped[str | None] = mapped_column(
        Text, ForeignKey("agent_artifacts.artifact_id", use_alter=True, name="fk_agent_explorations_final_artifact_id"),
        nullable=True)
    turns_json: Mapped[list | None] = mapped_column(JSONB(none_as_null=True), nullable=True)
    narrative: Mapped[str | None] = mapped_column(Text, nullable=True)
    narrative_unverified: Mapped[list | None] = mapped_column(JSONB(none_as_null=True), nullable=True)
    breach: Mapped[str | None] = mapped_column(Text, nullable=True)


class AgentArtifact(Base):
    """One multi-turn exploration turn's full output (spec hardened-execution-sandbox Phase 3.1); never updated."""

    __tablename__ = "agent_artifacts"

    artifact_id: Mapped[str] = mapped_column(Text, primary_key=True)  # art_<uuid4>
    exploration_id: Mapped[UUID | None] = mapped_column(
        Uuid, ForeignKey("agent_explorations.id", ondelete="CASCADE"), nullable=True, index=True)
    turn_index: Mapped[int] = mapped_column(Integer)
    sandbox_tier: Mapped[str] = mapped_column(Text)  # python; js on rows stored before spec agent-catalog-python-code-mode
    kind: Mapped[str] = mapped_column(Text)  # table | json | chart_spec
    payload_json: Mapped[object] = mapped_column(JSONB)
    summary_json: Mapped[object] = mapped_column(JSONB)
    provenance_json: Mapped[object] = mapped_column(JSONB)
    row_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    byte_size: Mapped[int] = mapped_column(Integer)
    created_by: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class AgentBoardBlock(Base):
    __tablename__ = "agent_board_blocks"
    __table_args__ = (Index("ix_agent_board_blocks_board", "thread_kind", "thread_id", "position"),)

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    thread_kind: Mapped[str] = mapped_column(Text)  # plan | exploration
    thread_id: Mapped[str] = mapped_column(Text)
    position: Mapped[int] = mapped_column(Integer)
    kind: Mapped[str] = mapped_column(Text)  # note | table | chart | flow
    title: Mapped[str] = mapped_column(Text)
    source: Mapped[object] = mapped_column(JSONB)
    version: Mapped[int] = mapped_column(Integer)
    origin: Mapped[str] = mapped_column(Text)  # person | agent
    unverified: Mapped[list] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class AgentBoardVersion(Base):
    __tablename__ = "agent_board_versions"

    block_id: Mapped[str] = mapped_column(Text, primary_key=True)
    version: Mapped[int] = mapped_column(Integer, primary_key=True)
    kind: Mapped[str] = mapped_column(Text)
    title: Mapped[str] = mapped_column(Text)
    source: Mapped[object] = mapped_column(JSONB)
    origin: Mapped[str] = mapped_column(Text)
    unverified: Mapped[list] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class SandboxExecution(Base):
    """One exploration's tool token, keyed by its SHA-256 (spec agent-semantic-layer-ontology D16): shared by every
    API process, so any of them can serve the sandbox's tool calls. `call_count` is raised atomically per call."""

    __tablename__ = "sandbox_executions"

    token_sha256: Mapped[str] = mapped_column(Text, primary_key=True)
    principal_json: Mapped[dict] = mapped_column(JSONB)
    capabilities: Mapped[list[str]] = mapped_column(ARRAY(Text))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    call_count: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    breach: Mapped[str | None] = mapped_column(Text, nullable=True)
    released_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    # hardened-execution-sandbox Slice 3: a multi-turn turn's exploration (its session budget) and its own call cap
    exploration_id: Mapped[UUID | None] = mapped_column(Uuid, nullable=True, index=True)
    call_limit: Mapped[int | None] = mapped_column(Integer, nullable=True)  # null: CALL_LIMIT


class SandboxExecutionCall(Base):
    """One capability call of an execution, appended by `reserve_call` (no JSONB array to race on)."""

    __tablename__ = "sandbox_execution_calls"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    token_sha256: Mapped[str] = mapped_column(
        Text, ForeignKey("sandbox_executions.token_sha256", ondelete="CASCADE"), index=True)
    capability_id: Mapped[str] = mapped_column(Text)
    args: Mapped[object | None] = mapped_column(JSONB(none_as_null=True), nullable=True)
    result_bytes: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
