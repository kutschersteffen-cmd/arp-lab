"""Weltgraph prototype, WG-1: country and trade layer.

Three steps, each a sub-command:
  extract  BACI zip + USGS csv -> small CSV extracts (go to arp-demo-data/world-graph/)
  import   extracts -> Postgres tables country_product_shares, country_product_flows, material_production
  show     one HS-6 product or one USGS commodity, top countries with world share and source

Spec: lab/world-graph/SPEC.md. Stdlib + psycopg only.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import io
import os
import re
import sys
import zipfile
from collections import defaultdict
from pathlib import Path

BACI_ZIP = "BACI_HS22_V202601.zip"
BACI_SOURCE = "baci_hs22_v202601"
USGS_SOURCE = "usgs_mcs2026"
YEARS = (2022, 2023, 2024)
# BACI follows UN Comtrade: code 490 "Other Asia, nes" is Taiwan's trade.
TAIWAN_CODE = "490"
# Bilateral flows are kept only for products in the pilot chains (shares are kept for every product).
FLOW_PREFIXES = (
    "2603", "7402", "7403", "7408", "7409", "7413", "8544",  # copper: ore, refined, wire, cable
    "8541", "8542", "8486", "3818", "280429", "281111",  # semiconductors, wafers, tools, helium, HF
    "280530", "2846", "850511", "811292",  # rare earths, magnets, gallium
    "2709", "2711",  # crude oil, LNG and gas
)
SHARES_FILE = "country_product_shares.csv.gz"
FLOWS_FILE = "country_product_flows.csv.gz"
MATERIAL_FILE = "material_production.csv"
COUNTRIES_FILE = "countries.csv"

SCHEMA = """
create table if not exists world_countries (
  iso3 text primary key, name text not null, baci_code text not null unique);
create table if not exists country_product_shares (
  year smallint not null, hs6 text not null, country_iso3 text not null references world_countries(iso3),
  export_kusd double precision not null, export_t double precision, world_share double precision not null,
  source text not null, primary key (year, hs6, country_iso3));
create table if not exists country_product_flows (
  year smallint not null, hs6 text not null, exporter_iso3 text not null references world_countries(iso3),
  importer_iso3 text not null references world_countries(iso3), value_kusd double precision not null,
  quantity_t double precision, source text not null, primary key (year, hs6, exporter_iso3, importer_iso3));
create table if not exists material_production (
  commodity text not null, measure text not null, country text not null, year smallint not null,
  value double precision not null, unit text not null, world_share double precision,
  source text not null, primary key (commodity, measure, country, year));
"""


def hs6(code: str) -> str:
    code = code.zfill(6)
    return f"{code[:4]}.{code[4:]}"


def _num(text: str) -> float | None:
    text = text.strip().replace(",", "")
    try:
        return float(text)
    except ValueError:
        return None


# ---------- extract ----------

def read_countries(zf: zipfile.ZipFile) -> dict[str, tuple[str, str]]:
    """BACI country code -> (iso3, name); Taiwan gets TWN."""
    out = {}
    with zf.open("country_codes_V202601.csv") as f:
        for row in csv.DictReader(io.TextIOWrapper(f, encoding="utf-8")):
            code = row["country_code"]
            if code == TAIWAN_CODE:
                out[code] = ("TWN", "Taiwan")
            elif row["country_iso3"] and "(..." not in row["country_name"]:  # skip pre-split codes
                out[code] = (row["country_iso3"], row["country_name"])
    return out


def extract_baci(zf: zipfile.ZipFile, countries: dict, out_dir: Path) -> tuple[int, int]:
    share_rows = flow_rows = 0
    with gzip.open(out_dir / SHARES_FILE, "wt", newline="") as sf, gzip.open(out_dir / FLOWS_FILE, "wt", newline="") as ff:
        shares, flows = csv.writer(sf), csv.writer(ff)
        shares.writerow(["year", "hs6", "country_iso3", "export_kusd", "export_t", "world_share"])
        flows.writerow(["year", "hs6", "exporter_iso3", "importer_iso3", "value_kusd", "quantity_t"])
        for year in YEARS:
            value = defaultdict(float)
            tonnes: dict[tuple[str, str], float | None] = {}
            with zf.open(f"BACI_HS22_Y{year}_V202601.csv") as f:
                for row in csv.DictReader(io.TextIOWrapper(f, encoding="utf-8")):
                    exp, imp = countries.get(row["i"]), countries.get(row["j"])
                    if exp is None:
                        continue
                    k = row["k"].strip().zfill(6)
                    v, q = float(row["v"]), _num(row["q"])
                    key = (k, exp[0])
                    value[key] += v
                    # a missing quantity on any flow makes the exporter's tonnes unknown, not too low
                    tonnes[key] = None if q is None or (key in tonnes and tonnes[key] is None) else tonnes.get(key, 0.0) + q
                    if imp is not None and k.startswith(FLOW_PREFIXES):
                        flows.writerow([year, hs6(k), exp[0], imp[0], v, "" if q is None else q])
                        flow_rows += 1
            totals = defaultdict(float)
            for (k, _), v in value.items():
                totals[k] += v
            for (k, iso3), v in sorted(value.items()):
                t = tonnes[(k, iso3)]
                shares.writerow([year, hs6(k), iso3, round(v, 3), "" if t is None else round(t, 3),
                                 round(v / totals[k], 6) if totals[k] else 0])
                share_rows += 1
    return share_rows, flow_rows


def extract_usgs(usgs_csv: Path, out_dir: Path) -> int:
    """World production sections only; share = country value / 'World total' of the same commodity, measure, year."""
    rows = []
    with open(usgs_csv, encoding="latin-1", newline="") as f:
        for r in csv.DictReader(f):
            if not r["Section"].startswith("World") or r["Statistics"] != "Production":
                continue
            value = _num(r["Value"])
            if value is None:
                continue
            measure = re.sub(r":\s*rounded$", "", r["Statistics_detail"]).strip()
            rows.append((r["Commodity"].strip(), measure, r["Country"].strip(), int(r["Year"]), value, r["Unit"].strip()))
    world = {(c, m, y): v for c, m, country, y, v, _ in rows if country == "World total"}
    seen = set()
    with open(out_dir / MATERIAL_FILE, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["commodity", "measure", "country", "year", "value", "unit", "world_share"])
        for c, m, country, y, v, unit in rows:
            if (c, m, country, y) in seen:
                continue
            seen.add((c, m, country, y))
            total = world.get((c, m, y))
            w.writerow([c, m, country, y, v, unit, round(v / total, 6) if total else ""])
    return len(seen)


def cmd_extract(args) -> int:
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(Path(args.baci) / BACI_ZIP) as zf:
        countries = read_countries(zf)
        with open(out / COUNTRIES_FILE, "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["iso3", "name", "baci_code"])
            for code, (iso3, name) in sorted(countries.items(), key=lambda x: x[1][0]):
                w.writerow([iso3, name, code])
        shares, flows = extract_baci(zf, countries, out)
    materials = extract_usgs(Path(args.usgs), out)
    print(f"countries {len(countries)}\nshares {shares}\nflows {flows}\nmaterials {materials}")
    return 0


# ---------- import ----------

def connect():
    import psycopg

    dsn = os.environ.get("ARP_POSTGRES_DSN", "").replace("postgresql+psycopg://", "postgresql://")
    if not dsn:
        sys.exit("ARP_POSTGRES_DSN is not set")
    return psycopg.connect(dsn)


def _copy(cur, table: str, columns: list[str], lines, source: str) -> int:
    n = 0
    with cur.copy(f"copy {table} ({', '.join(columns + ['source'])}) from stdin") as cp:
        for row in lines:
            cp.write_row([None if x == "" else x for x in row] + [source])
            n += 1
    return n


def cmd_import(args) -> int:
    src = Path(args.src)
    missing = [n for n in (COUNTRIES_FILE, SHARES_FILE, FLOWS_FILE, MATERIAL_FILE) if not (src / n).exists()]
    if missing:
        print(f"missing file: {missing[0]}")
        return 2
    with connect() as conn, conn.cursor() as cur:
        cur.execute(SCHEMA)
        cur.execute("truncate country_product_flows, country_product_shares, material_production, world_countries")
        with open(src / COUNTRIES_FILE, newline="") as f:
            rows = csv.reader(f)
            next(rows)
            with cur.copy("copy world_countries (iso3, name, baci_code) from stdin") as cp:
                for r in rows:
                    cp.write_row(r)
        counts = {}
        for table, name, source in (
            ("country_product_shares", SHARES_FILE, BACI_SOURCE),
            ("country_product_flows", FLOWS_FILE, BACI_SOURCE),
        ):
            with gzip.open(src / name, "rt", newline="") as f:
                rows = csv.reader(f)
                counts[table] = _copy(cur, table, next(rows), rows, source)
        with open(src / MATERIAL_FILE, newline="") as f:
            rows = csv.reader(f)
            counts["material_production"] = _copy(cur, "material_production", next(rows), rows, USGS_SOURCE)
    for table, n in counts.items():
        print(f"{table} {n}")
    return 0


# ---------- show ----------

def _label(cur, hs: str) -> str:
    cur.execute("select to_regclass('backbone_codes') is not null")
    if not cur.fetchone()[0]:
        return "-"
    cur.execute("select label from backbone_codes where scheme = 'HS2022' and code = %s", (hs,))
    row = cur.fetchone()
    return row[0] if row else "-"


def cmd_show(args) -> int:
    with connect() as conn, conn.cursor() as cur:
        if args.scheme == "HS2022":
            cur.execute("select max(year) from country_product_shares where hs6 = %s", (args.code,))
            year = args.year or cur.fetchone()[0]
            if year is None:
                print(f"unknown code HS2022 {args.code}")
                return 1
            cur.execute(
                "select s.country_iso3, c.name, s.export_kusd, s.world_share from country_product_shares s"
                " join world_countries c on c.iso3 = s.country_iso3 where s.hs6 = %s and s.year = %s"
                " order by s.world_share desc, s.country_iso3 limit %s", (args.code, year, args.top))
            rows = cur.fetchall()
            print(f"HS2022 {args.code} {_label(cur, args.code)}")
            print(f"exporters {year} (source {BACI_SOURCE}, share of world export value):")
            for iso3, name, kusd, share in rows:
                print(f"  {iso3} {name} {share * 100:.1f}% {kusd:,.0f} kUSD")
            return 0
        cur.execute("select max(year) from material_production where commodity = %s and measure = %s",
                    (args.code, args.measure))
        year = args.year or cur.fetchone()[0]
        if year is None:
            print(f"unknown commodity {args.code} {args.measure}")
            return 1
        cur.execute(
            "select country, value, unit, world_share from material_production where commodity = %s and measure = %s"
            " and year = %s and country <> 'World total' and world_share is not null"
            " order by world_share desc, country limit %s", (args.code, args.measure, year, args.top))
        print(f"{args.code} {args.measure} {year} (source {USGS_SOURCE}, share of world total):")
        for country, value, unit, share in cur.fetchall():
            print(f"  {country} {share * 100:.1f}% {value:,.0f} {unit}")
        return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="wg", description=__doc__.splitlines()[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("extract")
    e.add_argument("--baci", required=True, help="folder holding " + BACI_ZIP)
    e.add_argument("--usgs", required=True, help="MCS2026_Commodities_Data.csv")
    e.add_argument("--out", required=True)
    i = sub.add_parser("import")
    i.add_argument("--from", dest="src", required=True)
    s = sub.add_parser("show")
    s.add_argument("scheme", choices=["HS2022", "USGS"])
    s.add_argument("code", help="HS subheading like 8542.31, or a USGS commodity like Copper")
    s.add_argument("--measure", default="Mine production", help="USGS only")
    s.add_argument("--year", type=int)
    s.add_argument("--top", type=int, default=10)
    args = p.parse_args(argv)
    return {"extract": cmd_extract, "import": cmd_import, "show": cmd_show}[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
