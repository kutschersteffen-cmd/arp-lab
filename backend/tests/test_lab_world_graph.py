"""lab/world-graph/wg.py (Weltgraph WG-1 prototype): extract on a tiny BACI zip + USGS csv, then import and show."""

from __future__ import annotations

import csv
import gzip
import importlib.util
import os
import zipfile
from pathlib import Path

import pytest

WG = Path(__file__).resolve().parents[2] / "lab" / "world-graph" / "wg.py"
spec = importlib.util.spec_from_file_location("wg", WG)
wg = importlib.util.module_from_spec(spec)
spec.loader.exec_module(wg)

COUNTRIES = """country_code,country_name,country_iso2,country_iso3
490,"Other Asia, nes",S19,S19
156,China,CN,CHN
842,USA,US,USA
276,Germany,DE,DEU
280,Fed. Rep. of Germany (...1990),DE,DEU
"""
# 8542.31: Taiwan 60, China 30 (one flow without tonnes), USA 10. 0101.21 is outside the flow prefixes.
TRADE = """t,i,j,k,v,q
{y},490,842,854231,60,1.5
{y},156,842,854231,20,0.5
{y},156,276,854231,10,NA
{y},842,156,854231,10,0.2
{y},842,156,10121,5,1
"""
USGS = """MCS chapter,Section,Commodity,Country,Statistics,Statistics_detail,Unit,Year,Value
1,World Mine Production,Copper,Chile,Production,Mine production,thousand metric tons,2024,"5,510"
1,World Mine Production,Copper,Peru,Production,Mine production: rounded,thousand metric tons,2024,"2,740"
1,World Mine Production,Copper,World total,Production,Mine production: rounded,thousand metric tons,2024,"23,000"
1,Salient Statistics,Copper,United States,Production,Mine production,thousand metric tons,2024,"1,050"
"""


@pytest.fixture
def extracted(tmp_path):
    baci = tmp_path / "baci"
    baci.mkdir()
    with zipfile.ZipFile(baci / wg.BACI_ZIP, "w") as zf:
        zf.writestr("country_codes_V202601.csv", COUNTRIES)
        for year in wg.YEARS:
            zf.writestr(f"BACI_HS22_Y{year}_V202601.csv", TRADE.format(y=year))
    usgs = tmp_path / "usgs.csv"
    usgs.write_text(USGS, encoding="latin-1")
    out = tmp_path / "out"
    assert wg.main(["extract", "--baci", str(baci), "--usgs", str(usgs), "--out", str(out)]) == 0
    return out


def _rows(path: Path) -> list[dict]:
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rt", newline="") as f:
        return list(csv.DictReader(f))


def test_extract_maps_taiwan_and_skips_historical_codes(extracted):
    countries = {r["baci_code"]: r["iso3"] for r in _rows(extracted / wg.COUNTRIES_FILE)}
    assert countries == {"490": "TWN", "156": "CHN", "842": "USA", "276": "DEU"}


def test_extract_shares_are_value_shares_with_unknown_tonnes_kept_blank(extracted):
    rows = {(r["year"], r["hs6"], r["country_iso3"]): r for r in _rows(extracted / wg.SHARES_FILE)}
    twn, chn = rows[("2024", "8542.31", "TWN")], rows[("2024", "8542.31", "CHN")]
    assert float(twn["world_share"]) == 0.6 and float(twn["export_t"]) == 1.5
    assert float(chn["world_share"]) == 0.3 and chn["export_t"] == ""
    assert float(rows[("2024", "0101.21", "USA")]["world_share"]) == 1.0


def test_extract_keeps_flows_only_for_pilot_products(extracted):
    flows = _rows(extracted / wg.FLOWS_FILE)
    assert {r["hs6"] for r in flows} == {"8542.31"}
    assert len(flows) == 4 * len(wg.YEARS)


def test_extract_usgs_shares_against_world_total(extracted):
    rows = {(r["country"], r["measure"]): r for r in _rows(extracted / wg.MATERIAL_FILE)}
    assert float(rows[("Chile", "Mine production")]["world_share"]) == round(5510 / 23000, 6)
    assert float(rows[("Peru", "Mine production")]["world_share"]) == round(2740 / 23000, 6)
    assert ("United States", "Mine production") not in rows  # salient statistics are not world rows


def test_import_reports_missing_file(tmp_path, capsys):
    assert wg.main(["import", "--from", str(tmp_path)]) == 2
    assert capsys.readouterr().out.strip() == "missing file: countries.csv"


@pytest.mark.skipif(not os.environ.get("ARP_TEST_POSTGRES_DSN"), reason="needs ARP_TEST_POSTGRES_DSN")
def test_import_and_show(extracted, monkeypatch, capsys):
    monkeypatch.setenv("ARP_POSTGRES_DSN", os.environ["ARP_TEST_POSTGRES_DSN"])
    assert wg.main(["import", "--from", str(extracted)]) == 0
    capsys.readouterr()
    assert wg.main(["show", "HS2022", "8542.31", "--year", "2024"]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines[2] == "  TWN Taiwan 60.0% 60 kUSD"
    assert lines[3] == "  CHN China 30.0% 30 kUSD"
    assert wg.main(["show", "USGS", "Copper"]) == 0
    assert capsys.readouterr().out.splitlines()[1] == "  Chile 24.0% 5,510 thousand metric tons"
    assert wg.main(["show", "HS2022", "9999.99"]) == 1
