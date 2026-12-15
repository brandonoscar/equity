-- FEMA flood zones (National Flood Hazard Layer): the flood hazard area polygons and FIRM
-- panels FEMA publishes per county or community package (source us.fema.nfhl), and the zone
-- each parcel point or building centroid lies in (equity.flood_zones). docs/definitions.md
-- defines every column; docs/sources/flood-zones.md says where they come from.
--
-- Geometry is the shapefile's rings as JSON ([[[lon, lat], ...], ...], outer rings and holes
-- in one list; the even-odd rule subtracts holes), in the package's own geographic datum
-- (coord_datum, NAD83 for every package read so far), rounded to 6 decimals, with its
-- bounding box for prefiltering. Numbers FEMA marks as null (-9999, -8888) and dates it marks
-- as null or not applicable (9999-09-09, 8888-08-08) are stored as NULL.

-- One S_FLD_HAZ_AR polygon as FEMA publishes it.
CREATE TABLE flood_hazard_area (
    row_id        VARCHAR PRIMARY KEY,
    area_uid      VARCHAR NOT NULL CHECK (area_uid <> ''),  -- package DFIRM id + FLD_AR_ID
    package_file  VARCHAR NOT NULL CHECK (package_file <> ''),  -- e.g. 05005C_20101203.zip
    package_date  DATE NOT NULL,              -- the date in the package's file name
    dfirm_id      VARCHAR,
    version_id    VARCHAR,
    fld_ar_id     VARCHAR,
    study_typ     VARCHAR,
    fld_zone      VARCHAR,                    -- as given: A, AE, AH, AO, VE, X, D, OPEN WATER...
    zone_subty    VARCHAR,                    -- as given: FLOODWAY, 0.2 PCT ANNUAL CHANCE...
    sfha_tf       VARCHAR,                    -- as given: T or F
    static_bfe    DOUBLE,
    v_datum       VARCHAR,
    depth         DOUBLE,
    len_unit      VARCHAR,
    velocity      DOUBLE,
    vel_unit      VARCHAR,
    ar_revert     VARCHAR,
    ar_subtrv     VARCHAR,
    bfe_revert    DOUBLE,
    dep_revert    DOUBLE,
    dual_zone     VARCHAR,
    source_cit    VARCHAR,
    coord_datum   VARCHAR NOT NULL CHECK (coord_datum IN ('NAD83', 'WGS84')),
    geom_rings    VARCHAR NOT NULL CHECK (geom_rings <> ''),
    vertex_count  INTEGER NOT NULL CHECK (vertex_count >= 3),
    xmin DOUBLE NOT NULL,
    ymin DOUBLE NOT NULL,
    xmax DOUBLE NOT NULL,
    ymax DOUBLE NOT NULL,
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

-- One S_FIRM_PAN polygon: a Flood Insurance Rate Map panel and its effective date.
CREATE TABLE flood_map_panel (
    row_id        VARCHAR PRIMARY KEY,
    panel_uid     VARCHAR NOT NULL CHECK (panel_uid <> ''),  -- package DFIRM id + FIRM_PAN
    package_file  VARCHAR NOT NULL CHECK (package_file <> ''),
    package_date  DATE NOT NULL,
    dfirm_id      VARCHAR,
    version_id    VARCHAR,
    firm_pan      VARCHAR,                    -- panel number as printed, e.g. 05005C0075E
    panel_typ     VARCHAR,                    -- as given: Countywide, Panel Printed...
    eff_date      DATE,                       -- the panel's effective date
    pre_date      DATE,                       -- its preliminary date
    suffix        VARCHAR,
    scale         VARCHAR,
    pnp_reason    VARCHAR,
    coord_datum   VARCHAR NOT NULL CHECK (coord_datum IN ('NAD83', 'WGS84')),
    geom_rings    VARCHAR NOT NULL CHECK (geom_rings <> ''),
    vertex_count  INTEGER NOT NULL CHECK (vertex_count >= 3),
    xmin DOUBLE NOT NULL,
    ymin DOUBLE NOT NULL,
    xmax DOUBLE NOT NULL,
    ymax DOUBLE NOT NULL,
    source_record_id VARCHAR NOT NULL CHECK (source_record_id <> ''),
    source_id        VARCHAR NOT NULL CHECK (source_id <> ''),
    jurisdiction     VARCHAR NOT NULL CHECK (jurisdiction <> ''),
    record_key       VARCHAR NOT NULL CHECK (record_key <> ''),
    source_uri       VARCHAR NOT NULL CHECK (source_uri <> ''),
    retrieved_at     TIMESTAMPTZ NOT NULL,
    content_sha256   VARCHAR NOT NULL CHECK (length(content_sha256) = 64),
    fact_hash        VARCHAR,
    ingested_at      TIMESTAMPTZ NOT NULL,
    superseded_at    TIMESTAMPTZ,
    CHECK (superseded_at IS NULL OR superseded_at >= ingested_at)
);

-- Derived: which flood hazard area polygon (and FIRM panel) contains a parcel point or a
-- building centroid, by the even-odd point-in-polygon rule (equity.flood_zones, rule
-- flood_zone.point_in_polygon). One row per (point, containing polygon); a point that lies
-- inside the extent of a loaded package but in none of its polygons gets one row with no
-- area (area_row_id NULL). A point outside every loaded package's extent gets no row.
-- The zone columns are copies of the cited flood_hazard_area row, for searching.
CREATE TABLE flood_zone_point (
    row_id            VARCHAR PRIMARY KEY,
    rule_id           VARCHAR NOT NULL CHECK (rule_id <> ''),
    rule_version      VARCHAR NOT NULL CHECK (rule_version <> ''),
    computed_on       DATE NOT NULL,
    subject_kind      VARCHAR NOT NULL CHECK (subject_kind IN ('parcel', 'building')),
    subject_id        VARCHAR NOT NULL CHECK (subject_id <> ''),  -- parcel_uid / building_uid
    subject_source_id VARCHAR NOT NULL CHECK (subject_source_id <> ''),
    subject_row_id    VARCHAR NOT NULL CHECK (subject_row_id <> ''),  -- parcel_geometry / building_footprint row
    county_fips       VARCHAR NOT NULL CHECK (length(county_fips) = 5),
    point_method      VARCHAR NOT NULL CHECK (point_method IN (
                          'server_centroid', 'ring_centroid', 'source_point',
                          'building_centroid')),
    lon               DOUBLE NOT NULL CHECK (lon BETWEEN -180 AND 180),
    lat               DOUBLE NOT NULL CHECK (lat BETWEEN -90 AND 90),
    in_hazard_area    BOOLEAN NOT NULL,       -- a flood_hazard_area polygon contains the point
    area_row_id       VARCHAR,
    area_uid          VARCHAR,
    package_file      VARCHAR,
    package_date      DATE,
    dfirm_id          VARCHAR,
    fld_zone          VARCHAR,
    zone_subty        VARCHAR,
    sfha_tf           VARCHAR,
    static_bfe        DOUBLE,
    v_datum           VARCHAR,
    depth             DOUBLE,
    len_unit          VARCHAR,
    panel_row_id      VARCHAR,                -- the flood_map_panel polygon containing the point
    firm_pan          VARCHAR,
    panel_eff_date    DATE,
    packages_searched VARCHAR[] NOT NULL CHECK (len(packages_searched) >= 1),
    CHECK (in_hazard_area = (area_row_id IS NOT NULL)),
    CHECK ((area_row_id IS NULL) = (area_uid IS NULL)),
    CHECK (panel_row_id IS NOT NULL OR (firm_pan IS NULL AND panel_eff_date IS NULL))
);
