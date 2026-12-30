"""Which debtor parties are one person (equity.matching.identity). Every name is invented."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import duckdb
import pytest

from equity.matching.resolve import run
from tests.test_resolve import _addr, _write

# party, name, (street, zip) or None, instrument, parcel or None, amount
# (the street, then a ZIP or "TOWN, ST")
Debt = tuple[str, str, tuple[str | None, str | None] | None, str, str | None, float]


def _place(aid: str, line1: str | None, where: str | None) -> dict[str, Any]:
    """An address row: `where` is a ZIP, or a town and state ("SPRINGFIELD, IL")."""
    city, _, state = (where or "").partition(", ")
    zip5, city = (None, city) if state else (where, "")
    return {"address_id": aid, "line1": line1, "city": city or None, "state": state or None,
            "zip5": zip5}  # fmt: skip


def _people(
    tmp_path: Path, debts: list[Debt], cases: dict[str, str] | None = None
) -> tuple[dict[str, str], list[dict[str, Any]], duckdb.DuckDBPyConnection]:
    """Run the match on liens (or, for the instruments in `cases`, judgments in those cases).
    Returns party -> person, the same_name rows and a connection with the run's `people`."""
    lk, out = tmp_path / "lake", tmp_path / "out"
    d, o, c = lk / "zz.debts", lk / "zz.parcels", lk / "zz.court"
    cases = cases or {}
    for folder, mine in ((d, [x for x in debts if x[3] not in cases]),
                         (c, [x for x in debts if x[3] in cases])):  # fmt: skip
        _write(folder / "address" / "0.parquet", [
            _place("none", None, None),
            *[_place(f"a{p}", *a) for p, _, a, *_ in mine if a]])  # fmt: skip
        _write(folder / "party" / "0.parquet", [
            {"party_id": p, "raw_name": n, "party_kind": "org" if n.endswith("LLC") else "person",
             "org_name_norm": n if n.endswith("LLC") else None,
             "address_id": f"a{p}" if a else None}
            for p, n, a, *_ in [*mine, ("zz", "TESTOWNER NOBODY", None)]])  # fmt: skip
    liens = [x for x in debts if x[3] not in cases]
    _write(d / "instrument_party" / "0.parquet", [
        {"instrument_uid": i, "party_id": p, "role": "debtor"} for p, _, _, i, *_ in liens
    ] or [{"instrument_uid": "zz", "party_id": "zz", "role": "other"}])  # fmt: skip
    _write(d / "instrument" / "0.parquet", list({i: {
        "instrument_uid": i, "source_id": "zz.debts", "doc_type": "JUDGMENT_LIEN",
        "recorded_on": "2026-01-01", "principal_amount": v,
        "jurisdiction": "99001"} for _, _, _, i, _, v in liens}.values()
    ) or [{"instrument_uid": "zz", "source_id": "zz.debts", "doc_type": "JUDGMENT_LIEN",
           "recorded_on": "2026-01-01", "principal_amount": 1.0,
           "jurisdiction": "99001"}])  # fmt: skip
    _write(d / "instrument_parcel" / "0.parquet", [
        {"instrument_uid": i, "parcel_uid": q} for *_, i, q, _ in liens if q
    ] or [{"instrument_uid": "zz", "parcel_uid": "99001-0"}])  # fmt: skip
    if cases:
        _write(c / "case_party" / "0.parquet", [
            {"case_uid": cases[i], "party_id": p, "role": "debtor"}
            for p, _, _, i, *_ in debts if i in cases])  # fmt: skip
        _write(c / "judgment" / "0.parquet", list({i: {
            "judgment_uid": i, "case_uid": cases[i], "source_id": "zz.court",
            "entered_on": "2026-01-01", "principal": v, "jurisdiction": "99001",
            "judgment_type": "money"} for *_, i, _, v in debts if i in cases
        }.values()))  # fmt: skip
        # Two sources' records of one case: different ids, one court and number.
        _write(c / "court_case" / "0.parquet", [
            {"case_uid": u, "source_id": "zz.court", "court_id": "zz.superior",
             "case_number_norm": u.split("/")[0]} for u in set(cases.values())])  # fmt: skip
    _write(o / "address" / "0.parquet", [_addr("s1", "900 LOT RD", "10009")])
    _write(o / "parcel" / "0.parquet", [{"parcel_uid": "99001-9", "situs_address_id": "s1"}])
    _write(o / "party" / "0.parquet", [
        {"party_id": "o9", "raw_name": "TESTOWNER ZED", "party_kind": "person",
         "org_name_norm": None, "address_id": "s1"}])  # fmt: skip
    _write(o / "owner_snapshot" / "0.parquet", [{"parcel_uid": "99001-9", "party_id": "o9"}])
    run(lk, out, ["zz.debts"], ["zz.parcels"], court_sources=["zz.court"] if cases else None)
    con = duckdb.connect()
    con.execute(f"CREATE VIEW people AS SELECT * FROM '{out.as_posix()}/people.parquet'")
    person = dict(con.execute(
        f"SELECT party_id, person_id FROM '{out.as_posix()}/person_of.parquet'"
    ).fetchall())  # fmt: skip
    cur = con.execute(f"SELECT * FROM '{out.as_posix()}/same_name.parquet' ORDER BY person_id")
    cols = [x[0] for x in cur.description or []]
    return person, [dict(zip(cols, r, strict=True)) for r in cur.fetchall()], con


def test_strangers_who_share_a_name_and_give_no_address_stay_apart(tmp_path: Path) -> None:
    """Regression: three people of one name whose records print no address were one person who
    owed $160,500."""
    person, same, con = _people(tmp_path, [
        ("d1", "TESTOWNER ANN", None, "i1", None, 150000.0),
        ("d2", "TESTOWNER ANN", None, "i2", None, 10000.0),
        ("d3", "ANN TESTOWNER", None, "i3", None, 500.0)])  # fmt: skip
    assert person == {"d1": "d1", "d2": "d2", "d3": "d3"}
    assert con.execute("SELECT person_id, open_amount FROM people ORDER BY 1").fetchall() == [
        ("d1", 150000.0), ("d2", 10000.0), ("d3", 500.0)]  # fmt: skip
    assert [(r["person_id"], r["people_with_name"], r["status"]) for r in same] == [
        (d, 3, "same name, not confirmed") for d in ("d1", "d2", "d3")
    ]


def test_a_zip_alone_does_not_make_two_people_one(tmp_path: Path) -> None:
    person, same, _ = _people(tmp_path, [
        ("d1", "TESTOWNER ANN", (None, "10001"), "i1", None, 1.0),
        ("d2", "TESTOWNER ANN", (None, "10001"), "i2", None, 2.0)])  # fmt: skip
    assert person == {"d1": "d1", "d2": "d2"}
    assert {r["has_address"] for r in same} == {False}


def test_companies_with_one_name_and_no_address_stay_apart(tmp_path: Path) -> None:
    person, same, _ = _people(tmp_path, [
        ("d1", "TESTOWNER HOMES LLC", None, "i1", None, 1.0),
        ("d2", "TESTOWNER HOMES LLC", None, "i2", None, 2.0),
        ("d3", "TESTOWNER HOMES LLC", ("1 ELM ST", "10001"), "i3", None, 3.0),
        ("d4", "TESTOWNER HOMES LLC", ("1 ELM ST", "10001"), "i4", None, 4.0)])  # fmt: skip
    assert person == {"d1": "d1", "d2": "d2", "d3": "d3", "d4": "d3"}
    assert {r["person_id"]: r["reason"] for r in same} == {
        "d1": "this record gives no street address", "d2": "this record gives no street address",
        "d3": "another record of the name gives no street address"}  # fmt: skip


@pytest.mark.parametrize(
    ("debts", "cases"),
    [
        pytest.param([("d1", "TESTOWNER ANN", None, "i1", None, 5.0),
                      ("d2", "ANN TESTOWNER", None, "i1", None, 5.0)], {}, id="same record"),
        pytest.param([("d1", "TESTOWNER ANN", None, "i1", "99001-7", 5.0),
                      ("d2", "TESTOWNER ANN", None, "i2", "99001-7", 6.0)], {}, id="same parcel"),
        pytest.param([("d1", "TESTOWNER ANN", None, "j1", None, 5.0),
                      ("d2", "TESTOWNER ANN", None, "j2", None, 6.0)],
                     {"j1": "26-1/a", "j2": "26-1/a"}, id="same case"),
        pytest.param([("d1", "TESTOWNER ANN", None, "j1", None, 5.0),
                      ("d2", "TESTOWNER ANN", ("1 ELM ST", "10001"), "j2", None, 6.0)],
                     {"j1": "26-1/a", "j2": "26-1/b"}, id="same case number at one court"),
    ],
)  # fmt: skip
def test_the_records_can_show_two_parties_are_one(
    tmp_path: Path, debts: list[Debt], cases: dict[str, str]
) -> None:
    person, same, _ = _people(tmp_path, debts, cases)
    assert person == {"d1": "d1", "d2": "d1"}
    assert same == []


def test_another_name_on_the_same_case_or_parcel_is_someone_else(tmp_path: Path) -> None:
    person, _, _ = _people(tmp_path, [
        ("d1", "TESTOWNER ANN", None, "i1", "99001-7", 5.0),
        ("d2", "TESTOWNER BOB", None, "i1", "99001-7", 5.0),
        ("d3", "TESTOWNER ANN", None, "i3", "99001-8", 5.0)])  # fmt: skip
    assert person == {"d1": "d1", "d2": "d2", "d3": "d3"}


def test_a_father_and_son_at_one_address_are_two_people(tmp_path: Path) -> None:
    """Regression: JR and SR at one address were one person. A record there with no suffix
    could be either, so it joins neither."""
    home = ("1 ELM ST", "10001")
    person, same, _ = _people(tmp_path, [
        ("d1", "TESTOWNER ANN SR", home, "i1", None, 1.0),
        ("d2", "TESTOWNER ANN JR", home, "i2", None, 2.0),
        ("d3", "TESTOWNER ANN", home, "i3", None, 3.0),
        ("d4", "ANN TESTOWNER JR", home, "i4", None, 4.0)])  # fmt: skip
    assert person == {"d1": "d1", "d2": "d2", "d3": "d3", "d4": "d2"}
    assert {(r["person_id"], r["suffix"]) for r in same} == {
        ("d1", "SR"), ("d2", "JR"), ("d3", None)}  # fmt: skip


def test_one_suffix_and_none_at_one_address_are_still_one_person(tmp_path: Path) -> None:
    person, same, _ = _people(tmp_path, [
        ("d1", "TESTOWNER ANN JR", ("1 ELM ST", "10001"), "i1", None, 1.0),
        ("d2", "TESTOWNER ANN", ("1 ELM ST", "10001"), "i2", None, 2.0)])  # fmt: skip
    assert person == {"d1": "d1", "d2": "d1"}
    assert same == []


def test_a_record_with_no_suffix_does_not_join_a_father_to_a_son_elsewhere(
    tmp_path: Path,
) -> None:
    """SR at one address, JR at another, and records without a suffix at each that share a
    parcel: the chain would join father and son."""
    person, _, _ = _people(tmp_path, [
        ("d1", "TESTOWNER ANN SR", ("1 ELM ST", "10001"), "i1", None, 1.0),
        ("d2", "TESTOWNER ANN", ("1 ELM ST", "10001"), "i2", "99001-7", 2.0),
        ("d3", "TESTOWNER ANN", ("2 OAK ST", "10002"), "i3", "99001-7", 3.0),
        ("d4", "TESTOWNER ANN JR", ("2 OAK ST", "10002"), "i4", None, 4.0)])  # fmt: skip
    assert person["d1"] != person["d4"]


def test_a_common_name_at_two_addresses_is_two_people_and_not_listed(tmp_path: Path) -> None:
    person, same, _ = _people(tmp_path, [
        ("d1", "TESTOWNER ANN", ("1 ELM ST", "10001"), "i1", None, 1.0),
        ("d2", "TESTOWNER ANN", ("2 OAK ST", "10002"), "i2", None, 2.0)])  # fmt: skip
    assert person == {"d1": "d1", "d2": "d2"}
    assert same == []


def test_a_street_and_town_are_one_place_only_within_a_state(tmp_path: Path) -> None:
    """A record that gives no ZIP is placed by street, town and state; the street and town
    alone are an address in more than one state."""
    person, same, _ = _people(tmp_path, [
        ("d1", "TESTOWNER ANN", ("100 MAIN ST", "SPRINGFIELD, IL"), "i1", None, 1.0),
        ("d2", "TESTOWNER ANN", ("100 MAIN ST", "SPRINGFIELD, MA"), "i2", None, 2.0),
        ("d3", "ANN TESTOWNER", ("100 MAIN ST", "SPRINGFIELD, IL"), "i3", None, 3.0)])  # fmt: skip
    assert person == {"d1": "d1", "d2": "d2", "d3": "d1"}
    assert same == []


def test_a_middle_initial_v_is_no_suffix(tmp_path: Path) -> None:
    """V may be a middle initial: ANN V JR and ANN V at one address are one suffix and none."""
    person, same, _ = _people(tmp_path, [
        ("d1", "TESTOWNER ANN V JR", ("1 ELM ST", "10001"), "i1", None, 1.0),
        ("d2", "TESTOWNER ANN V", ("1 ELM ST", "10001"), "i2", None, 2.0)])  # fmt: skip
    assert person == {"d1": "d1", "d2": "d1"}
    assert same == []


def test_the_merge_fails_rather_than_stopping_short(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A chain of liens that share a parcel with the next needs more than one pass; with the
    bound at one the run raises instead of writing half-merged people."""
    from equity.matching import identity

    monkeypatch.setattr(identity, "MAX_PASSES", 1)
    chain: list[Debt] = [
        (f"d{k}", "TESTOWNER ANN", None, f"i{k}", f"99001-{k}", 1.0) for k in range(1, 7)
    ] + [(f"e{k}", "TESTOWNER ANN", None, f"i{k}", f"99001-{k + 1}", 1.0) for k in range(1, 6)]
    with pytest.raises(RuntimeError, match="did not settle"):
        _people(tmp_path, chain)
