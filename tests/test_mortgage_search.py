"""Which counties count as searched for mortgages (equity.mortgage_search), and what the match
and the search index claim in each. Synthetic records only."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import duckdb
import pytest

from equity.claim_package import _open_mortgages_on
from equity.matching import equity, release_links
from equity.mortgage_search import county_sql
from equity.search_index import connect

# county -> (mortgages, how many are tied to a parcel, deeds tied to a parcel)
COUNTIES = {
    "49049": (20, 20, 0),  # all
    "10005": (20, 19, 0),  # 95%: the line itself
    "42101": (20, 18, 0),  # 90%
    "45051": (20, 1, 9),  # one mortgage among many deeds
    "12031": (20, 0, 9),  # deeds only
}


def _docs() -> list[tuple[str, str, str, str | None]]:
    """(source, document, type, parcel) of COUNTIES, one recorder source per county."""
    out: list[tuple[str, str, str, str | None]] = []
    for fips, (n, tied, deeds) in COUNTIES.items():
        for i in range(n):
            kind = "DEED_OF_TRUST" if i % 2 else "MORTGAGE"
            out.append((f"r{fips}", f"{fips}m{i}", kind, f"{fips}-1" if i < tied else None))
        out += [(f"r{fips}", f"{fips}d{i}", "DEED", f"{fips}-1") for i in range(deeds)]
        out.append((f"r{fips}", f"{fips}s", "RELEASE", f"{fips}-1"))
    return out


@pytest.fixture
def index(tmp_path: Path) -> duckdb.DuckDBPyConnection:
    con = connect(tmp_path / "i.duckdb")
    for src, uid, kind, lot in _docs():
        con.execute(
            "INSERT INTO instruments (source_id, instrument_uid, doc_type, recorded_on, "
            "amount) VALUES (?, ?, ?, DATE '2020-01-01', 1000)",
            [src, uid, kind],
        )
        if lot:
            con.execute(
                "INSERT INTO instrument_parcels (source_id, instrument_uid, parcel_uid) "
                "VALUES (?, ?, ?)",
                [src, uid, lot],
            )
    for fips in COUNTIES:
        con.execute(
            "INSERT INTO parcel_values (source_id, parcel_uid, tax_year, "
            "appraised_total) VALUES ('v', ?, 2026, 100000)",
            [f"{fips}-1"],
        )
    return con


def test_county_status(index: duckdb.DuckDBPyConnection) -> None:
    rows = index.execute("SELECT fips, mortgages, tied, status FROM v_mortgage_search").fetchall()
    assert sorted(rows) == [
        ("10005", 20, 19, "searched"),
        ("42101", 20, 18, "partly_searched"),
        ("45051", 20, 1, "partly_searched"),
        ("49049", 20, 20, "searched"),
    ]


def test_a_mortgage_on_two_lots_counts_once(index: duckdb.DuckDBPyConnection) -> None:
    index.execute(
        "INSERT INTO instrument_parcels (source_id, instrument_uid, parcel_uid) "
        "SELECT source_id, instrument_uid, parcel_uid || '9' FROM instrument_parcels"
    )
    assert index.execute(
        "SELECT mortgages, tied FROM v_mortgage_search WHERE fips = '42101'"
    ).fetchone() == (20, 18)


def test_index_claims_equity_only_where_searched(index: duckdb.DuckDBPyConnection) -> None:
    rows = index.execute(
        "SELECT left(parcel_uid, 5), mortgage_search, equity_est, "
        "equity_partial_est, open_mortgages FROM v_parcel_equity"
    ).fetchall()
    assert sorted(rows) == [
        ("10005", "searched", 81000.0, None, 19),
        ("42101", "partly_searched", None, 82000.0, 18),
        ("45051", "partly_searched", None, 99000.0, 1),
        ("49049", "searched", 80000.0, None, 20),
    ]  # 12031 has deeds and a release on the parcel, and no mortgage: no row


def test_claim_package_reads_the_same_rule(index: duckdb.DuckDBPyConnection) -> None:
    known: dict[str, bool] = {}
    for fips in COUNTIES:
        _open_mortgages_on(index, f"{fips}-1", date(2026, 1, 1), known)
    assert known == {"49049": True, "10005": True, "42101": False, "45051": False, "12031": False}


def test_match_claims_equity_only_where_searched(tmp_path: Path) -> None:
    con = duckdb.connect()
    con.execute("CREATE MACRO name_key(s) AS s; CREATE MACRO name_words(s) AS 2")
    con.execute(
        "CREATE TABLE m_link (from_parcel_uid VARCHAR, to_parcel_uid VARCHAR, "
        "link_type VARCHAR); CREATE TABLE m_inst (source_id VARCHAR, instrument_uid "
        "VARCHAR, doc_type VARCHAR, recorded_on DATE, principal_amount DOUBLE, "
        "doc_type_raw VARCHAR); CREATE TABLE m_lot (instrument_uid VARCHAR, parcel_uid VARCHAR); "
        "CREATE TABLE m_ip (instrument_uid VARCHAR, party_id VARCHAR, role VARCHAR); "
        "CREATE TABLE m_party (party_id VARCHAR, raw_name VARCHAR); "
        "CREATE TABLE m_ref (from_uid VARCHAR, to_uid VARCHAR, ref_type VARCHAR); "
        "CREATE TABLE debtors (party_id VARCHAR, name_key VARCHAR)"
    )
    for src, uid, kind, lot in _docs():
        con.execute(
            "INSERT INTO m_inst VALUES (?, ?, ?, DATE '2020-01-01', 1000, NULL)", [src, uid, kind]
        )
        if lot:
            con.execute("INSERT INTO m_lot VALUES (?, ?)", [uid, lot])
    # 'both' owns in a searched and an unsearched county, 'none' matched no parcel.
    owns = [(f, f) for f in COUNTIES] + [("both", "49049"), ("both", "12031")]
    con.execute("CREATE TABLE matches (debtor_party_id VARCHAR, parcel_uid VARCHAR)")
    con.executemany("INSERT INTO matches VALUES (?, ?)", [(d, f"{f}-1") for d, f in owns])
    con.execute(
        "CREATE TABLE debtor_summary AS SELECT DISTINCT debtor_party_id, 100000.0 AS "
        "parcel_value FROM matches UNION ALL SELECT 'none', 100000.0"
    )
    con.execute(equity.SQL)  # the steps of equity.compute, on these tables
    release_links.link(con)
    con.execute(equity.STATUS_SQL)
    papers = tmp_path / "recorder" / "instrument"  # one_debt reads the papers from the lake
    papers.mkdir(parents=True)
    con.execute(f"COPY m_inst TO '{papers / 'a.parquet'}' (FORMAT parquet)")
    equity.one_debt(con, tmp_path, ["recorder"])
    equity.lease_loans(con)
    con.execute(equity.DEBTOR_SQL)
    rows = con.execute(
        "SELECT debtor_party_id, mortgage_search, mortgages_checked, equity_est, "
        "equity_partial_est FROM temp.debtor_summary"
    ).fetchall()
    assert sorted(rows) == [
        ("10005", "searched", True, 81000.0, None),
        ("12031", "not_searched", False, None, None),
        ("42101", "partly_searched", False, None, 82000.0),
        ("45051", "partly_searched", False, None, 99000.0),
        ("49049", "searched", True, 80000.0, None),
        ("both", "partly_searched", False, None, 80000.0),
        ("none", "not_searched", False, None, None),
    ]


def test_an_untied_source_does_not_lower_a_complete_one() -> None:
    con = duckdb.connect()
    con.execute(
        "CREATE TABLE i AS SELECT * FROM (VALUES ('a', 'a1', 'MORTGAGE'), "
        "('b', 'b1', 'MORTGAGE')) t(source_id, instrument_uid, doc_type); "
        "CREATE TABLE x AS SELECT 'a1' AS instrument_uid, '49049-1' AS parcel_uid"
    )
    assert con.execute(county_sql("i", "x", "instrument_uid")).fetchall() == [
        ("49049", 1, 1, "searched")
    ]
