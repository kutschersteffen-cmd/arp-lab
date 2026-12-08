from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from arp.api.auth import Principal, current_user
from arp.api.deps import get_stream_store
from arp.stewardship.config_store import PolicyStore, StreamStore
from arp.stewardship.sample import load_sample
from arp.stewardship.universe import HouseUniverseSetting

router = APIRouter(prefix="/api/stewardship", tags=["stewardship"])


# --- Versioned house configs (priority_weights, phrase_blocklist, monitoring_rules) ---


def _store(streams: StreamStore, policy_id: str) -> PolicyStore:
    store = PolicyStore(streams.root)
    try:
        store.versions(policy_id)
    except KeyError as exc:
        raise HTTPException(404, "Unknown policy") from exc
    return store


@router.get("/policies/{policy_id}")
def get_policy(policy_id: str, streams: StreamStore = Depends(get_stream_store)) -> dict:
    store = _store(streams, policy_id)
    active = store.active_version(policy_id)
    return {
        "policy_id": policy_id,
        "active_version": active,
        "active": store.content(policy_id, active),
        "versions": store.versions(policy_id),
        "activations": store.activations(policy_id),
    }


@router.get("/policies/{policy_id}/versions/{version}")
def get_policy_version(policy_id: str, version: int, streams: StreamStore = Depends(get_stream_store)) -> dict:
    try:
        return _store(streams, policy_id).content(policy_id, version)
    except KeyError as exc:
        raise HTTPException(404, "Unknown version") from exc


class SavePolicyRequest(BaseModel):
    content: dict
    note: str = ""


@router.post("/policies/{policy_id}/versions")
def save_policy_version(
    policy_id: str,
    body: SavePolicyRequest,
    streams: StreamStore = Depends(get_stream_store),
    principal: Principal = Depends(current_user),
) -> dict:
    store = _store(streams, policy_id)
    try:
        version = store.save(policy_id, body.content, body.note, principal.user_id, load_sample())
    except (ValueError, KeyError) as exc:
        raise HTTPException(422, str(exc)) from exc
    return {"version": version}


class ActivateRequest(BaseModel):
    version: int


@router.post("/policies/{policy_id}/activate")
def activate_policy_version(
    policy_id: str,
    body: ActivateRequest,
    streams: StreamStore = Depends(get_stream_store),
    principal: Principal = Depends(current_user),
) -> dict:
    store = _store(streams, policy_id)
    try:
        return store.activate(policy_id, body.version, principal.user_id)
    except (ValueError, KeyError) as exc:
        raise HTTPException(422, str(exc)) from exc


# --- House universe ---


class UniverseRequest(BaseModel):
    source: Literal["sample", "portfolio"]


@router.get("/universe")
def get_universe(streams: StreamStore = Depends(get_stream_store)) -> dict:
    """Which companies the house program covers, and how many each source has."""
    sample = load_sample(votes=[], alerts=[])
    return {**HouseUniverseSetting(streams.root).get(), "issuers": len(sample["issuers"]), "note": sample.get("note")}


@router.put("/universe")
def put_universe(
    body: UniverseRequest, streams: StreamStore = Depends(get_stream_store), principal: Principal = Depends(current_user)
) -> dict:
    try:
        HouseUniverseSetting(streams.root).set(body.source, principal.name)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return get_universe(streams)
