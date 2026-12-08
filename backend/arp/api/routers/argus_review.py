"""The run review of an Argus run: values sorted into clean, to look at and not reported."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException

from arp.api.auth import current_user, require_role
from arp.api.deps import get_run_store, settings_dep
from arp.argus.run_review import RunReview, read_review, start_review
from arp.config import Settings
from arp.core.safe_path import UnsafeIdentifierError
from arp.schemas.common import RunManifest
from arp.storage.run_store import RunStore

router = APIRouter(prefix="/api/argus", tags=["argus"])


def _extraction_run(run_store: RunStore, run_id: str) -> RunManifest:
    try:
        manifest = run_store.load_manifest(run_id)
    except UnsafeIdentifierError:
        manifest = None
    if manifest is None or manifest.run_type != "extraction":
        raise HTTPException(404, "Run not found")
    return manifest


@router.get("/runs/{run_id}/review", dependencies=[Depends(current_user)])
def get_run_review(run_id: str, run_store: RunStore = Depends(get_run_store)) -> RunReview:
    _extraction_run(run_store, run_id)
    return read_review(run_store, run_id)


@router.post("/runs/{run_id}/review", status_code=202, dependencies=[Depends(require_role("analyst"))])
def post_run_review(
    run_id: str, run_store: RunStore = Depends(get_run_store), settings: Settings = Depends(settings_dep),
) -> RunReview:
    """Starts the review in the background; read it with GET until its `status` is `done`."""
    if _extraction_run(run_store, run_id).status in ("pending", "running"):
        raise HTTPException(409, "The run has not finished.")
    start_review(run_store, run_id, settings)
    return read_review(run_store, run_id)
