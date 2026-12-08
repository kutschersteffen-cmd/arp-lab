"""Section-map learning (spec central-evidence-pipeline, slice 6): a confirmed value remembers the kind of section
(`role`) its citation sat in, so the next company's search for the same field looks in such sections first."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from arp.db.models import ValueCitation
from arp.db.postgres_models import DocumentChunkModel, DocumentSectionModel, SectionHitModel


def learn_sections(session: Session, observation_id: int, field_id: str) -> None:
    """One `section_hits` row for each citation of the observation that starts inside an indexed section of its document.
    Called when the observation's value becomes an accepted fact; a second call for the same observation adds nothing."""
    s, c = DocumentSectionModel, DocumentChunkModel
    cited = session.scalars(select(ValueCitation).where(
        ValueCitation.observation_id == observation_id, ValueCitation.char_start.is_not(None)))
    seen = set(session.scalars(select(SectionHitModel.section_id).where(SectionHitModel.observation_id == observation_id)))
    for cite in cited:
        version = _parser_version(session, cite)
        if version is None:
            continue
        found = session.execute(
            select(s.section_id, s.role, c.doc_type).join(c, c.section_id == s.section_id)
            .where(c.doc_id == cite.doc_id, s.parser_version == version,
                   s.char_start <= cite.char_start, cite.char_start < s.char_end).limit(1)).first()
        if found is None or found.section_id in seen:
            continue
        seen.add(found.section_id)
        session.add(SectionHitModel(field_id=field_id, doc_type=found.doc_type, role=found.role, doc_id=cite.doc_id,
                                    section_id=found.section_id, observation_id=observation_id))


def _parser_version(session: Session, cite: ValueCitation) -> str | None:
    """The parser version whose text the citation's offsets refer to: the one of the chunk it was grounded on, else the
    document's only one. A document indexed under two versions and a citation without a chunk is ambiguous: None."""
    c = DocumentChunkModel
    if cite.passage_id:
        version = session.scalar(select(c.parser_version).where(c.chunk_id == cite.passage_id, c.doc_id == cite.doc_id))
        if version is not None:
            return version
    versions = session.scalars(select(c.parser_version).where(c.doc_id == cite.doc_id).distinct().limit(2)).all()
    return versions[0] if len(versions) == 1 else None
