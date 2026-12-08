"""`arp extract presets install-builtins`: bundled presets and the rule-book mirror, released in the register
(spec schema-workbench slice 2)."""

import json
import shutil
from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from typer.testing import CliRunner

from arp.api.auth import Principal, current_user
from arp.api.deps import settings_dep
from arp.api.main import app
from arp.cli.extraction import extract_app
from arp.config import Settings, get_settings
from arp.db.fields import SchemaRegistry
from arp.db.session import transaction
from arp.domains.transition.public import RULEBOOK_SCHEMA_ID
from arp.presets.registry import PRESETS, install_preset
from arp.transition_barrier import dataset
from arp.transition_data.rule_book import sign_rule_book

IDS = [*PRESETS, RULEBOOK_SCHEMA_ID]
REPO_DATA = Path(__file__).resolve().parents[1] / "arp" / "transition_barrier" / "data"
READ_ONLY = "The rule book schema is read-only; change rule_book.json and sign it."


def _install():
    return CliRunner().invoke(extract_app, ["presets", "install-builtins"])


def _lines(result):
    return result.stdout.strip().splitlines()


@pytest.fixture
def registry(pg):
    return SchemaRegistry(pg)


@pytest.fixture
def data_copy(tmp_path, monkeypatch):
    """A copy of the rule-book data directory, wired in through the setting."""
    target = tmp_path / "tb_data"
    shutil.copytree(REPO_DATA, target)
    monkeypatch.setenv("ARP_TRANSITION_BARRIER_DATA_DIR", str(target))
    get_settings.cache_clear()
    dataset.reset_caches()
    yield target
    get_settings.cache_clear()
    dataset.reset_caches()


def test_empty_register_gets_seven_released_schemas(pg, registry):  # AC-27, AC-28
    result = _install()
    assert result.exit_code == 0, result.output
    assert _lines(result) == [f"{i} v1 released" for i in IDS]
    for schema_id in IDS:
        schema = registry.get(schema_id)
        assert (schema.version, schema.release_flag, schema.released_by) == (1, True, "system:builtin")
        assert {f.status.value for f in schema.fields} == {"released"}


def test_a_second_run_changes_nothing(pg, registry):  # AC-29
    _install()
    result = _install()
    assert result.exit_code == 0 and _lines(result) == [f"{i} v1 unchanged" for i in IDS]
    assert all(registry.get(i).version == 1 for i in IDS)


def test_an_installed_but_unreleased_preset_is_released_in_place(pg, registry):  # AC-30
    install_preset("sch_green_lowcarbon", registry)
    assert _lines(_install())[0] == "sch_green_lowcarbon v1 released"
    assert registry.get("sch_green_lowcarbon").version == 1


def test_a_changed_released_field_without_a_new_field_version_stops_the_command(pg, registry):  # AC-31
    _install()
    with transaction(pg) as s:
        s.execute(text(
            "update data_schemas set body = jsonb_set(body, '{fields,0,description}', '\"changed\"') "
            "where schema_id = 'sch_eu_taxonomy' and version = 1"))
    result = _install()
    assert result.exit_code == 1
    assert _lines(result) == ["sch_green_lowcarbon v1 unchanged"]
    assert "is released at v2; changing it needs version > 2." in result.stderr
    assert registry.get("sch_eu_taxonomy").version == 1


def test_the_mirror_has_one_field_per_measured_fact(pg, registry):  # AC-32, AC-33
    _install()
    mirror = registry.get(RULEBOOK_SCHEMA_ID)
    rule_book = json.loads((REPO_DATA / "rule_book.json").read_text(encoding="utf-8"))
    expected = [f"tb_{code.lower().replace('-', '_')}_{fact['id']}"
                for code, criterion in rule_book["criteria"].items() for fact in criterion["facts"] if fact.get("type")]
    assert len(expected) == 96 and [f.field_id for f in mirror.fields] == expected
    assert mirror.name == "Transition rule book"
    assert mirror.description == f"Read-only mirror of rule_book.json v{rule_book['version']}"
    field = next(f for f in mirror.fields if f.field_id == "tb_pwr_t1_re_lcoe")
    assert (field.name, field.description, field.data_type.value, field.unit, field.version) == (
        "Renewable LCOE", "Renewable LCOE (PWR-T1)", "number", "USD/MWh", rule_book["version"])
    assert "The current year is" not in field.extraction_instructions
    assert field.extraction_instructions.endswith("Give the as-of date of the value in period_text when the source states one.")
    assert field.seed_keywords


def _edit(data_dir, change):
    raw = json.loads((data_dir / "rule_book.json").read_text(encoding="utf-8"))
    change(raw)
    (data_dir / "rule_book.json").write_text(json.dumps(raw, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def test_a_changed_fact_bumps_only_its_field(pg, registry, data_copy):  # AC-34
    _install()

    def edit(raw):
        fact = next(f for f in raw["criteria"]["PWR-T1"]["facts"] if f["id"] == "re_lcoe")
        fact["definition"] += " Levelised, real terms."

    _edit(data_copy, edit)
    version = sign_rule_book(data_copy, "tester", date(2026, 12, 6))
    result = _install()
    assert result.exit_code == 0, result.output
    assert _lines(result)[-1] == f"{RULEBOOK_SCHEMA_ID} v2 released"
    v2 = registry.get(RULEBOOK_SCHEMA_ID)
    assert v2.description == f"Read-only mirror of rule_book.json v{version}"
    assert {f.field_id: f.version for f in v2.fields if f.version != 3} == {"tb_pwr_t1_re_lcoe": version}


def test_a_keyword_edit_bumps_its_field_without_a_new_signature(pg, registry, data_copy):  # AC-46
    _install()
    path = data_copy / "fact_keywords.json"
    keywords = json.loads(path.read_text(encoding="utf-8"))
    keywords["PWR-T1"]["re_lcoe"] = [*keywords["PWR-T1"]["re_lcoe"], "brand new keyword"]
    path.write_text(json.dumps(keywords), encoding="utf-8")
    dataset.reset_caches()
    from arp.transition_barrier.extraction import _fact_keywords
    _fact_keywords.cache_clear()
    result = _install()
    assert _lines(result)[-1] == f"{RULEBOOK_SCHEMA_ID} v2 released"
    v2 = registry.get(RULEBOOK_SCHEMA_ID)
    changed = [f for f in v2.fields if f.version != 3]
    assert [f.field_id for f in changed] == ["tb_pwr_t1_re_lcoe"] and changed[0].version == 4
    assert "brand new keyword" in changed[0].seed_keywords


def test_an_analyst_draft_above_a_released_builtin_stays(pg, registry):  # AC-44
    _install()
    green = registry.get("sch_green_lowcarbon")
    first = green.fields[0].model_copy(update={"name": "Renamed by an analyst", "version": green.fields[0].version + 1})
    registry.save(green.model_copy(update={"fields": [first, *green.fields[1:]]}), base_version=1)
    result = _install()
    assert _lines(result)[0] == "sch_green_lowcarbon v1 unchanged"
    latest = registry.get("sch_green_lowcarbon")
    assert (latest.version, latest.release_flag) == (2, False)


@pytest.fixture
def client(pg):
    settings = Settings(anthropic_api_key="unused", postgres_dsn=pg)
    app.dependency_overrides[settings_dep] = lambda: settings
    app.dependency_overrides[current_user] = lambda: Principal(user_id="u", name="U", role="approver")
    yield TestClient(app)
    app.dependency_overrides.clear()


def test_the_mirror_cannot_be_changed_or_run_from_a_body(pg, registry, client):  # AC-35, AC-45
    _install()
    body = registry.get(RULEBOOK_SCHEMA_ID).model_dump(mode="json")
    changed = {**body, "name": "Mine"}
    for call in (
        lambda: client.post("/api/extraction/schemas", json=changed),
        lambda: client.post("/api/extraction/start", json={
            "profile": "custom", "companies": [{"company_id": "c1", "name": "C1"}], "datapoint_schema": body}),
        lambda: client.post("/api/extraction/runs", json={
            "companies": [{"company_id": "c1", "name": "C1"}], "datapoint_schema": body}),
    ):
        r = call()
        assert (r.status_code, r.json()["detail"]) == (409, READ_ONLY)
    assert registry.get(RULEBOOK_SCHEMA_ID).version == 1


def _demo_pack(monkeypatch, tmp_path, builtins):
    """scripts/demo_pack.py import with the database tools stubbed; `builtins` is what install-builtins returns."""
    import importlib.util
    import subprocess
    import sys

    spec = importlib.util.spec_from_file_location("demo_pack_under_test", Path(__file__).resolve().parents[1] / "scripts" / "demo_pack.py")
    demo_pack = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(demo_pack)
    pack = tmp_path / "demo-pack"
    pack.mkdir()
    (pack / "manifest.json").write_text(json.dumps({"folders": {}, "alembic_revision": "x", "counts": {"companies": 1}}))
    (pack / "db.sql").write_text("")
    ran = []

    def run(cmd, **_kw):
        ran.append(cmd)
        if cmd[-2:] == ["presets", "install-builtins"]:
            return builtins
        return subprocess.CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(demo_pack, "_extract", lambda *_a: pack)
    monkeypatch.setattr(demo_pack, "_psql", lambda _dsn, sql: "0" if "information_schema" in sql else "1")
    monkeypatch.setattr(demo_pack.shutil, "which", lambda _name: "/usr/bin/psql")
    monkeypatch.setattr(demo_pack.subprocess, "run", run)
    monkeypatch.setattr(sys, "executable", "python")
    return demo_pack, ran


def test_the_demo_pack_import_installs_the_builtins(monkeypatch, tmp_path, capsys):  # AC-38
    import subprocess

    ok = subprocess.CompletedProcess([], 0, "\n".join(f"{i} v1 released" for i in IDS) + "\n", "")
    demo_pack, ran = _demo_pack(monkeypatch, tmp_path, ok)
    assert demo_pack.import_pack(Settings(anthropic_api_key="unused", postgres_dsn="postgresql://x/y"), tmp_path / "pack.tgz") == 0
    out = capsys.readouterr().out.splitlines()
    assert out[-1] == "ok builtins: 7 schemas" and out[-2].startswith("ok companies")
    assert ["python", "-m", "arp", "extract", "presets", "install-builtins"] in ran


def test_a_failing_builtins_step_fails_the_import(monkeypatch, tmp_path, capsys):
    import subprocess

    bad = subprocess.CompletedProcess([], 1, "", "first\nthe last line\n")
    demo_pack, _ = _demo_pack(monkeypatch, tmp_path, bad)
    assert demo_pack.import_pack(Settings(anthropic_api_key="unused", postgres_dsn="postgresql://x/y"), tmp_path / "pack.tgz") == 1
    assert capsys.readouterr().out.splitlines()[-1] == "FAIL builtins: the last line"
