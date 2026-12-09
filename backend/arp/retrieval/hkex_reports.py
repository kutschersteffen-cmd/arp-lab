"""Annual reports of Hong Kong listed companies from HKEXnews (analyst-agent-lab, slice G).

The cloud can reach hkexnews.hk and hkex.com.hk, but not company IR pages, ESEF or the SEC for non-US companies, and the
MSCI EM holdings file carries only ISINs. This tool closes that gap for every company with a Hong Kong line: it maps the ISIN to
the stock code with the exchange's securities list, asks HKEXnews for the newest annual report (English, PDF) published in the
year and a half before `as_of`, downloads it and writes a manifest that `arp documents ingest-local` registers.

An A-share line (CNY, ISIN CNE0000...) has no Hong Kong code of its own. `aliases` (a CSV with `isin,code`) names the code of
the same company's H share, so CATL's A line gets CATL's Hong Kong report.
"""

from __future__ import annotations

import csv
import io
import json
import re
import time
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path

import httpx

from arp.schemas.common import CompanyRef

BASE = "https://www1.hkexnews.hk"
SECURITIES_LIST = "https://www.hkex.com.hk/eng/services/trading/securities/securitieslists/ListOfSecurities.xlsx"
MAX_AGE_DAYS = 548  # as the registry's recency window
ANNUAL_REPORT_CODE = {"t1code": "40000", "t2Gcode": "-2", "t2code": "40100"}  # Financial Statements / ESG > Annual Report
USER_AGENT = "arp-annual-index/1.0"
MANIFEST_COLUMNS = ("isin", "company_id", "file", "published", "title", "url")


@dataclass(frozen=True)
class Report:
    published: date
    title: str
    url: str


@dataclass
class FetchReport:
    downloaded: int = 0
    no_hk_line: int = 0  # not in the securities list and not aliased
    no_report: int = 0  # HKEXnews lists no annual report in the window
    failed: list[str] = field(default_factory=list)  # "<name>: <why>"

    def summary(self) -> str:
        return (f"{self.downloaded} reports downloaded, {self.no_hk_line} without a Hong Kong line, "
                f"{self.no_report} without a recent annual report on HKEXnews, {len(self.failed)} failed")


def client() -> httpx.Client:
    return httpx.Client(headers={"User-Agent": USER_AGENT}, follow_redirects=True, timeout=60.0)


def read_aliases(path: Path | None) -> dict[str, str]:
    if path is None:
        return {}
    with path.open(newline="", encoding="utf-8-sig") as f:
        return {row["isin"].strip(): row["code"].strip().zfill(5) for row in csv.DictReader(f) if row.get("isin") and row.get("code")}


def stock_codes(http: httpx.Client) -> dict[str, str]:
    """ISIN -> five digit stock code, from the exchange's securities list."""
    from openpyxl import load_workbook

    response = http.get(SECURITIES_LIST)
    response.raise_for_status()
    sheet = load_workbook(io.BytesIO(response.content)).worksheets[0]  # not read_only: that mode misreads this file's size
    return {str(row[5]).strip(): str(row[0]).strip() for row in sheet.iter_rows(min_row=4, values_only=True) if row[0] and row[5]}


def _stock_id(http: httpx.Client, code: str) -> int | None:
    text = http.get(f"{BASE}/search/prefix.do", params={"callback": "cb", "lang": "EN", "type": "A", "name": code, "market": "SEHK"}).text
    found = re.search(r"\{.*\}", text, re.S)
    if not found:
        return None
    for info in json.loads(found.group(0)).get("stockInfo", []):
        if info.get("code") == code:
            return int(info["stockId"])
    return None


def newest_annual_report(http: httpx.Client, code: str, as_of: date) -> Report | None:
    """The newest annual report HKEXnews lists for the stock code that was published within the window before `as_of`."""
    stock_id = _stock_id(http, code)
    if stock_id is None:
        return None
    since = as_of - timedelta(days=MAX_AGE_DAYS)
    params = {
        "sortDir": "0", "sortByOptions": "DateTime", "category": "0", "market": "SEHK", "stockId": stock_id, "documentType": "-1",
        "fromDate": since.strftime("%Y%m%d"), "toDate": as_of.strftime("%Y%m%d"), "title": "", "searchType": "0",
        "rowRange": "50", "lang": "EN", **ANNUAL_REPORT_CODE}
    body = http.get(f"{BASE}/search/titleSearchServlet.do", params=params).json()
    result = body.get("result") or "[]"
    for item in json.loads(result) if isinstance(result, str) else result:
        link = item.get("FILE_LINK") or ""
        if link.lower().endswith(".pdf") and "annual report" in (item.get("TITLE") or "").lower():
            published = datetime.strptime(item["DATE_TIME"][:10], "%d/%m/%Y").date()
            return Report(published, item["TITLE"].strip(), BASE + link)
    return None


def fetch_reports(
    companies: list[CompanyRef], out: Path, as_of: date, *, http: httpx.Client, aliases: dict[str, str] | None = None,
    pause: float = 0.5,
) -> FetchReport:
    """Downloads the newest HKEXnews annual report of every company with a Hong Kong line into `out` and writes
    `out/manifest.csv` (rows of earlier runs are kept, so a re-run only adds)."""
    out.mkdir(parents=True, exist_ok=True)
    manifest = out / "manifest.csv"
    known = manifest_keys(manifest)
    codes, report = {**stock_codes(http), **(aliases or {})}, FetchReport()
    with open_manifest(manifest) as (f, writer):
        for ref in companies:
            code = codes.get(ref.isin or "")
            if code is None:
                report.no_hk_line += 1
            elif ref.isin not in known:
                _fetch_one(http, ref, code, out, as_of, writer, report)
                f.flush()  # a stopped run keeps the rows of the files it already wrote
                time.sleep(pause)
    return report


def _fetch_one(http: httpx.Client, ref: CompanyRef, code: str, out: Path, as_of: date, writer, report: FetchReport) -> None:
    try:
        found = newest_annual_report(http, code, as_of)
        if found is None:
            report.no_report += 1
            return
        pdf = http.get(found.url)
        pdf.raise_for_status()
    except (httpx.HTTPError, ValueError, KeyError) as exc:
        report.failed.append(f"{ref.name}: {exc!r:.200}")
        return
    name = f"{ref.isin}.pdf"
    (out / name).write_bytes(pdf.content)
    writer.writerow((ref.isin, "", name, found.published.isoformat(), found.title, found.url))
    report.downloaded += 1


@contextmanager
def open_manifest(manifest: Path):
    """The manifest opened for appending, as (file, csv writer); a new file gets its header, one with another header is refused."""
    if manifest.exists():
        with manifest.open(newline="", encoding="utf-8") as f:
            header = tuple(next(csv.reader(f), ()))
        if header != MANIFEST_COLUMNS:
            raise ValueError(f"{manifest} has the columns {', '.join(header)}, not {', '.join(MANIFEST_COLUMNS)}: move it away or use a new folder")
    new_file = not manifest.exists()
    with manifest.open("a", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        if new_file:
            writer.writerow(MANIFEST_COLUMNS)
        yield f, writer


def manifest_keys(manifest: Path) -> set[str]:
    if not manifest.exists():
        return set()
    with manifest.open(newline="", encoding="utf-8") as f:
        return {row.get("isin") or row.get("company_id") or "" for row in csv.DictReader(f)}
