"""The closed set of step kinds a plan may use, with their typed inputs: the catalog's plan lane.

Adapters that start the real run types come with the executor (plan task 7); the checker, the dry run
and the planner prompt only need the input models.
"""
from __future__ import annotations

from pydantic import BaseModel

from arp.platform.agent.catalog import catalog


def steps() -> dict[str, type[BaseModel]]:
    return {c.id: c.input_model for c in catalog() if c.lane == "plan"}

