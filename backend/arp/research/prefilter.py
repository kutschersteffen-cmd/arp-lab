"""A model-free shortlist before a theme run: how densely each company's indexed report talks about each activity.

Density = the company's chunks that match the activity's seed keywords (plus their German terms), divided by all its
chunks, from Postgres full-text over the report index (`document_chunks`, filled by the annual-report index job). It
needs that index: a company with no indexed report scores 0 and is left out."""

from __future__ import annotations

import json
from pathlib import Path

from sqlalchemy import func, select

from arp.config import Settings
from arp.db.postgres_models import DocumentChunkModel as Chunk
from arp.db.session import require_dsn, transaction
from arp.retrieval.evidence import keyword_tsquery
from arp.retrieval.keywords_de import with_german
from arp.retrieval.sections import CHUNKER_VERSION
from arp.schemas.common import CompanyRef
from arp.schemas.thematic import ThemeDefinition

FILE = "prefilter.json"


class EmptyShortlist(ValueError):
    """No company has an indexed report that matches the theme's keywords."""


PairScores = dict[tuple[str, str], float]  # (company_id, activity_id) -> density


def pair_densities(theme: ThemeDefinition, company_ids: list[str], settings: Settings) -> PairScores:
    """Every pair with at least one matching chunk; the rest have density 0."""
    scope = (Chunk.chunker_version == CHUNKER_VERSION, Chunk.company_id.in_(company_ids))
    scores: PairScores = {}
    with transaction(require_dsn(settings)) as session:
        totals = dict(session.execute(select(Chunk.company_id, func.count()).where(*scope).group_by(Chunk.company_id)).all())
        for activity in theme.activities:
            query = keyword_tsquery(with_german(activity.seed_keywords))
            if query is None:
                continue
            hits = select(Chunk.company_id, func.count()).where(*scope, Chunk.tsv.op("@@")(func.to_tsquery("simple", query)))
            for company_id, n in session.execute(hits.group_by(Chunk.company_id)):
                scores[(company_id, activity.activity_id)] = n / totals[company_id]
    return scores


def shortlist(
    theme: ThemeDefinition, companies: list[CompanyRef], top: int, settings: Settings,
) -> tuple[list[CompanyRef], PairScores]:
    """The `top` companies with the highest summed density (best first, ties by company_id), none without a hit; and
    the density of each of their pairs."""
    scores = pair_densities(theme, [c.company_id for c in companies], settings)
    total: dict[str, float] = {}
    for (company_id, _), density in scores.items():
        total[company_id] = total.get(company_id, 0.0) + density
    kept = sorted((c for c in companies if c.company_id in total), key=lambda c: (-total[c.company_id], c.company_id))[:top]
    kept_ids = {c.company_id for c in kept}
    return kept, {pair: d for pair, d in scores.items() if pair[0] in kept_ids}


def save(run_dir: Path, scores: PairScores, *, of: int) -> None:
    """`of` = how many companies the shortlist was cut from."""
    pairs = [{"company_id": c, "activity_id": a, "density": d} for (c, a), d in sorted(scores.items())]
    (run_dir / FILE).write_text(json.dumps({"companies_considered": of, "pairs": pairs}, indent=2))


def load(run_dir: Path) -> PairScores | None:
    """The saved densities, or None for a run without a prefilter."""
    path = run_dir / FILE
    if not path.exists():
        return None
    return {(p["company_id"], p["activity_id"]): p["density"] for p in json.loads(path.read_text())["pairs"]}
