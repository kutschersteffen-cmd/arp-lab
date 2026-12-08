"""`arp theme-tracking`: measure the tracked catalog themes on a week's signal texts and list the trends (spec
theme-tracking, slice 1)."""

from __future__ import annotations

import typer

from arp.cli._shared import _taxonomy_store
from arp.config import get_settings
from arp.db.session import require_dsn
from arp.domains.rd_lab import public as rd_lab
from arp.emerging_themes.pipeline import current_period
from arp.emerging_themes.signal_store import SignalStore

theme_tracking_app = typer.Typer(help="How the tracked catalog themes develop in the week's news and filings.")


def _fail(message: str) -> typer.Exit:
    typer.echo(message, err=True)
    return typer.Exit(1)


@theme_tracking_app.command("run")
def run(period: str | None = typer.Option(None, "--period", help="ISO week such as 2026-W49; the current week by default.")) -> None:
    """Track every tracked theme on the week's texts; a second run of a week replaces the first."""
    dsn = require_dsn(get_settings())
    try:
        document = rd_lab.track_week(dsn, _taxonomy_store(), SignalStore(dsn), period or current_period())
    except rd_lab.TrackingError as e:
        raise _fail(str(e)) from e
    typer.echo(rd_lab.run_line(document))


@theme_tracking_app.command("list")
def list_trends() -> None:
    """One line per tracked theme with its trend flag and latest share."""
    dsn = require_dsn(get_settings())
    try:
        lines = rd_lab.tracking_lines(rd_lab.load_records(dsn), rd_lab.load_documents(dsn))
    except rd_lab.TrackingError as e:
        raise _fail(str(e)) from e
    typer.echo("\n".join(lines))


@theme_tracking_app.command("terms")
def terms() -> None:
    """The extra search terms the radar's EDGAR and GDELT sources take from the tracked definitions."""
    found = rd_lab.tracked_query_terms(get_settings())
    typer.echo("\n".join([*found, f"{len(found)} terms"]))
