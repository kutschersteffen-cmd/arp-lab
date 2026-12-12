"""The analyst brief (spec analyst-agent-lab, slice B): a question becomes an `AnalystBrief` without a model call.

The theme is the catalog candidate whose name the question names, in English or through a German synonym.
`BriefStore` keeps briefs as JSON documents in `app_documents`, namespace `analyst_briefs` (decision D4).
"""

from __future__ import annotations

import re

from pydantic import BaseModel

from arp.analyst.models import AnalystBrief, BriefTheme, ThemeStatus
from arp.db.json_document_repo import JsonDocumentRepo
from arp.domains.rd_lab.public import CATALOG_MERGED, TaxonomyStore
from arp.domains.rd_lab.public import catalog_normalise as normalise
from arp.platform.cost_tracker import estimate_cost_usd
from arp.platform.llm.base import LLMClient, LLMUsage

NAMESPACE = "analyst_briefs"
MAX_PHRASES = 8

# German word (in a normalised question) -> the exact catalog name it stands for. A word the table lacks goes to the
# model fallback in `new_brief`, so this list needs no entry for every theme.
GERMAN_SYNONYMS = {
    "netzspeicher": "Grid-scale battery storage",
    "stromspeicher": "Grid-scale battery storage",
    "batteriespeicher": "Grid-scale battery storage",
    "elektrolyseure": "Electrolysers",
    "wärmepumpen": "Heat pump installation",
    "netzausrüstung": "Smart Grid Infrastructure",
    "stromnetze": "Electricity transmission and distribution",
    "rechenzentren": "Data Centers and Digital Real Estate",
    "kühlung": "Efficient space cooling",
    "halbleiter": "Semiconductors",
    "windturbinen": "Onshore wind",
    "windkraft": "Wind Energy",
    "ladeinfrastruktur": "EV charging",
    "ladesäulen": "EV charging",
    "wasserstoff": "Hydrogen Economy",
    "kernenergie": "Nuclear fission power",
    "festkörperbatterien": "Solid-state batteries",
    "kreislaufwirtschaft": "Circular Economy",
}
GERMAN_ONLY = {"für", "und", "mir", "bewerte", "baue", "erstelle", "universum", "bitte", "welche"}
# Words of a question that say nothing about the theme (German and English), besides GERMAN_ONLY and GERMAN_COMMON.
FILLER = {
    "build", "make", "create", "rate", "rank", "screen", "them", "universe", "companies", "company", "global", "listed",
    "worldwide", "weltweit", "unternehmen", "firmen", "bewerten", "alle", "über", "von", "den", "dem", "für", "the", "and", "for", "with",
}
REGIONS = {"eu", "us", "uk", "de", "jp", "cn"}  # the short words that narrow a theme: "Netzspeicher in der EU"
GERMAN_COMMON = {"ein", "eine", "einen", "die", "der", "das", "es", "mit", "ohne", "zum", "zur"}
FILLER |= GERMAN_ONLY | GERMAN_COMMON
PICK_SYSTEM = """\
You pick the one theme of a catalog that a research question is about. Answer with the theme's exact name from the
list, or null when no theme fits. Themes, one per line as `<name>: <description>`:
{themes}
"""


class ThemePick(BaseModel):
    name: str | None = None


def language_of(question: str) -> str:
    words = set(normalise(question).split())
    return "de" if words & GERMAN_ONLY or len(words & GERMAN_COMMON) >= 2 or re.search(r"[äöüß]", question) else "en"


def _tokens(text: str) -> set[str]:
    return set(normalise(text).split())


def _theme_of(cid: str, records: dict[str, dict], taxonomies: TaxonomyStore) -> BriefTheme:
    record = records[cid]
    taxonomy = taxonomies.latest_ratified(record["taxonomy_id"]) if record.get("taxonomy_id") else None
    return BriefTheme(
        catalog_id=cid,
        name=record["name"],
        taxonomy_id=taxonomy.taxonomy_id if taxonomy else None,
        taxonomy_version=taxonomy.version if taxonomy else None,
        status=ThemeStatus.RATIFIED if taxonomy else ThemeStatus.DRAFT,
    )


def _ids_by_name(records: dict[str, dict]) -> dict[str, str]:
    """Normalised name -> candidate id, merged candidates left out (the first id wins a duplicate name)."""
    ids: dict[str, str] = {}
    for cid, record in sorted(records.items()):
        if record["status"] != CATALOG_MERGED:
            ids.setdefault(normalise(record["name"]), cid)
    return ids


def match_theme(question: str, records: dict[str, dict], taxonomies: TaxonomyStore) -> BriefTheme:
    """The catalog candidate the question names: one whose name words all appear in it, or the one a German synonym
    stands for; the longest name wins, then the candidate id. No candidate gives status `missing`."""
    text = normalise(question)
    words = _tokens(text)
    ids = _ids_by_name(records)
    hits = {name for name in ids if _tokens(name) <= words}
    hits |= {normalise(english) for german, english in GERMAN_SYNONYMS.items() if normalise(german) in text} & ids.keys()
    if not hits:
        return BriefTheme()
    best = max(hits, key=lambda name: (len(_tokens(name)), ids[name]))
    return _theme_of(ids[best], records, taxonomies)


async def pick_theme(
    question: str, records: dict[str, dict], taxonomies: TaxonomyStore, llm: LLMClient
) -> tuple[BriefTheme, LLMUsage | None]:
    """One model call that picks a catalog name for a question the table did not resolve, with the call's usage. A name
    that is not in the catalog, or a failing model, gives `missing`: the brief never fails because of this step."""
    ids = _ids_by_name(records)
    themes = "\n".join(f"{records[cid]['name']}: {records[cid]['description'][:100]}" for cid in ids.values())
    try:
        pick, usage = await llm.complete_structured(
            system=PICK_SYSTEM.format(themes=themes), prompt=question, output_model=ThemePick
        )
    except Exception:  # noqa: BLE001 - nothing the model call raised may fail the brief
        return BriefTheme(), None
    cid = ids.get(normalise(pick.name)) if pick.name else None
    return (_theme_of(cid, records, taxonomies) if cid else BriefTheme()), usage


NARROW_SYSTEM = """\
A research question names a theme of a catalog. When the question is narrower than the theme (one part of its value
chain, one kind of company, one region), answer with short English phrases: `include` for what companies in scope are
about, `exclude` for the kinds of company in the theme that are out of scope. When the question covers the whole theme,
answer with two empty lists. At most 8 phrases each.
"""


class Narrowing(BaseModel):
    include: list[str] = []
    exclude: list[str] = []


async def narrow_theme(
    question: str, theme: BriefTheme, records: dict[str, dict], llm: LLMClient
) -> tuple[Narrowing, LLMUsage | None]:
    """One model call: what the question narrows the theme to, as include and exclude phrases, with the call's usage. A
    failing model gives no narrowing, the brief never fails because of this step."""
    description = records[theme.catalog_id]["description"]
    try:
        narrowing, usage = await llm.complete_structured(
            system=NARROW_SYSTEM, prompt=f"Question: {question}\nTheme: {theme.name}: {description}", output_model=Narrowing
        )
    except Exception:  # noqa: BLE001 - nothing the model call raised may fail the brief
        return Narrowing(), None
    return Narrowing(include=narrowing.include[:MAX_PHRASES], exclude=narrowing.exclude[:MAX_PHRASES]), usage


def words_beyond_theme(question: str, theme: BriefTheme) -> bool:
    """Whether the question says more than the theme: a word that is neither filler, nor a word of the theme's name, nor
    a German synonym of that name. Words of two letters or fewer count only when they are a region (`eu`, `us`).
    A question without such a word covers the whole theme and needs no narrowing call."""
    name = normalise(theme.name or "")
    known = _tokens(name) | {w for german, english in GERMAN_SYNONYMS.items() if normalise(english) == name for w in _tokens(german)}
    return any((len(w) > 2 or w in REGIONS) and w not in known and w not in FILLER for w in _tokens(question))


async def new_brief(
    question: str, records: dict[str, dict], taxonomies: TaxonomyStore, llm: LLMClient | None, original: str | None = None
) -> AnalystBrief:
    """`question` is the one to resolve (a router may have rewritten it); `original` is what the person typed, when it
    differs: the theme is looked up in both, the language is read from the original. The model calls the brief made
    (theme pick, narrowing) are counted in `prep_calls` and `prep_cost_usd`, which the run adds to its own cost."""
    typed = original or question
    text = question if typed == question else f"{typed}\n{question}"
    usages: list[LLMUsage | None] = []
    theme = match_theme(text, records, taxonomies)
    if theme.status == ThemeStatus.MISSING and llm is not None:
        theme, usage = await pick_theme(text, records, taxonomies, llm)
        usages.append(usage)
    narrowing = Narrowing()
    if theme.catalog_id and llm is not None and words_beyond_theme(text, theme):
        narrowing, usage = await narrow_theme(text, theme, records, llm)
        usages.append(usage)
    spent = [u for u in usages if u is not None]
    return AnalystBrief(
        question=question, original=None if typed == question else typed, language=language_of(typed), theme=theme, include=narrowing.include, exclude=narrowing.exclude,
        prep_calls=len(spent), prep_cost_usd=round(sum(estimate_cost_usd(u.model, u) for u in spent), 6),
    )


class BriefStore:
    def __init__(self, dsn: str) -> None:
        self._repo = JsonDocumentRepo(dsn, NAMESPACE)

    def save(self, brief: AnalystBrief) -> None:
        self._repo.put(brief.brief_id, brief.model_dump(mode="json"))

    def get(self, brief_id: str) -> AnalystBrief | None:
        payload = self._repo.get(brief_id)
        return AnalystBrief.model_validate(payload) if payload else None

    def claim_prep(self, brief_id: str) -> bool:
        """True for the first caller: the run that takes the brief's own model calls into its cost. Later runs get False."""
        first: list[bool] = []

        def mark(stored: dict | None) -> dict:
            first.append(not stored.get("prep_counted", False))
            return {**stored, "prep_counted": True}

        self._repo.update(brief_id, mark)
        return first[0]

    def list(self) -> list[AnalystBrief]:
        """Every brief, newest first."""
        briefs = [AnalystBrief.model_validate(payload) for _, payload in self._repo.list_items()]
        return sorted(briefs, key=lambda b: (b.created_at, b.brief_id), reverse=True)
