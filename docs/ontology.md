# Ontology

The system's ontology is its schema: classes are tables, relations are edge tables, and every
assertion carries provenance and two clocks. It's national by construction: identifiers are
namespaced by FIPS code and court id, and every source is an adapter.

## Classes
| Class | Table | Identity |
|---|---|---|
| Name as printed (mention) | `party` | per source record; never merged |
| Real-world person / organization | `entity` | created only by an evidenced `entity_link` |
| Business registration | `business` | state + SOS id |
| Parcel | `parcel` | `<state+county FIPS>-<normalized local id>` (e.g. `54061-010001000100000000`) |
| Recorded instrument | `instrument` | `<FIPS>:<instrument number>` (or book/page) |
| Court case | `court_case` | `<court id>:<normalized case number>` (e.g. `wvnb:1:25-bk-00040`) |
| Judgment | `judgment` | case + sequence |
| Address | `address` | normalized key |

## Relations (edges)
| Relation | Table | Meaning |
|---|---|---|
| party —refers to→ entity | `entity_link` | rule id, score, evidence; or review queue |
| party —role→ business | `business_role` | member, manager, officer, registered agent |
| party —owns (dated)→ parcel | `ownership_period` | chain of title with valid_from/valid_to |
| party —listed owner→ parcel | `owner_snapshot` | snapshot source, first-observed date |
| parcel —located at→ point | `parcel_geometry` | WGS84 lon/lat per source, `location_method`, polygon WKB where kept |
| point —lies in→ flood hazard area | `flood_zone_point` | derived: FEMA zone, subtype, SFHA flag, BFE and FIRM panel of the NFHL polygon containing a parcel point or building centroid (rule `flood_zone.point_in_polygon`) |
| point —lies in→ census tract / HUD FMR area | `point_in_area` | derived: the `area_boundary` polygon (TIGER tract, HUD FMR area) containing a parcel point (rule `area.point_in_polygon`); join `area_fact` on (`geo_type`, `geoid`) |
| point —is near→ oil or gas well | `parcel_well_distance` | derived: meters from a parcel point to the nearest published well (and nearest orphaned or abandoned well) of one source in the parcel's county, and the wells inside the parcel polygon where one is kept (rule `well.nearest_in_county`) |
| mortgage —could be→ HMDA loan | `mortgage_loan_candidate` | derived: HMDA loans of the county, year, lender name key, amount interval and parcel tract of a recorded mortgage or deed of trust (rule `hmda.loan_candidate`); a candidate, never a fact |
| party —role→ instrument | `instrument_party` | grantor, grantee, borrower, lender, creditor, debtor… |
| instrument —encumbers→ parcel | `instrument_parcel` | with linkage method + evidence |
| instrument —releases/assigns/modifies→ instrument | `instrument_ref` | a release points at exactly one instrument |
| party —role→ case | `case_party` | plaintiff, defendant, debtor, trustee… |
| judgment —docketed as→ instrument | `judgment.lien_instrument_uid` | |
| parcel —tax status→ certificate | `tax_delinquency_snapshot`, `tax_bill`, `tax_sale_event` | |

## Every assertion carries
- **Provenance:** source, record key, URI, retrieval time, content hash → `source_record` → `fetch_log` → `source`.
- **Valid time:** recorded/filed/effective dates, or intervals.
- **Transaction time:** `ingested_at` / `superseded_at`, so "what did we know on date X" is a query.

## Coverage path to every US parcel
1. Statewide free sources (13 states with owner + value, see `phase0.md` §5): one adapter
   each, mostly an `ArcGISCountyAdapter` subclass or a bulk-file adapter.
2. Partial / owner-less states: statewide boundaries plus county adapters where needed.
3. County-by-county states: buy single counties only when a live file needs them
   ($200–$400 each), each as one adapter.
4. Before step 1 at scale: the set-based loader (see `phase2.md`).

## Claims, liens and clocks (V0025, from the buyer's answers 2026-12-01)
Facts (loaded from sources, with provenance and both clocks):
| Table | What it holds |
|---|---|
| `record_coverage` | per source, county and record class: years loaded, complete or not, last refresh. "No release found" counts only where releases were covered. |
| `judgment_obligor` | every party who owes a judgment, with role (principal, guarantor, co-defendant, spouse, successor) and liability (joint and several, several, partial, unknown) as printed. The debt counts once. Written by every loaded court source that emits judgments (docs/definitions.md) |
| `judgment_lien_filing` | each docketing, certified copy, abstract, certificate, renewal, revival, registration, assignment or satisfaction, by county, in court and in land records separately |
| `clock_event` | events that may toll or extend a judgment's clocks (renewal motions, stays, appeals, death, registration elsewhere) |
| `claim_holder` | who holds each claim, from when, how they got it, holder type, attorney of record |
| `judgment_detail` | entry method (default, consent, summary, trial), court level, service, appearance, vacate motions, appeals, commercial or consumer |
| `instrument_terms` | amount actual, estimated or unknown (and how), future-advance and open-end clauses, rate |
| `instrument_fact` | published status facts with no column of their own (hearing status and result, penalty, amount paid, compliance status, charge), one typed value each, copied from a named source field |
| `title_vesting` | how each owner held title over time (entireties, survivorship, in common, community, life estate, trust, company), shares only as stated |
| `value_estimate` | every value from every source, as given, with basis (assessed, appraised, estimate, sale price) |
| `building_footprint` | one building per row (V0036, `us.overture.buildings`): publisher id, county by centroid, datasets it comes from (some are publishers' machine-learning output), centroid, footprint area in m², height and floors where given, subtype and class as given. Not joined to parcels: no parcel geometry is loaded (docs/sources/building-footprints.md) |
| `flood_hazard_area`, `flood_map_panel` | FEMA National Flood Hazard Layer polygons (V0038, `us.fema.nfhl`): flood zone, subtype, SFHA flag, base flood elevation as FEMA gives them, and the FIRM panels with their effective dates (docs/sources/flood-zones.md) |
| `area_fact`, `area_boundary` | area-level statistics as published, one measure per area and period (V0039): ACS 5-year estimates with margins by state, county, tract and ZCTA (`us.census.acs5`), HUD Fair Market Rents by FMR area and Small Area FMRs by ZIP (`us.hud.fmr`, `us.hud.safmr`), LSC eviction filings by county and month (`us.lsc.evictions`); and area polygons (TIGER tracts `us.census.tiger_tracts`, HUD FMR areas). A parcel reaches them by its county (parcel_uid prefix), its situs ZIP, or `point_in_area` (docs/sources/area-facts.md) |
| `env_site`, `env_site_boundary`, `wetland_area`, `tract_relationship` | places federal agencies publish facts about (V0040, `docs/sources/environment-designations.md`): EPA Superfund NPL sites (status, HRS score, proposal, listing, construction completion and deletion dates) and their boundary polygons, ACRES brownfield properties (CIMC indicators), ECHO regulated facilities (programs, program ids, and EPA's inspection, violation, enforcement and penalty counts as published), USFWS National Wetlands Inventory polygons (Cowardin `attribute`, `wetland_type`), and the Census 2020-to-2010 tract relationship file. 2018 Qualified Opportunity Zone tracts are `area_fact` rows (`qoz_designated`, 2010 tracts). No risk label, buffer or distance is stored |

| `oil_gas_well` | oil and gas wells as state regulators and the USGS orphaned well database publish them (V0041): API number, operator, type, status and dates, orphan or abandoned list, published production totals, the mineral lease and federal mineral/surface ownership where published, and the publisher's point (docs/sources/wells-minerals.md) |
| `hmda_loan` | HMDA loan records as the FFIEC Data Browser publishes them (V0050): originated loans by year and county, lender LEI and name, tract, loan type, purpose, lien, amount interval, rate, rate spread, term, ARM intro period, balloon / interest-only flags, occupancy, property value; no borrower, and no demographic, income or credit columns (docs/sources/hmda.md) |
| `parcel_lender_listing` | the bank, mortgage company or tax service a tax roll names for a parcel (V0061), as published, with what kind of value it is; not a recorded mortgage (no amount, date or borrower) |
| `forced_sale`, `surplus_claim` | every forced sale: bids, credit bid, buyer, redemption, surplus amount, holder, deadline, and each claim on it |
| `bankruptcy_event` | conversions, stay start and end, discharge, dismissal, closing, reopening, trustee sales, abandonment |

Derived (rows of a rule run, each citing its evidence):
| Table | What it holds |
|---|---|
| `lien_status` | released, open, expired not released, or unknown, with reason, matching release, release problem, record class (claim, lien ahead, signal, pointer), restricted |
| `judgment_clock` | judgment life, lien life per county, execution: deadline and status (current, approaching, looks expired: check tolling) |
| `derived_fact` | numbers, dates, yes/no values and short text defined in `docs/definitions.md` (V0026 replaced `flag`), each with its rule, version and citations; screens are saved searches (`config/searches/`) |
| `instrument_case` | a recorded judgment and the court case its index text names by case number, exact match within the county's listed courts, citing both rows (V0042, `equity.case_links`) |
| `flood_zone_point` | the NFHL flood hazard area (and FIRM panel) containing each parcel point or building centroid, by plain point-in-polygon, citing both rows (V0038, `equity.flood_zones`) |
| `point_in_area` | the census tract and HUD FMR area polygon containing each parcel point, by plain point-in-polygon, citing the boundary row (V0039, `equity.area_points`) |
| `point_in_env_area` | the NPL site boundary and the NWI wetland polygon containing each parcel point, by plain point-in-polygon, citing the polygon row; a row with no feature when the point was checked and is in none (V0040, `equity.env_points`) |

| `parcel_well_distance` | meters from each parcel point to the nearest published well of each well source in its county, and to the nearest orphaned or abandoned one, citing the well row (V0041, `equity.well_distance`) |
| `mortgage_loan_candidate` | the HMDA loans that pass every test of rule `hmda.loan_candidate` for a recorded mortgage or deed of trust (county, year, lender name key, amount interval, parcel tract), with the candidate's terms copied and the HMDA row cited; counts of candidates both ways (V0050, `equity.hmda_candidates`) |
| `match_decision` | append-only match log: confirmed, likely, possible, rejected, by rule or person, with reason |

Record class and restricted kinds per debt kind live in `config/debt_kinds.yaml` (`classes`, `restricted_kinds`).
