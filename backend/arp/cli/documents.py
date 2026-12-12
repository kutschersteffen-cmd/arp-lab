from __future__ import annotations

import asyncio
import json
from datetime import date
from pathlib import Path

import typer

from arp.cli._shared import _document_content_store, _registry, _run_store
from arp.config import get_settings
from arp.research.funnel import chunks_for, passage_vectors
from arp.research.match_graph import _funnel_content_store
from arp.retrieval.embeddings import EMBED_MODEL_NAME
from arp.schemas.common import CompanyRef, DocType
from arp.universe import load_company_universe

documents_app = typer.Typer(help="Operator surface for the document content cache (arp/storage/document_store.py).")


@documents_app.command("warm")
def documents_warm(
    universe: Path = typer.Option(..., help="Company universe JSON to warm the document cache for."),
    doc_types: str = typer.Option("", help="Comma-separated DocType values; empty = all supported types."),
    concurrency: int = typer.Option(4, help="Max companies fetched/parsed concurrently."),
    embed: bool = typer.Option(
        False, "--embed/--no-embed", help="Also store every chunk's embedding for the theme funnel (needs Postgres)."
    ),
) -> None:
    """Pays the fetch/parse cost for every company in a universe up
    front -- off-peak, before a batch run -- and surfaces any file that
    fails to parse now instead of mid-run. Safe to re-run: everything it
    touches is content-addressed, so an already-warm document is a fast
    cache hit rather than repeated work."""
    store = _funnel_content_store(get_settings()) if embed else None
    if embed and store is None:
        typer.echo("--embed needs ARP_POSTGRES_DSN (embeddings are stored in Postgres).", err=True)
        raise typer.Exit(1)
    companies = load_company_universe(universe)
    types = [DocType(t.strip()) for t in doc_types.split(",") if t.strip()] or None
    registry = _registry()
    sem = asyncio.Semaphore(concurrency)
    failures: list[str] = []
    embedded = {"new": 0, "stored": 0}

    async def _warm_one(company: CompanyRef) -> int:
        async with sem:
            try:
                docs = await registry.fetch_all(company, types)
            except Exception as exc:  # noqa: BLE001 - isolate one company's failure from the rest
                failures.append(f"{company.company_id}: {exc}")
                return 0
        if store is not None:  # sync and outside the semaphore: one company's chunks embed at a time
            try:
                chunks = chunks_for(docs)
                known = len(store.lookup_embeddings([c.chunk_id for c in chunks], EMBED_MODEL_NAME))
                passage_vectors(chunks, store)
            except Exception as exc:  # noqa: BLE001 - isolate one company's failure from the rest
                failures.append(f"{company.company_id}: embedding: {exc}")
                return len(docs)
            embedded["new"] += len(chunks) - known
            embedded["stored"] += known
        return len(docs)

    async def _run() -> list[int]:
        return await asyncio.gather(*(_warm_one(c) for c in companies))

    typer.echo(f"Warming document cache for {len(companies)} companies...")
    counts = asyncio.run(_run())
    typer.echo(f"Warmed {sum(counts)} documents across {len(companies)} companies.")
    if store is not None:
        typer.echo(f"Embedded {embedded['new']} new chunks ({embedded['stored']} already stored).")
    if failures:
        typer.echo(f"{len(failures)} companies had errors:", err=True)
        for f in failures:
            typer.echo(f"  {f}", err=True)



@documents_app.command("index")
def documents_index(
    company: list[str] = typer.Option([], "--company", help="Company UUID, universe id or ticker; repeatable."),
    all_documents: bool = typer.Option(False, "--all", help="Every document in the registry."),
    embed: bool = typer.Option(True, "--embed/--no-embed", help="Also store a MiniLM vector per new chunk."),
) -> None:
    """Cuts registered documents into sections and chunks once and stores them in Postgres (stored document index).
    A document that is already indexed under its parser and chunker version is skipped."""
    from arp.retrieval.index import index_registry, resolve_company

    if not company and not all_documents:
        typer.echo("Name a company with --company, or index everything with --all.", err=True)
        raise typer.Exit(2)
    settings = get_settings()
    resolved = [resolve_company(settings, ref) for ref in company]
    unknown = [ref for ref, found in zip(company, resolved, strict=True) if found is None]
    if unknown:
        typer.echo(f"Unknown company: {', '.join(unknown)}", err=True)
        raise typer.Exit(2)
    scope = None if all_documents else [found for found in resolved if found is not None]
    typer.echo(index_registry(settings, _document_content_store(), companies=scope, embed=embed).summary())


@documents_app.command("annual-index")
def documents_annual_index(
    universe: str = typer.Option("msci_world", "--universe", help="Universe whose companies get their latest annual report indexed; with --universe-file, its label."),
    universe_file: Path | None = typer.Option(None, "--universe-file", help="Companies from an index holdings .xlsx or a universe .csv/.json instead of a named universe."),
    as_of: str = typer.Option("", "--as-of", help="YYYY-MM-DD; default today. A report counts if published in the year and a half before."),
    fetch: bool = typer.Option(False, "--fetch/--no-fetch", help="First fetch missing reports from the document sources (SEC, ESEF, local files)."),
    limit: int | None = typer.Option(None, "--limit", help="Only the first N companies by name; for a trial run."),
    embed: bool = typer.Option(False, "--embed/--no-embed", help="Also store MiniLM vectors (about 6 chunks a second on 4 cores; a report has 1,000-2,500 chunks)."),
) -> None:
    """Full-text indexes the latest annual report of every company in a universe. Safe to re-run: indexed reports are skipped."""
    from arp.retrieval.annual_index import UnknownUniverse, index_latest_annual_reports

    day = _day(as_of)

    def progress(done: int, total: int) -> None:
        if done % 50 == 0 or done == total:
            typer.echo(f"{done}/{total} companies")

    try:
        report = index_latest_annual_reports(
            get_settings(), _document_content_store(), universe, day,
            universe_file=universe_file, registry=_registry() if fetch else None, limit=limit, embed=embed, progress=progress)
    except (UnknownUniverse, OSError, ValueError) as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(2) from exc
    typer.echo(report.summary())
    for line in report.failed:
        typer.echo(f"  {line}", err=True)


@documents_app.command("resolve-leis")
def documents_resolve_leis(
    universe: str = typer.Option("msci_world", "--universe", help="Universe whose companies get their LEI looked up."),
    universe_file: Path | None = typer.Option(None, "--universe-file", help="Companies from an index holdings .xlsx or a universe .csv/.json; those the ledger knows."),
    limit: int | None = typer.Option(None, "--limit", help="Only the first N companies; for a trial run."),
) -> None:
    """Looks up the LEI of each company with an ISIN at GLEIF (the ESEF source needs it); then run annual-index --fetch."""
    import httpx

    from arp.db.session import require_dsn, transaction
    from arp.retrieval.annual_index import UnknownUniverse, find_universe_file_companies, universe_companies
    from arp.retrieval.hkex_reports import USER_AGENT
    from arp.retrieval.lei import resolve_leis

    dsn = require_dsn(get_settings())
    try:
        with transaction(dsn) as session:
            companies = (find_universe_file_companies(session, universe_file)[0] if universe_file else universe_companies(session, universe))[:limit]
            session.expunge_all()
        with httpx.Client(headers={"User-Agent": USER_AGENT}, follow_redirects=True, timeout=30.0) as http:
            report = resolve_leis(dsn, companies, http)
    except (UnknownUniverse, OSError, ValueError) as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(2) from exc
    typer.echo(report.summary())
    for line in report.failed:
        typer.echo(f"  {line}", err=True)


@documents_app.command("ingest-local")
def documents_ingest_local(
    manifest: Path = typer.Option(..., "--manifest", exists=True, dir_okay=False, help="CSV: isin, file, published (YYYY-MM-DD), optional title, url."),
    files: Path = typer.Option(..., "--files", exists=True, file_okay=False, help="Folder the manifest's file names are relative to."),
) -> None:
    """Registers downloaded annual reports (PDF, HTML, ESEF .xhtml/.zip) under their company; index them with annual-index."""
    from arp.db.session import require_dsn
    from arp.retrieval.local_ingest import ManifestError, ingest_local_reports

    settings = get_settings()
    try:
        report = ingest_local_reports(require_dsn(settings), _registry(), settings.documents_dir, manifest, files)
    except ManifestError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(2) from exc
    typer.echo(report.summary())
    for line in report.problems:
        typer.echo(f"  {line}", err=True)


@documents_app.command("fetch-hkex")
def documents_fetch_hkex(
    universe_file: Path = typer.Option(..., "--universe-file", exists=True, dir_okay=False, help="Companies from an index holdings .xlsx or a universe .csv/.json."),
    out: Path = typer.Option(..., "--out", file_okay=False, help="Folder for the PDFs and manifest.csv (for ingest-local)."),
    aliases: Path | None = typer.Option(None, "--aliases", exists=True, dir_okay=False, help="CSV isin,code: the Hong Kong stock code of a company whose listed line is not Hong Kong (A shares)."),
    as_of: str = typer.Option("", "--as-of", help="YYYY-MM-DD; default today. A report counts if published in the year and a half before."),
    limit: int | None = typer.Option(None, "--limit", help="Only the first N companies of the file."),
) -> None:
    """Downloads the newest annual report of the file's Hong Kong listed companies from HKEXnews (English PDF)."""
    from arp.retrieval import hkex_reports
    from arp.retrieval.annual_index import read_universe_file

    day = _day(as_of)
    try:
        companies = read_universe_file(universe_file)[:limit]
        with hkex_reports.client() as http:
            report = hkex_reports.fetch_reports(companies, out, day, http=http, aliases=hkex_reports.read_aliases(aliases))
    except (OSError, ValueError) as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(2) from exc
    typer.echo(report.summary())
    for line in report.failed:
        typer.echo(f"  {line}", err=True)
    typer.echo(f"Next: arp documents ingest-local --manifest {out / 'manifest.csv'} --files {out}")


@documents_app.command("fetch-urls")
def documents_fetch_urls(
    urls: Path = typer.Option(..., "--urls", exists=True, dir_okay=False, help="CSV: isin or company_id, published (YYYY-MM-DD), url, optional name, title."),
    out: Path = typer.Option(..., "--out", file_okay=False, help="Folder for the files and manifest.csv (for ingest-local)."),
) -> None:
    """Downloads the annual reports a curated URL list names (company investor pages) and writes the ingest-local manifest."""
    from arp.retrieval import hkex_reports, url_reports

    try:
        rows = url_reports.read_urls(urls)
        with hkex_reports.client() as http:
            report = url_reports.download_reports(rows, out, http=http)
    except (OSError, ValueError) as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(2) from exc
    typer.echo(f"{report.downloaded} reports downloaded, {len(report.failed)} failed")
    for line in report.failed:
        typer.echo(f"  {line}", err=True)
    typer.echo(f"Next: arp documents ingest-local --manifest {out / 'manifest.csv'} --files {out}")


@documents_app.command("coverage")
def documents_coverage(
    universe: str = typer.Option(..., "--universe", help="Universe name, e.g. msci_world; with --universe-file, its label (em, other)."),
    universe_file: Path | None = typer.Option(None, "--universe-file", help="Companies from an index holdings .xlsx or a universe .csv/.json instead of a named universe."),
    as_of: str = typer.Option("", "--as-of", help="YYYY-MM-DD; default today."),
    missing: Path | None = typer.Option(None, "--missing", help="Write name,isin,country,reason of the companies not covered."),
) -> None:
    """Counts the universe's companies whose latest annual report is in the full-text index."""
    from arp.db.session import require_dsn, transaction
    from arp.retrieval.annual_index import UnknownUniverse, coverage, write_missing

    day = _day(as_of)
    try:
        with transaction(require_dsn(get_settings())) as session:
            found = coverage(session, universe, day, universe_file)
        if missing is not None:
            write_missing(found.missing, missing)
    except (UnknownUniverse, OSError, ValueError) as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(2) from exc
    typer.echo(f"{universe}: {found.indexed}/{found.total} companies with their latest annual report in the full-text index")


def _day(as_of: str) -> date:
    try:
        return date.fromisoformat(as_of) if as_of else date.today()
    except ValueError as exc:
        typer.echo(f"--as-of must be YYYY-MM-DD, got {as_of}", err=True)
        raise typer.Exit(2) from exc


@documents_app.command("tree")
def documents_tree(
    doc_id: str = typer.Argument(..., help="Document whose stored tree to print."),
    as_json: bool = typer.Option(False, "--json", help="Print the stored tree as JSON."),
) -> None:
    """Prints the stored document tree (built at fetch with ARP_DOC_TREE_ENABLED=true), one node per line."""
    from arp.config import get_settings
    from arp.ingestion.doc_tree import dumps, format_tree, stored_tree

    tree = stored_tree(doc_id, get_settings())
    if tree is None:
        typer.echo(f"No tree stored for {doc_id}.", err=True)
        raise typer.Exit(1)
    typer.echo(dumps(tree) if as_json else "\n".join(format_tree(tree)))


@documents_app.command("cache-stats")
def documents_cache_stats() -> None:
    from arp.ingestion.edgar import _edgar_parser_version
    from arp.ingestion.local_files import parser_version

    stats = _document_content_store().stats()
    stats["current_local_parser_version"] = parser_version()
    stats["current_edgar_parser_version"] = _edgar_parser_version()
    typer.echo(json.dumps(stats, indent=2))



@documents_app.command("cache-prune")
def documents_cache_prune(yes: bool = typer.Option(False, "--yes", help="Skip the confirmation prompt.")) -> None:
    """Deletes parsed_content rows stamped with a parser_version other
    than whatever's currently active (local file parsing and EDGAR
    extraction each have their own) and reclaims the freed space. Do not
    run this against a live API process -- VACUUM needs exclusive access
    to the database file."""
    from arp.ingestion.edgar import _edgar_parser_version
    from arp.ingestion.local_files import parser_version

    if not yes:
        typer.confirm(
            "This runs VACUUM and requires exclusive access to the document store -- "
            "make sure the API server is stopped. Continue?",
            abort=True,
        )
    current = [parser_version(), _edgar_parser_version()]
    deleted = _document_content_store().prune(keep_parser_version=current)
    typer.echo(f"Pruned {deleted} stale parsed_content row(s). Kept: {current}")


@documents_app.command("reground")
def documents_reground(
    force: bool = typer.Option(False, "--force", help="Re-ground even if the parser version is unchanged."),
) -> None:
    """Re-grounds stored extraction citations parsed under an older parser
    version; moved or lost spans go to review (E51). Without --force, only
    when the parser version differs from the last recorded one."""
    from arp.config import get_settings
    from arp.orchestration.reground import reground_if_parser_changed, reground_runs
    from arp.platform.storage.document_blob_store import blob_store_for
    from arp.platform.storage.indexing_config import IndexingConfig

    settings = get_settings()
    stores = {"blob_store": blob_store_for(IndexingConfig.from_settings(settings)),
              "content_store": _document_content_store()}
    if force:
        report = reground_runs(_run_store(), settings=settings, **stores)
    else:
        report = reground_if_parser_changed(_run_store(), settings=settings, **stores)
    typer.echo("Parser version unchanged; nothing to re-ground." if report is None else str(report))
