"""`ReportManifest.presentation` and the `create_and_plan` keyword arguments (spec presentation-agent, slice 1)."""
from __future__ import annotations

from arp.reporting.service import ReportingService
from arp.schemas.reporting import (
    Deck,
    LayoutInstructions,
    OutputFormat,
    PresentationOrigin,
    ReportManifest,
    ReportRequest,
    ReportStatus,
    Storyline,
    StorylineSlide,
)
from arp.storage.reporting_store import ReportingStore

_REQ = ReportRequest(title="T", qualitative_notes="notes", layout=LayoutInstructions(output_format=OutputFormat.HOUSE_DECK))
_ORIGIN = PresentationOrigin(created_by="alice", source_kind="brief")


def _storyline() -> Storyline:
    return Storyline(title="Deck", slides=[StorylineSlide(headline="Point holds.", purpose="p")])


async def test_keyword_arguments_seed_the_manifest(tmp_path, fake_llm):
    store = ReportingStore(tmp_path / "reports", tmp_path / "tpl")
    pending = ReportManifest(report_id="rpt_given", title="T", output_format=OutputFormat.HOUSE_DECK, presentation=_ORIGIN)
    store.save_manifest(pending)
    m = await ReportingService(store).create_and_plan(_REQ, fake_llm({"Storyline": [_storyline()]}),
                                                      report_id="rpt_given", presentation=_ORIGIN)
    saved = store.load_manifest("rpt_given")
    assert m.report_id == "rpt_given" and saved.status == ReportStatus.STORYLINE_READY
    assert saved.presentation == _ORIGIN and saved.created_at == pending.created_at


async def test_without_keyword_arguments_nothing_changes(tmp_path, fake_llm):
    store = ReportingStore(tmp_path / "reports", tmp_path / "tpl")
    m = await ReportingService(store).create_and_plan(_REQ, fake_llm({"Storyline": [_storyline()]}))
    assert m.report_id.startswith("rpt_") and store.load_manifest(m.report_id).presentation is None


async def test_rerun_does_not_copy_presentation(tmp_path, fake_llm):  # AC-30
    store = ReportingStore(tmp_path / "reports", tmp_path / "tpl")
    old = ReportManifest(title="T", output_format=OutputFormat.HOUSE_DECK, status=ReportStatus.COMPLETED, presentation=_ORIGIN)
    store.save_manifest(old)
    store.save_request(old.report_id, _REQ)
    stale = Storyline(title="Deck", slides=[StorylineSlide(headline="Emissions fell 99.", purpose="p")], approved=True)
    store.save_storyline(old.report_id, stale)  # 99 is in no data, so the re-run stops for review instead of building
    store.save_deck(old.report_id, Deck(title="Deck", slides=[]))
    new = await ReportingService(store).rerun(old.report_id, fake_llm({}))
    saved = store.load_manifest(new.report_id)
    assert saved.presentation is None and saved.rerun_of == old.report_id
    assert store.load_manifest(old.report_id).presentation == _ORIGIN
