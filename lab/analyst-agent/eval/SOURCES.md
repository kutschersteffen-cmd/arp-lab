# Gold answers for the 8 dev cases (slice A2)

`cases.jsonl` holds the eval cases for AC-1: one line per theme. Everything in it is an **AI draft** that
Steffen reviews; nothing was taken from a vendor database, only from the public reports listed below.

## How to read a case

| Key | Meaning |
|---|---|
| `catalog_theme` | Exact theme name in `backend/arp/domains/rd_lab/data/catalog_seed.csv` (the test checks it). Where the catalog has no theme for the exact topic the closest one is used: Netzausrüstung = "Smart Grid Infrastructure", Rechenzentrumskühlung = "Efficient space cooling", Halbleiterausrüstung = "Semiconductors" (no equipment theme exists; the equipment makers are a subset), Windturbinen-Zulieferer = "Onshore wind" (no wind-equipment theme exists). |
| `core` | Listed companies with a dedicated product line or business unit for the theme. The agent should find them (`recall`) and grade them `pure_play` or `significant`. |
| `edge` | Companies with only a minor share in the theme. The agent should grade them `minor`. |
| `exclude` | Companies that look related (operators, customers, peers outside the theme) but do not belong. Any hit counts in `excluded_hits`. |
| `top10` | Ten `core` companies, ranked by judgement of theme exposure, best first. The eval compares this order with the rating bands. |
| `index` | For every name in `core`, `edge`, `exclude` and `top10`: `{"index": "world"\|"em"\|"other", "index_name": <exact name in data/holdings/MSCI_World.xlsx or MSCI_EM.xlsx>\|null}`. `other` = in neither workbook (small caps, pure plays, private or delisted names). The scorer can report recall against the whole core, the MSCI World part and the World+EM part. The test checks every `index_name` against the workbooks. |
| `facts` | Five reported numbers per case, each with company, value, unit, document and page. |

Judgement calls are marked below so Steffen can overrule them quickly: where only few listed pure plays exist
(Elektrolyseure) `core` includes groups with a dedicated electrolyser product line (Siemens Energy, Bloom Energy,
Sungrow, LONGi, Asahi Kasei). Cummins and FuelCell Energy are `edge` (fuel-cell or engine groups with a small electrolyser
line). Pod Point, McPhy and TPI Composites were removed (taken over or insolvent), Dell was removed from the cooling case.
BYD is `core` for Netzspeicher. Pure plays outside MSCI World/EM stay in `core` on purpose: the base universe is global (see spec AC-25).

## Page convention

`page` is the **physical, 1-based PDF page**, counted the way ingestion counts `page_breaks`, not the printed page number.
Every fact now comes from a PDF report (SEC filings that exist only as HTML were swapped for PDF facts, because HTML has no pages in ingestion: the annual-report index numbers such a filing in text pages of about 3,000 characters, which are not printed or PDF pages).
For the ASML extract the PDF has 6 pages (printed 53/54 = PDF 5/6). Values are as reported, in the unit given (`m` = million, `bn` = billion).
Fiscal year = the latest full year available on 2026-12-08 at the time of drafting (Tokyo Electron, Daikin and the KLA and Lam 10-Ks end in March or June 2025).
All 40 values were read from the downloaded PDFs and checked again against the stated PDF page by a script.
Tesla, KLA and Lam are 10-K PDFs: Tesla values are in USD m, KLA and Lam are shown there in USD thousand (12,156,162 and 18,435,591) and given here in USD m.

## Documents

| `doc` | URL |
|---|---|
| Tesla 10-K FY2025 (PDF) | https://ir.tesla.com/_flysystem/s3/sec/000162828026003952/tsla-20251231-gen.pdf |
| BYD Annual Report 2025 | https://www1.hkexnews.hk/listedco/listconews/sehk/2026/0327/2026032703008.pdf (bilingual; revenue on PDF page 25) |
| Nel ASA Annual Report 2025 | https://mb.cision.com/Main/115/4313005/3952679.pdf |
| thyssenkrupp nucera Financial figures FY2024/25 | https://files.thyssenkrupp-nucera.com/tknucera-typo3/Dateien/Newsroom/Blog/2025/12-December/thyssenkrupp-nucera_Q4_Financial-figures-2024_2025_17.12.2025.pdf (2-page results table, published 17 Dec 2025; the full annual report was not downloadable) |
| Ariston Group Annual Report 2025 | https://www.aristongroup.com/content/dam/aristongroup/downloads/corporate-publications/Ariston%20Group_Annual%20Report%202025.pdf |
| Daikin Integrated Report 2025 | PDF from the investor library at https://www.daikin.com/investor/library/annual (fiscal 2024, 94 pages as downloaded; direct file URL not recorded) |
| Siemens Energy Annual Report FY2025 | https://assets.siemens-energy.com/dam/bc8e1e25-ab7c-4d55-aaf0-b3d100c2dd05/HV2026_Siemens_Energy_Annual_Report_2025-pdf_Original%20file.pdf (PDF page 18 = table 2.4.1 Orders and Revenue) |
| ABB Financial Report 2025 | https://library.e.abb.com/public/b32991481e8b4418a5c5261c5ff25440/ABB%20Financial%20Report%202025.pdf |
| NKT Annual Report 2025 | Full annual report PDF of 25 Feb 2026 from https://investors.nkt.com (185 pages as downloaded; direct file URL not recorded; the shorter announcement is https://investors.nkt.com/files/Public/23044/4312489/nkt-annual-report-2025--announcement.pdf) |
| Munters Annual and Sustainability Report 2025 | https://www.munters.com/globalassets/story-page-import-images/munters-annual-and-sustainability-report-20252.pdf |
| ASML Annual Report 2025 (US GAAP), Financial performance extract | https://ourbrand.asml.com/m/419103cb23dfeaa4/original/asml-2025-annual-report-financial-performance-section.pdf (6 PDF pages; PDF page 6 = printed page 54) |
| Tokyo Electron Integrated Report 2025 | https://www.tel.com/ir/library/ar/pjsoh100000000rc-att/ir2025_all_en.pdf |
| KLA 10-K FY2025 (Jun 2025, PDF) | https://ir.kla.com/sec-filings/all-sec-filings/content/0000319201-25-000024/0000319201-25-000024.pdf |
| Lam Research Annual Report FY2025 (PDF) | PDF of the FY2025 annual report and 10-K from https://investor.lamresearch.com (210 pages as downloaded; direct file URL not recorded; the 10-K itself is https://www.sec.gov/Archives/edgar/data/707549/000070754925000075/lrcx-20250629.htm) |
| Vestas Annual Report 2025 | https://www.vestas.com/content/dam/vestas-com/global/en/investor/reports-and-presentations/financial/2025/fy-2025/Vestas%20Annual%20Report%202025.pdf.coredownload.inline.pdf |
| Nordex Integrated Annual Report 2025 | https://www.nordex-online.com/wp-content/uploads/sites/2/2026/02/Annual-Integrated-Report-2025_ENG.pdf |
| Kempower Annual Report 2025 | https://investors.kempower.com/wp-content/uploads/sites/2/2026/03/annual_report_2025.pdf |
| Fastned Q4 2025 trading update | https://www.fastnedcharging.com/media/5qyhxs0w/q4-2025-trading-update.pdf |

## What each fact is

| Case | Company | Number |
|---|---|---|
| netzspeicher | Tesla | storage deployed 2025 (46.7 GWh, PDF 34); Energy generation and storage segment revenue (12,771 USD m, PDF 40); segment gross profit (3,802 USD m, PDF 41); segment gross margin (29.8 %, PDF 42) |
| netzspeicher | BYD | group revenue 2025 (803,965 RMB m, PDF 25; group-wide, energy storage is not reported on its own) |
| elektrolyseure | Nel ASA | revenue (963 NOK m); order backlog end 2025 (1,319 NOK m); order intake (1,126 NOK m) |
| elektrolyseure | thyssenkrupp nucera | sales FY2024/25 (845 EUR m); green hydrogen segment sales (459 EUR m) |
| waermepumpen | Ariston | net revenue (2,707.1 EUR m); Thermal Comfort revenue (2,522.8 EUR m); adjusted EBITDA (311.2 EUR m); Group net profit (132.4 EUR m) |
| waermepumpen | Daikin Industries | net sales fiscal 2024 (4,752.3 JPY bn) |
| netzausruestung | Siemens Energy | Grid Technologies revenue (11,305 EUR m) and orders (21,423 EUR m) |
| netzausruestung | ABB | Electrification revenues (17,357 USD m, PDF 35); Electrification order backlog (9,438 USD m, PDF 30) |
| netzausruestung | NKT | revenue (3,565 EUR m) |
| rechenzentrumskuehlung | Munters | Data Center Technologies net sales (5,906 SEK m); organic order intake growth (+247 %); DCT order intake (13,889 SEK m); group net sales (14,712 SEK m, five-year table, PDF 7) |
| rechenzentrumskuehlung | Daikin Industries | net sales fiscal 2024 (4,752.3 JPY bn) |
| halbleiterausruestung | ASML | total net sales (32,667.3 EUR m); net system sales (24,474.3 EUR m), both PDF 6 of the extract |
| halbleiterausruestung | Tokyo Electron / KLA / Lam Research | net sales FY2025 (2,431.5 JPY bn); total revenues (12,156.162 USD m); revenue (18,435.591 USD m) |
| windturbinen_zulieferer | Vestas | revenue (18,822 EUR m); combined order backlog (71.9 EUR bn) |
| windturbinen_zulieferer | Nordex | sales (7,553.5 EUR m); installations (7,663 MW) |
| windturbinen_zulieferer | Siemens Energy | Siemens Gamesa revenue (10,375 EUR m) |
| ladeinfrastruktur | Kempower | revenue (251.3 EUR m); order intake (303.5 EUR m); order backlog (141.3 EUR m) |
| ladeinfrastruktur | Fastned | operational stations (406); Q4 revenues related to charging (38.1 EUR m, Q4 only) |

## Known weak spots (for the review)

- Netzspeicher has facts from only two companies (Tesla, BYD); Fluence, Eos and the cell makers publish their reports only as HTML or behind blocked downloads. Rechenzentrumskühlung rests on Munters plus one Daikin figure (Vertiv and Schneider have no PDF facts yet).
- Heat pumps and data-centre cooling: no company reports "heat pump revenue" or "cooling revenue" as one number, so the facts are segment or group figures of heat-pump and cooling suppliers. The BYD number is group revenue.
- Halbleiterausrüstung and Windturbinen-Zulieferer have no exact catalog theme; "Semiconductors" and "Onshore wind" are the closest.
- The Fastned revenue figure is for Q4 only (trading update), not the full year.
- NIBE is in `core` but has no fact; its report was not retrievable here.
- Three downloaded PDFs (Daikin, NKT, Lam) have no recorded direct URL; the table names the site they came from.
