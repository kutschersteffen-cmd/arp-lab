"""Argus settings profiles: list, create, change, make default, delete (spec `argus-target-state`, slice 8)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Response

from arp.api.auth import current_user, require_role
from arp.api.deps import settings_dep
from arp.argus.profiles import (
    DefaultProfile,
    Profile,
    ProfileCreate,
    ProfileExists,
    ProfileList,
    ProfileMissing,
    ProfileStore,
    ProfileUpdate,
)
from arp.config import Settings
from arp.db.session import require_dsn

router = APIRouter(prefix="/api/argus/profiles", tags=["argus"])


def profile_store(settings: Settings = Depends(settings_dep)) -> ProfileStore:
    return ProfileStore(require_dsn(settings))


@router.get("", dependencies=[Depends(current_user)])
def list_profiles(store: ProfileStore = Depends(profile_store)) -> ProfileList:
    return ProfileList(profiles=store.list())


@router.post("", status_code=201, dependencies=[Depends(require_role("analyst"))])
def create_profile(req: ProfileCreate, store: ProfileStore = Depends(profile_store)) -> Profile:
    try:
        return store.create(req.name, req.settings)
    except ProfileExists:
        raise HTTPException(409, "A profile with this name exists.") from None


@router.put("/{name}", dependencies=[Depends(require_role("analyst"))])
def update_profile(name: str, req: ProfileUpdate, store: ProfileStore = Depends(profile_store)) -> Profile:
    try:
        return store.update(name, req.settings)
    except ProfileMissing:
        raise HTTPException(404, "Profile not found") from None


@router.put("/{name}/default", status_code=204, dependencies=[Depends(require_role("analyst"))])
def make_default(name: str, store: ProfileStore = Depends(profile_store)) -> Response:
    try:
        store.make_default(name)
    except ProfileMissing:
        raise HTTPException(404, "Profile not found") from None
    return Response(status_code=204)


@router.delete("/{name}", status_code=204, dependencies=[Depends(require_role("analyst"))])
def delete_profile(name: str, store: ProfileStore = Depends(profile_store)) -> Response:
    try:
        store.delete(name)
    except ProfileMissing:
        raise HTTPException(404, "Profile not found") from None
    except DefaultProfile:
        raise HTTPException(409, "The default profile cannot be deleted. Make another profile the default first.") from None
    return Response(status_code=204)
