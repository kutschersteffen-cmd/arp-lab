from __future__ import annotations

import json
import logging
import math
from collections.abc import Awaitable, Callable
from pathlib import Path

from pydantic import BaseModel

from arp.config import Settings
from arp.db.fields import SchemaRegistry
from arp.discovery.site_finder import build_web_search_client
from arp.ingestion.registry import DocumentSourceRegistry
from arp.job_runtime.batch_runner import BatchSinks, run_batch, run_company_batch
from arp.job_runtime.job_manager import JobManager
from arp.job_runtime.run_events import log_event
from arp.job_runtime.step_tally import tally_run
from arp.platform.cost_tracker import combine_usage, estimate_cost_usd
from arp.platform.llm.base import LLMClient, LLMUsage
from arp.research import prefilter
from arp.research.field_budget import request_budgeted_fields
from arp.research.funnel import funnel_query
from arp.research.funnel_thresholds import thresholds_for
from arp.research.indirect_exposure.company_mapper import company_nace_sectors, resolve_company_sector
from arp.research.indirect_exposure.factory import resolve_indirect_exposure_model
from arp.research.indirect_exposure.leontief import LeontiefModel
from arp.research.match_graph import match_company_activity
from arp.research.rd_exposure.resolver import RDResolverContext
from arp.research.revenue_exposure.catalogue import by_company as catalogue_by_company
from arp.research.revenue_exposure.catalogue import load_catalogue
from arp.research.revenue_exposure.resolver import RevenueResolverContext
from arp.research.risk_assessment import assess_risk
from arp.schemas.common import CompanyRef
from arp.schemas.datapoints import DataPointSchema
from arp.schemas.revenue_exposure import ActivityCatalogueMapping
from arp.schemas.review import sector_item_key
from arp.schemas.thematic import CompanyMatch, RiskAssessment, ThemeDefinition
from arp.storage.issuer_sectors import IssuerSectorStore, apply_master_all
from arp.storage.run_store import RunStore
from arp.storage.xbrl_store import XbrlStore
from arp.universe import load_company_universe

logger = logging.getLogger(__name__)


class CompanyMatchesResult:
    def __init__(
        self, matches: list[CompanyMatch], usage: LLMUsage, cost_usd: float,
        isic_code: str | None = None, isic_from_model: bool = False, risk: RiskAssessment | None = None,
    ) -> None:
        self.matches = matches
        self.usage = usage
        self.cost_usd = cost_usd
        self.isic_code = isic_code
        self.isic_from_model = isic_from_model
        self.risk = risk


class Screening(BaseModel):
    """What the screening phase learned about one company: every pair as it stands (a final match, or `not_assessed`
    where the pair would go to the debate), with the funnel score on the latter, and what it cost."""

    company_id: str
    matches: list[CompanyMatch]
    isic_code: str | None = None
    usage: LLMUsage = LLMUsage()
    cost_usd: float = 0.0

    @classmethod
    def of(cls, company_id: str, r: CompanyMatchesResult) -> Screening:
        return cls(company_id=company_id, matches=r.matches, isic_code=r.isic_code, usage=r.usage, cost_usd=r.cost_usd)


def _budget_rationale(budget: int) -> str:
    return f"Not checked in depth: deep-check budget of {budget} pairs used up."


def _kept_by_screen(screened: CompanyMatch, deep: set[tuple[str, str]], budget: int | None) -> CompanyMatch | None:
    """The match the deep phase keeps for a pair as it was screened; None for a pair that runs the graph again now
    (the debate, or a revenue figure a field request just found)."""
    if (screened.company_id, screened.activity_id) in deep:
        return None
    if screened.evidence_status != "not_assessed":
        return screened
    return screened.model_copy(update={"adjudicator_rationale": _budget_rationale(budget or 0)})


def _from_screen(screen: Screening, budget: int | None) -> CompanyMatchesResult:
    """A company with no pair left for the debate: its screen is its result."""
    matches = [_kept_by_screen(m, set(), budget) for m in screen.matches]
    return CompanyMatchesResult(
        matches, screen.usage, screen.cost_usd, isic_code=screen.isic_code, isic_from_model=screen.isic_code is not None)


def _with_screen_cost(result: CompanyMatchesResult, screen: Screening | None) -> CompanyMatchesResult:
    if screen is None:
        return result
    result.usage = combine_usage(screen.usage, result.usage)
    result.cost_usd += screen.cost_usd
    return result


def deep_check_pairs(
    theme: ThemeDefinition, screenings: dict[str, Screening], budget: int | None, resolved: set[tuple[str, str]] = frozenset(),
    density: prefilter.PairScores | None = None,
) -> set[tuple[str, str]]:
    """The first `budget` pairs still `not_assessed` after screening (all of them without a budget): best funnel
    `entail_positive` first, then `rerank_max`, then the prefilter `density` (highest first), then `company_id`, then the
    activity's place in the theme; a missing number sorts last. A pair in `resolved` (a field request settled its revenue)
    uses no budget."""
    order = {a.activity_id: i for i, a in enumerate(theme.activities)}
    pending = [m for sc in screenings.values() for m in sc.matches
               if m.evidence_status == "not_assessed" and (m.company_id, m.activity_id) not in resolved]

    def key(m: CompanyMatch):
        f = m.funnel
        entail = f.entail_positive if f else -math.inf
        rerank = f.rerank_max if f and f.rerank_max is not None else -math.inf
        return (-entail, -rerank, -(density or {}).get((m.company_id, m.activity_id), 0.0), m.company_id, order[m.activity_id])

    return {(m.company_id, m.activity_id) for m in sorted(pending, key=key)[:budget]}


def theme_review_items(company: CompanyRef, r: CompanyMatchesResult) -> list[tuple[str, dict]]:
    """Flagged activity matches, plus the company's sector when the model chose it:
    rules before models, so a model-chosen sector always goes to review. The `sector_code`
    item keeps its stored `isic_code` key, but the value is an EXIOBASE sector name."""
    rows = [(f"{company.company_id}:{m.activity_id}", m.model_dump(mode="json")) for m in r.matches if m.flagged_for_review]
    if r.isic_from_model:
        rows.append((sector_item_key(company.company_id), {
            "kind": "sector_code", "company_id": company.company_id, "name": company.name,
            "isic_code": r.isic_code, "source": "model",
        }))
    return rows


async def _match_company(
    company: CompanyRef,
    theme: ThemeDefinition,
    *,
    registry: DocumentSourceRegistry,
    llm: LLMClient,
    verifier_llm: LLMClient | None = None,
    settings: Settings,
    indirect_model: LeontiefModel | None = None,
    revenue_resolver: RevenueResolverContext | None = None,
    rd_resolver: RDResolverContext | None = None,
    schema: DataPointSchema | None = None,
    screen: Screening | None = None,
    deep: set[tuple[str, str]] | None = None,
    budget: int | None = None,
    screening: bool = False,
) -> CompanyMatchesResult:
    """One company's matches. Three ways to run it. Alone: every pair goes the whole way. With `screening`: the
    screening phase, where a pair that would go to the debate stops before it (`not_assessed`). With the company's
    `screen`: the deep phase, where the screen's final matches stand, the pairs in `deep` run the graph again (the
    debate) and the rest keep their screen, with the deep-check `budget`'s rationale when there is one."""
    deep = deep or set()
    if screen is not None and theme.kind != "risk" and not any(
            (company.company_id, a.activity_id) in deep for a in theme.activities):  # no debate left to run
        return _from_screen(screen, budget)
    documents = await registry.fetch_all(company)
    documents_by_id = {d.doc_id: d for d in documents}
    usages: list[LLMUsage] = []
    matches: list[CompanyMatch] = []

    # Resolved once per company (not per activity) since it's the same
    # answer regardless of which activity is being screened. Reused across
    # the indirect-exposure tier, the revenue-exposure resolver's, and the
    # rd-exposure resolver's sector-relevance gates, so enabling more than
    # one doesn't force a redundant classification call.
    company_sector: str | None = screen.isic_code if screen else None
    isic_model = indirect_model or (revenue_resolver.isic_model if revenue_resolver else None) or (rd_resolver.isic_model if rd_resolver else None)
    if isic_model is not None and screen is None:
        company_sector, u_sector = await resolve_company_sector(company, isic_model, llm)
        usages.append(u_sector)
    company_sectors = company_nace_sectors(company) or ({company_sector} if company_sector else set())

    funnel_on = settings.models_universe_funnel_enabled
    funnel_thresholds = None if funnel_on is False else thresholds_for(
        theme.theme_id, settings.funnel_thresholds_path, tuned_only=funnel_on is None)
    for i, activity in enumerate(theme.activities):
        if screen is not None and (kept := _kept_by_screen(screen.matches[i], deep, budget)):
            matches.append(kept)
            continue
        match, activity_usages = await match_company_activity(
            company,
            activity,
            documents=documents,
            documents_by_id=documents_by_id,
            llm=llm,
            verifier_llm=verifier_llm,
            settings=settings,
            indirect_model=indirect_model,
            revenue_resolver=revenue_resolver,
            rd_resolver=rd_resolver,
            company_sectors=company_sectors,
            funnel_thresholds=funnel_thresholds,
            # funnel off: no query, so the evidence search keeps the activity's seed keywords
            funnel_query=funnel_query(theme, activity, schema) if funnel_thresholds is not None else None,
            phrase_hits=theme.kind == "risk",
            screen_only=screening,
            screened=screen.matches[i] if screen else None,
        )
        matches.append(match)
        usages.extend(activity_usages)
    risk = None
    if theme.kind == "risk" and not screening:  # the screening phase has no final matches to assess
        risk, risk_usages = await assess_risk(theme, documents, matches, llm)
        usages.extend(risk_usages)

    # Per-usage-model cost (see extraction/pipeline.py for the same fix):
    # usages can now mix llm_model (Advocate/Opposing/Adjudicator, ISIC
    # resolution) and llm_verifier_model (the revenue-exposure resolver's
    # path-2 extraction fallback) calls within one company.
    cost = sum(estimate_cost_usd(u.model or settings.llm_model, u) for u in usages)
    isic_from_model = company_sector is not None
    result = CompanyMatchesResult(
        matches, combine_usage(*usages) if usages else LLMUsage(), cost, isic_code=company_sector, isic_from_model=isic_from_model,
        risk=risk,
    )
    return _with_screen_cost(result, screen)


def create_theme_run(
    theme: ThemeDefinition,
    companies: list[CompanyRef],
    settings: Settings,
    run_store: RunStore,
    *,
    universe_path: str | None = None,
    use_sample_io: bool = False,
    revenue_catalogue_path: str | None = None,
    catalogue_mapping: list[ActivityCatalogueMapping] | None = None,
    enable_rd_exposure: bool = False,
    taxonomy_id: str | None = None,
    taxonomy_version: int | None = None,
    extraction_schema: DataPointSchema | None = None,
    deep_check_budget: int | None = None,
    field_request_budget: int = 0,
    prefilter_top: int | None = None,
) -> str:
    """Creates the run manifest synchronously (fast, file-only) so an API
    caller gets a run_id back immediately; execute_theme_run does the actual
    (potentially long-running) work and can be scheduled in the background.

    The resume-relevant inputs (`universe_path`, `use_sample_io`,
    `revenue_catalogue_path`, `catalogue_mapping`,
    `enable_rd_exposure`) are persisted alongside the manifest -- not
    needed to *start* a run, but what `resume_theme_run` reads back to
    reconstruct and re-invoke `execute_theme_run` for a run that was
    interrupted, failed, or explicitly cancelled.
    """
    # The merged company links, overlay and classify_unlinked see; stored with the run, so a resume (and
    # run_company_batch, which reads the stored set) gets it too. API and CLI both create runs here.
    sectors = IssuerSectorStore(settings.identifier_map_path.with_name("issuer_sectors.json"), dsn=settings.postgres_dsn)
    companies = apply_master_all(companies, sectors)
    considered = len(companies)
    densities: prefilter.PairScores | None = None
    if prefilter_top is not None:  # the run covers only the `prefilter_top` companies whose indexed reports match the theme best
        companies, densities = prefilter.shortlist(theme, companies, prefilter_top, settings)
        if not companies:
            raise prefilter.EmptyShortlist("No indexed report matches the theme's keywords; index the reports first (annual-index).")
    job_manager = JobManager(run_store)
    manifest = job_manager.create_run(
        "theme",
        {
            "theme_id": theme.theme_id,
            "theme_name": theme.name,
            "universe_path": universe_path,
            "use_sample_io": use_sample_io,
            "revenue_catalogue_path": revenue_catalogue_path,
            "enable_rd_exposure": enable_rd_exposure,
            "theme_revenue_share": settings.theme_revenue_share_enabled,
            # The saved taxonomy version the theme came from, if any: the output catalog's "used by" link.
            **({"batch": True} if settings.llm_batch else {}),
            "taxonomy_id": taxonomy_id,
            "taxonomy_version": taxonomy_version,
            # The taxonomy version's released schema: the only fields the exposure tiers extract.
            "extraction_schema_id": extraction_schema.schema_id if extraction_schema else None,
            "extraction_schema_version": extraction_schema.version if extraction_schema else None,
            "deep_check_budget": deep_check_budget,
            "field_request_budget": field_request_budget,
            "prefilter_top": prefilter_top,
        },
        len(companies),
        model=settings.llm_model,
        verifier_model=settings.llm_verifier_model,
        companies=companies,
    )
    run_dir = run_store.run_dir(manifest.run_id)
    (run_dir / "theme.json").write_text(theme.model_dump_json(indent=2))
    if densities is not None:
        prefilter.save(run_dir, densities, of=considered)
    if catalogue_mapping:
        (run_dir / "catalogue_mapping.json").write_text(json.dumps([m.model_dump(mode="json") for m in catalogue_mapping], indent=2))
    return manifest.run_id


async def resume_theme_run(
    run_id: str,
    *,
    llm: LLMClient,
    verifier_llm: LLMClient | None = None,
    registry: DocumentSourceRegistry,
    settings: Settings,
    run_store: RunStore,
) -> str:
    """Reconstructs and re-invokes execute_theme_run for an existing run_id
    from what create_theme_run persisted. Called by
    arp.job_runtime.jobs.resume_run, which checks the run is resumable,
    holds its lease and resets it to RUNNING first; nothing is redone:
    run_batch's own resumability (skipping item keys already in
    results.jsonl) picks up exactly where the run left off.
    """
    manifest = run_store.load_manifest(run_id)
    # The stored companies.json is the run's input; a universe file may have
    # changed since. Older runs without it fall back to the file
    # (check_resumable has made sure one of the two exists).
    companies = run_store.load_companies(run_id)
    if companies is None and (universe_path := manifest.params.get("universe_path")):
        companies = load_company_universe(universe_path)

    run_dir = run_store.run_dir(run_id)
    theme = ThemeDefinition.model_validate_json((run_dir / "theme.json").read_text())
    # check_resumable refused runs without one
    schema = SchemaRegistry(settings.postgres_dsn).get(
        manifest.params["extraction_schema_id"], manifest.params["extraction_schema_version"]
    )

    # use_sample_icio / use_sample_exiobase: runs stored before both became use_sample_io
    use_sample = any(manifest.params.get(k) for k in ("use_sample_io", "use_sample_icio", "use_sample_exiobase"))
    indirect_model = resolve_indirect_exposure_model(settings, use_sample=use_sample)
    revenue_resolver = None
    revenue_catalogue_path = manifest.params.get("revenue_catalogue_path")
    # The setting's value when the run was created, so a resumed run never changes method halfway.
    xbrl_store = XbrlStore(settings.xbrl_dir) if manifest.params.get("theme_revenue_share") else None
    if revenue_catalogue_path:
        mapping_path = run_dir / "catalogue_mapping.json"
        mappings = [ActivityCatalogueMapping.model_validate(m) for m in json.loads(mapping_path.read_text())] if mapping_path.exists() else []
        revenue_resolver = RevenueResolverContext(
            catalogue_by_company=catalogue_by_company(load_catalogue(Path(revenue_catalogue_path))),
            mappings=mappings, registry=registry, settings=settings, schema=schema, isic_model=indirect_model,
            xbrl_store=xbrl_store, extract_enabled=False,  # the run's field-request budget asks for the rest
        )
    elif xbrl_store is not None:
        revenue_resolver = RevenueResolverContext(
            catalogue_by_company={}, mappings=[], registry=registry, settings=settings, schema=schema,
            isic_model=indirect_model, xbrl_store=xbrl_store, extract_enabled=False,
        )

    rd_resolver = None
    if manifest.params.get("enable_rd_exposure"):
        rd_resolver = RDResolverContext(
            registry=registry, settings=settings, schema=schema, isic_model=indirect_model,
            search_client=build_web_search_client(settings.discovery_user_agent), extract_enabled=False,
        )

    return await execute_theme_run(
        run_id, theme, companies, llm=llm, verifier_llm=verifier_llm, registry=registry, settings=settings,
        run_store=run_store, indirect_model=indirect_model, revenue_resolver=revenue_resolver, rd_resolver=rd_resolver,
    )


def _save_screening(run_store: RunStore, run_id: str, sc: Screening) -> None:
    """One more line in `screening.jsonl`; the last line of a company wins when the file is read."""
    with (run_store.run_dir(run_id) / "screening.jsonl").open("a") as f:
        f.write(sc.model_dump_json() + "\n")


async def _screen_companies(
    run_store: RunStore, run_id: str, companies: list[CompanyRef], screen: Callable[[CompanyRef], Awaitable[CompanyMatchesResult]],
    settings: Settings,
) -> tuple[dict[str, Screening], dict[str, str]]:
    """Phase 1 of a run with a deep-check budget: every company's pairs up to the debate, as a resumable batch over a
    side file (`screening.jsonl`, one line per company). Stops when the run is cancelled. Returns the screenings and,
    for a company that failed, the reason (the deep phase reports it as that company's error)."""
    path = run_store.run_dir(run_id) / "screening.jsonl"
    done = {sc.company_id: sc for sc in map(Screening.model_validate_json, path.read_text().splitlines())} if path.exists() else {}
    failed: dict[str, str] = {}

    def keep(row: dict) -> None:
        sc = Screening.model_validate({k: v for k, v in row.items() if k != "_key"})
        done[sc.company_id] = sc
        _save_screening(run_store, run_id, sc)

    async def worker(company: CompanyRef) -> Screening:
        log_event(run_store, run_id, company.name, "screening")
        return Screening.of(company.company_id, await screen(company))

    sinks = BatchSinks(
        done=lambda: set(done), append_result=keep, append_error=lambda row: failed.update({row["key"]: row["error"]}))

    def cancelled() -> bool:
        manifest = run_store.load_manifest(run_id)
        return bool(manifest and manifest.cancel_requested)

    await run_batch(
        companies, item_key=lambda c: c.company_id, worker=worker, sinks=sinks, concurrency=settings.max_concurrent_llm_calls,
        result_to_json=lambda sc: sc.model_dump(mode="json"), cancel_check=cancelled)
    return done, failed


async def execute_theme_run(
    run_id: str,
    theme: ThemeDefinition,
    companies: list[CompanyRef],
    *,
    llm: LLMClient,
    verifier_llm: LLMClient | None = None,
    registry: DocumentSourceRegistry,
    settings: Settings,
    run_store: RunStore,
    indirect_model: LeontiefModel | None = None,
    revenue_resolver: RevenueResolverContext | None = None,
    rd_resolver: RDResolverContext | None = None,
) -> str:
    """Orchestrates the Advocate/Opposing/Adjudicator pipeline across the
    whole company universe for every activity in the theme, with
    checkpointed, resumable, bounded-concurrency execution against an
    already-created run (see create_theme_run).

    `indirect_model`, if supplied, additionally computes an input-output
    structural exposure score per (company, activity) -- see
    arp/research/indirect_exposure/. Off by default.

    `revenue_resolver`, if supplied, resolves each (company, activity)
    pair's exposure via structured revenue/capex data first (catalogue,
    then extraction from disclosures), falling back to the qualitative
    debate only where both miss -- see arp/research/revenue_exposure/.
    Off by default; existing behavior is unchanged when None.

    `rd_resolver`, if supplied, additionally resolves an R&D-spend-
    intensity + news-mention signal (Method C) for pre-revenue/emerging
    activities (lifecycle_stage ideation/innovation) -- see
    arp/research/rd_exposure/. Never short-circuits the debate the way a
    resolved revenue number does; off by default.
    """
    manifest = run_store.load_manifest(run_id)
    params = manifest.params if manifest else {}
    density = prefilter.load(run_store.run_dir(run_id))
    if density is not None:  # the callers pass the whole universe; the run covers the shortlist
        shortlisted = {company_id for company_id, _ in density}
        companies = [c for c in companies if c.company_id in shortlisted]
    schema = None  # the run's schema version: with the funnel on, its fields give the search terms
    if params.get("extraction_schema_id") and params.get("extraction_schema_version"):
        schema = SchemaRegistry(settings.postgres_dsn).get(params["extraction_schema_id"], params["extraction_schema_version"])

    def match(company: CompanyRef, **phase) -> Awaitable[CompanyMatchesResult]:
        return _match_company(
            company, theme, registry=registry, llm=llm, verifier_llm=verifier_llm, settings=settings, indirect_model=indirect_model,
            revenue_resolver=revenue_resolver, rd_resolver=rd_resolver, schema=schema, **phase)

    budget = params.get("deep_check_budget")
    field_budget = params.get("field_request_budget") or 0
    phased = budget is not None or field_budget > 0  # screening first, then the deep check
    screenings: dict[str, Screening] = {}
    screen_errors: dict[str, str] = {}
    deep: set[tuple[str, str]] = set()

    def worker(company: CompanyRef) -> Awaitable[CompanyMatchesResult]:
        if not phased:
            return match(company)
        if company.company_id not in screenings:
            raise RuntimeError(f"{company.name} could not be screened: {screen_errors.get(company.company_id, 'the run was cancelled')}")
        return match(company, screen=screenings[company.company_id], deep=deep, budget=budget)

    with tally_run(run_store, run_id):  # one tally for the field requests and the per-company run
        if phased:
            screenings, screen_errors = await _screen_companies(
                run_store, run_id, companies, lambda c: match(c, screening=True), settings)
            resolved: set[tuple[str, str]] = set()
            requests_done = run_store.run_dir(run_id) / "field_requests.json"  # the pairs they resolved: a resume never asks twice
            if requests_done.exists():
                resolved = {tuple(p) for p in json.loads(requests_done.read_text())}
            elif field_budget and schema is not None:
                resolved = await request_budgeted_fields(
                    theme, screenings, schema, field_budget, {c.company_id: c for c in companies}, registry=registry, llm=llm,
                    verifier_llm=verifier_llm, settings=settings, save=lambda sc: _save_screening(run_store, run_id, sc))
                requests_done.write_text(json.dumps(sorted(resolved)))
            deep = deep_check_pairs(theme, screenings, budget, resolved, density) | resolved
        await run_company_batch(
            run_id,
            companies,
            run_store=run_store,
            worker=worker,
            result_to_json=lambda r: {
                "company_matches": [m.model_dump(mode="json") for m in r.matches],
                **({"risk": r.risk.model_dump(mode="json")} if theme.kind == "risk" else {}),
            },
            review_items=theme_review_items,
            cost_usd=lambda r: r.cost_usd,
            concurrency=settings.max_concurrent_llm_calls,
        )
    return run_id


async def run_thematic_universe(
    theme: ThemeDefinition,
    companies: list[CompanyRef],
    *,
    llm: LLMClient,
    verifier_llm: LLMClient | None = None,
    registry: DocumentSourceRegistry,
    settings: Settings,
    run_store: RunStore,
    indirect_model: LeontiefModel | None = None,
    revenue_resolver: RevenueResolverContext | None = None,
    rd_resolver: RDResolverContext | None = None,
    universe_path: str | None = None,
    use_sample_io: bool = False,
    revenue_catalogue_path: str | None = None,
    catalogue_mapping: list[ActivityCatalogueMapping] | None = None,
    enable_rd_exposure: bool = False,
    taxonomy_id: str | None = None,
    taxonomy_version: int | None = None,
    extraction_schema: DataPointSchema | None = None,
) -> str:
    """Convenience wrapper (create + execute in one call) for synchronous
    callers such as the CLI, where blocking until completion is expected.

    The `universe_path`/`use_sample_io`/
    `revenue_catalogue_path`/`catalogue_mapping`/`enable_rd_exposure`
    params are passed straight through to create_theme_run purely so the
    resulting run is resumable via `resume_theme_run` later -- they don't
    affect this call's own behavior (the already-built
    `indirect_model`/`revenue_resolver`/`rd_resolver` are what's actually
    used to execute it).
    """
    run_id = create_theme_run(
        theme, companies, settings, run_store,
        universe_path=universe_path, use_sample_io=use_sample_io,
        revenue_catalogue_path=revenue_catalogue_path, catalogue_mapping=catalogue_mapping,
        enable_rd_exposure=enable_rd_exposure, taxonomy_id=taxonomy_id, taxonomy_version=taxonomy_version,
        extraction_schema=extraction_schema,
    )
    return await execute_theme_run(
        run_id,
        theme,
        companies,
        llm=llm,
        verifier_llm=verifier_llm,
        registry=registry,
        settings=settings,
        run_store=run_store,
        indirect_model=indirect_model,
        revenue_resolver=revenue_resolver,
        rd_resolver=rd_resolver,
    )


def load_theme_run_matches(run_store: RunStore, run_id: str) -> list[CompanyMatch] | None:
    """Loads and flattens every CompanyMatch persisted for a theme run --
    each results.jsonl row is one company's `{"company_matches": [...]}`
    (see execute_theme_run's result_to_json above), not a flat per-match
    row, so this is the one place that flattening happens rather than
    every consumer (CSV/XLSX export, the results-diff feature, the ranked-
    results endpoint) reimplementing it. Returns None if the run doesn't
    exist or isn't a theme run.
    """
    manifest = run_store.load_manifest(run_id)
    if manifest is None or manifest.run_type != "theme":
        return None
    rows = run_store.read_results(run_id)
    return [CompanyMatch.model_validate(m) for row in rows for m in row.get("company_matches", [])]


def rank_theme_matches(matches: list[CompanyMatch]) -> list[CompanyMatch]:
    """Sorts matches by arbitration.composite_score descending -- the
    ranked-list output the spec calls for (Step 5), layered on top of
    arbitration's own "additional signal, never blended" design: this only
    orders the existing matches, it doesn't alter any of their fields.
    Matches with no arbitration result (shouldn't happen in practice, since
    match_graph.py always computes one) sort last, not first.
    """
    return sorted(matches, key=lambda m: m.arbitration.composite_score if m.arbitration else -1.0, reverse=True)
