"""Butler County PA prints "MTG. RELEASE" when a lender frees part of the land (one lot of a
builder's mortgage), and "SATISFACTION OF MORTGAGE" for a payoff. A "MTG. RELEASE" must never
close a mortgage; a satisfaction still does, cited or not.

Made-up documents go through the real Butler config and PAXWorld adapter, then through the
matcher's own mortgage steps (equity.matching.equity.SQL, release_links, STATUS_SQL). Butler loads
no parcel yet, so the test puts the documents on one lot by hand, the way a parcel tie would.
Offline, pseudonymous.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any

import duckdb
import pytest

from equity.adapters import dts_paxworld as pax
from equity.adapters.base import Fetched
from equity.adapters.http import PoliteClient
from equity.matching import equity, release_links

SID = "pa.butler.recorder_index"
AT = datetime(2026, 12, 23, 12, tzinfo=UTC)
BANK = "TESTOWNER LENDING BANK"


def _butler() -> Any:
    by_id = {c.source_id: c for c in pax.dts_paxworld_adapters()}
    return by_id[SID](client=PoliteClient(min_interval_s=0))


def _doc(number: str, code: str, grantors: list[str], grantees: list[str],
         refs: tuple[str, ...] = ()) -> dict[str, Any]:  # fmt: skip
    m, d, y = number[4:6], number[6:8], number[:4]
    return {"amount": "$0.00", "book": None, "code": code, "executed": f"{m}/{d}/{y}",
            "filed": f"{m}/{d}/{y}", "grantees": grantees, "grantors": grantors,
            "legal": ["Municipality: TEST TWP Sub/Condo: TEST PLAN Lot: 1"], "number": number,
            "page": None, "parcels": [], "refs": list(refs), "status": "Verified"}  # fmt: skip


def _rows(docs: list[dict[str, Any]]) -> list[tuple[str, dict[str, Any]]]:
    """The rows the Butler adapter makes from one stored day per document."""
    a = _butler()
    out: list[tuple[str, dict[str, Any]]] = []
    for d in docs:
        day = f"{d['number'][:4]}-{d['number'][4:6]}-{d['number'][6:8]}"
        body = {"cap": None, "day": day, "docs": [d], "pages": 1, "partial": False, "read": 1,
                "total": 1, "unit": "documents"}  # fmt: skip
        fetched = Fetched(
            source_id=SID,
            request="test",
            retrieved_at=AT,
            http_status=200,
            content=json.dumps(body).encode(),
            content_type="application/json",
        )
        out += [(r.table, dict(r.row)) for r in a.normalize(fetched)]
    return out


def _status(docs: list[dict[str, Any]]) -> dict[str, str]:
    """{mortgage number: status} from the matcher's mortgage steps, every document on lot 1."""
    rows = _rows(docs)
    con = duckdb.connect()
    con.execute(
        "CREATE MACRO name_key(n) AS array_to_string(list_sort(list_distinct(list_filter("
        "string_split(regexp_replace(upper(coalesce(n, '')), '[^A-Z0-9]+', ' ', 'g'), ' '), "
        "lambda w: w <> ''))), ' '); "
        "CREATE MACRO name_words(k) AS CASE WHEN k = '' THEN 0 ELSE len(string_split(k, ' ')) END; "
        "CREATE TABLE m_link (from_parcel_uid VARCHAR, to_parcel_uid VARCHAR, link_type VARCHAR); "
        "CREATE TABLE m_inst (source_id VARCHAR, instrument_uid VARCHAR, doc_type VARCHAR, "
        "recorded_on DATE, principal_amount DOUBLE); "
        "CREATE TABLE m_lot (instrument_uid VARCHAR, parcel_uid VARCHAR); "
        "CREATE TABLE m_ip (instrument_uid VARCHAR, party_id VARCHAR, role VARCHAR); "
        "CREATE TABLE m_party (party_id VARCHAR, raw_name VARCHAR); "
        "CREATE TABLE m_ref (from_uid VARCHAR, to_uid VARCHAR, ref_type VARCHAR); "
        "CREATE TABLE debtors (party_id VARCHAR, name_key VARCHAR); "
        "CREATE TABLE matches (debtor_party_id VARCHAR, parcel_uid VARCHAR); "
        "INSERT INTO matches VALUES ('debtor', '42019-TEST-1'); "
        "CREATE TABLE debtor_summary AS SELECT 'debtor' AS debtor_party_id, 1.0 AS parcel_value"
    )
    for table, r in rows:
        if table == "instrument":
            con.execute("INSERT INTO m_inst VALUES (?, ?, ?, ?, ?)",
                        [SID, r["instrument_uid"], r["doc_type"], r["recorded_on"],
                         r["principal_amount"]])  # fmt: skip
            con.execute("INSERT INTO m_lot VALUES (?, '42019-TEST-1')", [r["instrument_uid"]])
        elif table == "instrument_party":
            con.execute("INSERT INTO m_ip VALUES (?, ?, ?)",
                        [r["instrument_uid"], r["party_id"], r["role"]])  # fmt: skip
        elif table == "party":
            con.execute("INSERT INTO m_party VALUES (?, ?)", [r["party_id"], r["raw_name"]])
        elif table == "instrument_ref":
            con.execute("INSERT INTO m_ref VALUES (?, ?, ?)",
                        [r["from_uid"], r["to_uid"], r["ref_type"]])  # fmt: skip
    con.execute(equity.SQL)  # the steps of equity.compute, on these tables
    release_links.link(con)
    con.execute(equity.STATUS_SQL)
    got = con.execute("SELECT instrument_uid, status FROM temp.mortgage_status").fetchall()
    return {str(u).removeprefix(f"{SID}:"): str(s) for u, s in got}


BUILDER = "TESTOWNER BUILDER LLC"
MORTGAGE = _doc("202401020000001", "MORTGAGE GENERAL", [BUILDER], [BANK])


def test_butler_types_a_mtg_release_as_a_partial_release_and_a_satisfaction_as_a_release() -> None:
    codes = _butler().config.codes
    assert codes["MTG. RELEASE"].doc_type == "PARTIAL_RELEASE"
    assert codes["MTG. RELEASE"].ref is None  # it cites no loan, so it ends none
    assert (codes["SATISFACTION OF MORTGAGE"].doc_type,
            codes["SATISFACTION OF MORTGAGE"].ref) == ("RELEASE", "releases")  # fmt: skip


def test_a_mtg_release_never_closes_the_mortgage() -> None:
    # The lender frees a lot of the builder's mortgage: same lot, same borrower, same lender.
    freed = _doc("202403040000002", "MTG. RELEASE", [BANK], [BUILDER])
    assert _status([MORTGAGE, freed]) == {"202401020000001": "open"}


def test_mtg_releases_of_every_lot_still_leave_the_mortgage_open() -> None:
    lots = [_doc(f"2024030{i}0000002", "MTG. RELEASE", [BANK], [BUILDER]) for i in (4, 5, 6)]
    assert _status([MORTGAGE, *lots]) == {"202401020000001": "open"}


@pytest.mark.parametrize(
    ("refs", "want"),
    [((), "released_parties"), (("202401020000001",), "released_ref")],
    ids=["cites-nothing", "cites-the-mortgage"],
)
def test_a_satisfaction_still_closes_the_mortgage(refs: tuple[str, ...], want: str) -> None:
    paid = _doc("202406030000003", "SATISFACTION OF MORTGAGE", [BANK], [BUILDER], refs)
    assert _status([MORTGAGE, paid]) == {"202401020000001": want}


def test_a_satisfaction_after_lot_releases_closes_the_mortgage() -> None:
    freed = _doc("202403040000002", "MTG. RELEASE", [BANK], [BUILDER])
    paid = _doc("202406030000003", "SATISFACTION OF MORTGAGE", [BANK], [BUILDER])
    assert _status([MORTGAGE, freed, paid]) == {"202401020000001": "released_parties"}
