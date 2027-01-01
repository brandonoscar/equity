"""Mortgages recorded against lots their borrower does not own (equity.matching.other_interest)."""

from __future__ import annotations

from collections.abc import Callable
from datetime import date
from pathlib import Path
from typing import Any

import duckdb
import pytest

from equity import claim_package, forensic, search_index, title_report
from equity.matching import other_interest
from tests.e2e.test_scenarios import _index
from tests.e2e.world import write_sources

OR, FIPS = "pa.testcounty.or", "42019"
N = 14
GAS, BANK = "GASTEST ENERGY LLC", "TESTOWNER LENDER BANK"
WORDS = ["ALPHA", "BRAVO", "CHARLIE", "DELTA", "ECHO", "FOXTROT", "GOLF", "HOTEL", "INDIA",
         "JULIET", "KILO", "LIMA", "MIKE", "OSCAR"]  # fmt: skip


def lot(i: int) -> str:
    return f"{FIPS}-{i:03}"


def index(tmp: Path, borrower: str = GAS, first: int = 0, own: dict[int, str] | None = None,
          raw: str = "WARRANTY DEED", bought_on: str = "2010-01-05",
          seller: dict[int, str] | None = None) -> duckdb.DuckDBPyConnection:  # fmt: skip
    """N lots, each sold to another person (`own` names other buyers), and one mortgage on those
    from `first` on; lot 2 carries its owner's own mortgage too."""
    people = {i: (own or {}).get(i, f"{w}SON TESTOWNER{i}") for i, w in enumerate(WORDS)}
    docs: list[dict[str, Any]] = []
    parties: list[tuple[str, str, str]] = []
    lots: list[tuple[str, int]] = []
    for i, who in people.items():
        docs.append({"instrument_uid": f"d{i}", "doc_type": "DEED", "doc_type_raw": raw,
                     "recorded_on": bought_on, "principal_amount": None})  # fmt: skip
        sold_by = (seller or {}).get(i, f"{WORDS[-1 - i]}MAN SELLERTEST{i}")
        parties += [(f"d{i}", who, "grantee"), (f"d{i}", sold_by, "grantor")]
        lots.append((f"d{i}", i))
    docs.append({"instrument_uid": "big", "doc_type": "MORTGAGE", "doc_type_raw": "MTG",
                 "recorded_on": "2018-01-05", "principal_amount": 300000000})  # fmt: skip
    parties += [("big", borrower, "borrower"), ("big", BANK, "lender")]
    lots += [("big", i) for i in range(first, N)]
    docs.append({"instrument_uid": "m2", "doc_type": "MORTGAGE", "doc_type_raw": "MTG",
                 "recorded_on": "2019-01-05", "principal_amount": 90000})  # fmt: skip
    parties += [("m2", people[2], "borrower"), ("m2", BANK, "lender")]
    lots.append(("m2", 2))
    names = sorted({n for _u, n, _r in parties})
    write_sources(tmp / "lake", {
        "pa.testcounty.parcels": {"parcel": [
            {"parcel_uid": lot(i), "jurisdiction": FIPS} for i in range(N + 1)]},
        OR: {"party": [{"party_id": f"p{k}", "raw_name": n} for k, n in enumerate(names)],
             "instrument": docs,
             "instrument_party": [{"instrument_uid": u, "party_id": f"p{names.index(n)}",
                                   "role": r} for u, n, r in parties],
             "instrument_parcel": [{"instrument_uid": u, "parcel_uid": lot(i)}
                                   for u, i in lots]}})  # fmt: skip
    return _index(tmp / "lake", tmp / "i.duckdb")


def found(con: duckdb.DuckDBPyConnection) -> set[str]:
    return {r[0] for r in con.execute("SELECT parcel_uid FROM other_interest_lots").fetchall()}


def test_a_gas_companys_loan_is_listed_apart_and_counted_nowhere(tmp_path: Path) -> None:
    con = index(tmp_path, own={5: GAS})
    assert found(con) == {lot(i) for i in range(N)} - {lot(5)}  # lot 5 is the company's own
    s = forensic.priority_stack(con, lot(2))
    assert s["mortgage_debts"]["refs"] == [f"{OR}:m2"]
    assert s["mortgage_debts"]["principal_known"] == 90000.0
    assert [d["instrument_uid"] for d in s["encumbrances"]] == ["m2"]
    assert s["positions"][0]["rank"] == 1
    (x,) = s["other_interest_loans"]
    assert (x["ref"], x["lots"], x["lots_with_holder"], x["lots_borrower_named"]) == (
        f"{OR}:big", N, N, 1)  # fmt: skip
    theirs = forensic.priority_stack(con, lot(5))
    assert theirs["mortgage_debts"]["principal_known"] == 300000000.0
    assert theirs["other_interest_loans"] == []
    got = claim_package._open_mortgages_on(con, lot(2), date(2020, 1, 1), {FIPS: True})
    assert [m["ref"] for m in got["mortgages"]] == [f"{OR}:m2"]
    r = title_report.report(con, lot(2))
    assert r is not None
    assert [g for g in r["gaps"] if "not counted as owed" in g and f"{N} lots" in g]


def bought(con: duckdb.DuckDBPyConnection, buyer: str, raw: str, on: str) -> None:
    """Every lot's owner sells it to `buyer`."""
    con.execute("INSERT INTO names (source_id, party_id, raw_name, name_key) "
                "VALUES (?, 'buyer', ?, name_key(?))", [OR, buyer, buyer])  # fmt: skip
    for i in range(N):
        con.execute("INSERT INTO instruments (source_id, instrument_uid, doc_type, doc_type_raw, "
                    "recorded_on) VALUES (?, ?, 'DEED', ?, ?)", [OR, f"b{i}", raw, on])  # fmt: skip
        con.execute("INSERT INTO instrument_parcels (source_id, instrument_uid, parcel_uid) "
                    "VALUES (?, ?, ?)", [OR, f"b{i}", lot(i)])  # fmt: skip
        con.execute("INSERT INTO instrument_parties VALUES (?, ?, 'buyer', 'grantee')",
                    [OR, f"b{i}"])  # fmt: skip


CASES: dict[str, Callable[[Path], duckdb.DuckDBPyConnection]] = {
    "few_lots": lambda tmp: index(tmp, first=5),
    # a company that says nothing of energy, whatever the lots' owners: its purchase deeds may
    # not be loaded, or its subsidiaries hold the lots
    "trade": lambda tmp: index(tmp, "TESTRENT HOLDCO LLC"),
    "place": lambda tmp: index(tmp, "COAL CREEK HOMES LLC"),
    "street": lambda tmp: index(tmp, "ROYALTON APARTMENTS LLC"),
    "own_lots": lambda tmp: index(tmp, own=dict.fromkeys(range(N), GAS)),
    # sold on later: the deeds after the loan name it as the seller
    "deed_after": lambda tmp: index(tmp, bought_on="2021-01-05",
                                    seller=dict.fromkeys(range(N), GAS)),
    # deeds of minerals say nothing of who owns the surface
    "mineral": lambda tmp: index(tmp, raw="MINERAL DEED"),
}  # fmt: skip


@pytest.mark.parametrize("case", CASES)
def test_when_the_records_do_not_show_it(tmp_path: Path, case: str) -> None:
    """Each stays an ordinary open mortgage."""
    con = CASES[case](tmp_path)
    assert found(con) == set()
    s = forensic.priority_stack(con, lot(9))
    assert s["mortgage_debts"]["principal_known"] == 300000000.0


def test_lots_the_company_bought_are_its_own_however_the_deed_prints_it(tmp_path: Path) -> None:
    con = index(tmp_path, "A F E OIL CO")
    assert other_interest.build(con) == N
    con.execute("BEGIN")
    con.execute("INSERT INTO instrument_parties VALUES (?, 'big', 'unnamed', 'borrower')", [OR])
    con.execute("COMMIT")
    assert other_interest.build(con) == 0  # a borrower whose name is not loaded
    con.execute("DELETE FROM instrument_parties WHERE party_id = 'unnamed'")
    bought(con, "AFE, INC.", "DEED WITH EASEMENTS", "2018-01-09")  # days after the loan
    assert other_interest.build(con) == 0


def test_a_mineral_deed_names_no_owner_and_keeps_a_lot_of_its_buyer(tmp_path: Path) -> None:
    con = index(tmp_path)
    con.execute("UPDATE instruments SET doc_type_raw = 'MINERAL DEED' "
                "WHERE instrument_uid IN ('d7', 'd9', 'd11')")  # fmt: skip
    con.execute("UPDATE instrument_parties SET party_id = (SELECT party_id FROM "
                "instrument_parties WHERE instrument_uid = 'big' AND role = 'borrower') "
                "WHERE instrument_uid IN ('d7', 'd11') AND role = 'grantee'")  # fmt: skip
    assert other_interest.build(con) == N - 2  # 7 and 11: may be its own, and still counted
    assert con.execute("SELECT parcel_uid FROM other_interest_lots "
                       "WHERE NOT holder_known").fetchall() == [(lot(9),)]  # fmt: skip


def test_the_leads_judgments_and_stack_agree(tmp_path: Path) -> None:
    con = index(tmp_path)
    who = con.execute("SELECT party_id FROM instrument_parties WHERE instrument_uid = 'd9' "
                      "AND role = 'grantee'").fetchone()  # fmt: skip
    assert who is not None
    con.execute("INSERT INTO instruments (source_id, instrument_uid, doc_type, recorded_on, "
                "amount) VALUES (?, 'j9', 'JUDGMENT_LIEN', '2021-01-01', 5000)", [OR])  # fmt: skip
    con.execute("INSERT INTO instrument_parcels (source_id, instrument_uid, parcel_uid) "
                "VALUES (?, 'j9', ?)", [OR, lot(9)])  # fmt: skip
    con.execute("INSERT INTO instrument_parties VALUES (?, 'j9', ?, 'debtor')", [OR, who[0]])
    con.execute("INSERT INTO owners VALUES (?, ?, ?, NULL)", [OR, who[0], lot(9)])
    con.execute("INSERT INTO parcel_values (source_id, parcel_uid, tax_year, assessed_value) "
                "VALUES ('pa.testcounty.parcels', ?, 2025, 100000)", [lot(9)])  # fmt: skip

    def behind() -> list[float | None]:
        search_index.store_recorder_coverage(con)
        for t in ("parcel_equity", "debtor_owner_candidates"):
            con.execute(f"DROP TABLE IF EXISTS {t}")
            search_index.store_view(con, t)
        search_index.store_leads(con)
        search_index.store_judgments(con)
        out = [con.execute(f"SELECT equity_behind_lien FROM {t}").fetchone()
               for t in ("leads", "judgments_ranked")]  # fmt: skip
        s = forensic.priority_stack(con, lot(9), "j9")
        return [*(r[0] if r else -1 for r in out), s["position"]["equity_behind_lien"]]

    assert behind() == [100000.0] * 3
    con.execute("UPDATE other_interest_lots SET holder_known = false")
    assert behind() == [None] * 3


def test_a_lot_no_paper_names_an_owner_of_reads_unknown(tmp_path: Path) -> None:
    con = index(tmp_path, own={5: GAS})
    con.execute("DELETE FROM instrument_parcels WHERE instrument_uid = 'd3'")
    assert other_interest.build(con) == N - 1
    for i, known in ((3, False), (4, True)):
        s = forensic.priority_stack(con, lot(i))
        assert s["mortgage_debts"]["debts"] == 0
        assert [x["holder_known"] for x in s["other_interest_loans"]] == [known]
    r = title_report.report(con, lot(3))
    assert r is not None
    assert [g for g in r["gaps"] if "can't be told" in g]
    (m,) = claim_package._open_mortgages_on(con, lot(3), date(2020, 1, 1), {FIPS: True})[
        "mortgages"
    ]
    assert (m["ref"], m["amount"]) == (f"{OR}:big", None)
    con.executemany("INSERT INTO parcel_values (source_id, parcel_uid, tax_year, assessed_value) "
                    "VALUES ('pa.testcounty.parcels', ?, 2025, 100000)",
                    [[lot(i)] for i in (2, 3, 4, 5)])  # fmt: skip
    got = con.execute("SELECT parcel_uid, coalesce(equity_est, equity_partial_est), "
                      "other_interest_loans FROM v_parcel_equity ORDER BY 1")  # fmt: skip
    assert got.fetchall() == [(lot(2), 10000.0, 1), (lot(3), None, 1), (lot(4), 100000.0, 1),
                   (lot(5), -299900000.0, 0)]  # fmt: skip
    (v,) = forensic.priority_stack(con, lot(3))["equity_by_value"]
    assert v["value_less_open_mortgages"] is None
    # a mortgage on many lots is one mortgage on each, and once it is paid nothing is unknown
    one = "SELECT mortgages, open_mortgages FROM v_parcel_equity WHERE parcel_uid = ?"
    con.execute("INSERT INTO instrument_parcels (source_id, instrument_uid, parcel_uid, method) "
                "VALUES (?, 'big', ?, 'again')", [OR, lot(5)])  # fmt: skip
    assert con.execute(one, [lot(5)]).fetchall() == [(1, 1)]
    con.execute("INSERT INTO instruments (source_id, instrument_uid, doc_type, recorded_on) "
                "VALUES (?, 'r1', 'RELEASE', '2020-01-01')", [OR])  # fmt: skip
    con.execute("INSERT INTO instrument_refs VALUES (?, 'r1', 'big', 'releases')", [OR])
    paid = con.execute("SELECT coalesce(equity_est, equity_partial_est) FROM v_parcel_equity "
                       "ORDER BY parcel_uid").fetchall()  # fmt: skip
    assert paid == [(10000.0,), (100000.0,), (100000.0,), (100000.0,)]
