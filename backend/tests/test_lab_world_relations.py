"""lab/world-graph/relations.py (Weltgraph WG-5 prototype): disclosed company relations, spec AC-1..AC-6."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

from arp.config import Settings
from arp.schemas.common import DocType, SourceDocument

SRC = Path(__file__).resolve().parents[2] / "lab" / "world-graph" / "relations.py"
spec = importlib.util.spec_from_file_location("wg_relations", SRC)
rel = importlib.util.module_from_spec(spec)
sys.modules["wg_relations"] = rel
spec.loader.exec_module(rel)

NVIDIA = rel.Company("US67066G1040", "NVIDIA Corp", "0001045810")
REGISTRY = {"taiwan semiconductor manufacturing": ("TW0002330008", "Taiwan Semiconductor Manufacturing Co"),
            "nvidia": (NVIDIA.isin, NVIDIA.name)}
TSMC_SENTENCE = "TSMC manufactures substantially all of our wafers."
TEXT = ("# Item 1A. Risk factors\n"
        f"We depend on foundries. {TSMC_SENTENCE} Our contract manufacturer is the only source of our wafers.\n"
        "Customer A accounted for 12% of revenue and we rely on sole source suppliers such as Acme Gases.\n")


class FakeLLM:
    """Returns the scripted answer to every call, whatever the prompt."""

    def __init__(self, answer: rel.Answer):
        self.answer, self.calls = answer, 0

    async def complete_structured(self, *, system, prompt, output_model, **_):
        self.calls += 1
        return self.answer, None


def rel_item(name: str, relation: str = "contract_manufacturer", quote: str = TSMC_SENTENCE, share=None) -> rel.RelationItem:
    return rel.RelationItem(counterparty=name, relation=relation, quote=quote, share_pct=share)


@pytest.fixture
def conn(pg, monkeypatch):
    monkeypatch.setattr(rel, "report_document", lambda store, company: SourceDocument(
        doc_id="wg5-fixture", company_id=company.isin, doc_type=DocType.ANNUAL_REPORT_10K, title="fixture", full_text=TEXT,
        content_key="wg5_fixture", parser_version="pv1"))
    c = rel.connect()
    for table in ("world_relations", "world_anonymous_customers", "world_relation_runs"):
        c.execute(f"truncate {table}")
    c.commit()
    yield c
    c.close()


def run(conn, pg, tmp_path, answer: rel.Answer, registry=REGISTRY):
    import asyncio

    settings = Settings(anthropic_api_key="unused", postgres_dsn=pg, document_store_dir=tmp_path / "store")
    llm = FakeLLM(answer)
    counts = asyncio.run(rel.run_company(conn, llm, settings, None, NVIDIA, registry, "fake-model"))
    return counts, llm


def stored(conn) -> list[tuple]:
    return conn.execute("select counterparty_name, counterparty_id, relation, kind, subject_id, object_id, quote"
                        " from world_relations order by id").fetchall()


def test_ac1_contract_manufacturer_is_resolved_and_supplies_the_company(conn, pg, tmp_path):
    run(conn, pg, tmp_path, rel.Answer(relations=[rel_item("TSMC")]))
    assert stored(conn) == [("TSMC", "TW0002330008", "contract_manufacturer", "supplier_of", "TW0002330008", NVIDIA.isin,
                             TSMC_SENTENCE)]


def test_customer_is_supplied_by_the_company(conn, pg, tmp_path):
    run(conn, pg, tmp_path, rel.Answer(relations=[rel_item("TSMC", "customer")]))
    assert stored(conn)[0][3:6] == ("supplier_of", NVIDIA.isin, "TW0002330008")


def test_ac2_ungrounded_quote_is_dropped_and_counted(conn, pg, tmp_path):
    counts, _ = run(conn, pg, tmp_path, rel.Answer(relations=[rel_item("TSMC", quote="TSMC makes all our chips in Taiwan")]))
    assert stored(conn) == []
    assert counts["ungrounded"] >= 1


def test_ac3_anonymous_customer_is_a_share_not_an_edge(conn, pg, tmp_path):
    answer = rel.Answer(anonymous_customers=[rel.AnonymousCustomer(label="Customer A", share_pct=12,
                                                                    quote="Customer A accounted for 12% of revenue")])
    run(conn, pg, tmp_path, answer)
    assert stored(conn) == []
    assert conn.execute("select label, share_pct from world_anonymous_customers").fetchall() == [("Customer A", 12.0)]


def test_ac4_unknown_counterparty_stays_text(conn, pg, tmp_path):
    answer = rel.Answer(relations=[rel_item("Acme Gases", "sole_source_supplier", "we rely on sole source suppliers such as Acme Gases")])
    run(conn, pg, tmp_path, answer)
    assert stored(conn) == [("Acme Gases", None, "sole_source_supplier", "supplier_of", None, NVIDIA.isin,
                             "we rely on sole source suppliers such as Acme Gases")]


def test_ac5_second_run_adds_nothing(conn, pg, tmp_path):
    answer = rel.Answer(relations=[rel_item("TSMC")])
    run(conn, pg, tmp_path, answer)
    first = stored(conn)
    counts, llm = run(conn, pg, tmp_path, answer)
    assert stored(conn) == first and llm.calls == 0 and not counts


def test_ac5_same_relation_from_two_questions_is_one_row(conn, pg, tmp_path):
    _, llm = run(conn, pg, tmp_path, rel.Answer(relations=[rel_item("TSMC")]))
    assert llm.calls > 1 and len(stored(conn)) == 1


def test_ac6_empty_answer_is_none_disclosed(conn, pg, tmp_path):
    counts, _ = run(conn, pg, tmp_path, rel.Answer())
    assert stored(conn) == [] and counts["none_disclosed"] >= 1


def test_name_key_drops_company_suffixes_and_uses_aliases():
    assert rel.name_key("Apple Inc.") == rel.name_key("Apple") == "apple"
    assert rel.name_key("TSMC") == "taiwan semiconductor manufacturing"
    assert rel.name_key("Meta Platforms Inc Class A") == "meta platforms"
