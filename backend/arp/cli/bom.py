"""`arp bom`: import a bill-of-materials file into a theme graph and show a product's BoM (spec
strata-electrolyser-pilot, slice 2)."""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path

import typer

from arp.cli._shared import _taxonomy_store
from arp.domains.rd_lab import public as rd_lab

bom_app = typer.Typer(help="Import and show the bills of materials of a theme graph.")


def _number(value: float | None) -> str:
    """`-` for a missing number, else without trailing zeros (`2.5`, `1500`)."""
    return "-" if value is None else format(Decimal(str(value)).normalize(), "f")


def _fail(message: str) -> typer.Exit:
    typer.echo(message, err=True)
    return typer.Exit(1)


@bom_app.command("import")
def import_bom(taxonomy_id: str, version: int, file: Path) -> None:
    """Add the BoMs of an arp-bom/1 file to the graph of a draft taxonomy version, every line as proposed."""
    try:
        boms = rd_lab.parse_file(json.loads(file.read_text(encoding="utf-8")))
        taxonomy = rd_lab.load_taxonomy(_taxonomy_store(), taxonomy_id, version)
        counts = rd_lab.import_boms(taxonomy, boms, created_by="cli")
    except rd_lab.ThemeGraphError as e:
        raise _fail(str(e)) from e
    except (OSError, ValueError) as e:
        raise _fail(f"cannot import {file}: {e}") from e
    typer.echo(f"imported {counts.boms} boms, {counts.lines} lines")


@bom_app.command("show")
def show(taxonomy_id: str, version: int, product: str) -> None:
    """Print the BoM of a product node: one line per number, then its source and quote."""
    try:
        bom = rd_lab.show_bom(rd_lab.load_taxonomy(_taxonomy_store(), taxonomy_id, version), product)
    except rd_lab.ThemeGraphError as e:
        raise _fail(str(e)) from e
    typer.echo(f"{bom.label} ({bom.product})")
    for line in bom.lines:
        numbers = "/".join(_number(v) for v in (line.low, line.central, line.high))
        typer.echo(f"{line.kind}\t{line.component or '-'}\t{numbers}\t{line.unit}\t{line.year}\t{line.status}")
        typer.echo(f"  source: {line.source.url} p{line.source.page}")
        typer.echo(f"  quote: {line.source.quote}")
