"""The six steps of an analyst run (spec analyst-agent-lab, slice C). Each is `async (package, llm) -> None`.

`theme_resolve`, `universe` and `fill_gaps` read what the lab already holds (catalog theme, the theme run of its taxonomy,
the document index). `rating`, `check` and `deck` call the ports slices D, E and F register (`ports.py`).
"""

from __future__ import annotations

import asyncio
import logging
import re
from collections.abc import Mapping
from datetime import datetime
from functools import cache
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from arp.analyst.check import numbers_in, unbacked
from arp.analyst.deck import claim_text
from arp.analyst.models import (
    AnalystBrief,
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

_SENTENCE_END = re.compile(r"[.!?](?=\s+[A-Z0-9\"“(])")
_ABBREVIATION = re.compile(
    r"(?:\b[A-Za-z]|\b(?:Inc|Corp|Ltd|Co|No|Nos|vs|St|Dr|Mr|Mrs|Ms|Jr|Sr|Mt|Prof|approx|etc|e\.g|i\.e|bzw|ca|Nr|Abb|ggf|vgl|Hrsg|Mio|Mrd|Tsd))\.$")


def sentences(text: str) -> list[str]:
    """The text cut after ". ", "! " and "? " that precede a capital letter or digit, except after an abbreviation or an
    initial ("U.S. Department", "Tesla Inc. said")."""
    out, start = [], 0
    for m in _SENTENCE_END.finditer(text):
        if m.group() == "." and _ABBREVIATION.search(text[start:m.end()]):
            continue
        out.append(text[start:m.end()].strip())
        start = m.end()
    tail = text[start:].strip()
    return [*out, tail] if tail else out


def first_sentence(text: str) -> str:
    """The first sentence without its closing period; an abbreviation keeps its period ("... in the U.S.")."""
    found = sentences(text)
    first = found[0] if found else ""
    return first[:-1] if first.endswith(".") and not _ABBREVIATION.search(first) else first


def claim_of(member: UniverseMember, claim_id: str = "", evidence: list[Evidence] | None = None) -> Claim:
    """The claim a member makes: why it belongs to the theme (the text without an unbacked figure) with the numbers of the
    rationale as the model wrote it (`unsourced`, when `reason` was rewritten) and the passages it rests on. The numbers
    stay so the checker finds them unbacked and evidence_cov counts them in full."""
    text = member.unsourced or member.reason
    return Claim(claim_id=claim_id, text=claim_text(member), numbers=list(dict.fromkeys(numbers_in(text))),
                 evidence=member.passages if evidence is None else evidence)


def _backs(member: UniverseMember, quote: str) -> bool:
    """With this quote added to its passages, every number of the member's rationale is quoted (the claim checker's reading,
    which wants the unit too)."""
    return not unbacked(claim_of(member, evidence=[*member.passages, Evidence(doc_id="", page=0, quote=quote)]))


def quote_around(member: UniverseMember, text: str) -> str | None:
    """The fewest consecutive sentences of the text that back the member's rationale, uncut; None when no run does."""
    parts = sentences(text)
    for size in range(1, len(parts) + 1):
        for i in range(len(parts) - size + 1):
            run = " ".join(parts[i:i + size])
            if _backs(member, run):
                return run
    return None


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
    return [UniverseMember(company_id=cid, name=m.name, role=role, reason=first_sentence(m.adjudicator_rationale),
                           evidence=_unique(evidence[cid])) for cid, (role, m) in best.items()]


def _unique(items: list[Evidence]) -> list[Evidence]:
    return list({(e.doc_id, e.page, e.quote, e.kind): e for e in items}.values())


SEGMENT_WORDS = "segment revenue Umsatz Segment"  # added to the theme words for the segment search
SEGMENT_QUOTE = 1200  # characters of a segment passage kept (slice D reads "N % of revenue" sentences from it)
MAX_PROPOSED = 40  # both proposal calls together
FIRST_PROPOSALS = 25  # what the first call may name; the second gets the rest of the 40
HOLDINGS = Path(__file__).resolve().parents[3] / "data" / "holdings"
WORLD_HOLDINGS, EM_HOLDINGS = HOLDINGS / "MSCI_World.xlsx", HOLDINGS / "MSCI_EM.xlsx"



class ProposedCompany(BaseModel):
    name: str
    country: str | None = None
    ticker: str | None = None
    exchange: str | None = None
    isin: str | None = None
    role: Role = Role.PURE_PLAY
    reason: str


class UniverseProposals(BaseModel):
    companies: list[ProposedCompany] = Field(default_factory=list)


class RoleCall(BaseModel):
    n: int  # the member's number in the prompt
    role: Literal["pure_play", "significant", "minor", "exclude"]
    reason: str = ""
    quote: str = ""  # the words of the company's quote that show a changed role: a theme-run role changes only with one
    rewrite: str = ""  # for a company marked in the prompt: its reason as one sentence without any number


class RoleJudgement(BaseModel):
    members: list[RoleCall] = Field(default_factory=list)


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


def ledger_ids(proposed: list[ProposedCompany]) -> dict[str, str]:
    """Proposal name -> ledger company UUID, for the proposals the ledger already knows: by ISIN first, then by the
    normalised name. Registers nothing; a company the index reader (slice G) registered is found here."""
    from sqlalchemy import select

    from arp.db.companies import lookup
    from arp.db.models import Company, IdScheme
    from arp.db.session import transaction

    found: dict[str, str] = {}
    with transaction() as session:
        by_name = {norm(name): str(cid) for cid, name in session.execute(select(Company.id, Company.name))}
        for c in proposed[:MAX_PROPOSED]:
            by_isin = lookup(session, IdScheme.ISIN, c.isin) if c.isin else None
            cid = str(by_isin) if by_isin else by_name.get(norm(c.name))
            if cid:
                found[c.name] = cid
    return found


_TICKER = re.compile(r"[A-Z0-9][A-Z0-9.\-]{0,9}")


def has_ticker(c: ProposedCompany) -> bool:
    """A format check only, not proof of a listing: a ticker ("FLNC US" and "6752 JP" lose the suffix), and an exchange or a
    country to place it."""
    words = (c.ticker or "").strip().upper().split()
    return bool(words and len(words) <= 2 and _TICKER.fullmatch(words[0]) and (len(words) == 1 or re.fullmatch(r"[A-Z]{2,3}", words[1]))
                and (c.exchange or c.country))


def is_listed(c: ProposedCompany, in_ledger: bool, index: str) -> bool:
    """A proposal counts when the ledger or an index holdings file knows it, or it has a ticker and a place (`has_ticker`):
    the model names private, delisted and merged companies too (Pod Point, Sunfire)."""
    return in_ledger or index != "other" or has_ticker(c)


def members_from_proposals(proposed: list[ProposedCompany], known: list[UniverseMember], exclude: list[str],
                           ledger: Mapping[str, str] | None = None) -> tuple[list[UniverseMember], list[str]]:
    """The members the proposals add, and the names dropped for lack of a ticker and a place (they are not known to the ledger or an index). A proposal is skipped when it is already a
    member (same name, ISIN or ledger company) or excluded. One the ledger knows (`ledger`: name -> UUID) becomes a ledger
    member with that id, so it gets a band and its report is found; any other listed one is outside the ledger. A proposed
    ISIN that neither the ledger nor a holdings file knows is dropped."""
    ledger = ledger or {}
    seen = {norm(m.name) for m in known} | {m.isin.upper() for m in known if m.isin} | {norm(e) for e in exclude}
    taken = {m.company_id for m in known if m.company_id}
    members: list[UniverseMember] = []
    unlisted: list[str] = []
    for c in proposed[:MAX_PROPOSED]:
        cid = ledger.get(c.name)
        keys = {norm(c.name), (c.isin or "").upper()} - {""}
        if keys & seen or (cid and cid in taken):
            continue
        seen |= keys
        index = index_of(c.name, c.isin)
        if not is_listed(c, cid is not None, index):
            unlisted.append(c.name)
            continue
        taken.add(cid)
        listed = (c.isin or "").upper() in holdings_index(WORLD_HOLDINGS)[1] | holdings_index(EM_HOLDINGS)[1]
        isin = c.isin if cid or listed else None  # an ISIN that neither the ledger nor a holdings file knows may be invented
        members.append(UniverseMember(company_id=cid, name=c.name, role=c.role, reason=c.reason, in_ledger=cid is not None,
                                      index=index, isin=isin, ticker=c.ticker, country=c.country, source="proposal"))
    return members, unlisted


def _brief_lines(brief: AnalystBrief) -> str:
    return (f"Question: {brief.question}\nTheme: {brief.theme.name or brief.question}. Include: {', '.join(brief.include) or 'none'}. "
            f"Exclude: {', '.join(brief.exclude) or 'none'}.\n")


async def propose_universe(package: AnalystPackage, llm: LLMClient, limit: int = FIRST_PROPOSALS, more: bool = False) -> list[ProposedCompany]:
    """One model call: up to `limit` listed companies that belong to the theme, small caps included, each with a role and a
    reason. The question and the brief's include and exclude notes steer it ("Ausrüster, keine Chipdesigner"). `more`: the
    second call, which sees the universe so far and names what is still missing, Asia and Europe in particular."""
    found = ", ".join(f"{m.name} ({m.role.value})" for m in package.universe) or "none"
    ask = (f"Already in the universe: {found}.\nWhat is still missing? Propose up to {limit} further listed companies that are pure "
           "plays or significant players in this theme, small caps included, and look at Asia (China, Japan, Korea, Taiwan, India) "
           "and Europe in particular; repeat none of the list above." if more else
           f"Already found by the theme run: {found}.\nPropose up to {limit} listed companies that are pure plays or significant "
           "players in this theme, small caps included; repeat none of the list above.")
    proposals, _ = await llm.complete_structured(
        system="You are an equity analyst. Name companies that are listed on a stock exchange today; never invent one, and never "
               "name private, delisted or merged companies. Answer with the schema only.",
        prompt=(_brief_lines(package.brief) + ask + " Keep to what the question asks for: a company of another part of the "
                "value chain does not belong. For each: name, country, ticker AND exchange, ISIN if you know it, role "
                "(pure_play, significant or minor) and one sentence why."),
        output_model=UniverseProposals)
    return proposals.companies[:MAX_PROPOSED]  # the caller keeps `limit` of them once the repeats are out


def _require_members(package: AnalystPackage) -> None:
    """A run with nobody left ends here, partial, instead of rating and presenting an empty universe."""
    if not package.universe:
        raise StopRun("empty_universe", "Leeres Universum: kein Unternehmen nach Themenlauf, Vorschlägen und Rollenprüfung")


def _cites(member: UniverseMember, quote: str) -> bool:
    """The words are copied from one of the member's passages (case and spacing aside, at least 15 characters)."""
    words = " ".join(quote.casefold().split())
    return len(words) >= 15 and any(words in " ".join(e.quote.casefold().split()) for e in member.passages)


def _figure_free(package: AnalystPackage, member: UniverseMember, unsourced: list[float], rewrite: str) -> None:
    """The member's rationale had a figure no passage backs: `reason` becomes the model's figure-free rewrite (or a plain
    sentence when there is none or it still holds a number), the original stays in `unsourced` for the claim, and the open
    point names the figure. The claim keeps its numbers, so they count against the evidence coverage in full."""
    de = package.brief.language.lower().startswith("de")
    plain = f"Zahl ohne Beleg entfernt (Rolle: {member.role.value})" if de else f"Figure without source removed (role: {member.role.value})"
    member.unsourced = member.reason
    member.reason = rewrite.strip() if rewrite.strip() and not numbers_in(rewrite) else plain
    package.open_points.append(f"Zahl ohne Beleg: {member.name} ({', '.join(f'{n:g}' for n in unsourced)})")


async def adjudicate_roles(package: AnalystPackage, llm: LLMClient) -> None:
    """One model call over the whole universe with each member's evidence: its role, or `exclude`.
    - Exclude drops a member that came from a proposal. A theme-run member (it passed the debate) is set to minor instead;
      only when the brief names companies or kinds to leave out may the judgement drop some, and then at most half of the
      theme-run members, the weakest roles first and among equals the ones with the least evidence. The rest it wanted out
      is set to minor too, with one open point: a model that wants more is not trusted with them, but not with AAA either.
    - Without such notes a theme-run role changes only if the call copies words of one of the member's passages into
      `quote`; otherwise the role stands (the judgement had downgraded Sungrow and De Nora against the debate).
    - A member whose rationale has a figure no passage backs gets its reason rewritten without it (`_figure_free`).
    Every exclusion is an open point with the model's reason. A failing call leaves the roles as they are."""
    brief = package.brief
    unsourced = {id(m): bad for m in package.universe if numbers_in(m.reason) and (bad := unbacked(claim_of(m)))}
    lines = []
    for i, m in enumerate(package.universe, 1):
        note = (f" | no passage backs {', '.join(f'{n:g}' for n in unsourced[id(m)])}: also give `rewrite`, this reason as one "
                "sentence without any number") if id(m) in unsourced else ""
        lines.append(f"{i}. {m.name} | now: {m.role.value} | {m.reason} | quote: {m.passages[0].quote[:300] if m.passages else 'none'}{note}")
    try:
        judged, _ = await llm.complete_structured(
            system="You are an equity analyst deciding which companies belong to a theme. Answer with the schema only.",
            prompt=(_brief_lines(brief) + "For each numbered company give its role for this theme: pure_play, significant or "
                    "minor, or exclude when it does not belong (another part of the value chain, a different business), with a "
                    "short reason. To change the role from 'now', copy the words of the company's quote that show it into "
                    "`quote`; without such words repeat the role from 'now'. Judge by the question, not by the sector.\n"
                    + "\n".join(lines)),
            output_model=RoleJudgement)
    except StopRun:
        raise
    except Exception:  # the roles from the theme run and the proposals stand; the run goes on
        log.warning("role judgement failed", exc_info=True)
        package.open_points.append("Rollenprüfung nicht gelaufen: Rollen unverändert")
        for m in package.universe:
            if id(m) in unsourced:
                _figure_free(package, m, unsourced[id(m)], "")
        return
    calls = {c.n: c for c in judged.members}
    theme_run = [m for m in package.universe if m.source == "theme_run"]
    wanted = sorted((m for i, m in enumerate(package.universe, 1) if m.source == "theme_run" and getattr(calls.get(i), "role", "") == "exclude"),
                    key=lambda m: (_STRENGTH[m.role], bool(m.passages), len(m.passages)))  # weakest role, then least evidence; universe order last
    droppable = {id(m) for m in wanted[:len(theme_run) // 2]} if brief.exclude else set()
    kept, refused, rewrites = [], 0, {}
    for i, member in enumerate(package.universe, 1):
        rewrites[id(member)] = getattr(calls.get(i), "rewrite", "")
        call = calls.get(i)
        if call is not None:
            why = f" ({call.reason})" if call.reason else ""
            if call.role == "exclude" and (member.source == "proposal" or id(member) in droppable):
                package.open_points.append(f"Ausgeschlossen: {member.name}{why}")
                continue
            role = Role.MINOR if call.role == "exclude" else Role(call.role)
            if member.source == "theme_run" and not brief.exclude and role != member.role and not _cites(member, call.quote):
                refused += 1  # no words of a passage behind it: the debate's role stands
            else:
                if call.role == "exclude" and member.source == "theme_run" and not brief.exclude and role != member.role:
                    package.open_points.append(f"Nicht ausgeschlossen, auf minor gesetzt (Themenlauf): {member.name}{why}")
                member.role = role
        kept.append(member)
    if brief.exclude and len(wanted) > len(droppable):
        package.open_points.append(f"Rollenprüfung wollte {len(wanted)} von {len(theme_run)} ausschließen: nicht übernommen")
    if refused:
        package.open_points.append(f"Rollenprüfung: {refused} Rollenänderungen ohne Textstelle nicht übernommen")
    package.universe = kept
    for member in kept:
        if id(member) in unsourced:
            _figure_free(package, member, unsourced[id(member)], rewrites[id(member)])


async def _add_proposals(package: AnalystPackage, llm: LLMClient, limit: int, more: bool = False) -> None:
    """One proposal call, resolved in the ledger and deduplicated against the universe so far."""
    proposed = await propose_universe(package, llm, limit, more)
    known = await asyncio.to_thread(ledger_ids, proposed)
    added, unlisted = members_from_proposals(proposed, package.universe, package.brief.exclude, known)
    package.universe += added[:limit]
    package.open_points += [f"Ohne Ticker/Börse: {name}" for name in unlisted]


def universe_step(run_store: RunStore) -> Step:
    """The members of the brief's taxonomy version's theme run that has matches: the newest completed one, else the newest partly finished one."""

    async def universe(package: AnalystPackage, llm: LLMClient) -> None:
        theme = package.brief.theme
        runs = sorted((r for r in run_store.list_runs("theme") if r.status in (JobStatus.COMPLETED, JobStatus.PARTIALLY_COMPLETED)
                       and r.params.get("taxonomy_id") == theme.taxonomy_id and r.params.get("taxonomy_version") == theme.taxonomy_version),
                      key=lambda r: (r.status == JobStatus.COMPLETED, r.created_at), reverse=True)
        for run in runs:  # a completed run with matches first, else the newest partly finished one (with an open point)
            matches = await asyncio.to_thread(load_theme_run_matches, run_store, run.run_id)
            if matches:
                break
        else:
            raise StopRun("cold_theme", "Kein Themenlauf für die Taxonomie vorhanden")
        if run.status == JobStatus.PARTIALLY_COMPLETED:
            package.open_points.append("Themenlauf unvollständig")
        if run.created_at > package.brief.created_at:  # started after the brief: built for this question, the cold path
            built = datetime.fromisoformat(run.updated_at) - datetime.fromisoformat(run.created_at)
            package.trace.theme_run_seconds, package.trace.theme_run_cost_usd = round(built.total_seconds(), 3), round(run.estimated_cost_usd, 6)
        package.universe = members_from_matches(matches, package.brief.exclude)
        await _add_proposals(package, llm, FIRST_PROPOSALS)
        added = sum(m.source == "proposal" for m in package.universe)
        try:  # the second call widens the net; if it fails the first call's universe stands
            await _add_proposals(package, llm, MAX_PROPOSED - added, more=True)
        except StopRun:
            raise
        except Exception:
            log.warning("second proposal call failed", exc_info=True)
            package.open_points.append("Zweiter Vorschlagsaufruf nicht gelaufen: Universum aus dem ersten")
        _require_members(package)

    return universe


def fill_gaps_step(settings: Settings) -> Step:
    """Evidence from the document index for every member with a ledger id (full text, no model call), then one batched
    role judgement over the whole universe with those quotes (one metered call; `exclude` drops a member). A member whose
    rationale has numbers that none of its quotes holds is searched with the rationale as the query (3 passages) and gets
    the first passage that holds them, quoted around them. A member without a passage also gets the theme's passage. Every
    member with a ledger id gets one more search (theme words plus segment and revenue words) whose hits are stored as
    evidence of kind "segment": slice D measures the theme share from them; claims, sources and the BBB cap ignore them.
    Members outside the ledger have no report we can find: an open point."""

    async def fill_gaps(package: AnalystPackage, llm: LLMClient) -> None:
        from arp.retrieval.evidence import EvidenceRequest, find_evidence

        theme_query = " ".join([package.brief.theme.name or package.brief.question, *package.brief.include])
        gate = asyncio.Semaphore(8)

        async def search(company_id: str, query: str) -> list:
            async with gate:
                try:
                    request = EvidenceRequest(company_id=company_id, query=query, k=3)
                    return (await asyncio.to_thread(find_evidence, request, settings)).passages  # off the loop: the time budget can cut in
                except Exception:  # a company without an index must not end the run; it becomes an open point
                    log.warning("no evidence search for %s", company_id, exc_info=True)
                    return []

        async def fill(member: UniverseMember) -> None:
            if numbers_in(member.reason) and unbacked(claim_of(member)):  # a figure no passage backs yet: look for one that does
                for p in await search(member.company_id, member.reason):
                    if quote := quote_around(member, p.text):
                        member.evidence.append(Evidence(doc_id=p.doc_id, page=p.page, quote=quote))
                        break
            if not member.passages:
                found = await search(member.company_id, theme_query)
                if found:
                    member.evidence.append(Evidence(doc_id=found[0].doc_id, page=found[0].page, quote=found[0].text[:300]))
            for p in await search(member.company_id, f"{theme_query} {SEGMENT_WORDS}"):  # what slice D reads the theme share from
                member.evidence.append(Evidence(doc_id=p.doc_id, page=p.page, quote=p.text[:SEGMENT_QUOTE], kind="segment"))
            member.evidence = _unique(member.evidence)

        await asyncio.gather(*(fill(m) for m in package.universe if m.company_id is not None))
        if package.universe:
            await adjudicate_roles(package, llm)
        for member in package.universe:  # after the judgement: an excluded member needs no open point
            if not member.passages:
                package.open_points.append(f"Kein Seitenbeleg für {member.name}" if member.company_id else f"Kein Bericht: {member.name}")
        _require_members(package)

    return fill_gaps


async def rating(package: AnalystPackage, llm: LLMClient) -> None:
    result = await call_port(PORTS.rate, package.brief, package.universe, llm=llm)
    package.rating = Rating.model_validate(result, from_attributes=True)
    off_ledger = [m for m in package.universe if m.company_id is None]
    for label, names in (("Band ohne Kennzahlen (nicht im Ledger)", [m.name for m in off_ledger if m.band_key in package.rating.bands]),
                         ("Ohne Band (nicht im Ledger)", [m.name for m in off_ledger if m.band_key not in package.rating.bands])):
        if names:
            package.open_points.append(f"{label}: {', '.join(names)}")
    package.open_points.extend(result.get("notes", []) if isinstance(result, dict) else getattr(result, "notes", []))  # D's notes


def claims_from_universe(universe: list[UniverseMember]) -> list[Claim]:
    """One claim per member: why it belongs to the theme, with the numbers in that sentence and the pages it cites. The claim
    stays the rationale; a number no quote holds makes it `unsupported` and an open point, never a different claim."""
    return [claim_of(m, f"claim_{i}") for i, m in enumerate(universe, 1)]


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
