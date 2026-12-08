"""The six steps of an analyst run (spec analyst-agent-lab, slice C). Each is `async (package, llm) -> None`.

`theme_resolve`, `universe` and `fill_gaps` read what the lab already holds (catalog theme, the theme run of its taxonomy,
the document index). `rating`, `check` and `deck` call the ports slices D, E and F register (`ports.py`).
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Mapping
from functools import cache
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from arp.analyst.check import numbers_in
from arp.analyst.models import (
    AnalystPackage,
    Claim,
    ClaimVerdict,
    Evidence,
    Rating,
    Role,
    ThemeStatus,
    UniverseMember,
    Verdict,
)
from arp.analyst.ports import PORTS, call_port
from arp.analyst.run import Step, StopRun
from arp.analyst.scoring import norm
from arp.config import Settings
from arp.db.runs import RunStore
from arp.domains.rd_lab.public import load_theme_run_matches
from arp.platform.llm.base import LLMClient
from arp.schemas.common import JobStatus
from arp.schemas.thematic import CompanyMatch, ExposureEstimate, MatchVerdict

log = logging.getLogger(__name__)

_ROLE = {ExposureEstimate.PURE_PLAY: Role.PURE_PLAY, ExposureEstimate.SIGNIFICANT: Role.SIGNIFICANT, ExposureEstimate.MINOR: Role.MINOR}
_STRENGTH = {Role.PURE_PLAY: 3, Role.SIGNIFICANT: 2, Role.MINOR: 1}


async def theme_resolve(package: AnalystPackage, llm: LLMClient) -> None:
    theme = package.brief.theme
    if theme.status == ThemeStatus.MISSING:
        raise StopRun("cold_theme", "Thema nicht im Katalog")
    if theme.taxonomy_id is None:
        raise StopRun("cold_theme", "Thema ist noch nicht ratifiziert")


def members_from_matches(matches: list[CompanyMatch], exclude: list[str]) -> list[UniverseMember]:
    """One member per included company, at its strongest role, with the grounded citations that carry a page as evidence."""
    skip = {e.casefold() for e in exclude}
    best: dict[str, tuple[Role, CompanyMatch]] = {}
    evidence: dict[str, list[Evidence]] = {}
    for m in matches:
        role = _ROLE.get(m.exposure_estimate)
        if m.verdict != MatchVerdict.INCLUDE or role is None or {m.name.casefold(), (m.ticker or "").casefold()} & skip:
            continue
        if m.company_id not in best or _STRENGTH[role] > _STRENGTH[best[m.company_id][0]]:
            best[m.company_id] = (role, m)
        evidence.setdefault(m.company_id, []).extend(
            Evidence(doc_id=c.doc_id, page=c.page, quote=c.quote) for c in m.citations if c.grounded and c.page is not None)
    return [UniverseMember(company_id=cid, name=m.name, role=role, reason=m.adjudicator_rationale.split(". ")[0].strip(),
                           evidence=_unique(evidence[cid])) for cid, (role, m) in best.items()]


def _unique(items: list[Evidence]) -> list[Evidence]:
    return list({(e.doc_id, e.page, e.quote): e for e in items}.values())


MAX_OFF_LEDGER = 15
HOLDINGS = Path(__file__).resolve().parents[3] / "data" / "holdings"
WORLD_HOLDINGS, EM_HOLDINGS = HOLDINGS / "MSCI_World.xlsx", HOLDINGS / "MSCI_EM.xlsx"


class OffLedgerCompany(BaseModel):
    name: str
    country: str | None = None
    ticker: str | None = None
    isin: str | None = None
    role: Role = Role.PURE_PLAY
    reason: str


class OffLedgerProposals(BaseModel):
    companies: list[OffLedgerCompany] = Field(default_factory=list)


@cache
def holdings_index(path: Path) -> tuple[frozenset[str], frozenset[str]]:
    """Normalised names and upper-case ISINs of an index holdings file (slice G's reader: shares only); empty when the file is missing."""
    if not path.exists():
        return frozenset(), frozenset()
    from arp.retrieval.annual_index import read_universe_file

    refs = read_universe_file(path)
    return frozenset(norm(r.name) for r in refs), frozenset(r.isin.upper() for r in refs if r.isin)


def index_of(name: str, isin: str | None) -> Literal["world", "em", "other"]:
    for label, path in (("world", WORLD_HOLDINGS), ("em", EM_HOLDINGS)):
        names, isins = holdings_index(path)
        if norm(name) in names or (isin or "").upper() in isins:
            return label
    return "other"


def ledger_ids(proposed: list[OffLedgerCompany]) -> dict[str, str]:
    """Proposal name -> ledger company UUID, for the proposals the ledger already knows: by ISIN first, then by the
    normalised name. Registers nothing; a company the index reader (slice G) registered is found here."""
    from sqlalchemy import select

    from arp.db.companies import lookup
    from arp.db.models import Company, IdScheme
    from arp.db.session import transaction

    found: dict[str, str] = {}
    with transaction() as session:
        by_name = {norm(name): str(cid) for cid, name in session.execute(select(Company.id, Company.name))}
        for c in proposed[:MAX_OFF_LEDGER]:
            by_isin = lookup(session, IdScheme.ISIN, c.isin) if c.isin else None
            cid = str(by_isin) if by_isin else by_name.get(norm(c.name))
            if cid:
                found[c.name] = cid
    return found


def off_ledger_members(proposed: list[OffLedgerCompany], known: list[UniverseMember], exclude: list[str],
                       ledger: Mapping[str, str] | None = None) -> list[UniverseMember]:
    """The proposals that are not already members (same name, ISIN or ledger company) and not excluded. A proposal the
    ledger knows (`ledger`: name -> UUID) becomes a ledger member with that id, so it gets a band and its report is found;
    any other is outside the ledger. A proposed ISIN that neither the ledger nor a holdings file knows is dropped."""
    ledger = ledger or {}
    seen = {norm(m.name) for m in known} | {m.isin.upper() for m in known if m.isin} | {norm(e) for e in exclude}
    taken = {m.company_id for m in known if m.company_id}
    members: list[UniverseMember] = []
    for c in proposed[:MAX_OFF_LEDGER]:
        cid = ledger.get(c.name)
        keys = {norm(c.name), (c.isin or "").upper()} - {""}
        if keys & seen or (cid and cid in taken):
            continue
        seen |= keys
        taken.add(cid)
        index = index_of(c.name, c.isin)
        listed = (c.isin or "").upper() in holdings_index(WORLD_HOLDINGS)[1] | holdings_index(EM_HOLDINGS)[1]
        isin = c.isin if cid or listed else None  # an ISIN that neither the ledger nor a holdings file knows may be invented
        members.append(UniverseMember(company_id=cid, name=c.name, role=c.role, reason=c.reason, in_ledger=cid is not None,
                                      index=index, isin=isin, ticker=c.ticker, country=c.country))
    return members


async def propose_off_ledger(package: AnalystPackage, llm: LLMClient) -> list[OffLedgerCompany]:
    """One model call: listed companies outside the ledger that belong to the theme (spec D3), such as pure plays."""
    brief = package.brief
    known = ", ".join(m.name for m in package.universe) or "none"
    proposals, _ = await llm.complete_structured(
        system="You are an equity analyst. Name listed companies; never invent one. Answer with the schema only.",
        prompt=(f"Theme: {brief.theme.name or brief.question}. Include: {', '.join(brief.include) or 'none'}. "
                f"Already in the universe: {known}.\nPropose up to {MAX_OFF_LEDGER} further listed companies, small caps "
                "included, that are pure plays or significant players in this theme and are not in the list above. For each: "
                "name, country, ticker and ISIN if you know them, role (pure_play, significant or minor) and one sentence why."),
        output_model=OffLedgerProposals)
    return proposals.companies


def universe_step(run_store: RunStore) -> Step:
    """The members of the newest finished theme run of the brief's taxonomy version."""

    async def universe(package: AnalystPackage, llm: LLMClient) -> None:
        theme = package.brief.theme
        runs = [r for r in run_store.list_runs("theme") if r.status == JobStatus.COMPLETED
                and r.params.get("taxonomy_id") == theme.taxonomy_id and r.params.get("taxonomy_version") == theme.taxonomy_version]
        if not runs:
            raise StopRun("cold_theme", "Kein Themenlauf für die Taxonomie vorhanden")
        newest = max(runs, key=lambda r: r.created_at)
        matches = await asyncio.to_thread(load_theme_run_matches, run_store, newest.run_id)
        package.universe = members_from_matches(matches or [], package.brief.exclude)
        proposed = await propose_off_ledger(package, llm)
        known = await asyncio.to_thread(ledger_ids, proposed)
        package.universe += off_ledger_members(proposed, package.universe, package.brief.exclude, known)

    return universe


def fill_gaps_step(settings: Settings) -> Step:
    """One page of evidence from the document index for each member that came without any; no model call."""

    async def fill_gaps(package: AnalystPackage, llm: LLMClient) -> None:
        from arp.retrieval.evidence import EvidenceRequest, find_evidence

        query = " ".join([package.brief.theme.name or package.brief.question, *package.brief.include])
        for member in (m for m in package.universe if not m.evidence):
            if member.company_id is None:  # only reports G has indexed under a ledger id count; "Bericht im Lauf holen" is not built
                package.open_points.append(f"Kein Bericht: {member.name}")
                continue
            key = member.company_id
            try:
                request = EvidenceRequest(company_id=key, query=query, k=1)
                found = (await asyncio.to_thread(find_evidence, request, settings)).passages  # off the loop: the time budget can cut in
            except Exception:  # a company without an index must not end the run; it becomes an open point
                log.warning("no evidence search for %s", key, exc_info=True)
                found = []
            if found:
                member.evidence = [Evidence(doc_id=found[0].doc_id, page=found[0].page, quote=found[0].text[:300])]
            else:
                package.open_points.append(f"Kein Seitenbeleg für {member.name}")

    return fill_gaps


async def rating(package: AnalystPackage, llm: LLMClient) -> None:
    result = await call_port(PORTS.rate, package.brief, package.universe, llm=llm)
    package.rating = Rating.model_validate(result, from_attributes=True)
    unrated = [m.name for m in package.universe if m.company_id is None]
    if unrated:
        package.open_points.append(f"Ohne Band (nicht im Ledger): {', '.join(unrated)}")
    package.open_points.extend(result.get("notes", []) if isinstance(result, dict) else getattr(result, "notes", []))  # D's notes


def claims_from_universe(universe: list[UniverseMember]) -> list[Claim]:
    """One claim per member: why it belongs to the theme, with the numbers in that sentence and the pages it cites."""
    return [Claim(claim_id=f"claim_{i}", text=f"{m.name}: {m.reason}", numbers=list(dict.fromkeys(numbers_in(m.reason))),
                  evidence=m.evidence) for i, m in enumerate(universe, 1)]


async def check(package: AnalystPackage, llm: LLMClient) -> None:
    package.claims = claims_from_universe(package.universe)
    verdicts = await call_port(PORTS.check, package.claims, llm=llm)
    package.verdicts = [ClaimVerdict.model_validate(v, from_attributes=True) for v in verdicts]
    text = {c.claim_id: c.text for c in package.claims}
    for v in package.verdicts:
        if v.verdict == Verdict.UNSUPPORTED:
            package.open_points.append(f"Nicht belegt: {text[v.claim_id]}")
        elif v.verdict == Verdict.NO_EVIDENCE:
            package.open_points.append(f"Ohne Beleg: {text[v.claim_id]}")


async def deck(package: AnalystPackage, llm: LLMClient) -> None:
    package.report_id = await call_port(PORTS.deck, package, llm=llm)


def default_steps(run_store: RunStore, settings: Settings) -> Mapping[str, Step]:
    """Every step whose implementation exists; a port nobody registered yet leaves its step out (the run marks it skipped)."""
    steps: dict[str, Step] = {"theme_resolve": theme_resolve, "universe": universe_step(run_store), "fill_gaps": fill_gaps_step(settings)}
    for name, step, port in (("rating", rating, PORTS.rate), ("check", check, PORTS.check), ("deck", deck, PORTS.deck)):
        if port is not None:
            steps[name] = step
    return steps
