"""Title report per lead: every recorded document the run's sources tie to a matched parcel.

`title_report`, one row per (parcel_uid, instrument_uid):

- the parcel's leads: debtor_party_ids (every debtor matched to the parcel) and has_auto
  (at least one of those matches is an auto match);
- documents tied to the parcel (instrument_parcel: link 'parcel', link_method the tie's
  method), plus documents that point at one of those (instrument_ref: a release, assignment,
  modification... of a document on the parcel; link is the ref_type, link_method its method,
  refers_to the document it points at). One hop only;
- the document's index fields (source_id, doc_type, doc_type_raw, instrument_number, book_type,
  book, page, recorded_on, consideration, principal_amount), its parties as 'role: name'
  strings, and source_uri (where the index row was read: the place to ask for a copy).
- image_pages / image_obtained_via: pages of the document held in instrument_image. Images are
  only ever obtained by purchase, a copy request or a bulk agreement, never pulled from a
  view-only or login portal, so a document with no image is one to request from its office.

Documents of a restricted debt kind (child support, medical; resolve.restricted_filter) are
left out, as from every other run table. Successor parcels (parcel_link) are not followed.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

import duckdb

TABLES = ["title_report"]

V = "VARCHAR"
INST_COLS = {"instrument_uid": V, "source_id": V, "doc_type": V, "doc_type_raw": V,
             "instrument_number": V, "book_type": V, "book": V, "page": V,
             "recorded_on": "DATE", "consideration": "DOUBLE", "principal_amount": "DOUBLE",
             "source_uri": V}  # fmt: skip
LOT_COLS = {"instrument_uid": V, "parcel_uid": V, "method": V}
REF_COLS = {"from_uid": V, "to_uid": V, "ref_type": V, "method": V}
IMAGE_COLS = {"instrument_uid": V, "page_no": "INTEGER", "obtained_via": V}

LEAD_MATCHES = """SELECT parcel_uid, list(DISTINCT debtor_party_id ORDER BY debtor_party_id)
               AS debtor_party_ids,
           bool_or(decision = 'auto') AS has_auto
    FROM matches WHERE parcel_uid IS NOT NULL GROUP BY parcel_uid"""
# A lookup's parcels (tr_target): no leads, so no debtors and no match decision.
LEAD_TARGET = """SELECT parcel_uid, []::VARCHAR[] AS debtor_party_ids, NULL::BOOLEAN AS has_auto
    FROM tr_target"""

SQL = """
CREATE OR REPLACE TEMP TABLE title_report AS
WITH lead AS (
    {lead}
), inst AS (
    SELECT * FROM tr_inst WHERE instrument_uid IS NOT NULL{restricted}
    QUALIFY row_number() OVER (PARTITION BY instrument_uid ORDER BY source_id, source_uri) = 1
), on_parcel AS (
    SELECT DISTINCT l.parcel_uid, l.instrument_uid, 'parcel' AS link,
           l.method AS link_method, NULL::VARCHAR AS refers_to
    FROM tr_lot l JOIN lead USING (parcel_uid)
), docs AS (
    SELECT * FROM on_parcel
    UNION ALL
    SELECT o.parcel_uid, r.from_uid, r.ref_type, r.method, r.to_uid
    FROM tr_ref r JOIN on_parcel o ON o.instrument_uid = r.to_uid
), one AS (
    SELECT * FROM docs
    QUALIFY row_number() OVER (PARTITION BY parcel_uid, instrument_uid
                               ORDER BY link <> 'parcel', link, refers_to) = 1
), parties AS (
    SELECT ip.instrument_uid,
           list(DISTINCT ip.role || ': ' || p.raw_name ORDER BY ip.role || ': ' || p.raw_name)
               AS parties
    FROM tr_ip ip JOIN tr_party p ON p.party_id = ip.party_id
    WHERE p.raw_name IS NOT NULL AND ip.instrument_uid IN (SELECT instrument_uid FROM one)
    GROUP BY ip.instrument_uid
), images AS (
    SELECT instrument_uid, count(DISTINCT page_no) AS pages,
           list(DISTINCT obtained_via ORDER BY obtained_via) AS via
    FROM tr_image GROUP BY instrument_uid
)
SELECT d.parcel_uid, lead.debtor_party_ids, lead.has_auto, d.instrument_uid, i.source_id,
       i.doc_type, i.doc_type_raw, i.instrument_number, i.book_type, i.book, i.page,
       i.recorded_on, i.consideration, i.principal_amount, d.link, d.link_method,
       d.refers_to, coalesce(pa.parties, []) AS parties, i.source_uri,
       coalesce(im.pages, 0) AS image_pages, im.via AS image_obtained_via
FROM one d
JOIN inst i ON i.instrument_uid = d.instrument_uid
JOIN lead ON lead.parcel_uid = d.parcel_uid
LEFT JOIN parties pa ON pa.instrument_uid = d.instrument_uid
LEFT JOIN images im ON im.instrument_uid = d.instrument_uid
ORDER BY d.parcel_uid, i.recorded_on NULLS LAST, d.instrument_uid
"""


def _views(con: duckdb.DuckDBPyConnection, lake: Path, sources: list[str]) -> None:
    from equity.matching.resolve import COLUMNS, _view

    _view(con, "tr_inst", lake, sources, "instrument", INST_COLS)
    _view(con, "tr_lot", lake, sources, "instrument_parcel", LOT_COLS)
    _view(con, "tr_ref", lake, sources, "instrument_ref", REF_COLS)
    _view(con, "tr_ip", lake, sources, "instrument_party", COLUMNS["instrument_party"])
    _view(con, "tr_party", lake, sources, "party", COLUMNS["party"])
    _view(con, "tr_image", lake, sources, "instrument_image", IMAGE_COLS)


def _restricted() -> str:
    from equity.matching.resolve import restricted_filter

    return restricted_filter().replace(" i.source_id", " source_id")


def compute(con: duckdb.DuckDBPyConnection, lake: Path, sources: list[str]) -> None:
    """`title_report` over the run's sources (after match: it reads `matches`)."""
    _views(con, lake, sources)
    con.execute(SQL.format(lead=LEAD_MATCHES, restricted=_restricted()))


PARCEL_COLS = {"parcel_uid": V, "parid_raw": V, "situs_address_id": V}
ADDR_COLS = {"address_id": V, "line1": V, "city": V, "state": V, "zip5": V}
NOTE = ("A record summary of the documents this project holds for the parcel: not a title "
        "search, abstract or title commitment. Documents in no loaded source, unindexed "
        "documents and anything before a source's first year are not in it.")  # fmt: skip


def apn_key(text: str) -> str:
    """An identifier with case, spaces and punctuation dropped ('010-000001' -> '010000001')."""
    return re.sub(r"[^A-Z0-9]", "", text.upper())


def lookup(
    lake: Path,
    state: str,
    *,
    parcel_uid: str | None = None,
    apn: str | None = None,
    county_fips: str | None = None,
    line1: str | None = None,
    zip5: str | None = None,
    city: str | None = None,
) -> dict[str, Any]:
    """The record summary of any parcel in a state run's parcel layers (STATES[state]
    owners), found by exactly one of:

    - parcel_uid ('39049-010-000001');
    - apn: the county's parcel number, matched to parid_raw or to the id after the county
      prefix with case, spaces and punctuation dropped on both sides; county_fips narrows it
      to one county;
    - line1 with zip5 or city: the property (situs) address, compared as the runs compare
      street lines (street_norm) with the same ZIP or city.

    Exact keys only: an APN or address that finds no parcel gives no parcels, never a nearest
    one. Documents are those title_report lists (tied to the parcel, plus one hop of
    releases, assignments...), from every source the state's run reads, with no debtors."""
    from equity.matching.resolve import STATES, _view, missing_sources, state_sources
    from equity.matching.review import street_macro

    if sum(x is not None for x in (parcel_uid, apn, line1)) != 1:
        raise ValueError("give exactly one of parcel_uid, apn or line1")
    if line1 is not None and zip5 is None and city is None:
        raise ValueError("an address needs zip5 or city")
    owners = list(STATES[state]["owners"])
    con = duckdb.connect()
    street_macro(con)
    _view(con, "lk_parcel", lake, owners, "parcel", PARCEL_COLS)
    _view(con, "lk_addr", lake, owners, "address", ADDR_COLS)
    _view(con, "lk_snap", lake, owners, "owner_snapshot", {"parcel_uid": V, "party_id": V})
    _view(con, "lk_party", lake, owners, "party", {"party_id": V, "raw_name": V})
    params: list[Any]
    if parcel_uid is not None:
        where, params = "p.parcel_uid = ?", [parcel_uid]
    elif apn is not None:
        key = apn_key(apn)
        where = ("(regexp_replace(upper(p.parid_raw), '[^A-Z0-9]', '', 'g') = ? OR "
                 "regexp_replace(upper(substr(p.parcel_uid, strpos(p.parcel_uid, '-') + 1)),"
                 " '[^A-Z0-9]', '', 'g') = ?)")  # fmt: skip
        params = [key, key]
        if county_fips is not None:
            where += " AND split_part(p.parcel_uid, '-', 1) = ?"
            params.append(county_fips)
    elif zip5 is not None:
        where = "street_norm(a.line1) = street_norm(?) AND a.zip5 = ?"
        params = [line1, zip5]
    else:
        where = "street_norm(a.line1) = street_norm(?) AND upper(trim(a.city)) = upper(trim(?))"
        params = [line1, city]
    # `where` is one of the fixed clauses above; the user's values are bound parameters.
    sql = ("CREATE TEMP TABLE tr_target AS SELECT DISTINCT p.parcel_uid FROM lk_parcel p "  # noqa: S608
           "LEFT JOIN lk_addr a ON a.address_id = p.situs_address_id "
           "WHERE p.parcel_uid IS NOT NULL AND " + where)  # fmt: skip
    con.execute(sql, params)
    _views(con, lake, state_sources(state))
    con.execute(SQL.format(lead=LEAD_TARGET, restricted=_restricted()))
    heads = con.execute("""
        SELECT t.parcel_uid,
               (SELECT list(DISTINCT p.raw_name ORDER BY p.raw_name)
                FROM lk_snap s JOIN lk_party p USING (party_id)
                WHERE s.parcel_uid = t.parcel_uid AND p.raw_name IS NOT NULL) AS owners,
               (SELECT list(DISTINCT concat_ws(', ', a.line1, a.city, a.state, a.zip5)
                            ORDER BY concat_ws(', ', a.line1, a.city, a.state, a.zip5))
                FROM lk_parcel pc JOIN lk_addr a ON a.address_id = pc.situs_address_id
                WHERE pc.parcel_uid = t.parcel_uid) AS situs
        FROM tr_target t ORDER BY t.parcel_uid""").fetchall()  # fmt: skip
    cols = [d[0] for d in con.execute("SELECT * FROM title_report LIMIT 0").description]
    docs: dict[str, list[dict[str, Any]]] = {}
    for row in con.execute("SELECT * FROM title_report").fetchall():
        rec = dict(zip(cols, row, strict=True))
        uid = rec.pop("parcel_uid")
        for k in ("debtor_party_ids", "has_auto"):
            rec.pop(k)
        docs.setdefault(uid, []).append(rec)
    return {
        "state": state,
        "parcels": [{"parcel_uid": uid, "owners": owners or [], "situs": situs or [],
                     "documents": docs.get(uid, [])} for uid, owners, situs in heads],
        "not_in_lake": missing_sources(state, lake),
        "note": NOTE,
    }  # fmt: skip


def main(argv: list[str] | None = None) -> int:
    from equity.matching.resolve import LAKE, STATES

    ap = argparse.ArgumentParser(
        prog="equity.matching.title_report",
        description="Record summary (documents held) for one parcel, found by parcel uid, "
        "APN or property address. Not a title search or commitment.",
    )
    ap.add_argument("--state", required=True, choices=sorted(STATES),
                    help="the match run whose parcel layers and sources to read")  # fmt: skip
    find = ap.add_mutually_exclusive_group(required=True)
    find.add_argument("--parcel", help="parcel_uid, e.g. 39049-010-000001")
    find.add_argument("--apn", help="the county's parcel number")
    find.add_argument("--address", help="street line of the property, with --zip or --city")
    ap.add_argument("--county", help="5-digit county FIPS, to narrow --apn")
    ap.add_argument("--zip", help="5-digit ZIP of --address")
    ap.add_argument("--city", help="city of --address")
    ap.add_argument("--lake", type=Path, default=LAKE)
    args = ap.parse_args(argv)
    try:
        result = lookup(args.lake, args.state, parcel_uid=args.parcel, apn=args.apn,
                        county_fips=args.county, line1=args.address, zip5=args.zip,
                        city=args.city)  # fmt: skip
    except ValueError as exc:
        ap.error(str(exc))
    json.dump(result, sys.stdout, indent=2, default=str)
    print()
    return 0 if result["parcels"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
