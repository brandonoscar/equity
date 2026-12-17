# Vendor platforms: which ones one adapter can load

Most county recorders and many clerks publish through a handful of vendors, so one generic
adapter plus a YAML config per county is the way to scale. This page records, per vendor, how
many counties the county coverage survey (`config/county_record_sources/<ST>.yaml` on the
`claude/bold-ritchie-anlm7o` branch, also the "County records coverage" artifact) lists with a
free search on it, and whether the owner's access rulings
([access-rulings.md](access-rulings.md)) let a loader use it.

Checked 2026-12-15 from this container with plain HTTP (user agent
`equity-records-bot/0.1`, 2 s or more between requests): robots.txt, the terms or disclaimer
text, CAPTCHA and bot-wall markers, whether a login is needed, and whether the search takes a
recording date (or a document type) with no name, which is what makes a bulk load possible.
Raw probe responses were kept out of the repository (they hold real names).

## Verdicts

| Platform | Counties in the survey | Verdict | Why |
|---|---|---|---|
| Tyler Self-Service (`*.tylerhost.net/web/`) | 85 | **Built**, 12 + 11 + 10 counties | Disclaimer click-through, then a search by recording date. Of the 73 not first configured: 32 put a CAPTCHA on the disclaimer, 13 offer no public land-records search (menu has only marriage or vital records), 7 did not answer, 2 are Virginia (held, below) and 21 passed. All 21 are configured: 11 in Texas, and Yuma AZ, Montrose CO, Ada, Blaine, Teton and Valley ID, Wexford MI, Orleans NY, Garfield and Lincoln WA, whose lien directions are neutral until sampled (below). Garfield's result rows print the parties' names where the document type goes: its config reads them with `row_layout: parties_heading` (below). |
| LandmarkWeb, AcclaimWeb, RecorderWorks, NewVision BrowserView | 22, 21, 5, 1 | Built (`landmarkweb.py`, `acclaim.py`, `recorderworks.py`, `newvision_browserview.py`) | More counties can be added per config; not surveyed again here. |
| Nebraska Deeds Online (MIPS, `nebraskadeedsonline.us`) | 61 (NE) | **Built** (`ne.<county>.recorder_index`) | No robots.txt (404), no login, no CAPTCHA or CDN. A date-range search with every type box ticked and no name returns the window's instruments, 20 a page: number, filing date, legal, grantor and grantee columns, type code; a detail page adds remarks (e.g. a reconveyance citing its deed of trust, not read). Each county's codes and names come from its own type list (`equity.adapters.nebraska_deeds_scaffold`). Tax lien notices name only the taxpayer. Its footer reads "Copyright 2009 MIPS Inc. All rights reserved": not a bar under the 2026-12-15 ruling. |
| USLandRecords / Neumo i2 (`i2*.uslandrecords.com`) | 29 | **Not built**: challenge served | The 2026-12-17 ruling allows the Cloudflare Bot Management cookies only while no challenge is served. Re-probed 2026-12-17 (one request each to five hosts: RI, Gloucester NJ, Kent DE, Bandera and Upton TX): every search page answered HTTP 403 with a Cloudflare "Just a moment..." challenge, and robots.txt is now Cloudflare's managed file, which disallows ClaudeBot and other named crawlers. Stopped and raised (access-rulings.md); no adapter. Before the challenge: date search with no name (100 rows a page), names one request per document. Nassau NY's terms ban "automated data search and programs" (out under any ruling); TexasLandRecords.com's terms ("by any means other than through the interface") are an open question for the Texas hosts. |
| Compiled Technologies IDX (OH, WV) | 53 counties (52 probed 2026-12-17; Gallia OH not, per the ruling) | **Built**, 37 counties (`compiled_idx.py`: 3 OH, 34 WV) | Under the 2026-12-17 ruling the adapter posts one fixed session id, the SHA-256 of the project's declared user agent, to `Default.aspx/setsession` (never a browser fingerprint, never rotated). Then a date-range search with no name (two DevExpress callbacks) and, on 23 hosts, the Excel export of every row; 14 older builds export only PDF, so the adapter reads their results grid instead (`results: grid`), 100 rows a page, turning pages with the grid's own "next page" callback (checked 2026-12-17: 1,371 of 1,371 rows over five days in Tyler WV). One row per party pair (CREDITOR/DEBTOR, GRANTOR/GRANTEE). robots.txt is 404 on the built hosts and none shows terms; compiled-technologies.com has no terms page. Vital, family, guardianship, criminal and Medicaid types are excluded. Left out (16): robots.txt disallows the search (Barbour, Calhoun, McDowell, Morgan, Upshur, Wyoming WV), login (Hampshire, Kanawha, Mercer, Raleigh WV), paid subscription (Berkeley WV), no date-range search (Monroe, Wetzel WV; Harrison and Monongalia WV, reCAPTCHA slider), Cloudflare (Gallia OH). |
| Fidlar AVA / Direct Search | 76 rows (~70 counties) | **Out** | Every search sends a reCAPTCHA v3 token (`FidlarCaptchaSolution` header); the vendor's FAQ says the CAPTCHA is "to prevent data mining". |
| GovOS / Kofile PublicSearch (`*.publicsearch.us`) | 116 rows | **Out** | robots.txt disallows `/` and names Claude crawlers; the search answers 403 with a challenge. |
| OKCountyRecords (KellPro) | 66 (OK) | **Out** | Home page answers 403 with a challenge page. |
| Kofile CountyFusion | 63 rows | **Out** | Search is behind a guest login. |
| Cott Systems | 47 rows | **Out** | "Sign in as Guest" plus reCAPTCHA. |
| SearchIQS | 52 rows | **Out** | "Search as Guest" session. |
| Courthouse Computer Systems (NC, OH, SC) | 34 | **Out** | Cloudflare challenge. |
| Ingenuity probate (AL) | 50 | **Out** | Site terms prohibit bots, scrapers and other automated tools. |
| LGS Online, MyFloridaCounty, Landex, iDocMarket | 32, 22, 30, 20 | **Out** | robots.txt disallows `/`. |
| GMD Solutions (IA) | 9 | **Out** | robots.txt disallows `/drupal/BasicShell` (the search), citing crawler load. |
| SCLandRecords (Avenu Insights) | 12 (SC) | **Out** | Account login, and the login page bans data mining, robots and spiders. |
| Civitek Florida OCRS (clerk case search) | 31 (FL) | **Out** | Cloudflare Turnstile on the search page; the person search also needs a name. |
| Judici (IL circuit clerks) | 82 (IL) | **Out** | The case search sits under `/courts/cases/`, which robots.txt disallows. Judici sells a "Civil Dispositions" subscription (judgments by period, with amounts): a paid, phase 3 route. |
| Tyler Self-Service, Virginia circuit clerks | 3 | Owner's call | Hanover, Rockingham and Harrisonburg pass every technical check, but Rockingham's disclaimer cites Va. Code 17.1-293: data "is not to be sold or posted on any other website or in any way redistributed to any third party". |

## Adding a Compiled Technologies IDX county

`uv run python -m equity.adapters.compiled_idx_scaffold --county <fips> <Name> <base URL>
--samples <dir> --write` checks robots.txt, refuses a login page, a challenge or a host with no
"Date Range" search, reads the type list, and samples three weekdays (counts only: org or
person per side, never names) to set each type's party directions; a type whose direction the
pooled samples do not show stays other/other, and anything unclear loads as OTHER. A host whose
Results menu offers only a PDF export is written with `results: grid` (the results grid,
paged). Then
wire it in `config/sources.yaml`, `config/debt_kinds.yaml` and `config/refresh.yaml`, record its
fixture (`uv run python -m equity.adapters.record <source_id> day=2026-11-02 limit=1`) and
regenerate `docs/gaps.md`, `docs/coverage_by_county.md` and `docs/categories.md`. No
`judgment_filings.yaml` entry for OH or WV until the owner rules on judgment liens there.

## Adding a Tyler Self-Service county

`uv run python -m equity.adapters.tyler_scaffold --state TX --county <Name> --fips <5 digits>
--url <any URL on the county's tylerhost site>` reads the site (robots.txt, disclaimer, menu,
search forms, the form's document type list), stops on a CAPTCHA, robots rule or terms clause,
prints the disclaimer, and drafts the config: each type is mapped by its description from the
reviewed configs, then by fixed patterns, else OTHER. Read the printed disclaimer, then run it
again with `--read-terms --write`. Then wire the source in `config/sources.yaml`,
`config/debt_kinds.yaml`, `config/judgment_filings.yaml` (Texas abstracts) and
`src/equity/gaps.py`, record its fixture
(`uv run python -m equity.adapters.record <source_id> day=2025-06-02 limit=1`), and regenerate
`docs/coverage.md` and `docs/gaps.md`.

Outside Texas the draft learns only from the Texas configs and keeps no direction Texas alone
showed: a creditor side comes only from the United States' name, and judgments, abstracts (a
transcript of judgment included), state and local liens and any release that names no mortgage
or deed of trust are other/other. Which recorded documents are judgment liens in that state is
left open: no `judgment_filings.yaml` entry until the owner settles it.

A county whose result rows read "number • grantors • grantees", with no type column (Garfield
WA), takes `row_layout: parties_heading`. The adapter then reads each row's type from its
document page (one more request a row), and puts a heading with one group of names, which
could be either side, to the search form's Grantor and then Grantee name field for the same
day; neither listing the row keeps the names with role other and a `party_side_unknown` issue.
Before setting it, check the side order on a few rows with those two fields. The fixture
recorder refuses any row whose heading names no configured type, so a county laid out this way
and missed is never written as a fixture.
