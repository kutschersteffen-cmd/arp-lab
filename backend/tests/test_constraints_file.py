"""backend/constraints.txt (the corporate install) must stay inside the ranges pyproject.toml declares."""

import tomllib
from pathlib import Path

from packaging.requirements import Requirement
from packaging.utils import canonicalize_name

BACKEND = Path(__file__).resolve().parents[1]


def _pins() -> dict[str, str]:
    pins: dict[str, str] = {}
    for line in (BACKEND / "constraints.txt").read_text().splitlines():
        line = line.split("#", 1)[0].strip()
        if line:
            req = Requirement(line)
            pins[canonicalize_name(req.name)] = next(iter(req.specifier)).version
    return pins


def _declared() -> list[Requirement]:
    project = tomllib.loads((BACKEND / "pyproject.toml").read_text())["project"]
    lines = list(project["dependencies"])
    for extra in project["optional-dependencies"].values():
        lines.extend(extra)
    return [r for r in map(Requirement, lines) if canonicalize_name(r.name) != "arp"]


def test_every_pin_is_an_exact_version():
    for line in (BACKEND / "constraints.txt").read_text().splitlines():
        line = line.split("#", 1)[0].strip()
        if line:
            specs = list(Requirement(line).specifier)
            assert len(specs) == 1 and specs[0].operator == "==", line


def test_pins_satisfy_every_range_in_pyproject():
    pins = _pins()
    bad = [
        f"{r.name}: pinned {pins[canonicalize_name(r.name)]}, pyproject wants {r.specifier}"
        for r in _declared()
        if canonicalize_name(r.name) in pins and not r.specifier.contains(pins[canonicalize_name(r.name)], prereleases=True)
    ]
    assert not bad, bad


def test_the_core_dependencies_are_pinned():
    pins = _pins()
    core = [canonicalize_name(Requirement(d).name) for d in tomllib.loads((BACKEND / "pyproject.toml").read_text())["project"]["dependencies"]]
    assert [n for n in core if n not in pins] == []
