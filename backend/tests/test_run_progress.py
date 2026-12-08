"""The run monitor's per-company stages and percentage, and the secret masking behind the stored prompts (no database)."""

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

from arp.core.secrets_mask import mask_secrets, mask_value
from arp.job_runtime.run_progress import run_company_progress
from arp.job_runtime.run_trace import _Run, field_stage_events
from arp.platform.trace import get_trace_recorder

T0 = datetime(2026, 12, 6, 12, 0, tzinfo=UTC)


def event(stage, status, field_id=None, error=None):
    return SimpleNamespace(stage=stage, status=status, field_id=field_id, started_at=T0, ended_at=T0, error=error)


def test_a_company_without_events_has_every_stage_not_reached():
    progress = run_company_progress("c1", "Acme", [], total_fields=3)
    assert {s.status for s in progress.stages.values()} == {"not_reached"} and progress.percent is None


def test_percent_is_the_checked_fields_of_the_schema():
    events = [event("read", "running"), event("read", "done"),
              event("find", "done", "f1"), event("extract", "done", "f1"), event("check", "done", "f1"),
              event("find", "done", "f2")]
    progress = run_company_progress("c1", "Acme", events, total_fields=4)
    assert progress.percent == 25.0
    assert (progress.stages["read"].status, progress.stages["find"].status, progress.stages["check"].status) == (
        "done", "running", "running")
    assert (progress.stages["find"].done_fields, progress.stages["find"].total_fields) == (2, 4)


def test_percent_is_empty_while_the_field_count_is_unknown():
    assert run_company_progress("c1", "Acme", [event("read", "running")], total_fields=None).percent is None


def test_a_combined_company_is_complete_even_when_some_fields_never_reached_the_model():
    events = [event("read", "done"), event("find", "done", "f1"), event("combine", "done")]
    progress = run_company_progress("c1", "Acme", events, total_fields=3)
    assert progress.percent == 100.0 and progress.stages["extract"].status == "done"


def test_a_failed_field_fails_its_stage():
    events = [event("read", "done"), event("find", "done", "f1"), event("extract", "failed", "f1", "boom")]
    stage = run_company_progress("c1", "Acme", events, total_fields=2).stages["extract"]
    assert (stage.status, stage.error) == ("failed", "boom")


def test_field_events_of_a_failure_stop_at_the_stage_that_failed():
    run = _Run(get_trace_recorder(), "r1", 1)
    events = field_stage_events(run, "c1", "f1", {"gather_evidence": 1.0, "extract": 2.0}, T0, RuntimeError("no answer"))
    assert [(e.stage, e.status) for e in events] == [("find", "done"), ("extract", "done"), ("check", "failed")]
    assert events[2].error == "no answer" and events[1].started_at == T0 + timedelta(seconds=1)


def test_a_field_that_needs_no_model_call_skips_extract_and_check():
    run = _Run(get_trace_recorder(), "r1", 1)
    events = field_stage_events(run, "c1", "f1", {"gather_evidence": 1.0, "finalize_no_evidence": 0.1}, T0, None)
    assert [e.status for e in events] == ["done", "skipped", "skipped"]


def test_secrets_are_masked():
    text = "key sk-ant-api03-" + "a" * 30 + " and AIza" + "b" * 35 + " and Authorization: Bearer abc.def-123 and mine-123"
    masked = mask_secrets(text, ["mine-123"])
    assert masked == "key *** and *** and Authorization: *** and ***"
    assert mask_value({"a": ["Bearer xyz", 3]}) == {"a": ["***", 3]}
