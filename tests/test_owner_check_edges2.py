"""More edge cases of matches.debtor_on_roll: the one-edit word rule (roll_shared) and the
person-vs-company rule for names with no comparable word. Each test is one case the owner
check gets wrong; names are invented."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import duckdb

from equity.matching.orgs import classify
from equity.matching.resolve import run


def _write(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    j = path.with_suffix(".json")
    j.write_text("\n".join(json.dumps(r) for r in rows))
    con = duckdb.connect()
    con.execute("CREATE TABLE t AS SELECT * FROM read_json_auto(?)", [str(j)])
    con.execute(f"COPY t TO '{path.as_posix()}' (FORMAT PARQUET)")


def _party(k: str, name: str) -> dict[str, Any]:
    c = classify(name)  # as the adapters store it: 'org' or 'unknown'
    return {"party_id": k, "raw_name": name, "party_kind": c.party_kind,
            "org_name_norm": c.org_name_norm, "address_id": None}  # fmt: skip


def _on_roll(tmp_path: Path, debtor: str, owners: list[str]) -> tuple[str, bool | None]:
    """One tax lien naming parcel p1 and `debtor`; `owners` are p1's owner rows now.
    Returns the lien_names_parcel match's (decision, debtor_on_roll)."""
    lk = tmp_path / "lake"
    d, o = lk / "zz.liens", lk / "zz.parcels"
    _write(d / "instrument" / "0.parquet", [
        {"instrument_uid": "t1", "source_id": "zz.liens", "doc_type": "TAX_LIEN_STATE",
         "recorded_on": "2022-01-01", "principal_amount": 100.0}])  # fmt: skip
    _write(d / "instrument_parcel" / "0.parquet", [{"instrument_uid": "t1", "parcel_uid": "p1"}])
    _write(d / "party" / "0.parquet", [_party("d1", debtor)])
    _write(d / "instrument_party" / "0.parquet",
           [{"instrument_uid": "t1", "party_id": "d1", "role": "debtor"}])  # fmt: skip
    _write(o / "party" / "0.parquet", [_party(f"o{n}", w) for n, w in enumerate(owners)])
    _write(o / "owner_snapshot" / "0.parquet",
           [{"parcel_uid": "p1", "party_id": f"o{n}"} for n in range(len(owners))])  # fmt: skip
    _write(o / "parcel" / "0.parquet", [{"parcel_uid": "p1", "situs_address_id": None}])
    out = tmp_path / "out"
    run(lk, out, ["zz.liens"], ["zz.parcels"], parcel_on_lien=True)
    rows = duckdb.connect().execute(
        f"SELECT decision, debtor_on_roll FROM '{out.as_posix()}/matches.parquet' "
        "WHERE rule_id = 'lien_names_parcel'").fetchall()  # fmt: skip
    assert len(rows) == 1, rows
    return rows[0]


def test_a_sibling_whose_first_name_is_one_letter_off_is_not_on_the_roll(
    tmp_path: Path,
) -> None:
    """FRANCIS and FRANCES (or MARIO / MARIA, CARLO / CARLA, LOUIS / LOUISE) are two people.
    With the surname shared exactly, the one-edit rule makes two shared words: the brother's
    debt reads as on the roll of the lot his sister owns now."""
    got = _on_roll(tmp_path, "TESTOWNER FRANCIS", ["TESTOWNER FRANCES"])
    assert got == ("review", False)


def test_a_first_name_that_is_the_surname_less_s_is_not_a_second_shared_word(
    tmp_path: Path,
) -> None:
    """A debtor named like WILLIAM WILLIAMS: both of the debtor's words are one edit from the
    owner's one surname, so roll_shared counts two shared words from one owner word, and the
    owner ZULU TESTWILLS (another first name) is on the roll."""
    got = _on_roll(tmp_path, "TESTWILL TESTWILLS", ["ZULU TESTWILLS"])
    assert got == ("review", False)


def test_an_initial_does_not_match_the_first_letter_of_the_fuzzy_surname_itself(
    tmp_path: Path,
) -> None:
    """roll_firsts drops only the owner words equal to the debtor's: a surname one letter off
    stays in, so its own first letter is read as the owner's first name. 'TESTOWNER T' vs
    'TESTOWNER ZULU' is not on the roll (Z is not T); 'TESTOWNERS T' is."""
    assert _on_roll(tmp_path, "TESTOWNER T", ["TESTOWNER ZULU"]) == ("review", False)
    assert _on_roll(tmp_path / "b", "TESTOWNERS T", ["TESTOWNER ZULU"]) == ("review", False)


def test_address_named_companies_next_door_are_not_on_each_others_roll(
    tmp_path: Path,
) -> None:
    """One edit is meant for words of five letters, but digits count: an investor's
    '10452 TESTOAK LLC' and another's '10454 TESTOAK LLC' (two house numbers) share two words."""
    got = _on_roll(tmp_path, "10452 TESTOAK LLC", ["10454 TESTOAK LLC"])
    assert got == ("review", False)


def test_a_debtor_of_unknown_kind_is_not_read_as_a_person_against_a_company(
    tmp_path: Path,
) -> None:
    """Loaders store a name with no company marker as party_kind 'unknown', not 'person'. The
    debt list prints 'T & K', the roll 'T & K LLC': the same initials, no word to compare
    either side. Before it was NULL (can't tell); now 'unknown' is taken for a person and the
    company's own debt on its own lot is false and drops to review."""
    got = _on_roll(tmp_path, "T & K", ["T & K LLC"])
    assert got[1] is not False, got
    assert got[0] == "auto", got


def test_a_wordless_company_co_owner_does_not_decide_an_undecided_owner_row(
    tmp_path: Path,
) -> None:
    """A bare surname the owner shares is NULL (can't tell). A second owner row, a company
    with no comparable word, is now false, and bool_or over (NULL, false) is false: the
    company row alone turns 'can't tell' into 'not on the roll'."""
    assert _on_roll(tmp_path, "TESTOWNER", ["TESTOWNER ALPHA"]) == ("auto", None)
    got = _on_roll(tmp_path / "b", "TESTOWNER", ["TESTOWNER ALPHA", "T & K LLC"])
    assert got == ("auto", None)
