"""Mortgages recorded against lots their borrower does not own (exact rules, no AI).

A gas company borrows against its leases and the recorder lists every leased lot on the one
mortgage: in Butler County, Pennsylvania, one 2018 mortgage is on 13,228 lots, most of them
people's homes. The home's owner does not owe it, and it binds the company's lease or mineral
interest, not the house. Counted as a loan on the home, it turns real equity into minus hundreds
of millions. Pipelines' and utilities' easements read the same way.

A mortgage or deed of trust is taken for one of these only when the records show it:

  many lots   it is recorded on at least MIN_LOTS lots
  holders     a lot's holder is who its deeds and its owners of record name: the grantees of the
              last deed recorded by the mortgage's day, else the grantors of the first one after
              it. Mineral, royalty, lease and right-of-way deeds say nothing of who owns the
              surface: they only keep the loan counted on a lot where one names the borrower
  others      at least MIN_OTHERS lots' holders, counted by distinct first word, share no name
              with any of its borrowers
  trade       a borrower's name says energy, oil, gas, a pipeline, mining and the like (TRADE). That
              the owners share no name with it is not proof by itself: a parent company borrows
              on lots its subsidiaries hold, and a purchase deed may not be loaded
  not its own its borrowers are named in a deed of, or as owner of, at most MAX_OWN of the lots
              with a holder. So a developer's or a landlord's mortgage on its own lots is never
              one, though it sold them all later or its deeds were recorded after the loan

Then the lot itself is checked. Where a deed, an owner of record or a smaller mortgage gives one
of the borrower's names, the loan stays an ordinary open mortgage there. Where the names are all
others, the borrower does not own the lot (`holder_known` true). Where the index names nobody for
the lot, its owner can't be told (`holder_known` false): the loan is not counted as the owner's,
and the lot's equity is left unknown.

Two names are one here when they share a word that is not a common company word, or begin alike as
printed, with spaces, points and common words taken out ("A F E" and "AFE"). That errs towards
calling the borrower the owner, which leaves the mortgage counted. A loan with a borrower whose name
is missing or only common words is left counted too.

`build` writes `other_interest_lots` in the search index, one row per mortgage and lot. The lien
stack lists those mortgages apart (`other_interest_loans`) and no total, rank or equity figure
counts them. What the lease or easement itself does to the lot's value is not in the records.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping

import duckdb

MIN_LOTS = 10
MIN_OTHERS = 10
MAX_OWN = 0.1

# no two owners are told apart, or taken for one, by these
COMMON = tuple(
    """ACQUISITION ADVISORS AKA AND APARTMENTS ASSETS ASSOC ASSOCIATES ASSOCIATION AUTHORITY BANK
    BROS BUILDERS CAPITAL CITY CO COMPANY CONSTRUCTION CONTRACTING CORP CORPORATION COUNTY DBA
    DEV DEVELOPERS DEVELOPMENT ENERGY ENTERPRISES ENTERS EQUITIES ESTATE ESTATES ETAL ETUX
    EXPLORATION FAMILY FARM FARMS FINANCIAL FIRST FOR FUND GAS GROUP HOLDING HOLDINGS HOME
    HOMES HOUSING INC INTERNATIONAL INVESTMENT INVESTMENTS INVESTORS LAND LIMITED LIVING LLC
    LLP LP LTD MANAGEMENT MIDSTREAM NATIONAL NEW NORTH NORTHERN OIL PARTNERS PARTNERSHIP
    PENNSYLVANIA PIPELINE PRODUCTION PROP PROPERTIES PROPERTY REAL REALTY RENTALS RES
    RESOURCES REVOCABLE SERVICES SERVS SOUTH STATE THE TOWNSHIP TRS TRUST TRUSTEE USA VENTURES
    WEST""".split()  # noqa: SIM905
)

NOT_SURFACE = r"MINERAL|ROYALT|\bOIL\b|\bGAS\b|\bO ?& ?G\b|\bLEASE|RIGHT.OF.WAY"
SURE = (r"ENERGY|PIPE ?LINE|MIDSTREAM|UPSTREAM|\bPETROLEUM\b|\bDRILLING\b|\bEXPLORATION\b"
        r"|\bGAS TRANSMISSION\b")  # fmt: skip
# these can be a place's name too, so they say nothing beside a word for homes, a place, a church
TRADE = (r"\bGATHERING\b|\bMINERALS?\b|\bROYALT(Y|IES)\b|\bMINING\b|\bTRANSMISSION\b"
         r"|\bOIL\b|\bGAS\b|\bCOAL\b")  # fmt: skip
NOT_TRADE = (r"\b(HOMES?|HOUSING|APARTMENTS?|APTS?|RENTALS?|VILLAGE|ESTATES?|REALTY|PROPERT(Y|IES)"
             r"|BUILDERS?|CONDOMINIUMS?|TOWNHOMES?|CHURCH|MINISTR(Y|IES)|SPRINGS?|CREEK|RUN|RIDGE"
             r"|HILLS?|VALLEY|PARK|LODGE|INN|HOTELS?|STORAGE)\b")  # fmt: skip
# said of a company only on this many lots or more: others use the word too
TRADE_MANY, MANY_LOTS = r"\bRESOURCES\b", 100

# A name's words that can tell two owners apart, and how it begins as printed: one of these in
# common makes two names one.
PLAIN = f"""list_filter(regexp_split_to_array(regexp_replace(upper(n.raw_name), '[.'']', '', 'g'),
    '[^A-Z0-9]+'), lambda w: w <> '' AND NOT list_contains([{
    ", ".join(f"'{w}'" for w in COMMON)
}], w))"""
WORDS = f"""list_distinct(list_concat(list_filter({PLAIN}, lambda w: length(w) >= 3),
    list_filter(['=' || left(array_to_string({PLAIN}, ''), 6)], lambda w: w <> '=')))"""

SQL = f"""
CREATE OR REPLACE TEMP TABLE oi_loan AS
SELECT x.source_id, x.instrument_uid, any_value(i.recorded_on) AS on_,
       count(DISTINCT x.parcel_uid) AS lots
FROM instrument_parcels x JOIN instruments i USING (source_id, instrument_uid)
WHERE i.doc_type IN ('MORTGAGE', 'DEED_OF_TRUST') AND x.parcel_uid IS NOT NULL
GROUP BY x.source_id, x.instrument_uid
HAVING count(DISTINCT x.parcel_uid) >= {MIN_LOTS} AND any_value(i.recorded_on) IS NOT NULL;
CREATE OR REPLACE TEMP TABLE oi_lot AS
SELECT DISTINCT x.source_id, x.instrument_uid, x.parcel_uid
FROM instrument_parcels x JOIN oi_loan USING (source_id, instrument_uid)
WHERE x.parcel_uid IS NOT NULL;
CREATE OR REPLACE TEMP TABLE oi_at AS SELECT DISTINCT parcel_uid FROM oi_lot;
CREATE OR REPLACE TEMP TABLE oi_doc AS
WITH d AS (
    SELECT DISTINCT x.parcel_uid, i.source_id, i.instrument_uid, i.recorded_on,
           i.doc_type = 'DEED' AS deed, NOT coalesce(regexp_matches(upper(i.doc_type_raw),
             '{NOT_SURFACE}') AND upper(i.doc_type_raw) NOT LIKE '%WITH%', false) AS surface
    FROM instrument_parcels x JOIN oi_at USING (parcel_uid)
    JOIN instruments i USING (source_id, instrument_uid)
    WHERE i.doc_type IN ('DEED', 'MORTGAGE', 'DEED_OF_TRUST'))
SELECT * FROM d WHERE deed OR (source_id, instrument_uid) NOT IN (
    SELECT (source_id, instrument_uid) FROM oi_loan);
-- every name that tells whose a lot is: [deed, role] of its deeds, the borrowers of its smaller
-- mortgages, its owners of record; and the borrowers of the mortgages looked at
CREATE OR REPLACE TEMP TABLE oi_party AS
SELECT p.source_id, p.instrument_uid, p.role, n.name_key AS k, upper(n.raw_name) AS raw,
       {WORDS} AS ws
FROM (SELECT DISTINCT source_id, instrument_uid, party_id, role FROM instrument_parties
      WHERE role IN ('borrower', 'grantee', 'grantor')
        AND (source_id, instrument_uid) IN (
          SELECT (source_id, instrument_uid) FROM oi_loan
          UNION SELECT (source_id, instrument_uid) FROM oi_doc)) p
LEFT JOIN names n USING (source_id, party_id);
CREATE OR REPLACE TEMP TABLE oi_borrower AS
SELECT source_id, instrument_uid, list_distinct(flatten(list(oi_party.ws))) AS ws
FROM oi_party JOIN oi_loan USING (source_id, instrument_uid)
WHERE role IN ('borrower', 'grantor') GROUP BY ALL
HAVING bool_and(coalesce(len(oi_party.ws), 0) > 0)
   AND bool_or((regexp_matches(raw, '{TRADE}') AND NOT regexp_matches(raw, '{NOT_TRADE}'))
               OR regexp_matches(raw, '{SURE}')
               OR (lots >= {MANY_LOTS} AND regexp_matches(raw, '{TRADE_MANY}')));
CREATE OR REPLACE TEMP TABLE oi_name AS
SELECT DISTINCT d.parcel_uid, p.ws, d.surface
FROM oi_doc d JOIN oi_party p USING (source_id, instrument_uid)
WHERE len(p.ws) > 0
  AND CASE WHEN d.deed THEN p.role IN ('grantee', 'grantor') ELSE p.role = 'borrower' END
UNION
SELECT o.parcel_uid, {WORDS}, true
FROM owners o JOIN oi_at USING (parcel_uid) JOIN names n USING (source_id, party_id)
WHERE len({WORDS}) > 0;
CREATE OR REPLACE TEMP TABLE oi_named AS
SELECT parcel_uid, list_distinct(flatten(list(ws))) AS ws,
       list_distinct(flatten(list(ws) FILTER (WHERE surface))) AS surface
FROM oi_name GROUP BY parcel_uid;
-- who held each lot on the mortgage's day, by its deeds
CREATE OR REPLACE TEMP TABLE oi_holder AS
WITH near AS (
    SELECT l.source_id, l.instrument_uid, l.parcel_uid, d.source_id AS d_source,
           d.instrument_uid AS d_uid, d.recorded_on <= m.on_ AS before
    FROM oi_lot l JOIN oi_loan m USING (source_id, instrument_uid)
    JOIN oi_doc d ON d.parcel_uid = l.parcel_uid AND d.deed AND d.surface
                 AND d.recorded_on IS NOT NULL
    QUALIFY row_number() OVER (
        PARTITION BY l.source_id, l.instrument_uid, l.parcel_uid
        ORDER BY before DESC, abs(d.recorded_on - m.on_), d.source_id, d.instrument_uid) = 1)
SELECT n.source_id, n.instrument_uid, n.parcel_uid, min(string_split(p.k, ' ')[1]) AS first_word
FROM near n JOIN oi_party p ON p.source_id = n.d_source AND p.instrument_uid = n.d_uid
                           AND p.role = CASE WHEN n.before THEN 'grantee' ELSE 'grantor' END
GROUP BY ALL;
CREATE OR REPLACE TEMP TABLE oi_seen AS
SELECT l.source_id, l.instrument_uid, l.parcel_uid, h.first_word,
       n.surface IS NOT NULL AS known,
       coalesce(list_has_any(n.surface, b.ws), false) AS own_surface,
       coalesce(list_has_any(n.ws, b.ws), false) AS own
FROM oi_lot l LEFT JOIN oi_named n USING (parcel_uid)
JOIN oi_borrower b USING (source_id, instrument_uid)
LEFT JOIN oi_holder h USING (source_id, instrument_uid, parcel_uid);
DELETE FROM other_interest_lots;
INSERT INTO other_interest_lots
WITH found AS (
    SELECT source_id, instrument_uid,
           count(*) FILTER (WHERE known) AS lots_known,
           count(*) FILTER (WHERE own_surface) AS lots_own,
           count(DISTINCT first_word) FILTER (WHERE NOT own) AS others
    FROM oi_seen GROUP BY source_id, instrument_uid
    HAVING others >= {MIN_OTHERS} AND lots_own <= {MAX_OWN} * lots_known)
SELECT s.source_id, s.instrument_uid, s.parcel_uid, m.lots, f.lots_known, f.lots_own,
       f.others, s.known
FROM oi_seen s JOIN found f USING (source_id, instrument_uid)
JOIN oi_loan m USING (source_id, instrument_uid)
WHERE NOT s.own ORDER BY s.parcel_uid, s.source_id, s.instrument_uid
"""  # noqa: S608
TEMPS = ("loan", "lot", "at", "doc", "party", "borrower", "name", "named", "holder", "seen")


def build(con: duckdb.DuckDBPyConnection, log: Callable[[str], None] = lambda _m: None,
          tables: Mapping[str, str] | None = None) -> int:  # fmt: skip
    """Write other_interest_lots again from the whole index. Returns its rows. `tables`: other
    names for the index tables it reads (equity.matching.equity has the lake's)."""
    sql = re.sub(r"\b(FROM|JOIN) (instrument(?:s|_parcels|_parties)|names|owners)\b",
                 lambda m: f"{m[1]} {(tables or {}).get(m[2], m[2])}", SQL)  # fmt: skip
    con.execute("BEGIN TRANSACTION")
    try:
        for part in sql.split(";\n"):
            con.execute(part)
        for t in TEMPS:
            con.execute(f"DROP TABLE oi_{t}")
        con.execute("COMMIT")
    except Exception:
        con.execute("ROLLBACK")
        raise
    row = con.execute("""SELECT count(*), count(DISTINCT (source_id, instrument_uid))
                         FROM other_interest_lots""").fetchone()  # fmt: skip
    rows, loans = row if row else (0, 0)
    log(f"other_interest_lots: {loans:,} company loans on {rows:,} lots")
    return int(rows)
