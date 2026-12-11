# Eviction records

Free eviction data (phase 1: no login, no records request, no payment), surveyed 2026-12-11.
Eviction records are **property context**: which buildings have landlord-tenant cases, when,
who brought them (the plaintiff, usually the owner or its manager) and, where published, the
outcome and the judgment amount. They are never a claim against the tenant and are never used
for tenant screening, housing, credit, insurance or employment decisions (FCRA; CLAUDE.md
"Scoring").

## How they are stored

- One instrument per case, notice or writ, through the generic lien loader
  (`src/equity/adapters/liens.py`, one YAML per source in `config/liens/`). Debt kind
  `eviction` (`config/debt_kinds.yaml`: legal form `court_case`, attaches to the property),
  defined in `docs/definitions.md`.
- **Tenants are not stored.** Each config fetches only the listed fields (`select`). Layers
  that publish defendant names, email or phone (Phoenix) or occupant names (Sacramento) have
  those fields left out, so they never reach the raw source record. No eviction source has
  a `debtor` party. The plaintiff (landlord or its company) is the `creditor` party, as in the
  Harris County JP judgments.
- **The premises.** Where no parcel id is published, the property address goes in the
  instrument's `legal_desc_raw` and a normalized address row (config `property_address`), for
  a later address join to parcels, as `us.hud.fha_reo` does. San Francisco publishes a block
  ('700 Block Of Post Street'), kept as text only. The premises fields are pseudonymized in
  recorded fixtures.
- **Outcome facts**, copied as published (`instrument_fact`): `hearing_status` (case status),
  `hearing_result` (judgment for, or the disposition), `compliance_status` (the Sheriff's
  status of a warrant or writ). The judgment amount is the instrument amount; a 0.00 printed
  before judgment is stored as no amount (`zero_amount_is_blank`).
- None of these sources reads a match run (only `ny.nyc.evictions`, which names no party, is
  in the NY run). `tests/adapters/test_evictions.py` checks the tenant rules for every
  eviction source.
- Area aggregates (filings per tract, ZIP or county) are **not loaded**: the schema has no
  area-level fact table, and adding one needs a migration (see Follow-ups).

The Harris County JP "Judgments Entered" extract (`tx.harris.jp.civil_judgments`) already
includes eviction judgments; it is a money-judgment source (debt kind `court_judgment`) and
names both parties, as any judgment debtor is named.

## Loaded

Rows on 2026-12-11 are the layer's or dataset's own count. The live sample is one partition
fetched and normalized on 2026-12-11 (instruments; addresses; parties).

| source_id | Place | Publisher, record | Rows | Dates | Live sample | Parties, premises, outcome |
|---|---|---|---|---|---|---|
| `ny.nyc.evictions` (existing) | New York City | NYC DOI, marshals' executed evictions | 137,618+ | 2017- | (existing) | none; BBL parcel link |
| `ca.los_angeles.lahd_eviction_notices` (existing; now labeled `eviction`) | Los Angeles | LAHD, eviction notices filed with the city | 332,780 | 2019- | (existing) | none; APN parcel link |
| `az.phoenix.eviction_filings` | Phoenix, AZ | City of Phoenix HSD, Maricopa County Justice Courts filings in city limits (rolling report, polled in append mode) | 5,492 | 2026-01-02 to 2026-02-27 | whole layer: 5,492 cases; 6,523 addresses; 5,492 plaintiffs; 3,279 with a judgment amount | plaintiff + address; premises; status, judgment for, monetary judgment |
| `ca.san_francisco.eviction_notices` | San Francisco | SF Rent Board, notices of termination filed under Admin. Code 37.9(c) (PDDL) | 49,473 | 1997-01-02 to 2026-12-08 | 2025: 1,520 notices (508 non-payment, 369 nuisance, 301 breach, 97 owner move-in) | none; block-level address (text only); reasons in `doc_type_raw` |
| `md.baltimore_city.sheriff_evictions` | Baltimore City, MD | Baltimore City Sheriff, warrants of restitution received (not updated since 2024-10) | 40,911 (98 with no issue date are skipped) | 2022-08 to 2024-10 | 2023: 13,036 warrants; 13,036 addresses; 1,424 landlords named | landlord (2,900 rows name one); premises; Sheriff status |
| `az.pima.eviction_cases` | Pima County, AZ | Pima County GIS, justice court eviction cases (one-time extract) | 47,283 | 2020-05-20 to 2025-08-14 | 2024: 11,452 cases | none; premises; complaint type |
| `tx.bell.eviction_cases` | Bell County, TX | Bell County, justice court eviction cases (not updated since 2021) | 10,726 | 2019-01-03 to 2021-10-18 | 2020: 3,162 cases | none; premises (city on 767) |
| `mo.st_louis_county.eviction_cases` | St. Louis County, MO (Spanish Lake area) | St. Louis County planning, 21st Circuit associate-circuit landlord cases | 2,370 | 2023-01 to 2026 | 2024: 931 cases; 918 plaintiffs | plaintiff + address; premises; disposition |
| `ca.sacramento.writs_of_possession` | Sacramento County, CA | Sacramento County (Epidemiology), Sheriff writs of possession served (2024 extract) | 2,225 rows, 2,023 writs | 2024-01-03 to 2024-12-30 | 2024: 2,023 writs | none; premises; status (all SERVED) |

Terms: each config's `terms` block (licence, robots.txt, date read). All are public, free,
keyless; none states a resale or redistribution limit.

## Candidates not loaded

| Candidate | What it is | Why not |
|---|---|---|
| District Court of Maryland eviction case data (opendata.maryland.gov `mvqb-b4hf`, 835,075 rows) | statewide case events (warrant of restitution, evicted date), county, tenant city and ZIP | No street address, parcel or party: nothing ties a case to a property. Already listed in blocked-alternatives.md |
| Shelby County TN General Sessions eviction cases (Data Midsouth `eviction-court-cases-shelby-county`, 271,472 cases 2016-2026, public domain) | property address, first-named plaintiff, outcome flags | robots.txt disallows `/api/` and `/explore/download` for all agents: not used. Ask Data Midsouth for permission (phase 2) |
| DC Office of the Tenant Advocate scheduled evictions (ota.dc.gov, PDF lists) | case number, premises, quadrant, scheduled date; no names | Free and allowed, but three PDF layouts in three files (different headers, a ZIP column in one): needs a small parser. Follow-up |
| Maricopa County Justice Courts bulk data | all filings and terminations countywide | Paid ($33/month) with a Data Dissemination Agreement and certificate of insurance (phase 3). The Phoenix layer is the free subset |
| virginiacourtdata.org | bulk General District and Circuit court cases (includes unlawful detainers) | Download needs a sign-in (phase 2); a private republish, last updated 2025-04 |
| Franklin County OH Municipal Court eviction CSVs | case-level filings | robots.txt disallows `/storage/shared/*` (blocked-alternatives.md) |
| NC AOC eviction extract | statewide | Paid ($2,839 plus setup and bond; judgment-sources.md) |
| MD Judiciary Case Search, other court search portals | case-level | Search portals (phase 2: scraping) |
| Eviction Lab Eviction Tracking System and county/tract files | weekly and monthly filing counts by city, tract, ZIP | Aggregates (no area-fact table); no licence stated for downloads; evictionlab.org answers this project's client with a CloudFront 403 (not worked around) |
| LSC Civil Court Data Initiative (civilcourtdata.lsc.gov; Zenodo mirror CC0) | county-by-month eviction filing counts | Aggregate; CC0, a good first source once an area-fact table exists |
| Aggregate open-data layers: CT weekly evictions by tract (`j5dt-tcp7`), Fulton County GA monthly filings and final status (`cbu2-qs5w`, `t3gx-5dg6`), Texas OCA landlord/tenant caseload (`8qme-eqs9`, `t2fh-6f7n`), Ramsey County MN (`t2iu-dyri`), Oakland rates (`it5w-25xq`), Milwaukee notices by tract, Phoenix by tract/ZIP/council district, Tucson and Pima by tract, Long Beach unlawful detainers by tract, Leon County FL monthly, Monroe County IN by tract, MassGIS towns (Jan-Jun 2025), Pittsburgh by ZIP | counts per area | Aggregates: need an area-level fact table (follow-up) |
| South Bend IN eviction points (`NEW_Evictions_2019_2024`, 16,045 cases) | case number, filing date, census tract | Located to a tract only: no property link |
| San Diego County Sheriff evictions (UCSD layers 2018-2024, about 2,900 a year) | Sheriff file number, date, status, address | A university republish of Sheriff records, no terms stated; candidate once its provenance is confirmed |
| Franklin County OH "Top 75 Eviction Properties 2025", Harris County CSD "Top 30 Evicting Properties" | per-property filing counts with the owner | Compiled rankings (a count per building for one year), not records; no place to store a count |
| Racine County WI "Evictions Granted" (66 cases, 2023) | captions with tenant names | Tiny and stale; captions name tenants |
| Kansas City Hickman Mills, ASU Maricopa, UGA, other analyst layers | geocoder output of court data | Working copies made for one analysis, not a published record series |
| Montgomery County MD landlord-tenant disputes (`a7k3-gmfn`) | complaints to the county's landlord-tenant office | Not court cases; city and ZIP only |
| Housing Data Coalition OCA collective (NYC Housing Court) | case-level | Restricted to coalition members (agreement) |

## Follow-ups

1. **Area-level fact table** (a migration, V0039 or later once V0036-V0038 land): then load
   the aggregates above (LSC CC0 county-months first; CT, Fulton, Texas OCA, Phoenix tract
   and ZIP layers).
2. **Address join**: the premises address rows (and `us.hud.fha_reo`'s) wait for a
   deterministic address-to-parcel join in the cross-linking session.
3. **DC OTA scheduled evictions**: a PDF parser for the three layouts.
4. **Phase 2**: Data Midsouth (ask permission past robots.txt), virginiacourtdata.org
   (sign-in), court search portals (MD Case Search, county JP portals).
5. **Phase 3**: Maricopa County Justice Courts bulk subscription; NC AOC extract.
