"""Annual reports from a curated URL list (analyst-agent-lab, slice G).

For companies no source reaches (no CIK, no LEI, no Hong Kong line), a person lists the direct link of the latest annual
report from the company's investor page: `isin` or `company_id`, `published` (YYYY-MM-DD), `url`, optional `name`, `title`,
`note`. `download_reports` fetches each file into a folder and writes the `manifest.csv` that `arp documents ingest-local`
registers, the same hand-over as `fetch-hkex`.
"""

from __future__ import annotations

import csv
from pathlib import Path
from urllib.parse import quote, urlsplit, urlunsplit

import httpx

from arp.retrieval.hkex_reports import MANIFEST_COLUMNS, FetchReport, manifest_keys

SUFFIXES = (".pdf", ".htm", ".html", ".xhtml", ".zip")


def read_urls(path: Path) -> list[dict]:
    with path.open(newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        missing = [c for c in ("published", "url") if c not in (reader.fieldnames or [])]
        if missing or not {"isin", "company_id"} & set(reader.fieldnames or []):
            raise ValueError(f"{path.name}: needs the columns published, url and isin or company_id")
        return [row for row in reader if (row.get("url") or "").strip()]


def download_reports(rows: list[dict], out: Path, *, http: httpx.Client) -> FetchReport:
    """Downloads every listed report not yet in `out/manifest.csv`; a failed download is named in the report."""
    out.mkdir(parents=True, exist_ok=True)
    manifest = out / "manifest.csv"
    known, report = manifest_keys(manifest), FetchReport()
    new_file = not manifest.exists()
    with manifest.open("a", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        if new_file:
            writer.writerow(MANIFEST_COLUMNS)
        for row in rows:
            key = (row.get("isin") or row.get("company_id") or "").strip()
            if not key or key in known:
                continue
            url = _encoded(row["url"].strip())
            try:
                response = http.get(url)
                response.raise_for_status()
            except httpx.HTTPError as exc:
                report.failed.append(f"{row.get('name') or key}: {exc!r:.200}")
                continue
            suffix = Path(urlsplit(url).path).suffix.lower()
            name = f"{key}{suffix if suffix in SUFFIXES else '.pdf'}"
            (out / name).write_bytes(response.content)
            writer.writerow((row.get("isin", ""), row.get("company_id", ""), name, row["published"].strip(), row.get("title") or "", url))
            f.flush()
            report.downloaded += 1
    return report


def _encoded(url: str) -> str:
    """Spaces and non-ASCII in a pasted link are percent-encoded; encoded parts stay as they are."""
    parts = urlsplit(url)
    return urlunsplit((parts.scheme, parts.netloc, quote(parts.path, safe="/%"), parts.query, parts.fragment))
