"""Annual reports from HKEXnews for the Hong Kong lines of a universe (analyst-agent-lab, slice G)."""

from __future__ import annotations

import csv
import io
import json
from datetime import date

import httpx
from openpyxl import Workbook

from arp.retrieval import hkex_reports as hk
from arp.schemas.common import CompanyRef

AS_OF = date(2026, 12, 8)
PDF = b"%PDF-1.4 fake"


def securities_list() -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.append(["List of Securities"])
    ws.append(["Updated as at 08/12/2026"])
    ws.append(["Stock Code", "Name of Securities", "Category", "Sub-Category", "Board Lot", "ISIN"])
    ws.append(["03750", "CATL", "Equity", "Main Board", "100", "CNE100006WS8"])
    ws.append(["00001", "NO REPORT CO", "Equity", "Main Board", "100", "KYG000000001"])
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def handler(request: httpx.Request) -> httpx.Response:
    path, query = request.url.path, dict(request.url.params)
    if path.endswith("ListOfSecurities.xlsx"):
        return httpx.Response(200, content=securities_list())
    if path == "/search/prefix.do":
        code = query["name"]
        info = [{"stockId": 1000259940 if code == "03750" else 7, "code": code, "name": "X"}]
        return httpx.Response(200, text="cb(" + json.dumps({"more": "0", "stockInfo": info}) + ");\n")
    if path == "/search/titleSearchServlet.do":
        assert query["fromDate"] == "20250608" and query["toDate"] == "20261208"  # a year and a half back
        if query["stockId"] == "7":
            return httpx.Response(200, json={"result": "[]"})
        items = [
            {"DATE_TIME": "11/03/2026 18:03", "TITLE": "Notice of annual general meeting", "FILE_LINK": "/listedco/a.pdf"},
            {"DATE_TIME": "11/03/2026 18:03", "TITLE": "2025 Annual Report", "FILE_LINK": "/listedco/listconews/sehk/2026/0311/r.pdf"},
        ]
        return httpx.Response(200, json={"result": json.dumps(items)})
    if path.endswith("r.pdf"):
        return httpx.Response(200, content=PDF)
    return httpx.Response(404)


def http() -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(handler))


def refs(*isins: str) -> list[CompanyRef]:
    return [CompanyRef(company_id=i, name=f"Co {i}", isin=i) for i in isins]


def rows(out) -> list[dict]:
    return list(csv.DictReader((out / "manifest.csv").open()))


def test_the_newest_annual_report_of_a_hong_kong_line_is_downloaded_with_a_manifest_row(tmp_path):
    report = hk.fetch_reports(refs("CNE100006WS8"), tmp_path, AS_OF, http=http(), pause=0)
    assert report.downloaded == 1 and report.failed == []
    assert (tmp_path / "CNE100006WS8.pdf").read_bytes() == PDF
    assert rows(tmp_path) == [{"isin": "CNE100006WS8", "company_id": "", "file": "CNE100006WS8.pdf", "published": "2026-03-11", "title": "2025 Annual Report",
                               "url": "https://www1.hkexnews.hk/listedco/listconews/sehk/2026/0311/r.pdf"}]


def test_a_line_without_a_hong_kong_code_is_counted_and_an_alias_supplies_it(tmp_path):
    report = hk.fetch_reports(refs("CNE100003662", "KYG000000001"), tmp_path, AS_OF, http=http(), pause=0)
    assert (report.downloaded, report.no_hk_line, report.no_report) == (0, 1, 1)  # the A line has no code; the other lists no report
    again = hk.fetch_reports(refs("CNE100003662"), tmp_path, AS_OF, http=http(), aliases={"CNE100003662": "03750"}, pause=0)
    assert again.downloaded == 1 and [r["isin"] for r in rows(tmp_path)] == ["CNE100003662"]


def test_a_rerun_downloads_only_what_the_manifest_lacks(tmp_path):
    hk.fetch_reports(refs("CNE100006WS8"), tmp_path, AS_OF, http=http(), pause=0)
    again = hk.fetch_reports(refs("CNE100006WS8"), tmp_path, AS_OF, http=http(), pause=0)
    assert again.downloaded == 0 and len(rows(tmp_path)) == 1


def test_a_download_error_is_named_and_does_not_stop_the_rest(tmp_path):
    def failing(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500) if request.url.path.endswith("r.pdf") else handler(request)

    with httpx.Client(transport=httpx.MockTransport(failing)) as client:
        report = hk.fetch_reports(refs("CNE100006WS8", "KYG000000001"), tmp_path, AS_OF, http=client, pause=0)
    assert report.downloaded == 0 and report.no_report == 1 and len(report.failed) == 1 and "Co CNE100006WS8" in report.failed[0]
    assert rows(tmp_path) == []


def test_aliases_file_is_read_with_padded_codes(tmp_path):
    path = tmp_path / "a.csv"
    path.write_text("isin,code,note\nCNE100003662,3750,CATL\n")
    assert hk.read_aliases(path) == {"CNE100003662": "03750"} and hk.read_aliases(None) == {}


def test_a_url_list_is_downloaded_with_manifest_rows_keyed_by_isin_or_company_id(tmp_path):
    from arp.retrieval import url_reports

    seen = []

    def serve(request: httpx.Request) -> httpx.Response:
        seen.append(str(request.url))
        return httpx.Response(404) if "gone" in request.url.path else httpx.Response(200, content=PDF)

    urls = tmp_path / "urls.csv"
    urls.write_text("name,isin,company_id,published,url,title\n"
                    "LG,KR7373220003,,2026-03-20,https://x.test/a b/lg.pdf,LG report\n"
                    "CALB,,calb,2026-04-29,https://x.test/calb.pdf?v=2,\n"
                    "Gone,KR0000000000,,2026-01-01,https://x.test/gone.pdf,\n"
                    "Blank,KR1,,2026-01-01,,\n")
    out = tmp_path / "out"
    with httpx.Client(transport=httpx.MockTransport(serve)) as client:
        report = url_reports.download_reports(url_reports.read_urls(urls), out, http=client)
        again = url_reports.download_reports(url_reports.read_urls(urls), out, http=client)
    assert (report.downloaded, len(report.failed), again.downloaded) == (2, 1, 0) and "Gone" in report.failed[0]
    assert seen[0] == "https://x.test/a%20b/lg.pdf"
    assert [(r["isin"], r["company_id"], r["file"]) for r in rows(out)] == [("KR7373220003", "", "KR7373220003.pdf"), ("", "calb", "calb.pdf")]


def test_a_url_list_without_a_key_column_is_refused(tmp_path):
    import pytest

    from arp.retrieval import url_reports

    path = tmp_path / "u.csv"
    path.write_text("name,published,url\nX,2026-01-01,https://x.test/a.pdf\n")
    with pytest.raises(ValueError, match="isin or company_id"):
        url_reports.read_urls(path)


def test_a_manifest_with_an_old_header_is_refused_not_appended_to(tmp_path):
    import pytest

    (tmp_path / "manifest.csv").write_text("isin,file,published,title,url\n")
    with pytest.raises(ValueError, match="has the columns isin, file"):
        hk.fetch_reports(refs("CNE100006WS8"), tmp_path, AS_OF, http=http(), pause=0)
    assert (tmp_path / "manifest.csv").read_text() == "isin,file,published,title,url\n"
