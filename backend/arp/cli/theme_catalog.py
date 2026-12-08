"""`arp theme-catalog`: import theme candidates from a CSV file, the bundled seed, the taxonomies or the radar, list
them, merge duplicates and draft them into taxonomies (spec theme-catalog, slices 1 to 4)."""

from __future__ import annotations

import asyncio
from enum import StrEnum
from pathlib import Path

import typer

from arp.cli._shared import _run_store, _taxonomy_store
from arp.config import get_settings
from arp.db.session import require_dsn
from arp.domains.rd_lab import public as rd_lab
from arp.emerging_themes.radar import build_radar
from arp.llm.factory import build_llm_client
from arp.schemas.taxonomy import DerivationMethod
from arp.storage.topic_store import TopicStateStore

theme_catalog_app = typer.Typer(help="Collect theme candidates with their sources, without duplicates.")

Status = StrEnum("Status", {s: s for s in rd_lab.CATALOG_STATUSES})
DraftMethod = StrEnum("DraftMethod", {m.value: m.value for m in rd_lab.CATALOG_DRAFT_METHODS})


def _fail(message: str) -> typer.Exit:
    typer.echo(message, err=True)
    return typer.Exit(1)


def _radar_rows() -> list[rd_lab.CatalogRow]:
    settings = get_settings()
    topic_store = TopicStateStore(settings.emerging_themes_state_dir / "topics", dsn=settings.postgres_dsn)
    if not topic_store.list_periods():
        raise rd_lab.CatalogError("no radar")
    return rd_lab.radar_rows(build_radar(topic_store, _run_store()))


def _file_rows(file: Path) -> list[rd_lab.CatalogRow]:
    try:
        return rd_lab.parse_csv(file.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeDecodeError) as e:
        raise rd_lab.CatalogError(f"cannot read {file}: {e}") from e


@theme_catalog_app.command("import")
def import_candidates(
    file: Path | None = typer.Argument(None, help="CSV with the header name,description,source,source_url,wikidata_id."),
    seed: bool = typer.Option(False, "--seed", help="The bundled list of candidates from four public theme lists."),
    from_taxonomies: bool = typer.Option(False, "--from-taxonomies", help="One row per taxonomy in the library."),
    from_radar: bool = typer.Option(False, "--from-radar", help="One row per theme on the emerging-themes radar."),
) -> None:
    """Add rows to the catalog; a row that matches a candidate adds its source to it."""
    try:
        if (file is not None) + seed + from_taxonomies + from_radar != 1:
            raise rd_lab.CatalogError("give exactly one of a CSV file, --seed, --from-taxonomies or --from-radar")
        if file is not None:
            rows = _file_rows(file)
        elif seed:
            rows = rd_lab.seed_rows()
        elif from_taxonomies:
            rows = rd_lab.taxonomy_rows(_taxonomy_store().list_all())
        else:
            rows = _radar_rows()
        result = rd_lab.import_rows(require_dsn(get_settings()), rows)
    except rd_lab.CatalogError as e:
        raise _fail(str(e)) from e
    typer.echo(result.line())


@theme_catalog_app.command("list")
def list_candidates(status: Status | None = typer.Option(None, "--status", help="Only candidates with this status.")) -> None:
    """One line per candidate, then the count."""
    records = rd_lab.load_records(require_dsn(get_settings()))
    typer.echo("\n".join(rd_lab.list_lines(records, status.value if status else None)))


@theme_catalog_app.command("draft")
def draft_candidates(
    limit: int = typer.Option(10, "--limit", help="How many candidates to draft, 1 to 50."),
    method: DraftMethod = typer.Option(DraftMethod.industry_anchored, "--method", help="How each theme is derived."),
    retry_failed: bool = typer.Option(False, "--retry-failed", help="Draft the failed candidates again too."),
) -> None:
    """Draft candidates into draft taxonomies with theme graphs; one failing candidate does not stop the rest."""
    settings = get_settings()
    try:
        make = rd_lab.make_drafter(_taxonomy_store(), settings, DerivationMethod(method.value))
        rd_lab.run_draft(require_dsn(settings), make, limit, retry_failed, typer.echo)
    except rd_lab.CatalogError as e:
        raise _fail(str(e)) from e


@theme_catalog_app.command("suggest-merges")
def suggest_merges() -> None:
    """Ask a model which open candidates look like the same theme; writes nothing."""
    records = rd_lab.load_records(require_dsn(get_settings()))
    lines = asyncio.run(rd_lab.suggest_merges(records, build_llm_client(get_settings())))
    typer.echo("\n".join(lines))


@theme_catalog_app.command("merge")
def merge(keep_id: str = typer.Argument(...), drop_id: str = typer.Argument(...)) -> None:
    """Merge the second candidate into the first: it gets the sources and the second becomes `merged`."""
    try:
        rd_lab.merge_candidates(require_dsn(get_settings()), keep_id, drop_id)
    except rd_lab.CatalogError as e:
        raise _fail(str(e)) from e
    typer.echo(f"merged {drop_id} into {keep_id}")


@theme_catalog_app.command("gaps")
def gaps() -> None:
    """List the EXIOBASE sectors that no taxonomy's latest version covers."""
    report = rd_lab.sector_gaps(_taxonomy_store().list_all())
    lines = [f"{sector}  NACE {', '.join(codes)}" for sector, codes in report.uncovered.items()]
    typer.echo("\n".join([*lines, f"covered {report.covered} of {report.total} sectors"]))


@theme_catalog_app.command("track")
def track(candidate_id: str = typer.Argument(...)) -> None:
    """Track a drafted candidate whose taxonomy has a ratified version (spec theme-tracking)."""
    try:
        line = rd_lab.track_candidate(require_dsn(get_settings()), _taxonomy_store(), candidate_id)
    except rd_lab.CatalogError as e:
        raise _fail(str(e)) from e
    typer.echo(line)


@theme_catalog_app.command("untrack")
def untrack(candidate_id: str = typer.Argument(...)) -> None:
    """Stop tracking a candidate; its stored weeks stay."""
    try:
        rd_lab.untrack_candidate(require_dsn(get_settings()), candidate_id)
    except rd_lab.CatalogError as e:
        raise _fail(str(e)) from e
    typer.echo(f"stopped tracking {candidate_id}")
