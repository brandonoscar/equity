"""The weekly match's equity without a company's loan on lots it only leases
(equity.matching.equity.lease_loans, docs/other_interest.md). Made-up names and lots."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import duckdb

from equity.matching import equity, liens_ahead, release_links

FIPS, SRC, ROLL, N = "42019", "pa.testcounty.or", "pa.testcounty.parcels", 14
WORDS = ("ALPHA", "BRAVO", "CHARLIE", "DELTA", "ECHO", "FOXTROT", "GOLF",
         "HOTEL", "INDIA", "JULIET", "KILO", "LIMA", "MIKE", "NOVEMBER")  # fmt: skip


def lot(i: int) -> str:
    return f"{FIPS}-T{i:03d}"


def match(tmp: Path, company: str = "GASTEST ENERGY LLC", deeds: int = N,
          roll: dict[int, str] | None = None, bill: int | None = None
          ) -> duckdb.DuckDBPyConnection:  # fmt: skip
    """equity.compute for the owner of lot 3, worth 100,000. Each of N lots was deeded to its own
    owner (the first `deeds` of them) in 2010; `company` put a 300 million mortgage on all of
    them in 2018, and lot 3's owner a 90,000 one in 2012. `roll`: the tax roll's owners. `bill`:
    a unit whose billing lot the company owns, as debtor dg."""
    con = release_links.connect()

    def part(src: str, table: str, cols: str, rows: list[tuple[Any, ...]]) -> None:
        folder = tmp / src / table
        folder.mkdir(parents=True)
        con.execute(f"CREATE TABLE part ({cols})")
        con.executemany(f"INSERT INTO part VALUES ({', '.join('?' for _ in rows[0])})", rows)
        con.execute(f"COPY part TO '{folder}/0.parquet' (FORMAT PARQUET); DROP TABLE part")

    who = {i: f"{w}SON TESTOWNER" for i, w in enumerate(WORDS)}
    part(SRC, "instrument", "instrument_uid VARCHAR, source_id VARCHAR, doc_type VARCHAR, "
         "recorded_on DATE, principal_amount DOUBLE",
         [(f"d{i}", SRC, "DEED", "2010-05-01", None) for i in range(deeds)]
         + [("own", SRC, "MORTGAGE", "2012-01-05", 90000.0),
            ("big", SRC, "MORTGAGE", "2018-01-05", 300000000.0)])  # fmt: skip
    part(SRC, "instrument_party", "instrument_uid VARCHAR, party_id VARCHAR, role VARCHAR",
         [(f"d{i}", f"p{i}", "grantee") for i in range(deeds)]
         + [("own", "p3", "borrower"), ("own", "bank", "lender"),
            ("big", "gas", "borrower"), ("big", "bank", "lender")])  # fmt: skip
    part(SRC, "party", "party_id VARCHAR, raw_name VARCHAR",
         [("gas", company), ("bank", "TESTOWNER LENDER BANK")]
         + [(f"p{i}", n) for i, n in who.items()])  # fmt: skip
    part(SRC, "instrument_parcel", "instrument_uid VARCHAR, parcel_uid VARCHAR",
         [(f"d{i}", lot(i)) for i in range(deeds)] + [("own", lot(3))]
         + [("big", lot(i)) for i in range(N)])  # fmt: skip
    if roll:
        part(ROLL, "owner_snapshot", "parcel_uid VARCHAR, party_id VARCHAR",
             [(lot(i), f"r{i}") for i in roll])  # fmt: skip
        part(ROLL, "party", "party_id VARCHAR, raw_name VARCHAR",
             [(f"r{i}", n) for i, n in roll.items()])  # fmt: skip
        for view, table in (("o_snap", "owner_snapshot"), ("o_party", "party")):
            con.execute(f"CREATE TEMP VIEW {view} AS SELECT * FROM "
                        f"read_parquet('{tmp}/{ROLL}/{table}/*.parquet')")  # fmt: skip
    con.execute("CREATE TEMP TABLE matches (debtor_party_id VARCHAR, parcel_uid VARCHAR, "
                "instrument_uid VARCHAR, decision VARCHAR)")  # fmt: skip
    con.executemany("INSERT INTO matches VALUES (?, ?, ?, 'auto')",
                    [("d3", lot(3), "c3"), ("d13", lot(13), "c13")])  # fmt: skip
    con.execute("CREATE TEMP TABLE debtors AS SELECT * FROM (VALUES "
                f"('d3', name_key('{who[3]}')), ('d13', name_key('{who[13]}'))) "
                "t(party_id, name_key)")  # fmt: skip
    con.execute("CREATE TEMP TABLE debtor_summary AS SELECT debtor_party_id, 1e5 AS parcel_value "
                "FROM matches")  # fmt: skip
    links: list[str] = []
    if bill is not None:
        links = ["links"]
        part("links", "parcel_link", "from_parcel_uid VARCHAR, to_parcel_uid VARCHAR, "
             "link_type VARCHAR", [(lot(bill), f"{FIPS}-BILL", "condo_unit_of")])  # fmt: skip
        con.execute(f"INSERT INTO matches VALUES ('dg', '{FIPS}-BILL', 'cg', 'auto')")
        con.execute(f"INSERT INTO debtors VALUES ('dg', name_key('{company}'))")
        con.execute("INSERT INTO debtor_summary VALUES ('dg', 1e5)")
    equity.compute(con, tmp, [SRC], links)
    return con


def totals(con: duckdb.DuckDBPyConnection) -> dict[str, tuple[Any, ...]]:
    return {r[0]: r[1:] for r in con.execute(
        "SELECT debtor_party_id, open_mortgages, equity_est, other_interest_loans, "
        "other_interest_unclear FROM debtor_summary").fetchall()}  # fmt: skip


def test_a_company_loan_is_not_taken_off_the_owners_equity(tmp_path: Path) -> None:
    con = match(tmp_path)
    assert totals(con) == {"d3": (1, 10000.0, 1, 0), "d13": (0, 100000.0, 1, 0)}
    assert con.execute("SELECT DISTINCT instrument_uid, other_interest FROM mortgage_status "
                       "ORDER BY 1").fetchall() == [
        ("big", "not_owner"), ("own", None)]  # fmt: skip


def test_an_owner_no_record_names_leaves_equity_unknown(tmp_path: Path) -> None:
    con = match(tmp_path / "a", deeds=12)
    assert totals(con) == {"d3": (1, 10000.0, 1, 0), "d13": (0, None, 0, 1)}
    con = match(tmp_path / "b", deeds=12, roll={13: "NOVEMBERSON TESTOWNER"})  # the roll does
    assert totals(con)["d13"] == (0, 100000.0, 1, 0)
    con = match(tmp_path / "c", deeds=12, roll={13: "GASTEST ENERGY"})  # the company's own lot
    assert totals(con)["d13"] == (1, -299900000.0, 0, 0)


def test_the_company_as_debtor_keeps_its_own_loan(tmp_path: Path) -> None:
    con = match(tmp_path, deeds=12, bill=12)
    assert totals(con)["dg"] == (1, -299900000.0, 0, 0)
    assert totals(con)["d3"] == (1, 10000.0, 1, 0)


def test_any_other_borrower_on_many_lots_still_counts(tmp_path: Path) -> None:
    assert totals(match(tmp_path, "TESTRENT HOLDCO LLC")) == {
        "d3": (2, -299990000.0, 0, 0), "d13": (1, -299900000.0, 0, 0)}  # fmt: skip


def test_it_is_not_ahead_of_a_claim(tmp_path: Path) -> None:
    con = match(tmp_path, deeds=12)
    con.execute("CREATE TEMP TABLE claims AS SELECT instrument_uid AS claim_uid, "
                "DATE '2024-01-05' AS claim_on, 5000.0 AS amount, 'judgment' AS debt_kind, "
                "true AS is_claim, false AS released, [debtor_party_id] AS person_ids, "
                "['TESTACME LLC'] AS creditor_names FROM matches")  # fmt: skip
    con.execute("CREATE TEMP TABLE value_estimates AS SELECT parcel_uid, 'r' AS source_id, "
                "2025 AS tax_year, 'assessed' AS basis, 1e5 AS value FROM matches")  # fmt: skip
    con.execute("CREATE TEMP TABLE derived_fact (subject_id VARCHAR, related_id VARCHAR, "
                "fact VARCHAR, value_bool BOOLEAN, value_text VARCHAR)")  # fmt: skip
    liens_ahead.build(con)
    assert {r[0]: r[1] for r in con.execute(
        "SELECT claim_uid, equity_recorded FROM claim_equity").fetchall()} == {
        "c3": 10000.0, "c13": None}  # fmt: skip
