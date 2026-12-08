"""The analyst brief (spec analyst-agent-lab, slice B): a question becomes an `AnalystBrief` without a model call.

The theme is the catalog candidate whose name the question names, in English or through a German synonym.
`BriefStore` keeps briefs as JSON documents in `app_documents`, namespace `analyst_briefs` (decision D4).
"""

from __future__ import annotations

import re

from arp.analyst.models import AnalystBrief, BriefTheme, ThemeStatus
from arp.db.json_document_repo import JsonDocumentRepo
from arp.domains.rd_lab.public import CATALOG_MERGED, TaxonomyStore
from arp.domains.rd_lab.public import catalog_normalise as normalise

NAMESPACE = "analyst_briefs"

# German phrase in a normalised question -> English words of the catalog name it stands for. Grows with the catalog.
GERMAN_SYNONYMS = {
    "netzspeicher": "grid scale battery storage",
    "stromspeicher": "grid scale battery storage",
    "batteriespeicher": "grid scale battery storage",
    "wasserstoff": "hydrogen",
    "elektrolyseure": "electrolysers",
    "waermepumpen": "heat pumps",
    "wärmepumpen": "heat pumps",
    "kernenergie": "nuclear fission power",
    "festkörperbatterien": "solid state batteries",
    "ladeinfrastruktur": "ev charging",
    "ladesäulen": "ev charging",
    "kreislaufwirtschaft": "circular economy",
    "windkraft": "wind power generation",
}
GERMAN_WORDS = {"für", "und", "mir", "ein", "eine", "einen", "bewerte", "baue", "erstelle", "universum", "die", "der", "das", "es", "mit", "ohne", "zum", "zur"}


def language_of(question: str) -> str:
    words = set(normalise(question).split())
    return "de" if len(words & GERMAN_WORDS) >= 2 or re.search(r"[äöüß]", question) else "en"


def _tokens(text: str) -> set[str]:
    return set(normalise(text).split())


def match_theme(question: str, records: dict[str, dict], taxonomies: TaxonomyStore) -> BriefTheme:
    """The catalog candidate whose name words all appear in the question (after German synonyms are spelled out in
    English); the longest name wins, then the candidate id. No candidate gives status `missing`."""
    text = normalise(question)
    words = _tokens(text)
    for german, english in GERMAN_SYNONYMS.items():
        if normalise(german) in text:
            words |= _tokens(english)
    hits = [
        (len(name_words), cid)
        for cid, record in records.items()
        if record["status"] != CATALOG_MERGED and (name_words := _tokens(record["name"])) and name_words <= words
    ]
    if not hits:
        return BriefTheme()
    _, cid = max(hits, key=lambda hit: (hit[0], hit[1]))
    record = records[cid]
    taxonomy = taxonomies.latest_ratified(record["taxonomy_id"]) if record.get("taxonomy_id") else None
    return BriefTheme(
        catalog_id=cid,
        name=record["name"],
        taxonomy_id=taxonomy.taxonomy_id if taxonomy else None,
        taxonomy_version=taxonomy.version if taxonomy else None,
        status=ThemeStatus.RATIFIED if taxonomy else ThemeStatus.DRAFT,
    )


def new_brief(question: str, records: dict[str, dict], taxonomies: TaxonomyStore) -> AnalystBrief:
    return AnalystBrief(question=question, language=language_of(question), theme=match_theme(question, records, taxonomies))


class BriefStore:
    def __init__(self, dsn: str) -> None:
        self._repo = JsonDocumentRepo(dsn, NAMESPACE)

    def save(self, brief: AnalystBrief) -> None:
        self._repo.put(brief.brief_id, brief.model_dump(mode="json"))

    def get(self, brief_id: str) -> AnalystBrief | None:
        payload = self._repo.get(brief_id)
        return AnalystBrief.model_validate(payload) if payload else None

    def list(self) -> list[AnalystBrief]:
        """Every brief, newest first."""
        briefs = [AnalystBrief.model_validate(payload) for _, payload in self._repo.list_items()]
        return sorted(briefs, key=lambda b: (b.created_at, b.brief_id), reverse=True)
