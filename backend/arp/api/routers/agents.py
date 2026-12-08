"""The agent register over HTTP: which agents ARP has, their model, capabilities and human gate (spec agent-register D3)."""
from __future__ import annotations

from fastapi import APIRouter
from pydantic import BaseModel

from arp.config import get_settings
from arp.platform.agent.agents import AgentSpec, HumanGate, agents
from arp.platform.agent.catalog import Capability, catalog

router = APIRouter(prefix="/api/agents", tags=["agents"])


class AgentOut(BaseModel):
    id: str
    name: str
    summary: str
    routes: list[str]
    model: str
    output_models: list[str]
    capabilities: list[str]
    human_gate: HumanGate | None


def _expand(spec: AgentSpec, caps: list[Capability]) -> list[str]:
    """Selectors become catalog ids: a lane's entries, or every read the turn router can run."""
    ids: set[str] = set()
    for item in spec.capabilities:
        if item.startswith("lane:"):
            ids.update(c.id for c in caps if c.lane == item.removeprefix("lane:"))
        elif item == "reads":
            ids.update(c.id for c in caps if c.effect == "read" and c.handler is not None)
        else:
            ids.add(item)
    return sorted(ids)


@router.get("", response_model=list[AgentOut])
def list_agents() -> list[AgentOut]:
    """Sorted by id; `model` is the setting's value now, so a changed `ARP_LLM_MODEL` shows after a restart."""
    settings, caps = get_settings(), catalog()
    return [AgentOut(id=a.id, name=a.name, summary=a.summary, routes=list(a.routes),
                     model=getattr(settings, a.model_setting), output_models=list(a.output_models),
                     capabilities=_expand(a, caps), human_gate=a.human_gate)
            for a in sorted(agents(), key=lambda a: a.id)]
