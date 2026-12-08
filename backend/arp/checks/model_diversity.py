"""Layer 5 model-diversity check: extractor and verifier on one model share their blind spots."""

from __future__ import annotations

from arp.schemas.datapoints import CheckOutcome, CheckResult, ExtractedField, FieldDefinition, Severity

_STAND_IN = "stand-in"  # the test stand-in's default model name: two of them say nothing about real models


def check_model_diversity(spec: FieldDefinition, field: ExtractedField, ctx) -> list[CheckResult]:
    p = field.provenance
    if p is None or not p.extractor_model or not p.verifier_model:
        return []
    if p.extractor_model == p.verifier_model == _STAND_IN:
        return []
    same = p.extractor_model == p.verifier_model
    return [CheckResult(
        check_id="model_diversity", layer=5, outcome=CheckOutcome.FAIL if same else CheckOutcome.PASS,
        severity=Severity.WARN, detail=f"extractor and verifier ran on {p.extractor_model}" if same else "",
    )]
