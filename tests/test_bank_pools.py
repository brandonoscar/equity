"""Bank pools on a made-up lake: two courts, one that records holders and one that records only
the plaintiff. Every name is invented."""

from __future__ import annotations

import csv
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

import duckdb
import pytest

from equity import bank_pools as bp
from equity.big_creditors import BigCreditors
from equity.creditor_contacts import reader

ZORVAN = "mega bank Zorvan Bank, National Association (FDIC cert 1, $100B assets), FDIC 2026-12-15"
BOTH = ("mega bank Zorvan Bank, National Association (FDIC cert 1, $100B assets) or Yarrow Bank, "
        "National Association (FDIC cert 2, $50B assets), FDIC 2026-12-15")  # fmt: skip
BIG = BigCreditors(
    {"ZORVAN BANK": ZORVAN, "QUELLIN SAVINGS BANK": ZORVAN, "YARROW BANK": BOTH},
    shared_keys={"TELLMAR BANK": "mega bank Zorvan Bank, National Association (FDIC cert 1)"},
)
HOLDS = "pa.testco.civil_judgments"
FILED = "tx.testco.jp_civil_judgments"


def _table(lake: Path, source: str, table: str, rows: list[dict[str, Any]]) -> None:
    d = lake / source / table
    d.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect()
    cols = list(rows[0])
    con.execute("CREATE TABLE t AS SELECT * FROM (VALUES " + ", ".join(
        "(" + ", ".join("?" for _ in cols) + ")" for _ in rows) + f") v({', '.join(cols)})",
        [r[c] for r in rows for c in cols])  # fmt: skip
    con.execute(f"COPY t TO '{d / '00000.parquet'}' (FORMAT parquet)")


def _court(lake: Path, source: str, judgments: list[tuple[Any, ...]], holders: bool,
           events: list[tuple[str, str]] = ()) -> None:  # type: ignore[assignment]  # fmt: skip
    """judgments: (docket, creditor, debtor, amount, type)."""
    parties: dict[str, dict[str, str]] = {}
    jrows: list[dict[str, Any]] = []
    cases, obligors, held, cps = [], [], [], []
    for i, (docket, creditor, debtor, amount, kind) in enumerate(judgments):
        case = f"{source}:{docket}"
        for name, org in ((creditor, True), (debtor, False)):
            parties.setdefault(name, {"party_id": f"P{len(parties)}", "raw_name": name,
                                      "party_kind": "org" if org else "person"})  # fmt: skip
        uid = f"J{i}"
        jrows.append({"judgment_uid": uid, "case_uid": case, "entered_on": date(2015, 1, 1 + i),
                      "principal": Decimal(amount) if amount else None, "judgment_type": kind,
                      "retrieved_at": date(2026, 12, 1)})  # fmt: skip
        cases.append({"case_uid": case, "status": "open", "case_type": "CIVIL"})
        obligors.append({"judgment_uid": uid, "party_id": parties[debtor]["party_id"]})
        held.append({"claim_uid": uid, "claim_kind": "judgment",
                     "holder_party_id": parties[creditor]["party_id"]})  # fmt: skip
        cps += [
            {"case_uid": case, "party_id": parties[creditor]["party_id"], "role": "plaintiff"},
            {"case_uid": case, "party_id": parties[debtor]["party_id"], "role": "defendant"},
        ]
    _table(lake, source, "party", list(parties.values()))
    _table(lake, source, "judgment", jrows)
    _table(lake, source, "court_case", cases)
    if holders:
        _table(lake, source, "judgment_obligor", obligors)
        _table(lake, source, "claim_holder", held)
    else:
        _table(lake, source, "case_party", cps)
    if events:
        _table(lake, source, "judgment_event", [
            {"judgment_uid": u, "event": e, "event_date": date(2020, 1, 1), "amount": None}
            for u, e in events])  # fmt: skip


@pytest.fixture
def lake(tmp_path: Path) -> Path:
    lake = tmp_path / "lake"
    _court(lake, HOLDS, [
        ("2019-CV-0001", "ZORVAN BANK NA", "TESTOWNER ONE", "5000.00", "money"),
        ("2019-CV-0002", "ZORVAN BANK, N.A.", "TESTOWNER TWO", "7000.00", "money"),
        ("2019-CV-0003", "QUELLIN SAVINGS BANK", "TESTOWNER THREE", "9000.00", "money"),
        ("2019-CV-0004", "ZORVAN BANK NA", "TESTOWNER FOUR", "1100.00", "money"),  # satisfied
        ("2019-CV-0005", "QUELLIN FUNDING LLC", "TESTOWNER FIVE", "3000.00", "money"),
        ("2019-CV-0006", "TELLMAR STATE BANK", "TESTOWNER SIX", "2000.00", "money"),
        ("2019-CV-0007", "TELLMAR BANK", "TESTOWNER SEVEN", "2500.00", "money"),
        ("2019-CV-0008", "YARROW BANK", "TESTOWNER EIGHT", "4000.00", "money"),
    ], holders=True, events=[("J3", "satisfied")])  # fmt: skip
    _court(lake, FILED, [
        ("JP-1", "ZORVAN BANK", "TESTOWNER NINE", "6000.00", "default"),
        ("JP-2", "ZORVAN BANK", "TESTOWNER TEN", None, "other"),  # no amount, not money
    ], holders=False)  # fmt: skip
    return lake


def _run(lake: Path, held: bp.Held | None = None, min_open: int = 3) -> tuple[Any, Any]:
    con = duckdb.connect()
    tables = bp.local_tables(lake)
    found = bp.judgments(con, reader(con, lake), sorted(tables), BIG, tables)
    return bp.pools(found, held or bp.Held(), min_open, today=date(2026, 12, 31))


def _bank(banks: list[dict[str, Any]], key: str) -> dict[str, Any]:
    return next(b for b in banks if b["bank_key"] == key)


def test_old_names_join_one_bank(lake: Path) -> None:
    banks, _ = _run(lake)
    z = _bank(banks, "FDIC 1")
    assert z["open_on_record"] == 3  # ZORVAN BANK NA twice, QUELLIN SAVINGS BANK (an old name)
    assert z["open_left"] == Decimal("21000.00")
    assert "QUELLIN SAVINGS BANK (1)" in z["names_printed"]
    assert z["largest_bank"] and z["pool"]


def test_satisfied_is_ended_not_open(lake: Path) -> None:
    banks, rows = _run(lake)
    assert _bank(banks, "FDIC 1")["ended"] == 1
    assert {r["status"] for r in rows if "0004" in r["docket"]} == {"ended"}


def test_plaintiff_only_court_is_cant_tell_never_open(lake: Path) -> None:
    banks, rows = _run(lake)
    z = _bank(banks, "FDIC 1")
    assert z["cant_tell"] == 1 and z["cant_tell_left"] == Decimal("6000.00")
    filed = [r for r in rows if r["source"] == FILED]
    assert [(r["status"], r["holder"]) for r in filed] == [("cant_tell", "plaintiff as filed")]
    assert "record only the plaintiff" in z["check"]
    assert "print no satisfactions" in z["check"]


def test_not_a_bank_is_left_out(lake: Path) -> None:
    _, rows = _run(lake)
    assert not [r for r in rows if "FUNDING" in r["holder_printed"]]
    assert bp.bank_of("TESTCO SAVINGS LIFE INS CO", BIG) is None


def test_a_trust_suing_by_its_trustee_bank_says_so() -> None:
    b = bp.bank_of("TESTOWNER TRUST 2019-1 BY ZORVAN BANK AS TRUSTEE", BIG)
    assert b is not None and "trustee" in b.check and b.key.startswith("trust:")


def test_cant_tell_can_make_a_pool_if_unpaid(lake: Path) -> None:
    banks, _ = _run(lake, min_open=4)
    z = _bank(banks, "FDIC 1")
    assert not z["pool"] and z["pool_if_unpaid"]  # 3 open on record + 1 in a court without endings


def test_smaller_bank_by_printed_name(lake: Path) -> None:
    banks, _ = _run(lake)
    t = _bank(banks, "TELLMARSTATEBANK")
    assert not t["largest_bank"] and "old names not known" in t["who"]
    assert t["open_on_record"] == 1 and not t["pool"]


def test_shared_name_is_not_joined_and_says_so(lake: Path) -> None:
    banks, _ = _run(lake)
    t = _bank(banks, "TELLMARBANK")
    assert not t["largest_bank"]
    assert "may be mega bank Zorvan Bank" in t["check"]


def test_a_name_of_two_banks_is_its_own_line(lake: Path) -> None:
    banks, _ = _run(lake)
    y = _bank(banks, "FDIC 1 or FDIC 2")
    assert y["open_on_record"] == 1 and "which one can't tell" in y["check"]


def test_held_already_is_left_out_and_counted(lake: Path, tmp_path: Path) -> None:
    path = tmp_path / "held.csv"
    path.write_text("state,county,docket\nPA,Testco County,2019 CV 1\n", encoding="utf-8")
    banks, rows = _run(lake, bp.Held.read(path))
    z = _bank(banks, "FDIC 1")
    assert z["held_already"] == 1 and z["open_on_record"] == 2
    assert not [r for r in rows if r["docket"] == "2019-CV-0001"]


def test_pool_needs_min_open(lake: Path) -> None:
    banks, _ = _run(lake, min_open=4)
    assert not _bank(banks, "FDIC 1")["pool"]


def test_judgment_row_has_age_and_no_price(lake: Path) -> None:
    _, rows = _run(lake)
    r = next(r for r in rows if r["docket"] == "2019-CV-0003")
    assert r["years_old"] == 12.0 and r["left"] == Decimal("9000.00")
    assert "price" not in " ".join(rows[0])


@pytest.mark.parametrize(("a", "b"), [("2019-CV-01234", "2019 CV 1234"), ("cv-007", "CV7"),
                                      ("JP-1", "jp 001")])  # fmt: skip
def test_docket_key(a: str, b: str) -> None:
    assert bp.docket_key(a) == bp.docket_key(b)


def test_held_matches_a_docket_however_printed(tmp_path: Path) -> None:
    path = tmp_path / "held.csv"
    path.write_text("state,county,docket\nPA,Testco,2019-CV-04321-NT / 2019-CV-7\n",
                    encoding="utf-8")  # fmt: skip
    held = bp.Held.read(path)
    assert held.has("PA", "TESTCO", "2019-CV-4321") and held.has("PA", "testco", "2019 CV 0007")
    assert not held.has("PA", "TESTCO", "2019-CV-4322") and not held.has(
        "NY", "TESTCO", "2019-CV-7"
    )


def test_docket_key_keeps_numbers_apart() -> None:
    assert bp.docket_key("2019-CV-12") != bp.docket_key("2019-CV-120")


def test_plan_stops_before_the_budget() -> None:
    listed = {"a": {"a/judgment": 400, "a/party": 500}, "b": {"b/judgment": 300}}
    assert bp.plan(listed, 1000) == (["a/judgment", "a/party"], 900)
    assert bp.plan(listed, 1000, spent=200) == (["a/judgment"], 600)


def test_place() -> None:
    assert bp.place("pa.dauphin.civil_judgments") == ("PA", "DAUPHIN")
    assert bp.place("tx.harris.jp.civil_judgments") == ("TX", "HARRIS")


def test_cli_writes_three_files(
    lake: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(bp, "load_big", lambda: BIG)
    out = tmp_path / "out"
    assert bp.main(["pools", "--lake", str(lake), "--out", str(out), "--min-open", "3"]) == 0
    with (out / "pools.csv").open(encoding="utf-8") as f:
        pools = list(csv.DictReader(f))
    assert [(p["bank"], p["bank_key"]) for p in pools] == [
        ("Zorvan Bank, National Association", "FDIC 1")
    ]
    assert (out / "banks.csv").exists() and (out / "judgments.csv").exists()


# -- regressions found by a break-it review ---------------------------------------------------


def test_a_court_printing_only_vacaturs_is_cant_tell(tmp_path: Path) -> None:
    lake = tmp_path / "lake"
    _court(lake, FILED, [
        ("JP-1", "ZORVAN BANK", "TESTOWNER ONE", "6000.00", "default"),
        ("JP-2", "ZORVAN BANK", "TESTOWNER TWO", "7000.00", "default"),
    ], holders=False, events=[("J1", "vacated")])  # fmt: skip
    banks, _ = _run(lake)
    z = _bank(banks, "FDIC 1")
    assert z["open_on_record"] == 0 and z["cant_tell"] == 1 and z["ended"] == 1


@pytest.mark.parametrize("name", [
    "QUELLIN RECOVERY LLC ORIGINAL CREDITOR ZORVAN BANK",
    "QUELLIN FUNDING LLC ASSIGNEE ZORVAN BANK",
    "QUELLIN CAPITAL SII ZORVAN BANK",
    "ZORVAN BANK NA ASSIGNOR TO QUELLIN FUNDING",
    "QUELLIN BANK RECOVERY LLC",
    "NATIONAL ASSOCIATION OF TESTCO REALTORS",
    "TESTCO SAVINGS PLAN",
    "QUELLIN FUNDING (ZORVAN BANK)",
])  # fmt: skip
def test_not_a_bank_alone(name: str) -> None:
    assert bp.bank_of(name, BIG) is None


def test_a_trustee_judgment_is_not_in_the_bank_pool(tmp_path: Path) -> None:
    lake = tmp_path / "lake"
    trustee = "ZORVAN BANK NA AS TRUSTEE FOR TESTCO MORTGAGE LOAN TRUST 2006-1"
    _court(lake, HOLDS, [
        ("2019-CV-0001", "ZORVAN BANK NA", "TESTOWNER ONE", "5000.00", "money"),
        ("2019-CV-0002", trustee, "TESTOWNER TWO", "7000.00", "money"),
    ], holders=True, events=[("J0", "partial_satisfaction")])  # fmt: skip
    banks, _ = _run(lake)
    assert _bank(banks, "FDIC 1")["open_on_record"] == 1
    t = next(b for b in banks if b["bank_key"].startswith("trust:"))
    assert t["open_on_record"] == 1 and not t["largest_bank"]


def test_two_plaintiffs_are_never_open(tmp_path: Path) -> None:
    lake = tmp_path / "lake"
    _court(lake, FILED, [("JP-1", "ZORVAN BANK", "TESTOWNER ONE", "6000.00", "default")],
           holders=False)  # fmt: skip
    _table(lake, FILED, "party", [
        {"party_id": "P0", "raw_name": "ZORVAN BANK", "party_kind": "org"},
        {"party_id": "P1", "raw_name": "TESTOWNER ONE", "party_kind": "person"},
        {"party_id": "P2", "raw_name": "TELLMAR STATE BANK", "party_kind": "org"},
    ])  # fmt: skip
    _table(lake, FILED, "case_party", [
        {"case_uid": f"{FILED}:JP-1", "party_id": "P0", "role": "plaintiff"},
        {"case_uid": f"{FILED}:JP-1", "party_id": "P2", "role": "plaintiff"},
        {"case_uid": f"{FILED}:JP-1", "party_id": "P1", "role": "defendant"},
    ])  # fmt: skip
    banks, _ = _run(lake)
    assert all(b["open_on_record"] == b["cant_tell"] == 0 for b in banks)
    z = _bank(banks, "FDIC 1")
    assert z["with_others"] == 1 and "another creditor" in z["check"]


def test_one_debt_in_two_sources_counts_once(tmp_path: Path) -> None:
    lake = tmp_path / "lake"
    _court(lake, HOLDS, [("2019-CV-0001", "ZORVAN BANK NA", "TESTOWNER ONE", "8123.45", "money")],
           holders=True, events=[("J0", "partial_satisfaction")])  # fmt: skip
    _court(lake, "pa.testco.judgment_liens", [
        ("JL-77", "ZORVAN BANK", "TESTOWNER ONE", "8123.45", "money")], holders=True)  # fmt: skip
    banks, rows = _run(lake)
    z = _bank(banks, "FDIC 1")
    assert z["open_on_record"] + z["cant_tell"] == 1
    assert [r["also_in"] for r in rows] in (["pa.testco.judgment_liens"], [HOLDS])


def test_one_name_two_certificates_are_two_banks() -> None:
    a = "mega bank Testco Bank (FDIC cert 1, $100B assets), FDIC 2026-12-15"
    b = "mega bank Testco Bank (FDIC cert 7, $20B assets), FDIC 2026-12-15"
    big = BigCreditors({"TESTCO BANK EAST": a, "TESTCO BANK WEST": b})
    east, west = bp.bank_of("TESTCO BANK EAST", big), bp.bank_of("TESTCO BANK WEST", big)
    assert east and west and east.key == "FDIC 1" and west.key == "FDIC 7"


def test_held_reads_excel_and_new_york_numbers(tmp_path: Path) -> None:
    path = tmp_path / "held.csv"
    path.write_text("\ufeffstate,county,docket\nNY,St. Testco Co.,12345/2024\n"
                    "PA,Testco,2019-CV-1 / 2019-CV-2\n", encoding="utf-8")  # fmt: skip
    held = bp.Held.read(path)
    assert held.has("NY", "ST TESTCO", "12345-24") and held.has("NY", "st_testco", "12345/2024")
    assert held.has("PA", "TESTCO", "2019-CV-2") and not held.has("PA", "TESTCO", "2019-CV-3")
    assert held.has("NY", "", "12345-24")  # a court with no county: held anywhere in the state


def test_docket_key_keeps_digit_runs_apart() -> None:
    assert bp.docket_key("2019-12-345") != bp.docket_key("2019-1-2345")


@pytest.mark.parametrize(("source", "county"), [
    ("oh.butler_area3.civil_judgments", "BUTLER"), ("ut.courts.weekly_judgments", ""),
    ("ga.magistrate.civil_judgments", ""), ("us.fjc.idb.direct.civil_judgments", ""),
    ("pa.st_testco.civil_judgments", "ST TESTCO"),
])  # fmt: skip
def test_place_shapes(source: str, county: str) -> None:
    assert bp.place(source)[1] == county


def test_federal_case_id_docket() -> None:
    assert bp._docket("us.paed:2:19-cv-01234:2019-03-04") == "19-cv-01234"
    assert bp._docket("pa.testco.civil_judgments:2019-CV-1") == "2019-CV-1"


# -- a county recorder's judgment index (West Virginia's county clerks) -----------------------

INDEX = "wv.testco.recorder_index"


def _index(lake: Path, judgments: list[tuple[str, str, str, str, date]],
           releases: list[tuple[str, list[str], date]] = (),  # type: ignore[assignment]
           described: dict[str, str] | None = None) -> None:  # fmt: skip
    """judgments: (instrument, creditor, debtor, kind, filed), the nth filed at book/page
    10+n/100+n; releases: (instrument, names, on); described: a release's printed description."""
    parties: dict[str, dict[str, str]] = {}

    def pid(name: str, org: bool) -> str:
        row = {"party_id": f"P{len(parties)}", "raw_name": name,
               "party_kind": "org" if org else "person"}  # fmt: skip
        return parties.setdefault(name, row)["party_id"]

    jl, ins, ip = [], [], []
    for n, (uid, creditor, debtor, kind, filed) in enumerate(judgments):
        u = f"{INDEX}:{uid}"
        jl.append({"instrument_uid": u, "filed_on": filed, "judgment_class": kind,
                   "index_reference": f"{10 + n}/{100 + n} instrument {uid}"})  # fmt: skip
        ins.append({"instrument_uid": u, "doc_type": "COURT_ORDER", "recorded_on": filed,
                    "principal_amount": None, "book": str(10 + n), "page": str(100 + n),
                    "legal_desc_raw": None})  # fmt: skip
        ip += [
            {"instrument_uid": u, "party_id": pid(c, True), "role": "creditor"}
            for c in creditor.split("|")
        ]  # several creditors: 'A|B'
        ip.append({"instrument_uid": u, "party_id": pid(debtor, False), "role": "debtor"})
    for uid, names, on in releases:
        u = f"{INDEX}:{uid}"
        ins.append({"instrument_uid": u, "doc_type": "RELEASE", "recorded_on": on,
                    "principal_amount": None,
                    "book": None, "page": None,
                    "legal_desc_raw": (described or {}).get(uid)})  # fmt: skip
        ip += [
            {"instrument_uid": u, "party_id": pid(n, "BANK" in n), "role": "grantor"} for n in names
        ]
    _table(lake, INDEX, "judgment_lien_filing", jl)
    _table(lake, INDEX, "instrument", ins)
    _table(lake, INDEX, "instrument_party", ip)
    _table(lake, INDEX, "party", list(parties.values()))


def test_a_recorded_judgment_is_never_open(tmp_path: Path) -> None:
    lake = tmp_path / "lake"
    _index(lake, [
        ("101", "ZORVAN BANK NA", "TESTOWNER ONE", "unclear", date(2018, 3, 1)),
        ("102", "QUELLIN SAVINGS BANK", "TESTOWNER TWO", "state_money_judgment", date(2019, 3, 1)),
        ("103", "ZORVAN BANK NA", "TESTOWNER THREE", "tax_lien", date(2019, 4, 1)),
        ("104", "ZORVAN BANK NA", "TESTOWNER FOUR", "criminal_case_judgment", date(2019, 5, 1)),
    ])  # fmt: skip
    banks, rows = _run(lake, min_open=2)
    z = _bank(banks, "FDIC 1")
    assert z["open_on_record"] == 0 and z["cant_tell"] == z["cant_tell_recorded"] == 2
    assert z["pool_if_unpaid"] and "no release is linked" in z["check"]
    assert {r["kind"] for r in rows} == {"unclear", "state_money_judgment"}
    assert {r["holder"] for r in rows} == {"creditor as recorded"}
    assert {r["state"] for r in rows} == {"WV"} and {r["county"] for r in rows} == {"TESTCO"}


def test_a_later_release_between_the_same_parties_is_noted_not_read_as_paid(
    tmp_path: Path,
) -> None:
    lake = tmp_path / "lake"
    _index(lake, [
        ("101", "ZORVAN BANK NA", "TESTOWNER ONE", "unclear", date(2018, 3, 1)),
        ("102", "ZORVAN BANK NA", "TESTOWNER TWO", "unclear", date(2018, 3, 2)),
        ("103", "ZORVAN BANK NA", "TESTOWNER THREE", "unclear", date(2018, 3, 3)),
    ], releases=[
        ("201", ["ZORVAN BANK NA", "TESTOWNER ONE"], date(2020, 1, 1)),
        ("202", ["ZORVAN BANK NA", "TESTOWNER TWO"], date(2017, 1, 1)),  # before: not this one
        ("203", ["TELLMAR STATE BANK", "TESTOWNER THREE"], date(2020, 1, 1)),  # another bank
    ])  # fmt: skip
    banks, rows = _run(lake)
    z = _bank(banks, "FDIC 1")
    assert z["cant_tell"] == 3 and z["cant_tell_release_seen"] == 1
    assert [r["release_same_parties"] for r in rows] == [True, False, False]


def test_held_matches_a_recorded_judgment_by_book_and_page(tmp_path: Path) -> None:
    lake = tmp_path / "lake"
    _index(lake, [
        ("101", "ZORVAN BANK NA", "TESTOWNER ONE", "unclear", date(2018, 3, 1)),
        ("102", "ZORVAN BANK NA", "TESTOWNER TWO", "unclear", date(2018, 3, 2)),
    ])  # fmt: skip
    path = tmp_path / "held.csv"
    path.write_text("state,county,docket\nWV,Testco,10/100\n", encoding="utf-8")
    banks, rows = _run(lake, held=bp.Held.read(path))
    z = _bank(banks, "FDIC 1")
    assert z["held_already"] == 1 and z["cant_tell"] == 1 and rows[0]["docket"] == "11/101"


def test_a_release_by_another_creditor_does_not_flag_this_bank(tmp_path: Path) -> None:
    lake = tmp_path / "lake"
    _index(lake, [("101", "ZORVAN BANK NA|TELLMAR STATE BANK", "TESTOWNER ONE", "unclear",
                   date(2018, 3, 1))],
           releases=[("201", ["TELLMAR STATE BANK", "TESTOWNER ONE"],
                      date(2020, 1, 1))])  # fmt: skip
    _, rows = _run(lake)
    z = next(r for r in rows if r["holder_printed"].startswith("ZORVAN"))
    assert z["status"] == "with_others" and not z["release_same_parties"]


def test_a_debtor_listed_as_creditor_too_is_not_another_creditor(tmp_path: Path) -> None:
    lake = tmp_path / "lake"
    _index(lake, [("101", "ZORVAN BANK NA|TESTOWNER ONE", "TESTOWNER ONE", "unclear",
                   date(2018, 3, 1))])  # fmt: skip
    _, rows = _run(lake)
    assert [(r["status"], r["holder_printed"][:6]) for r in rows] == [("cant_tell", "ZORVAN")]


def test_a_book_page_is_not_a_new_york_year() -> None:
    assert bp._forms("12/2019", "WV") == {"12-2019"}
    assert bp._forms("12/2019", "NY") == {"12-2019", "12-19"}
    held = bp.Held({("WV", "TESTCO", k) for k in bp._forms("12/19", "WV")})
    assert held.has("WV", "TESTCO", "12/19") and not held.has("WV", "TESTCO", "12/2019")


def test_a_book_page_printed_with_spaces_is_one_key(tmp_path: Path) -> None:
    path = tmp_path / "held.csv"
    path.write_text("state,county,docket\nWV,Testco,10 / 100\n", encoding="utf-8")
    held = bp.Held.read(path)
    assert held.has("WV", "TESTCO", "10/100") and not held.has("WV", "TESTCO", "100")


def test_fetch_reads_the_recorder_tables() -> None:
    assert {"judgment_lien_filing", "instrument", "instrument_party", "party"} <= set(bp.NEED)


def test_two_names_of_one_bank_on_a_judgment_are_not_another_creditor(tmp_path: Path) -> None:
    lake = tmp_path / "lake"
    _court(lake, FILED, [("JP-1", "ZORVAN BANK", "TESTOWNER ONE", "6000.00", "default")],
           holders=False, events=[("J0", "partial_satisfaction")])  # fmt: skip
    _table(lake, FILED, "party", [
        {"party_id": "P0", "raw_name": "ZORVAN BANK", "party_kind": "org"},
        {"party_id": "P1", "raw_name": "TESTOWNER ONE", "party_kind": "person"},
        {"party_id": "P2", "raw_name": "QUELLIN SAVINGS BANK", "party_kind": "org"},
    ])  # fmt: skip
    _table(lake, FILED, "case_party", [
        {"case_uid": f"{FILED}:JP-1", "party_id": "P0", "role": "plaintiff"},
        {"case_uid": f"{FILED}:JP-1", "party_id": "P2", "role": "plaintiff"},
        {"case_uid": f"{FILED}:JP-1", "party_id": "P1", "role": "defendant"},
    ])  # fmt: skip
    banks, _ = _run(lake)
    z = _bank(banks, "FDIC 1")
    assert z["with_others"] == 0 and z["open_on_record"] == 1


def test_a_name_printed_with_the_at_its_end_is_the_same_bank() -> None:
    a, b = bp.bank_of("ZORVAN BANK, THE", BIG), bp.bank_of("ZORVAN BANK THE", BIG)
    assert a and b and a.key == b.key == "FDIC 1"


def _linked(lake: Path, monkeypatch: pytest.MonkeyPatch, described: dict[str, str]) -> None:
    monkeypatch.setattr(bp, "LINKED_MIN", 3)
    d = date(2019, 1, 1)
    _index(lake, [
        ("101", "ZORVAN BANK NA", "TESTOWNER ONE", "judgment_lien", d),  # 10/100
        ("102", "ZORVAN BANK NA", "TESTOWNER TWO", "judgment_lien", d),  # 11/101
        ("103", "ZORVAN BANK NA", "TESTOWNER THREE", "judgment_lien", d),  # 12/102
        ("104", "ZORVAN BANK NA", "TESTOWNER FOUR", "judgment_lien", d),  # 13/103
        ("105", "ZORVAN BANK NA", "TESTOWNER FIVE", "judgment_lien", d),  # 14/104
    ], [
        ("R1", ["TESTOWNER ONE"], date(2020, 5, 1)),
        ("R2", ["TESTOWNER NINE", "TELLMAR STATE BANK"], date(2020, 5, 1)),
        ("R3", ["TESTOWNER THREE"], date(2020, 5, 1)),
        ("R4", ["TESTOWNER FOUR"], date(2018, 5, 1)),
        ("R5", ["TESTOWNER SIX"], date(2020, 5, 1)),
    ], described)  # fmt: skip


def test_a_release_that_names_the_judgment_ends_it_where_the_county_links_them(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    lake = tmp_path / "lake"
    _linked(lake, monkeypatch, {
        "R1": "G/L 10/100",  # the debtor's release of the judgment: ended
        "R2": "G/L 11/101",  # points at it, names none of its parties: unclear
        "R3": "G/L 12/102 - PARTIAL - LOT 4",  # frees one property, not the debt: open
        "R4": "G/L 0013/0103",  # recorded before the judgment: open
        "R5": "G/L 99/999",  # another lien
    })  # fmt: skip
    banks, rows = _run(lake, min_open=2)
    got = {r["docket"]: (r["status"], r["release_linked"]) for r in rows}
    assert got == {
        "10/100": ("ended", "2020-05-01"),
        "11/101": ("unclear", "unclear"),
        "12/102": ("open_on_record", ""),
        "13/103": ("open_on_record", ""),
        "14/104": ("open_on_record", ""),
    }
    z = _bank(banks, "FDIC 1")
    assert z["open_on_record"] == 3 and z["cant_tell"] == 0 and z["pool"]
    assert "no release points at them" in z["check"]


def test_a_county_whose_releases_mostly_name_no_lien_is_never_read_as_open(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    lake = tmp_path / "lake"
    _linked(lake, monkeypatch, {"R1": "G/L 10/100", "R2": "LOT 4 BLOCK 2"})  # 1 of 5 cite
    banks, rows = _run(lake, min_open=2)
    assert {r["status"] for r in rows} == {"cant_tell"}
    assert {r["release_linked"] for r in rows} == {""}
    assert _bank(banks, "FDIC 1")["open_on_record"] == 0


def test_a_release_naming_the_creditor_alone_ends_the_judgment(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    lake = tmp_path / "lake"
    monkeypatch.setattr(bp, "LINKED_MIN", 1)
    _index(lake, [("101", "ZORVAN BANK NA", "TESTOWNER ONE", "judgment_lien", date(2019, 1, 1))],
           [("R1", ["ZORVAN BANK, N.A."], date(2020, 1, 1))], {"R1": "10/100"})  # fmt: skip
    _, rows = _run(lake, min_open=1)
    assert [r["status"] for r in rows] == ["ended"]
