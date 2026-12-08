from __future__ import annotations

import asyncio
from pathlib import Path

import typer

from arp.config import get_settings

transition_intel_app = typer.Typer(help="Transition Intel workbench: the research agents' drafting golden set.")


@transition_intel_app.command("draft-golden")
def draft_golden(
    cases: Path = typer.Option(Path("tests/golden/transition_intel"), help="A JSONL file, or a folder of them: one "
                               "{id, kind, target, source_text, expected} object per line."),
    min_precision: float = typer.Option(..., "--min-precision", help="Exit 1 below this precision."),
) -> None:
    """Run each case through its drafting agent with the configured model; precision counts kept fields that
    equal the expected value."""
    from arp.domains.transition import public as transition
    from arp.llm.factory import build_llm_client

    settings = get_settings()
    rows = transition.load_draft_golden_cases(cases)
    precision, coverage, results = asyncio.run(transition.score_draft_golden(
        rows, llm=build_llm_client(settings), fuzzy_threshold=settings.grounding_fuzzy_threshold))
    for r in results:
        typer.echo(f"{r['id']}: {r['correct']}/{r['kept']} kept correct, {r['expected']} expected"
                   + ("".join(f"\n  - {m}" for m in r["misses"])))
    typer.echo(f"draft golden: precision {precision:.2f} (min {min_precision}), coverage {coverage:.2f}, "
               f"{len(rows)} cases")
    if not rows or precision < min_precision:
        raise typer.Exit(code=1)
