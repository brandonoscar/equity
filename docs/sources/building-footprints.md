# Building footprints (`us.overture.buildings`)

Checked 2026-12-10. Cost: $0. No login, key or requester-pays.

## Source
| | |
|---|---|
| Publisher | Overture Maps Foundation, buildings theme (`theme=buildings/type=building`), monthly releases (read: `2026-11-18.0`) |
| Access | GeoParquet on public S3 (`overturemaps-us-west-2`, HTTPS) and Azure (`overturemapswestus2`); STAC catalog at `stac.overturemaps.org` names the latest release and indexes every file with its bbox (`<release>/collections.parquet`) |
| Licence | Theme: ODbL (OpenStreetMap contributors; Microsoft Global ML Building Footprints, licensed by Microsoft under ODbL). Esri Community Maps and Google Open Buildings rows: CC BY 4.0. Attribution and ODbL share-alike apply to a database made from it (docs.overturemaps.org/attribution) |
| robots.txt | none on the S3 or STAC hosts (404) |
| County boundaries | U.S. Census Bureau TIGERweb `State_County` layer 1 (public domain), one county per request by GEOID |
| Size | 512 building files, 2.54 billion buildings worldwide (278 GB); files covering the US hold about 150 to 180 million |

**Model-derived rows.** Overture merges OpenStreetMap (mapped by people) with Microsoft's and
Google's footprints, which those publishers produced with machine-learning models from
imagery, and Microsoft's model-estimated heights. Loading a published dataset is not a model
in this project's runtime (`ci/check_no_ai.py` is about our code), but a reader must be able to
tell the two apart: every row keeps `datasets` (the datasets the footprint comes from, as the
publisher names them: `OpenStreetMap`, `Microsoft ML Buildings`, `Esri Community Maps`,
`Google Open Buildings`...) and `height_dataset`. The publisher's per-building model confidence
is left in the raw extract and not loaded. Microsoft's US Building Footprints and Global ML
Building Footprints are not read separately: Overture already carries them with attribution.

## What is loaded (`building_footprint`, migration V0036)
One row per building, partitioned by county (`county_fips`): the building is in the county
whose TIGERweb boundary contains its centroid, so no building is counted twice at a county
line. Columns: `building_uid` (Overture GERS id), `release`, `feature_version`, `datasets`,
`centroid_lon` / `centroid_lat`, `footprint_m2`, `height_m` and `height_dataset`, `num_floors`,
`num_floors_underground`, `is_underground`, `subtype` and `class` (as given). Centroid and area
are computed from the footprint by written formulas (`overture_buildings.footprint_centroid`,
`footprint_area_m2`: within 0.004% of DuckDB's geodesic `ST_Area_Spheroid`, and the same
centroid as `ST_Centroid` to 1e-13 degrees, on all 57,756 buildings of the live load). The
footprint polygon itself stays in the raw extract under `data/raw/us.overture.buildings/`.

Fetching needs DuckDB's `httpfs` and `spatial` extensions (downloaded from
extensions.duckdb.org on first use; reachable from the hosted environment on 2026-12-10).
normalize() needs neither.

    uv run python -m equity.ingest us.overture.buildings --partition county_fips=39163
    uv run python -m equity.lake build us.overture.buildings     # every county (3,143 parts)

## Live load, 2026-12-10 (release 2026-11-18.0)
| County | Buildings | From Microsoft ML / OSM | With height | Total footprint | Largest | Time |
|---|---|---|---|---|---|---|
| Vinton County, OH (39163) | 11,030 | 7,945 / 3,085 | 9,735 (all Microsoft ML) | 1,719,454 m² | 11,296 m² | 9 s |
| Putnam County, FL (12107) | 46,726 | 34,530 / 12,196 | 27,932 (all Microsoft ML) | 9,277,017 m² | 155,744 m² | 14 s |

Floors are rare (11 of 11,030 in Vinton, 18 of 46,726 in Putnam); in Vinton subtype is given
for 381 buildings and class for 365.

## All states
About 3,500 buildings a second end to end on one process (fetch, normalize, load; Putnam),
so about 13 hours for 160 million buildings on one process, or 2 to 3 hours with `lake run
--max-parallel 6` (each county reads only the row groups its bbox meets). Storage: about 250 bytes a building in the lake (`building_footprint` 175,
`source_record` 75, zstd Parquet), so about 40 GB; the raw extracts with footprints add about
100 bytes a building (about 17 GB). The scratch DB of one county is deleted after export, so
local disk needs only the largest county (Los Angeles, about 3 million buildings, under 2 GB).
Not added to the hosted loader's list (`lake.EXTRA_SOURCES`) yet: the size is the owner's call.

## Gap: per-parcel building facts
Per-parcel facts (count of buildings, total and largest footprint, height) are derived facts
from a spatial join of footprints to parcel polygons. They are **not computed**: no adapter
loads parcel geometry (`parcel_geometry` is empty; the parcel layers are read without
geometry) and no parcel has a point either. The footprint centroids are stored so the join is
one point-in-polygon pass once parcel polygons are loaded (ArcGIS parcel layers can return
them with `returnGeometry=true`). Until then `building_count`, `building_footprint_m2`,
`largest_building_m2` and `building_height_m` are not in the derived-fact vocabulary, and
nothing assigns a building to a parcel by address or by guess.
