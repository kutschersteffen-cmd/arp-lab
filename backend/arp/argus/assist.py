"""Ask ARP cards on Argus steps 1, 2 and 5: what needs a look, as facts and buttons the server computes.

The model only words a paragraph from these facts (arp/argus/assist_text.py); every count and every button comes
from here, so a card never offers what the server cannot do."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel

from arp.argus.documents import FlowFile
from arp.argus.rows import FlowRow

CONFIDENT = 0.8  # a value at or above this score, with one passage and no verifier disagreement, only needs a yes


class AssistAction(BaseModel):
    kind: Literal["edit_company", "find_documents"]
    label: str
    company_id: str


class AssistCard(BaseModel):
    issues: int
    actions: list[AssistAction]
    template: str
    facts: dict[str, Any]


def step_one(rows: list[FlowRow]) -> AssistCard:
    """Companies whose identity row has a problem, each with an Edit button."""
    bad = [r for r in rows if r.problem]
    template = " ".join(f"{r.name}: {r.problem}." for r in bad) or "Every company matches one issuer."
    return AssistCard(
        issues=len(bad),
        actions=[AssistAction(kind="edit_company", label=f"Edit {r.name}", company_id=r.company_id) for r in bad],
        template=template, facts={"step": 1, "problems": [{"company": r.name, "problem": r.problem} for r in bad]})


def step_two(rows: list[FlowRow], files: list[FlowFile]) -> AssistCard:
    """Companies with no file in this flow get a Find documents button; scanned pages are named in the text."""
    real = [f for f in files if f.duplicate_of is None]
    have = {f.company_id for f in real}
    missing = [r for r in rows if r.company_id not in have]
    scanned = [f for f in real if f.scanned_pages]
    parts = [f"{r.name} has no document yet." for r in missing]
    parts += [f"{f.company_name}'s {f.filename} has {f.scanned_pages} scanned pages, so they will be read with OCR." for f in scanned]
    return AssistCard(
        issues=len(missing),
        actions=[AssistAction(kind="find_documents", label=f"Find documents for {r.name}", company_id=r.company_id) for r in missing],
        template=" ".join(parts) or f"I found {len(real)} documents for {len(rows)} companies.",
        facts={"step": 2, "documents": len(real), "companies": len(rows), "without_documents": [r.name for r in missing],
               "scanned": [{"file": f.filename, "pages": f.scanned_pages} for f in scanned]})


def is_quick_yes(field: dict) -> bool:
    """A score of at least 0.8 on the results row, exactly one citation and no `verifier_disagrees`."""
    reasons = [str(r) for r in field.get("review_reasons") or []]
    return (field.get("confidence") or 0) >= CONFIDENT and len(field.get("citations") or []) == 1 and "verifier_disagrees" not in reasons


def step_five(open_fields: list[dict], keys: list[str] | None = None) -> AssistCard:
    """The Review bar: how many of the open values only need a yes. The text is the template, never the model's.
    `keys` are the item keys of `open_fields`; those of the quick ones travel in `facts["keys"]`."""
    quick = [is_quick_yes(f) for f in open_fields]
    n = sum(quick)
    template = (f"{n} of the {len(open_fields)} open values only need a yes: high score, one passage, "
                "second model agrees. Want to go through those first?")
    return AssistCard(issues=n, actions=[], template=template, facts={
        "step": 5, "quick": n, "open": len(open_fields), "keys": [k for k, q in zip(keys or [], quick, strict=False) if q]})


class ItemCard(BaseModel):
    definition: str | None
    suggestion: Literal["Approve", "Correct", "Reject"]
    template: str
    facts: dict[str, Any]


def item_card(bundle: dict) -> ItemCard:
    """The Detail card of one open value: the field's definition and which decision the evidence points to.
    Approve when it meets the Review bar's criteria; Correct when the second model read another value;
    Reject when neither holds."""
    value = bundle.get("value") or {}
    spec = bundle.get("field_definition") or {}
    alternatives = [a for a in (value.get("alternatives") or []) if a.get("value") is not None or a.get("raw_value_text")]
    if is_quick_yes(value):
        suggestion, template = "Approve", "High score, one passage and the second model agrees: this only needs a yes."
    elif alternatives:
        suggestion = "Correct"
        template = "The second model read another value. Check its passage, then correct this value or approve it."
    else:
        suggestion = "Reject"
        template = "The score is low and nothing else backs this value. Look for a better passage before approving."
    return ItemCard(
        definition=spec.get("description"), suggestion=suggestion, template=template,
        facts={"field": spec.get("name"), "definition": spec.get("description"), "suggestion": suggestion,
               "confidence": value.get("confidence"), "passages": len(value.get("citations") or []),
               "second_model_disagrees": "verifier_disagrees" in [str(r) for r in value.get("review_reasons") or []],
               "alternatives": len(alternatives)})
