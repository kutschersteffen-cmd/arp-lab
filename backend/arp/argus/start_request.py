"""The body that starts an extraction run (`POST /api/extraction/start`), also what a scheduled run saves."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from arp.argus.profiles import RunParams
from arp.extraction.run_outputs import RunOutput
from arp.extraction.steps import ExtractionProfile, StepSettings
from arp.schemas.common import CompanyRef
from arp.schemas.datapoints import DataPointSchema, SchemaRef


class StartRequest(BaseModel):
    """One way to start any extraction pipeline. `profile` picks the
    pipeline; the fields after it are what that pipeline needs."""

    profile: ExtractionProfile
    datapoint_schema: DataPointSchema | None = Field(default=None, description="custom: the schema to extract.")
    schema_ref: SchemaRef | None = Field(default=None, description="custom: use a saved schema version by reference.")
    as_of: str | None = Field(default=None, description="tnfd: the reporting period the run covers, e.g. FY2025.")
    companies: list[CompanyRef] | None = None
    universe_path: str | None = None
    mode: Literal["cheap", "normal", "max"] | None = Field(
        default=None, description="Run mode preset (arp/extraction/steps.py MODES); `step_settings` override it per setting.",
    )
    step_settings: StepSettings | None = Field(default=None, description="Per-run step settings from the node editor.")
    trial: bool = Field(default=False, description="custom: allow draft fields; the run is marked as a trial.")
    batch: bool = Field(default=False, description="Run through the Message Batches API: 50% cheaper, slower.")
    profile_params: RunParams | None = Field(default=None, description="Argus: the settings profile the run was started with.")
    outputs: list[RunOutput] = Field(
        default=["database"], description="What the run writes: facts to the database, an Excel file, a CSV file.",
    )
