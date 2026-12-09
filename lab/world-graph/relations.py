"""Weltgraph WG-5: company-to-company relations that annual reports disclose, through the v2 evidence pipeline.

    relations run --universe <csv> [--registry <csv>] [--limit N] [--concurrency 6]
    relations show <isin>
    relations export --out <csv>

Per company and question: the stored annual report is indexed (`index_documents`), the best passages come from
`find_evidence`, the model returns a list of relations with a verbatim quote, a relation whose quote is not in the
passages is dropped (`is_grounded`), and the rest is stored as `proposed` in the lab tables below. The field register
and `company_relations` are untouched; the port to v2 turns this list into a field kind and writes `company_relations`.

Spec: lab/world-graph/SPEC-WG5.md. Run from backend/ with the backend installed; the reports come from
`arp xbrl fetch --market sec`. The model is whatever `build_llm_client` builds: in the cloud the claude CLI client
(`demo-data/prep/claude_cli_llm.py`, imported first), in the corporate environment the Gemini gateway.
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import os
import re
import sys
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

from arp.config import Settings, get_settings
from arp.grounding import is_grounded
from arp.ingestion.html_text import extract_html_text
from arp.retrieval.evidence import EvidenceRequest, Passage, find_evidence
from arp.retrieval.index import index_documents
from arp.schemas.common import DocType, SourceDocument
from arp.storage.xbrl_store import XbrlStore

PARSER_VERSION = "wg5-ixbrl-1"
Relation = Literal["customer", "supplier", "sole_source_supplier", "contract_manufacturer", "ppa_seller", "ppa_buyer"]
# `customer` and the PPA buyer have the company as supplier; the other relations have the counterparty supply the company.
COMPANY_SUPPLIES = {"customer": "supplier_of", "ppa_buyer": "ppa_supplier_of"}
COMPANY_IS_SUPPLIED = {"supplier": "supplier_of", "sole_source_supplier": "supplier_of",
                       "contract_manufacturer": "supplier_of", "ppa_seller": "ppa_supplier_of"}

SCHEMA = """
create table if not exists world_relations (
  id serial primary key, company_id text not null, counterparty_id text, counterparty_name text not null,
  name_key text not null, relation text not null, kind text not null, subject_id text, object_id text,
  share_pct double precision, quote text not null, doc_id text not null, chunk_id text, question text not null,
  model text not null, status text not null default 'proposed', created_at timestamptz not null default now(),
  unique (company_id, name_key, relation));
create table if not exists world_anonymous_customers (
  id serial primary key, company_id text not null, label text not null, share_pct double precision not null,
  quote text not null, doc_id text not null, chunk_id text, unique (company_id, label));
create table if not exists world_relation_runs (
  company_id text not null, question text not null, status text not null, ungrounded int not null default 0,
  detail text, primary key (company_id, question));
"""


@dataclass(frozen=True)
class Question:
    name: str
    query: str
    keywords: tuple[str, ...]
    ask: str
    must: tuple[str, ...]  # a passage without every one of these patterns cannot hold the answer: no model call for it


QUESTIONS = (
    Question(
        "customers", "major customers that accounted for 10% or more of revenue, named customer concentration",
        ("customer", "customers", "accounted", "revenue", "percent", "%"),
        "Which named companies are customers of {company}? Include a customer when the text names it and says it "
        "accounted for a share of revenue or is a major customer. A customer that the text does not name ('Customer A', "
        "'one customer', 'our largest distributor') goes under anonymous_customers with its share of revenue.",
        (r"customer", r"%|percent")),
    Question(
        "suppliers", "single source or sole source suppliers, key suppliers named, we depend on supplier",
        ("sole", "single", "source", "supplier", "suppliers", "depend", "rely"),
        "Which named companies supply {company} with a critical component, material or service as a single, sole or "
        "key supplier? Use relation sole_source_supplier when the text says single or sole source, else supplier.",
        (r"sole[- ]source|single[- ]source|sole supplier|single supplier|key supplier|sole-sourced|single-sourced|rel(?:y|ies) on",)),
    Question(
        "manufacturers", "contract manufacturers and foundries manufacture our products wafers assembly",
        ("contract", "manufacturer", "manufacturers", "foundry", "foundries", "manufactures", "assembly", "wafers"),
        "Which named companies manufacture or assemble {company}'s products under contract (foundries, contract "
        "manufacturers, assembly partners)? Use relation contract_manufacturer.",
        (r"contract manufactur|foundr|outsourc\w* [^.]{0,60}manufactur|third[- ]party manufactur|assembl",)),
    Question(
        "ppa", "power purchase agreement PPA electricity renewable energy offtake",
        ("power", "purchase", "agreement", "ppa", "electricity", "offtake", "renewable"),
        "Which named companies have a power purchase agreement with {company}? Use ppa_seller when the counterparty "
        "sells power to {company}, ppa_buyer when the counterparty buys power from {company}.",
        (r"power purchase agreement|\bPPAs?\b|offtake",)),
)

SYSTEM = (
    "You extract disclosed business relationships from passages of one company's annual report. "
    "Return only relationships that a passage states in words; never infer from general knowledge. "
    "counterparty is a named company (use the name as written, no suffix like 'Inc.' needed); not a government body, not "
    "a generic group ('our suppliers', 'distributors', 'customers in Asia'), not a subsidiary of the reporting company. "
    "quote is one verbatim sentence or clause copied exactly from a passage that names the counterparty and the "
    "relationship. share_pct is a number only when the passage gives a percentage for that counterparty, else null. "
    "If a passage does not state such a relationship, return empty lists.")


class RelationItem(BaseModel):
    counterparty: str
    relation: Relation
    share_pct: float | None = None
    quote: str


class AnonymousCustomer(BaseModel):
    label: str
    share_pct: float
    quote: str


class Answer(BaseModel):
    relations: list[RelationItem] = []
    anonymous_customers: list[AnonymousCustomer] = []


# --- names -------------------------------------------------------------------------------------------------------------

SUFFIXES = {"inc", "incorporated", "corp", "corporation", "co", "company", "ltd", "limited", "plc", "ag", "sa", "nv", "se",
            "holdings", "holding", "group", "llc", "lp", "the", "class", "a", "b", "c", "adr", "de", "cv", "kk", "spa"}
# names an annual report uses for a company that its registry name spells differently
ALIASES = {"tsmc": "taiwan semiconductor manufacturing", "google": "alphabet", "facebook": "meta platforms"}


def name_key(name: str) -> str:
    words = [w for w in re.sub(r"[^a-z0-9 ]", "", name.lower().replace("&", " and ").replace("-", " ").replace(".", "")).split()
             if w not in SUFFIXES]
    key = " ".join(words)
    return ALIASES.get(key, key)


def load_registry(path: Path) -> dict[str, tuple[str, str]]:
    """name_key -> (isin, name) from a CSV with company_id (or isin) and name; the first of a shared key wins (share classes)."""
    out: dict[str, tuple[str, str]] = {}
    with open(path, newline="", encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            key = name_key(row["name"])
            if key:
                out.setdefault(key, (row.get("isin") or row["company_id"], row["name"]))
    return out


# --- store -------------------------------------------------------------------------------------------------------------


def connect():
    import psycopg

    dsn = os.environ.get("ARP_POSTGRES_DSN", "").replace("postgresql+psycopg://", "postgresql://")
    if not dsn:
        sys.exit("ARP_POSTGRES_DSN is not set")
    conn = psycopg.connect(dsn)
    conn.execute(SCHEMA)
    conn.commit()
    return conn


@dataclass
class Company:
    isin: str
    name: str
    cik: str


def load_universe(path: Path) -> list[Company]:
    with open(path, newline="", encoding="utf-8-sig") as f:
        return [Company(r.get("isin") or r["company_id"], r["name"], r["cik"]) for r in csv.DictReader(f)]


def report_document(store: XbrlStore, company: Company) -> SourceDocument | None:
    path, meta = store.file_path(company.cik, "report"), store.report_meta(company.cik)
    if path is None or meta is None:
        return None
    raw = path.read_bytes()
    text = extract_html_text(raw.decode("utf-8", errors="replace"))
    return SourceDocument(
        doc_id=f"wg5-{company.cik}-{meta.accession}", company_id=company.isin, doc_type=DocType.ANNUAL_REPORT_10K,
        title=f"{company.name} {meta.form} {meta.filing_date or ''}".strip(), source_url=meta.source_url,
        full_text=text, sha256=meta.sha256, content_key=f"wg5_{meta.sha256}", parser_version=PARSER_VERSION)


# --- one company -------------------------------------------------------------------------------------------------------


def passages_for(doc: SourceDocument, question: Question, settings: Settings) -> list[Passage]:
    req = EvidenceRequest(doc_ids=[doc.doc_id], query=question.query, keywords=list(question.keywords), k=6,
                          profile="fulltext", context_chars=2500, spread=True)
    found = find_evidence(req, settings).passages
    return [p for p in found if all(re.search(pattern, p.text, re.I) for pattern in question.must)]


def prompt_for(company: Company, question: Question, passages: list[Passage]) -> str:
    shown = "\n\n".join(f"[passage {i + 1}]\n{p.text}" for i, p in enumerate(passages))
    ask = question.ask.format(company=company.name)
    return (f"Company: {company.name}\n\n{ask}\n\nAnswer as JSON with relations "
            f"(counterparty, relation, share_pct, quote) and anonymous_customers (label, share_pct, quote).\n\n{shown}")


def grounding_chunk(quote: str, passages: list[Passage]) -> str | None:
    """The chunk id of the first passage whose text holds the quote, else None (`ungrounded`)."""
    return next((p.chunk_id for p in passages if len(quote.strip()) > 20 and is_grounded(quote, p.text)), None)


def store_answer(conn, company: Company, doc_id: str, question: Question, answer: Answer, passages: list[Passage],
                 registry: dict[str, tuple[str, str]], model: str) -> tuple[Counter, int]:
    """Writes the grounded rows of one answer; returns (relation counts, ungrounded count)."""
    added, ungrounded = Counter(), 0
    for item in answer.relations:
        chunk = grounding_chunk(item.quote, passages)
        key = name_key(item.counterparty)
        if chunk is None:
            ungrounded += 1
            continue
        if not key or key == name_key(company.name):
            continue
        hit = registry.get(key)
        other = hit[0] if hit and hit[0] != company.isin else None
        subject, obj = (company.isin, other) if item.relation in COMPANY_SUPPLIES else (other, company.isin)
        kind = COMPANY_SUPPLIES.get(item.relation) or COMPANY_IS_SUPPLIED[item.relation]
        share = item.share_pct if item.share_pct and 0 < item.share_pct <= 100 else None
        cur = conn.execute(
            "insert into world_relations (company_id, counterparty_id, counterparty_name, name_key, relation, kind, subject_id,"
            " object_id, share_pct, quote, doc_id, chunk_id, question, model) values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)"
            " on conflict do nothing",
            (company.isin, other, item.counterparty.strip(), key, item.relation, kind, subject, obj, share,
             item.quote.strip(), doc_id, chunk, question.name, model))
        added[item.relation] += cur.rowcount
    for anon in answer.anonymous_customers:
        chunk = grounding_chunk(anon.quote, passages)
        if chunk is None:
            ungrounded += 1
        elif 0 < anon.share_pct <= 100:
            conn.execute("insert into world_anonymous_customers (company_id, label, share_pct, quote, doc_id, chunk_id)"
                         " values (%s,%s,%s,%s,%s,%s) on conflict do nothing",
                         (company.isin, anon.label.strip(), anon.share_pct, anon.quote.strip(), doc_id, chunk))
            added["anonymous_customer"] += 1
    return added, ungrounded


async def run_company(conn, llm, settings: Settings, store: XbrlStore, company: Company,
                      registry: dict[str, tuple[str, str]], model: str) -> Counter:
    """Counts: relation -> rows added, plus `ungrounded`, `none_disclosed` (a question that found nothing),
    `no_report`, `failed`. A question already answered for the company is skipped, so a rerun adds nothing."""
    done = {r[0] for r in conn.execute("select question from world_relation_runs where company_id=%s", (company.isin,))}
    todo = [q for q in QUESTIONS if q.name not in done]
    counts: Counter = Counter()
    if not todo:
        return counts
    doc = await asyncio.to_thread(report_document, store, company)
    if doc is None or not doc.full_text.strip():
        counts["no_report"] += 1
        return counts
    await asyncio.to_thread(index_documents, [doc], settings, embed=False)
    for question in todo:
        passages = await asyncio.to_thread(passages_for, doc, question, settings)
        if not passages:
            _mark(conn, company, question, "none", 0, "no passages")
            counts["none_disclosed"] += 1
            continue
        try:
            answer, _usage = await llm.complete_structured(
                system=SYSTEM, prompt=prompt_for(company, question, passages), output_model=Answer)
        except Exception as exc:  # noqa: BLE001 - one failed call must not stop the universe; the next run retries it
            counts["failed"] += 1
            print(f"failed {company.isin} {question.name}: {str(exc)[:200]}", file=sys.stderr)
            continue
        added, ungrounded = store_answer(conn, company, doc.doc_id, question, answer, passages, registry, model)
        none = not (answer.relations or answer.anonymous_customers)
        _mark(conn, company, question, "none" if none else "done", ungrounded, None)
        counts["none_disclosed"] += none
        counts["ungrounded"] += ungrounded
        counts.update(added)
    return counts


def _mark(conn, company: Company, question: Question, status: str, ungrounded: int, detail: str | None) -> None:
    conn.execute("insert into world_relation_runs (company_id, question, status, ungrounded, detail) values (%s,%s,%s,%s,%s)"
                 " on conflict (company_id, question) do update set status=excluded.status, ungrounded=excluded.ungrounded",
                 (company.isin, question.name, status, ungrounded, detail))
    conn.commit()


# --- commands ----------------------------------------------------------------------------------------------------------


def build_llm(settings: Settings):
    prep = os.environ.get("ARP_PREP_CLIENT")  # the claude CLI client of the demo prep stack, for a cloud run without keys
    if prep:
        sys.path.insert(0, str(Path(prep).parent))
        __import__(Path(prep).stem)
    from arp.llm.factory import build_llm_client

    return build_llm_client(settings), settings.llm_model


async def run(args, llm=None, model: str = "test") -> Counter:
    settings = get_settings()
    if llm is None:
        llm, model = build_llm(settings)
    companies = load_universe(Path(args.universe))[: args.limit or None]
    registry = load_registry(Path(args.registry or args.universe))
    store, total = XbrlStore(settings.xbrl_dir), Counter()
    sem = asyncio.Semaphore(args.concurrency)
    conn = connect()

    async def one(company: Company) -> None:
        async with sem:
            counts = await run_company(conn, llm, settings, store, company, registry, model)
        total.update(counts)
        total["companies"] += 1
        if total["companies"] % 25 == 0:
            print(f"{total['companies']}/{len(companies)}  {dict(total)}", file=sys.stderr, flush=True)

    await asyncio.gather(*(one(c) for c in companies))
    conn.close()
    return total


def show(args) -> int:
    conn = connect()
    for r in conn.execute("select relation, counterparty_name, counterparty_id, share_pct, quote from world_relations"
                          " where company_id=%s order by relation, counterparty_name", (args.isin,)):
        share = f" {r[3]:g}%" if r[3] is not None else ""
        print(f"{r[0]:22} {r[1]}{share}  [{r[2] or 'not in registry'}]\n    \"{r[4]}\"")
    for r in conn.execute("select label, share_pct, quote from world_anonymous_customers where company_id=%s", (args.isin,)):
        print(f"anonymous_customer     {r[0]} {r[1]:g}%\n    \"{r[2]}\"")
    return 0


EXPORT_COLUMNS = ["company_id", "counterparty_id", "counterparty_name", "relation", "kind", "subject_id", "object_id",
                  "share_pct", "quote", "doc_id", "chunk_id", "question", "model", "status"]


def export(args) -> int:
    conn = connect()
    with open(args.out, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(EXPORT_COLUMNS)
        rows = conn.execute(f"select {', '.join(EXPORT_COLUMNS)} from world_relations order by company_id, relation, name_key").fetchall()
        w.writerows(rows)
    print(f"{len(rows)} relations -> {args.out}")
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--universe", required=True, help="CSV with company_id (ISIN), name, cik")
    r.add_argument("--registry", help="CSV with isin or company_id, name to resolve counterparties; default: the universe")
    r.add_argument("--limit", type=int, default=0)
    r.add_argument("--concurrency", type=int, default=6)
    s = sub.add_parser("show")
    s.add_argument("isin")
    e = sub.add_parser("export")
    e.add_argument("--out", required=True)
    args = p.parse_args(argv)
    if args.cmd == "run":
        total = asyncio.run(run(args))
        print("  ".join(f"{k}={v}" for k, v in sorted(total.items())))
        return 0
    return show(args) if args.cmd == "show" else export(args)


if __name__ == "__main__":
    sys.exit(main())
