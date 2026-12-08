"""The capability catalog over HTTP: every function an agent may call (spec agent-panel-code-mode)."""
from __future__ import annotations

from typing import Any, Literal, get_args

from fastapi import APIRouter
from pydantic import BaseModel

from arp.platform.agent.catalog import Lane, catalog

router = APIRouter(prefix="/api/capabilities", tags=["capabilities"])


class CapabilityOut(BaseModel):
    id: str
    summary: str
    domain: str
    effect: Literal["read", "propose", "run"]
    lane: Lane
    input_schema: dict[str, Any]


@router.get("", response_model=list[CapabilityOut])
def list_capabilities() -> list[CapabilityOut]:
    """Sandbox lane first, then plan lane, then router lane, each sorted by id; `input_schema` is the input model's JSON schema."""
    ordered = sorted(catalog(), key=lambda c: (get_args(Lane).index(c.lane), c.id))
    return [CapabilityOut(id=c.id, summary=c.summary, domain=c.domain, effect=c.effect, lane=c.lane,
                          input_schema=c.input_model.model_json_schema()) for c in ordered]
