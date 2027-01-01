"""A parcel its tax sale list says was sold no longer proves what the debtor owns: 3,252 debts of
Pennsylvania's result lists were confirmed on such parcels (2026-12-31). Invented names only."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import duckdb
import pytest

from equity.matching.resolve import SOLD_AT_TAX_SALE, run
from tests.test_match_main_fixes import _matches, _owners, _party
from tests.test_resolve import _addr, _write

SOLD = "Testburg County upset tax sale, sold"
LOT = "99001-1"


@pytest.mark.parametrize(
    ("label", "sold"),
    [
        ("Upset tax sale, sold", True),
        ("Judicial tax sale, taken by a land bank", True),
        ("Upset or judicial tax sale, sold", True),
        ("Butler County judicial tax sale, not sold", False),
        ("Upset tax sale, no bid", False),
        ("Judicial tax sale, sale fell through", False),
        ("Judicial tax sale, removed", False),
        ("Berks County upset tax sale parcel, unsold (2026)", False),
        ("SHERIFF'S DEED", False),
    ],
)
def test_the_two_results_that_took_the_parcel(label: str, sold: bool) -> None:
    assert bool(re.search(SOLD_AT_TAX_SALE, label)) is sold
    with duckdb.connect() as con:  # its own: a half-read query on the shared one fails later tests
        row = con.execute("SELECT regexp_matches(?, ?)", [label, SOLD_AT_TAX_SALE]).fetchone()
    assert row == (sold,)


def _lake(tmp_path: Path, debts: list[tuple[str, str, str, str | None]], owner: str) -> Path:
    """Debts (uid, label, date, debtor name) that all name one lot, and that lot's owner now."""
    lk = tmp_path / "lake"
    d = lk / "zz.debts"
    _owners(lk, [("o1", owner, LOT, "1 TEST ST")])
    _write(d / "address" / "0.parquet", [_addr("a1", "1 TEST ST", "99001")])
    named = [(uid, name) for uid, _, _, name in debts if name]
    _write(
        d / "party" / "0.parquet",
        [_party(f"d-{u}", n, "a1") for u, n in named] or [_party("none", "TESTOWNER NONE", None)],
    )
    _write(
        d / "instrument_party" / "0.parquet",
        [{"instrument_uid": u, "party_id": f"d-{u}", "role": "debtor"} for u, _ in named]
        or [{"instrument_uid": "none", "party_id": "none", "role": "debtor"}],
    )
    _write(
        d / "instrument" / "0.parquet",
        [
            {
                "instrument_uid": uid,
                "source_id": "zz.debts",
                "doc_type": "TAX_LIEN_STATE",
                "doc_type_raw": label,
                "recorded_on": day,
                "principal_amount": 10.0,
            }
            for uid, label, day, _ in debts
        ],
    )
    _write(
        d / "instrument_parcel" / "0.parquet",
        [{"instrument_uid": uid, "parcel_uid": LOT} for uid, *_ in debts],
    )
    return lk


def _run(tmp_path: Path, debts: list[tuple[str, str, str, str | None]], owner: str) -> list[Any]:
    out = tmp_path / "out"
    run(_lake(tmp_path, debts, owner), out, ["zz.debts"], ["zz.parcels"], parcel_on_lien=True)
    return _matches(out, "instrument_uid, rule_id, decision, sold_at_tax_sale_on::VARCHAR")


def test_a_sold_parcel_is_not_confirmed_as_the_debtors(tmp_path: Path) -> None:
    got = _run(tmp_path, [("i1", SOLD, "2024-09-01", "TESTOWNER ALPHA")], "TESTOWNER BUYER")
    assert got == [("i1", "lien_names_parcel", "review", "2024-09-01")]


def test_an_unsold_parcel_is_still_confirmed(tmp_path: Path) -> None:
    label = "Testburg County upset tax sale, no bid"
    got = _run(tmp_path, [("i1", label, "2024-09-01", "TESTOWNER ALPHA")], "TESTOWNER ALPHA")
    assert {(rule, how, on) for _, rule, how, on in got} == {
        ("lien_names_parcel", "auto", None),
        ("person_name_address", "auto", None),
    }


def test_a_roll_that_still_names_the_old_owner_does_not_confirm_a_sold_debt(
    tmp_path: Path,
) -> None:
    got = _run(tmp_path, [("i1", SOLD, "2026-09-01", "TESTOWNER ALPHA")], "TESTOWNER ALPHA")
    assert {how for _, _, how, _ in got} == {"review"}
    assert len(got) == 2


def test_the_sale_covers_older_liens_on_the_parcel_not_later_ones(tmp_path: Path) -> None:
    got = _run(
        tmp_path,
        [
            ("i1", "Upset tax sale, no bid", "2022-09-01", "TESTOWNER ALPHA"),
            ("i2", SOLD, "2023-09-01", "TESTOWNER ALPHA"),
            ("i3", "Delinquent property tax", "2026-01-01", "TESTOWNER BUYER"),
        ],
        # The buyer at the sale owns the lot now and owes the later tax. (A later debtor who is
        # not on the roll would be review for that alone: resolve's owner check.)
        "TESTOWNER BUYER",
    )
    assert [tuple(r) for r in got] == [
        ("i1", "lien_names_parcel", "review", "2023-09-01"),
        ("i2", "lien_names_parcel", "review", "2023-09-01"),
        ("i3", "lien_names_parcel", "auto", None),  # the sale is not stamped on the later lien
        ("i3", "person_name_address", "auto", None),  # the buyer, by name at the lot's address
    ]


def test_the_buyer_is_not_made_the_debtor_of_a_list_that_names_none(tmp_path: Path) -> None:
    got = _run(
        tmp_path,
        [
            ("i1", SOLD, "2023-09-01", None),
            ("i2", "Delinquent", "2022-01-01", None),
            ("i3", "Delinquent", "2026-01-01", None),
        ],
        "TESTOWNER BUYER",
    )
    assert [(uid, how) for uid, _, how, _ in got] == [("i3", "auto")]
