"""Project registry (D1): `climate_transition` is created on first read and always listed."""

from __future__ import annotations

import uuid
from typing import Literal

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from arp.db.postgres_models import AssessmentProjectModel
from arp.domains.transition.store import NotFound, tx

Theme = Literal["climate_transition", "nature_tnfd", "custom"]
FLAGSHIP = "climate_transition"


def _row(p: AssessmentProjectModel) -> dict:
    return {"project_id": p.project_id, "name": p.name, "theme": p.theme, "created_by": p.created_by}


def _ensure_flagship(session) -> None:
    session.execute(
        insert(AssessmentProjectModel)
        .values(project_id=FLAGSHIP, name="Climate Transition (ACT / IEA)", theme=FLAGSHIP)
        .on_conflict_do_nothing(index_elements=["project_id"])
    )


def list_projects() -> list[dict]:
    with tx() as session:
        _ensure_flagship(session)
        rows = session.scalars(select(AssessmentProjectModel).order_by(AssessmentProjectModel.created_at))
        return [_row(p) for p in rows]


def create_project(name: str, theme: Theme, by: str) -> dict:
    with tx() as session:
        project = AssessmentProjectModel(project_id=f"prj_{uuid.uuid4().hex[:12]}", name=name, theme=theme, created_by=by)
        session.add(project)
        session.flush()
        return _row(project)


def get_project(project_id: str) -> dict:
    with tx() as session:
        if project_id == FLAGSHIP:
            _ensure_flagship(session)
        project = session.get(AssessmentProjectModel, project_id)
        if project is None:
            raise NotFound(f"unknown project {project_id}")
        return _row(project)
