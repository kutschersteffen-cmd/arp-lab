"""Issuer War-Room routes (spec `stewardiq-issuer-war-room-design`): read-only, `viewer` through the router-level
`authorize` of `stewardship.py`."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response

from arp.api.deps import settings_dep
from arp.config import Settings
from arp.db.session import require_dsn, transaction
from arp.domains.stewardiq import war_room
from arp.domains.transition.public import barrier_scores, barrier_sectors
from arp.schemas.war_room import WarRoom, WarRoomIssuerHistory, WarRoomIssuerList

router = APIRouter(prefix="/api/stewardship", tags=["stewardship"])
# The orchestration that needs both domains lives here, not in either (CLAUDE.md "Keep features decoupled").
_BARRIERS = war_room.Barriers(sectors=barrier_sectors, scores=barrier_scores)


def _uuid(raw: str) -> uuid.UUID:
    try:
        return uuid.UUID(raw)
    except ValueError:
        raise HTTPException(422, "company_uuid must be a UUID") from None


def _run(settings: Settings, fn, *args):
    try:
        with transaction(require_dsn(settings)) as session:
            return fn(session, *args)
    except war_room.UnknownCompany as e:
        raise HTTPException(404, f"Unknown company {e}") from None


@router.get("/issuers", response_model=WarRoomIssuerList)
def list_issuers(q: str | None = None, settings: Settings = Depends(settings_dep)) -> dict:
    return {"issuers": _run(settings, war_room.issuers, q)}


@router.get("/issuers/{company_uuid}/warroom", response_model=WarRoom)
def get_war_room(company_uuid: str, settings: Settings = Depends(settings_dep)) -> dict:
    return _run(settings, war_room.war_room, _uuid(company_uuid), _BARRIERS)


@router.get("/issuers/{company_uuid}/history", response_model=WarRoomIssuerHistory)
def get_history(company_uuid: str, kind: str = "all", settings: Settings = Depends(settings_dep)) -> dict:
    cuuid = _uuid(company_uuid)
    if kind not in war_room.KINDS:
        raise HTTPException(422, "kind must be one of: " + ", ".join(war_room.KINDS))
    return {"items": _run(settings, war_room.history, cuuid, kind)}


@router.get("/issuers/{company_uuid}/brief", response_class=Response,
            responses={200: {"content": {"text/markdown": {}}}})
def get_brief(company_uuid: str, settings: Settings = Depends(settings_dep)) -> Response:
    md = _run(settings, war_room.brief, _uuid(company_uuid), _BARRIERS)
    return Response(content=md, media_type="text/markdown; charset=utf-8")
