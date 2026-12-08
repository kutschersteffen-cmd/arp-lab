"""`arp db companies enrich` (spec company-data-model, slice 5: AC-80..AC-90, slice 5b: AC-114, AC-115)."""

import json
import os
import subprocess
import sys
from datetime import date
from pathlib import Path

import pytest
from typer.testing import CliRunner

from arp.cli.db import db_app
from arp.config import get_settings
from arp.db import models as m
from arp.db.companies import resolve
from arp.db.session import transaction
from arp.db.strata_dataset import supply_edges
from arp.storage.document_store import DocumentContentStore

ALPHA_LEI, BETA_LEI = "5299000000000000000A", "5299000000000000000B"
SNIPPET = "we supply b under a   multi-year agreement"
PASSAGE = "We Supply B under a multi-year Agreement"


@pytest.fixture
def companies(pg):
    """Alpha (CIK 1, LEI A, NACE 20.11) and Beta (LEI B), each with a ticker."""
    with transaction(pg) as s:
        for name, isin, ticker, extra in (
            ("Alpha Supply Inc", "US0000000001", "AAA", [(m.IdScheme.CIK, "0000000001"), (m.IdScheme.LEI, ALPHA_LEI)]),
            ("Beta Parts GmbH", "DE0000000002", "BBB", [(m.IdScheme.LEI, BETA_LEI)]),
        ):
            cid = resolve(s, [(m.IdScheme.ISIN, isin), *extra], name=name, allow_create=True).company_id
            s.add(m.CompanyIdentifier(company_id=cid, scheme="TICKER", value=ticker))
            if ticker == "AAA":
                s.add(m.CompanyClassification(company_id=cid, scheme="NACE2.1", code="20.11", basis="reported", source="csv"))


def _enrich(*args):
    return CliRunner().invoke(db_app, ["companies", "enrich", *map(str, args)])


def _show(ref):
    return CliRunner().invoke(db_app, ["companies", "show", ref]).stdout



def test_sic_from_the_submissions_file(companies, tmp_path):  # AC-80, AC-81
    (tmp_path / "CIK0000000001.json").write_text('{"sic": "2800"}')
    res = _enrich("--sec-submissions", tmp_path)
    assert res.exit_code == 0 and res.stdout == "1 sic, 0 isic5, 0 parents, 0 edges (0 dropped)\n"
    assert "SIC 2800 -% reported (sec_sic)" in _show("TICKER:AAA")
    assert _enrich("--sec-submissions", tmp_path).stdout.startswith("0 sic")


def test_isic5_from_nace(companies, tmp_path):  # AC-82, AC-83
    isic = tmp_path / "isic.csv"
    isic.write_text('"ISIC Rev 5 Code","ISIC Rev 5 Title"\n"20","Chemicals"\n"2011","Manufacture of basic chemicals"\n')
    res = _enrich("--isic5", isic)
    assert res.stdout == "0 sic, 1 isic5, 0 parents, 0 edges (0 dropped)\n"
    assert "ISIC5 2011 -% mapped (nace_isic5)" in _show("TICKER:AAA")


def _gleif(tmp_path):
    path = tmp_path / "gleif.csv"
    path.write_text("child_lei,parent_lei,relationship_type\n"
                    f"{ALPHA_LEI},{BETA_LEI},IS_DIRECTLY_CONSOLIDATED_BY\n"
                    f"{ALPHA_LEI},5299000000000000000Z,IS_DIRECTLY_CONSOLIDATED_BY\n"
                    f"{BETA_LEI},{ALPHA_LEI},IS_ULTIMATELY_CONSOLIDATED_BY\n")
    return path


def test_gleif_parent_is_the_subject_and_a_rerun_adds_nothing(companies, tmp_path):  # AC-84, AC-85, AC-86
    gleif = _gleif(tmp_path)
    assert _enrich("--gleif-rr", gleif).stdout == "0 sic, 0 isic5, 1 parents, 0 edges (0 dropped)\n"
    assert "parent_of Alpha Supply Inc (gleif)" in _show("TICKER:BBB").splitlines()
    assert _enrich("--gleif-rr", gleif).stdout == "0 sic, 0 isic5, 0 parents, 0 edges (0 dropped)\n"


@pytest.fixture
def filing(companies, pg, tmp_path, monkeypatch):
    """`filing(text)` registers a 10-K of Alpha published 2026-03-01 whose parsed text is `text`."""
    monkeypatch.setenv("ARP_DOCUMENT_STORE_DIR", str(tmp_path / "docs"))
    get_settings.cache_clear()

    def register(text):
        DocumentContentStore(tmp_path / "docs", dsn=pg).store(
            "ck1", key_kind="file", parser_version="p1", source_suffix=".txt", byte_size=len(text), text=text, page_breaks=[])
        with transaction(pg) as s:
            alpha = resolve(s, [(m.IdScheme.ISIN, "US0000000001")], name="", allow_create=False).company_id
            s.add(m.Document(doc_id="doc_a", company_id=alpha, doc_type="10-K", title="10-K", content_key="ck1",
                             published_at=date(2026, 3, 1)))

    return register


def _extract(tmp_path, relation="CUSTOMER_LINK"):
    constituent = lambda isin, live: {"isin": isin, "name": "x", "live_company_id": live}  # noqa: E731
    edge = {"source_company_id": "SEC:AAA", "source_ticker": "AAA", "target_company_id": "ESEF:BBB", "target_ticker": "BBB",
            "relation": relation, "evidence_snippet": SNIPPET}
    path = tmp_path / "extract.json"
    path.write_text(json.dumps({"msci_world": {"constituents": [constituent("US0000000001", "SEC:AAA"), constituent("DE0000000002", "ESEF:BBB")]},
                                "l2_supply_chain": {"edges": [edge]}}))
    return path


def test_a_grounded_edge_is_stored_with_its_passage(filing, pg, tmp_path):  # AC-87, AC-88
    filing(f"Item 1. {PASSAGE}.")
    res = _enrich("--strata", _extract(tmp_path))
    assert res.exit_code == 0 and res.stdout == "0 sic, 0 isic5, 0 parents, 1 edges (0 dropped)\n"
    assert "supplier_of Beta Parts GmbH (strata)" in _show("TICKER:AAA").splitlines()
    with transaction(pg) as s:
        (rel,) = s.query(m.CompanyRelation).all()
        assert (rel.quote, rel.grounded, rel.effective_date, rel.published_at, rel.source_doc) == (
            PASSAGE, True, date(2026, 3, 1), date(2026, 3, 1), "doc_a")
    assert _enrich("--strata", _extract(tmp_path)).stdout == "0 sic, 0 isic5, 0 parents, 0 edges (0 dropped)\n"


def test_an_edge_the_filing_does_not_confirm_is_dropped(filing, tmp_path):  # AC-89
    filing("Item 1. Nothing about suppliers.")
    assert _enrich("--strata", _extract(tmp_path)).stdout == "0 sic, 0 isic5, 0 parents, 0 edges (1 dropped)\n"


def test_a_foundry_edge_reads_the_other_way(filing, tmp_path):  # AC-90
    filing(f"Item 1. {PASSAGE}.")
    assert _enrich("--strata", _extract(tmp_path, "SUPPLIER_FOUNDRY")).exit_code == 0
    assert "supplier_of Alpha Supply Inc (strata)" in _show("TICKER:BBB").splitlines()


def test_a_ppa_edge_is_a_ppa_supply(filing, tmp_path):
    filing(f"Item 1. {PASSAGE}.")
    _enrich("--strata", _extract(tmp_path, "PPA_CUSTOMER"))
    assert "ppa_supplier_of Beta Parts GmbH (strata)" in _show("TICKER:AAA").splitlines()


def test_an_unreadable_input_fails_with_exit_1(companies, tmp_path):
    res = _enrich("--gleif-rr", tmp_path / "missing.csv")
    assert res.exit_code == 1


def test_the_drop_list_removes_only_its_triples():  # AC-115 on a small dataset
    edge = lambda s, t, r: {"source_company_id": s, "source_ticker": s, "target_company_id": t, "target_ticker": t,  # noqa: E731
                            "relation": r, "evidence_snippet": "x", "mention_count": 3}
    data = {"l2_supply_chain": {"edges": [edge("A", "B", "CUSTOMER_LINK"), edge("A", "B", "SUPPLIER_FOUNDRY"),
                                          edge("A", "C", "CUSTOMER_LINK"), edge("A", "D", "NAMED_COMPETITOR")]}}
    kept = supply_edges(data, frozenset({("A", "B", "CUSTOMER_LINK")}))
    assert [(e["target_ticker"], e["relation"]) for e in kept] == [("B", "SUPPLIER_FOUNDRY"), ("C", "CUSTOMER_LINK")]
    assert "mention_count" not in kept[0]


@pytest.mark.skipif(not os.environ.get("ARP_STRATA_DATASET"), reason="ARP_STRATA_DATASET is not set")
def test_the_real_extract_holds_the_19_supply_edges_without_the_dropped_ones(tmp_path):  # AC-114, AC-115
    out = tmp_path / "x.json"
    script = Path(__file__).parent.parent / "scripts" / "strata_extract.py"
    subprocess.run([sys.executable, str(script), os.environ["ARP_STRATA_DATASET"], "--out", str(out)], check=True)
    edges = json.loads(out.read_text())["l2_supply_chain"]["edges"]
    kinds = sorted(e["relation"] for e in edges)
    assert (len(edges), kinds.count("CUSTOMER_LINK"), kinds.count("SUPPLIER_FOUNDRY"), kinds.count("PPA_CUSTOMER")) == (19, 10, 6, 3)
    drop = {(r["source_ticker"], r["target_ticker"], r["relation"]) for r in json.loads((script.parent / "strata_edge_drop.json").read_text())}
    assert len(drop) == 22 and not drop & {(e["source_ticker"], e["target_ticker"], e["relation"]) for e in edges}
    dataset = json.loads(Path(os.environ["ARP_STRATA_DATASET"]).read_text())
    assert edges == supply_edges(dataset, frozenset(drop))
    wanted = {(e["source_ticker"], e["target_ticker"], e["relation"]) for e in supply_edges(dataset)} - drop
    assert {(e["source_ticker"], e["target_ticker"], e["relation"]) for e in edges} == wanted
