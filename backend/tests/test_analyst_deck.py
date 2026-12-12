"""Slice F of the analyst agent (spec analyst-agent-lab): a Present deck seeded from an analyst run, with a sources slide
(AC-15, AC-16; AC-20 is the existing presentation suites staying green)."""
from __future__ import annotations

from arp.agent.presentation.analyst_deck import build_analyst_deck
from arp.agent.presentation.gather import GatherPlan, PresentationIn, PresentationSource, _dataset, brief_title, gather
from arp.agent.presentation.sources import Source
from arp.analyst.deck import source_rows, supported_claims
from arp.analyst.models import (
    AnalystBrief,
    AnalystPackage,
    BriefTheme,
    Claim,
    ClaimVerdict,
    Evidence,
    Rating,
    UniverseMember,
)
from arp.core.auth import Principal
from arp.db.json_document_repo import JsonDocumentRepo
from arp.reporting.house_pipeline import _sources_slides, build_house_deck
from arp.reporting.visual_qa import QAResult
from arp.schemas.reporting import (
    SOURCES_PREFIX,
    LayoutInstructions,
    OutputFormat,
    ReportRequest,
    ReportStatus,
    SlideContent,
    Storyline,
    StorylineSlide,
)
from arp.schemas.visuals import NextAction, Points
from arp.storage.reporting_store import ReportingStore
from tests.test_presentations_api_pg import STORYLINE, env  # noqa: F401 -- the API fixture

UNSUPPORTED = "RWE verdoppelt die Speicherkapazität bis 2027"
SUPPORTED = "Eon investiert 1,2 Mrd EUR in Netzspeicher"


def _ev(doc: str, page: int) -> Evidence:
    return Evidence(doc_id=doc, page=page, quote=f"quote {doc} {page}")


def _package(**kw) -> AnalystPackage:
    brief = AnalystBrief(question="Baue mir ein Universum für Netzspeicher", language="de",
                         theme=BriefTheme(catalog_id="t1", name="Grid-scale battery storage", status="ratified"))
    base = dict(
        run_id="run_1", brief=brief, status="complete",
        universe=[UniverseMember(company_id="c1", name="Eon", role="pure_play", reason="Speicherbetreiber", evidence=[_ev("eon_2025", 12)]),
                  UniverseMember(company_id="c2", name="RWE", role="significant", reason="Große Pipeline",
                                 evidence=[_ev("rwe_2025", 49), _ev("rwe_2025", 12)])],
        rating=Rating(scorecard_id="s1", bands={"c1": "A", "c2": "B"}),
        claims=[Claim(claim_id="k1", text=SUPPORTED, numbers=[1.2], evidence=[_ev("eon_2025", 30)]),
                Claim(claim_id="k2", text=UNSUPPORTED, numbers=[2.0], evidence=[_ev("rwe_2025", 77)])],
        verdicts=[ClaimVerdict(claim_id="k1", verdict="supported", reason="ok"),
                  ClaimVerdict(claim_id="k2", verdict="unsupported", reason="Zahl nicht im Text")],
    )
    return AnalystPackage(**{**base, **kw})


def test_a_claim_with_a_failing_second_verdict_is_not_supported():
    p = _package()
    p.verdicts.append(ClaimVerdict(claim_id="k1", verdict="unsupported", reason="zweite Prüfung"))
    assert supported_claims(p) == []


def test_sources_list_each_cited_document_with_its_pages_but_not_those_of_dropped_claims():
    p = _package()
    assert source_rows(p, supported_claims(p)) == [{"Dokument": "eon_2025", "Seiten": "12, 30"}, {"Dokument": "rwe_2025", "Seiten": "12, 49"}]


async def test_ac15_unsupported_claim_never_reaches_the_deck(tmp_path, fake_llm):
    store = ReportingStore(tmp_path / "reports", tmp_path / "tpl")
    llm = fake_llm({"GatherPlan": [GatherPlan(reads=[])], "Storyline": [Storyline(**STORYLINE)]})
    point = f"Nicht belegt: {UNSUPPORTED}"  # written by the run (slice C)
    report_id = await build_analyst_deck(_package(open_points=[point]), llm=llm, store=store)
    request = store.load_request(report_id)
    everything = request.qualitative_notes + str([d.rows for d in request.datasets]) + " ".join(llm.prompts)
    assert UNSUPPORTED not in everything and "rwe_2025 S. 77" not in everything
    assert SUPPORTED in request.qualitative_notes
    assert SOURCES_PREFIX not in llm.prompts[-1]  # the Storyline prompt: the table is for the closing slides, not for the storyline model
    manifest = store.load_manifest(report_id)
    assert manifest.status == ReportStatus.STORYLINE_READY
    assert manifest.input_tokens == 20  # the GatherPlan call and the Storyline call, 10 each
    assert manifest.presentation.source_kind == "analyst_run" and manifest.presentation.source_id == "run_1"


async def test_a_german_question_gives_a_german_deck_title_and_goal_when_the_router_rewrote_it(tmp_path, fake_llm):
    german = "Baue mir ein Universum für Netzspeicher und bewerte es"
    english = "Build a universe of companies for grid-scale battery storage and rate them"
    brief = AnalystBrief(question=english, original=german, language="de",
                         theme=BriefTheme(catalog_id="t1", name="Grid-scale battery storage", status="ratified"))
    store = ReportingStore(tmp_path / "reports", tmp_path / "tpl")
    llm = fake_llm({"GatherPlan": [GatherPlan(reads=[])], "Storyline": [Storyline(**STORYLINE)]})
    report_id = await build_analyst_deck(_package(brief=brief), llm=llm, store=store)
    request = store.load_request(report_id)
    assert (request.title, request.goal) == (brief_title(german), german)
    assert english not in f"{request.title} {request.goal} {request.qualitative_notes}"
    assert f"Frage: {german}" in request.qualitative_notes
    assert english not in " ".join(llm.prompts)


async def test_ac16_last_slide_is_quellen(tmp_path, fake_llm):
    body = PresentationIn(prompt="Netzspeicher", source=PresentationSource(kind="analyst_run", id="run_1"))
    request, _ = await gather(body, Source("analyst_run", "run_1", package=_package()),
                              fake_llm({"GatherPlan": [GatherPlan(reads=[])]}), Principal(user_id="a", name="a", role="analyst"))
    storyline = Storyline(title="Deck", slides=[StorylineSlide(headline="Eon leads the field", purpose="p", visual="points")],
                          closing=[NextAction(text="Approve"), NextAction(text="Brief the board")])
    points = SlideContent(headline="x", visual=Points(points=["Alpha rose", "Beta fell", "Gamma held"]))
    llm = fake_llm({"SlideContent": [points], "QAResult": [QAResult(edits=[])]})
    deck, _ = await build_house_deck("r1", request, storyline, llm, ReportingStore(tmp_path / "reports", tmp_path / "tpl"))
    last = deck.slides[-1]
    assert last.headline == "Quellen" and last.visual.type == "comparison_table"
    ds = next(d for d in request.datasets if d.dataset_id == last.visual.table.dataset_id)
    assert [r["Dokument"] for r in ds.rows] == ["eon_2025", "rwe_2025"] and ds.rows[1]["Seiten"] == "12, 49"
    assert deck.slides[-2].headline == "Next steps"


def test_more_than_eight_documents_continue_on_numbered_quellen_slides():
    rows = [{"Dokument": f"d{i}", "Seiten": "1"} for i in range(11)]
    request = ReportRequest(title="T", qualitative_notes="n", datasets=[_dataset(f"{SOURCES_PREFIX}_run_1", rows)],
                            layout=LayoutInstructions(output_format=OutputFormat.HOUSE_DECK))
    slides = _sources_slides(request)
    assert [(s.headline, s.kicker, s.visual.table.row_offset, s.visual.table.max_rows) for s in slides] == [
        ("Quellen", "1/2", 0, 8), ("Quellen", "2/2", 8, 3)]
    assert _sources_slides(request.model_copy(update={"datasets": []})) == []


def test_api_deck_from_a_stored_run(env):  # noqa: F811
    JsonDocumentRepo(env.dsn, "analyst_runs").put("run_1", _package().model_dump(mode="json"))
    rid = env.create(source={"kind": "analyst_run", "id": "run_1"}, datasets=[])
    m = env.wait(rid)
    assert m["status"] == "storyline_ready" and m["presentation"] == {"created_by": "alice", "source_kind": "analyst_run", "source_id": "run_1"}
    src = env.sources(rid)
    assert [d["dataset_id"] for d in src["datasets"]] == ["universe", "analyst_sources_run_1"]
    assert SUPPORTED in src["notes"] and UNSUPPORTED not in src["notes"]
    assert [r["source_kind"] for r in env.client.get("/api/agent/presentations").json()] == ["analyst_run"]


def test_api_refuses_an_unknown_run(env):  # noqa: F811
    assert env.post(source={"kind": "analyst_run", "id": "nope"}).status_code == 404
