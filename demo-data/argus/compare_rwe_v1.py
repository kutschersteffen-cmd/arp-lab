"""RWE's prepared Argus run (template transition_plan_indicators) against the ARPv1 reference answers.

    python demo-data/argus/compare_rwe_v1.py --run <run_id> [--out demo-data/argus/RWE_v1_comparison.md]

Reads the run's RWE result from --dsn (plain postgresql:// URL); the reference is RWE-transition-plan-answers-2025-v1.csv here
(ARPv1 docs/RWE-transition-plan-answers-2025.csv, 64 indicators). v1 `A_headline_1` is v2 field `tp_a_headline_1`
(spaces become underscores); "not found" and no value both show as —.
"""
from __future__ import annotations

import argparse
import csv
import json
import subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parent


def _norm(v) -> str:
    if v is None or str(v).strip().lower() in ("", "not found"):
        return "—"
    if isinstance(v, bool):
        return "YES" if v else "NO"
    s = str(v).strip()
    if s.upper() in ("TRUE", "YES"):
        return "YES"
    if s.upper() in ("FALSE", "NO"):
        return "NO"
    try:
        f = float(s.rstrip("%"))
        return f"{f:g}"
    except ValueError:
        return s


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--run", required=True)
    p.add_argument("--dsn", default="postgresql://arp:arp@localhost:5432/arp_demo")
    p.add_argument("--out", type=Path, default=HERE / "RWE_v1_comparison.md")
    a = p.parse_args()
    raw = subprocess.run(["psql", a.dsn, "-Atc",
                          f"select result from run_results where run_id = '{a.run}' and result_key = 'RWE'"],
                         capture_output=True, text=True, check=True).stdout
    fields = {f["field_id"]: f for f in json.loads(raw)["fields"]}
    rows, same = [], 0
    with (HERE / "RWE-transition-plan-answers-2025-v1.csv").open(newline="", encoding="utf-8") as fh:
        ref = list(csv.DictReader(fh))
    for r in ref:
        f = fields.get("tp_" + r["indicator"].lower().replace(" ", "_"), {})
        v1, v2 = _norm(r["answer"]), _norm(f.get("value"))
        ok = v1 == v2
        same += ok
        page = (f.get("citations") or [{}])[0].get("page", "")
        rows.append(f"| {r['#']} | {r['indicator']} | {r['walk/talk']} | {v1} | p. {r['page'] or '—'} | {v2} | "
                    f"p. {page or '—'} | {'same' if ok else '**differs**'} |")
    head = [
        "# RWE: prepared ARPv2 run against the ARPv1 reference",
        "",
        f"Run `{a.run}`, template `transition_plan_indicators`, RWE annual report 2025. Reference: ARPv1",
        "`docs/RWE-transition-plan-answers-2025.csv` (copied here as `RWE-transition-plan-answers-2025-v1.csv`).",
        "The v2 values were extracted with Claude in a cloud prep session (no Gemini key there); a bank run with Gemini",
        "can differ.",
        "",
        f"**Same answer on {same} of {len(ref)} indicators.** A difference is not automatically a v2 error: both are",
        "model readings of the same report, and the reviewer decides.",
        "",
        "| # | Indicator | Walk/talk | v1 | v1 page | v2 | v2 page | |",
        "|---|---|---|---|---|---|---|---|",
    ]
    a.out.write_text("\n".join(head + rows) + "\n", encoding="utf-8")
    print(f"{same}/{len(ref)} same -> {a.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
