"""Skills (spec agent-skills): the loader's checks, `GET /api/agent/skills` and what a skill changes in a turn."""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from arp.agent.skills import load_skills, skills
from arp.platform.agent import catalog as cat

GOOD = "---\nname: abc\ndescription: d\nroutes: read\ncapabilities: query_facts\n---\nDo it.\n"


def write(tmp_path: Path, text: str, folder: str = "abc") -> Path:
    (tmp_path / folder).mkdir()
    (tmp_path / folder / "SKILL.md").write_text(text)
    return tmp_path


def problem(tmp_path: Path, text: str, folder: str = "abc") -> str:
    with pytest.raises(ValueError, match=r"^skill ") as err:
        load_skills(write(tmp_path, text, folder))
    return str(err.value).split(": ", 1)[1]


def test_a_good_file_loads(tmp_path):
    [skill] = load_skills(write(tmp_path, GOOD))
    assert (skill.id, skill.routes, skill.capabilities, skill.instructions) == ("abc", ["read"], ["query_facts"], "Do it.")


@pytest.mark.parametrize("text, expected", [
    ("name: abc\n", "no front matter"),
    ("---\nname: abc\n", "no front matter"),
    (GOOD.replace("description: d", "description"), "bad line 3"),
    (GOOD.replace("routes: read\n", ""), "missing field routes"),
    (GOOD.replace("description: d", "description: "), "missing field description"),
    (GOOD.replace("name: abc", "name: xyz"), "name xyz does not match folder abc"),  # AC-16
    (GOOD.replace("routes: read", "routes: read, code"), "unknown route code"),  # AC-17
    (GOOD.replace("query_facts", "no_such_cap"), "unknown capability no_such_cap"),  # AC-15
    (GOOD.replace("Do it.\n", "  \n"), "body is empty"),
    (GOOD.replace("Do it.", "x" * 4001), "body is 4001 chars, max 4000"),  # AC-19
    (GOOD.replace("description: d", "description: " + "x" * 201), "description is 201 chars, max 200"),  # AC-19a
])
def test_each_problem_has_its_message(tmp_path, text, expected):
    assert problem(tmp_path, text) == expected


def test_a_bad_folder_name_is_named(tmp_path):
    assert problem(tmp_path, GOOD.replace("abc", "Abc"), "Abc") == "bad id Abc"


def test_the_message_names_the_file(tmp_path):
    with pytest.raises(ValueError) as err:
        load_skills(write(tmp_path, "x"))
    assert str(err.value).startswith(f"skill {tmp_path / 'abc' / 'SKILL.md'}: ")


def test_only_read_and_plan_steps_are_allowed(tmp_path, monkeypatch):  # AC-18
    facts = next(c for c in cat.catalog() if c.id == "query_facts")
    monkeypatch.setitem(cat._CATALOG, "p_x", replace(facts, id="p_x", effect="propose", lane="plan", handler=None))
    load_skills(write(tmp_path, GOOD.replace("query_facts", "universe_build")))
    other = tmp_path / "other"
    other.mkdir()
    assert problem(other, GOOD.replace("query_facts", "p_x")) == "capability p_x is not a read or plan step"


def test_the_shipped_skills_load():  # AC-20
    shipped = skills()
    assert [s.id for s in shipped] == ["disclosure-pipeline", "engagement-dossier", "theme-deep-dive"]
    assert all(1 <= len(s.instructions) <= 4000 for s in shipped)
