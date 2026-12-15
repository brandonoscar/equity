# Environmental sites and designations (`env_site`, `wetland_area`, QOZ; V0040)

Checked 2026-12-11. Cost: $0. No login, no key, no account.

Objective facts that federal agencies publish about places, so a parcel can be joined to them
by location: EPA Superfund National Priorities List sites and their boundary polygons,
brownfield properties, ECHO regulated facilities with EPA's own inspection, violation and
enforcement counts, the 2018 Qualified Opportunity Zone tracts, and USFWS National Wetlands
Inventory polygons. Nothing is turned into a risk label, score, threshold or buffer. "Within
X meters of a site", "in a wetland and over Y acres", "QOZ and vacant" are saved searches
(`config/searches/`) over stored columns; a distance is computed there, in meters, from the
stored coordinates. Every column, code and value is defined in `docs/definitions.md`
("Environmental sites and designations", "Opportunity Zone measures", "Tract relationships").

## Tables (V0040)
| Table | One row per | Notes |
|---|---|---|
| `env_site` | site or facility x program | `program` `superfund_npl`, `brownfield_acres` or `echo_facility`; published point (`lon`, `lat`, `coord_datum`), address, county FIPS, status and the program's dates and counts as published; provenance and both clocks. Domain key `site_uid` = `program:program_site_id` |
| `env_site_boundary` | published NPL site polygon | EPA's site, operable-unit and extent-of-contamination polygons, rings as JSON (WGS84, 6 decimals) with a bounding box; `site_uid` joins `env_site`. Domain key `boundary_uid` = `EPA_ID:OBJECTID` |
| `wetland_area` | NWI polygon | Cowardin `attribute`, `wetland_type`, `acres`, rings as JSON (WGS84); domain key `wetland_uid` (the layer's GlobalID) |
| `tract_relationship` | 2020 tract x 2010 tract that share area | the Census Bureau's relationship file, areas in square meters as published |
| `area_fact` (V0039, extended) | QOZ tract x measure | `qoz_designated`, `qoz_contiguous_tract`, `qoz_eligibility_acs_end_year`, `qoz_rural_tract` (V0054, 2027 list); unit `flag` (0 or 1, checked) |
| `point_in_env_area` (derived) | parcel point x containing polygon, per layer | rule `env.point_in_polygon` v1 (`equity.env_points`): the even-odd index of `equity.flood_zones`; layers `npl_site_boundary` and `nwi_wetland`; cites the `parcel_geometry` row and the polygon row |

Source kinds `environmental` and `designation` are added to `source.kind`. V0040 rebuilds
`source` and `area_fact` (CHECK constraints cannot be altered in DuckDB) with the same columns.

## Sources
| Source | Publisher, access | Coverage | Licence / robots |
|---|---|---|---|
| `us.cdfi.qoz_2018` | CDFI Fund, list of designated QOZs, `www.cdfifund.gov/system/files/documents/designated-qozs.12.14.18.xlsx` (one xlsx, 8,764 tracts) | all states, DC and territories (PR, VI, GU, MP, AS) | public domain; robots.txt disallows only `/search/` |
| `us.treasury.qoz_2027` | U.S. Treasury Office of Tax Policy, data-transparency page `home.treasury.gov/policy-issues/tax-policy/data-transparency/qualified-opportunity-zones`, which links `OZ2-Designations-2027-Data-Transparency-<MMDDYYYY>.xlsx` (6,576 2020 tracts in the 2026-10-30 release) | all states, DC and territories | public domain; robots.txt (2026-12-10) allows / |
| `us.census.tract_rel_2020` | Census Bureau, `www2.census.gov/geo/docs/maps-data/data/rel2020/tract/tab20_tract20_tract10_natl.txt` (pipe-delimited, national, one partition) | all states and PR | public domain; robots.txt names only specific crawlers |
| `us.census.tiger_tracts_2010` | Census TIGER/Line 2010 tracts, `www2.census.gov/geo/tiger/TIGER2010/TRACT/2010/tl_2010_<SS>_tract10.zip`, read by Range requests like `us.census.tiger_tracts` (subclass; `vintage tiger2010`, into `area_boundary`) | one zip per state | public domain |
| `us.epa.npl_sites` | EPA, "Superfund National Priorities List (NPL) Sites with Status Information", EPA's ArcGIS Online `FeatureServer/0` (`services.arcgis.com/cJ9YHowT8TU7DUyn`) | national, one partition | U.S. government work; EPA disclaimer; services.arcgis.com robots.txt answers 403 (no restriction, RFC 9309) |
| `us.epa.npl_boundaries` | EPA, "National NPL Superfund Site Boundaries, U.S. EPA (Public)" (`FAC_Superfund_Site_Boundaries_EPA_Public/FeatureServer/0`), polygons, 100 per page | national | same; EPA staff contact columns are not read |
| `us.epa.cimc_brownfields` | EPA, Cleanups in My Community Sites layer (`Cleanups_in_my_Community_Sites/FeatureServer/0`), rows with a `BF_PROPERTY_ID` (ACRES brownfield properties) | national | same |
| `us.epa.echo.facilities` | EPA ECHO Exporter, `echo.epa.gov/files/echodownloads/echo_exporter.zip` (448.8 MB zip, 2.17 GB CSV, refreshed weekly; Last-Modified 2026-12-06), column guide `echo_exporter_columns_7-16-2025_0.xlsx` | partitions: each state plus `other` (blank or non-state codes); one download per build (cached 6 days in `data/work/`) | public domain; echo.epa.gov robots.txt `Crawl-delay: 10`, `/files/echodownloads/` allowed; the client waits 10 s |
| `us.fws.nwi` | USFWS National Wetlands Inventory, `fwspublicservices.wim.usgs.gov/wetlandsmapservice/rest/services/Wetlands/MapServer/0`, queried per county by the county's TIGER 2024 bounding box (envelope, `inSR 4326`), 500 per page | partitions: every county (3,235 in TIGER 2024) | public domain; FWS disclaimer (NWI is not a jurisdictional wetland determination); robots.txt redirects to an HTML page (no rules) |

EPA ECHO judicial cases already exist (`us.epa.echo.judicial_cases`,
`config/courts_federal/us.epa.echo.judicial_cases.yaml`); this pass adds the facility side
(`fec_case_ids` lists the ICIS federal enforcement case numbers the Exporter gives for each
facility) and does not load the cases again.

### Vintages
- **QOZ:** the 2018 designations (8,762 tracts in IRS Notice 2018-48, IRB 2018-28, published
  2018-07-09; 2 Puerto Rico tracts in Notice 2019-42, IRB 2019-29, 2019-07-15). The CDFI list was
  checked tract by tract against both notices: the same 8,764 tracts. 8,566 Low-Income
  Community, 198 Non-LIC Contiguous; 8,713 used ACS 2011-2015 and 51 ACS 2012-2016.
  `period_start` = `period_end` = the notice date; the statute ends the designations on
  2028-12-31 (IRC 1400Z-1(f)), which is not stored as a date here because the statute, not the
  list, says it.
- **Tract vintage:** the 2018 list uses **2010 census tract GEOIDs**. 2020 tracts were redrawn
  (split, merged, renumbered), so the list must be read against 2010 tract polygons
  (`tiger2010`) or crossed with the official relationship file, which states the land and
  water area each 2010/2020 pair shares; no allocation is made. `point_in_area` assigns every
  loaded vintage, so a county with `tiger2010` tracts loaded gets 2010 tract rows as well as
  2024 ones.
- **NPL:** the layer as of 2026-12-11 (statuses NPL Site 1,337, Proposed 37, Deleted 466).
  Boundary polygons changed 2008-12-01 to 2026-11-23.
- **Brownfields:** CIMC's refresh date (`cimc_refreshed_on`, 2026-12-04).
- **ECHO:** the weekly Exporter (file of 2026-12-06). ECHO's counts are its own windows
  (mostly the last five years; quarters with noncompliance: the last 12), per its column guide.
- **NWI:** the live MapServer; FWS updates it twice a year. `qaqc_code` was empty for every
  Hawaii polygon loaded.

## Live samples (2026-12-11, worktree lake)
| Source | Loaded | Rows | Time | Lake |
|---|---|---|---|---|
| `us.cdfi.qoz_2018` | national | 26,292 `area_fact` (8,764 tracts x 3) | 8 s | 2.1 MB |
| `us.census.tract_rel_2020` | national | 126,450 | 20 s | 25 MB |
| `us.epa.npl_sites` | national | 1,840 sites (1,772 with a county FIPS) | 6.5 s | 0.5 MB |
| `us.epa.npl_boundaries` | national | 2,118 polygons for 1,909 EPA ids (1,824 of them NPL sites in `us.epa.npl_sites`), 1.31 M vertices (largest 274,900) | 48 s | 7.9 MB |
| `us.epa.cimc_brownfields` | national | 47,491 properties in 56 states and territories (46,587 with a county FIPS; 31,504 with an assessment, 1,669 with a cleanup marked; 13,571 ready for reuse) | 46 s | 9.7 MB |
| `us.epa.echo.facilities` | HI, OH | 73,824 (OH 63,889, HI 9,935), loaded before rows without an FRS id were kept; with them (731 OH, 27 HI, keyed `<column>:<id>`) the partitions hold 74,582, every Exporter row of the two states | 2 min 15 s, including the 449 MB download | 15 MB |
| `us.census.tiger_tracts_2010` | HI | 351 tracts | 6.6 s | 1.1 MB |
| `us.fws.nwi` | Kauai (15007), Honolulu (15003) | 3,494 and 8,469 polygons (Honolulu's box spans the Northwestern Hawaiian Islands and includes Kauai) | 48 s (with the one-time county box cache) and about 70 s | 12 MB and 18.5 MB lake; 10 MB and 15 MB raw |

Parcel joins (`hi.statewide.parcels` points):
- **Kauai (15007):** 25,119 parcel points, all in 17 `tiger2010` tracts; 2,651 of them in the
  2 QOZ tracts. NWI: 3,489 polygons near the points, 617 point-in-wetland rows, 24,501
  points in none (Freshwater Emergent 327, Forested/Shrub 99, Riverine 91, Pond 34,
  Estuarine and Marine Wetland 31, Deepwater 29, Lake 6). No NPL polygon on Kauai.
- **Honolulu (15003):** 171,949 parcel points. NWI: 4,961 polygons near the points, 1,026
  point-in-wetland rows (Estuarine and Marine Deepwater 282, Riverine 255, Freshwater
  Emergent 209, Estuarine and Marine Wetland 124, Forested/Shrub 112, Pond 38, Lake 6).
  NPL: 4 site polygons, 520 parcel points inside (Pearl Harbor Naval Complex 484, the Naval
  Computer and Telecommunications Area Master Station Eastern Pacific 19, Del Monte Corp.
  (Oahu Plantation) 11, Schofield Barracks, deleted, 6). 12 s for both layers; 9.2 MB.

## All-states estimates
| Load | Rows | Time | Disk |
|---|---|---|---|
| QOZ 2018, tract relationship, NPL sites, NPL boundaries, brownfields | already national (above) | 2.5 min together | 45 MB |
| ECHO, all partitions | 3,246,314 Exporter rows (CA 696,321; GA 174,330; TX 172,738; FL 168,407; NY 161,093; blank state 61,872) | one 449 MB download, then 57 partitions each streaming the 2.17 GB CSV once (43 s a pass): about 45-60 min | about 650 MB lake (about 0.2 KB a row) plus the 449 MB zip in `data/work/` |
| TIGER 2010 tracts | about 74,000 tracts | about 10 min | about 0.2-0.4 GB |
| NWI, every county (not loaded) | 38,569,453 polygons in the layer (count query 2026-12-11) plus re-fetches where county boxes overlap (Honolulu's box re-fetched Kauai's polygons) | about 120 polygons a second at the polite rate: about 90 hours for one process, more with overlap; several days | about 2.5 KB lake + 2 KB raw a polygon: about 100 GB lake and 80 GB raw, more with overlap |
| `point_in_env_area` | about 1-1.5 rows a parcel point (one per layer whose polygons' extent covers it, more where polygons overlap) | seconds per county (Honolulu 12 s) | about 40 bytes a row: several GB nationally |

NWI at that scale needs: tiling large county boxes (Alaska boroughs, the Northwestern
Hawaiian Islands box, San Bernardino) so a page query stays small; the Aleutians West box
crosses the antimeridian and must be split in two; and FWS's state geopackages
(`documentst.ecosphere.fws.gov/wetlands/data/State-Downloads/<ST>_geopackage_wetlands.zip`,
45 MB to 3.3 GB, Albers equal-area) are the bulk alternative, which needs a reprojection step
the repo does not have (a plain-Python inverse Albers is possible; not built).

## Blocked or not published (recorded in `blocked-alternatives.md`)
- `semspub.epa.gov` (Superfund documents) and `enviro.epa.gov` (Envirofacts web pages):
  robots.txt `Disallow: /`. `geopub.epa.gov`: robots.txt disallows `/arcgis/`. Not used.
- `tigerweb.geo.census.gov`: robots.txt returns a "Request Rejected" page; avoided (the
  TIGER/Line files on www2 are used instead).
- **ACRES cleanup dates:** EPA does not publish ACRES cleanup start and completion dates in a
  current bulk file. The CIMC layer carries only indicators (`bf_assess_ind`,
  `bf_cleanup_ind`, `bf_ready_for_reuse_ind`, `bf_ic_code`); EPA's `ACRES_cleanups_10_19_21`
  layer has a completion date but is a 2021 snapshot, so it is not loaded. Envirofacts'
  `data.epa.gov/efservice` has SEMS tables but no ACRES table.
- **NWI shapefile state downloads:** the documented shapefile names return 403 (they do not
  exist); the geopackage and geodatabase files exist (see above).

## Follow-ups
1. **QOZ 2.0 (the 2027 designations):** loaded as `us.treasury.qoz_2027` (`qoz_designated` and
   `qoz_rural_tract`, vintage `qoz_2027`, V0054). CDFI also hosts
   `final_oz2_designations.xlsx`; not read.
2. **NWI code table:** FWS publishes the Cowardin code key; load it so `attribute` decodes
   (system, class, water regime, modifiers) without a hand-written mapping.
3. **NWI all states:** tiling and the antimeridian split above, then a scheduled county
   sweep; or the geopackages with a plain-Python Albers inverse.
4. **ECHO:** add to the hosted loader and refresh weekly; rebuild HI and OH so rows without
   an FRS id (731 OH, 27 HI, keyed `<column>:<id>`) are in the lake.
5. **`boundary_uid` uses OBJECTID**, which EPA can renumber on a republish; a renumbered
   polygon would supersede as a new row. EPA publishes no stable feature id on that layer.
6. **TIGER 2010 tracts for every state** so 2018 QOZ tracts join to parcels everywhere.
7. **Brownfield cleanup dates** if EPA publishes a current ACRES export.
8. NPL boundaries cover 1,824 of 1,840 NPL sites; for the rest, `env_site.lon`/`lat` is the
   only location (a point, not an area).
