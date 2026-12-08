"""Asking the Argus extraction for a few fields of a released schema (spec central-evidence-pipeline, slice 7)."""

from __future__ import annotations

from arp.config import Settings
from arp.extraction.pipeline import _extract_company
from arp.ingestion.registry import DocumentSourceRegistry
from arp.platform.llm.base import LLMClient, LLMUsage
from arp.schemas.common import CompanyRef, SourceDocument
from arp.schemas.datapoints import DataPointSchema, ExtractedField


async def request_fields(
    company: CompanyRef,
    schema: DataPointSchema,
    field_ids: list[str],
    *,
    documents: list[SourceDocument],
    registry: DocumentSourceRegistry,
    llm: LLMClient,
    verifier_llm: LLMClient | None = None,
    settings: Settings,
) -> tuple[dict[str, ExtractedField | None], LLMUsage]:
    """The same Extractor -> independent Verifier -> programmatic grounding check the Extraction Engine runs for every
    other data point, over only `field_ids` of the schema. The subset keeps the schema's id, version and release flag,
    so every citation names the released schema. The first extracted field per id, `None` when there is none."""
    subset = schema.model_copy(update={"fields": [f for f in schema.fields if f.field_id in field_ids]})
    result = await _extract_company(
        company, subset, registry=registry, llm=llm, verifier_llm=verifier_llm, settings=settings, documents=documents
    )
    first: dict[str, ExtractedField] = {}
    for f in result.record.fields:
        first.setdefault(f.field_id, f)
    return {fid: first.get(fid) for fid in field_ids}, result.usage
