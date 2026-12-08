# Gold answers for the 8 dev cases (slice A2)

`cases.jsonl` holds the eval cases for AC-1: one line per theme. Everything in it is an **AI draft** that
Steffen reviews; nothing was taken from a vendor database, only from the public reports listed below.

## How to read a case

| Key | Meaning |
|---|---|
| `catalog_theme` | Closest theme name in `backend/arp/domains/rd_lab/data/catalog_seed.csv`. Where the catalog has no exact theme: Wärmepumpen = "Heat pump installation", Rechenzentrumskühlung = "Data Centers and Digital Real Estate", Halbleiterausrüstung = "Semiconductors" (the equipment makers are a subset), Windturbinen-Zulieferer = "Wind Energy". |
| `core` | Listed companies with a dedicated product line or business unit for the theme. The agent should find them (`recall`) and grade them `pure_play` or `significant`. |
| `edge` | Companies with only a minor share in the theme. The agent should grade them `minor`. |
| `exclude` | Companies that look related (operators, customers, peers outside the theme) but do not belong. Any hit counts in `excluded_hits`. |
| `top10` | Ten `core` companies, ranked by judgement of theme exposure, best first. The eval compares this order with the rating bands. |
| `facts` | Five reported numbers per case, each with company, value, unit, document and page. |

Judgement calls are marked below so Steffen can overrule them quickly: where only few listed pure plays exist
(Elektrolyseure) `core` includes groups with a dedicated electrolyser product line (Siemens Energy, Cummins,
Bloom Energy, Sungrow, LONGi, Asahi Kasei). Some names may be missing from the ledger (small caps, China A shares,
Pod Point and TPI Composites are in or near a takeover or restructuring); the eval counts them as not found.

## Page convention

`page` is the page a reader sees: the **printed page number** for SEC filings (10-K), the **PDF page number
(1-based)** for annual reports published as PDF. The ASML extract keeps the printed page numbers of the full report
(53 and 54). Values are as reported, in the unit given (`m` = million, `bn` = billion).
Fiscal year = the latest full year available on 2026-12-08 at the time of drafting (FY2025, ChargePoint FY2026 ending January 2026).
All 40 values were read from the downloaded documents and checked again against the stated page by a script.

## Documents

| `doc` | URL |
|---|---|
| Tesla 10-K FY2025 | https://www.sec.gov/Archives/edgar/data/1318605/000162828026003952/tsla-20251231.htm |
| Fluence Energy 10-K FY2025 (Sep 2025) | https://www.sec.gov/Archives/edgar/data/1868941/000186894125000081/flnc-20250930.htm |
| Eos Energy Enterprises 10-K FY2025 | https://www.sec.gov/Archives/edgar/data/1805077/000162828026011961/eose-20251231.htm |
| Nel ASA Annual Report 2025 | https://mb.cision.com/Main/115/4313005/3952679.pdf |
| Plug Power 10-K FY2025 | https://www.sec.gov/Archives/edgar/data/1093691/000110465926022286/plug-20251231x10k.htm |
| thyssenkrupp nucera Financial figures FY2024/25 | https://files.thyssenkrupp-nucera.com/tknucera-typo3/Dateien/Newsroom/Blog/2025/12-December/thyssenkrupp-nucera_Q4_Financial-figures-2024_2025_17.12.2025.pdf (2-page results table, published 17 Dec 2025; the full annual report was not downloadable) |
| Ariston Group Annual Report 2025 | https://www.aristongroup.com/content/dam/aristongroup/downloads/corporate-publications/Ariston%20Group_Annual%20Report%202025.pdf |
| Carrier Global 10-K FY2025 | https://www.sec.gov/Archives/edgar/data/1783180/000178318026000008/carr-20251231.htm |
| Lennox International 10-K FY2025 | https://www.sec.gov/Archives/edgar/data/1069202/000106920226000028/lii-20251231.htm |
| Siemens Energy Annual Report FY2025 | https://assets.siemens-energy.com/dam/bc8e1e25-ab7c-4d55-aaf0-b3d100c2dd05/HV2026_Siemens_Energy_Annual_Report_2025-pdf_Original%20file.pdf (page 18 = table 2.4.1 Orders and Revenue) |
| Hubbell 10-K FY2025 | https://www.sec.gov/Archives/edgar/data/48898/000162828026007500/hubb-20251231.htm |
| Quanta Services 10-K FY2025 | https://www.sec.gov/Archives/edgar/data/1050915/000105091526000006/pwr-20251231.htm |
| Eaton 10-K FY2025 | https://www.sec.gov/Archives/edgar/data/1551182/000155118226000007/etn-20251231.htm |
| Vertiv 10-K FY2025 | https://www.sec.gov/Archives/edgar/data/1674101/000167410126000008/vrt-20251231.htm |
| Munters Annual and Sustainability Report 2025 | https://www.munters.com/globalassets/story-page-import-images/munters-annual-and-sustainability-report-20252.pdf |
| ASML Annual Report 2025 (US GAAP), Financial performance extract | https://ourbrand.asml.com/m/419103cb23dfeaa4/original/asml-2025-annual-report-financial-performance-section.pdf (printed pages 53 and 54) |
| Applied Materials 10-K FY2025 (Oct 2025) | https://www.sec.gov/Archives/edgar/data/6951/000162828025056742/amat-20251026.htm |
| Lam Research 10-K FY2025 (Jun 2025) | https://www.sec.gov/Archives/edgar/data/707549/000070754925000075/lrcx-20250629.htm |
| KLA 10-K FY2025 (Jun 2025) | https://www.sec.gov/Archives/edgar/data/319201/000031920125000024/klac-20250630.htm |
| Vestas Annual Report 2025 | https://www.vestas.com/content/dam/vestas-com/global/en/investor/reports-and-presentations/financial/2025/fy-2025/Vestas%20Annual%20Report%202025.pdf.coredownload.inline.pdf |
| Nordex Integrated Annual Report 2025 | https://www.nordex-online.com/wp-content/uploads/sites/2/2026/02/Annual-Integrated-Report-2025_ENG.pdf |
| ChargePoint 10-K FY2026 (Jan 2026) | https://www.sec.gov/Archives/edgar/data/1777393/000177739326000013/chpt-20260131.htm |
| EVgo 10-K FY2025 | https://www.sec.gov/Archives/edgar/data/1821159/000110465926024827/evgo-20251231x10k.htm |
| Kempower Annual Report 2025 | https://investors.kempower.com/wp-content/uploads/sites/2/2026/03/annual_report_2025.pdf |

## What each fact is

| Case | Company | Number |
|---|---|---|
| netzspeicher | Tesla | storage deployed 2025 (46.7 GWh); Energy generation and storage segment revenue (12,771 USD m) |
| netzspeicher | Fluence Energy | deployed GWh (17.8); total revenue (2,262.83 USD m) |
| netzspeicher | Eos Energy Enterprises | revenue (114.2 USD m) |
| elektrolyseure | Nel ASA | revenue (963 NOK m); order backlog end 2025 (1,319 NOK m) |
| elektrolyseure | Plug Power | total net revenue (709.919 USD m) |
| elektrolyseure | thyssenkrupp nucera | sales FY2024/25 (845 EUR m); green hydrogen segment sales (459 EUR m) |
| waermepumpen | Ariston | net revenue (2,707.1 EUR m); Thermal Comfort revenue (2,522.8 EUR m) |
| waermepumpen | Carrier Global | Climate Solutions Europe net sales (5,044 USD m) |
| waermepumpen | Lennox International | Home Comfort Solutions net sales (3,343.4 USD m); total net sales (5,195.3 USD m) |
| netzausruestung | Siemens Energy | Grid Technologies revenue (11,305 EUR m) and orders (21,423 EUR m) |
| netzausruestung | Hubbell | Utility Solutions net sales (3,672.3 USD m) |
| netzausruestung | Quanta Services | backlog (43.98 USD bn) |
| netzausruestung | Eaton | Electrical Americas net sales (13,276 USD m) |
| rechenzentrumskuehlung | Vertiv | net sales (10,229.9 USD m); backlog (15.0 USD bn); Americas net sales (6,386.3 USD m) |
| rechenzentrumskuehlung | Munters | Data Center Technologies net sales (5,906 SEK m); organic order intake growth (+247 %) |
| halbleiterausruestung | ASML | total net sales (32,667.3 EUR m); net system sales (24,474.3 EUR m) |
| halbleiterausruestung | Applied Materials / Lam Research / KLA | net revenue or revenues of the fiscal year |
| windturbinen_zulieferer | Vestas | revenue (18,822 EUR m); combined order backlog (71.9 EUR bn) |
| windturbinen_zulieferer | Nordex | sales (7,553.5 EUR m); installations (7,663 MW) |
| windturbinen_zulieferer | Siemens Energy | Siemens Gamesa revenue (10,375 EUR m) |
| ladeinfrastruktur | ChargePoint | total revenue (411.224 USD m); Subscriptions revenue (162.387 USD m) |
| ladeinfrastruktur | EVgo | total revenue (384.1 USD m) |
| ladeinfrastruktur | Kempower | revenue (251.3 EUR m); order intake (303.5 EUR m) |

## Known weak spots (for the review)

- Heat pumps and data-centre cooling: no company reports "heat pump revenue" or "cooling revenue" as one number, so the facts are segment or group figures of heat-pump and cooling suppliers.
- Windturbinen-Zulieferer: the question wording includes turbine makers because most listed suppliers do not report wind figures separately. TPI Composites (blade supplier) is in `core` but has no fact: its FY2025 10-K is in Chapter 11 and its sales figure could not be located reliably.
- NIBE, Daikin and Tokyo Electron are in `core` but have no fact; their annual reports were not retrievable here.
