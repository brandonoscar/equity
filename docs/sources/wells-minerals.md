# Oil and gas wells and mineral severance (`oil_gas_well`, `parcel_well_distance`, V0041)

Checked 2026-12-11. Cost: $0. No login, no key, no token. robots.txt read by the project's own
client (`equity.adapters.http`) for every host; nothing behind a bot wall.

Property context for land: which parcels have a published oil or gas well on or near them, the
well's status as its regulator publishes it (active, plugged, orphaned, abandoned), its
operator, and the production figures a publisher states; and where free data shows the
mineral estate held apart from the surface. Every column and value is defined in
`docs/definitions.md` ("Oil and gas wells"). Nothing is a judgment: statuses are copied as
published, `orphan_list` is set only from the publisher's own orphan or abandoned list or
status, and the parcel link stores meters and counts, never a near / far label.

## Tables (V0041)
| Table | One row per | Notes |
|---|---|---|
| `oil_gas_well` | well record of one publisher layer | domain key (`source_id`, `well_uid`); API number as published and as a 10-digit `api10` (joins the same well across sources), county FIPS, operator, type, status and status date, `orphan_list`, Ohio's orphan program status, permit / spud / completion / plug dates, last production year, cumulative oil / gas / water, depth, configuration, PA unconventional flag, the mineral lease type and federal mineral / surface ownership where published, the publisher's point (WGS84) |
| `parcel_well_distance` (derived) | parcel point x well source | rule `well.nearest_in_county` v1 (`equity.well_distance`): meters to the nearest well of the source in the parcel's county and to the nearest orphaned / abandoned one, citing the well rows; wells inside the parcel polygon where one is kept |

Source kind `oil_gas_regulator` is added to `source.kind`.

**Migration numbering.** V0040 is reserved for the open branch `data/env-designations` (EPA
sites, opportunity zones, wetlands). This branch carries `V0040__reserved.sql`, a no-op
(`SELECT 1;`) so versions stay contiguous. When `data/env-designations` merges, delete the
placeholder in favour of its V0040; if that migration also rebuilds `source`, V0041's rebuild
must carry its new kinds too (or the reverse, whichever merges second).

## Sources (config/wells/, one adapter, `equity.adapters.wells`)
Every source is an ArcGIS REST layer read in object-id windows (one `returnIdsOnly` query,
then pages in object-id order), points requested in WGS84 at 7 decimals. Counts are the live
`returnCountOnly` answers on 2026-12-11.

| State | source_id | Publisher, layer | Wells | Status, orphan list, extras | Licence / robots |
|---|---|---|---|---|---|
| PA | `pa.dep.oil_gas_wells` | PA DEP eMapPA (`gis.dep.pa.gov` ... `eMapPA_External_Extraction/MapServer` layers 53 unconventional, 54 conventional) | 25,310 + 199,544 | status; `DEP Orphan List` -> orphaned, `DEP Abandoned List` / `Abandoned` -> abandoned; unconventional flag, configuration, spud (placeholder 1800-01-01 dropped), plug date | PA public records, no licence restriction stated; robots.txt 404 (no rules) |
| OH | `oh.odnr.oil_gas_wells` | ODNR Division of Oil and Gas, ArcGIS Online copy (`services5.arcgis.com` ... `Oil_And_Gas_Wells/FeatureServer/3`) | 242,489 | status; `Orphan Well - Ready` / `Pending` -> orphaned; Orphan Well Program status; last non-zero production year; depth; slant | licence: limitation of liability only; `gis.ohiodnr.gov` itself disallows all in robots.txt and is not read |
| OK | `ok.occ.rbdms_wells` | Oklahoma Corporation Commission RBDMS (`gis.occ.ok.gov` ... `RBDMS_WELLS/FeatureServer/2`) | 457,749 | status class and code; `OR` (17,930) -> orphaned, the same wells as OCC's orphan-well layer | disclaimer only |
| TX | `tx.rrc.well_locations` | Railroad Commission public viewer (`gis.rrc.texas.gov` ... `RRC_Public_Viewer_Srvs/MapServer/1`) | 1,398,797 | the RRC map symbol (oil, gas, dry hole, plugged, permitted location, ...) and its number; no operator or dates on the map layer | Texas public records |
| TX | `tx.rrc.orphan_wells` | same service, layer 2 'Orphan Wells' | 12,322 | every row orphaned (RRC's orphan list) | same |
| ND | `nd.dmr.wells` | ND Department of Mineral Resources (`gis.dmr.nd.gov` ... `All_Wells/MapServer/0`) | 44,152 | status, type, spud date, depth, operator, field | public |
| KS | `ks.kgs.wells` | Kansas Geological Survey (ArcGIS Online `Oil_and_Gas_Wells_Download/FeatureServer/0`) | 519,926 | status text and code, permit / spud / completion / plug dates, depth, operator, lease | public, no restriction stated |
| CA | `ca.calgem.wells` | CalGEM WellSTAR (`gis.conservation.ca.gov` ... `WellSTAR/Wells/MapServer/0`) | 242,662 | status, type, operator and code, field, lease, spud date | no restriction stated; robots.txt 404 |
| MI | `mi.egle.wells` | EGLE Oil, Gas and Minerals (`gisagoegle.state.mi.us` ... `GrmdOpenData/MapServer/10`) | 92,588 | status, type, company, permit and plugging dates, depth, slant | EGLE open data; robots.txt 404 |
| KY | `ky.kgs.wells` | Kentucky Geological Survey via the Commonwealth's ArcGIS Online (`KGS_Oil_Gas_Wells/FeatureServer/0`, owner Kentucky_DGI) | 154,908 | result (status), class, completion and plug dates, depth, original operator, farm (lease) | liability notice only; `kgs.uky.edu` disallows query strings and is not read |
| MT | `mt.bogc.wells` | Montana Board of Oil and Gas (ArcGIS Online `BOG_Wells/FeatureServer/1`) | 42,041 | status, type, company, completion date, depth, field; county from the API number | informational, no redistribution limit |
| UT | `ut.dogm.wells` | Utah Division of Oil, Gas and Mining (ArcGIS Online `Oil_and_Gas_Wells/FeatureServer/0`) | 36,967 | status and type codes, completion and abandonment dates, cumulative oil / gas / water, **mineral lease type** (Federal / Indian / State / Fee) and **surface owner** type | no restriction stated |
| US (28 states) | `us.usgs.orphan_wells` | USGS United States Documented Orphaned Well Database 2026 (ArcGIS Online, owner USGS; doi 10.5066/P13FHBYG) | 130,121 | every row orphaned, as 27 state agencies listed them; status date (31 rows print one); **federal subsurface (mineral) owner and rights, surface managing agency** | public domain ("no restrictions"); USGS asks for the citation in the config |

USGS orphan wells by state of interest (2026 release): WV 3,789; PA 21,262; OH 22,759; OK
19,981; TX 8,998; NM 3,366; CO 1,302; WY 374; LA 4,978. For West Virginia, New Mexico,
Colorado, Wyoming and Louisiana this is the only well layer loaded (see below).

Total: about 3.43 million well records from 13 sources in 12 states plus the national orphan
list. Lake size measured on the Ohio build: about 46 bytes a well in `oil_gas_well` Parquet
plus the raw source records (see "Sample builds").

### Fixtures and privacy
Well and lease names are often the landowner's or lessor's name, and many operators are
named after a person, so every well, lease and operator name field (`pii`, `operator_fields`
in each config) is pseudonymized in fixtures (`TESTOWNER <token>`, entity form kept), and
`tests/test_fixture_privacy.py` checks them. Fixtures are 4 records per source.

## Parcel link (`equity.well_distance`)
`uv run python -m equity.well_distance --county 39157` reads the county's current
`parcel_geometry` points and every source's wells with a point in that county
(`county_fips`), and writes `data/lake/<well source>/parcel_well_distance/<fips>.parquet`.
Plain Python, no spatial library: a uniform grid in degrees (longitude scaled by the cosine
of the county's highest latitude, so the grid never overstates a distance), searched ring by
ring until the next ring is farther than the best haversine distance found; ties to the lower
well row id. Where `parcel_geometry` keeps the polygon (`keep_polygon: true` in a county
config; none does on 2026-12-11), the polygon is decoded from its WKB and the wells inside it
are counted with the even-odd rule of `equity.flood_zones`; elsewhere `wells_in_parcel` is
empty. Wells across the county line are not searched (documented in the definition).

A search picks its own distance, e.g. parcels within 200 m of an orphaned well:
`nearest_listed_distance_m <= 200`.

### Sample builds (2026-12-11, local lake)
| Build | Rows | Time | Notes |
|---|---|---|---|
| `oh.odnr.oil_gas_wells` | 242,489 wells (10 windows) | 3.7 min | 43 MB lake (wells plus raw records); every row has an `api10` (242,137 distinct: sidetracks share one), 242,488 a county, all a point; 2,613 `orphaned`; no duplicate keys |
| `us.usgs.orphan_wells` | 130,121 wells (6 windows) | 2.0 min | 22 MB; `api10` on 107,869 (Kentucky's 15,638 rows carry permit numbers, so none); county on 130,004 |
| `pa.dep.oil_gas_wells` | planned 2 + 8 windows; not built | - | the plan was read (object ids of both layers) and the fixtures recorded, but `gis.dep.pa.gov` then reset every connection from this environment (2026-12-11, 03:55 UTC), so the build stopped; re-run `uv run python -m equity.lake build pa.dep.oil_gas_wells` (it resumes from the saved plan) |
| `oh.tuscarawas.parcels` (`config/counties/39157.yaml`) | 57,617 parcel points (server centroids) | 2.6 min | no polygon kept, so `wells_in_parcel` is empty |
| `well_distance --county 39157` | 57,617 rows per well source | 3 s per source | ODNR: 6,087 wells in the county, 22 on the orphan list; median distance to the nearest well 321 m; 84 parcel points within 200 m of an ODNR-listed orphan well. USGS: 111 orphan wells in the county; 545 parcel points within 200 m of one. 3.6-3.8 MB per county file |

## Not loaded, and why
| State / data | Source | Why |
|---|---|---|
| WV wells (regulator) | WV DEP Office of Oil and Gas: `tagis.dep.wv.gov` (ArcGIS) and `apps.dep.wv.gov` (WellLocation shapefile, production spreadsheets 1985-2025, H6A horizontal well reports) | `tagis.dep.wv.gov/robots.txt` disallows `/arcgis/` and `/data/`; `apps.dep.wv.gov/robots.txt` disallows everything. **Phase 2:** a manual download by the owner (`data/manual/`), or written permission. Until then WV wells are the USGS orphan list only |
| WV wells (survey) | WV Geological and Economic Survey, `atlas2` WVOG map service | requires a token; phase 2 |
| WV wells (clearinghouse) | WV GIS Technical Center | no wells layer found (the site is script-driven; nothing scraped) |
| WV / PA copies | FracTracker Alliance and other third-party re-publications | not the publisher; not used |
| NM wells | NM EMNRD Oil Conservation Division, `gis.emnrd.nm.gov` | robots.txt answers HTTP 503 every time (2026-12-11): a 5xx robots answer means the host is treated as disallowed. NM Taxation and Revenue's copy is active wells only. Phase 2 (retry; OCD's FTP well file) |
| CO wells | Energy and Carbon Management Commission, `ecmc.state.co.us` | robots.txt disallows `/documents/`, where the well shapefiles are; no official ArcGIS layer |
| LA wells | SONRIS, `sonris-www.dnr.state.la.us` | robots.txt disallows everything |
| WY wells | WOGCC, `pipeline.wyo.gov` | robots.txt disallows everything; the WyGISC GeoHub copy (68,746 active wells) stops at 2022 (`STAT_YEAR`) and is not the regulator's |
| NY wells | NY DEC oil, gas and solution mining wells | licence: "Secondary Distribution of the data is not allowed" |
| KY regulator layer | KY Division of Oil and Gas (`Ky_EEC_Oil_Gas_Wells`, 116,778) | no API number; the KGS layer (with API numbers) is loaded instead |
| PA abandoned / orphan layer | eMapPA layer 62 (27,441) | the same wells and statuses as layers 53 / 54; `orphan_list` is read from their status |
| Monthly production | PA DEP production reporting, WV DEP spreadsheets, ND (paid subscription), CO, TX RRC PDQ / GoAnywhere bulk files | PA: an interactive report, not bulk; WV: robots-blocked; ND: paid; CO: robots-blocked; TX: bulk files sit behind a GoAnywhere MFT web client (not scriptable without a browser session). Phase 2. Only the summaries publishers put on the well layer are stored (OH last production year, UT cumulatives) |
| TX operators and dates | RRC well bulk data (`mft.rrc.texas.gov`) | same GoAnywhere client; the map layers carry no operator. Phase 2 |

## Mineral severance (surface and mineral estates held apart)
Surveyed for free, bulk, no-login sources whose terms allow use.

| What | Where | Status |
|---|---|---|
| Texas mineral rolls (mineral interests appraised as their own accounts) | `tx.tarrant.mineral_interests`, `tx.tarrant / tx.denton / tx.dallas .mineral_tax_delinquent` | **built** earlier (category `mineral_rights`, `docs/categories.md` section 14) |
| Mineral lease type at the well | Utah `LeaseType` (Federal / Indian / State / Fee), `ut.dogm.wells.mineral_lease_type` | **built** (this branch): the mineral estate under a well is federal, tribal, state or private (fee) |
| Federal mineral estate under orphaned wells | USGS DOWDB `subsurface_owner_fed`, `subsurface_fed_rights`, `surface_owner_fed_dept` | **built** (this branch): `mineral_owner_type`, `federal_mineral_rights`, `surface_owner_type`. Filled for few rows (live build: 4,834 of 130,121 have a subsurface owner kind, among them 1,768 federal with all rights, 865 state, 825 fee, 689 private). Where the subsurface owner is federal and the surface is not, the estates are severed (split estate) |
| West Virginia parcels whose legal description names minerals | WV statewide parcels (WVGISTC `WV_Parcels/MapServer/11`), field `FullLegalDescription`, not read by `wv.statewide.parcels` today: 5,894 parcels mention MINERAL, 15,609 OIL & GAS / O&G, 2,356 SURFACE ONLY, 159 ROYALTY (live counts, 2026-12-11) | **phase 2**: needs the data session's statewide-parcel adapter to keep the legal description; then a land-use style pattern can label severed mineral and surface-only parcels the way the Texas rolls are labelled. WV county assessors tax severed minerals as separate tickets, but no county publishes the mineral roll in bulk |
| BLM federal mineral estate (split-estate polygons) | BLM National Surface Management / federal subsurface ownership layers | phase 2: polygons nationwide (large); would give split-estate parcels by point-in-polygon like `point_in_area` |
| Pennsylvania | - | PA does not tax severed minerals (no mineral roll exists); severance is only in recorded deeds (recorder data) |
| Oklahoma, North Dakota | county mineral ownership | no free bulk mineral roll; county clerk indexes only. Phase 2 / 3 |
| Lessor names on wells and leases | well and lease names, KY farm names | stored as published (they often name the mineral owner) but never used as an owner identity; pseudonymized in fixtures |

## Refresh
`config/refresh.yaml`: every well source is rebuilt monthly (a changed status supersedes the
old row, so the status history is kept). `equity.well_distance` is re-run per county after a
parcel or well rebuild.
