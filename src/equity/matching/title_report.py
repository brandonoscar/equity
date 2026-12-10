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

from pathlib import Path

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

SQL = """
CREATE OR REPLACE TEMP TABLE title_report AS
WITH lead AS (
    SELECT parcel_uid, list(DISTINCT debtor_party_id ORDER BY debtor_party_id)
               AS debtor_party_ids,
           bool_or(decision = 'auto') AS has_auto
    FROM matches WHERE parcel_uid IS NOT NULL GROUP BY parcel_uid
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


def compute(con: duckdb.DuckDBPyConnection, lake: Path, sources: list[str]) -> None:
    """`title_report` over the run's sources (after match: it reads `matches`)."""
    from equity.matching.resolve import COLUMNS, _view, restricted_filter

    _view(con, "tr_inst", lake, sources, "instrument", INST_COLS)
    _view(con, "tr_lot", lake, sources, "instrument_parcel", LOT_COLS)
    _view(con, "tr_ref", lake, sources, "instrument_ref", REF_COLS)
    _view(con, "tr_ip", lake, sources, "instrument_party", COLUMNS["instrument_party"])
    _view(con, "tr_party", lake, sources, "party", COLUMNS["party"])
    _view(con, "tr_image", lake, sources, "instrument_image", IMAGE_COLS)
    restricted = restricted_filter().replace(" i.source_id", " source_id")
    con.execute(SQL.format(restricted=restricted))
