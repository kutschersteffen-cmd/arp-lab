"""Registers an extracted field. Its own module (not `fields.py`, which needs the database session) so that
`arp.db.observations` can use it without pulling the session into the import cycle with `arp.db.companies`."""

from __future__ import annotations

import re

from sqlalchemy.orm import Session

from arp.db import models as m

_EXTRACTED_ID = re.compile(r"[a-z][a-z0-9_]*|theme:[^:\s]+|vote:[^:\s]+:[^:\s]+")


def ensure_extracted_field(session: Session, field_id: str, definition: m.FieldDefinition) -> None:
    """Inserts the `Field` and this definition version if missing; a version that exists is left as is."""
    field = session.get(m.Field, field_id)
    if field is None:
        if not _EXTRACTED_ID.fullmatch(field_id):
            raise ValueError(f"invalid field_id {field_id!r}")
        session.add(m.Field(field_id=field_id, kind=m.FieldKind.EXTRACTED))
        session.flush()
    elif field.retired_at is not None:
        raise ValueError(f"field {field_id!r} is retired")
    elif field.kind != m.FieldKind.EXTRACTED:
        raise ValueError(f"field {field_id!r} is not an extracted field")
    if session.get(m.FieldDefinition, (field_id, definition.version)) is None:
        definition.field_id = field_id
        session.add(definition)
        session.flush()
