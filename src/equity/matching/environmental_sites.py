"""EPA sites at a lead's parcel (audit H7; docs/epa_site_parcel_proposal.md, approved by the
owner 2026-12-10).

A site (lake environmental_site: a facility in an EPA civil judicial case, and later ECHO,
Superfund and brownfield rows) is tied to a parcel by its street address only:

  site_situs_address         the site's street line + ZIP equals one parcel's property
                             (situs) address under the approved addr_key, or street line +
                             town (town_key), exactly as resolve.LOTS_SQL ties a cited
                             property address to a parcel                         -> linked
  site_situs_address_shared  the same test, but more than one parcel has that address
                             (condos, multi-lot sites)                  -> review, not linked
  site_geocoded_segment      not linked by address, but the Census-geocoded site and parcel
                             addresses share the standardized street line, TIGER segment
                             and side (as review_geo's same_segment)  -> review, not linked

No distance, radius or score. Sites outside the run's state are not compared (a street and
town can repeat across states).

`environmental_sites`: one row per matched parcel and site (sites with the same FRS registry
id are one site), with the parcel's leads (debtor_party_ids, has_auto), rule, level
('linked' or 'review'), candidate_parcels (parcels at the address), the site's programs, ids,
names, statuses and source_uris. `debtor_summary.environmental_sites` counts the linked sites
on the debtor's matched parcels. A site row says EPA tracked the location under a program:
nothing about liability or liens, and nothing is subtracted from any value.
"""

from __future__ import annotations

from pathlib import Path

import duckdb

TABLES = ["environmental_sites"]
# Sources whose environmental_site rows every run reads.
SITE_SOURCES = ["us.epa.echo.judicial_cases", "us.epa.echo.exporter"]
GEOCODER = "us.census.geocoder"

V = "VARCHAR"
SITE_COLS = {"site_uid": V, "program": V, "registry_id": V, "program_id": V, "name": V,
             "address_id": V, "status": V, "status_on": "DATE", "source_uri": V}  # fmt: skip
ADDR_COLS = {"address_id": V, "line1": V, "city": V, "state": V, "zip5": V}
GEO_COLS = {"address_id": V, "match": V, "line1": V, "zip5": V, "tiger_line_id": V, "side": V}

SQL = """
CREATE OR REPLACE TEMP TABLE es_keyed AS
WITH a AS (
    SELECT address_id, any_value(line1) AS line1, any_value(city) AS city,
           any_value(state) AS state, any_value(zip5) AS zip5
    FROM es_addr GROUP BY address_id
)
SELECT DISTINCT s.site_uid, coalesce(s.registry_id, s.site_uid) AS site_key, s.program,
       s.registry_id, s.program_id, s.name, s.status, s.status_on, s.source_uri,
       s.address_id,
       CASE WHEN street_norm(a.line1) <> '' AND a.zip5 IS NOT NULL
            THEN street_norm(a.line1) || '|' || a.zip5 END AS addr_key,
       CASE WHEN street_norm(a.line1) <> '' AND a.city IS NOT NULL
            THEN street_norm(a.line1) || '|' || upper(trim(a.city)) END AS town_key
FROM es_site s JOIN a USING (address_id)
WHERE s.site_uid IS NOT NULL{state};

CREATE OR REPLACE TEMP TABLE es_situs AS
SELECT DISTINCT pc.parcel_uid, pc.situs_address_id, sa.addr_key, sa.town_key
FROM o_parcel pc JOIN addr sa ON sa.address_id = pc.situs_address_id;

CREATE OR REPLACE TEMP TABLE es_link AS
WITH by_addr AS (
    SELECT DISTINCT k.site_key, p.parcel_uid
    FROM es_keyed k
    JOIN es_situs p ON (k.addr_key IS NOT NULL AND p.addr_key = k.addr_key)
                    OR (k.town_key IS NOT NULL AND p.town_key = k.town_key)
), n AS (
    SELECT site_key, count(DISTINCT parcel_uid) AS candidate_parcels FROM by_addr
    GROUP BY site_key
), geo AS (
    SELECT DISTINCT k.site_key, p.parcel_uid
    FROM es_keyed k
    JOIN es_geo gs ON gs.address_id = k.address_id
    JOIN es_geo gp ON gp.line1 = gs.line1 AND gp.tiger_line_id = gs.tiger_line_id
                  AND gp.side = gs.side
    JOIN es_situs p ON p.situs_address_id = gp.address_id
    WHERE k.site_key NOT IN (SELECT site_key FROM by_addr)
)
SELECT b.site_key, b.parcel_uid,
       CASE WHEN n.candidate_parcels = 1 THEN 'site_situs_address'
            ELSE 'site_situs_address_shared' END AS rule,
       CASE WHEN n.candidate_parcels = 1 THEN 'linked' ELSE 'review' END AS level,
       n.candidate_parcels
FROM by_addr b JOIN n USING (site_key)
UNION ALL
SELECT site_key, parcel_uid, 'site_geocoded_segment', 'review',
       count(*) OVER (PARTITION BY site_key)
FROM geo;

CREATE OR REPLACE TEMP TABLE environmental_sites AS
WITH lead AS (
    SELECT parcel_uid, list(DISTINCT debtor_party_id ORDER BY debtor_party_id)
               AS debtor_party_ids,
           bool_or(decision = 'auto') AS has_auto
    FROM matches WHERE parcel_uid IS NOT NULL GROUP BY parcel_uid
), site AS (
    SELECT site_key, any_value(registry_id) AS registry_id,
           list(DISTINCT program ORDER BY program) AS programs,
           list(DISTINCT program_id ORDER BY program_id) AS program_ids,
           list(DISTINCT name ORDER BY name) FILTER (WHERE name IS NOT NULL) AS names,
           list(DISTINCT status ORDER BY status) FILTER (WHERE status IS NOT NULL) AS statuses,
           max(status_on) AS last_status_on,
           list(DISTINCT source_uri ORDER BY source_uri) AS source_uris
    FROM es_keyed GROUP BY site_key
)
SELECT l.parcel_uid, lead.debtor_party_ids, lead.has_auto, l.site_key, l.rule, l.level,
       l.candidate_parcels, s.registry_id, s.programs, s.program_ids, s.names, s.statuses,
       s.last_status_on, s.source_uris
FROM es_link l JOIN lead USING (parcel_uid) JOIN site s USING (site_key)
ORDER BY l.parcel_uid, l.level, l.site_key;

CREATE OR REPLACE TEMP TABLE debtor_summary AS
WITH n AS (
    SELECT m.debtor_party_id, count(DISTINCT e.site_key) AS environmental_sites
    FROM (SELECT DISTINCT debtor_party_id, parcel_uid FROM matches
          WHERE parcel_uid IS NOT NULL) m
    JOIN environmental_sites e ON e.parcel_uid = m.parcel_uid AND e.level = 'linked'
    GROUP BY m.debtor_party_id
)
SELECT d.*, coalesce(n.environmental_sites, 0) AS environmental_sites
FROM debtor_summary d LEFT JOIN n USING (debtor_party_id);
"""


def state_postal(fips: str | None) -> str | None:
    """'36' -> 'NY'; None (or an unknown code) -> None."""
    if fips is None:
        return None
    from equity.geo import counties

    return next((c.state for c in counties() if c.state_fips == fips), None)


def compute(
    con: duckdb.DuckDBPyConnection,
    lake: Path,
    site_sources: list[str],
    state_fips: str | None = None,
) -> None:
    """`environmental_sites` and debtor_summary.environmental_sites (after match; reads
    matches, debtor_summary, o_parcel and addr)."""
    from equity.matching.resolve import _q, _view

    _view(con, "es_site", lake, site_sources, "environmental_site", SITE_COLS)
    _view(con, "es_addr", lake, site_sources, "address", ADDR_COLS)
    _view(con, "es_geo_raw", lake, [GEOCODER], "address_geocode", GEO_COLS)
    con.execute(
        "CREATE OR REPLACE TEMP VIEW es_geo AS SELECT * FROM es_geo_raw "
        "WHERE match = 'Match' AND tiger_line_id IS NOT NULL AND line1 IS NOT NULL"
    )
    postal = state_postal(state_fips)
    state = "" if postal is None else f" AND upper(coalesce(a.state, '')) = {_q(postal)}"
    con.execute(SQL.format(state=state))
