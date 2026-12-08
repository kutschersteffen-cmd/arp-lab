"""`arp evidence search`: asks the evidence service (arp/retrieval/evidence.py) the way a workspace does."""

from __future__ import annotations

from enum import StrEnum

import typer

from arp.config import get_settings
from arp.retrieval.evidence import EvidenceRequest, find_evidence
from arp.retrieval.index import resolve_company

evidence_app = typer.Typer(help="The evidence service over the stored document index.")


class Toggle(StrEnum):
    on = "on"
    off = "off"


class ProfileName(StrEnum):
    fulltext = "fulltext"
    lean = "lean"
    rerank = "rerank"


@evidence_app.command("search")
def evidence_search(
    company: str = typer.Option(..., help="Company UUID, universe id or ticker."),
    query: str = typer.Option(..., help="What the passages should answer."),
    keyword: list[str] = typer.Option([], help="Extra search term or phrase; repeatable."),
    doc_type: list[str] = typer.Option([], help="Only documents of this DocType; repeatable."),
    field: str | None = typer.Option(None, help="Field id: its confirmed sections rank first."),
    section_map: Toggle = typer.Option(Toggle.on, help="Rank sections before the whole document."),
    k: int = typer.Option(8, help="How many passages to return."),
    profile: ProfileName | None = typer.Option(None, help="Default: ARP_EVIDENCE_PROFILE."),
    as_json: bool = typer.Option(False, "--json", help="Print the whole evidence package as JSON."),
) -> None:
    """Prints the passages `find_evidence` returns for a company."""
    settings = get_settings()
    company_id = resolve_company(settings, company)
    if company_id is None:
        typer.echo(f"Unknown company: {company}", err=True)
        raise typer.Exit(2)
    request = EvidenceRequest(
        company_id=str(company_id), query=query, keywords=keyword, doc_types=doc_type, field_id=field,
        section_map=section_map is Toggle.on, k=k, profile=profile.value if profile else None)
    package = find_evidence(request, settings)
    if as_json:
        typer.echo(package.model_dump_json(indent=2))
        return
    typer.echo(f"profile {package.profile}, stages {', '.join(package.stages)}, fallbacks {', '.join(package.fallbacks) or '-'}")
    for p in package.passages:
        typer.echo(f"{p.scores.rrf or p.scores.fulltext:.4f}  {p.role} p.{p.page}  {p.doc_id}: {p.text[:100]!r}")
