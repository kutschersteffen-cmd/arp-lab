"""Does news flow lead thematic ETF launches?  Reads ../.data/news/*.json (fetch.py) and
m0_ground_truth/candidates.csv (launched = has a ticker, review.csv drops removed, as in stats.py).

Per theme: monthly news share (mean of GDELT's daily share of all articles), and the months in
which funds filed their first prospectus.  Three checks:
  A  where launch months sit in the theme's own distribution of trailing / forward news growth
  B  pooled theme-years: launches next year vs news growth this year (Spearman)
  C  first launch of themes with >= 12 months of news before it: news growth before launch
"""
import csv
import json
import math
import random
import statistics as st
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
LAB = HERE.parent
NEWS = LAB / ".data" / "news"
M0 = LAB / "m0_ground_truth"


def month_index(ym):  # "2019-03" -> months since 2017-01
    return (int(ym[:4]) - 2017) * 12 + int(ym[5:7]) - 1


def label(i):
    return f"{2017 + i // 12}-{i % 12 + 1:02d}"


def news():
    out = {}
    for p in NEWS.glob("*.json"):
        d = json.loads(p.read_text())
        by = defaultdict(list)
        for pt in d["timeline"][0]["data"]:
            by[month_index(pt["date"][:4] + "-" + pt["date"][4:6])].append(pt["value"])
        out[d["theme"]] = [st.mean(by[i]) for i in range(max(by) + 1)]
    return out


def rows(name):
    with open(M0 / name, newline="") as f:
        return list(csv.DictReader(f))


def launches():
    dropped = {r["series_id"] for r in rows("review.csv") if r["decision"] == "drop"}
    first = {r["theme"]: r["first_prospectus"] for r in rows("themes.csv")}
    by = defaultdict(list)
    for r in rows("candidates.csv"):
        if r["tickers"] and r["first_prospectus"] and r["series_id"] not in dropped:
            by[r["theme"]].append(r["first_prospectus"][:7])
    return by, first


def growth(s, i, w):
    """log change of the w-month mean ending at i vs the w-month mean ending at i-w."""
    if i - 2 * w + 1 < 0 or i >= len(s):
        return None
    a, b = st.mean(s[i - 2 * w + 1:i - w + 1]), st.mean(s[i - w + 1:i + 1])
    return math.log((b + 1e-6) / (a + 1e-6))


def pct_rank(x, xs):
    return sum(v < x for v in xs) / len(xs) + 0.5 * sum(v == x for v in xs) / len(xs)


def check_a(series, by, w=6, reps=2000):
    """Mean percentile of trailing (and forward) w-month growth at launch months; 50 = no relation.
    Null: the same number of launch months drawn at random within each theme."""
    rows = {"trailing": [], "forward": []}
    pools = {}
    for theme, months in by.items():
        s = series.get(theme)
        if not s:
            continue
        trail = {i: growth(s, i, w) for i in range(len(s))}
        fwd = {i: growth(s, i + w, w) for i in range(len(s))}
        trail = {i: g for i, g in trail.items() if g is not None}
        fwd = {i: g for i, g in fwd.items() if g is not None}
        pools[theme] = (trail, fwd)
        for m in months:
            i = month_index(m)
            if i in trail:
                rows["trailing"].append((theme, pct_rank(trail[i], list(trail.values()))))
            if i in fwd:
                rows["forward"].append((theme, pct_rank(fwd[i], list(fwd.values()))))
    out = {}
    rnd = random.Random(7)
    for k, idx in (("trailing", 0), ("forward", 1)):
        obs = st.mean(p for _, p in rows[k])
        per_theme = defaultdict(int)
        for t, _ in rows[k]:
            per_theme[t] += 1
        null = []
        for _ in range(reps):
            ps = []
            for t, n in per_theme.items():
                pool = pools[t][idx]
                vals = list(pool.values())
                ps += [pct_rank(pool[j], vals) for j in rnd.choices(list(pool), k=n)]
            null.append(st.mean(ps))
        p_hi = sum(v >= obs for v in null) / reps
        out[k] = {"n": len(rows[k]), "mean_pct": round(100 * obs, 1), "p_one_sided": round(p_hi, 4),
                  "null_mean": round(100 * st.mean(null), 1)}
    return out


def spearman(x, y):
    def ranks(v):
        order = sorted(range(len(v)), key=lambda i: v[i])
        r = [0.0] * len(v)
        i = 0
        while i < len(v):
            j = i
            while j + 1 < len(v) and v[order[j + 1]] == v[order[i]]:
                j += 1
            for k in range(i, j + 1):
                r[order[k]] = (i + j) / 2
            i = j + 1
        return r
    rx, ry = ranks(x), ranks(y)
    mx, my = st.mean(rx), st.mean(ry)
    num = sum((a - mx) * (b - my) for a, b in zip(rx, ry))
    return num / math.sqrt(sum((a - mx) ** 2 for a in rx) * sum((b - my) ** 2 for b in ry))


def check_b(series, by):
    """Theme-years 2018..2025: news growth in year y (Dec vs Dec) against launches in y+1,
    and against launches in y (same year) and y-1 (news after launches)."""
    pts = []
    for theme, s in series.items():
        cnt = defaultdict(int)
        for m in by.get(theme, []):
            cnt[int(m[:4])] += 1
        for y in range(2018, 2026):
            a, b = s[(y - 2017) * 12 - 12:(y - 2017) * 12], s[(y - 2017) * 12:(y - 2017) * 12 + 12]
            if len(a) < 12 or len(b) < 12:
                continue
            g = math.log((st.mean(b) + 1e-6) / (st.mean(a) + 1e-6))
            pts.append((theme, y, g, cnt[y - 1], cnt[y], cnt[y + 1]))
    g = [p[2] for p in pts]
    return {"n": len(pts),
            "news_growth_vs_launches_next_year": round(spearman(g, [p[5] for p in pts]), 3),
            "news_growth_vs_launches_same_year": round(spearman(g, [p[4] for p in pts]), 3),
            "launches_prev_year_vs_news_growth": round(spearman([p[3] for p in pts], g), 3),
            "launches_this_year_vs_next_year": round(spearman([p[4] for p in pts], [p[5] for p in pts]), 3),
            "news_growth_vs_next_year_given_this_year": round(partial(g, [p[5] for p in pts], [p[4] for p in pts]), 3),
            "hit_rate": hit_rate(pts)}


def partial(x, y, z):
    """Spearman correlation of x and y with z held fixed."""
    rxy, rxz, ryz = spearman(x, y), spearman(x, z), spearman(y, z)
    return (rxy - rxz * ryz) / math.sqrt((1 - rxz ** 2) * (1 - ryz ** 2))


def hit_rate(pts):
    """Share of theme-years followed by >= 1 launch next year: top quarter of news growth vs all."""
    cut = sorted(p[2] for p in pts)[3 * len(pts) // 4]
    top = [p for p in pts if p[2] >= cut]
    rest = [p for p in pts if p[2] < cut]
    return {"top_quarter_news_growth": f"{sum(p[5] > 0 for p in top)}/{len(top)}",
            "other_theme_years": f"{sum(p[5] > 0 for p in rest)}/{len(rest)}"}


def g12(s, j):
    """3-month mean news share ending at month j vs the 3-month mean a year earlier (log)."""
    return math.log((st.mean(s[j - 2:j + 1]) + 1e-6) / (st.mean(s[j - 14:j - 11]) + 1e-6))


def check_c(series, first):
    """First launch after 2018-01: 12-month news growth before it, as percentile within the
    theme's own 12-month growths, and the news peak month relative to the launch."""
    out = []
    for theme, d in sorted(first.items(), key=lambda kv: kv[1]):
        s = series.get(theme)
        i = month_index(d[:7])
        if not s:
            continue
        if i < 14:
            continue
        gs = [g12(s, j) for j in range(14, len(s))]
        g = g12(s, i)
        peak = max(range(len(s)), key=lambda j: s[j])
        out.append({"theme": theme, "first_launch": d, "news_growth_12m_before": round(g, 2),
                    "pct_in_theme": round(100 * pct_rank(g, gs)), "news_peak": label(peak),
                    "peak_minus_launch_months": peak - i})
    return out


def main():
    series = news()
    by, first = launches()
    by = {t: [m for m in ms if m >= "2017-01"] for t, ms in by.items() if t in series}
    print(f"themes with news: {len(series)}, launches 2017-01..2026-11: {sum(len(v) for v in by.values())}")
    res = {"A_6m": check_a(series, by, 6), "A_12m": check_a(series, by, 12), "B": check_b(series, by),
           "C": check_c(series, first)}
    print(json.dumps(res, indent=1))
    (LAB / ".data" / "news_result.json").write_text(json.dumps(res, indent=1))


if __name__ == "__main__":
    main()
