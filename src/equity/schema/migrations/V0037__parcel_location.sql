-- Parcel locations (loop pass 4): every parcel a parcel source loads can carry one WGS84 point,
-- and its polygon where that is kept, so later layers (building footprints, flood zones,
-- wetlands, school districts, zoning) can be joined spatially.
--
--   lon, lat         decimal degrees, EPSG:4326, rounded to 7 places (about 1 cm)
--   location_method  where the point came from (docs/definitions.md):
--                    server_centroid  the ArcGIS layer's returnCentroid point
--                    ring_centroid    area-weighted centroid of the polygon rings, computed
--                                     in plain Python (adapters/parcel_location.py)
--                    source_point     a point the source publishes (point layer, point or
--                                     latitude/longitude columns)
--   geom_wkb + bbox  the polygon as ISO WKB, only where a source config keeps it; NULL
--                    otherwise (a point needs no WKB: lon/lat are the point)
--
-- One current row per (source, parcel): valid_from is the date the location was first
-- observed (excluded from change detection, like owner_snapshot.observed_on); a moved point or
-- changed polygon supersedes the row.
--
-- No adapter wrote parcel_geometry before this migration, and its rows have no point to carry
-- over: the rebuild refuses to run on a table that holds rows.
SELECT CASE WHEN count(*) > 0
            THEN error('parcel_geometry has rows; V0037 cannot carry them without a point')
       END
FROM parcel_geometry;
DROP TABLE parcel_geometry;

CREATE TABLE parcel_geometry (
    row_id           VARCHAR PRIMARY KEY,
    parcel_uid        VARCHAR NOT NULL CHECK (parcel_uid <> ''),
    lon               DOUBLE NOT NULL CHECK (lon BETWEEN -180 AND 180),
    lat               DOUBLE NOT NULL CHECK (lat BETWEEN -90 AND 90),
    location_method   VARCHAR NOT NULL CHECK (location_method IN (
                          'server_centroid', 'ring_centroid', 'source_point')),
    geom_wkb          BLOB,
    srid              INTEGER NOT NULL CHECK (srid = 4326),
    xmin DOUBLE,
    ymin DOUBLE,
    xmax DOUBLE,
    ymax DOUBLE,
    acres             DOUBLE CHECK (acres IS NULL OR acres >= 0),
    valid_from        DATE NOT NULL,
    valid_to          DATE,
    CHECK (valid_to IS NULL OR valid_to >= valid_from),
    CHECK ((geom_wkb IS NULL) = (xmin IS NULL)),
    -- provenance (required on every fact table; checked by quality.gates)
    source_record_id VARCHAR NOT NULL CHECK (source_record_id <> ''),
    source_id        VARCHAR NOT NULL CHECK (source_id <> ''),
    jurisdiction     VARCHAR NOT NULL CHECK (jurisdiction <> ''),
    record_key       VARCHAR NOT NULL CHECK (record_key <> ''),
    source_uri       VARCHAR NOT NULL CHECK (source_uri <> ''),
    retrieved_at     TIMESTAMPTZ NOT NULL,
    content_sha256   VARCHAR NOT NULL CHECK (length(content_sha256) = 64),
    fact_hash        VARCHAR,
    -- transaction time
    ingested_at      TIMESTAMPTZ NOT NULL,
    superseded_at    TIMESTAMPTZ,
    CHECK (superseded_at IS NULL OR superseded_at >= ingested_at)
);
