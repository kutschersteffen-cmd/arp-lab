"""`arp golden-set theme` on risk sets (spec theme-risk-mode, slice 3)."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from arp.cli import app
from arp.config import get_settings
from arp.storage.taxonomy_store import TaxonomyStore

EXPOSURE = Path(__file__).parent / "golden" / "exposure"
WATER_TAX = EXPOSURE / "water_scarcity_exposed" / "taxonomies"
SEEDS = {"Operations": ["cooling water"], "Supply chain": ["supplier water"], "Regulation": ["water permit"]}
CASES = [  # case, label, document lines, adjudicator (verdict, confidence, quote) or None
    ("p", "exposed_disclosed", ["Item 1A. Risk Factors", "Water scarcity could disrupt our plants.",
                                "We recycle water at every plant.", "Item 1B. Unresolved Staff Comments",
                                "Our plants use cooling water."], ("include", 0.90, "Our plants use cooling water.")),
    ("q", "exposed_undisclosed", ["Item 1A. Risk Factors", "Competition is intense.", "Item 1B. Unresolved Staff Comments",
                                  "Our plants use cooling water in dry regions.", "Water scarcity is a global issue."],
     ("include", 0.80, None)),
    ("r", "not_exposed", ["Item 1A. Risk Factors", "Water scarcity may affect cities where we operate.",
                          "Item 1B. Unresolved Staff Comments", "We write software."], None),
    ("s", "exposed_undisclosed", None, None),
    ("t", "not_exposed", ["We operate under a water permit."], ("exclude", 0.85, None)),
    ("u", "exposed_disclosed", ["Our supplier water use is high.", "Water scarcity is a risk for us."],
     ("include", 0.60, "Our supplier water use is high.")),
    ("v", "not_exposed", ["Our plants use cooling water."], ("include", 0.75, "This sentence is not in the file.")),
]


def _set(root, split="tune"):
    root.mkdir()
    rows = [{"case_id": c, "company": c.upper(), "label": lab, "role": "r", "rationale": "x", "split": split,
             "label_sources": ["https://example.com/a"], "documents": [{"url": "https://example.com/d.pdf"}]}
            for c, lab, _, _ in CASES]
    (root / "cases.json").write_text(json.dumps({"set_id": "fixture_risk", "kind": "risk", "subject": "s",
                                                 "labels": ["exposed_disclosed", "exposed_undisclosed", "not_exposed"],
                                                 "checked_on": "2026-11-02", "cases": rows}))
    tax = TaxonomyStore(WATER_TAX).get("tax_water_scarcity_exposed").model_dump(mode="json")
    tax["taxonomy_id"] = "tax_fixture_risk"
    tax["theme"]["risk_terms"] = ["water scarcity"]
    for a in tax["theme"]["activities"]:
        a["seed_keywords"] = SEEDS[a["name"]]
    d = root / "taxonomies" / "tax_fixture_risk"
    d.mkdir(parents=True)
    (d / "latest.json").write_text('{"latest_version": 1}')
    (d / "v1.json").write_text(json.dumps(tax))


@pytest.fixture
def env(tmp_path, monkeypatch, pg):  # the match graph reads the stored document index
    monkeypatch.setattr("arp.db.session.require_postgres", lambda s: None)
    monkeypatch.setattr("arp.db.session.require_cutover", lambda s: None)
    docs, standins, scorecards = tmp_path / "docs", tmp_path / "standins", tmp_path / "S"
    (standins / "model").mkdir(parents=True)
    scorecards.mkdir()
    (tmp_path / "empty").mkdir()
    adjudications = []
    for case, _, lines, adj in CASES:
        if lines is None:
            continue
        f = docs / case / "annual_report" / f"{case}.txt"
        f.parent.mkdir(parents=True)
        f.write_text("\n".join(lines))
        if adj is not None:
            verdict, conf, quote = adj
            doc_id = f"{case}_{hashlib.sha256(f.read_bytes()).hexdigest()[:16]}"
            cites = [{"doc_id": doc_id, "doc_type": "other", "quote": quote}] if quote else []
            adjudications.append({"output": {"verdict": verdict, "confidence": conf, "adjudicator_rationale": "r",
                                             "exposure_estimate": "pure_play" if verdict == "include" else "none",
                                             "citations": cites}})
    (standins / "model" / "AgentOpinion.json").write_text(json.dumps(
        {"output": {"stance": "s", "rationale": "r", "citations": [], "exposure_estimate": "pure_play"}}))
    (standins / "model" / "AdjudicatorOutput.json").write_text(json.dumps(adjudications))
    (standins / "model" / "MitigationQuotes.json").write_text(json.dumps(
        [{"output": {"quotes": ["We recycle water at every plant."]}}, {"output": {"quotes": ["We pray for rain."]}}]))
    for k, v in {"ARP_STANDINS_DIR": standins, "ARP_SCORECARDS_DIR": scorecards, "ARP_HYBRID_RETRIEVAL_ENABLED": "false",
                 "ARP_MODELS_UNIVERSE_FUNNEL_ENABLED": "false"}.items():
        monkeypatch.setenv(k, str(v))
    for key in ("ARP_ANTHROPIC_API_KEY", "ARP_GEMINI_API_KEY"):  # stand-ins refuse to run beside a real key
        monkeypatch.delenv(key, raising=False)
    get_settings.cache_clear()
    yield tmp_path
    get_settings.cache_clear()


def _run(*args):
    return CliRunner().invoke(app, ["golden-set", "theme", *args])


def _calls(env, name):
    path = env / "standins" / "calls.jsonl"
    lines = path.read_text().splitlines() if path.exists() else []
    return sum(f'"name": "{name}"' in line for line in lines)


def test_risk_set_scores_tune_split(env):
    _set(env / "R")
    r = _run("--set", str(env / "R"), "--documents-dir", str(env / "docs"), "--split", "tune", "--out", str(env / "r.json"))
    assert r.exit_code == 0, r.output
    assert """split: tune
companies: 7 (exposed_disclosed 2, exposed_undisclosed 2, not_exposed 3)
not assessed: 2
put in: 4
precision: 0.750
recall exposed_disclosed: 1.000
recall exposed_undisclosed: 0.500
label accuracy: 0.714
quotes found in source: 0.667
confidence 0.90-1.00: calls 1, correct 1, rate 1.000
confidence 0.70-0.90: calls 3, correct 2, rate 0.667
confidence 0.50-0.70: calls 1, correct 1, rate 1.000
confidence 0.00-0.50: calls 0, correct 0, rate n/a""" in r.output
    assert _calls(env, "AdjudicatorOutput") == 5 and _calls(env, "MitigationQuotes") == 2
    tune = json.loads((env / "r.json").read_text())["splits"]["tune"]
    assert list(tune) == ["companies", "labels", "not_assessed", "put_in", "precision", "recall_exposed_disclosed",
                          "recall_exposed_undisclosed", "label_accuracy", "quotes_found", "confidence", "cases"]
    assert (tune["companies"], tune["not_assessed"], tune["put_in"], tune["precision"], tune["label_accuracy"],
            tune["quotes_found"]) == (7, 2, 4, 0.75, 0.714, 0.667)
    assert tune["labels"] == {"exposed_disclosed": 2, "exposed_undisclosed": 2, "not_exposed": 3}
    cases = {c["case_id"]: c for c in tune["cases"]}
    assert list(cases) == list("pqrstuv")
    assert cases["s"] == {"case_id": "s", "label": "exposed_undisclosed", "predicted": "not_assessed",
                          "assessed": False, "put_in": False, "confidence": None, "correct": None}
    assert (cases["v"]["predicted"], cases["v"]["put_in"], cases["v"]["confidence"], cases["v"]["correct"]) == \
        ("exposed_undisclosed", True, 0.75, False)
    assert (cases["r"]["predicted"], cases["r"]["confidence"]) == ("not_exposed", None)
    assert tune["confidence"][1] == {"low": 0.7, "high": 0.9, "calls": 3, "correct": 2, "rate": 0.667}
    assert not list((env / "S").iterdir())


def test_risk_holdout_gate_and_refusals(env):
    _set(env / "RH", split="holdout")
    base = ("--set", str(env / "RH"), "--documents-dir", str(env / "docs"), "--split", "holdout")
    r = _run(*base, "--min-precision", "0.8")
    assert r.exit_code == 1 and "Holdout precision 0.750 is below 0.8." in r.output
    assert (env / "S" / "tax_fixture_risk_v1.json").exists()
    calls = _calls(env, "AdjudicatorOutput")
    r = _run(*base, "--min-recall-core", "0.5")
    assert r.exit_code == 1 and "--min-recall-core needs an activity set." in r.output
    r = _run(*base, "--taxonomies-dir", str(EXPOSURE / "electrolyser_makers" / "taxonomies"),
             "--taxonomy", "tax_electrolyser_makers")
    assert r.exit_code == 1 and "Taxonomy tax_electrolyser_makers is not a risk theme." in r.output
    assert _calls(env, "AdjudicatorOutput") == calls


def test_water_scarcity_set_without_documents(env):
    r = _run("--set", "water_scarcity_exposed", "--documents-dir", str(env / "empty"), "--split", "tune")
    assert r.exit_code == 0, r.output
    for line in ("companies: 33 (exposed_disclosed 13, exposed_undisclosed 9, not_exposed 11)", "not assessed: 33",
                 "put in: 0", "precision: n/a", "label accuracy: 0.000"):
        assert line in r.output


def test_activity_set_refuses_risk_taxonomy(env):
    r = _run("--set", "electrolyser_makers", "--documents-dir", str(env / "empty"), "--split", "tune",
             "--taxonomies-dir", str(WATER_TAX), "--taxonomy", "tax_water_scarcity_exposed")
    assert r.exit_code == 1
    assert "Taxonomy tax_water_scarcity_exposed is a risk theme; this set needs an activity theme." in r.output


def test_water_scarcity_taxonomy():
    tax = TaxonomyStore(WATER_TAX).get("tax_water_scarcity_exposed")
    assert tax.theme.kind == "risk"
    assert tax.theme.risk_terms == ["water scarcity", "water stress", "water shortage", "water availability",
                                    "water supply", "drought", "arid"]
    assert [(a.name, len(a.seed_keywords)) for a in tax.theme.activities] == \
        [("Operations", 16), ("Supply chain", 16), ("Regulation", 16)]
