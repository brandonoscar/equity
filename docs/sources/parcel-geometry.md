# Parcel geometry (locations)

Loop pass 4: a location for every parcel we load, so later layers (building footprints, FEMA
flood zones, wetlands, opportunity zones, school districts, zoning) can be joined spatially.
Checked 2026-12-11.

## What is stored

`parcel_geometry` (V0037), one current row per (source, parcel):

| Column | Meaning |
|---|---|
| `lon`, `lat` | WGS84 decimal degrees (EPSG:4326), rounded to 7 places (about 1 cm) |
| `location_method` | `server_centroid`, `ring_centroid` or `source_point` (docs/definitions.md) |
| `geom_wkb`, `xmin..ymax` | the polygon as ISO WKB and its box, only where a config sets `keep_polygon: true`; NULL otherwise |
| `valid_from` | the date the location was first observed; an unchanged location on a later fetch is not a new row |

A point outside lon [-180, 180] / lat [-90, 90], not finite, or exactly (0, 0) is no location
(a projected coordinate or a placeholder): no row. No spatial extension or geometry library is
used; the centroid and WKB code is plain Python (`src/equity/adapters/parcel_location.py`).

## How locations are fetched

ArcGIS parcel configs (`config/states/`, `config/counties/`) carry one of:

| Config | Request | Stored |
|---|---|---|
| `location: server_centroid` | `returnCentroid=true`, `returnGeometry=false`, `geometryPrecision=7` | the server's centroid point; no polygon is downloaded |
| `location: rings` | `returnGeometry=true`, `outSR=4326`, `geometryPrecision=7` | the area-weighted centroid of the rings (all rows of the parcel), computed here; the polygon too with `keep_polygon: true` |
| `location: point` | `returnGeometry=true` on a point layer | the feature's point |
| `fields.lat` + `fields.lon`, or `fields.point` | nothing extra: the columns are attributes | the source's own point |

The choice per layer came from its metadata (2026-12-11): polygon FeatureServers that advertise
`advancedQueryCapabilities.supportsReturningGeometryCentroid` get `server_centroid`; MapServers
ignore `returnCentroid` (checked on Hawaii's layer: no centroid in the answer) and get `rings`.
On an Arkansas parcel the computed ring centroid equals the server's centroid to 7 decimals
(`tests/adapters/test_parcel_location.py`).

The shapes travel in the fetched body as a `shapes` list beside `attributes`; a body recorded
before this pass has none, and gives no locations (no error).

A parcel published as several rows takes the point of the row whose attributes are used (lowest
`order_by`); with `rings`, the rings of all its rows in the fetch. A parcel whose rows fall into
two fetch windows (`county_window`) gets a location from each window: 48 of 37,977 parcels in
the Arkansas sample below.

## Coverage

| Sources | Configs | Location |
|---|---|---|
| Statewide ArcGIS, `server_centroid` | 19: AR, CT, DE, FL, ID, IN, MA, MN metro, MT, NC, NE, NJ, NY, TN owners, UT, UT LIR, VT, WA, WI | server centroid |
| Statewide ArcGIS, `rings` | 8: CO, HI, MN, MS, NH, RI, TN, WY | computed centroid |
| Statewide ArcGIS, `point` | MD (a point layer) | source point |
| County ArcGIS, `server_centroid` | 276 | server centroid |
| County ArcGIS, `rings` | 118 | computed centroid |
| County ArcGIS, `point` | pa.philadelphia.parcels, ri.south_kingstown.parcels, me.wells.parcels | source point |
| County ArcGIS tables with coordinate columns | ca.losangeles (`CENTER_LAT`/`CENTER_LON`), la.livingston (`SV_LAT`/`SV_LON`), nh.nrpc (`ParLat_DD`/`ParLon_DD`) | source point |
| Socrata | ca.san_jose (`latitude`/`longitude`), tx.dallas_city (`the_geom` point) | source point |

20 of the `rings` configs could not be reached when the layers were surveyed (2026-12-11:
ri.statewide, wy.statewide, al.blount, al.dekalb, al.lauderdale, al.mobile, ak.juneau,
az.mohave, ca.riverside, ga.cobb, ky.campbell, ky.kenton, ky.pendleton, la.st_bernard,
md.montgomery, mo.st_charles, oh.lake, or.lane, sc.charleston, va.chesapeake_city). `rings`
works on any polygon layer; switch one to `server_centroid` once its metadata shows the
capability.

### No location (no geometry in the source)

| Source | Why | Where a location could come from |
|---|---|---|
| oh.statewide.parcels, dc.statewide, me.statewide, nd.statewide | the configured layer is a table (no geometry, no coordinate columns) | the publisher's companion polygon layer, joined by parcel id (a separate source) |
| de.sussex, or.deschutes, sc.georgetown, sd.lincoln, wa.kitsap | table layers, no coordinate columns | the county's polygon layer |
| wv.statewide.parcels | `ParcelSummary` is a table | the polygon layers of the same WV_Parcels service, by CleanParcelID |
| ny.nyc.parcels, ny.local_rolls.parcels, tx.collin.parcels | Socrata tables without coordinate columns | NYC PLUTO (lat/lon per BBL); the counties' parcel layers |
| mo.st_louis_city.parcels, tx.navarro.parcels, tx.archer.parcels, tx.dawson.parcels, tx.eastland.parcels, tx.houston.parcels, tx.winkler.parcels, tx.smith.parcels, tx.johnson.parcels, tx.guadalupe.parcels, tx.liberty.parcels, tx.wichita.cad_roll, tx.atascosa.parcels, tx.brown.parcels, tx.midland.parcels, tx.hood.parcels, tx.galveston.cad_roll, tx.cameron.cad_roll, tx.jefferson.cad_roll, tx.orange.parcels | CSV rolls without coordinate columns (headers read 2026-12-11) | the City's PARCELS shapefile; StratMap polygons |
| tx.statewide.parcels | county shapefile zips: geometry is in the `.shp`, not read yet | a plain-Python `.shp` reader (record i of the `.shp` is row i of the `.dbf`) |
| il.cook.parcels, ia.polk.parcels, in.dlgf.parcels, CAD rolls (Dallas, Harris, Travis), hi.honolulu/maui owners, pa.allegheny, ri.providence, md.prince_georges, wv.monongalia | their own adapters (tables, text files, pages): not wired | Cook's parcel universe (lat/lon), Polk's parcel layer, the statewide polygon layers (HI, MD) by parcel id |

## Cost (live, 2026-12-11)

| Sample | Parcels | Mode | Fetch time | Response body | Lake `parcel_geometry` |
|---|---|---|---|---|---|
| Arkansas, Baxter County (05005), FeatureServer, 200 per page | 37,977 | none | 240.6 s | 10.60 MB | - |
| same | 37,977 | `server_centroid` | 226-243 s | 12.04 MB (+14%, ~38 B per parcel) | 4.26 MB (112 B per row); lake total 22.2 -> 26.5 MB |
| Hawaii, Kauai County (15007), MapServer, 1000 per page | 25,119 | none | 38.9 s | 1.76 MB | - |
| same | 25,119 | `rings` | 42.7-49.9 s (+10-28%) | 18.99 MB (10.8x); 4.41 MB gzipped raw | 2.75 MB centroid only (109 B per row); 8.96 MB with the polygon (357 B per row) |

The server centroid costs no measurable fetch time (the fetch is bound by the one-request-per-
second politeness interval, not by bytes). Rings cost about 10x the response bytes and up to a
quarter more time. In the lake, a location row is about 110 bytes, nearly all of it the
row's ids and provenance (the point itself is 16 bytes).

All-states estimate, at about 150 million US parcels: centroids about 16.5 GB of Parquet;
with polygons kept everywhere about 54 GB. Server centroids add about 6 GB to the raw
responses (uncompressed); if every layer were a `rings` layer the raw responses would be about
26 GB gzipped in all (176 B per parcel). That is why `keep_polygon` stays off by default and `server_centroid` is used
wherever the server offers it.
