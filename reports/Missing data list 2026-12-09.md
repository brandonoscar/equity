# Missing data list (2026-12-09)

Plain list of what the lake does not have, what was added today, and what is left. Sources:
`docs/gaps.md`, `docs/categories.md`, `uv run python -m equity.lake_gaps` (run today against the
bucket), `research_notes/Court judgment survey/summary.md` (2026-12-07).

## 1. Court money judgments: confirmed (for Trey)

- **Free private court judgments exist in bulk in only 3 states: FL (Hillsborough, Citrus,
  Hernando, Putnam, Duval and Palm Beach writs), TX (Harris JP and District) and IA (Polk sheriff
  writs).** The 12/07 survey checked all 48 other jurisdictions: every statewide court portal is
  behind a CAPTCHA, login, bot wall, robots rule, or a court rule that bars bulk use. Bulk is sold.
- **New today: Utah County, UT** (Provo, ~700k people). Its recorder publishes every recorded
  default judgment, judgment lien, federal and state tax lien, deed of trust (with amount and
  parcel) and release, free, back to 1979. Another session merged `ut.utah.recorder_index` for
  it first; the duplicate built here was dropped. Brandon set its `first_day` to 2014-01-01
  on 2026-12-10 (Utah's 8-year judgment life plus renewals). That makes
  **4 states with private judgments**.
- Judgments of other kinds already loaded: recorded judgment liens (NYC ACRIS, CT, FL recorders),
  government judgments (NYC OATH, Chicago DOAH, Detroit blight, New Orleans, NJ labor), federal
  civil judgments (FJC, national). The money-judgments category now covers **11 states + federal**.
- What would add more states is no longer free data. It is one of:
  - **Owner decisions on free-but-gray sources** (phase 2): PA UJS portal MDJ dockets by date;
    CO hearing calendar CSV; OR OSSA feed; WI Waukesha sheriff list ("noncommercial"); AR OPAD
    API (AO 19); Broward FL official-records SFTP (shared public login).
  - **Records requests** (phase 2): FL clerks (Ch. 119), TX county clerks' abstract-of-judgment
    indexes (Prop. Code 52.004), CA superior-court civil indexes (Santa Clara sells one cheaply).
  - **Paid statewide feeds** (phase 3, cheapest first): SD $2,500/yr; ND $4,200/yr; OR $29/mo
    add-on; MN ~$750 + $150/mo; MD $2,775 + $500/mo; WI $12,500/yr.

## 2. Built but never loaded: 137 sources (fixed today)

The 6-hourly lake loader only built parcels, liens and match-run sources. Everything else that
was configured sat unloaded: deed and sale files (OH Franklin, Cuyahoga, Stark, Clermont; NV
Clark; MN Minneapolis; WA Benton, Clark, Grant; CO Weld; FL DOR statewide sales), unclaimed
property (TX, OK, CA SCO, NJ, MO, OH...), licences, and federal registries (**EIA-860 power
plants and owners**, SBA 7(a)/504 and PPP loans, MSHA mine penalties, SEC, OFAC, FDIC, IRS 990,
CMS, FMCSA, USAspending). The loader now builds them (commit 3476a28, on this branch; takes
effect once merged to main). Built by hand today and in the lake: see section 6.

Still failing every 6 hours (configs need fixing, not new data):
- `de.revenue.top_delinquent_*`: the file names changed (`PIT_List_2nd_Quarter_2026.pdf`);
  the link pattern is fixed, but the new PDF's text layout gives 0 rows in the project's PDF
  reader. To do: parser fix.
- `co.saguache.tax_lien_sale`: the ArcGIS item was removed ("Item does not exist").

## 3. Layers missing by state

| Layer | Have | Missing |
|---|---|---|
| Parcel owner names | 51 states, 31 statewide | **CA** (no county publishes owners), **NJ** (redacted by Daniel's Law), **OH** 72 of 88 counties (statewide layer has placeholders), thin county coverage in GA 14/159, KY 4/120, KS 5/105, MO 6/115, IA 9/99, IL 10/102, OK 3/77, LA 7/64, SD 6/66, MI 12/83, PA 14/67, VA 23/133, NV 3/17 |
| Recorded mortgages and releases | 16 states, none statewide | everywhere else: **equity is gross** (open mortgages can't be netted) in ~35 states |
| Debt lists of any kind | 44 states | HI, ME, MT, ND, NH, RI, WY |
| Private court judgments | FL, TX, IA, UT | 47 (see section 1) |
| Business registry (officers, LLC ties) | CO, CT, DC, IA, NY, OR, PA, RI | 43; FL Sunbiz is the big free one (needs the shared SFTP login: owner OK) |
| Homestead flag | 15 states | 36 (equity protected by homestead is counted as reachable) |
| Statute of limitations / judgment life | `config/sol.yaml` all null | every state: no judgment is flagged expired or near expiry |
| Mechanic's liens | none | category has no source |
| Patents and trademarks | adapters exist | files must be saved by hand from data.uspto.gov |
| Death / probate | Cook IL medical examiner lists; Utah County affidavits of death and heirship (new) | no free national source (SSA DMF is restricted) |

## 4. Location and infrastructure layers (power plants, data centers)

- **Loaded today:** EIA-860 (every US power plant of 1 MW+, its operator and its owners with
  addresses, 24,295 records).
- **Checked 2026-12-09, not loaded yet:**

  | Dataset | Free, no login | Terms | Rows | Owner / street / county / lat-lon |
  |---|---|---|---|---|
  | EIA-860M (planned and operating generators, monthly XLSX) | yes | public domain | 2,325 planned, 28,552 operating | owner yes / no / yes / yes |
  | EPA FRS national facility registry (1.37 GB zip) | yes | public domain (data licence) | 5.4M facilities | org file / yes / yes / yes (4.3M); its CONTACT file has personal names: leave out |
  | CDFI Opportunity Zones 2026 tract list (XLSX) | yes | no licence stated | 6,576 tracts | tract, county only |
  | FEMA flood zones (county zips) | yes | "acknowledgement appreciated" | 2,676 county packages | polygons; robots disallows the REST service and `?` links, not the direct zips |
  | PNNL data center atlas | GeoJSON copy only; official files need a CLI | ODbL (share-alike: owner decision) | 1,850 sites | operator on 1,199 / no / yes / yes |
  | LBNL interconnection queues | no: Cloudflare challenge | CC BY 4.0 | ~8,200 active projects | not confirmed |

  Best next build: EIA-860M (planned plants) and EPA FRS (every regulated facility, by
  operator, with coordinates).
- What these enable: "a parcel within N miles of a planned plant or data center whose owner has
  an open judgment or tax delinquency". The geometry joins need parcel centroids, which most
  parcel layers have.

## 5. Why the workflows feel like "top 5 in JV"

The data answers "is this debtor collectible", one lead at a time, ranked only against the
other leads the query returned. Three things are missing to say "top 5 in the NBA":

1. **A base rate.** For each state: how many judgments (or tax debts) exist, how many debtors
   own property, how many have equity. A lead's equity, debt size and stack can then be shown as
   a percentile of the whole population, not of the query. These are counts and percentiles
   (deterministic derived facts), stored with their definitions; the cut-offs stay in saved
   searches.
2. **Stacks across sources.** The strongest signals are coincidences: a default judgment plus a
   tax delinquency plus a notice of default on the same parcel; a judgment debtor who died
   (affidavit of death) with the parcel still in their name; a quitclaim to a relative within 90
   days of a judgment. Each piece exists for some states; a per-parcel and per-person count of
   independent distress facts, by kind and date, is the table to build next.
3. **Value catalysts.** Land near new infrastructure (section 4), rezonings, sales comps
   (FHFA HPI is loaded; deed prices exist in ~16 states).

## 6. Built today (lake)

| Source | What | Rows |
|---|---|---|
| `us.eia.form860` | power plants, utilities, owners | 24,295 records |
| `us.dol.msha_assessed_penalties` | mine safety penalties (named operators, amounts) | 37,796 |
| `fl.orange.tax_deed_sales` | Orange County FL tax deed sales | 53 |
| `oh.cuyahoga.parcel_sales` | Cuyahoga OH sales 2023-2026 | 137,843 |
| `oh.franklin.transfers_*` | Franklin OH transfers since the 1980s (3 files) | 2,034,846 |
| `oh.stark.property_sales` | Stark OH sales | 300,173 |
| `oh.clermont.property_sales` | Clermont OH sales 2026 | 63,309 |
| `nv.clark.property_sales` | Clark NV (Las Vegas) sales, 1999-2004 so far | 1,611,968 (local; resumes next build) |
| `fl.dor.sdf` | Florida statewide sales file (every county, on parcels) | 1,803,049 sales |
| `us.sba.7a_504_loans` | SBA 7(a) and 504 loans: borrowers, lenders, amounts | 2,207,386 loans |

Utah County note (test load with the dropped duplicate, deleted from the lake since): Nov 1-25
2026 held 5,020 instruments, 76 judgment liens, 30 federal tax liens, 93 statutory liens and
1,372 mortgages. The county adds parcel serials about a week after recording: 218 of 356
Dec 1-8 mortgages had none, all 1,372 November mortgages did. `ut.utah.recorder_index` now
reads a day only once it is 14 days old. About 4.5-5 minutes per weekday at one request a second:
back to 2014 is 3,367 weekdays, about 11 days of continuous fetching (the build
runs oldest day first, so 2026 lands last), back to 2005 about 19 days.
