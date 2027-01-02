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

A parcel number is no use when it is not the roll's: Dauphin PA's recorder writes
05-040-061-000-0000 for the roll's 05-040-061, and every property there would look free of debt.
Where under JOINED_SHARE of the numbers a recorder's mortgages name in a county are on the county's
roll (unjoined_sql, stored as unjoined_recorders), its mortgages there are not tied. With no other
recorder in the county there is no row; with one, the county is partly_searched. The bar is low on
purpose: a lot split or merged since is off the roll too, in every county.

One property at a time
----------------------
In a county that is not fully tied, most properties can still be told apart from the mortgages
that name no parcel. A mortgage with no parcel (and no recorded release that cites it) could be
on a property of its county when

  address     it prints a street address that could be the property's: the same street name,
              overlapping house numbers (1625-35 covers 1625 to 1635), and no direction or unit
              that both print and differ. The street's type (ST, AVE) is not compared, and a unit
              only one of them prints does not tell them apart: a doubt keeps the mortgage.
  lot         its legal description's lot could be the property's, in the counties
              config/parcel_lots.yaml lists (equity.legal_lots, stored in mortgage_lots)
  owner_name  its borrower has the same name_key (two words or more) as a name the property is
              known by: an owner on the roll now or before, a buyer or seller on a deed or a
              borrower on a mortgage tied to it.

v_possible_mortgages lists those mortgages, and v_parcel_equity.mortgage_check says for each
property:

  searched           no mortgage of the county could be on it but those already tied to it
  possible_mortgage  at least one could be: possible_by_address, possible_by_lot and
                     possible_by_owner count them each way (one found two ways is in both)
  unknown            it cannot be told: the property has no street address or no owner name
                     loaded, or under SEARCHED_SHARE of the county's mortgages are tied to a
                     parcel or print an address (a name alone misses too many)

mortgages_anywhere counts the county's mortgages that print neither a usable address nor a
borrower's name, so could be on any property. They are counted beside the answer, never hidden.
None of this changes equity_est, which still needs the county to be `searched`. For a property
that reads `searched` in a partly searched county, with no mortgage on record at all, the value is
given apart, as equity_checked_est with EQUITY_LABEL beside it in equity_label: the rule misses a
few mortgages, and one it missed would make the figure too high. (Owner's ruling 2026-12-28.)
How often the rule misses, and what it was measured on: docs/mortgage_search.md.
"""

from __future__ import annotations

import duckdb

from equity.matching.review import WORDS, pub28_words

SEARCHED_SHARE = 0.95
MORTGAGES = "('MORTGAGE', 'DEED_OF_TRUST')"
JOINED_SHARE = 0.5  # of the parcel numbers a source's mortgages name, how many must be on the roll
PART_ROLL = (
    0.1  # a roll with fewer parcels than the recorder names: the share of it that must match
)
SMALL_SHARE = 0.05  # a source with less of the county's than this is not judged alone
# Printed beside every equity_checked_est, wherever the figure goes.
EQUITY_LABEL = "ESTIMATE: no mortgage found; a missed one would make this too high"


def unjoined_sql(instruments: str, lots: str, key: str, roll: str, links: str) -> str:
    """SELECT of (source_id, fips, lots, on_roll): the recorder sources whose mortgages name
    parcels their county's roll numbers another way. `roll` has the parcel_uid of every parcel of
    the rolls (one city's, maybe: then it is enough that its own parcels are found), `links` the
    from_parcel_uid of lots known to stand for one (condominium units). A county with no roll is
    not judged."""
    return f"""
        WITH lot AS (
            SELECT DISTINCT i.source_id, x.parcel_uid
            FROM {lots} x JOIN {instruments} i USING ({key})
            WHERE i.doc_type IN {MORTGAGES} AND x.parcel_uid IS NOT NULL
        ), good AS (
            SELECT DISTINCT r.parcel_uid FROM {roll} r
            WHERE r.parcel_uid IN (SELECT parcel_uid FROM lot)
            UNION SELECT from_parcel_uid FROM {links}
            WHERE from_parcel_uid IN (SELECT parcel_uid FROM lot)
        ), n AS (
            SELECT lot.source_id, left(lot.parcel_uid, 5) AS fips, count(*) AS lots,
                   count(good.parcel_uid) AS on_roll
            FROM lot LEFT JOIN good USING (parcel_uid) GROUP BY ALL
        ), size AS (
            SELECT left(r.parcel_uid, 5) AS fips, count(DISTINCT r.parcel_uid) AS parcels
            FROM {roll} r GROUP BY 1
        )
        SELECT source_id, fips, lots, on_roll FROM n JOIN size USING (fips)
        QUALIFY on_roll < {JOINED_SHARE} * lots
            AND (parcels >= lots OR on_roll < {PART_ROLL} * parcels)
            AND lots >= {SMALL_SHARE} * sum(lots) OVER (PARTITION BY fips)"""  # noqa: S608


def county_sql(instruments: str, lots: str, key: str, unjoined: str | None = None) -> str:
    """SELECT of (fips, mortgages, tied, status). `instruments` has source_id, instrument_uid
    and doc_type, one row per document; `lots` has instrument_uid and parcel_uid; `key` is the
    column list they join on. `unjoined`: a table of unjoined_sql's rows."""
    bad = unjoined or "(SELECT NULL::VARCHAR AS source_id, NULL::VARCHAR AS fips WHERE false)"
    return f"""
        WITH bad AS (
            SELECT source_id, fips FROM {bad}
        ), tied AS (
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
               CASE WHEN sum(t.n) >= {SEARCHED_SHARE} * sum(s.n) AND count(bad.fips) = 0
                    THEN 'searched'
                    ELSE 'partly_searched' END AS status
        FROM here JOIN by_source s USING (source_id) JOIN tied_by_source t USING (source_id)
        LEFT JOIN bad ON bad.source_id = here.source_id AND bad.fips = here.fips
        GROUP BY here.fips HAVING count(bad.fips) < count(*)"""  # noqa: S608


def county_searched(con: duckdb.DuckDBPyConnection, fips: str,
                    known: dict[str, bool] | None = None) -> bool:  # fmt: skip
    """Whether the county's mortgages can be found by parcel (county_sql status 'searched', not
    'partly_searched'): the gate equity needs before "no open mortgage" on a parcel can mean
    there is none. False when fewer than SEARCHED_SHARE of the county's mortgages are tied to a
    parcel, or a recorder's numbers are not the roll's (unjoined_recorders). Reads the tables,
    not v_mortgage_search (an index built before that view has none). `known`: an optional
    cache dict, so a county is asked once. One rule for the match, the search index, the claim
    packet and the forensic stack."""
    if known is not None and fips in known:
        return known[fips]
    docs = ("(SELECT * FROM instruments WHERE source_id IN (SELECT DISTINCT source_id "
            "FROM instrument_parcels WHERE left(parcel_uid, 5) = $1))")  # fmt: skip
    has_bad = con.execute("SELECT count(*) FROM duckdb_tables() "
                          "WHERE table_name = 'unjoined_recorders'").fetchone()  # fmt: skip
    bad = "unjoined_recorders" if has_bad and has_bad[0] else None
    rule = county_sql(docs, "instrument_parcels", "source_id, instrument_uid", bad)
    row = con.execute(f"SELECT status FROM ({rule}) WHERE fips = $1", [fips]).fetchone()  # noqa: S608
    ok = row is not None and row[0] == "searched"
    if known is not None:
        known[fips] = ok
    return ok


# Street types (USPS Publication 28 suffixes, less the unit words, which street_norm maps too)
# and the unit words an address line can end in.
UNIT_WORDS = (
    "APARTMENT", "APT", "UNIT", "SUITE", "STE", "ROOM", "RM", "FLOOR", "FLR", "FL", "BUILDING",
    "BLDG", "LOT", "TRAILER", "TRLR", "SPACE", "SPC", "PENTHOUSE", "PH", "DEPARTMENT", "DEPT",
    "GARAGE", "PARKING", "PKG",
)  # fmt: skip
DIRECTIONS = ("N", "S", "E", "W", "NE", "NW", "SE", "SW")
# Publication 28's unit words street_norm also maps, so FRONT ST and REAR ST keep their names.
_PUB28_UNITS = {
    "BSMT", "FRNT", "HNGR", "KEY", "LBBY", "LOWR", "OFC", "PIER", "REAR", "SIDE", "SLIP", "STOP",
    "UPPR",
}  # fmt: skip
STREET_TYPES = tuple(
    sorted(set(pub28_words().values()) - {*UNIT_WORDS, *DIRECTIONS} - _PUB28_UNITS)
)


def address_macros(kind: str = "MACRO") -> str:
    """The macros that read an address line, as CREATE statements: adr_lo and adr_hi (house
    numbers), adr_unit, and adr_parts, all of them as one struct (lo, hi, dir, street, unit)."""
    pairs = ", ".join(f"'{k}': '{v}'" for k, v in sorted(WORDS.items()))
    units = "|".join(UNIT_WORDS)
    types = ", ".join(f"'{w}'" for w in STREET_TYPES)
    dirs = ", ".join(f"'{w}'" for w in DIRECTIONS)
    sep = r"\s*(-|&|/|\bTO\b)\s*"
    return rf"""
CREATE OR REPLACE {kind} adr_lo(s) AS
    try_cast(regexp_extract(coalesce(s, ''), '^\s*#?0*([0-9]{{1,8}})', 1) AS BIGINT);
CREATE OR REPLACE {kind} adr_to(s) AS
    regexp_extract(upper(coalesce(s, '')), '^\s*#?0*[0-9]+\s*[A-Z]?{sep}([0-9]{{1,8}})\b', 2);
-- 1625-35 ends at 1635 and 100-02 at 102: a short second number keeps the first one's start.
CREATE OR REPLACE {kind} adr_hi(s) AS CASE WHEN adr_to(s) = '' THEN adr_lo(s)
    ELSE greatest(adr_lo(s), try_cast(left(adr_lo(s)::VARCHAR,
        greatest(length(adr_lo(s)::VARCHAR) - length(adr_to(s)), 0)) || adr_to(s) AS BIGINT)) END;
CREATE OR REPLACE {kind} adr_unit_key(u) AS regexp_replace(regexp_replace(
    upper(coalesce(u, '')), '\b({units})\b|[^A-Z0-9]', '', 'g'), '^0+', '');
CREATE OR REPLACE {kind} adr_unit(s) AS adr_unit_key(regexp_extract(
    regexp_replace(upper(coalesce(s, '')), '^\s*#', ''),
    '(?:\b(?:{units})\b\.?\s*#?|#)\s*([A-Z0-9][A-Z0-9 -]*)$', 1));
-- The street's words one way: number, range, half and unit cut off, spellings as in
-- street_norm, a numbered street without its ordinal or leading zeros (05TH = 5).
CREATE OR REPLACE {kind} adr_words(s) AS list_transform(list_filter(string_split(trim(
    regexp_replace(regexp_replace(regexp_replace(upper(coalesce(s, '')),
        '^\s*#?[0-9]+(-?[A-Z]\b)?({sep}[0-9]+[A-Z]?\b)?(\s+[0-9]/[0-9]\b)?', ''),
        '(\b({units})\b\.?\s*#?\s*[A-Z0-9-]*\s*|#.*)$', ''),
        '[^A-Z0-9]+', ' ', 'g')), ' '), lambda w: w <> ''),
    lambda w: regexp_replace(regexp_replace(coalesce(MAP {{{pairs}}}[w], w),
        '^([0-9]+)(ST|ND|RD|TH)$', '\1'), '^0+([0-9])', '\1'));
-- A direction before the name (N BROAD ST) or after it (5 ST SW); E ST NW is E Street.
CREATE OR REPLACE {kind} adr_post(w) AS CASE WHEN len(w) >= 3 AND list_contains([{dirs}], w[-1])
    THEN w[-1] ELSE '' END;
CREATE OR REPLACE {kind} adr_cut(w) AS CASE WHEN adr_post(w) <> '' THEN w[:-2] ELSE w END;
CREATE OR REPLACE {kind} adr_pre(w) AS CASE WHEN len(w) >= 2 AND list_contains([{dirs}], w[1])
    AND NOT (len(w) = 2 AND list_contains([{types}], w[2])) THEN w[1] ELSE '' END;
CREATE OR REPLACE {kind} adr_dir(w) AS
    CASE WHEN adr_pre(adr_cut(w)) <> '' THEN adr_pre(adr_cut(w)) ELSE adr_post(w) END;
CREATE OR REPLACE {kind} adr_street(w) AS
    CASE WHEN adr_pre(adr_cut(w)) <> '' THEN adr_cut(w)[2:] ELSE adr_cut(w) END;
CREATE OR REPLACE {kind} adr_name(w) AS array_to_string(CASE WHEN len(w) >= 2
    AND list_contains([{types}], w[-1]) THEN w[:-2] ELSE w END, '');
-- One line's parts. The lambda reads the words once: macros are pasted in where they are used,
-- so calling adr_words for each part would read the line dozens of times.
CREATE OR REPLACE {kind} adr_parts(s) AS list_transform([adr_words(s)], lambda w: {{
    'lo': adr_lo(s), 'hi': adr_hi(s), 'dir': adr_dir(w), 'street': adr_name(adr_street(w)),
    'unit': adr_unit(s)}})[1];
"""


def known_names(counties: str, named: str = "") -> str:
    """SELECT of (parcel_uid, name_key): every name a property of `counties` (a SELECT of FIPS
    codes) is known by, of two words or more. `named` narrows the names n before the parcels
    are read, as the owner lists hold a hundred million of them."""
    here = f"left(parcel_uid, 5) IN ({counties})"
    names = f"(SELECT * FROM names n WHERE contains(name_key, ' ') {named})"  # noqa: S608
    return f"""
    SELECT o.parcel_uid, n.name_key FROM (SELECT * FROM owners WHERE {here}) o
    JOIN {names} n USING (source_id, party_id)
    UNION
    SELECT o.parcel_uid, n.name_key FROM (SELECT * FROM owner_history WHERE {here}) o
    JOIN {names} n USING (source_id, party_id)
    UNION
    SELECT x.parcel_uid, n.name_key FROM (SELECT * FROM instrument_parcels WHERE {here}) x
    JOIN instruments i USING (source_id, instrument_uid)
    JOIN instrument_parties ip USING (source_id, instrument_uid)
    JOIN {names} n USING (source_id, party_id)
    WHERE (i.doc_type = 'DEED' AND ip.role IN ('grantee', 'grantor'))
       OR (i.doc_type IN {MORTGAGES} AND ip.role = 'borrower')"""  # noqa: S608


# A mortgage's printed address `a` could be the property's `p` (the street is joined on).
SAME_PLACE = """a.lo <= p.hi AND p.lo <= a.hi
      AND (a.dir = p.dir OR a.dir = '' OR p.dir = '')
      AND (a.unit = p.unit OR a.unit = '' OR p.unit = '')"""

# The mortgages of a county with no parcel, what each prints, and each property they could be on.
# Over the search index's tables, plus untied_documents: a source's no_parcel_id data issues,
# whose detail holds the document's number and the address each of its rows prints.
POSSIBLE_VIEWS = f"""
CREATE OR REPLACE VIEW v_untied_mortgages AS
WITH here AS (
    SELECT DISTINCT i.source_id, left(x.parcel_uid, 5) AS fips
    FROM instrument_parcels x JOIN instruments i USING (source_id, instrument_uid)
    WHERE i.doc_type IN {MORTGAGES} AND x.parcel_uid IS NOT NULL
), m AS MATERIALIZED (
    SELECT here.fips, i.source_id, i.instrument_uid, i.recorded_on
    FROM (SELECT * FROM instruments WHERE doc_type IN {MORTGAGES}) i JOIN here USING (source_id)
    ANTI JOIN (SELECT * FROM instrument_parcels WHERE parcel_uid IS NOT NULL) x
      ON x.source_id = i.source_id AND x.instrument_uid = i.instrument_uid
    ANTI JOIN (SELECT * FROM instrument_refs WHERE ref_type = 'releases') r
      ON r.source_id = i.source_id AND r.to_uid = i.instrument_uid
), issue AS (
    SELECT source_id, instrument_uid, unnest(detail->'$.rows[*]') AS r
    FROM (SELECT source_id, detail,
                 source_id || ':' || (detail->>'$.document_id') AS instrument_uid
          FROM untied_documents)
    SEMI JOIN m USING (source_id, instrument_uid)
), printed AS (
    SELECT DISTINCT source_id, instrument_uid, r->>'$.street_address' AS line,
           adr_unit_key(r->>'$.unit_num') AS unit
    FROM issue
), parsed AS (
    SELECT source_id, instrument_uid, unit, adr_parts(line) AS a FROM printed
), addr AS (
    SELECT source_id, instrument_uid,
           -- Not struct_update(a, unit := ...): a saved view loses the argument's name when the
           -- file is reopened, and then nothing that reads it runs.
           list({{'lo': a.lo, 'hi': a.hi, 'dir': a.dir, 'street': a.street,
                 'unit': coalesce(nullif(unit, ''), a.unit)}}) AS addresses
    FROM parsed WHERE a.lo IS NOT NULL AND a.street <> '' GROUP BY ALL
), borrower AS (
    SELECT ip.source_id, ip.instrument_uid, list(DISTINCT n.name_key) AS borrowers
    FROM (SELECT * FROM instrument_parties WHERE role = 'borrower') ip
    SEMI JOIN m USING (source_id, instrument_uid)
    JOIN names n USING (source_id, party_id)
    WHERE contains(n.name_key, ' ') GROUP BY ALL
)
SELECT m.*, addr.addresses, borrower.borrowers
FROM m LEFT JOIN addr USING (source_id, instrument_uid)
LEFT JOIN borrower USING (source_id, instrument_uid);
CREATE OR REPLACE VIEW v_parcel_known_names AS {known_names("SELECT fips FROM v_mortgage_search")};
CREATE OR REPLACE VIEW v_parcel_addresses AS
SELECT parcel_uid, unnest(a) FROM (
    SELECT parcel_uid, adr_parts(line) AS a
    FROM (SELECT DISTINCT p.parcel_uid, a.line1 AS line
          FROM parcels p JOIN addresses a ON a.address_id = p.situs_address_id
      WHERE left(p.parcel_uid, 5) IN (SELECT fips FROM v_mortgage_search)))
WHERE a.lo IS NOT NULL AND a.street <> '';
-- Every mortgage that could be on a property. Filter on parcel_uid: a large owner's name alone
-- makes tens of millions of pairs in one county.
CREATE OR REPLACE VIEW v_possible_mortgages AS
WITH u AS MATERIALIZED (FROM v_untied_mortgages), a AS (
    SELECT fips, source_id, instrument_uid, unnest(addresses, recursive := true) FROM u
), n AS (
    SELECT fips, source_id, instrument_uid, unnest(borrowers) AS name_key FROM u
), hit AS (
    SELECT DISTINCT p.parcel_uid, a.source_id, a.instrument_uid, 'address' AS reason
    FROM v_parcel_addresses p JOIN a ON a.street = p.street AND a.fips = left(p.parcel_uid, 5)
      AND {SAME_PLACE}
    UNION ALL
    SELECT DISTINCT k.parcel_uid, n.source_id, n.instrument_uid, 'owner_name'
    FROM v_parcel_known_names k JOIN n ON n.name_key = k.name_key
      AND n.fips = left(k.parcel_uid, 5)
    UNION ALL
    SELECT DISTINCT l.parcel_uid, l.source_id, l.instrument_uid, 'lot'
    FROM mortgage_lots l SEMI JOIN u USING (source_id, instrument_uid)
)
SELECT hit.parcel_uid, hit.source_id, hit.instrument_uid, i.doc_type, i.recorded_on, i.amount,
       hit.reason
FROM hit JOIN instruments i USING (source_id, instrument_uid);
-- The same, counted per property without listing the pairs: a mortgage found two ways is in
-- both counts, and one that names two of the property's owners is counted for each.
CREATE OR REPLACE VIEW v_possible_counts AS
WITH u AS MATERIALIZED (FROM v_untied_mortgages), a AS MATERIALIZED (
    SELECT fips, street, lo, hi, dir, unit, count(*) AS n
    FROM (SELECT fips, unnest(addresses, recursive := true) FROM u) GROUP BY ALL
), n AS MATERIALIZED (
    SELECT fips, name_key, count(*) AS n
    FROM (SELECT fips, unnest(borrowers) AS name_key FROM u) GROUP BY ALL
), k AS (
    {known_names("SELECT fips FROM n", "AND name_key IN (SELECT name_key FROM n)")}
), hit AS (
    SELECT p.parcel_uid, a.n AS by_address, 0 AS by_owner, 0 AS by_lot
    FROM v_parcel_addresses p JOIN a ON a.street = p.street AND a.fips = left(p.parcel_uid, 5)
      AND {SAME_PLACE}
    UNION ALL
    SELECT k.parcel_uid, 0, n.n, 0 FROM k JOIN n ON n.name_key = k.name_key
      AND n.fips = left(k.parcel_uid, 5)
    UNION ALL
    SELECT parcel_uid, 0, 0, count(DISTINCT (source_id, instrument_uid))
    FROM mortgage_lots SEMI JOIN u USING (source_id, instrument_uid) GROUP BY parcel_uid
)
SELECT parcel_uid, sum(by_address)::BIGINT AS by_address, sum(by_owner)::BIGINT AS by_owner,
       sum(by_lot)::BIGINT AS by_lot
FROM hit GROUP BY parcel_uid;
-- Per county: the mortgages with no parcel, and how many could be told apart from a property.
-- by_lot counts those whose whole legal was read; it is shown, and not part of `placeable`.
CREATE OR REPLACE VIEW v_mortgage_places AS
SELECT s.fips, s.mortgages, s.tied, coalesce(u.addressed, 0) AS addressed,
       coalesce(u.named, 0) AS named_only, coalesce(u.anywhere, 0) AS anywhere,
       coalesce(u.by_lot, 0) AS by_lot,
       s.mortgages - coalesce(u.named, 0) - coalesce(u.anywhere, 0)
         >= {SEARCHED_SHARE} * s.mortgages AS placeable
FROM v_mortgage_search s LEFT JOIN (
    SELECT fips, count(*) FILTER (WHERE addresses IS NOT NULL) AS addressed,
           count(*) FILTER (WHERE addresses IS NULL AND borrowers IS NOT NULL) AS named,
           count(*) FILTER (WHERE addresses IS NULL AND borrowers IS NULL) AS anywhere,
           count(l.instrument_uid) AS by_lot
    FROM v_untied_mortgages LEFT JOIN (
        SELECT DISTINCT source_id, instrument_uid FROM mortgage_lots WHERE fully_read) l
        USING (source_id, instrument_uid)
    GROUP BY fips) u USING (fips);
"""  # noqa: S608
