from __future__ import annotations

from pathlib import Path
from typing import Literal

import typer

from arp.config import get_settings
from arp.core.errors import ClientInputError
from arp.db.session import require_dsn
from arp.stewardship.intake import IntakeReport, intake_engagements, intake_votes
from arp.stewardship.intake_excel import read_workbook

stewardship_app = typer.Typer(help="Stewardship data: intake workbooks, demo seed, and N-PX vote loading.")


@stewardship_app.command("intake")
def intake_cmd(file: Path = typer.Argument(..., exists=True, dir_okay=False), kind: Literal["engagements", "votes"] = typer.Option(..., "--kind")) -> None:
    """Load an engagement or vote workbook (see GET /api/stewardship/intake/template); exits 1 when any row is rejected."""
    batch, bad = read_workbook(file.read_bytes(), kind)
    if bad:  # nothing is written when the workbook itself is wrong
        report = IntakeReport(rejected=bad)
    else:
        dsn = require_dsn(get_settings())
        report = intake_votes(batch["votes"], dsn, "excel", excel_rows=True) if kind == "votes" else intake_engagements(batch, dsn, "excel", excel_rows=True)
    for r in report.rejected:
        typer.echo(f"{r.sheet} row {r.row} {r.field}: {r.reason}", err=True)
    typer.echo(f"created {report.created}, updated {report.updated}, unchanged {report.unchanged}, rejected {len(report.rejected)}")
    if report.rejected:
        raise typer.Exit(1)


@stewardship_app.command("seed-demo")
def seed_demo_cmd(
    companies: int = typer.Option(400, "--companies", help="How many MSCI World companies (heaviest first)."),
    seed: int = typer.Option(7, "--seed", help="Same seed: re-run changes nothing. Other seed: replaces the demo rows."),
) -> None:
    """Write SIMULATED VOICE engagements, objectives and activities (source mock_voice_seed); run `arp showcase load` first."""
    from arp.stewardship.seed_demo import seed_demo

    counts = seed_demo(require_dsn(get_settings()), companies, seed)
    typer.echo(", ".join(f"{k} {v}" for k, v in counts.items()))


@stewardship_app.command("load-npx")
def load_npx_cmd(directory: Path = typer.Argument(..., help="Folder with the N-PX CSVs, e.g. data/voting/npx_urth/.")) -> None:
    """Load N-PX vote CSVs into the vote ledger (source npx_urth_demo); safe to re-run, never fetches."""
    from arp.stewardship.npx_load import load_npx

    try:
        counts = load_npx(directory, require_dsn(get_settings()))
    except ClientInputError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(1) from exc
    typer.echo(f"meetings {counts['meetings']}, items {counts['items']}, decisions {counts['decisions']} created")


@stewardship_app.command("seed-expectations")
def seed_expectations_cmd() -> None:
    """Insert the 12 default house expectations (two per programme); re-running adds nothing."""
    from arp.db.session import transaction
    from arp.domains.stewardiq import lifecycle

    with transaction(require_dsn(get_settings())) as s:
        inserted, present = lifecycle.seed_expectations(s)
    typer.echo(f"Seeded {inserted} expectations ({present} already present)")


@stewardship_app.command("voice-demo-seed")
def voice_demo_seed_cmd() -> None:
    """Write six demo engagements (source voice_demo) covering every FIR VOICE Layer A gate; safe to re-run."""
    from arp.domains.stewardiq.public import voice_demo_seed

    try:
        counts = voice_demo_seed(require_dsn(get_settings()))
    except ClientInputError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(1) from exc
    typer.echo(f"voice demo: {counts['engagements']} engagements, {counts['assessments']} assessments")
