"""The per-company `RiskAssessment` of a risk theme run (theme-risk-mode slice 2). Its own module so the theme
pipeline can call it without importing `risk_mode`, which imports the pipeline. Disclosure is a term search, never a
model call; the one model call reads stated mitigations of an exposed, disclosed risk."""

from __future__ import annotations

import re

from arp import grounding
from arp.platform.llm.base import LLMClient, LLMUsage
from arp.risk_view.mitigations import MITIGATION_SYSTEM, MitigationQuotes, mitigation_prompt
from arp.risk_view.section import find_risk_section
from arp.schemas.common import SourceDocument
from arp.schemas.thematic import CompanyMatch, MatchVerdict, RiskAssessment, RiskDisclosure, ThemeDefinition

_BODY_MAX = 3000


def _first_hit(text: str, start: int, end: int, terms: list[str]) -> tuple[str, int] | None:
    hits = [(m.start(), i) for i, term in enumerate(terms)
            if (m := re.compile(rf"\b{re.escape(term)}s?\b", re.I).search(text, start, end))]
    if not hits:
        return None
    offset, i = min(hits)  # same offset: the term listed first
    return terms[i], offset


async def assess_risk(theme: ThemeDefinition, documents: list[SourceDocument], matches: list[CompanyMatch],
                      llm: LLMClient) -> tuple[RiskAssessment, list[LLMUsage]]:
    company_id = matches[0].company_id if matches else (documents[0].company_id if documents else "")
    name = matches[0].name if matches else ""
    if not documents:
        return RiskAssessment(company_id=company_id, name=name, label="not_assessed", channels=[], disclosure=None,
                              mitigation=None), []
    included = {m.activity_id for m in matches if m.verdict == MatchVerdict.INCLUDE}
    channels = [a.name for a in theme.activities if a.activity_id in included]

    disclosure, body = None, ""
    for doc in documents:
        text = doc.full_text
        span = find_risk_section(text)
        start, end = span or (0, len(text))
        hit = _first_hit(text, start, end, theme.risk_terms)
        if hit is None:
            continue
        term, offset = hit
        line_start = text.rfind("\n", 0, offset) + 1
        line_end = text.find("\n", offset)
        line = text[line_start:line_end if line_end >= 0 else len(text)]
        disclosure = RiskDisclosure(term=term, quote=line.strip()[:400], doc_id=doc.doc_id,
                                    page=grounding._page_for_offset(doc.page_breaks, offset),
                                    where="risk_section" if span else "document")
        body = text[line_start:min(line_start + _BODY_MAX, end)]
        break

    label = ("exposed_disclosed" if disclosure else "exposed_undisclosed") if channels else "not_exposed"
    assessment = RiskAssessment(company_id=company_id, name=name, label=label, channels=channels,
                                disclosure=disclosure, mitigation=None)
    if label != "exposed_disclosed":
        return assessment, []
    result, usage = await llm.complete_structured(
        system=MITIGATION_SYSTEM, prompt=mitigation_prompt(disclosure.quote, body), output_model=MitigationQuotes)
    assessment.mitigation_quotes = [q for q in result.quotes if grounding.is_grounded(q, body)]
    assessment.mitigation = "stated" if assessment.mitigation_quotes else "none_stated"
    return assessment, [usage]
