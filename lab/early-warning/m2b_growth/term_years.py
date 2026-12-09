"""Filers per calendar year using each tuning theme's terms (spec lab/early-warning/specs/m2b-growth.md, §9).

Shows which themes 10-K text can reach at all: a theme that does not rise here before its ETF cannot be
caught by any setting. A term occurs when its tokens appear contiguously in one of the document's token runs.

    python3 term_years.py > ../.data/m2b/term_years.tsv
"""

import sys
from collections import defaultdict
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[1:1] = [str(HERE.parent / "m1_corpus_replay"), str(HERE.parent / "m2_tuning")]
import corpus
import tune
from phrases import _WORD, _runs

from growth_candidates import filers

YEARS = [str(y) for y in range(2003, 2015)]


def table() -> list[str]:
    themes, _, _ = tune.load_themes()
    terms = tune.load_terms()
    wanted = {t["theme"]: [f" {' '.join(_WORD.findall(term.lower()))} " for term in terms.get(t["theme"], [])
                           if _WORD.search(term.lower())] for t in themes}
    db = corpus.connect()
    filer_of, repeats = filers(db, date(2014, 12, 31))
    users: dict[str, dict[str, set]] = {name: defaultdict(set) for name in wanted}
    total: dict[str, set] = defaultdict(set)
    for doc_id, published_at, blob in db.execute(
            "SELECT doc_id, published_at, text FROM documents WHERE source = '10k_item1'"
            " AND published_at >= '2003-01-01' AND published_at < '2015-01-01'"):
        if doc_id in repeats:
            continue
        year, filer = published_at[:4], filer_of[doc_id]
        total[year].add(filer)
        text = corpus.Document(doc_id, "", published_at, "", "", "", blob).text
        runs = f" {' | '.join(' '.join(run) for run in _runs(text))} "  # "|" is no token: matches stay in one run
        for name, ts in wanted.items():
            if any(t in runs for t in ts):
                users[name][year].add(filer)
    db.close()
    lines = ["\t".join(["theme", *YEARS])]
    lines += ["\t".join([name, *(str(len(users[name][y])) for y in YEARS)]) for name in wanted]
    lines.append("\t".join(["TOTAL", *(str(len(total[y])) for y in YEARS)]))
    return lines


if __name__ == "__main__":
    print("\n".join(table()))
