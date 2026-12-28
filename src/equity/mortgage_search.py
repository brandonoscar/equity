"""Was a county searched for mortgages? One rule for the match and the search index (exact, no
AI).

Equity is a value less the mortgages found on the parcel, so it is only known where the loaded
mortgages can be found by parcel. For each county (the parcel id's FIPS prefix), over the
recorder sources that tie at least one mortgage or deed of trust to a parcel there: the share
of those sources' mortgages that are tied to any parcel.

  searched         at least SEARCHED_SHARE of them
  partly_searched  at least one, but less than that: a mortgage not found on a parcel is not
                   "no mortgage", so no equity is claimed (equity_partial_est keeps the figure
                   under its own name)
  (no row)         no mortgage is tied to a parcel there. Deeds or releases alone, however many
                   are tied, do not count: they do not show what is owed.

The share is the source's, not the county's: a source of several counties (New York City's) has
one share for all of them. A share of 100% is not asked for, because every index has a few
mortgages with no parcel on them (measured 2026-12-27: Utah County 99.7%, Sussex DE 96.8%,
Philadelphia 88.5%, Indian River FL 72.9%, Hamilton OH 32.5%, Horry SC 0.1%).
"""

from __future__ import annotations

SEARCHED_SHARE = 0.95
MORTGAGES = "('MORTGAGE', 'DEED_OF_TRUST')"


def county_sql(instruments: str, lots: str, key: str) -> str:
    """SELECT of (fips, mortgages, tied, status). `instruments` has source_id, instrument_uid
    and doc_type, one row per document; `lots` has instrument_uid and parcel_uid; `key` is the
    column list they join on."""
    return f"""
        WITH tied AS (
            SELECT DISTINCT i.source_id, i.instrument_uid, left(x.parcel_uid, 5) AS fips
            FROM {lots} x JOIN {instruments} i USING ({key})
            WHERE i.doc_type IN {MORTGAGES} AND x.parcel_uid IS NOT NULL
        ), here AS (
            SELECT DISTINCT source_id, fips FROM tied
        ), by_source AS (
            SELECT source_id, count(*) AS n FROM {instruments}
            WHERE doc_type IN {MORTGAGES} GROUP BY source_id
        ), tied_by_source AS (
            SELECT source_id, count(DISTINCT instrument_uid) AS n FROM tied GROUP BY source_id
        )
        SELECT here.fips, CAST(sum(s.n) AS BIGINT) AS mortgages,
               CAST(sum(t.n) AS BIGINT) AS tied,
               CASE WHEN sum(t.n) >= {SEARCHED_SHARE} * sum(s.n) THEN 'searched'
                    ELSE 'partly_searched' END AS status
        FROM here JOIN by_source s USING (source_id) JOIN tied_by_source t USING (source_id)
        GROUP BY here.fips"""  # noqa: S608
