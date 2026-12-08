"""Company risk view for one annual report PDF or 10-K/20-F HTML (specs company-risk-view and theme-risk-mode, slice 1)."""

from __future__ import annotations

import functools
import json
import logging
import re
from collections import Counter
from pathlib import Path

import numpy as np
from bs4 import BeautifulSoup

from arp import grounding, models
from arp.ingestion import local_files
from arp.retrieval import embeddings
from arp.risk_view.mitigations import MITIGATION_SYSTEM, MitigationQuotes, mitigation_prompt
from arp.risk_view.section import clean, find_risk_section, is_start

DATA = Path(__file__).parent / "data"
THEMES: dict[str, str] = json.loads((DATA / "themes.json").read_text())
THRESHOLDS: dict[str, float] = json.loads((DATA / "thresholds.json").read_text())
_HTML_SUFFIXES = (".htm", ".html")
_BOLD = re.compile(r"font-weight\s*:\s*(bold|600|700)|font-style\s*:\s*italic", re.I)
logger = logging.getLogger(__name__)


_BLOCKS = ("p", "div", "td", "li", "h1", "h2", "h3", "h4", "h5", "h6")


def _html_headings(html: str) -> tuple[str, list[tuple[int, int, str]]]:
    """The 10-K text and its bold/italic headings as (start, end, heading), located in order (A3)."""
    soup = BeautifulSoup(html, "lxml")
    text = soup.get_text("\n")
    found, seen, cursor, start_block = [], set(), 0, None
    for el in soup.find_all(lambda t: t.name in ("b", "strong", "i", "em") or bool(_BOLD.search(t.get("style", "")))):
        if any(id(p) in seen for p in el.parents):
            continue
        seen.add(id(el))
        raw = el.get_text("\n").strip()
        block = el.find_parent(_BLOCKS)
        block_id = id(block) if block is not None else None
        if not raw or (block_id is not None and block_id == start_block):  # the rest of a split "ITEM 1A. RIS|K FACTORS"
            continue
        if is_start(" ".join(raw.split())):
            start_block = block_id
            continue
        pos = text.find(raw, cursor)
        if pos < 0:
            continue
        cursor = pos + len(raw)
        found.append((pos, cursor, " ".join(raw.split()), block_id))
    return text, _drop_cross_references(text, _join_fragments(text, found))


_SUBSCRIPT = str.maketrans("0123456789", "₀₁₂₃₄₅₆₇₈₉")


def _join_fragments(text: str, found: list[tuple[int, int, str, int | None]]) -> list[tuple[int, int, str]]:
    """One heading split over several bold runs of the same paragraph (a CO<sub>2</sub>, a styling change) is
    joined back; runs in different paragraphs stay separate headings."""
    out: list[tuple[int, int, str]] = []
    last_block = None
    for pos, end, h, block in found:
        if out and block is not None and block == last_block and not text[out[-1][1]:pos].strip():
            p0, _, prev = out[-1]
            if len(h) <= 2 and h.isdigit() and prev[-1:].isalpha():  # a chemical subscript: CO + 2 = CO₂
                h, sep = h.translate(_SUBSCRIPT), ""
            else:
                sep = "" if h[:1] in ".,;:)" else " "
            out[-1] = (p0, end, f"{prev}{sep}{h}")
        else:
            out.append((pos, end, h))
        last_block = block
    return out


_QUOTE_BEFORE = re.compile(r"[“\"—]\s*$")
_QUOTE_AFTER = re.compile(r"^\s*[”\"]")


def _drop_cross_references(text: str, found: list[tuple[int, int, str]]) -> list[tuple[int, int, str]]:
    """A heading quoted inside a sentence (See “—Business Risks—…”) is a cross-reference, not a risk; its text
    stays in the body of the risk around it."""
    return [(pos, end, h) for pos, end, h in found
            if not (_QUOTE_BEFORE.search(text[max(0, pos - 3):pos]) or _QUOTE_AFTER.match(text[end:end + 3])
                    or h.startswith(("“", '"', "—")))]


# Longer than 40 characters but still a group heading, not a risk: "Risks Related to Our Industry", "GENERAL RISK
# FACTORS", "Indebtedness, Capital Markets and Financial Risks". A heading naming the company (Us, Our, We) is a risk.
_GROUP = re.compile(r"^(risks? (related|relating) to\b|other risk factors\b)|risk factors$", re.I)
_BOILERPLATE = re.compile(r"forward-looking statements|safe harbor|private securities litigation reform act", re.I)


def _is_group_heading(h: str) -> bool:
    if _GROUP.search(h) or (h.upper() == h and any(c.isalpha() for c in h)):
        return True
    return h.endswith("Risks") and not re.search(r"\b(we|us|our)\b", h, re.I)


def _line_headings(text: str) -> list[tuple[int, int, str]]:
    """PDF/text headings: lines of 41 to 200 characters not ending in . , ; or : (A3)."""
    found, offset = [], 0
    for line in text.split("\n"):
        s = clean(line)
        if 40 < len(s) <= 200 and not s.endswith((".", ",", ";", ":")) and not is_start(s):
            found.append((offset, offset + len(line), s))
        offset += len(line) + 1
    return found

_INTRO = re.compile(r"\b(consider|following)\b", re.I)
# A short heading is a group ("Operational efficiency.") unless it reads as a risk ("We may have additional tax liabilities.")
_SHORT_RISK = re.compile(r"\b(we|our|may|could|might)\b", re.I)


def _html_risks(text: str, inside: list[tuple[int, int, str]], end: int) -> list[tuple[int, int, str, str | None, int]]:
    """The 10-K headings that are risks, as (start, end, heading, category, body end). Group headings, intro lines
    and colon run-ins set the category; forward-looking boilerplate is dropped. A risk sentence straight followed by
    sub-headings (Microsoft) keeps them, and their text, in its body up to the next risk sentence. A heading seen three
    times or more is page furniture (a running header, a "Table of Contents" link) and is skipped as if it were body
    text, and so is one with fewer than three letters (a page number, a bullet)."""
    seen = Counter(h.casefold() for _, _, h in inside)
    inside = [h for h in inside if seen[h[2].casefold()] < 3 and sum(c.isalpha() for c in h[2]) >= 3]
    out, category, n = [], None, 0
    while n < len(inside):
        pos, h_end, heading = inside[n]
        nxt = n + 1
        body_end = inside[nxt][0] if nxt < len(inside) else end
        if _BOILERPLATE.search(heading):
            n = nxt
            continue
        empty = not text[h_end:body_end].strip()
        if empty and len(heading) > 40 and heading.endswith(".") and not _INTRO.search(heading) and nxt < len(inside):
            while nxt < len(inside) and not inside[nxt][2].endswith("."):
                nxt += 1
            body_end = inside[nxt][0] if nxt < len(inside) else end
        elif (len(heading) <= 40 and not (heading.endswith(".") and _SHORT_RISK.search(heading))) or _is_group_heading(heading) or heading.endswith(":") or empty:
            category = heading
            n = nxt
            continue
        out.append((pos, h_end, heading, category, body_end))
        n = nxt
    return out


@functools.cache
def _warn_no_models() -> None:
    logger.warning("risk themes need the [models] extra (pip install 'arp[models]'); every risk is labelled 'other'")


# Set once the topic model failed to load in this process; every later risk is labelled 'other' without retrying.
_model_unavailable = False


def _theme(heading: str) -> str:
    global _model_unavailable
    if _model_unavailable:
        return "other"
    try:
        scores = models.classify([heading], list(THEMES.values()), hypothesis="This risk is about {}.")[0][0]
    except ImportError:  # the optional [models] extra (transformers/torch) is not installed
        _warn_no_models()
        return "other"
    except Exception as e:  # model files not cached and huggingface.co unreachable (offline or blocked network)
        _model_unavailable = True
        logger.warning("risk theme model could not be loaded (%s: %s); every risk is labelled 'other'", type(e).__name__, e)
        return "other"
    key, label = max(THEMES.items(), key=lambda kv: scores.get(kv[1], 0.0))
    return key if scores.get(label, 0.0) >= 0.5 else "other"


def _year_on_year(risks: list[dict], prior: list[dict]) -> list[dict]:
    """Label each risk same/reworded/new against the prior year's risks; append the unmatched prior ones as dropped (A10)."""
    for r in risks:
        r["change"], r["prior_id"] = "new", None
    if risks and prior:
        vecs = np.asarray(embeddings.embed_texts([r["heading"] for r in risks] + [p["heading"] for p in prior]), dtype=float)
        vecs = vecs / np.linalg.norm(vecs, axis=1, keepdims=True)
        sims = vecs[: len(risks)] @ vecs[len(risks):].T
        pairs = sorted(((sims[i, j], i, j) for i in range(len(risks)) for j in range(len(prior))
                        if sims[i, j] >= THRESHOLDS["reworded"]), key=lambda p: -p[0])
        used_cur, used_prior = set(), set()
        for sim, i, j in pairs:
            if i in used_cur or j in used_prior:
                continue
            used_cur.add(i)
            used_prior.add(j)
            risks[i]["change"] = "same" if sim >= THRESHOLDS["same"] else "reworded"
            risks[i]["prior_id"] = prior[j]["id"]
    matched = {r["prior_id"] for r in risks}
    dropped = [{"id": f"r{len(risks) + n + 1}", "heading": p["heading"], "category": p.get("category"),
                "theme": p.get("theme"), "change": "dropped", "prior_id": p["id"], "mitigations": []}
               for n, p in enumerate(p for p in prior if p["id"] not in matched)]
    return risks + dropped


async def build_risk_view(path: Path, company_id: str, fiscal_year: int, llm, prior: dict | None = None) -> dict:
    """The risk view JSON of one document. `prior` is last year's risk view JSON, or None."""
    html = path.suffix.lower() in _HTML_SUFFIXES
    if html:
        text, headings = _html_headings(path.read_text(errors="ignore"))
        page_breaks: list[int] = []
    else:
        text, page_breaks, _ = local_files.parse_file_to_text_with_pages(path)
        headings = _line_headings(text)
    out = {"company_id": company_id, "fiscal_year": fiscal_year, "source": path.name, "status": "no_section",
           "risks": [], "dropped_quotes": 0}
    span = find_risk_section(text)
    if span is None:
        return out
    out["status"] = "ok"
    start, end = span
    section = "Item 1A" if re.match(r"Item\s+1A\b", clean(text[start:].split("\n", 1)[0]), re.I) else "Item 3.D"
    inside = [h for h in headings if start <= h[0] < end]
    spans = _html_risks(text, inside, end) if html else [
        (pos, h_end, heading, None, inside[n + 1][0] if n + 1 < len(inside) else end)
        for n, (pos, h_end, heading) in enumerate(inside)]
    risks = []
    for pos, h_end, heading, category, body_end in spans:
        body_start = h_end
        body = text[body_start:body_end]
        if not grounding.is_grounded(" ".join(text[pos:h_end].split()), text):  # the source span: CO₂ reads CO 2 there
            continue
        result, _ = await llm.complete_structured(system=MITIGATION_SYSTEM, prompt=mitigation_prompt(heading, body),
                                                  output_model=MitigationQuotes)
        mitigations = []
        for quote in result.quotes:
            if not grounding.is_grounded(quote, body):
                out["dropped_quotes"] += 1
            elif html:
                mitigations.append({"quote": quote, "section": section})
            else:
                at = body.find(quote)
                mitigations.append({"quote": quote, "page": grounding._page_for_offset(page_breaks, body_start + at if at >= 0 else pos)})
        locator = {"section": section} if html else {"page": grounding._page_for_offset(page_breaks, pos)}
        risks.append({"id": f"r{len(risks) + 1}", "heading": heading, "category": category,
                      "theme": _theme(heading), **locator, "change": None, "prior_id": None, "mitigations": mitigations})
    if prior is not None:
        risks = _year_on_year(risks, [r for r in prior.get("risks", []) if r.get("change") != "dropped"])
    out["risks"] = risks
    return out
