"""Numbers on leads that a cut list or a court id once got wrong: an owner of 25 lots counts 25
(the stored lists of refs stop at 20 records, the counts never do), and a federal case whose
source names no district is never given a state called DI (the first letters of "district")."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from equity import search
from tests.e2e.test_scenarios import _index
from tests.e2e.world import write_sources

ROLL, LIENS, EPA = "oh.testcounty.parcels", "oh.testcounty.liens", "us.epa.echo.judicial_cases"
NAME = "TESTOWNER ALPHA SMITH"
HOME = {"address_id": "home", "line1": "1 ELM TEST ST", "city": "TESTVILLE", "state": "OH",
        "zip5": "43001"}  # fmt: skip
FAR = {"address_id": "far", "line1": "9 OAK TEST ST", "city": "OTHERTEST", "state": "OH",
       "zip5": "44999"}  # fmt: skip


def world(owners: list[tuple[str, str]], debts: list[tuple[str, str]]) -> dict[str, Any]:
    """One lot of $20,000 per owner record and one $1,000 judgment per debtor record, each
    record a (name, address id)."""
    return {
        ROLL: {
            "party": [{"party_id": f"o{n:02}", "raw_name": name, "address_id": a}
                      for n, (name, a) in enumerate(owners)],
            "owner_snapshot": [{"party_id": f"o{n:02}", "parcel_uid": f"39001-{n:04}"}
                               for n in range(len(owners))],
            "parcel": [{"parcel_uid": f"39001-{n:04}", "jurisdiction": "39001"}
                       for n in range(len(owners))],
            "parcel_assessment": [{"parcel_uid": f"39001-{n:04}", "tax_year": 2025,
                                   "appraised_total": 20000} for n in range(len(owners))],
            "address": [HOME, FAR],
        },
        LIENS: {
            "party": [{"party_id": f"d{n:02}", "raw_name": name, "address_id": a}
                      for n, (name, a) in enumerate(debts)],
            "instrument": [{"instrument_uid": f"i{n:02}", "doc_type": "JUDGMENT_LIEN",
                            "recorded_on": "2025-01-15", "principal_amount": 1000}
                           for n in range(len(debts))],
            "instrument_party": [{"instrument_uid": f"i{n:02}", "party_id": f"d{n:02}",
                                  "role": "debtor"} for n in range(len(debts))],
            "address": [HOME, FAR],
        },
    }  # fmt: skip


def lead(tmp_path: Path, sources: dict[str, Any]) -> tuple[Any, dict[str, Any]]:
    write_sources(tmp_path / "lake", sources)
    con = _index(tmp_path / "lake", tmp_path / "i.duckdb")
    cur = con.execute("SELECT * FROM leads")
    rows = cur.fetchall()
    assert len(rows) == 1
    return con, dict(zip([d[0] for d in cur.description], rows[0], strict=True))


def test_an_owner_of_25_lots_counts_25(tmp_path: Path) -> None:
    con, got = lead(tmp_path, world([(NAME, "home")] * 25, [(NAME, "home")] * 25))
    assert got["grade"] == "A"
    assert (got["parcels"], got["parcel_value"]) == (25, 500_000)
    assert (got["owned_parcels"], got["same_name_parcel_value"]) == (25, 500_000)
    assert (got["debts"], got["open_debts"], got["open_debt_amount"]) == (25, 25, 25_000)
    # the lists are a sample of the records, the counts are not
    assert len(got["owner_refs"]) == len(got["graded_owner_refs"]) == len(got["debtor_refs"]) == 20
    assert len(search.judgments(con, "OH", limit=100)) == 25


def test_the_record_that_proves_a_lead_may_be_the_25th(tmp_path: Path) -> None:
    owners = [(NAME, "far")] * 24 + [(NAME, "home")]
    _con, got = lead(tmp_path, world(owners, [(NAME, "home")]))
    assert (got["grade"], got["grade_rule"]) == ("A", "name_address")
    assert (got["parcels"], got["parcel_value"], got["same_name_parcels"]) == (1, 20_000, 25)
    assert got["graded_owner_refs"] == [f"{ROLL}:o24"]


def test_a_juniors_debt_and_a_seniors_25_lots_are_rejected(tmp_path: Path) -> None:
    sources = world([(f"{NAME} SR", "far")] * 25, [(f"{NAME} JR", "home")])
    _con, got = lead(tmp_path, sources)
    assert (got["grade"], got["grade_rule"]) == ("reject", "suffix_conflict")


def test_a_name_only_lead_counts_every_same_name_owner(tmp_path: Path) -> None:
    _con, got = lead(tmp_path, world([(NAME, "far")] * 25, [(NAME, "home")]))
    assert (got["grade"], got["parcels"], got["parcel_value"]) == ("C", 25, 500_000)


def epa(debtors: list[tuple[str, str, str | None]], court: str = "us.district") -> dict[str, Any]:
    """Federal penalty cases: (case, debtor name, address id)."""
    cases = sorted({c for c, _n, _a in debtors})
    return {
        "party": [{"party_id": f"p{n}", "raw_name": name, "address_id": a}
                  for n, (_c, name, a) in enumerate(debtors)],
        "court_case": [{"case_uid": c, "court_id": court} for c in cases],
        "case_party": [{"case_uid": c, "party_id": f"p{n}", "role": "debtor"}
                       for n, (c, _n, _a) in enumerate(debtors)],
        "judgment": [{"judgment_uid": f"j{c}", "case_uid": c, "entered_on": "2024-03-01",
                      "judgment_type": "consent", "principal": 5000} for c in cases],
        "address": [HOME, {"address_id": "tx", "line1": "3 PINE TEST ST", "city": "TESTVILLE",
                           "state": "TX", "zip5": "75001"},
                    {"address_id": "xx", "line1": "4 PINE TEST ST", "state": "XX"}],
    }  # fmt: skip


def states(tmp_path: Path, source: dict[str, Any]) -> tuple[Any, dict[str, set[str]]]:
    write_sources(tmp_path / "lake", {**world([(NAME, "home")], [(NAME, "home")]), EPA: source})
    con = _index(tmp_path / "lake", tmp_path / "i.duckdb")
    out: dict[str, set[str]] = {}
    for case, state in con.execute(
        "SELECT split_part(judgment_ref, ':', 2), state FROM court_judgments"
    ).fetchall():
        out.setdefault(case, set()).add(state)
    return con, out


def test_a_federal_case_of_no_named_district_takes_its_debtors_state(tmp_path: Path) -> None:
    con, got = states(tmp_path, epa([
        ("one", NAME, "home"), ("two", "TESTOWNER BETA LLC", None),
        ("three", "TESTOWNER GAMMA LLC", "home"), ("three", "TESTOWNER DELTA LLC", "tx"),
        ("four", "TESTOWNER OMEGA LLC", "xx"),
        ("five", "TESTOWNER KAPPA LLC", "tx"), ("five", "TESTOWNER SIGMA LLC", None),
    ]))  # fmt: skip
    # none, two states or a code that is no state: not known, so the federal 'US', never a guess
    assert got == {"one": {"OH"}, "two": {"US"}, "three": {"US"}, "four": {"US"}, "five": {"TX"}}
    # and in its real state the debtor's own property is found
    row = con.execute("SELECT grade, grade_rule, parcel_uid FROM court_judgments "
                      "WHERE judgment_ref LIKE '%:one'").fetchall()  # fmt: skip
    assert row == [("A", "same_name_same_address", "39001-0000")]


def test_a_federal_court_id_gives_its_districts_state(tmp_path: Path) -> None:
    for court, state in (("us.ohnd", "OH"), ("us.nmid", "MP"), ("us.gud", "GU")):
        here = tmp_path / court
        _con, got = states(here, epa([("one", "TESTOWNER BETA LLC", "tx")], court))
        assert got == {"one": {state}}  # the court's district, not the debtor's address
