"""R&D Lab adapters of the semantic layer (spec agent-semantic-layer-ontology, Slice 3, D18).

`RdLabThemeSource` reads Theme Dossiers, Emerging Theme candidates, ratified taxonomies, approved research notes and
the 3-layer exposure of the newest completed theme run. `RdLabRelationSource` traverses the company relations
(`SUPPLIES_TO`, `PPA_SUPPLIES_TO`, `PARENT_OF`) and the optional EXIOBASE value chain (`FLOWS_TO`). Store keys are
bridged to canonical company UUIDs through `company_identifiers`; keys that do not bridge are listed in
`provenance.unmapped_keys`."""

from __future__ import annotations

import uuid
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from arp.company_graph import edges_at
from arp.config import Settings, get_settings
from arp.db import models as m
from arp.db.companies import company_for, company_for_ref, lookup
from arp.db.company_data import relations_at
from arp.db.session import require_dsn, transaction
from arp.domains.rd_lab.theme_graph import NotFound
from arp.domains.rd_lab.theme_graph_models import QueryThemeGraphResponse
from arp.domains.rd_lab.theme_graph_query import activity_pathways, query_graph
from arp.emerging_themes.pipeline import load_candidates_with_status
from arp.platform.semantic.ontology import VALUE_CHAIN_NOT_BUILT, EntityKind, RelationKind
from arp.platform.semantic.ports import NameHit
from arp.platform.semantic.query_engine import (
    EXPOSURE_TIER_ORDER,
    MAX_EDGES_PER_RELATION,
    ActivitySummary,
    EmergingCandidateSummary,
    IndirectExposure,
    NoteCitationRef,
    NoteItemSummary,
    QueryThemeGraphRequest,
    QueryThemesRequest,
    QueryThemesResponse,
    RelationEdge,
    RelationResult,
    SemanticQueryError,
    TaxonomySummary,
    ThemeDossierSummary,
    ThemeExposure,
    ThemeNoteSummary,
    ThemePathway,
    TraverseRelationsRequest,
    TraverseRelationsResponse,
    UnknownEntityError,
    split_company_id,
)
from arp.platform.semantic.trust import ProvenanceEnvelope
from arp.research.exposure_layers import LayerSettingsError, load_run_layers, run_company_l1
from arp.research.value_chain.model import NotBuilt, UnknownNode, load_value_chain
from arp.schemas.common import CompanyRef, JobStatus, RunManifest
from arp.schemas.taxonomy import Taxonomy, TaxonomyStatus
from arp.storage.run_store import RunStore
from arp.storage.taxonomy_store import TaxonomyStore
from arp.themes.dossiers import Dossier, DossierStore
from arp.themes.research import ResearchRecord, ResearchStore

_UNREVIEWED_FLOORS = frozenset({"include_unreviewed", "include_proxies", "include_simulated"})
_COMPLETED = (JobStatus.COMPLETED, JobStatus.PARTIALLY_COMPLETED)
_VALUE_CHAIN_FANOUT = 10  # customers per node per hop


def _envelope(trust_floor: str, as_of: str | None) -> ProvenanceEnvelope:
    return ProvenanceEnvelope(trust_floor=trust_floor, as_of=as_of, coverage_by_tier={}, missing_count=0)


def _finish(prov: ProvenanceEnvelope, s: Session, company_ids: set[uuid.UUID]) -> None:
    """Dedupes `unmapped_keys` and lists the restricted issuers (D15: surfaced, never blocking a read)."""
    prov.unmapped_keys = sorted(set(prov.unmapped_keys))
    if company_ids:
        restricted = s.scalars(select(m.Company.id).where(m.Company.id.in_(company_ids), m.Company.is_restricted))
        prov.restricted_issuers = sorted(str(c) for c in restricted)


# --- company key bridge ----------------------------------------------------------------------------------------


def resolve_company_id(s: Session, raw: str) -> uuid.UUID | None:
    """The company a checked id (UUID or `SCHEME:value`) names, following merges; None when it names none."""
    scheme, value = split_company_id(raw)
    if scheme is None:
        return company_for(s, issuer_key=value, issuer_scheme="INTERNAL")
    return lookup(s, scheme, value)


def _key_company(s: Session, key: str) -> uuid.UUID | None:
    """The company an edge key (a registry company id) names, following merges; None when it names none."""
    return company_for(s, issuer_key=key, issuer_scheme="INTERNAL")


# --- RelationSource --------------------------------------------------------------------------------------------


class RdLabRelationSource:
    """`SUPPLIES_TO`, `PPA_SUPPLIES_TO` and `PARENT_OF` from `company_relations`, `FLOWS_TO` from EXIOBASE
    (`ARP_VALUE_CHAIN_DIR`), all optional."""

    traversable = frozenset({RelationKind.SUPPLIES_TO, RelationKind.PPA_SUPPLIES_TO, RelationKind.PARENT_OF,
                             RelationKind.FLOWS_TO})

    def __init__(self, settings: Callable[[], Settings] = get_settings) -> None:
        self._settings = settings

    def traverse(self, req: TraverseRelationsRequest) -> TraverseRelationsResponse:
        settings = self._settings()
        as_of = req.as_of or datetime.now(UTC).date()
        prov = _envelope(req.trust_floor, as_of.isoformat())
        companies: set[uuid.UUID] = set()
        results: dict[str, RelationResult] = {}
        for rel in dict.fromkeys(req.relations):
            if rel in _COMPANY_RELATIONS:
                results[rel.value] = self._company_relation(rel, req, settings, as_of, prov, companies)
            else:
                results[rel.value] = self._flows_to(req, settings, prov)
        if companies:
            with transaction(settings.postgres_dsn) as s:
                _finish(prov, s, companies)
        else:
            prov.unmapped_keys = sorted(set(prov.unmapped_keys))
        return TraverseRelationsResponse(relations=results, provenance=prov)

    def _company_relation(self, rel: RelationKind, req: TraverseRelationsRequest, settings: Settings, as_of: date,
                          prov: ProvenanceEnvelope, companies: set[uuid.UUID]) -> RelationResult:
        if req.start_kind != EntityKind.COMPANY:
            prov.warnings.append(f"{rel} starts at {EntityKind.COMPANY}, not {req.start_kind}")
            return RelationResult(available=True)
        with transaction(settings.postgres_dsn) as s:
            edges = _supply_edges(s, as_of) if rel == RelationKind.SUPPLIES_TO else _relation_edges(s, as_of, rel)
            start_keys: set[str] = set()
            for raw in req.start_ids:
                if (cid := resolve_company_id(s, raw)) is None:
                    prov.unmapped_keys.append(raw)
                    prov.missing_count += 1
                else:
                    companies.add(cid)
                    start_keys.add(str(cid))
            hops = _walk(start_keys, edges, req.depth)
            canonical = {k: _key_company(s, k) for hop in hops for k in (hop[1].source_key, hop[1].target_key)}
        prov.unmapped_keys += [k for k, cid in canonical.items() if cid is None]
        companies.update(cid for cid in canonical.values() if cid is not None)
        if len(hops) > MAX_EDGES_PER_RELATION:
            prov.warnings.append(f"edge_cap_reached:{rel}")
        edges_out = [
            RelationEdge(
                hop=hop, source_kind=EntityKind.COMPANY, source=_str(canonical[e.source_key]), source_key=e.source_key,
                target_kind=EntityKind.COMPANY, target=_str(canonical[e.target_key]), target_key=e.target_key,
                attributes=e.attributes,
            )
            for hop, e in hops[:MAX_EDGES_PER_RELATION]
        ]
        return RelationResult(available=True, edges=edges_out)

    def _flows_to(self, req: TraverseRelationsRequest, settings: Settings, prov: ProvenanceEnvelope) -> RelationResult:
        try:
            vc = load_value_chain(settings.value_chain_dir)
        except NotBuilt:
            return RelationResult(available=False, unavailable_reason=VALUE_CHAIN_NOT_BUILT)
        if req.start_kind != EntityKind.VALUE_CHAIN_SECTOR:
            prov.warnings.append(f"FLOWS_TO starts at {EntityKind.VALUE_CHAIN_SECTOR}, not {req.start_kind}")
            return RelationResult(available=True)
        edges: list[RelationEdge] = []
        seen: set[str] = set()
        frontier: list[str] = []
        for node_id in dict.fromkeys(req.start_ids):
            try:
                vc.node(node_id)
            except UnknownNode:
                prov.unmapped_keys.append(node_id)
                prov.missing_count += 1
                continue
            frontier.append(node_id)
            seen.add(node_id)
        for hop in range(1, req.depth + 1):
            nxt: list[str] = []
            for node_id in frontier:
                for link in vc.links(node_id, "customers", limit=_VALUE_CHAIN_FANOUT, exclude_own=True):
                    to = link.node.node_id
                    edges.append(RelationEdge(
                        hop=hop, source_kind=EntityKind.VALUE_CHAIN_SECTOR, source=node_id, source_key=node_id,
                        target_kind=EntityKind.VALUE_CHAIN_SECTOR, target=to, target_key=to,
                        attributes={"direct": link.direct, "downstream": link.total},
                    ))
                    if to not in seen:
                        seen.add(to)
                        nxt.append(to)
            frontier = nxt
        if len(edges) > MAX_EDGES_PER_RELATION:
            prov.warnings.append(f"edge_cap_reached:{RelationKind.FLOWS_TO}")
        return RelationResult(available=True, edges=edges[:MAX_EDGES_PER_RELATION])


@dataclass(frozen=True)
class _Edge:
    """One source -> target company edge (supplier -> customer, parent -> child, seller -> offtaker)."""

    source_key: str
    target_key: str
    attributes: dict


_COMPANY_RELATIONS = {RelationKind.SUPPLIES_TO: "supplier_of", RelationKind.PPA_SUPPLIES_TO: "ppa_supplier_of",
                      RelationKind.PARENT_OF: "parent_of"}


def _supply_edges(s: Session, as_of: date) -> list[_Edge]:
    return [_Edge(e.supplier_key, e.customer_key, {"revenue_share": e.revenue_share}) for e in edges_at(s, as_of)[0]]


def _relation_edges(s: Session, as_of: date, rel: RelationKind) -> list[_Edge]:
    return [_Edge(str(r.subject_id), str(r.object_id), {"share_pct": None if r.share_pct is None else float(r.share_pct)})
            for r in relations_at(s, as_of, kind=_COMPANY_RELATIONS[rel])]


def _str(value: uuid.UUID | None) -> str | None:
    return str(value) if value is not None else None


def _walk(start_keys: set[str], edges: list[_Edge], depth: int) -> list[tuple[int, _Edge]]:
    """(hop, edge) for every source -> target edge reached from `start_keys` in at most `depth` hops."""
    out: dict[str, list] = defaultdict(list)
    for e in edges:
        out[e.source_key].append(e)
    found: list[tuple[int, _Edge]] = []
    seen, frontier = set(start_keys), sorted(start_keys)
    for hop in range(1, depth + 1):
        nxt: list[str] = []
        for key in frontier:
            for e in sorted(out.get(key, ()), key=lambda e: e.target_key):
                found.append((hop, e))
                if e.target_key not in seen:
                    seen.add(e.target_key)
                    nxt.append(e.target_key)
        frontier = nxt
    return found


# --- ThemeSource -----------------------------------------------------------------------------------------------


class RdLabThemeSource:
    """Dossier -> candidate, taxonomy and activities, approved notes, and the 3-layer exposure of the newest
    completed theme run whose `taxonomy_id` is the dossier's."""

    def __init__(self, settings: Callable[[], Settings] = get_settings) -> None:
        self._settings = settings

    def find(self, kind: Literal["taxonomy", "dossier"], query: str, limit: int) -> list[NameHit]:
        """Taxonomies (one per id, matched on the latest version's name, any status) or dossiers (any status)."""
        settings = self._settings()
        if kind == "taxonomy":
            store = TaxonomyStore(settings.taxonomies_dir, dsn=settings.postgres_dsn)
            named = [(t.taxonomy_id, t.name) for t in store.list_all()]
        else:
            named = [(d.dossier_id, d.name) for d in DossierStore(settings.runs_dir / "_dossiers").list()]
        wanted = query.casefold()
        hits = []
        for ident, name in named:
            if ident == query or name.casefold() == wanted:
                hits.append(NameHit(ident, name, True, "id" if ident == query else "name"))
            elif wanted in name.casefold():
                hits.append(NameHit(ident, name, False, "name_contains"))
        hits.sort(key=lambda h: not h.exact)  # exact first, so `limit` never cuts one
        return hits[:limit]

    def query_themes(self, req: QueryThemesRequest) -> QueryThemesResponse:
        settings = self._settings()
        run_store = RunStore(require_dsn(settings), settings.runs_dir)
        dossiers = DossierStore(settings.runs_dir / "_dossiers")
        resp = QueryThemesResponse(provenance=_envelope(req.trust_floor, None))
        dossier, taxonomy_id = self._dossier(req, dossiers)
        if dossier is not None:
            resp.dossier = ThemeDossierSummary(
                dossier_id=dossier.dossier_id, name=dossier.name, status=dossier.status, origin=dossier.origin,
                taxonomy_id=dossier.taxonomy_id)
            resp.candidate = _candidate(dossier, run_store, resp.provenance)
            if req.include_notes:
                research = ResearchStore(settings.runs_dir / "_dossiers" / "research")
                resp.notes = _notes(research.get(dossier.dossier_id), req.trust_floor)
        if taxonomy_id:
            taxonomies = TaxonomyStore(settings.taxonomies_dir, dsn=settings.postgres_dsn)
            taxonomy = _taxonomy(taxonomies, taxonomy_id, req, resp.provenance)
            if taxonomy is not None:
                resp.taxonomy = TaxonomySummary(
                    taxonomy_id=taxonomy.taxonomy_id, version=taxonomy.version, name=taxonomy.name,
                    status=str(taxonomy.status), ratified_by=taxonomy.ratified_by)
                resp.activities = [ActivitySummary(activity_id=a.activity_id, name=a.name,
                                                   in_scope_description=a.in_scope_description)
                                   for a in taxonomy.theme.activities]
        with transaction(settings.postgres_dsn) as s:
            companies: set[uuid.UUID] = set()
            if req.include_exposures:
                resp.exposures = _exposures(req, settings, run_store, taxonomy_id, s, resp.provenance, companies)
            _finish(resp.provenance, s, companies)
        return resp

    def query_theme_graph(self, req: QueryThemeGraphRequest) -> QueryThemeGraphResponse:
        settings = self._settings()
        store = TaxonomyStore(settings.taxonomies_dir, dsn=settings.postgres_dsn)
        try:
            return query_graph(store, req, datetime.now(UTC).date())
        except NotFound as exc:
            raise UnknownEntityError(str(exc)) from None

    @staticmethod
    def _dossier(req: QueryThemesRequest, dossiers: DossierStore) -> tuple[Dossier | None, str | None]:
        if req.dossier_id is None:
            return (dossiers.owner_of(req.taxonomy_id) if req.taxonomy_id else None), req.taxonomy_id
        dossier = dossiers.get(req.dossier_id)
        if dossier is None:
            raise UnknownEntityError(f"unknown dossier '{req.dossier_id}'")
        if req.taxonomy_id and req.taxonomy_id != dossier.taxonomy_id:
            raise SemanticQueryError(
                f"dossier '{dossier.dossier_id}' is defined by taxonomy '{dossier.taxonomy_id}', not '{req.taxonomy_id}'")
        return dossier, dossier.taxonomy_id


def _candidate(dossier: Dossier, run_store: RunStore, prov: ProvenanceEnvelope) -> EmergingCandidateSummary | None:
    if dossier.origin != "candidate" or not dossier.run_id:
        return None
    found = next((c for c in load_candidates_with_status(run_store, dossier.run_id) if c.theme_id == dossier.theme_id),
                 None)
    if found is None:
        prov.warnings.append(f"candidate_not_found:{dossier.run_id}/{dossier.theme_id}")
        return None
    return EmergingCandidateSummary(run_id=dossier.run_id, theme_id=found.theme_id, theme_name=found.theme_name,
                                    status=str(found.status), description=found.description)


def _taxonomy(store: TaxonomyStore, taxonomy_id: str, req: QueryThemesRequest, prov: ProvenanceEnvelope) -> Taxonomy | None:
    """The newest ratified version; the newest version of any status when the floor admits unreviewed data."""
    versions = store.list_versions(taxonomy_id)
    if not versions:
        if req.taxonomy_id and not req.dossier_id:
            raise UnknownEntityError(f"unknown taxonomy '{taxonomy_id}'")
        prov.warnings.append(f"taxonomy_not_found:{taxonomy_id}")
        return None
    ratified = [t for t in versions if t.status == TaxonomyStatus.RATIFIED]
    if ratified:
        return ratified[-1]
    if req.trust_floor in _UNREVIEWED_FLOORS:
        return versions[-1]
    prov.warnings.append(f"taxonomy_not_ratified:{taxonomy_id}")
    return None


def _notes(record: ResearchRecord, trust_floor: str) -> list[ThemeNoteSummary]:
    """Approved notes, oldest round first; written but unapproved ones too when the floor admits unreviewed data."""
    statuses = {"approved", "written"} if trust_floor in _UNREVIEWED_FLOORS else {"approved"}
    out = []
    for r in record.rounds:
        if r.note is None or r.note.status not in statuses:
            continue
        sources = {src.source_id: src for src in r.sources}
        items = []
        for section, notes in r.note.sections:
            for item in notes:
                cites = [NoteCitationRef(source_id=c.source_id, quote=c.quote, page=c.page,
                                         title=getattr(sources.get(c.source_id), "title", None),
                                         url=getattr(sources.get(c.source_id), "url", None))
                         for c in item.citations]
                items.append(NoteItemSummary(section=section, title=item.title, text=item.text, citations=cites))
        out.append(ThemeNoteSummary(
            round=r.round, taxonomy_version=r.taxonomy_version, status=r.note.status, approved_by=r.note.approved_by,
            approved_at=r.note.approved_at, items=items, citations=[c for i in items for c in i.citations]))
    return out


def _newest_completed_runs(run_store: RunStore, taxonomy_id: str | None) -> list[RunManifest]:
    """Per taxonomy (or only `taxonomy_id`), the newest completed theme run."""
    newest: dict[str, RunManifest] = {}
    for run in run_store.list_runs("theme"):
        tid = run.params.get("taxonomy_id")
        if run.status not in _COMPLETED or not tid or (taxonomy_id and tid != taxonomy_id):
            continue
        if tid not in newest or run.created_at > newest[tid].created_at:
            newest[tid] = run
    return [newest[t] for t in sorted(newest)]


def _exposures(req: QueryThemesRequest, settings: Settings, run_store: RunStore, taxonomy_id: str | None, s: Session,
               prov: ProvenanceEnvelope, companies: set[uuid.UUID]) -> list[ThemeExposure]:
    wanted: set[uuid.UUID] | None = None
    if req.company_ids:
        wanted = set()
        for raw in req.company_ids:
            if (cid := resolve_company_id(s, raw)) is None:
                prov.unmapped_keys.append(raw)
                prov.missing_count += 1
            else:
                wanted.add(cid)
    if taxonomy_id is None and wanted is None:
        return []
    min_rank = EXPOSURE_TIER_ORDER.index(req.min_tier) if req.min_tier else len(EXPOSURE_TIER_ORDER)
    out = []
    for run in _newest_completed_runs(run_store, taxonomy_id):
        for exposure, cid in _run_exposures(settings, run_store, run, s, prov):
            if wanted is not None and cid not in wanted:
                continue
            if EXPOSURE_TIER_ORDER.index(exposure.exposure_tier) > min_rank:
                continue
            if cid is not None:
                companies.add(cid)
            out.append(exposure)
    return out


def _run_exposures(settings: Settings, run_store: RunStore, run: RunManifest, s: Session,
                   prov: ProvenanceEnvelope) -> list[tuple[ThemeExposure, uuid.UUID | None]]:
    """Every company with at least one match in the run, in run order, with its three exposure layers."""
    rows = run_store.read_results(run.run_id)
    matches: dict[str, list[dict]] = {}
    for row in rows:
        if ms := row.get("company_matches"):
            matches.setdefault(row.get("_key") or ms[0].get("company_id"), []).extend(ms)
    refs = {c.company_id: c for c in run_store.load_companies(run.run_id) or []}
    exposed = [refs.get(k) or CompanyRef(company_id=k, name=ms[0].get("name") or k) for k, ms in matches.items()]
    supply = _supply_chain(settings, s, run_store, run.run_id, prov)
    graph_paths = _run_graph_paths(settings, run, prov)
    out = []
    for ref in exposed:
        key, name, l1 = run_company_l1([ref], rows, s)[0]
        ms = matches[ref.company_id]
        cid = company_for_ref(s, ref)
        if cid is None:
            prov.unmapped_keys.append(ref.company_id)
        out.append((ThemeExposure(
            company_id=_str(cid), company_key=ref.company_id, issuer_key=key, name=name, taxonomy_id=run.params["taxonomy_id"],
            run_id=run.run_id, exposure_tier=_best_tier(ms), direct=l1, supply_chain=supply.get(key),
            io_indirect=_io_indirect(ms), pathways=_pathways(ms, graph_paths, prov),
        ), cid))
    return out


def _supply_chain(settings: Settings, s: Session, run_store: RunStore, run_id: str, prov: ProvenanceEnvelope) -> dict[str, float]:
    """Layer 2 by company key; empty with a warning when a layer setting is out of range."""
    try:
        _params, layers = load_run_layers(settings, s, run_store, run_id, datetime.now(UTC).date())
    except LayerSettingsError as exc:
        _warn_once(prov, f"supply_chain_unavailable: {exc}")
        return {}
    return {r.issuer_key: r.l2 for r in layers if r.l2 is not None}


def _warn_once(prov: ProvenanceEnvelope, warning: str) -> None:
    if warning not in prov.warnings:
        prov.warnings.append(warning)


def _run_graph_paths(settings: Settings, run: RunManifest, prov: ProvenanceEnvelope) -> dict[str, ThemePathway] | None:
    """The approved graph's activity pathways for the taxonomy version the run used; None, with a warning, when the
    run has no version or that version has no graph (spec theme-knowledge-graph, slice 5)."""
    taxonomy_id, version = run.params["taxonomy_id"], run.params.get("taxonomy_version")
    if version is None:
        _warn_once(prov, f"run {run.run_id} has no taxonomy version; no pathways")
        return None
    store = TaxonomyStore(settings.taxonomies_dir, dsn=settings.postgres_dsn)
    try:
        return activity_pathways(store, taxonomy_id, version, datetime.now(UTC).date())
    except NotFound:
        _warn_once(prov, f"taxonomy {taxonomy_id} v{version} has no graph; no pathways")
        return None


def _pathways(matches: list[dict], graph_paths: dict[str, ThemePathway] | None,
              prov: ProvenanceEnvelope) -> list[ThemePathway]:
    """One pathway per activity the company was included on, ordered by activity id."""
    if graph_paths is None:
        return []
    included = {mt["activity_id"] for mt in matches if mt.get("verdict") == "include" and mt.get("activity_id")}
    out = []
    for activity_id in sorted(included):
        if activity_id in graph_paths:
            out.append(graph_paths[activity_id])
        else:
            _warn_once(prov, f"activity {activity_id} has no approved node; no pathway")
    return out


def _best_tier(matches: list[dict]) -> str:
    ranks = [EXPOSURE_TIER_ORDER.index(t) for mt in matches if (t := mt.get("exposure_estimate")) in EXPOSURE_TIER_ORDER]
    return EXPOSURE_TIER_ORDER[min(ranks, default=len(EXPOSURE_TIER_ORDER) - 1)]


def _io_indirect(matches: list[dict]) -> IndirectExposure | None:
    found = [ie for mt in matches if (ie := mt.get("indirect_exposure"))]
    if not found:
        return None
    return IndirectExposure(upstream=max(ie.get("upstream_exposure", 0.0) for ie in found),
                            downstream=max(ie.get("downstream_exposure", 0.0) for ie in found))
