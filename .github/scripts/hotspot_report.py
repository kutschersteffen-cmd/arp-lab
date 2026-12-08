#!/usr/bin/env python3
"""Find the five hardest-to-read functions in backend/arp and keep one GitHub issue per hotspot.

Report only: this never gates a build and always exits 0 unless the scan itself is broken.
Score = complexity x lines, so a long branchy function ranks above a short branchy one.
Complexity is counted roughly like ruff's `C901` (one plus every `if`, loop, `except`, `match` case and
comprehension) but includes nested functions, so it can exceed the cap of 15 in `backend/pyproject.toml`.

    python3 .github/scripts/hotspot_report.py            # markdown report on stdout
    python3 .github/scripts/hotspot_report.py --sync     # also open, update and close the issues (needs gh)
    python3 .github/scripts/hotspot_report.py --selftest

Only stdlib. Frontend files are listed by size in the report; they get no issues.
"""

from __future__ import annotations

import ast
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TOP = 5
LABEL = "code-hotspot"
TITLE = "Hotspot: "
NESTING = (ast.If, ast.For, ast.AsyncFor, ast.While, ast.Try, ast.With, ast.AsyncWith)
BRANCHES = (ast.If, ast.For, ast.AsyncFor, ast.While, ast.ExceptHandler, ast.match_case, ast.comprehension)


def complexity(fn: ast.AST) -> int:
    total = 1
    for n in ast.walk(fn):
        if isinstance(n, BRANCHES):
            total += 1
    return total


def depth(node: ast.AST, level: int = 0) -> int:
    # an `elif` is an If inside its parent's `orelse`; it is not one level deeper
    elif_ = node.orelse[0] if isinstance(node, ast.If) and len(node.orelse) == 1 and isinstance(node.orelse[0], ast.If) else None
    return max((depth(c, level + (isinstance(c, NESTING) and c is not elif_)) for c in ast.iter_child_nodes(node)), default=level)


def functions(path: Path, source: str) -> list[dict]:
    rows = []
    for n in ast.walk(ast.parse(source)):
        if isinstance(n, ast.FunctionDef | ast.AsyncFunctionDef):
            lines, cx = n.end_lineno - n.lineno + 1, complexity(n)
            rows.append({"path": path.as_posix(), "name": n.name, "line": n.lineno, "lines": lines, "complexity": cx,
                         "depth": depth(n), "params": len(n.args.posonlyargs + n.args.args + n.args.kwonlyargs), "score": cx * lines})
    return rows


def scan() -> list[dict]:
    rows = []
    for p in sorted((ROOT / "backend" / "arp").rglob("*.py")):
        try:
            rows += functions(p.relative_to(ROOT), p.read_text(encoding="utf-8"))
        except (SyntaxError, UnicodeDecodeError):
            continue
    return sorted(rows, key=lambda r: -r["score"])


def biggest_frontend_files() -> list[tuple[int, str]]:
    files = [p for p in (ROOT / "frontend" / "src").rglob("*") if p.suffix in (".ts", ".tsx") and ".gen." not in p.name]
    sized = [(len(p.read_text(encoding="utf-8", errors="replace").splitlines()), p.relative_to(ROOT).as_posix()) for p in files]
    return sorted(sized, reverse=True)[:TOP]


def name_of(h: dict) -> str:
    return f"{h['path']}::{h['name']}"


def body_of(h: dict) -> str:
    return (
        f"`{name_of(h)}` (line {h['line']}) is one of the five hardest functions to read in `backend/arp`.\n\n"
        f"| Lines | Complexity | Nesting | Parameters | Score |\n|---|---|---|---|---|\n"
        f"| {h['lines']} | {h['complexity']} | {h['depth']} | {h['params']} | {h['score']} |\n\n"
        "Score is complexity times lines. Open `docs/CODE_STYLE.md`, find the rule it breaks (usually 1, 2, 5 or 6) "
        "and split it by job. Behaviour stays the same and the existing tests stay green.\n\n"
        "This issue comes from the monthly hotspot report (`.github/workflows/code-hotspots.yml`). It is refreshed "
        "while the function stays in the worst five and closed once it leaves them. Nothing fails because of it."
    )


def report(hot: list[dict], big: list[tuple[int, str]]) -> str:
    head = "| Function | Lines | Complexity | Nesting | Params | Score |"
    out = ["## Code hotspots (report only)", "", head, "|---|---|---|---|---|---|"]
    out += [f"| `{name_of(h)}:{h['line']}` | {h['lines']} | {h['complexity']} | {h['depth']} | {h['params']} | {h['score']} |" for h in hot]
    out += ["", "### Largest frontend files", "", "| Lines | File |", "|---|---|"] + [f"| {n} | `{f}` |" for n, f in big]
    return "\n".join(out) + "\n"


def gh(*args: str) -> str:
    return subprocess.run(["gh", *args], check=True, capture_output=True, text=True).stdout


def sync(hot: list[dict]) -> None:
    gh("label", "create", LABEL, "--force", "--color", "FBCA04", "--description", "Monthly hotspot report")
    # all states: a hotspot someone closed by hand stays closed instead of coming back as a new issue
    known = json.loads(gh("issue", "list", "--label", LABEL, "--state", "all", "--limit", "200", "--json", "number,title,state"))
    by_title = {i["title"]: i for i in known}
    wanted = {TITLE + name_of(h): h for h in hot}
    for title, h in wanted.items():
        if title in by_title:
            gh("issue", "edit", str(by_title[title]["number"]), "--body", body_of(h))
        else:
            gh("issue", "create", "--title", title, "--label", LABEL, "--body", body_of(h))
    for title, issue in by_title.items():
        if title not in wanted and issue["state"] == "OPEN":
            gh("issue", "close", str(issue["number"]), "--comment", "No longer in the five worst functions.")


def selftest() -> None:
    src = "def f(a, b):\n    if a and b:\n        for x in a:\n            if x:\n                return x\n    return None\n"
    (row,) = functions(Path("x.py"), src)
    assert (row["lines"], row["complexity"], row["depth"], row["params"]) == (6, 4, 3, 2), row
    assert row["score"] == 24
    chain = "def h(x):\n    if x == 1:\n        return 1\n    elif x == 2:\n        return 2\n    elif x == 3:\n        return 3\n    return 0\n"
    (flat,) = functions(Path("z.py"), chain)
    assert flat["depth"] == 1, flat
    assert not [r for r in functions(Path("y.py"), "def g():\n    return 1\n") if r["complexity"] != 1]
    print("selftest ok")


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        selftest()
        sys.exit(0)
    hot = scan()[:TOP]
    print(report(hot, biggest_frontend_files()))
    if "--sync" in sys.argv:
        sync(hot)
