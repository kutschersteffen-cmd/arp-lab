"""Capability catalog in the platform layer and R&D Lab entity resolution (spec agent-catalog-python-code-mode,
slice 1: AC-1 to AC-7, AC-9 to AC-12c)."""
from __future__ import annotations

import subprocess
import sys
import uuid
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient
from pydantic import BaseModel

from arp.api.main import app
from arp.config import get_settings
from arp.platform.agent import catalog as cat
from arp.runtime.container import wire
from arp.schemas.taxonomy import DerivationMethod, Taxonomy, ThemeDefinition
from arp.storage.taxonomy_store import TaxonomyStore
from arp.themes.dossiers import Dossier, DossierStore

SANDBOX = ["aggregate_holdings", "describe_ontology", "query_facts", "query_operations", "query_stewardship",
           "query_theme_graph", "query_themes", "resolve_entities", "search_metrics", "search_sections",
           "traverse_relations"]
PLAN = ["document_discovery", "extraction", "identity_resolution", "report_render", "universe_build", "xbrl_facts"]
ROUTER = ["query_transition_plan"]


def _python(code: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=False)


def test_the_route_lists_18_capabilities_sandbox_then_plan_then_router_lane():  # AC-1, AC-2, AC-3; agent-turn-router AC-1
    body = TestClient(app).get("/api/capabilities").json()
    assert [c["id"] for c in body] == SANDBOX + PLAN + ROUTER
    assert {(c["lane"], c["effect"], c["domain"]) for c in body[:11]} == {("sandbox", "read", "platform")}
    assert {(c["lane"], c["effect"], c["domain"]) for c in body[11:17]} == {("plan", "run", "platform")}
    assert (body[17]["lane"], body[17]["effect"], body[17]["domain"]) == ("router", "read", "transition")


def test_the_old_catalog_module_is_gone():  # AC-4
    result = _python("import arp.orchestration.capabilities")
    assert result.returncode != 0 and "ModuleNotFoundError" in result.stderr


def test_wire_registers_the_18_once():  # AC-5
    result = _python("from arp.runtime.container import wire; from arp.platform.agent import catalog\n"
                     "wire(); wire(); print(len(catalog.catalog()))")
    assert result.stdout.strip() == "18", result.stderr


def test_the_catalog_is_empty_before_wire():  # AC-12c
    result = _python("import arp.platform.agent.catalog as c; print(len(c.catalog()))")
    assert result.stdout.strip() == "0", result.stderr


def test_registering_a_known_id_raises_naming_it():  # AC-6
    wire()
    facts = next(c for c in cat.catalog() if c.id == "query_facts")
    with pytest.raises(ValueError, match="query_facts"):
        cat.register(replace(facts))
    assert len(cat.catalog()) == 18


def test_the_openapi_schema_has_domain_and_the_propose_effect():  # AC-7
    schema = app.openapi()["components"]["schemas"]["CapabilityOut"]
    assert schema["properties"]["effect"]["enum"] == ["read", "propose", "run"]
    assert schema["properties"]["domain"]["type"] == "string" and "domain" in schema["required"]


def test_a_propose_capability_is_accepted_by_the_type():
    cap = cat.Capability("x", "s", "d", "propose", "plan", BaseModel, "n")
    assert cap.effect == "propose"


# --- R&D Lab resolve-entities (D3) -----------------------------------------------------------------------------


@pytest.fixture
def lab(monkeypatch, tmp_path):
    monkeypatch.setenv("ARP_RUNS_DIR", str(tmp_path / "runs"))
    monkeypatch.setenv("ARP_TAXONOMIES_DIR", str(tmp_path / "tax"))
    monkeypatch.setenv("ARP_POSTGRES_DSN", "")
    get_settings.cache_clear()
    wire()
    yield TaxonomyStore(tmp_path / "tax"), DossierStore(tmp_path / "runs" / "_dossiers")
    get_settings.cache_clear()


def _taxonomy(store: TaxonomyStore, name: str) -> str:
    return store.create(name, ThemeDefinition(name=name, description="d"), DerivationMethod.MANUAL).taxonomy_id


def _resolve(query: str, kind: str) -> dict:
    resp = TestClient(app).post("/api/semantic/query/resolve-entities", json={"query": query, "kind": kind})
    assert resp.status_code == 200
    return resp.json()


def test_a_taxonomy_name_matches_case_insensitively(lab):  # AC-9
    token = uuid.uuid4().hex[:8]
    tid = _taxonomy(lab[0], f"Electrolysers {token}")
    body = _resolve(f"electrolysers {token}", "taxonomy")
    assert body["status"] == "exact"
    [hit] = body["candidates"]
    assert (hit["id"], hit["kind"], hit["name"], hit["match_reason"]) == (tid, "taxonomy", f"Electrolysers {token}", "name")


def test_a_partial_name_is_ambiguous(lab):  # AC-10
    token = uuid.uuid4().hex[:8]
    _taxonomy(lab[0], f"{token} storage"), _taxonomy(lab[0], f"{token} transport")
    body = _resolve(token, "taxonomy")
    assert body["status"] == "ambiguous"
    assert [c["match_reason"] for c in body["candidates"]] == ["name_contains"] * 2


def test_no_match_is_not_found(lab):  # AC-11
    _taxonomy(lab[0], "Grid")
    assert _resolve("zzz-none", "dossier") == {"status": "not_found", "candidates": []}


def test_a_dossier_id_is_exact(lab):  # AC-12
    dossier = lab[1].create("Water", "t")
    body = _resolve(dossier.dossier_id, "dossier")
    assert body["status"] == "exact"
    assert (body["candidates"][0]["id"], body["candidates"][0]["match_reason"]) == (dossier.dossier_id, "id")


def test_only_the_latest_taxonomy_version_name_counts(lab):  # AC-12a
    store, _ = lab
    tid = _taxonomy(store, "Old R")
    renamed = Taxonomy(taxonomy_id=tid, name="New R", version=2, theme=ThemeDefinition(name="New R", description="d"),
                       derivation_method=DerivationMethod.MANUAL, based_on_version=1)
    store._write_new_version(renamed)  # the store API keeps the name; an imported or migrated version may change it
    assert _resolve("old r", "taxonomy")["status"] == "not_found"
    body = _resolve("new r", "taxonomy")
    assert (body["status"], body["candidates"][0]["id"]) == ("exact", tid)


def test_a_shelved_dossier_still_resolves(lab):  # AC-12b
    _, dossiers = lab
    dossier = dossiers.create("Shelved R", "t")
    path = dossiers._path(dossier.dossier_id)
    path.write_text(Dossier.model_validate({**dossier.model_dump(), "status": "shelved"}).model_dump_json())
    assert _resolve("shelved r", "dossier")["status"] == "exact"
