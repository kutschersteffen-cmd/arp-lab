"""Argus settings profiles: named sets of extraction settings (spec `argus-target-state`, slice 8).

Profiles are global, keyed by name, and stored as JSON documents (`app_documents`). The store is empty until the
first write; `Standard` (the `MODES["normal"]` values, so it changes nothing a run does today) is then the one profile
and the default. A profile holds only settings that change a run; `run_params` turns one into what a run records."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints, model_validator

from arp.db.json_document_repo import JsonDocumentRepo
from arp.extraction.steps import MODES, StepSettings

NAMESPACE = "argus_profiles"
DEFAULT_NAME = "Standard"
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60, pattern=r"^[^/\\]+$")]


class ProfileSettings(BaseModel):
    mode: Literal["cheap", "normal", "max"]
    passages_per_field: int = Field(ge=1, le=50)
    batch_size: int = Field(ge=0, le=20)
    send_below_score: float = Field(ge=0, le=1)
    model: str | None
    ocr: Literal["auto", "always", "off"]
    cost_limit_usd: float = Field(gt=0)
    run_review: bool

    @model_validator(mode="after")
    def _model_differs_from_the_verifier(self) -> ProfileSettings:
        check_extractor(self)
        return self


class ProfileOverrides(BaseModel):
    """What step 3 changed for one run on top of its profile: any of the profile's settings."""

    mode: Literal["cheap", "normal", "max"] | None = None
    passages_per_field: int | None = Field(default=None, ge=1, le=50)
    batch_size: int | None = Field(default=None, ge=0, le=20)
    send_below_score: float | None = Field(default=None, ge=0, le=1)
    model: str | None = None
    ocr: Literal["auto", "always", "off"] | None = None
    cost_limit_usd: float | None = Field(default=None, gt=0)
    run_review: bool | None = None


class RunParams(BaseModel):
    """What a run's manifest records about its profile (`run_params`); only a flow's start sets it."""

    settings: dict
    settings_profile: str
    cost_limit_usd: float = Field(gt=0)
    run_review: bool


class Profile(BaseModel):
    name: str
    default: bool = False
    settings: ProfileSettings


class ProfileCreate(BaseModel):
    name: Name
    settings: ProfileSettings


class ProfileUpdate(BaseModel):
    settings: ProfileSettings


class ProfileList(BaseModel):
    profiles: list[Profile]


def check_extractor(s: ProfileSettings) -> None:
    """The extractor and the verifier must be different models, so they do not share blind spots (see MODES)."""
    verifier = MODES[s.mode].llm_verifier_model
    if s.model and s.model == verifier:
        raise ValueError(f"The extractor model must differ from the verifier model of {s.mode} quality ({verifier}).")


def standard_settings() -> ProfileSettings:
    n = MODES["normal"]
    return ProfileSettings(
        mode="normal", passages_per_field=n.evidence_max_chunks, batch_size=n.extraction_group_size,
        send_below_score=n.confidence_review_threshold, model=None, ocr="auto", cost_limit_usd=25, run_review=True)


def standard() -> Profile:
    return Profile(name=DEFAULT_NAME, default=True, settings=standard_settings())


class ProfileExists(Exception):
    pass


class ProfileMissing(Exception):
    pass


class DefaultProfile(Exception):
    """The default profile cannot be deleted."""


class ProfileStore:
    def __init__(self, dsn: str) -> None:
        self._repo = JsonDocumentRepo(dsn, NAMESPACE)

    def list(self) -> list[Profile]:
        items = self._repo.list_items()
        if not items:
            return [standard()]
        return [Profile(name=name, **doc) for name, doc in items]

    def get(self, name: str) -> Profile | None:
        return next((p for p in self.list() if p.name == name), None)

    def default(self) -> Profile:
        profiles = self.list()
        return next((p for p in profiles if p.default), profiles[0])

    def _seed(self) -> None:
        """The first write keeps `Standard` as a real profile next to the new one."""
        if not self._repo.list_keys():
            self._repo.put_if_absent(DEFAULT_NAME, standard().model_dump(exclude={"name"}))

    def create(self, name: str, settings: ProfileSettings) -> Profile:
        self._seed()
        if not self._repo.put_if_absent(name, {"default": False, "settings": settings.model_dump()}):
            raise ProfileExists(name)
        return Profile(name=name, settings=settings)

    def update(self, name: str, settings: ProfileSettings) -> Profile:
        self._seed()

        def change(cur: dict | None) -> dict:
            if cur is None:
                raise ProfileMissing(name)
            return {**cur, "settings": settings.model_dump()}

        return Profile(name=name, **self._repo.update(name, change))

    def make_default(self, name: str) -> None:
        self._seed()
        if not self._repo.exists(name):
            raise ProfileMissing(name)
        for key, doc in self._repo.list_items():
            if doc.get("default") != (key == name):
                self._repo.put(key, {**doc, "default": key == name})

    def delete(self, name: str) -> None:
        self._seed()
        current = self._repo.get(name)
        if current is None:
            raise ProfileMissing(name)
        if current.get("default"):
            raise DefaultProfile(name)
        self._repo.delete(name)


def effective(profile: ProfileSettings, overrides: ProfileOverrides) -> ProfileSettings:
    """The profile with this run's overrides on top (an override left empty changes nothing)."""
    return profile.model_copy(update=overrides.model_dump(exclude_none=True))


def changed(profile: ProfileSettings, overrides: ProfileOverrides) -> bool:
    return effective(profile, overrides) != profile


def resolve(store: ProfileStore, name: str, overrides: ProfileOverrides) -> tuple[ProfileSettings, str]:
    """The settings a run uses and the label it records: `Quick`, or `Quick (changed)` when step 3 changed something."""
    profile = store.get(name)
    if profile is None:
        raise ProfileMissing(name)
    used = effective(profile.settings, overrides)
    check_extractor(used)  # an override (a quality, a model) can make a valid profile invalid
    return used, f"{name} (changed)" if changed(profile.settings, overrides) else name


def step_overrides(s: ProfileSettings) -> StepSettings:
    """The step settings the profile sets on top of the mode preset (`model` null and `ocr` auto set nothing)."""
    body: dict = {"evidence_max_chunks": s.passages_per_field, "extraction_group_size": s.batch_size,
                  "confidence_review_threshold": s.send_below_score}
    if s.model:
        body["llm_model"] = s.model
    if s.ocr != "auto":
        body["vision_fallback_enabled"] = s.ocr == "always"
    return StepSettings(**body)


def run_params(s: ProfileSettings, label: str) -> dict:
    """What the run's manifest records: the settings applied, the profile's name, and the two rules the run checks."""
    return {"settings": {"mode": s.mode, **step_overrides(s).model_dump(exclude_none=True)},
            "settings_profile": label, "cost_limit_usd": s.cost_limit_usd, "run_review": s.run_review}
