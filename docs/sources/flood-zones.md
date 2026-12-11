# FEMA flood zones (`us.fema.nfhl`)

Checked 2026-12-11. Cost: $0. No login, key or records request.

## Source
| | |
|---|---|
| Publisher | FEMA, National Flood Hazard Layer (NFHL): the effective Flood Insurance Rate Map (FIRM) data, with Letters of Map Revision folded in |
| Package list | inventory page `https://hazards.fema.gov/femaportal/NFHL/searchResult` (2.4 MB of HTML): 2,678 packages on 2026-12-11, each with its file name, update date and size |
| Packages | `https://hazards.fema.gov/nfhlv2/output/County/<DFIRM>_<YYYYMMDD>.zip`, zipped shapefiles: 2,512 county-wide studies (`SSCCCC`, e.g. `05005C`; `72000C` is all of Puerto Rico) and 166 community studies (a 6-digit community id, e.g. `510183`, an independent city in Virginia); 93.2 GB in all, median 18 MB, largest 776 MB (`38103C`) |
| Licence | U.S. federal government work (17 U.S.C. 105): public domain. FEMA asks for acknowledgement |
| robots.txt | `hazards.fema.gov` (read 2026-12-11) disallows `/arcgis` (the NFHL map and feature services) and every URL containing `?` (`Disallow: /*?*`), which includes the inventory's own download links (`Download/ProductsDownLoadServlet?...`). `msc.fema.gov` disallows its product links the same way. So: no ArcGIS REST queries, no servlet links; only the inventory page and the package files' own paths, neither with a query string. The adapter refuses any URL with `?` (the repo's robots parser does not read `*` wildcards, so the adapter enforces it itself) |
| Not used | Esri's Living Atlas copy (`USA Flood Hazard Areas`, a reduced set) is under the Esri Master License Agreement, not public domain |

## What is loaded
`fetch(dfirm_id=05005C)` (or `county_fips=05005`) reads the package's zip directory with one
suffix Range request, then only `S_FLD_HAZ_AR` (flood hazard areas) and `S_FIRM_PAN` (FIRM
panels), each `.shp`, `.dbf` and `.prj`, with one more Range request
(`adapters/remote_zip.py`; about 46% of a package's bytes on a sample of 30 packages, CRC-32
checked). The shapefiles are read in plain Python (`adapters/shapefile.py`, `adapters/dbf.py`).

| Table (V0038) | One row per | Columns |
|---|---|---|
| `flood_hazard_area` | `S_FLD_HAZ_AR` polygon | `fld_zone`, `zone_subty`, `sfha_tf`, `static_bfe`, `v_datum`, `depth`, `len_unit`, `velocity`, `vel_unit`, `ar_revert`, `ar_subtrv`, `bfe_revert`, `dep_revert`, `dual_zone`, `study_typ`, `source_cit`, `dfirm_id`, `version_id`, `fld_ar_id`, as given; `package_file`, `package_date`; the polygon (`geom_rings`, `vertex_count`, bbox, `coord_datum`) |
| `flood_map_panel` | `S_FIRM_PAN` polygon | `firm_pan`, `panel_typ`, `eff_date`, `pre_date`, `suffix`, `scale`, `pnp_reason`; same package and polygon columns |
| `flood_zone_point` (derived) | parcel point or building centroid × containing hazard area | the zone columns above, copied from the cited area; the FIRM panel and its effective date; `in_hazard_area`; `packages_searched`; `point_method` |

Every column and value is defined in `docs/definitions.md`. Polygons are stored as the
shapefile's rings in JSON, 6 decimals (about 0.1 m), in the package's datum (NAD83 in every
package read so far; a layer whose `.prj` is projected or another datum is not loaded). FEMA's
null markers (-9999, -8888; 9999-09-09, 8888-08-08) are stored as NULL. No column says "risk":
the zone, its subtype and FEMA's own SFHA flag are what FEMA publishes, and any screen over
them (e.g. "SFHA and no flood insurance") is a saved search.

## How a parcel gets its zone (`equity.flood_zones`)

    uv run python -m equity.lake build us.fema.nfhl                   # every package
    uv run python -m equity.ingest us.fema.nfhl --partition county_fips=05005
    uv run python -m equity.flood_zones --county 05005 [--buildings]

For one county: every current `parcel_geometry` point of the county (and, with `--buildings`,
every `building_footprint` centroid), every loaded flood polygon whose box meets theirs, and
an even-odd point-in-polygon test in plain Python (`EdgeIndex`: edges in horizontal bands,
sorted by their east end; no geometry library, no spatial extension). Holes subtract. Rule
`flood_zone.point_in_polygon` v1, written in full in the module docstring. Output:
`data/lake/us.fema.nfhl/flood_zone_point/<county>.parquet`, checked against the schema first.
The point's `location_method` travels with the row (`server_centroid`, `ring_centroid`,
`source_point`, `building_centroid`): a centroid of a large or L-shaped parcel can lie in a
different zone than the house, so a search can ask for the building centroids too.

### Zone X, zone D, and unmapped
- **Zone X is mapped.** `X` with `AREA OF MINIMAL FLOOD HAZARD` (formerly C) or
  `0.2 PCT ANNUAL CHANCE FLOOD HAZARD` (formerly B, the 500-year floodplain) are polygons FEMA
  drew; `sfha_tf = F`.
- **Zone D** is mapped as "possible but undetermined" hazard; `AREA NOT INCLUDED` and
  `OPEN WATER` are FEMA's own values too. All are stored as given.
- **Unmapped** is the absence of a polygon, and the table keeps two kinds apart:
  `in_hazard_area = false` means a loaded package's extent covers the point but none of its
  polygons does (a hole in the digital map: a community not in the study, a paper-only FIRM);
  no row at all means no loaded package covers the point (nothing was checked). FEMA does not
  label such places in `S_FLD_HAZ_AR`, so neither does this table.

## Coverage (inventory, 2026-12-11)
County-wide packages exist for 2,511 of the 3,235 counties and county equivalents in
`equity.geo` (all of AL, AZ, DE, FL, IA, MS, NJ, NC, RI, SC, TN, WV; none for the island
territories except Puerto Rico's single `72000C` and Guam/Samoa/CNMI/USVI community packages).
The 166 community packages fill part of the rest (VA 22, NY 20, AK 13, MT 11, ME 11, TX 8...).
Most counties without a county-wide package: TX 118, KS 44, VA 38, ID, MT and SD 28 each, NY
27, AR 25, NE 25, AK 23, MN 22, CO 21, MI 20, OK 20. Package dates run from 2003 to this month
(801 dated 2020-2024, 701 dated 2025-2026). Vinton County, OH (39163), where the building
footprints were sampled, has no NFHL package at all: its parcels get no rows.

## Live sample (2026-12-11)
| County | Package | Fetch | Hazard areas / vertices | Lake `flood_hazard_area` | Raw (gz) | Parcels | Assign |
|---|---|---|---|---|---|---|---|
| Baxter, AR (05005) | `05005C_20101203.zip`, 10 MB | 5.3 s (2 Range requests, 5.0 MB) | 204 / 441,741 | 3.0 MB | 2.5 MB | 37,929 `server_centroid` | 1.4 s (3 s end to end); 2.1 MB Parquet |
| Putnam, FL (12107) | `12107C_20120202.zip` | 25 s ingest | 1,399 / 901,254 | 6.3 MB | 5.2 MB | 46,726 `building_centroid` (Overture) | 4.3 s (6 s end to end); 3.5 MB Parquet |
| Colquitt, GA (`13071C`, 218 MB package) | fetch only | 116 s, 80 MB | 6,015 / 7,880,139 | - | 34 MB | 100,000 random points | index 24 s, 5.4 s per 100k points |

Baxter: 36,046 parcels in `X` (area of minimal flood hazard), 85 in `X` 0.2 %, 623 in `A`, 500
in `AE`, 673 in the `AE` floodway (1,796 with `sfha_tf = T`); 2 inside the package's extent in
no polygon; every parcel on one of 18 panels (effective 2010-12-03). A brute-force even-odd
check of 300 random parcels agreed with the index on all 300.

Putnam: the statewide Florida parcel layer did not finish downloading in 20 minutes (the
server sent almost nothing), so this run used the Overture building centroids only
(`--buildings`). 41,856 buildings in `X` (area of minimal flood hazard), 531 in `X` 0.2 %, 2,083
in `A`, 2,246 in `AE`, 1 in the `AE` floodway (4,330 with `sfha_tf = T`; 2,237 have a static
BFE); 9 inside the package's extent in no polygon; every building on one of 99 panels (effective
2012-02-02).

## Cost for all states
| | Estimate | Basis |
|---|---|---|
| Download | about 43 GB | 46% of the 93.2 GB of packages (sample of 30 package directories) |
| Time to load | about 20-24 h on one process | about 0.7 MB/s from hazards.fema.gov plus the 1 s spacing (about 8 requests a package); one host, so one loader (`lake run` groups by host) |
| `flood_hazard_area` in the lake | about 28 GB | 7 bytes a vertex (3.0 MB / 441,741 and 6.3 MB / 901,254 measured); about 4.1 billion vertices (uncompressed `S_FLD_HAZ_AR.shp` is 0.70 of the packages' bytes, 16 bytes a vertex) |
| Raw responses (gzipped JSON) | about 23 GB | 5.7 bytes a vertex |
| `flood_map_panel` | under 0.1 GB | about 100 bytes a panel |
| `flood_zone_point` | about 8.5-11 GB for 150 million parcels; as much again for 160 million building centroids | 56 bytes a row (Baxter), 74 (Putnam) |
| Assignment | about 2-4 h for every parcel on one process | 27,000 points a second in Baxter, 11,000 in Putnam; large packages spend most of it building the index (24 s for 7.9 million vertices) |
| Memory | about 3.5 GB peak for a 218 MB package (fetch + normalize); the largest (`38103C`, 776 MB) took 10.4 GB and 23 minutes for fetch alone (a 1.16 GB JSON body), so it does not fit a 15 GB host through normalize | fetch keeps the package's features in memory; the few packages over about 300 MB need the streaming fetch below or a bigger host |

The polygons are most of the cost. Keeping them in the lake (like `zoning_district`) lets a new
parcel load be joined without refetching; if the lake must stay small, they could live only in
the raw responses (like the Overture footprints) and the join read them from there.

## Follow-ups
- `S_LOMR` (Letters of Map Revision areas with their own effective dates and case numbers) and
  `L_COMM_INFO` / `S_POL_AR` (community ids and NFIP dates; `L_COMM_INFO` lists repository
  addresses, offices not people) are in the same packages and not loaded yet.
- Distance from a point to the nearest zone boundary (a derived number) would let a search
  set aside points within the 1-2 m NAD83/WGS84 difference or the parcel-centroid uncertainty.
- Stream large packages feature by feature in fetch to cut the memory of the biggest ones
  (`38103C` peaked at 10.4 GB in fetch alone).
- Not added to the hosted loader's list (`lake.EXTRA_SOURCES`): the 28 GB is the owner's call.
- A refresh: the inventory's file names change when FEMA republishes a package (the date in the
  name); a rebuild of a changed package supersedes its polygons by `area_uid`, then
  `equity.flood_zones` reruns the county.
