"""Ratings API (specs rating-builder and rating-builder-2): named, versioned scorecards over Argus fields. Reads,
`preview` and `what-if` (they store nothing) need any signed-in user, saving a version or proposing an override role
`analyst`, `.../ratify`, approving or removing an override role `approver`. Domain errors map to their status in
arp/api/main.py."""

from __future__ import annotations

from fastapi import APIRouter, Body, Depends, Response

from arp.api.auth import Principal, require_role
from arp.domains.transition import public as transition

router = APIRouter(prefix="/api/ratings", tags=["ratings"])
ratings = transition.ratings
analyst, approver = require_role("analyst"), require_role("approver")


@router.get("/fields")
def list_fields() -> list[dict]:
    return ratings.fields()


@router.post("/preview")
def preview(body: dict = Body(...)) -> dict:
    return ratings.preview(body)


@router.post("", status_code=201)
def create(body: dict = Body(...), user: Principal = Depends(analyst)) -> dict:
    return ratings.create(body, user.user_id)


@router.get("/by-company/{issuer_ref}")
def by_company(issuer_ref: str) -> list[dict]:
    return ratings.by_company(issuer_ref)


@router.get("")
def list_ratings() -> list[dict]:
    return ratings.list_ratings()


@router.get("/{rating_id}")
def get(rating_id: str) -> dict:
    return ratings.get(rating_id)


@router.post("/{rating_id}/versions", status_code=201)
def new_version(rating_id: str, body: dict | None = Body(None), user: Principal = Depends(analyst)) -> dict:
    return ratings.new_version(rating_id, body, user.user_id)


@router.put("/{rating_id}/versions/{version}")
def update_version(rating_id: str, version: int, body: dict = Body(...), user: Principal = Depends(analyst)) -> dict:
    return ratings.update_version(rating_id, version, body, user.user_id)


@router.post("/{rating_id}/versions/{version}/ratify")
def ratify(rating_id: str, version: int, user: Principal = Depends(approver)) -> dict:
    return ratings.ratify(rating_id, version, user.user_id)


@router.get("/{rating_id}/versions/{version}/results")
def results(rating_id: str, version: int) -> dict:
    return ratings.results(rating_id, version)


@router.get("/{rating_id}/versions/{version}/results.csv")
def results_csv(rating_id: str, version: int) -> Response:
    headers = {"Content-Disposition": f'attachment; filename="{rating_id}-v{version}.csv"'}
    return Response(ratings.results_csv(rating_id, version), media_type="text/csv", headers=headers)


@router.post("/{rating_id}/versions/{version}/what-if")
def what_if(rating_id: str, version: int, body: dict = Body(...)) -> dict:
    return ratings.what_if(rating_id, version, body)


@router.get("/{rating_id}/versions/{version}/diff")
def diff(rating_id: str, version: int, against: int) -> dict:
    return ratings.diff(rating_id, version, against)


@router.post("/{rating_id}/versions/{version}/overrides", status_code=201)
def propose_override(rating_id: str, version: int, body: dict = Body(...), user: Principal = Depends(analyst)) -> dict:
    return ratings.propose_override(rating_id, version, body, user.user_id)


@router.post("/{rating_id}/versions/{version}/overrides/{issuer_ref}/approve")
def approve_override(rating_id: str, version: int, issuer_ref: str, user: Principal = Depends(approver)) -> dict:
    return ratings.approve_override(rating_id, version, issuer_ref, user.user_id)


@router.delete("/{rating_id}/versions/{version}/overrides/{issuer_ref}", status_code=204)
def remove_override(rating_id: str, version: int, issuer_ref: str, user: Principal = Depends(approver)) -> Response:
    ratings.remove_override(rating_id, version, issuer_ref)
    return Response(status_code=204)
