from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from arp.api.auth import Principal, current_user
from arp.api.deps import get_engagement_store, get_stream_store
from arp.config import get_settings
from arp.schemas.engagement import IssueSeverity, TriggerSource
from arp.stewardship import monitoring
from arp.stewardship.config_store import PolicyStore, StreamStore
from arp.stewardship.sample import load_sample
from arp.stewardship.trigger_store import TriggerStore, trigger_id
from arp.storage.postgres_engagement_store import PostgresEngagementStore as EngagementStore

router = APIRouter(prefix="/api/stewardship", tags=["stewardship"])


# --- Monitoring triggers ---


@router.get("/studio/monitoring/triggers")
def monitoring_triggers(
    streams: StreamStore = Depends(get_stream_store),
    engagements: EngagementStore = Depends(get_engagement_store),
) -> dict:
    """Triggers raised by the active monitoring rules on company data, matched to open engagements."""
    sample, records = load_sample(), engagements.list_all()
    return {"triggers": monitoring.evaluate(PolicyStore(streams.root).active("monitoring_rules"), sample, records)}


@router.get("/triggers")
def list_stored_triggers(
    status: Literal["open", "acknowledged", "resolved"] | None = None,
    streams: StreamStore = Depends(get_stream_store),
) -> dict:
    store = TriggerStore(streams.root, dsn=get_settings().postgres_dsn)
    names = store.companies()
    return {"triggers": [{**t.model_dump(), "company": names.get(t.trigger_id, "")} for t in store.list_triggers(status)]}


class TriggerTransitionRequest(BaseModel):
    status: Literal["open", "acknowledged", "resolved"]
    decided_by: str
    reason: str = ""


@router.post("/triggers/{trigger_id}/transition")
def post_trigger_transition(
    trigger_id: str,
    body: TriggerTransitionRequest,
    streams: StreamStore = Depends(get_stream_store),
) -> dict:
    try:
        return TriggerStore(streams.root, dsn=get_settings().postgres_dsn).transition(
            trigger_id, body.status, body.decided_by, body.reason
        ).model_dump()
    except KeyError as exc:
        raise HTTPException(404, "Unknown trigger") from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


class OpenFromTriggerRequest(BaseModel):
    issuer_id: str
    rule: str


@router.post("/monitoring/open-engagement")
def open_engagement_from_trigger(
    body: OpenFromTriggerRequest,
    streams: StreamStore = Depends(get_stream_store),
    engagements: EngagementStore = Depends(get_engagement_store),
    principal: Principal = Depends(current_user),
) -> dict:
    """Opens an engagement for a trigger the active rules raise, or one a monthly run stored. The theme and
    severity come from the rule, not the request."""
    sample = load_sample()
    records = engagements.list_all()
    triggers = monitoring.evaluate(PolicyStore(streams.root).active("monitoring_rules"), sample, records)
    trigger = next((t for t in triggers if t["issuer_id"] == body.issuer_id and t["rule"] == body.rule), None)
    if trigger is None and (
        stored := TriggerStore(streams.root, dsn=get_settings().postgres_dsn).stored_trigger(
            trigger_id(body.issuer_id, body.rule)
        )
    ):
        trigger = {**stored, "engagement_id": monitoring.open_engagements(records).get((stored["issuer_id"], stored["theme"]))}
    if trigger is None:
        raise HTTPException(404, "No active monitoring rule or monthly run raised such a trigger")
    if trigger["engagement_id"] is not None:
        raise HTTPException(409, f"Already attached to engagement {trigger['engagement_id']}")
    _, issue = engagements.open_issue(
        trigger["issuer_id"],
        trigger["company"],
        theme=trigger["theme"],
        severity=IssueSeverity(trigger["severity"]),
        source=TriggerSource.MONITORING_RULE,
        source_detail=f"{trigger['rule']}: {trigger['reason']} (opened by {principal.name})",
        sector=trigger["sector"],
    )
    return {"issue_id": issue.issue_id, "trigger": {**trigger, "engagement_id": issue.issue_id}}
