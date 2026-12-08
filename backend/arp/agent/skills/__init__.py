"""Skills: reviewed text files that give a turn instructions and narrow what it may use (spec agent-skills).

One folder per skill, `<id>/SKILL.md`: a front matter block of `key: value` lines between two `---` lines, then the
instructions. `wire()` loads them once; a bad file stops the app from starting.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from arp.platform.agent.catalog import catalog

SKILLS_DIR = Path(__file__).parent
ROUTE_ORDER = ("read", "documents", "plan", "analyst")  # the routes a skill may list, in the order the prompt shows them
ID = re.compile(r"^[a-z][a-z0-9-]{1,39}$")
MAX_DESCRIPTION, MAX_BODY = 200, 4000
FIELDS = ("name", "description", "routes", "capabilities")


@dataclass(frozen=True)
class Skill:
    id: str
    description: str
    routes: list[str]
    capabilities: list[str]
    instructions: str

    def prompt_block(self) -> str:
        return f"\n\nSkill {self.id}:\n{self.instructions}"

    def refusal(self, route: str, capability: str | None) -> str | None:
        """Why this skill does not allow the routed turn, or None."""
        if route not in self.routes:
            return f"route {route} is not allowed by skill {self.id}"
        if route == "read" and capability not in self.capabilities:
            return f"{capability} is not allowed by skill {self.id}"
        return None


def _split(text: str) -> tuple[dict[str, str], str]:
    """The front matter's fields and the body; ValueError with the problem."""
    lines = text.splitlines()
    if not lines or lines[0] != "---" or "---" not in lines[1:]:
        raise ValueError("no front matter")
    end = lines.index("---", 1)
    fields: dict[str, str] = {}
    for number, line in enumerate(lines[1:end], start=2):
        if ": " not in line:
            raise ValueError(f"bad line {number}")
        key, value = line.split(": ", 1)
        fields[key] = value.strip()
    return fields, "\n".join(lines[end + 1:]).strip()


def _csv(value: str) -> list[str]:
    return [item.strip() for item in value.split(",")]


def _is_read_or_plan_step(cap) -> bool:
    return (cap.effect == "read" and cap.lane in ("sandbox", "router")) or (cap.effect == "run" and cap.lane == "plan")


def _check_capabilities(ids: list[str]) -> None:
    known = {c.id: c for c in catalog()}
    for cap_id in ids:
        if cap_id not in known:
            raise ValueError(f"unknown capability {cap_id}")
        if not _is_read_or_plan_step(known[cap_id]):
            raise ValueError(f"capability {cap_id} is not a read or plan step")


def _load(path: Path) -> Skill:
    fields, body = _split(path.read_text(encoding="utf-8"))
    for field in FIELDS:
        if not fields.get(field):
            raise ValueError(f"missing field {field}")
    if len(fields["description"]) > MAX_DESCRIPTION:
        raise ValueError(f"description is {len(fields['description'])} chars, max {MAX_DESCRIPTION}")
    folder = path.parent.name
    if not ID.match(folder):
        raise ValueError(f"bad id {folder}")
    if fields["name"] != folder:
        raise ValueError(f"name {fields['name']} does not match folder {folder}")
    routes, capabilities = _csv(fields["routes"]), _csv(fields["capabilities"])
    for route in routes:
        if route not in ROUTE_ORDER:
            raise ValueError(f"unknown route {route}")
    _check_capabilities(capabilities)
    if not body:
        raise ValueError("body is empty")
    if len(body) > MAX_BODY:
        raise ValueError(f"body is {len(body)} chars, max {MAX_BODY}")
    return Skill(folder, fields["description"], routes, capabilities, body)


def load_skills(folder: Path = SKILLS_DIR) -> list[Skill]:
    """Every `<id>/SKILL.md` under `folder`, sorted by id. The first problem raises
    `ValueError("skill <file path>: <problem>")`."""
    skills = []
    for path in sorted(folder.glob("*/SKILL.md")):
        try:
            skills.append(_load(path))
        except ValueError as exc:
            raise ValueError(f"skill {path}: {exc}") from exc
    return skills


_SKILLS: list[Skill] = []


def set_skills(skills: list[Skill]) -> None:
    _SKILLS[:] = skills


def skills() -> list[Skill]:
    """The loaded skills; empty until `wire()` has run."""
    return list(_SKILLS)
