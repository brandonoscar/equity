# Area-level facts: rents and neighborhood context (`area_fact`, V0039)

Checked 2026-12-11. Cost: $0. No login; no key (the one source that would need one, the
Census Data API, is replaced by the Census bulk files).

Statistics a publisher states for a whole area, stored as published, so a parcel can be read
against its county, tract, ZIP and HUD rent area. Nothing here describes a person. No index,
ratio or score is stored: "rent at least X % of FMR", "vacancy above Y %", "filings per 100
renter households" are saved searches over two stored measures (`config/searches/`).
Every column, code and measure is defined in `docs/definitions.md` ("Area-level facts").

## Tables (V0039)
| Table | One row per | Notes |
|---|---|---|
| `area_fact` | area x measure x period | `geo_type` (`state`, `county`, `tract`, `zcta`, `zip`, `hud_fmr_area`), `geoid`, `parent_geoid` (SAFMR: the FMR area), `measure`, `value` and `moe` as published, `value_code` / `moe_code` (ACS codes printed instead of a number), `unit`, `period_start` / `period_end`, `vintage`, `dataset`, `publisher_variable`, provenance and both clocks. Domain key: (`source_id`, `geo_type`, `geoid`, `parent_geoid`, `measure`, `period_start`, `period_end`): a revised count for the same period supersedes the old row; a new ACS span or fiscal year is a new row |
| `area_boundary` | published polygon | TIGER/Line tracts (NAD83, `land_m2`, `water_m2`, internal point) and HUD FMR areas (WGS84), rings as JSON at 6 decimals with a bounding box, as `flood_hazard_area` |
| `point_in_area` (derived) | parcel point x containing polygon | rule `area.point_in_polygon` v1 (`equity.area_points`), the flood zones' plain-Python even-odd index; cites `parcel_geometry` and `area_boundary` rows |

Source kinds `area_statistics` and `boundary` are added to `source.kind`.

## Sources
| Source | Publisher, access | Areas | Measures | Licence / robots |
|---|---|---|---|---|
| `us.census.acs5` | Census Bureau ACS 5-year table-based Summary File, `www2.census.gov/programs-surveys/acs/summary_file/2024/table-based-SF/data/5YRData/acsdt5y2024-<table>.dat`: one pipe-delimited file per table, every geography in the nation (17-113 MB each, 9 tables, about 300 MB) | state, county, tract, ZCTA (summary levels 040, 050, 140, 860) | 19: population (B01003), median household income (B19013), median gross rent (B25064), median home value (B25077), median year built (B25035), housing units / occupied / vacant (B25002), owner / renter occupied (B25003), seven vacancy statuses (B25004), poverty universe and below poverty (B17001); estimate and 90 % margin | public domain (17 U.S.C. 105); robots.txt names only specific crawlers |
| `us.hud.fmr` | HUD PD&R Fair Market Rents on HUD's ArcGIS Online open data (`Fair_Market_Rents/FeatureServer/0`, owner HUD, HUD.Official.Content), with polygons | 2,622 FMR areas (metro areas, HUD Metro FMR Areas, non-metro counties; New England by town) | `fmr_0br` ... `fmr_4br` | public domain; services.arcgis.com robots.txt 403 (no restriction) |
| `us.hud.safmr` | HUD Small Area FMRs, same site (`HUD_PDR_Small_Area_Fair_Market_Rents/FeatureServer/1`, a table) | 51,895 (FMR area, ZIP) rows, 38,601 ZIPs | `safmr_0br` ... `safmr_4br` | same |
| `us.lsc.evictions` | Legal Services Corporation, Civil Court Data Initiative Eviction Tracker, `civilcourtdata.lsc.gov/downloads/monthly_county_data_download.csv` | 1,464 counties in 34 states and territories, 2016-01 to 2025-09 | `eviction_filings` (cases filed per county-month) | CC0 1.0 (lsc.gov/terms-use: "data on the Site is available with a Creative Commons Public Domain Dedication CC0 1.0 Universal license"); LSC asks for credit; no robots.txt (404) |
| `us.census.tiger_tracts` | Census TIGER/Line 2024 tract shapefiles, `www2.census.gov/geo/tiger/TIGER2024/TRACT/tl_2024_<SS>_tract.zip`, read with Range requests (.shp, .dbf, .prj only) | 85,000+ 2020 census tracts, one zip per state (56 files, 401 MB) | boundaries only | public domain |
| `us.census.tiger_tracts_2010` | Census TIGER/Line 2010 tract shapefiles, `www2.census.gov/geo/tiger/TIGER2010/TRACT/2010/tl_2010_<SS>_tract10.zip` (V0040; `vintage tiger2010`), for the 2018 Opportunity Zone tracts, which are 2010 tracts (`docs/sources/environment-designations.md`) | 2010 census tracts, one zip per state | boundaries only | public domain |

### Vintages and fiscal years
- **ACS:** 2020-2024 5-year (`acs5_2024`, released 2025-12; files dated 2026-01-29). The
  2021-2025 release is not out on 2026-12-11 (`summary_file/2025/` holds only 1-year data).
  Dollar figures are in 2024 inflation-adjusted dollars. Bump `census_acs.YEAR` when the next
  release is out; the old span stays (its period differs).
- **HUD FMR / SAFMR:** FY2026 (2025-10-01 to 2026-09-30), read from each layer's item
  description ("Date of Coverage: FY2026"); a fetch fails if none is stated. HUD's ArcGIS copy
  was last edited 2025-09-30, so **FY2027 (in effect since 2026-10-01) is not on it yet**: see
  follow-ups.
- **LSC:** the tracker's `data_last_updated` (2026-10-12) is the vintage; months run to 2025-09.
- **TIGER:** 2024 tracts, the 2020 tracts the 2020-2024 ACS is published for (Connecticut's
  under its planning regions, as the ACS).

### Not used, and why
| Source | Why |
|---|---|
| Census Data API (`api.census.gov`) | Keyless requests now redirect to its "missing key" page (2026-12-11). The bulk Summary File gives the same estimates without a key. A free key (`CENSUS_API_KEY`, never committed) would add the subject and profile tables (below) |
| huduser.gov (FMR / SAFMR / Income Limits xlsx, the HUD token API) | answers this project's client with an AWS WAF browser challenge (HTTP 202, empty body); not worked around. HUD's own ArcGIS copies are used for FMR and SAFMR |
| ACS percent below poverty (S1701_C03_001) | a subject table: the Summary File covers detailed tables only, and the API needs a key. The two counts it is computed from (B17001_001, B17001_002) are stored; the percent is a search |
| HUD SAFMR 90 % / 110 % payment-standard columns | HUD's arithmetic on the SAFMR; not loaded |
| LSC `percent_of_historical_average`, `renter_occupied_housing_units`, `poverty_rate` | LSC's arithmetic on its counts, and copies of ACS figures of unstated vintage; the ACS is loaded itself |
| Zenodo "Eviction filings by county and year (LSC ...)" | a marketing agency's re-publication (CC BY 4.0, county-year roll-ups); LSC's own CC0 file is used |
| Eviction Lab | no licence stated for downloads; CloudFront 403 to this client (docs/sources/evictions.md on `data/evictions-1`) |

## How a parcel reaches its area facts
| Area | Join |
|---|---|
| county | `left(parcel_uid, 5)` = `area_fact.geoid` where `geo_type = 'county'` (ACS, LSC) |
| census tract | `point_in_area` (`geo_type = 'tract'`) from the parcel's `parcel_geometry` point; then `area_fact` on (`tract`, `geoid`) |
| HUD FMR area | `point_in_area` (`geo_type = 'hud_fmr_area'`); outside New England an FMR area is whole counties, so for a non-metro county the code also embeds the county FIPS (`NCNTY39163N39163`) |
| ZIP (SAFMR) | the parcel's situs ZIP = `area_fact.geoid` (`geo_type = 'zip'`), and `parent_geoid` = its FMR area (a ZIP is listed under every FMR area it touches) |
| ZCTA (ACS) | situs ZIP = ZCTA `geoid` is an approximation the Census Bureau warns about (a ZCTA is built from blocks, a ZIP is a delivery route); a search may use it and should say so |

    uv run python -m equity.lake build us.census.tiger_tracts      # tract polygons, all states
    uv run python -m equity.lake build us.hud.fmr                   # FMR areas and polygons
    uv run python -m equity.area_points --county 15007              # parcels -> tract, FMR area

The parcel -> tract link is computed from the parcel's own point, for every parcel that has one.
Branch `claude/festive-galileo-gs2w7m` (not merged) adds `derived_fact.parcel_census_tract`
from the Census geocoder's answer for a lead parcel's situs address: a different method (an
address placed on a street segment) that can disagree near a tract line; the two are kept apart
by rule id.

## Live sample (2026-12-11)
| Run | Rows | Time | Lake Parquet (zstd) | Raw (gz) |
|---|---|---|---|---|
| `us.census.acs5`, all 9 tables, whole nation | 2,326,132 `area_fact` (52 states incl. DC and PR, 3,222 counties, 85,382 tracts, 33,772 ZCTAs; 1,101,852 source records) | 170 s (about 300 MB downloaded, 9 files) | 180.9 MB facts + 62.8 MB source records | 10.6 MB (the kept columns as JSON) |
| `us.hud.fmr`, whole nation | 13,110 `area_fact`, 2,622 `area_boundary` (polygons) | 137 s (27 pages of 100) | 0.8 MB facts, 59.1 MB boundaries, 0.2 MB source records | 52 MB |
| `us.hud.safmr`, whole nation | 259,475 `area_fact` (51,895 source records) | 77 s | 13.7 MB + 2.9 MB | 0.5 MB |
| `us.lsc.evictions`, all counties | 120,357 `area_fact` | 17 s | 12.6 MB + 6.9 MB | 1.5 MB |
| `us.census.tiger_tracts`, Hawaii (15) | 461 tracts | 4.3 s | 1.2 MB | 1.1 MB |
| `us.census.tiger_tracts`, Ohio (39) | 3,168 tracts | 10.8 s | 7.1 MB + 0.2 MB | 7.2 MB |
| `equity.area_points`, Kauai County HI (15007), 25,117 parcel points (`hi.statewide.parcels`, `ring_centroid`) | 50,234 `point_in_area` | 2.7 s end to end, 363 MB peak | 2.3 MB (46 B per row) | - |

Kauai: every point lies in a TIGER tract (18 tracts); 25,051 in FMR area `NCNTY15007N15007`
(FY2026 2-bedroom FMR $2,332) and 66 in no FMR polygon (`geoid` empty): coastal parcels just
outside HUD's FMR polygon, which is drawn coarser than TIGER and follows the shoreline. The
county join gives the same FMR area for those 66.

## All states (estimate)
| Table / source | Rows | Lake |
|---|---|---|
| `area_fact` ACS (one 5-year release) | 2,326,132 (measured, whole nation) | 244 MB with source records |
| `area_fact` HUD FMR + SAFMR (one fiscal year) | 272,585 | 17 MB |
| `area_fact` LSC (2016-2025) | 120,357 (grows ~15,000 a year) | 20 MB |
| `area_boundary` TIGER tracts (85,000+ tracts, 401 MB of zips) | ~85,500 | ~310 MB (Ohio: 7.1 MB per 9.0 MB zip) |
| `area_boundary` HUD FMR areas | 2,622 | 59 MB |
| **Total without `point_in_area`** | about 2.8 million facts, 88,000 polygons | about 0.7 GB |
| `point_in_area` | 2 per parcel point: ~300 million for 150 million parcels | ~14 GB at 46 B per row; only parcels with a `parcel_geometry` point get rows |

## Refresh
`config/refresh.yaml`: `us.hud.fmr`, `us.hud.safmr`, `us.lsc.evictions` monthly (rebuild).
ACS and TIGER change once a year: bump `census_acs.YEAR` / `tiger_tracts.YEAR` by hand when
the next release is out (ACS 5-year in December, TIGER in summer) and rebuild; a new vintage
adds rows, the old ones stay.

## Follow-ups
1. **FY2027 FMRs and SAFMRs.** In effect since 2026-10-01 but only on huduser.gov (WAF
   challenge). Either HUD's ArcGIS copy is updated (the monthly refresh picks it up: the fiscal
   year comes from the item description), or the owner requests a free HUD API token, a
   browser download, or permission. Same for **HUD Income Limits** (no ArcGIS copy found).
2. **ACS subject and profile tables** (S1701 percent below poverty, DP04 and the like) are not
   in the Summary File and need a free Census API key (to be read from `CENSUS_API_KEY`, never
   committed). More detailed tables (B25071 median gross rent as a percentage of household
   income, B25058 median contract rent, B25106 cost burden) need only a `CELLS` entry and a
   measure id each.
3. **ACS 2021-2025** when released (expected December 2026): bump `YEAR`, rebuild.
4. **Hosted loader:** the five sources are not in `lake.EXTRA_SOURCES` yet (the data session
   owns that list); `equity.area_points` is run per county by hand, like `equity.flood_zones`.
5. **Other eviction aggregates** listed in docs/sources/evictions.md (branch `data/evictions-1`:
   CT weekly by tract, Fulton GA, Texas OCA, Phoenix by tract and ZIP) can load into
   `area_fact` with a measure each, once their licences are read.
6. **Migration number:** V0039 is also used by unmerged branch `claude/festive-galileo-gs2w7m`
   (`V0039__tract_designation.sql`, whose V0036-V0038 already collide with main); whichever
   merges second renumbers.
