"""`arp theme-graph`: export a theme graph to JSON or Turtle, import a JSON file into a draft version, check the
approved graph for contradictions (spec theme-knowledge-graph, slices 6 and 7)."""

from __future__ import annotations

import json
from enum import StrEnum
from pathlib import Path

import typer

from arp.cli._shared import _taxonomy_store
from arp.domains.rd_lab import public as rd_lab

theme_graph_app = typer.Typer(help="Export, import and check the theme knowledge graph of a taxonomy version.")


class ExportFormat(StrEnum):
    json = "json"
    turtle = "turtle"


def _fail(message: str) -> typer.Exit:
    typer.echo(message, err=True)
    return typer.Exit(1)


@theme_graph_app.command("export")
def export_graph(
    taxonomy_id: str,
    version: int,
    out: Path = typer.Option(..., "--out", help="File to write."),
    fmt: ExportFormat = typer.Option(ExportFormat.json, "--format", help="json (complete) or turtle (approved only)."),
) -> None:
    """Write the graph of a taxonomy version to a file."""
    try:
        taxonomy = rd_lab.load_taxonomy(_taxonomy_store(), taxonomy_id, version)
        if fmt is ExportFormat.turtle:
            text = rd_lab.export_turtle(taxonomy)
        else:
            text = json.dumps(rd_lab.export_json(taxonomy), indent=2, ensure_ascii=False) + "\n"
    except rd_lab.ThemeGraphError as e:
        raise _fail(str(e)) from e
    try:
        out.write_text(text, encoding="utf-8")
    except OSError as e:
        raise _fail(f"cannot write {out}: {e}") from e


@theme_graph_app.command("import")
def import_graph(taxonomy_id: str, version: int, file: Path) -> None:
    """Add the nodes, edges and entries of an arp-theme-graph/1 file to a draft version, as proposals."""
    try:
        data = json.loads(file.read_text(encoding="utf-8"))
        taxonomy = rd_lab.load_taxonomy(_taxonomy_store(), taxonomy_id, version)
        counts = rd_lab.import_json(taxonomy, data, created_by="cli")
    except rd_lab.ThemeGraphError as e:
        raise _fail(str(e)) from e
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
        raise _fail(f"cannot import {file}: {e}") from e
    typer.echo(f"imported {counts.nodes} nodes, {counts.edges} edges, {counts.entries} entries")


@theme_graph_app.command("check")
def check_graph(taxonomy_id: str, version: int) -> None:
    """Report cycles, mutual displacement, contradicting edges and unreachable nodes in the approved graph."""
    try:
        result = rd_lab.check_graph(rd_lab.load_taxonomy(_taxonomy_store(), taxonomy_id, version))
    except rd_lab.ThemeGraphError as e:
        raise _fail(str(e)) from e
    typer.echo("\n".join(result.lines))
    if result.violations:
        raise typer.Exit(1)
