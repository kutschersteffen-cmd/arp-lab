from __future__ import annotations

import json
from pathlib import Path

import typer

DEFAULT_UNIVERSE = Path(__file__).resolve().parents[3] / "data" / "holdings" / "MSCI_World.xlsx"
analyst_app = typer.Typer(help="The analyst agent prototype (arp-lab).")


@analyst_app.command("eval")
def eval_packages(
    cases: Path = typer.Option(..., help="eval cases, one JSON object per line"),
    packages: Path = typer.Option(..., help="folder with one <case id>.json analyst package per case"),
    universe: Path = typer.Option(
        DEFAULT_UNIVERSE, help="holdings workbook of the base universe; core companies not in it are reported as unreachable"),
    gate: bool = typer.Option(False, "--gate", help="Exit 1 when the totals miss the thresholds."),
    thresholds: Path | None = typer.Option(None, help="JSON {metric: limit}; default thresholds.json next to --cases."),
) -> None:
    """Score each case's package: recall, excluded hits, role accuracy, evidence coverage, rank correlation, time, cost."""
    from arp.analyst import scoring

    base_universe = scoring.load_universe_names(universe)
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
    if not rows:
        typer.echo("no packages scored")
        raise typer.Exit(code=1)
    totals = scoring.aggregate(list(rows.values()))
    typer.echo(scoring.format_row("ALL", totals))
    if not gate:
        return
    limits = json.loads((thresholds or cases.parent / "thresholds.json").read_text(encoding="utf-8"))
    failures = scoring.gate_failures(totals, limits, missing)
    typer.echo("\n".join(failures) or "GATE PASS")
    if failures:
        raise typer.Exit(code=1)
