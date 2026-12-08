import pytest

from arp.checks.model_diversity import check_model_diversity
from arp.checks.runner import CheckContext, check_record
from arp.schemas.common import CompanyRef, ProvenanceInfo
from arp.schemas.datapoints import DataPointSchema, ExtractedField, FieldDefinition
from arp.schemas.review import ReasonCode

SPEC = FieldDefinition(field_id="f", name="f", description="d", data_type="string", extraction_instructions="i")


def _field(extractor, verifier) -> ExtractedField:
    return ExtractedField(
        field_id="f", field_name="f", value="x", confidence=0.9, value_state="found",
        provenance=ProvenanceInfo(extractor_model=extractor, verifier_model=verifier),
    )


def _ctx(field):
    return CheckContext(
        company=CompanyRef(company_id="c1", name="A"), issuer_key="k", schema=DataPointSchema(name="s", fields=[SPEC]),
        documents_by_id={}, record_fields=[field],
    )


def test_same_model_fails_with_a_warning():
    (r,) = check_model_diversity(SPEC, _field("gemini-3.8-flash", "gemini-3.8-flash"), None)
    assert (r.check_id, r.layer, r.outcome, r.severity) == ("model_diversity", 5, "fail", "warn")
    assert r.detail == "extractor and verifier ran on gemini-3.8-flash"


def test_different_models_pass():
    (r,) = check_model_diversity(SPEC, _field("gemini-3.8-flash", "claude-sonnet-5-5"), None)
    assert r.outcome == "pass"


@pytest.mark.parametrize("extractor, verifier", [("stand-in", "stand-in"), ("gemini-3.8-flash", None), (None, None)])
def test_no_check_without_two_real_models(extractor, verifier):
    assert check_model_diversity(SPEC, _field(extractor, verifier), None) == []


async def test_a_failing_check_sends_the_field_to_review():
    f = _field("m", "m")
    (out,) = await check_record(DataPointSchema(name="s", fields=[SPEC]), [f], _ctx(f))
    assert ReasonCode.CHECK_FAILED in out.review_reasons
    assert "model_diversity" in out.verifier_notes
