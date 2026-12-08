"""The six model roles of an extraction run: which setting names each role's model, and what a run started now would use."""

from __future__ import annotations

from pydantic import BaseModel

from arp.config import Settings
from arp.schemas.common import ROLE_SETTING


class ModelRole(BaseModel):
    role: str
    stage: str
    setting: str
    default: str
    inputs: str
    independent_of: list[str]
    note: str


# role -> (stage, inputs, independent_of, note); adjudicator and vision use the verifier's model until a run names theirs
_ROLES = {
    "extractor": ("extract", "The field's ranked passages.", [], "Drafts each answer with quotes."),
    "verifier": ("check", "The same passages and the draft; a blind re-extraction for a high-risk field.", ["extractor"],
                 "Keep it a different model from the extractor so the two do not share blind spots."),
    "adjudicator": ("check", "The passages, the draft and the verifier's verdict.", [], "Only runs on a typed disagreement."),
    "vision": ("check", "The page image of a value whose quote was not found in the text.", [], "Only runs when the page image check is on."),
    "gate": ("find", "A field and its retrieved passages.", [], "Only runs when the evidence gate is on."),
    "summary": ("read", "A section of a document's text.", [], "Summaries for the document tree."),
}


def effective_models(settings: Settings) -> dict[str, str]:
    """The model each role uses under `settings`."""
    return {role: getattr(settings, setting) or settings.llm_verifier_model for role, setting in ROLE_SETTING.items()}


def model_roles(settings: Settings) -> list[ModelRole]:
    models = effective_models(settings)
    return [ModelRole(role=role, stage=stage, setting=ROLE_SETTING[role], default=models[role], inputs=inputs,
                      independent_of=independent_of, note=note)
            for role, (stage, inputs, independent_of, note) in _ROLES.items()]
