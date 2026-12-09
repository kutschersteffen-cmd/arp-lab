from __future__ import annotations

import json
from pathlib import Path

import typer

analyst_app = typer.Typer(help="The analyst agent prototype (arp-lab).")


@analyst_app.command("eval")
def eval_packages(
    cases: Path = typer.Option(..., help="eval cases, one JSON object per line"),
    packages: Path = typer.Option(..., help="folder with one <case id>.json analyst package per case"),
    gate: bool = typer.Option(False, "--gate", help="Exit 1 when the totals miss the thresholds."),
    thresholds: Path | None = typer.Option(None, help="JSON {metric: limit}; default: the AC-19 thresholds."),
    universe: Path | None = typer.Option(
        None, help="holdings workbook of the base universe (data/holdings/MSCI_World.xlsx). Adds recall_in_universe and "
        "reachable n/m (core companies that are in it); recall stays over the whole core list."),
    show_names: bool = typer.Option(False, "--show-names", help="With --universe: list the core companies that are not in it."),
) -> None:
    """Score each case's package: recall, excluded hits, role accuracy, evidence coverage, rank correlation, time, cost."""
    from arp.analyst import scoring

    base_universe = scoring.load_universe_names(universe) if universe else None
    rows: dict[str, dict[str, float]] = {}
    missing: list[str] = []
    for case in scoring.load_cases(cases):
        file = packages / f"{case['id']}.json"
        if not file.exists():
            missing.append(case["id"])
            typer.echo(f"{case['id']:<16}no package")
            continue
        rows[case["id"]] = scoring.score(case, json.loads(file.read_text(encoding="utf-8")), base_universe)
        typer.echo(scoring.format_row(case["id"], rows[case["id"]]))
        if cold := scoring.format_cold(rows[case["id"]]):
            typer.echo(cold)
        if show_names and base_universe is not None:
            typer.echo(f"  not in universe: {', '.join(scoring.unreachable(case, base_universe)) or '-'}")
    if not rows:
        typer.echo("no packages scored")
        raise typer.Exit(code=1)
    totals = scoring.aggregate(list(rows.values()))
    typer.echo(scoring.format_row("ALL", totals))
    if cold := scoring.format_cold(totals):
        typer.echo(cold)
    if not gate:
        return
    limits = json.loads(thresholds.read_text(encoding="utf-8")) if thresholds else scoring.DEFAULT_THRESHOLDS
    try:
        failures = scoring.gate_failures(totals, limits, missing)
    except ValueError as exc:
        raise typer.BadParameter(str(exc), param_hint="--thresholds") from exc
    typer.echo("\n".join(failures) or "GATE PASS")
    if failures:
        raise typer.Exit(code=1)
