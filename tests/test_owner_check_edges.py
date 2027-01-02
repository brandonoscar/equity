"""Edge cases of matches.debtor_on_roll (a lien that names its parcel: is its debtor an owner
on the roll now?). Each test is one case the owner check gets wrong; names are invented."""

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
    c = classify(name)  # as the adapters store it
    return {"party_id": k, "raw_name": name,
            "party_kind": "org" if c.party_kind == "org" else "person",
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


def test_a_senior_debtor_is_not_on_the_roll_of_a_junior_owner(tmp_path: Path) -> None:
    """JR and SR are stop words of name_key, so the father's debt on a lot his son owns now
    reads as on the roll. Conflicting suffixes are a reject in the matcher's own rules."""
    assert _on_roll(tmp_path, "TESTOWNER ALPHA SR", ["TESTOWNER ALPHA JR"]) == ("review", False)


def test_a_first_initial_does_not_make_a_shared_surname_enough(tmp_path: Path) -> None:
    """'TESTOWNER ECHO' vs owner 'TESTOWNER GOLF' is not on the roll (surname only), but
    'TESTOWNER E' drops its one-letter word, becomes a one-word name and passes on the
    surname alone."""
    assert _on_roll(tmp_path, "TESTOWNER E", ["TESTOWNER GOLF"]) == ("review", False)


def test_the_and_trust_alone_do_not_put_another_trust_on_the_roll(tmp_path: Path) -> None:
    """org_name_norm keeps THE, OF and the org words (TRUST, ESTATE, HOLDINGS ...), which
    name_key would drop or which any two companies share: two such words pass."""
    assert _on_roll(tmp_path, "THE TESTALPHA TRUST", ["THE TESTBETA TRUST"]) == ("review", False)


def test_estate_of_another_decedent_of_the_same_surname_is_not_on_the_roll(
    tmp_path: Path,
) -> None:
    got = _on_roll(tmp_path, "ESTATE OF TESTOWNER ALPHA", ["ESTATE OF TESTOWNER ZULU"])
    assert got == ("review", False)


def test_two_companies_sharing_generic_words_are_not_on_each_others_roll(
    tmp_path: Path,
) -> None:
    got = _on_roll(tmp_path, "TESTALPHA PROPERTIES GROUP LLC", ["TESTBETA PROPERTIES GROUP LLC"])
    assert got == ("review", False)


def test_an_ampersand_company_is_on_the_roll_however_the_ampersand_is_spaced(
    tmp_path: Path,
) -> None:
    """orgs.clean keeps '&' inside org_name_norm, so 'TESTALPHA&TESTBETA' is one word; the
    same company printed with spaces around '&' on the roll shares one word of two."""
    got = _on_roll(tmp_path, "TESTALPHA&TESTBETA PROPERTIES LLC",
                   ["TESTALPHA & TESTBETA PROPERTIES LLC"])  # fmt: skip
    assert got == ("auto", True)


def test_words_of_two_joint_owners_do_not_add_up_to_the_debtor(tmp_path: Path) -> None:
    """The whole joint owner string is an owner row: ALPHA from one new owner and TESTOWNER
    from the other make two shared words, though neither owner is the debtor."""
    got = _on_roll(tmp_path, "TESTOWNER ALPHA", ["TESTBUYER ALPHA & TESTOWNER ZULU"])
    assert got == ("review", False)


def test_a_debtor_on_the_roll_under_a_nickname_is_on_the_roll(tmp_path: Path) -> None:
    """The matcher's own nickname rule reads BOB as ROBERT; the owner check does not, and the
    debt on the debtor's own lot drops to review."""
    assert _on_roll(tmp_path, "TESTOWNER ROBERT", ["TESTOWNER BOB"]) == ("auto", True)
