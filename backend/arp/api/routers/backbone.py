"""Classification backbone API (spec classification-backbone, slice 1): one official code with its parent, children and
links. Read-only; the router needs a logged-in user (`authorize`)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from arp.api.deps import settings_dep
from arp.config import Settings
from arp.db.session import require_dsn, transaction
from arp.domains.data_hub import public as data_hub

router = APIRouter(prefix="/api/backbone", tags=["backbone"])


class CodeRef(BaseModel):
    code: str
    label: str


class LinkedCode(BaseModel):
    kind: str
    scheme: str
    code: str
    label: str


class BackboneCode(BaseModel):
    scheme: str
    code: str
    label: str
    level: int
    parent: CodeRef | None
    children: list[CodeRef]
    links: list[LinkedCode]


@router.get("/{scheme}/{code:path}", response_model=BackboneCode)
def read_code(scheme: str, code: str, settings: Settings = Depends(settings_dep)) -> BackboneCode:
    with transaction(require_dsn(settings)) as session:
        found = data_hub.lookup_backbone_code(session, scheme, code)
    if found is None:
        raise HTTPException(404, "unknown code")
    return BackboneCode.model_validate(found, from_attributes=True)
