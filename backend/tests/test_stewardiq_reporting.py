"""StewardIQ FIR VOICE reporting, Layer A and Layer B (spec stewardiq-reporting-design).

Uses its own database at Alembic head (the 0004 views and stw_report_runs are not in the ORM), seeded with six
companies and `arp stewardship voice-demo-seed`. Skipped without ARP_TEST_POSTGRES_DSN, except the pure rows.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import os
import re
import subprocess
import uuid
from contextlib import contextmanager
from pathlib import Path

import pytest
from alembic import command
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, make_url, pool, text
from typer.testing import CliRunner

DSN = os.environ.get("ARP_TEST_POSTGRES_DSN")
needs_pg = pytest.mark.skipif(not DSN, reason="ARP_TEST_POSTGRES_DSN not set -- opt-in Postgres integration test")
REPO = Path(__file__).resolve().parents[2]
R = "/api/stewardship/reporting"
USERS = [
    {"token": "tv", "user_id": "viewer1", "name": "viewer1", "role": "viewer"},
    {"token": "ta", "user_id": "Analyst1", "name": "analyst1", "role": "analyst"},
    {"token": "tp1", "user_id": "approver1", "name": "approver1", "role": "approver"},
    {"token": "tp2", "user_id": "approver2", "name": "approver2", "role": "approver"},
]
COMPANIES = ["Alpha Steel", "Bravo Power", "Charlie Cement", "Delta Chemicals", "Echo Mining", "Foxtrot Airlines"]


@contextmanager
def _database(companies: list[str]):
    from arp.db.migrations import alembic_config

    name = f"arp_rep_{uuid.uuid4().hex[:10]}"
    admin = create_engine(DSN, poolclass=pool.NullPool, isolation_level="AUTOCOMMIT")
    dsn = make_url(DSN).set(database=name).render_as_string(hide_password=False)
    with admin.connect() as conn:
        conn.execute(text(f"CREATE DATABASE {name}"))
    try:
        command.upgrade(alembic_config(dsn), "head")
        engine = create_engine(dsn, poolclass=pool.NullPool)
        with engine.begin() as conn:
            for c in companies:
                conn.execute(text("INSERT INTO companies (name) VALUES (:n)"), {"n": c})
        engine.dispose()
        yield dsn
    finally:
        with admin.connect() as conn:
            conn.execute(text(f"DROP DATABASE IF EXISTS {name} WITH (FORCE)"))
        admin.dispose()


def _rows(dsn: str, sql: str, **params) -> list[tuple]:
    engine = create_engine(dsn, poolclass=pool.NullPool)
    try:
        with engine.connect() as conn:
            return [tuple(r) for r in conn.execute(text(sql), params)]
    finally:
        engine.dispose()


def _seed(monkeypatch, dsn: str):
    from arp.cli.stewardship import stewardship_app
    from arp.config import get_settings

    monkeypatch.setenv("ARP_POSTGRES_DSN", dsn)
    get_settings.cache_clear()
    try:
        return CliRunner().invoke(stewardship_app, ["voice-demo-seed"])
    finally:
        get_settings.cache_clear()


@pytest.fixture(scope="module")
def db():
    with _database(COMPANIES) as dsn:
        yield dsn


@pytest.fixture
def api(db, monkeypatch, tmp_path):
    from arp.api.deps import get_engagement_store, get_stream_store, settings_dep
    from arp.api.main import app
    from arp.config import Settings, get_settings

    def clear_caches():  # the routes cache stores built on this module's throwaway database and tmp streams dir
        get_settings.cache_clear()
        get_engagement_store.cache_clear()
        get_stream_store.cache_clear()

    res = _seed(monkeypatch, db)
    assert res.exit_code == 0, res.output
    users = tmp_path / "users.json"
    users.write_text(json.dumps({"users": USERS}))
    monkeypatch.setenv("ARP_POSTGRES_DSN", db)
    monkeypatch.setenv("ARP_STEWARDSHIP_STREAMS_DIR", str(tmp_path / "streams"))
    clear_caches()
    app.dependency_overrides.clear()
    app.dependency_overrides[settings_dep] = lambda: Settings(users_file=users, auth_mode="local", postgres_dsn=db)
    client = TestClient(app)

    def call(method: str, path: str, token: str, **kw):
        return client.request(method, f"{R}{path}", headers={"Authorization": f"Bearer {token}"}, **kw)

    yield call
    app.dependency_overrides.clear()
    clear_caches()


# --- demo seed (AC-44 to AC-46) ---


@needs_pg
def test_ac44_ac45_seed_prints_counts_and_is_idempotent(db, monkeypatch):
    for _ in range(2):
        res = _seed(monkeypatch, db)
        assert res.exit_code == 0, res.output
        assert "voice demo: 6 engagements, 5 assessments" in res.output
    assert _rows(db, "SELECT count(*) FROM stw_engagements WHERE source = 'voice_demo'") == [(6,)]
    assert _rows(db, "SELECT count(*) FROM stw_evidence_assessments e JOIN stw_engagements g USING (engagement_id) "
                     "WHERE g.source = 'voice_demo'") == [(5,)]


@needs_pg
def test_ac46_seed_needs_six_companies(monkeypatch):
    with _database(COMPANIES[:3]) as dsn:
        res = _seed(monkeypatch, dsn)
        assert res.exit_code == 1
        assert "voice-demo-seed needs 6 companies in the companies table, found 3" in res.output
        assert _rows(dsn, "SELECT count(*) FROM stw_engagements WHERE source = 'voice_demo'") == [(0,)]


@needs_pg
def test_seed_reruns_after_activities_were_logged(db, monkeypatch):
    assert _seed(monkeypatch, db).exit_code == 0
    engine = create_engine(db, poolclass=pool.NullPool)
    with engine.begin() as conn:
        conn.execute(text("INSERT INTO stw_activities (activity_id, source, engagement_id, objective_id) "
                          "VALUES ('act_demo', 'manual', 'voice_demo_1', 'voice_demo_1_o1')"))
        conn.execute(text("INSERT INTO stw_evidence_suggestions (suggestion_id, source, kind, company_id, engagement_id, "
                          "quote, activity_id) VALUES ('sug_demo', 'manual', 'outcome', 'voice_demo_1', 'voice_demo_1', "
                          "'q', 'act_demo')"))
    engine.dispose()
    res = _seed(monkeypatch, db)
    assert res.exit_code == 0, res.output
    assert _rows(db, "SELECT count(*) FROM stw_activities WHERE activity_id = 'act_demo'") == [(0,)]
    assert _rows(db, "SELECT count(*) FROM stw_evidence_suggestions WHERE suggestion_id = 'sug_demo'") == [(0,)]


# --- Layer A (AC-1 to AC-12, AC-58) ---


@needs_pg
def test_ac1_to_ac4_external_ledger(api):
    d = api("GET", "/layer-a", "tv").json()
    assert (d["audience"], d["view"], d["column_count"], d["row_count"]) == ("external", "v_voice_layer_a_external", 50, 5)
    rows = d["rows"]
    assert [r["case_id"] for r in rows] == [f"voice_demo_{i}" for i in range(1, 6)]
    assert [r["reporting_gate_status"] for r in rows] == [
        "REPORTABLE", "REPORTABLE", "REPORTABLE", "HELD - PENDING VALIDATION", "IN PROGRESS - UNSCORED"]
    assert [r["derived_voice_category"] for r in rows] == [
        "Transformation", "Contributory", "Signal", "Pending Assessment", "Pending Assessment"]
    held = rows[3]
    assert held["reportable_influence_level"] is None
    assert held["influence_rationale"] == "Held pending four-eyes validation"
    assert (d["masked_l3_count"], d["excluded_dialogues_count"]) == (1, 1)


@needs_pg
def test_ac5_ac6_internal_audit_for_analyst(api):
    d = api("GET", "/layer-a?audience=internal_audit", "ta").json()
    assert (d["view"], d["column_count"], d["row_count"], d["masked_l3_count"]) == (
        "v_voice_layer_a_internal_audit", 51, 6, 1)
    assert d["columns"][-1] == "proposed_influence_level"
    row4 = next(r for r in d["rows"] if r["case_id"] == "voice_demo_4")
    assert (row4["proposed_influence_level"], row4["influence_rationale"]) == (3, "Demo rationale for voice_demo_4.")


@needs_pg
@pytest.mark.parametrize("path", ["/layer-a", "/layer-a.csv", "/layer-a.pdf"])
def test_ac7_viewer_cannot_read_internal_audit(api, path):
    r = api("GET", f"{path}?audience=internal_audit", "tv")
    assert r.status_code == 403
    assert r.json()["detail"] == "Requires role 'analyst' or higher"


@needs_pg
def test_ac8_ac58_audience_validated_unknown_params_ignored(api):
    assert api("GET", "/layer-a?audience=other", "tv").status_code == 422
    assert api("GET", "/layer-a?client_id=x", "tv").json()["rows"] == api("GET", "/layer-a", "tv").json()["rows"]


@needs_pg
def test_ac9_ac10_csv(api):
    r = api("GET", "/layer-a.csv", "tv")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    assert 'filename="voice_layer_a_external.csv"' in r.headers["content-disposition"]
    rows = list(csv.reader(io.StringIO(r.text)))
    assert len(rows[0]) == 50 and len(rows) == 6
    row4 = dict(zip(rows[0], next(x for x in rows[1:] if x[0] == "voice_demo_4"), strict=True))
    assert row4["reportable_influence_level"] == ""
    assert row4["influence_rationale"] == "Held pending four-eyes validation"


@needs_pg
def test_ac11_pdf(api):
    r = api("GET", "/layer-a.pdf", "tv")
    assert r.status_code == 200 and r.headers["content-type"] == "application/pdf"
    assert r.content.startswith(b"%PDF-1.4") and r.content.rstrip().endswith(b"%%EOF")
    assert r.content.count(b"level MASKED") == 1
    assert b"Rows: 5 | Columns: 50 | Held: 1" in r.content


@needs_pg
def test_ac12_empty_ledger(monkeypatch):
    from arp.domains.stewardiq.reporting.layer_a import ledger

    with _database([]) as dsn:
        d = ledger(dsn)
    assert (d["row_count"], d["rows"], d["column_count"]) == (0, [], 50)


# --- Layer B narrative (AC-13 to AC-21, AC-57) ---


@needs_pg
def test_ac13_ac15_ac57_default_narrative(api):
    d = api("POST", "/layer-b", "ta", json={"framework": "fir_voice"}).json()
    md = d["markdown"]
    assert md.startswith("# FIR VOICE Stewardship Outcome Brief\n\nRecords: 5 · Held pending validation: 1")
    assert d["toggles"] == {"engagement": True, "voting": True, "evidence_triad": True, "anonymise": False}
    heads = ["## Engagement objectives", "## Proxy voting (SEC Form N-PX)", "## Evidence triad"]
    assert [md.index(h) for h in heads] == sorted(md.index(h) for h in heads)
    assert "escalation" not in md.lower() and "benchmark" not in md.lower()
    assert d["e8_status"] == "clean" and d["e8_flags"] == []


@needs_pg
@pytest.mark.parametrize("fw,title", [
    ("uksc", "UK Stewardship Code Reporting Narrative"),
    ("srd2", "SRD II Engagement Disclosure"),
    ("sfdr", "SFDR Principal Adverse Impact Stewardship Brief"),
])
def test_ac14_framework_titles(api, fw, title):
    assert api("POST", "/layer-b", "ta", json={"framework": fw}).json()["markdown"].splitlines()[0] == f"# {title}"


@needs_pg
def test_ac16_toggles(api):
    md = api("POST", "/layer-b", "ta", json={"toggles": {"voting": False, "evidence_triad": False}}).json()["markdown"]
    assert "## Engagement objectives" in md and "## Proxy voting" not in md and "## Evidence triad" not in md


@needs_pg
def test_ac17_ac18_held_and_dialogue_rows(api):
    md = api("POST", "/layer-b", "ta", json={"framework": "fir_voice"}).json()["markdown"]
    assert "- Delta Chemicals: Publish a transition capex plan with yearly figures. (Pending Assessment, level withheld, gate: HELD - PENDING VALIDATION)." in md
    triad = next(ln for ln in md.splitlines() if ln.startswith("- Delta Chemicals: outputs:"))
    assert "rationale: Held pending four-eyes validation" in triad and "Demo rationale for voice_demo_4" not in md
    assert "Foxtrot Airlines" not in md


@needs_pg
def test_ac19_anonymise(api):
    md = api("POST", "/layer-b", "ta", json={"toggles": {"anonymise": True}}).json()["markdown"]
    assert all(f"Issuer {c}" in md for c in "ABCDE")
    assert not any(name.lower() in md.lower() for name in COMPANIES[:5])


@needs_pg
def test_ac20_ac21_rejected_requests(api):
    assert api("POST", "/layer-b", "ta", json={"framework": "escalation_brief"}).status_code == 422
    assert api("POST", "/layer-b", "ta", json={"toggles": {"escalation": True}}).status_code == 422
    before = len(api("GET", "/layer-b/runs", "tv").json()["runs"])
    assert api("POST", "/layer-b", "tv", json={"framework": "fir_voice"}).status_code == 403
    assert len(api("GET", "/layer-b/runs", "tv").json()["runs"]) == before


def test_anonymise_labels_after_z():
    from arp.domains.stewardiq.reporting.layer_b import anonymise

    rows = [{"company_id": str(i), "issuer_name": f"Co{i:02d}x"} for i in range(28)]
    out = anonymise(", ".join(r["issuer_name"] for r in rows), rows).split(", ")
    assert (out[0], out[25], out[26], out[27]) == ("Issuer A", "Issuer Z", "Issuer 27", "Issuer 28")


# --- report runs (AC-22 to AC-35, AC-53, AC-56) ---

CLEAN = "# Brief\n\nThe company published a transition plan."


def _save(api, token: str, markdown: str = CLEAN):
    return api("POST", "/layer-b/runs", token, json={"framework": "fir_voice", "markdown": markdown})


@needs_pg
def test_ac22_ac23_save_draft(api, db):
    r = _save(api, "ta")
    assert r.status_code == 201
    run = r.json()
    assert (run["status"], run["generated_by"], run["e8_style_status"], run["flag_count"]) == ("draft", "analyst1", "clean", 0)
    assert run["content_sha256"] == hashlib.sha256(CLEAN.encode()).hexdigest()
    assert _rows(db, "SELECT report_layer, audience, export_format, status FROM stw_report_runs WHERE report_run_id = :i",
                 i=run["report_run_id"]) == [("layer_b_narrative", "external", "md", "draft")]


@needs_pg
def test_ac24_ac25_flagged_and_blank(api):
    run = _save(api, "ta", "We secured a guarantee of results.").json()
    assert (run["e8_style_status"], run["flag_count"]) == ("flagged", 2)
    assert [f["phrase"] for f in run["e8_flags"]] == ["we secured", "guarantee"]
    before = len(api("GET", "/layer-b/runs", "tv").json()["runs"])
    assert _save(api, "ta", "   ").status_code == 422
    assert len(api("GET", "/layer-b/runs", "tv").json()["runs"]) == before


@needs_pg
def test_ratify_loses_a_race_with_409(api, db, monkeypatch):
    from arp.domains.stewardiq.reporting import runs

    rid = _save(api, "ta").json()["report_run_id"]
    real = runs.check_approval

    def other_approver_first(**kw):
        engine = create_engine(db, poolclass=pool.NullPool)
        with engine.begin() as conn:  # a second request ratifies between our read and our update
            conn.execute(text("UPDATE stw_report_runs SET status = 'ratified', ratified_by = 'approver2', "
                              "approved_by = 'approver2', ratified_at = now() WHERE report_run_id = :i"), {"i": rid})
        engine.dispose()
        return real(**kw)

    monkeypatch.setattr(runs, "check_approval", other_approver_first)
    r = api("POST", f"/layer-b/runs/{rid}/ratify", "tp1")
    assert r.status_code == 409 and r.json()["detail"] == f"Report run {rid} is already ratified"
    assert _rows(db, "SELECT ratified_by FROM stw_report_runs WHERE report_run_id = :i", i=rid) == [("approver2",)]


@needs_pg
def test_ac26_to_ac35_ratify_and_export(api, db):
    rid = _save(api, "ta").json()["report_run_id"]
    draft_export = api("GET", f"/layer-b/runs/{rid}/export?format=md", "tv")
    assert draft_export.status_code == 409 and draft_export.json()["detail"] == "Only a ratified report can be exported"
    r = api("POST", f"/layer-b/runs/{rid}/ratify", "ta")
    assert r.status_code == 403 and r.json()["detail"] == "Requires role 'approver' for ratifying a Layer B report"
    r = api("POST", f"/layer-b/runs/{rid}/ratify", "tp1")
    assert r.status_code == 200
    assert (r.json()["status"], r.json()["ratified_by"]) == ("ratified", "approver1") and r.json()["ratified_at"]
    assert _rows(db, "SELECT approved_by, ratified_by FROM stw_report_runs WHERE report_run_id = :i", i=rid) == [
        ("approver1", "approver1")]
    assert api("POST", f"/layer-b/runs/{rid}/ratify", "tp2").status_code == 409
    md = api("GET", f"/layer-b/runs/{rid}/export?format=md", "tv")
    assert md.status_code == 200 and md.headers["content-type"].startswith("text/markdown")
    assert md.content == CLEAN.encode() and f"voice_layer_b_fir_voice_{rid}.md" in md.headers["content-disposition"]
    assert api("GET", f"/layer-b/runs/{rid}/export?format=pdf", "tv").content.startswith(b"%PDF-1.4")
    pytest.importorskip("pptx")
    assert api("GET", f"/layer-b/runs/{rid}/export?format=pptx", "tv").content.startswith(b"PK")


@needs_pg
def test_ac28_four_eyes(api):
    rid = _save(api, "tp1").json()["report_run_id"]
    r = api("POST", f"/layer-b/runs/{rid}/ratify", "tp1")
    assert r.status_code == 403
    assert r.json()["detail"] == "Four-eyes rule: ratifying a Layer B report needs an approver who is not an author"
    assert api("GET", f"/layer-b/runs/{rid}", "tv").json()["status"] == "draft"


@needs_pg
def test_ac30_e8_gate_blocks_ratify(api):
    rid = _save(api, "ta", "We secured a guarantee of results.").json()["report_run_id"]
    r = api("POST", f"/layer-b/runs/{rid}/ratify", "tp1")
    assert r.status_code == 422
    assert r.json()["detail"].startswith("E8 style gate:") and "2 flagged phrase(s)" in r.json()["detail"]
    run = api("GET", f"/layer-b/runs/{rid}", "tv").json()
    assert (run["status"], run["ratified_by"]) == ("draft", None)


@needs_pg
def test_ac32_ac56_missing_and_immutable(api):
    assert api("POST", "/layer-b/runs/rep_missing/ratify", "tp1").status_code == 404
    assert api("GET", "/layer-b/runs/rep_missing", "tv").status_code == 404
    rid = _save(api, "ta").json()["report_run_id"]
    for method in ("PUT", "PATCH"):
        assert api(method, f"/layer-b/runs/{rid}", "ta", json={"markdown": "changed"}).status_code == 405
    assert api("GET", f"/layer-b/runs/{rid}", "tv").json()["markdown"] == CLEAN


@needs_pg
def test_ac52_style_check_unchanged(api):
    r = api("POST", "/../style/check", "ta", json={"text": "we secured"})
    assert r.status_code == 200 and [f["phrase"] for f in r.json()["flags"]] == ["we secured"]


# --- repo guards (AC-48, AC-49, AC-59) ---


def test_ac48_ac49_no_migration_no_orm_class():
    out = subprocess.run(["git", "diff", "--name-only", "--diff-filter=A", "origin/main...HEAD", "--",
                          "backend/migrations/versions"], cwd=REPO, capture_output=True, text=True)
    # other features may add migrations; this one adds none for its own tables
    added = [REPO / name for name in out.stdout.split()]
    assert not [f.name for f in added if {"stw_report_runs", "stw_evidence_assessments"} & set(re.findall(r"\w+", f.read_text()))]
    # slice 5 of postgres-only-state declares the stw_* tables on the ORM, so the "no ORM class" half is retired


def test_ac59_no_llm_in_reporting():
    src = "\n".join(p.read_text() for p in (REPO / "backend/arp/domains/stewardiq/reporting").glob("*.py"))
    assert "arp.llm" not in src and "arp.platform.llm" not in src


@needs_pg
def test_house_report_reads_the_voice_demo_rows(api):
    r = api("GET", "/../report", "tv")
    assert r.status_code == 200, r.text


def test_markdown_pdf_keeps_every_string_closed():
    """Review blocker: a long line with brackets must not leave a PDF string open."""
    from arp.domains.stewardiq.reporting.render import render_markdown_pdf

    long = "- Charlie Chemicals SE: outputs: " + "Letters (two) and meetings (three) with the board. " * 8
    pdf = render_markdown_pdf(f"# Brief\n\n{long}\n{long}\nEnd line (last).")
    ops = [ln for ln in pdf.split(b"\n") if ln.endswith(b"Tj T*")]
    assert ops and all(ln.startswith(b"(") and ln.endswith(b") Tj T*") for ln in ops)
    text = b"".join(ln[1:-7] for ln in ops).replace(b"\\(", b"(").replace(b"\\)", b")")
    assert text.count(b"(two)") == 16 and b"End line (last)." in text
