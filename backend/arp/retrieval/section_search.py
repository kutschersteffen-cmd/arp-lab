"""Full-text search over the stored document chunks (spec agent-strata-reads, D1): the `search_sections` read.

No model call: `websearch_to_tsquery` over `document_chunks.tsv`, newest chunker version only."""

from __future__ import annotations

from pydantic import BaseModel, Field
from sqlalchemy import Numeric, cast, func, select
from sqlalchemy.dialects.postgresql import REGCONFIG
from sqlalchemy.orm import Session

from arp.config import get_settings
from arp.db.companies import company_for, lookup
from arp.db.postgres_models import DocumentChunkModel as Chunk
from arp.db.postgres_models import DocumentSectionModel as Section
from arp.db.session import transaction
from arp.platform.semantic.query_engine import check_company_ids, split_company_id
from arp.retrieval.sections import CHUNKER_VERSION
from arp.schemas.common import DocType

MAX_COMPANIES = 50
MAX_LIMIT = 50


class SearchSectionsRequest(BaseModel):
    query: str = Field(min_length=1, max_length=200, description="Web-search syntax: quotes, OR, -word.")
    company_ids: list[str] | None = Field(None, max_length=MAX_COMPANIES,
                                          description="Company UUIDs or typed ids (ISIN:...); null or [] = all.")
    doc_types: list[DocType] | None = Field(None, description="Only these document types; null or [] = all.")
    limit: int = Field(10, ge=1, le=MAX_LIMIT)


class SectionHit(BaseModel):
    chunk_id: str
    doc_id: str
    company_id: str
    doc_type: str
    section_id: str
    heading: str
    heading_path: list[str]
    page: int
    text: str = Field(description="The chunk, not the whole section.")
    rank: float


class SearchSectionsResponse(BaseModel):
    hits: list[SectionHit]
    unmapped_ids: list[str] = Field(description="Requested company ids that name no company; they match nothing.")


def _canonical(s: Session, raw: str) -> str | None:
    scheme, value = split_company_id(raw)
    found = company_for(s, issuer_key=value, issuer_scheme="INTERNAL") if scheme is None else lookup(s, scheme, value)
    return None if found is None else str(found)


def search_sections(req: SearchSectionsRequest) -> SearchSectionsResponse:
    check_company_ids(req.company_ids or [])
    with transaction(get_settings().postgres_dsn) as s:
        unmapped: list[str] = []
        company_filter: list[str] | None = None
        if req.company_ids:
            resolved = {raw: _canonical(s, raw) for raw in req.company_ids}
            unmapped = [raw for raw, cid in resolved.items() if cid is None]
            company_filter = [cid for cid in resolved.values() if cid is not None]
            if not company_filter:
                return SearchSectionsResponse(hits=[], unmapped_ids=unmapped)
        query = func.websearch_to_tsquery(cast("simple", REGCONFIG), req.query)
        rank = func.round(cast(func.ts_rank_cd(Chunk.tsv, query), Numeric), 6)
        stmt = (select(Chunk, Section.heading, Section.heading_path, rank.label("rank"))
                .join(Section, Section.section_id == Chunk.section_id)
                .where(Chunk.chunker_version == CHUNKER_VERSION, Chunk.tsv.op("@@")(query)))
        if company_filter is not None:
            stmt = stmt.where(Chunk.company_id.in_(company_filter))
        if req.doc_types:
            stmt = stmt.where(Chunk.doc_type.in_([str(t) for t in req.doc_types]))
        rows = s.execute(stmt.order_by(rank.desc(), Chunk.chunk_id).limit(req.limit)).all()
        hits = [SectionHit(chunk_id=c.chunk_id, doc_id=c.doc_id, company_id=c.company_id, doc_type=c.doc_type,
                           section_id=c.section_id, heading=heading, heading_path=path, page=c.page, text=c.text,
                           rank=float(r))
                for c, heading, path, r in rows]
    return SearchSectionsResponse(hits=hits, unmapped_ids=unmapped)
