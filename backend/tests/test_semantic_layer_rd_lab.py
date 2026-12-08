"""Semantic layer Slice 3: R&D Lab themes and optional graph traversal (spec agent-semantic-layer-ontology)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient

from arp.api.main import app
from arp.config import get_settings
from arp.domains.rd_lab import semantic as rd_semantic
from arp.platform.semantic.query_engine import UNRESOLVED_REFERENCE, check_company_ids

LEI_B = "5493001KJTIIGC8Y1R12"
LEI_C = "529900T8BM49AURSDO55"


@pytest.fixture
def client(pg, monkeypatch, tmp_path):
    from arp.runtime.container import wire

    monkeypatch.setenv("ARP_RUNS_DIR", str(tmp_path / "runs"))
    monkeypatch.setenv("ARP_TAXONOMIES_DIR", str(tmp_path / "tax"))
    monkeypatch.delenv("ARP_VALUE_CHAIN_DIR", raising=False)
    get_settings.cache_clear()
    wire()
    yield TestClient(app)
    get_settings.cache_clear()


def _traverse(client, **body):
    return client.post("/api/semantic/query/traverse-relations", json=body)


# --- traverse_relations ----------------------------------------------------------------------------------------


def test_no_edges_and_unconfigured_value_chain(client):  # AC-11
    resp = _traverse(client, start_kind="Company", start_ids=[str(uuid.uuid4())], relations=["SUPPLIES_TO", "FLOWS_TO"])
    assert resp.status_code == 200
    rels = resp.json()["relations"]
    assert rels["SUPPLIES_TO"] == {"available": True, "unavailable_reason": None, "edges": []}
    assert rels["FLOWS_TO"] == {"available": False, "unavailable_reason": "value_chain_not_built", "edges": []}
    assert resp.json()["provenance"]["trust_floor"] == "accepted"


def test_traverse_rejects_names_unknown_relations_and_deep_walks(client):
    assert check_company_ids(["ISIN:DE0001", str(uuid.uuid4())]) is None
    resp = _traverse(client, start_ids=["Alpha Energy"], relations=["SUPPLIES_TO"])
    assert (resp.status_code, resp.json()["detail"]) == (422, UNRESOLVED_REFERENCE)
    resp = _traverse(client, start_ids=["FOO:1"], relations=["SUPPLIES_TO"])
    assert (resp.status_code, resp.json()["detail"]) == (422, UNRESOLVED_REFERENCE)
    resp = _traverse(client, start_ids=[], relations=["HELD_IN"])
    assert resp.status_code == 422
    assert resp.json()["detail"] == "relation 'HELD_IN' is not traversable; traversable: FLOWS_TO, PARENT_OF, PPA_SUPPLIES_TO, SUPPLIES_TO"
    assert _traverse(client, relations=["SUPPLIES_TO"], depth=4).status_code == 422
    assert _traverse(client, relations=[]).status_code == 422


def _companies(pg) -> tuple[uuid.UUID, uuid.UUID]:
    from arp.db import models as m
    from arp.db.session import transaction

    with transaction(pg) as s:
        a, b = m.Company(name="Company A"), m.Company(name="Company B", is_restricted=True)
        s.add_all([a, b])
        s.flush()
        s.add(m.CompanyIdentifier(company_id=b.id, scheme="LEI", value=LEI_B))
        s.add(m.CompanyIdentifier(company_id=a.id, scheme="ISIN", value="DE000A0001"))
        return a.id, b.id


def _supplies(session, supplier, customer, share_pct, *, published="2024-02-01"):
    from datetime import date

    from arp.db import models as m

    session.add(m.CompanyRelation(
        subject_id=supplier, object_id=customer, kind="supplier_of", share_pct=share_pct, source="csv",
        effective_date=date(2024, 1, 1), published_at=date.fromisoformat(published)))


@pytest.fixture
def graph(pg, client):
    from arp.db import models as m
    from arp.db.session import transaction

    a, b = _companies(pg)
    with transaction(pg) as s:
        c = m.Company(name="Company C")
        s.add(c)
        s.flush()
        s.add(m.CompanyIdentifier(company_id=c.id, scheme="LEI", value=LEI_C))
        c_id = c.id
        _supplies(s, a, b, 40)
        _supplies(s, b, c_id, 20)
    return client, a, b, c_id


def test_supplies_to_edge_targets_the_customer_uuid(graph):  # AC-12 (first call)
    client, a, b, _c = graph
    resp = _traverse(client, start_kind="Company", start_ids=[str(a)], relations=["SUPPLIES_TO"])
    assert resp.status_code == 200
    rel = resp.json()["relations"]["SUPPLIES_TO"]
    assert rel["available"] is True and len(rel["edges"]) == 1
    edge = rel["edges"][0]
    assert (edge["source"], edge["target"], edge["target_key"], edge["hop"]) == (str(a), str(b), str(b), 1)
    assert edge["attributes"] == {"revenue_share": 0.4}
    prov = resp.json()["provenance"]
    assert prov["restricted_issuers"] == [str(b)] and prov["unmapped_keys"] == []


def test_supplies_to_walks_hops_from_a_typed_id_and_lists_unmapped_keys(graph):
    client, a, b, c = graph
    resp = _traverse(client, start_ids=["ISIN:DE000A0001", "ISIN:XX0000000000"], relations=["SUPPLIES_TO"], depth=2)
    body = resp.json()
    edges = body["relations"]["SUPPLIES_TO"]["edges"]
    assert [(e["hop"], e["source"], e["target"]) for e in edges] == [(1, str(a), str(b)), (2, str(b), str(c))]
    assert body["provenance"]["unmapped_keys"] == ["ISIN:XX0000000000"]
    assert body["provenance"]["missing_count"] == 1


def test_supplies_to_follows_edges_imported_by_the_cli_under_universe_keys(pg, client, tmp_path):  # AC-12
    from typer.testing import CliRunner

    from arp.cli import app as cli_app
    from arp.db import models as m
    from arp.db.session import transaction

    with transaction(pg) as s:
        a, b, c = m.Company(name="Acme"), m.Company(name="Beta"), m.Company(name="Gamma")
        s.add_all([a, b, c])
        s.flush()
        s.add(m.CompanyIdentifier(company_id=a.id, scheme="UNIVERSE", value="ACME-1"))
        s.add(m.CompanyIdentifier(company_id=b.id, scheme="UNIVERSE", value="BETA-2"))
        s.add(m.CompanyIdentifier(company_id=c.id, scheme="UNIVERSE", value="GAMMA-3"))
        a_id, b_id, c_id = a.id, b.id, c.id
    csv_path = tmp_path / "edges.csv"
    csv_path.write_text(
        "supplier_key,supplier_name,customer_key,customer_name,revenue_share,source_doc,source_passage,"
        "effective_date,published_at\n"
        "acme-1,Acme,beta-2,Beta,0.3,ar.pdf,p. 4,2024-01-01,2024-02-01\n"
        "beta-2,Beta,gamma-3,Gamma,0.1,ar.pdf,p. 5,2024-01-01,2024-02-01\n"
    )
    assert CliRunner().invoke(cli_app, ["theme", "edges", "import", "--csv", str(csv_path)]).exit_code == 0

    body = _traverse(client, start_ids=[str(a_id)], relations=["SUPPLIES_TO"], depth=2).json()
    got = [(e["hop"], e["source"], e["target"], e["source_key"], e["target_key"])
           for e in body["relations"]["SUPPLIES_TO"]["edges"]]
    assert got == [(1, str(a_id), str(b_id), str(a_id), str(b_id)), (2, str(b_id), str(c_id), str(b_id), str(c_id))]
    assert body["provenance"]["unmapped_keys"] == []
    typed = _traverse(client, start_ids=["UNIVERSE:ACME-1"], relations=["SUPPLIES_TO"]).json()
    assert [e["target"] for e in typed["relations"]["SUPPLIES_TO"]["edges"]] == [str(b_id)]


class _Node:
    def __init__(self, node_id):
        self.node_id = node_id


class _Link:
    def __init__(self, node_id, direct, total):
        self.node, self.direct, self.total = _Node(node_id), direct, total


class _ValueChain:
    graph = {"DE/steel": [("DE/cars", 0.3, 0.5)], "DE/cars": [("FR/retail", 0.1, 0.2)]}

    def node(self, node_id):
        if node_id not in self.graph and node_id != "FR/retail":
            raise rd_semantic.UnknownNode(node_id)

    def links(self, node_id, side, limit, exclude_own):
        assert (side, exclude_own) == ("customers", True)
        return [_Link(*t) for t in self.graph.get(node_id, [])][:limit]


def test_flows_to_walks_the_value_chain(client, monkeypatch):
    monkeypatch.setattr(rd_semantic, "load_value_chain", lambda directory: _ValueChain())
    resp = _traverse(client, start_kind="ValueChainSector", start_ids=["DE/steel", "XX/none"], relations=["FLOWS_TO"],
                     depth=3)
    rel = resp.json()["relations"]["FLOWS_TO"]
    assert rel["available"] is True
    assert [(e["hop"], e["source"], e["target"], e["attributes"]) for e in rel["edges"]] == [
        (1, "DE/steel", "DE/cars", {"direct": 0.3, "downstream": 0.5}),
        (2, "DE/cars", "FR/retail", {"direct": 0.1, "downstream": 0.2}),
    ]
    assert resp.json()["provenance"]["unmapped_keys"] == ["XX/none"]
    company_start = _traverse(client, start_ids=[], relations=["FLOWS_TO"]).json()
    assert company_start["relations"]["FLOWS_TO"] == {"available": True, "unavailable_reason": None, "edges": []}
    assert company_start["provenance"]["warnings"] == ["FLOWS_TO starts at ValueChainSector, not Company"]


# --- query_themes ----------------------------------------------------------------------------------------------


def _activity(name):
    from arp.schemas.thematic import ActivityDefinition

    return ActivityDefinition(name=name, in_scope_description="in", out_of_scope_description="out")


def _theme_run(settings, run_store, tid, *, status, created_at, companies):
    from arp.research.pipeline import create_theme_run
    from arp.schemas.thematic import ThemeDefinition

    run_id = create_theme_run(ThemeDefinition(name="Grid", description="d"), [], settings, run_store,
                              taxonomy_id=tid, taxonomy_version=1)
    manifest = run_store.load_manifest(run_id)
    manifest.status, manifest.created_at = status, created_at
    run_store.save_manifest(manifest)
    for key, match in companies:
        run_store.append_result(run_id, {"_key": key, "company_matches": [match] if match else []})
    return run_id


def _match(key, pct, tier, ie=None):
    return {"company_id": key, "name": key.upper(), "verdict": "include", "exposure_estimate": tier,
            "revenue_exposure": {"revenue": {"source": "catalogue", "value_pct": pct}}, "indirect_exposure": ie}


@pytest.fixture
def dossier(pg, client):
    """AC-13: a promoted-candidate dossier, a ratified taxonomy with 3 activities, one approved note with 2 citations,
    and theme runs of which the newest completed one has 2 exposed companies."""
    from arp.db import models as m
    from arp.db.runs import RunStore
    from arp.db.session import transaction
    from arp.emerging_themes.pipeline import create_emerging_themes_run
    from arp.schemas.common import CompanyRef, JobStatus
    from arp.schemas.emerging_themes import EmergingThemeCandidate, MentionCitation, MentionSourceType
    from arp.schemas.taxonomy import DerivationMethod
    from arp.schemas.thematic import ThemeDefinition
    from arp.storage.taxonomy_store import TaxonomyStore
    from arp.themes.dossiers import DossierStore
    from arp.themes.research import (
        NoteCitation,
        NoteItem,
        NoteSections,
        ResearchNote,
        ResearchRound,
        ResearchSource,
        ResearchStore,
    )

    settings = get_settings()
    run_store = RunStore(pg, settings.runs_dir)
    et_run = create_emerging_themes_run(run_store, [CompanyRef(company_id="acme", name="Acme")], "manual")
    cand = EmergingThemeCandidate(
        theme_name="Grid storage", description="desc", first_detected_date="2026-11-01", signal_velocity=5.0,
        corroborating_sources=[MentionCitation(mention_id="m0", source_type=MentionSourceType.GDELT,
                                               url="https://news.example.com/0", quote="q", grounded=True)],
        candidate_sectors_companies=["acme"], economic_rationale="x", cluster_id="cl", run_id=et_run)
    run_store.append_result(et_run, cand.model_dump(mode="json"))
    taxonomies = TaxonomyStore(settings.taxonomies_dir, dsn=pg)
    theme = ThemeDefinition(name="Grid", description="d", activities=[_activity(n) for n in ("a1", "a2", "a3")])
    tid = taxonomies.create("Grid", theme, DerivationMethod.MANUAL).taxonomy_id
    taxonomies.ratify(tid, 1, "Reviewer")
    d = DossierStore(settings.runs_dir / "_dossiers").create("Grid storage", "Test", taxonomy_id=tid, run_id=et_run,
                                                          theme_id=cand.theme_id)
    src = ResearchSource(title="IEA report", publisher="IEA", url="https://iea.example/r", category="official_statistics",
                         why="w", how="h", added_by="Test")
    cites = [NoteCitation(source_id=src.source_id, quote="q1", page=3), NoteCitation(source_id=src.source_id, quote="q2")]
    note = ResearchNote(status="approved", approved_by="Reviewer", approved_at="2026-11-20T00:00:00Z", sections=NoteSections(
        risks=[NoteItem(title="Risk", text="t", citations=cites[:1])],
        opportunities=[NoteItem(title="Opp", text="t", citations=cites[1:])]))
    ResearchStore(settings.runs_dir / "_dossiers" / "research").update(d.dossier_id, lambda r: r.rounds.extend([
        ResearchRound(round=1, taxonomy_version=1, plan_status="approved", sources=[src], note=note),
        ResearchRound(round=2, taxonomy_version=1, plan_status="approved", sources=[src],
                      note=ResearchNote(status="written")),
    ]))
    with transaction(pg) as s:
        company = m.Company(name="Grid One")
        s.add(company)
        s.flush()
        s.add(m.CompanyIdentifier(company_id=company.id, scheme="UNIVERSE", value="G1"))
        grid_one = company.id
    ie = {"company_id": "g1", "isic_code": "D35", "upstream_exposure": 0.2, "downstream_exposure": 0.1,
          "core_sector": True}
    done = JobStatus.COMPLETED
    _theme_run(settings, run_store, tid, status=done, created_at="2026-11-01T00:00:00Z",
               companies=[("old", _match("old", 50, "minor"))])
    newest = _theme_run(settings, run_store, tid, status=done, created_at="2026-11-10T00:00:00Z", companies=[
        ("g1", _match("g1", 80, "pure_play", ie)), ("g2", _match("g2", 10, "minor")), ("g3", None)])
    _theme_run(settings, run_store, tid, status=JobStatus.RUNNING, created_at="2026-11-20T00:00:00Z",
               companies=[("new", _match("new", 90, "pure_play"))])
    return client, d.dossier_id, tid, cand.theme_id, newest, grid_one


def _themes(client, **body):
    return client.post("/api/semantic/query/themes", json=body)


def test_themes_reads_the_whole_dossier(dossier):  # AC-13
    client, did, tid, theme_id, newest, grid_one = dossier
    resp = _themes(client, dossier_id=did, include_notes=True, include_exposures=True)
    assert resp.status_code == 200
    body = resp.json()
    assert (body["dossier"]["dossier_id"], body["dossier"]["taxonomy_id"]) == (did, tid)
    assert (body["candidate"]["theme_id"], body["candidate"]["theme_name"]) == (theme_id, "Grid storage")
    assert (body["taxonomy"]["version"], body["taxonomy"]["status"]) == (1, "ratified")
    assert [a["name"] for a in body["activities"]] == ["a1", "a2", "a3"]
    assert len(body["notes"]) == 1 and body["notes"][0]["round"] == 1
    assert [(c["quote"], c["title"]) for c in body["notes"][0]["citations"]] == [("q1", "IEA report"), ("q2", "IEA report")]
    exposures = body["exposures"]
    assert [e["company_key"] for e in exposures] == ["g1", "g2"]
    assert all({"direct", "supply_chain", "io_indirect"} <= e.keys() for e in exposures)
    assert all(e["run_id"] == newest for e in exposures)
    g1, g2 = exposures
    assert (g1["direct"], g1["supply_chain"], g1["io_indirect"]) == (80, None, {"upstream": 0.2, "downstream": 0.1})
    assert (g1["company_id"], g1["exposure_tier"]) == (str(grid_one), "pure_play")
    assert (g2["company_id"], g2["io_indirect"]) == (None, None)
    prov = body["provenance"]
    assert prov["unmapped_keys"] == ["g2"]
    assert prov["warnings"] == [f"taxonomy {tid} v1 has no graph; no pathways"]


def test_themes_filters_and_floors(dossier):
    client, did, tid, _theme_id, _newest, grid_one = dossier
    body = _themes(client, dossier_id=did, min_tier="significant").json()
    assert [e["company_key"] for e in body["exposures"]] == ["g1"] and body["notes"] == []
    body = _themes(client, company_ids=[str(grid_one)]).json()
    assert [e["company_key"] for e in body["exposures"]] == ["g1"] and body["dossier"] is None
    body = _themes(client, taxonomy_id=tid, include_notes=True, trust_floor="include_unreviewed").json()
    assert body["dossier"]["dossier_id"] == did
    assert [(n["round"], n["status"]) for n in body["notes"]] == [(1, "approved"), (2, "written")]
    assert _themes(client, dossier_id="dos_missing").status_code == 404
    assert _themes(client, taxonomy_id="tax_missing").status_code == 404
    assert _themes(client, dossier_id=did, taxonomy_id="tax_other").status_code == 422
    assert _themes(client, company_ids=["Grid One"]).json()["detail"] == UNRESOLVED_REFERENCE
    assert _themes(client).json()["detail"] == "pass dossier_id, taxonomy_id or company_ids"


def test_rd_lab_adapters_are_registered_from_the_domain(client):
    from arp.platform.semantic import registry

    for port in ("ThemeSource", "RelationSource"):
        assert type(registry.get(port)).__module__ == "arp.domains.rd_lab.semantic"


def test_today_is_the_default_as_of(client):
    body = _traverse(client, relations=["SUPPLIES_TO"]).json()
    assert body["provenance"]["as_of"] == datetime.now(UTC).date().isoformat()
