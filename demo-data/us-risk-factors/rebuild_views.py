"""Rebuild views/ with the current risk heading rules, without new model calls.

Runs the risk view's heading pipeline on the downloaded 10-Ks and carries the model's earlier answers over: each
earlier mitigation quote goes to the new risk whose body holds it verbatim (`arp.grounding.is_grounded`), and each
earlier theme goes to the new risk with the same or a near-identical heading. Risks with no earlier theme are
printed and get `other` until labelled by hand in THEMES below.

    python rebuild_views.py --filings /tmp/x/tenk    # <TICKER>.htm per company, as fetch_10k.py downloads them
"""

from __future__ import annotations

import argparse
import difflib
import json
from pathlib import Path

from arp import grounding
from arp.risk_view import view as rv
from arp.risk_view.section import find_risk_section

HERE = Path(__file__).parent
# Headings the earlier run did not have (it split or merged them differently), labelled by hand.
THEMES: dict[str, str] = {
    "Our business is subject to various governmental regulations. Compliance with these regulations may cause us to "
    "incur significant expense and failure to maintain compliance with applicable regulations could adversely affect "
    "our business.": "regulation",
    "If we are unable to attract and retain qualified personnel, especially our engineering and technical personnel, "
    "we may not be able to execute our business strategy effectively.": "people",
    "A prolonged disruption of our or our customers’ or suppliers’ facilities or other significant operations could "
    "have a material adverse effect on our business, financial condition and results of operations.": "supply_chain",
    "Our stock price may be volatile.": "financial",
    "If California or other jurisdictions (i) establish a maximum refining margin and impose a financial penalty for "
    "profits above such maximum refining margin, (ii) impose restrictions on turnaround and maintenance activities or "
    "(iii) require that petroleum refiners maintain a minimum inventory of transportation fuels, our financial results "
    "and profitability could be adversely affected.": "regulation",
    "We may experience supply problems.": "supply_chain",
    "We may have additional tax liabilities.": "regulation",
}


def _new_risks(path: Path) -> tuple[str, list[dict]]:
    text, headings = rv._html_headings(path.read_text(errors="ignore"))
    start, end = find_risk_section(text)
    inside = [h for h in headings if start <= h[0] < end]
    return text, [{"heading": h, "category": cat, "body": text[h_end:b_end]}
                  for pos, h_end, h, cat, b_end in rv._html_risks(text, inside, end)
                  if grounding.is_grounded(" ".join(text[pos:h_end].split()), text)]


def _old_match(heading: str, old: list[dict]) -> dict | None:
    best = max(old, key=lambda o: difflib.SequenceMatcher(None, heading, o["heading"]).ratio(), default=None)
    if best is not None and difflib.SequenceMatcher(None, heading, best["heading"]).ratio() >= 0.85:
        return best
    return None


def rebuild(view_path: Path, filing: Path) -> list[str]:
    view = json.loads(view_path.read_text())
    old = view["risks"]
    _, new = _new_risks(filing)
    quotes = [(o["id"], m) for o in old for m in o["mitigations"]]
    matches = [_old_match(r["heading"], old) for r in new]
    placed: set[int] = set()
    held: list[list[int]] = [[] for _ in new]
    # two passes: each risk keeps its matched earlier risk's own quotes first, so a quote the 10-K repeats under
    # another risk does not move there; then every leftover quote goes to the first risk whose body holds it
    for own in (True, False):
        for n, r in enumerate(new):
            for i, (old_id, m) in enumerate(quotes):
                if i in placed or own != (matches[n] is not None and old_id == matches[n]["id"]):
                    continue
                if grounding.is_grounded(m["quote"], r["body"]):
                    placed.add(i)
                    held[n].append(i)
    risks, unlabelled = [], []
    for n, (r, match) in enumerate(zip(new, matches, strict=True), 1):
        theme = THEMES.get(r["heading"]) or (match["theme"] if match else None)
        if theme is None:
            unlabelled.append(r["heading"])
            theme = "other"
        risks.append({"id": f"r{n}", "heading": r["heading"], "category": r["category"], "theme": theme,
                      "section": "Item 1A", "change": None, "prior_id": None,
                      "mitigations": [quotes[i][1] for i in sorted(held[n - 1])]})
    lost = len(quotes) - len(placed)
    view["risks"] = risks
    view_path.write_text(json.dumps(view, indent=2, ensure_ascii=False) + "\n")
    print(f"{view['company_id']}: {len(old)} -> {len(risks)} risks, {len(placed)} quotes kept, {lost} without a risk")
    return unlabelled


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--filings", type=Path, required=True)
    args = p.parse_args()
    for view_path in sorted((HERE / "views").glob("*/*.json")):
        for h in rebuild(view_path, args.filings / f"{view_path.parent.name}.htm"):
            print(f"  no theme: {h}")


if __name__ == "__main__":
    main()
