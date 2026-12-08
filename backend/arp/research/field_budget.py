"""A run's field-request budget (spec central-evidence-pipeline slice 7): which metrics the screening phase left
unresolved, which of them the budget pays for, and the requests themselves."""

from __future__ import annotations

import logging
import time
from collections.abc import Callable

from arp.config import Settings
from arp.domains.argus.public import request_fields
from arp.ingestion.registry import DocumentSourceRegistry
from arp.job_runtime.step_tally import on_company, record_step
from arp.platform.cost_tracker import combine_usage, estimate_cost_usd
from arp.platform.llm.base import LLMClient
from arp.research.match_graph import revenue_settles
from arp.research.revenue_exposure.resolver import to_exposure
from arp.research.taxonomy_schema import field_id_for
from arp.schemas.common import CompanyRef
from arp.schemas.datapoints import DataPointSchema
from arp.schemas.revenue_exposure import MetricExposure
from arp.schemas.thematic import CompanyMatch, ThemeDefinition

logger = logging.getLogger(__name__)

METRICS = ("revenue", "capex", "opex", "rd")  # the order the budget is spent in, after (company_id, activity order)


def _has_field(schema: DataPointSchema, activity_id: str, metric: str) -> bool:
    fid = field_id_for(schema, activity_id, metric)
    return any(f.field_id == fid for f in schema.fields)


def _metric(match: CompanyMatch, metric: str) -> MetricExposure | None:
    """The metric of a match when its tier ran and judged the company sector-relevant, else None."""
    if metric == "rd":
        rd = match.rd_exposure
        return rd.rd_intensity if rd is not None and rd.sector_relevant else None
    revenue = match.revenue_exposure
    return getattr(revenue, metric) if revenue is not None and revenue.sector_relevant else None


def missing_fields(theme: ThemeDefinition, screenings: dict, schema: DataPointSchema) -> list[tuple[str, str, str]]:
    """(company_id, activity_id, metric) for every metric still `unresolved` after catalogue and XBRL that has a field in
    the schema, in the order the budget is spent."""
    order = {a.activity_id: i for i, a in enumerate(theme.activities)}
    found = [
        (m.company_id, m.activity_id, metric)
        for sc in screenings.values() for m in sc.matches for metric in METRICS
        if (e := _metric(m, metric)) is not None and e.source == "unresolved" and _has_field(schema, m.activity_id, metric)
    ]
    return sorted(found, key=lambda x: (x[0], order[x[1]], METRICS.index(x[2])))


def _with_metric(match: CompanyMatch, metric: str, exposure: MetricExposure) -> CompanyMatch:
    if metric == "rd":
        return match.model_copy(update={"rd_exposure": match.rd_exposure.model_copy(update={"rd_intensity": exposure})})
    return match.model_copy(update={"revenue_exposure": match.revenue_exposure.model_copy(update={metric: exposure})})


async def request_budgeted_fields(
    theme: ThemeDefinition, screenings: dict, schema: DataPointSchema, budget: int, companies: dict[str, CompanyRef], *,
    registry: DocumentSourceRegistry, llm: LLMClient, verifier_llm: LLMClient | None, settings: Settings,
    save: Callable[[object], None],
) -> set[tuple[str, str]]:
    """Spends `budget` requests on the missing fields, the first in order; the others become `budget_exhausted`. Updates
    `screenings` in place (and hands each changed one to `save`). Returns the pairs whose revenue the requests resolved."""
    missing = missing_fields(theme, screenings, schema)
    paid, unpaid = missing[:budget], missing[budget:]
    index = {(m.company_id, m.activity_id): (sc, i) for sc in screenings.values() for i, m in enumerate(sc.matches)}

    def put(company_id: str, activity_id: str, metric: str, exposure: MetricExposure) -> None:
        sc, i = index[(company_id, activity_id)]
        sc.matches[i] = _with_metric(sc.matches[i], metric, exposure)

    for company_id, activity_id, metric in unpaid:
        put(company_id, activity_id, metric, MetricExposure(source="budget_exhausted"))
    touched = {c for c, _, _ in unpaid}

    label = f"{schema.schema_id}:v{schema.version}"
    for company_id in sorted({c for c, _, _ in paid}):
        asked = [(a, m) for c, a, m in paid if c == company_id]
        field_ids = [field_id_for(schema, a, m) for a, m in asked]
        started = time.monotonic()
        with on_company(company_id):
            try:
                documents = await registry.fetch_all(companies[company_id])
                extracted, usage = await request_fields(
                    companies[company_id], schema, field_ids, documents=documents, registry=registry, llm=llm,
                    verifier_llm=verifier_llm, settings=settings)
                exposures = [to_exposure(extracted[fid], label) for fid in field_ids]
            except Exception as exc:  # noqa: BLE001 -- one company's failed request must not end the whole run
                logger.warning("field request for %s failed: %s", company_id, exc)
                exposures = [MetricExposure(source="unresolved", notes=f"Field request failed: {exc}")] * len(field_ids)
                usage = None
            for _ in field_ids:  # one `field_request` per field in the run's step counts, also when it failed
                record_step("field_request", (time.monotonic() - started) / len(field_ids))
        for (activity_id, metric), exposure in zip(asked, exposures, strict=True):
            put(company_id, activity_id, metric, exposure)
        if usage is not None:
            sc = screenings[company_id]
            sc.usage = combine_usage(sc.usage, usage)
            sc.cost_usd += estimate_cost_usd(usage.model or settings.llm_model, usage)
        touched.add(company_id)
    for company_id in touched:
        save(screenings[company_id])
    resolved = set()
    for company_id, activity_id, _ in paid:
        sc, i = index[(company_id, activity_id)]
        if revenue_settles(sc.matches[i].revenue_exposure):
            resolved.add((company_id, activity_id))
    return resolved
