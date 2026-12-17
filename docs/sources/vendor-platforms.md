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
| LandmarkWeb, AcclaimWeb, RecorderWorks, NewVision BrowserView | 22, 21, 5, 1 | **Built** (`landmarkweb.py`, `acclaim.py`, `recorderworks.py`, `newvision_browserview.py`): 8, 16, 4 and 2 counties registered | On 2026-12-17 the 41 survey counties on these platforms not yet built were checked. **18 built:** Okeechobee FL, Merrimack NH, Churchill and Elko NV (LandmarkWeb); Brevard and Highlands FL, Hudson NJ, Dauphin PA, Pickens SC, Nevada CA, Eagle and Grand CO, Chelan, Douglas and Pend Oreille WA (AcclaimWeb; Pend Oreille's form still says "Released through 09/29/2021" while later days are indexed, so its config sets `trust_released_through: false` and loads later rows as `index_unverified`); Modoc and Siskiyou CA (RecorderWorks); Osceola FL (BrowserView). **2 held** (`enabled: false`): Larimer CO (frequent-user agreement, skipped for now) and Contra Costa CA (county terms unread), see [access-rulings.md](access-rulings.md). **21 out:** Citrus FL and Clark WA (disclaimers ban high-volume or automated access and data mining); Douglas KS (live reCAPTCHA, plus a K.S.A. 45-220 certification); Marion FL (reCAPTCHA v3 after 5 searches); Polk FL (search fields RSA-encrypted in the browser, an open question); Pinal AZ and Baker FL (Cloudflare); Chaffee CO, Clay, Escambia and Monroe FL and Clarendon SC (robots.txt plus a challenge); Hancock ME (reCAPTCHA); San Diego CA and Lee FL (HTTP 403); Putnam OH (robots.txt disallows the search); Carson City NV (robots.txt unreachable, read as disallow); Lincoln NM and Mercer OH (port 8443, which this container's proxy cannot reach); Adams CO (TLS certificate does not verify); Ellis TX (the search answers HTTP 500). The last four are technical, not rulings: recheck them from another network. |
| Nebraska Deeds Online (MIPS, `nebraskadeedsonline.us`) | 61 (NE) | **Built** (`ne.<county>.recorder_index`) | No robots.txt (404), no login, no CAPTCHA or CDN. A date-range search with every type box ticked and no name returns the window's instruments, 20 a page: number, filing date, legal, grantor and grantee columns, type code; a detail page adds remarks (e.g. a reconveyance citing its deed of trust, not read). Each county's codes and names come from its own type list (`equity.adapters.nebraska_deeds_scaffold`). Tax lien notices name only the taxpayer. Its footer reads "Copyright 2009 MIPS Inc. All rights reserved": not a bar under the 2026-12-15 ruling. |
| USLandRecords / Neumo i2 (`i2*.uslandrecords.com`) | 29 | Owner's call | Date search with no name (all types, 100 rows a page) and no login, robots.txt 404. Every host sends Cloudflare Bot Management cookies and script (no challenge was served in 31 requests); the result list has no names, so names cost one request per document. Terms differ by office: Nassau NY bans "automated data search and programs" (out). TexasLandRecords.com is now only a portal to these i2 sites, and its own terms say not to access the service "by any means other than through the interface". |
| Compiled Technologies IDX (OH, WV) | 61 rows (~30 counties) | Owner's call | No robots.txt, login or terms on most hosts; a date-range search with no name works (one row per party pair, WV judgment rows carry amounts). Each page fingerprints the browser (FingerprintJS2) and posts the hash to `Default.aspx/setsession`: a loader would have to send an invented device id. Harrison and Monongalia WV sit behind a reCAPTCHA slider and Gallia OH behind Cloudflare (out). |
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
