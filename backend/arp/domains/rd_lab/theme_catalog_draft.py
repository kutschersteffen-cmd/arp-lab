"""Drafting theme candidates into draft taxonomies with theme graphs (spec theme-catalog, slice 4).

Owns `arp theme-catalog draft`: which candidates a batch takes, building one theme, saving the taxonomy, starting its
graph and writing the outcome back to the candidate record. The record is changed with `update` (only the draft's own
fields), so an `import` that ran meanwhile is kept, and a candidate merged meanwhile stays `merged`.
"""

from __future__ import annotations

import asyncio
import contextlib
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from arp.config import Settings
from arp.db.json_document_repo import JsonDocumentRepo
from arp.domains.rd_lab.theme_catalog import CANDIDATE, DRAFTED, FAILED, MERGED, NAMESPACE, CatalogError, load_records, sort_key
from arp.domains.rd_lab.theme_graph import GraphExists, init_graph
from arp.llm.factory import build_llm_client
from arp.research.activity_generator import build_theme, build_theme_industry_anchored
from arp.research.indirect_exposure.factory import resolve_indirect_exposure_model
from arp.schemas.taxonomy import DerivationMethod, Taxonomy
from arp.schemas.thematic import ThemeDefinition
from arp.storage.taxonomy_store import TaxonomyStore

MAX_LIMIT = 50
DRAFT_METHODS = (DerivationMethod.INDUSTRY_ANCHORED, DerivationMethod.LLM_DRAFT)
CREATED_BY = "theme-catalog"
BuildTheme = Callable[[str, str], Awaitable[ThemeDefinition]]


@dataclass(frozen=True)
class Drafter:
    """What drafting a candidate needs: the taxonomy library, the theme builder and the derivation method."""

    store: TaxonomyStore
    build: BuildTheme
    method: DerivationMethod


def theme_builder(method: DerivationMethod, settings: Settings) -> BuildTheme:
    """`(name, description) -> theme` by `method`. `industry_anchored` anchors on the configured value chain, else the bundled sample."""
    llm = build_llm_client(settings)
    if method == DerivationMethod.LLM_DRAFT:
        async def freeform(name: str, description: str) -> ThemeDefinition:
            return (await build_theme(name, description, llm))[0]

        return freeform
    try:
        model = resolve_indirect_exposure_model(settings) or resolve_indirect_exposure_model(settings, use_sample=True)
    except ValueError as e:
        raise CatalogError(str(e)) from e
    anchors = model.industry_reference_list()

    async def anchored(name: str, description: str) -> ThemeDefinition:
        return (await build_theme_industry_anchored(name, description, anchors, llm))[0]

    return anchored


def pick_candidates(records: dict[str, dict], limit: int, retry_failed: bool) -> list[dict]:
    """The first `limit` candidates in list order (plus the failed ones when retrying)."""
    wanted = (CANDIDATE, FAILED) if retry_failed else (CANDIDATE,)
    return sorted((r for r in records.values() if r["status"] in wanted), key=sort_key)[:limit]


def source_notes(record: dict) -> str:
    return f"From theme catalog {record['candidate_id']}; sources: " + ", ".join(s["source"] for s in record["sources"])


def start_graph(taxonomy: Taxonomy) -> None:
    with contextlib.suppress(GraphExists):  # left by an earlier run that failed after this step
        init_graph(taxonomy, CREATED_BY)


async def draft_taxonomy(record: dict, drafter: Drafter) -> Taxonomy:
    """The taxonomy of a failed candidate that already got one, else a new draft taxonomy (v1) of the candidate."""
    if record["taxonomy_id"]:
        stored = drafter.store.get(record["taxonomy_id"])
        if stored is None:
            raise LookupError(f"unknown taxonomy {record['taxonomy_id']}")
        return stored
    theme = await drafter.build(record["name"], record["description"])
    return drafter.store.create(record["name"], theme, drafter.method, source_notes(record))


async def draft_one(record: dict, drafter: Drafter) -> tuple[dict, str]:
    """Drafts one candidate; returns the record fields to change and the line to say. Never raises: a failure is a result."""
    taxonomy = None
    try:
        taxonomy = await draft_taxonomy(record, drafter)
        start_graph(taxonomy)
    except Exception as exc:  # noqa: BLE001 - any failure is recorded on the candidate, the batch goes on (spec: G4)
        error = str(exc)[:300]
        taxonomy_id = taxonomy.taxonomy_id if taxonomy else record["taxonomy_id"]
        return {"status": FAILED, "error": error, "taxonomy_id": taxonomy_id}, f"failed {record['candidate_id']}: {error}"
    line = f"drafted {record['candidate_id']} -> {taxonomy.taxonomy_id} ({len(taxonomy.theme.activities)} activities)"
    return {"status": DRAFTED, "error": None, "taxonomy_id": taxonomy.taxonomy_id}, line


def keep_merged(updated: dict, stored: dict) -> dict:
    """A candidate merged away while it was drafting stays merged; it keeps the taxonomy the draft made."""
    return {**updated, "status": MERGED} if stored["status"] == MERGED else updated


async def draft_batch(dsn: str, drafter: Drafter, picked: list[dict], say: Callable[[str], None]) -> int:
    """Drafts the `picked` candidates, saying one line each; returns how many were drafted."""
    repo = JsonDocumentRepo(dsn, NAMESPACE)
    drafted = 0
    for record in picked:
        changes, line = await draft_one(record, drafter)
        repo.update(record["candidate_id"], lambda stored, changes=changes: keep_merged({**stored, **changes}, stored))
        drafted += changes["status"] == DRAFTED
        say(line)
    return drafted


def make_drafter(store: TaxonomyStore, settings: Settings, method: DerivationMethod) -> Callable[[], Drafter]:
    """A call that builds the Drafter; `run_draft` makes it only once a candidate is picked (model client, anchor list)."""
    return lambda: Drafter(store, theme_builder(method, settings), method)


def run_draft(dsn: str, make: Callable[[], Drafter], limit: int, retry_failed: bool, say: Callable[[str], None]) -> None:
    """The CLI entry: checks `limit`, picks the candidates, drafts them on one event loop and says the summary."""
    if not 1 <= limit <= MAX_LIMIT:
        raise CatalogError(f"limit must be 1..{MAX_LIMIT}")
    picked = pick_candidates(load_records(dsn), limit, retry_failed)
    drafted = 0
    if picked:
        drafted = asyncio.run(draft_batch(dsn, make(), picked, say))
    left = sum(r["status"] == CANDIDATE for r in load_records(dsn).values())
    say(f"drafted {drafted}, failed {len(picked) - drafted}, left {left}")
