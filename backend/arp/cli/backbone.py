"""`arp backbone`: import the official classification codes (NACE 2.1, CPA 2.1, HS 2022, CN 2026, EXIOBASE 3) from a
folder of files and show one code with its parent, children and links (spec classification-backbone, slice 1)."""

from __future__ import annotations

from pathlib import Path

import typer

from arp.db.session import transaction
from arp.domains.data_hub import public as data_hub

backbone_app = typer.Typer(help="The official code layer under every theme: NACE, CPA, HS, CN and EXIOBASE.")


@backbone_app.command("import")
def import_codes(
    source: Path = typer.Option(..., "--from", help="The phase2-sources folder (NACE, CPA and CN/HS files)."),
) -> None:
    """Replace the backbone tables with the codes and links in the folder; reads local files only."""
    try:
        lines = data_hub.import_backbone(source)
    except data_hub.MissingFile as e:
        typer.echo(str(e))
        raise typer.Exit(2) from e
    except data_hub.DuplicateCode as e:
        typer.echo(str(e))
        raise typer.Exit(1) from e
    typer.echo("\n".join(lines))


@backbone_app.command("show")
def show_code(scheme: str, code: str) -> None:
    """One code with its label, parent, number of children and links."""
    with transaction() as session:
        found = data_hub.lookup_backbone_code(session, scheme, code)
    if found is None:
        typer.echo(f"unknown code {scheme} {code}")
        raise typer.Exit(1)
    typer.echo(f"{scheme} {code} {found.label}")
    typer.echo(f"parent: {found.parent.code} {found.parent.label}" if found.parent else "parent: -")
    typer.echo(f"children: {len(found.children)}")
    for link in found.links:
        typer.echo(f"link: {link.kind} {link.scheme} {link.code} {link.label}")
