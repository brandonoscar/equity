# Substations and the PJM interconnection queue (`facility`, `rule_output`; P39)

Checked 2026-12-15. Cost: $0. No login, no key, no token.

A developer-sale screen only: for a debtor's parcel, how far the nearest mapped electrical
substation is, and how many PJM interconnection-queue requests name the parcel's county. Both
are context, never a ranking signal: nothing stores a near / far label, and no score uses them.
Every value is defined in `docs/definitions.md` ("Substations and the PJM queue").

## Tables (no migration)
| Table | Rows | Notes |
|---|---|---|
| `facility` (V0054) | `facility_kind = 'substation'` from `us.osm.power_substations`; `facility_kind = 'interconnection_request'` from `us.pjm.interconnection_queue` | `facility_kind` is free text by design ("a new register adds kinds without rebuilding the table") |
| `rule_output` (V0007) | rule `parcel_substation_distance` v1 (subject `parcel`) and rule `pjm_queue_county_count` v1 (subject `county`), from `equity.substation_distance` | the result is JSON; `citations` name the parcel, its point row and the substation, or every request counted |

`parcel_well_distance` (V0041) has its own typed table; a typed table for these facts would need a
migration, which this batch does not add. `rule_output` is the schema's generic rule table, and
the files are written the way the well join writes its own (`equity.well_distance.write`: rows
checked against the migrated schema, one zstd Parquet per county under the source's lake folder).

## Sources

### `us.osm.power_substations`: OpenStreetMap substations (`equity.adapters.osm_substations`)
- **Data**: every OSM node, way and relation tagged `power=substation` inside the state's
  administrative boundary (`ISO3166-2` = `US-<state>`), with its tags.
- **States**: the 13 states PJM serves wholly or in part (DE, IL, IN, KY, MD, MI, NC, NJ, OH,
  PA, TN, VA, WV) and DC. All are states the repo already covers. One partition for all of them
  (one query per state, 20 s apart), because an element on a state line comes back for both
  states and the partitions of one source must not share domain keys.
- **Licence**: © OpenStreetMap contributors, Open Database License 1.0
  (https://www.openstreetmap.org/copyright). Anything shown from these rows carries that
  attribution; a database derived from them and made public is itself ODbL (share-alike). The
  attribution is in the adapter's `source` row (`terms_summary`) and its module docstring.
- **Host**: the Overpass API instance at `overpass.private.coffee` (formerly
  `overpass.kumi.systems`). Its usage policy on the OSM wiki's Overpass API page: "Feel free to
  use our service in any project, there is no rate limit in place. Please notify us in advance
  if you intend to use our service in a large scale project." 14 queries a build is not large
  scale. robots.txt: 404 (no rules). Nothing names Claude, ClaudeBot or Anthropic.
- **Not used**:
  - `overpass-api.de` (FOSSGIS, the main instance): its usage policy allows one-off queries and
    OSM QA scripts and says commercial use is against the policy "in pretty much all cases";
    it also reset every connection from this environment on 2026-12-15 (robots.txt unread).
  - Geofabrik state extracts (`download.geofabrik.de`): .pbf needs a parser that is not a
    dependency (`pyproject.toml` is protected), and the host reset every connection from this
    environment on 2026-12-15.
  - HIFLD Open (retired 2025): an ArcGIS Online search on 2026-12-15 finds only copies of the
    old Electric Substations layer saved by unrelated accounts (e.g. "HIFLD Electric
    Substations", last modified 2023-10; "Electric_Substations - entire US", 2018), frozen at
    the copy date, with no maintainer and mostly no licence text. Not relied on.
- **Point**: a node's coordinates; for a way or relation, the `center` Overpass returns (the
  centre of the element's bounding box, not an area-weighted centroid). A relation without a
  printed center gets no point and is not searched.
- **Extract date**: each state answer's `osm3s.timestamp_osm_base` (the moment of the OSM data
  the answer reflects), stored as the facility's `valid_from` (UTC date).
- **Fixtures**: synthetic (`tests/fixtures/adapters/us.osm.power_substations/limit-4.json`,
  made-up ids and coordinates, names pseudonymized): 4 elements, 3 substations (a node, a way
  with a center, a relation with none) and one `power=plant` that is skipped.
- **Live build on 2026-12-15**: not run. The instance answered HTTP 200 with an Overpass
  runtime error (`open64: ... osm3s_osm_base`, its database not mounted) three times between
  about 10:00 and 11:00 UTC; the adapter refuses such an answer. Run
  `uv run python -m equity.lake build us.osm.power_substations` once
  `uv run python -m equity.adapters.health` (or one manual query) shows it answering.

### `us.pjm.interconnection_queue`: PJM's queue, saved by hand (`equity.adapters.pjm_queue`)
- **Data**: the Serial Service Request Status page
  (`www.pjm.com/planning/service-requests/serial-service-request-status`) and its "Export to
  Excel" workbook (PlanningQueues.xlsx): queue number, project name, state, county, status,
  transmission owner, MW figures (MFO, MW Energy, MW Capacity), fuel, project type, and the
  submitted, projected / actual in-service and withdrawal dates.
- **robots.txt** (`www.pjm.com`): disallows only CMS and admin paths (`/sitecore`, `/xsl/`,
  `/temp/`, `/App_*`, `/PJMWebToolsAdmin/`, ...); the page is allowed. `services.pjm.com`
  robots.txt: 404.
- **Terms** (`pjm.com/about-pjm/legal.aspx`): a warranty and liability disclaimer; access
  "does not confer any license or ownership interest in either the form or content of the
  website", PJM reserves its rights; no clause on automated access. Rows stay in the private
  lake; fixtures are synthetic.
- **Why hand-saved**: the page's table and export button call `services.pjm.com/PJMPlanningApi`
  with an API subscription key carried in the page's script. This project does not call an API
  with a key it was not issued (the attempt was refused in review on 2026-12-15), and PJM Data
  Miner 2 needs a registered account. So the adapter reads the workbook a person exports in a
  browser and saves to `data/manual/us.pjm.interconnection_queue/` (the newest `.xlsx` or `.csv`
  there, or `path=`). Columns are matched by header text; a file without a queue-number, state,
  county or status column is refused with the headers it has.
- **Stored**: every column of every row, as printed, in the raw record. In `facility`: the
  queue number (`facility_uid` `pjm-queue:<number>`), project name, county (FIPS from the
  county PJM names; empty for several counties), fuel (`sector`), MW Energy (`capacity_mw`),
  submitted date (`valid_from`; the file's save date when none is printed) and withdrawal date
  (`valid_to`). PJM's status words, in-service dates, transmission owner and the other MW
  figures have no `facility` column: see the proposed DDL below.
- **Not geocoded**: PJM prints a state and county, not a point; project names are not
  geocoded.
- **Fixtures**: synthetic (`limit-5.json`, queue numbers `ZZ1-*`, names `TESTOWNER ...`): 4
  requests (Monroe County OH twice, one withdrawn; a two-county PA row; a VA county name that
  does not resolve) and a repeated queue number that is kept once.
- **Live build**: none (no file saved yet). Alternative without a key: Lawrence Berkeley
  National Laboratory's "Queued Up" dataset (emp.lbl.gov/queues) publishes every ISO's queue
  with state, county, status, type, MW and dates once a year; not added here.

## The join (`equity.substation_distance`)
`uv run python -m equity.substation_distance --county 39111` reads the county's current
`parcel_geometry` points, every current substation of each substation source (deduplicated by
`facility_uid`), and the county's queue requests, and writes
`data/lake/<source>/rule_output/parcel_substation_distance-<fips>.parquet` and
`data/lake/<source>/rule_output/pjm_queue_county_count-<fips>.parquet`. Plain Python, no
spatial library: the grid nearest-neighbour search of `equity.well_distance` (`NearestIndex`,
now generic over any point with a row id). Substations of every loaded state are searched, so a
parcel by a state line finds one across it; a county in a state the source did not load gets
no row (it would be measured to a far state).

A search picks its own distance, e.g. parcels within 2 km of a mapped substation:
`rule_id = 'parcel_substation_distance' AND (result->>'nearest_distance_m')::DOUBLE <= 2000`.

## Proposed DDL (for the owner; not added)
A typed table for the distance, like `parcel_well_distance`, and one for the queue's own
fields, so PJM's status words and dates are columns rather than raw-record text:

```sql
-- V00xx__substations_pjm_queue.sql (proposal)
CREATE TABLE parcel_substation_distance (
    row_id                    VARCHAR PRIMARY KEY,
    rule_id                   VARCHAR NOT NULL CHECK (rule_id <> ''),
    rule_version              VARCHAR NOT NULL CHECK (rule_version <> ''),
    computed_on               DATE NOT NULL,
    parcel_uid                VARCHAR NOT NULL CHECK (parcel_uid <> ''),
    subject_source_id         VARCHAR NOT NULL CHECK (subject_source_id <> ''),
    subject_row_id            VARCHAR NOT NULL CHECK (subject_row_id <> ''),
    county_fips               VARCHAR NOT NULL CHECK (length(county_fips) = 5),
    point_method              VARCHAR NOT NULL CHECK (point_method IN (
                                  'server_centroid', 'ring_centroid', 'source_point')),
    lon                       DOUBLE NOT NULL CHECK (lon BETWEEN -180 AND 180),
    lat                       DOUBLE NOT NULL CHECK (lat BETWEEN -90 AND 90),
    substation_source_id      VARCHAR NOT NULL CHECK (substation_source_id <> ''),
    substations_searched      INTEGER NOT NULL CHECK (substations_searched >= 1),
    nearest_facility_row_id   VARCHAR NOT NULL CHECK (nearest_facility_row_id <> ''),
    nearest_facility_uid      VARCHAR NOT NULL CHECK (nearest_facility_uid <> ''),
    nearest_substation_tag    VARCHAR,
    nearest_voltage           VARCHAR,          -- the OSM voltage tag, as tagged
    nearest_distance_m        DOUBLE NOT NULL CHECK (nearest_distance_m >= 0),
    extract_date              DATE NOT NULL
);

CREATE TABLE interconnection_request (
    row_id               VARCHAR PRIMARY KEY,
    queue_id             VARCHAR NOT NULL CHECK (queue_id <> ''),
    project_name         VARCHAR,
    state                VARCHAR,
    county_name          VARCHAR,              -- as printed (may name several counties)
    county_fips          VARCHAR CHECK (county_fips IS NULL OR length(county_fips) = 5),
    status               VARCHAR,              -- PJM's own word (Active, In Service, ...)
    transmission_owner   VARCHAR,
    fuel                 VARCHAR,
    project_type         VARCHAR,
    mfo_mw               DOUBLE CHECK (mfo_mw IS NULL OR mfo_mw >= 0),
    mw_energy            DOUBLE CHECK (mw_energy IS NULL OR mw_energy >= 0),
    mw_capacity          DOUBLE CHECK (mw_capacity IS NULL OR mw_capacity >= 0),
    submitted_on         DATE,
    projected_in_service_on DATE,
    actual_in_service_on DATE,
    withdrawn_on         DATE,
    valid_from           DATE NOT NULL,
    valid_to             DATE,
    CHECK (valid_to IS NULL OR valid_to >= valid_from),
    -- provenance (required on every fact table; checked by quality.gates)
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
```
With it, `catalog.py` would add `FactTable("interconnection_request", ("queue_id",
"valid_from"), interval=True)`, the PJM adapter would emit those rows beside (or instead of)
the facility rows, and `pjm_queue_county_count` would count by `status`. The `source.kind`
list would also gain a kind for these sources (today `building` for OSM and `sos` for PJM, the
nearest existing kinds).
