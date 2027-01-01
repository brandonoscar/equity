"""Edge cases of sold_before_debt and transfer_flags (equity.matching.transfers): suffixes,
buy-backs, newer owner evidence, joint names. Invented names only."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import duckdb

from equity.matching.resolve import run

from .test_resolve import _addr, _write

PERSON = "TESTOWNER JOHN Q"
ORG = "TESTOWNER HOLDINGS LLC"


def _lake(tmp: Path, debts: list[tuple[str, str, str]] | None = None) -> Path:
    """d1 person and d2 org; p1 owned by d1 (auto, same address), p2 by d2 (org, ZIP)."""
    lk = tmp / "lake"
    d, o = lk / "zz.debts", lk / "zz.parcels"
    _write(
        d / "address" / "0.parquet",
        [_addr("a1", "12 MAIN TEST ST", "10001"), _addr("a2", "1 FAR TEST ST", "10001")],
    )
    _write(
        d / "party" / "0.parquet",
        [
            {
                "party_id": "d1",
                "raw_name": PERSON,
                "party_kind": "person",
                "org_name_norm": None,
                "address_id": "a1",
            },
            {
                "party_id": "d2",
                "raw_name": ORG,
                "party_kind": "org",
                "org_name_norm": "TESTOWNER HOLDINGS",
                "address_id": "a2",
            },
        ],
    )
    debts = debts or [("i1", "d1", "2025-01-01"), ("i2", "d2", "2025-01-01")]
    _write(
        d / "instrument_party" / "0.parquet",
        [{"instrument_uid": u, "party_id": p, "role": "debtor"} for u, p, _ in debts],
    )
    _write(
        d / "instrument" / "0.parquet",
        [
            {
                "instrument_uid": u,
                "source_id": "zz.debts",
                "doc_type": "TAX_LIEN_STATE",
                "recorded_on": on,
                "principal_amount": 100.0,
            }
            for u, _, on in debts
        ],
    )
    _write(
        d / "instrument_ref" / "0.parquet",
        [{"from_uid": "rx", "to_uid": "ix", "ref_type": "releases"}],
    )
    _write(
        o / "address" / "0.parquet",
        [_addr("m1", "12 MAIN TEST ST", "10001"), _addr("m2", "77 BAY TEST ST", "10001")],
    )
    _write(
        o / "party" / "0.parquet",
        [
            {
                "party_id": "o1",
                "raw_name": "TESTOWNER JOHN Q",
                "party_kind": "person",
                "org_name_norm": None,
                "address_id": "m1",
            },
            {
                "party_id": "o2",
                "raw_name": "TESTOWNER HOLDINGS L.L.C.",
                "party_kind": "org",
                "org_name_norm": "TESTOWNER HOLDINGS",
                "address_id": "m2",
            },
        ],
    )
    _write(
        o / "owner_snapshot" / "0.parquet",
        [{"parcel_uid": "p1", "party_id": "o1"}, {"parcel_uid": "p2", "party_id": "o2"}],
    )
    _write(
        o / "parcel" / "0.parquet",
        [
            {"parcel_uid": "p1", "situs_address_id": None},
            {"parcel_uid": "p2", "situs_address_id": None},
        ],
    )
    _write(
        o / "parcel_assessment" / "0.parquet",
        [{"parcel_uid": "p1", "tax_year": 2025, "appraised_total": 1.0, "assessed_value": None}],
    )
    return lk


PARTIES = {
    "g1": (PERSON, "person", None),
    "g1b": ("TESTOWNER JOHN Q AND TESTSPOUSE JANE", "person", None),
    "g2": (ORG, "org", "TESTOWNER HOLDINGS"),
    "g2b": ("TESTOWNER HOLDINGS, L.L.C.", "org", "TESTOWNER HOLDINGS"),
    "g4": ("TESTBUYER RICHARD", "person", None),
}


def _deeds(
    lake: Path, deeds: list[tuple[str, str | None, list[str], list[str], list[str]]]
) -> None:
    """deeds: (uid, recorded_on, parcels, grantors, grantees)."""
    r = lake / "zz.deeds"
    _write(
        r / "instrument" / "0.parquet",
        [
            {
                "instrument_uid": u,
                "source_id": "zz.deeds",
                "doc_type": "DEED",
                "recorded_on": on,
                "consideration": 1000.0,
            }
            for u, on, *_ in deeds
        ],
    )
    lots = [{"instrument_uid": u, "parcel_uid": p} for u, _, ps, *_ in deeds for p in ps]
    _write(
        r / "instrument_parcel" / "0.parquet",
        lots or [{"instrument_uid": "none", "parcel_uid": "none"}],
    )
    _write(
        r / "party" / "0.parquet",
        [
            {
                "party_id": k,
                "raw_name": n,
                "party_kind": kind,
                "org_name_norm": norm,
                "address_id": None,
            }
            for k, (n, kind, norm) in PARTIES.items()
        ],
    )
    _write(
        r / "instrument_party" / "0.parquet",
        [
            {"instrument_uid": u, "party_id": p, "role": role}
            for u, _, _, gor, gee in deeds
            for role, ps in (("grantor", gor), ("grantee", gee))
            for p in ps
        ],
    )


def _go(lake: Path, tmp: Path, **kw: Any) -> list[dict[str, Any]]:
    out = tmp / "out"
    run(lake, out, ["zz.debts"], ["zz.parcels"], deed_sources=["zz.deeds"], **kw)
    cur = duckdb.connect().execute(
        f"SELECT * FROM '{out.as_posix()}/sold_before_debt.parquet' ORDER BY ALL"
    )
    cols = [c[0] for c in cur.description]
    return [dict(zip(cols, r, strict=True)) for r in cur.fetchall()]


def _key(rows: list[dict[str, Any]]) -> list[tuple[Any, ...]]:
    return [
        (
            r["debtor_party_id"],
            r["debt_uid"],
            r["deed_uid"],
            r["parcel_uid"],
            r["days_before_debt"],
            r["grantee_same_name"],
            r["match_rule_id"],
            r["match_decision"],
        )
        for r in rows
    ]


def test_baseline_person_and_org(tmp_path: Path) -> None:
    lake = _lake(tmp_path)
    _deeds(
        lake,
        [
            ("k0", "2024-06-01", ["p1"], ["g1"], ["g4"]),
            ("k9", "2024-06-01", ["p2"], ["g2"], ["g4"]),
        ],
    )
    got = _key(_go(lake, tmp_path))
    print(got)
    assert ("d1", "i1", "k0", "p1") in [g[:4] for g in got]
    assert ("d2", "i2", "k9", "p2") in [g[:4] for g in got]


def test_same_day_is_in_and_not_in_transfer_flags(tmp_path: Path) -> None:
    lake = _lake(tmp_path)
    _deeds(lake, [("k0", "2025-01-01", ["p1"], ["g1"], ["g4"])])
    got = _key(_go(lake, tmp_path))
    assert [g[:5] for g in got] == [("d1", "i1", "k0", "p1", 0)]
    tf = (
        duckdb.connect()
        .execute(f"SELECT count(*) FROM '{(tmp_path / 'out').as_posix()}/transfer_flags.parquet'")
        .fetchone()
    )
    assert tf == (0,)


def test_org_buy_back_printed_differently_drops_the_row(tmp_path: Path) -> None:
    """The org sold p2 before the debt and bought it back (same org_name_norm, the name printed
    with a comma and L.L.C.). The hit uses org_name_norm; the buy-back check uses name_key."""
    lake = _lake(tmp_path)
    _deeds(
        lake,
        [
            ("k9", "2024-01-01", ["p2"], ["g2"], ["g4"]),
            ("k8", "2024-06-01", ["p2"], ["g4"], ["g2b"]),
        ],
    )
    got = _key(_go(lake, tmp_path))
    assert got == [], got


def test_buy_back_after_the_debt(tmp_path: Path) -> None:
    """Sold 2024-06-01, debt 2025-01-01, bought back 2025-06-01: the row is dropped today."""
    lake = _lake(tmp_path)
    _deeds(
        lake,
        [
            ("k0", "2024-06-01", ["p1"], ["g1"], ["g4"]),
            ("k5", "2025-06-01", ["p1"], ["g4"], ["g1"]),
        ],
    )
    got = _key(_go(lake, tmp_path))
    assert got != [], "the post-debt buy-back hides the sale before the debt"


def test_two_debts_one_before_one_after(tmp_path: Path) -> None:
    lake = _lake(tmp_path, [("i0", "d1", "2023-01-01"), ("i1", "d1", "2025-01-01")])
    _deeds(lake, [("k0", "2024-06-01", ["p1"], ["g1"], ["g4"])])
    out = _go(lake, tmp_path)
    got = _key(out)
    assert [g[:4] for g in got] == [("d1", "i1", "k0", "p1")]
    tf = (
        duckdb.connect()
        .execute(
            "SELECT debt_uid, deed_uid FROM "
            f"'{(tmp_path / 'out').as_posix()}/transfer_flags.parquet'"
        )
        .fetchall()
    )
    assert tf == [("i0", "k0")]


def test_two_deeds_and_multi_parcel_no_duplicates(tmp_path: Path) -> None:
    lake = _lake(tmp_path)
    _deeds(
        lake,
        [
            ("k0", "2024-06-01", ["p1", "p9"], ["g1"], ["g4"]),
            ("k1", "2024-07-01", ["p1"], ["g1"], ["g4"]),
        ],
    )
    got = _key(_go(lake, tmp_path))
    print(got)
    assert len(got) == len(set(g[:4] for g in got)) == 2


def test_joint_grantee_variant_dup(tmp_path: Path) -> None:
    """Deed from the debtor to himself and his spouse, printed as one string: the variant
    rows of deed_party give grantee_same_name; check one row per deed."""
    lake = _lake(tmp_path)
    _deeds(lake, [("k0", "2024-06-01", ["p1"], ["g1"], ["g1b"])])
    got = _key(_go(lake, tmp_path))
    print(got)
    assert len(got) == 1 and got[0][5] is True


def test_joint_debtor_variant_dup(tmp_path: Path) -> None:
    """A debt against 'TESTOWNER JOHN Q AND TESTSPOUSE JANE' (variants John, Jane) and a deed
    out by both, each a separate grantor party, from John to John (Jane quits her share)."""
    lake = _lake(tmp_path)
    d = lake / "zz.debts"
    _write(
        d / "party" / "0.parquet",
        [
            {
                "party_id": "d1",
                "raw_name": "TESTOWNER JOHN Q AND TESTSPOUSE JANE",
                "party_kind": "person",
                "org_name_norm": None,
                "address_id": "a1",
            }
        ],
    )
    _write(
        d / "instrument_party" / "0.parquet",
        [{"instrument_uid": "i1", "party_id": "d1", "role": "debtor"}],
    )
    _write(
        d / "instrument" / "0.parquet",
        [
            {
                "instrument_uid": "i1",
                "source_id": "zz.debts",
                "doc_type": "TAX_LIEN_STATE",
                "recorded_on": "2025-01-01",
                "principal_amount": 100.0,
            }
        ],
    )
    PARTIES["g5"] = ("TESTSPOUSE JANE", "person", None)
    try:
        _deeds(lake, [("k0", "2024-06-01", ["p1"], ["g1", "g5"], ["g1"])])
        got = _key(_go(lake, tmp_path))
    finally:
        del PARTIES["g5"]
    print(got)
    assert len(got) == len({g[:4] for g in got}), got


def test_review_and_reject_matches(tmp_path: Path) -> None:
    """d1's address differs (same ZIP): review. The org's owner moves to another ZIP: none."""
    lake = _lake(tmp_path)
    o = lake / "zz.parcels"
    _write(
        o / "address" / "0.parquet",
        [_addr("m1", "99 OTHER TEST ST", "10001"), _addr("m2", "77 BAY TEST ST", "99999")],
    )
    _deeds(
        lake,
        [
            ("k0", "2024-06-01", ["p1"], ["g1"], ["g4"]),
            ("k9", "2024-06-01", ["p2"], ["g2"], ["g4"]),
        ],
    )
    got = _key(_go(lake, tmp_path))
    print(got)
    m = (
        duckdb.connect()
        .execute(
            "SELECT debtor_party_id, parcel_uid, rule_id, decision FROM "
            f"'{(tmp_path / 'out').as_posix()}/matches.parquet' ORDER BY ALL"
        )
        .fetchall()
    )
    print(m)
    assert [g[:4] + g[6:] for g in got] == [("d1", "i1", "k0", "p1", "person_name_zip", "review")]


def test_deed_without_parcel_and_null_date(tmp_path: Path) -> None:
    lake = _lake(tmp_path)
    _deeds(lake, [("k0", None, ["p1"], ["g1"], ["g4"]), ("k1", "2024-06-01", [], ["g1"], ["g4"])])
    assert _go(lake, tmp_path) == []


def test_record_owner_seen_after_the_sale(tmp_path: Path) -> None:
    """p3 has no roll owner. A mortgage recorded 2024-09-01 names the debtor as borrower of p3
    (so he owned it then); his deed out of p3 was recorded 2024-06-01, debt 2025-01-01. The
    owner evidence postdates the sale; the table still says the roll predates it."""
    lake = _lake(tmp_path)
    o = lake / "zz.parcels"
    _write(
        o / "parcel" / "0.parquet",
        [
            {"parcel_uid": "p1", "situs_address_id": None},
            {"parcel_uid": "p2", "situs_address_id": None},
            {"parcel_uid": "36001-3", "situs_address_id": None},
        ],
    )
    rec = lake / "zz.records"
    _write(
        rec / "instrument" / "0.parquet",
        [
            {
                "instrument_uid": "mm",
                "source_id": "zz.records",
                "doc_type": "MORTGAGE",
                "recorded_on": "2024-09-01",
                "consideration": None,
            }
        ],
    )
    _write(
        rec / "instrument_parcel" / "0.parquet", [{"instrument_uid": "mm", "parcel_uid": "36001-3"}]
    )
    _write(
        rec / "party" / "0.parquet",
        [
            {
                "party_id": "r1",
                "raw_name": PERSON,
                "party_kind": "person",
                "org_name_norm": None,
                "address_id": "ra",
            }
        ],
    )
    _write(rec / "address" / "0.parquet", [_addr("ra", "12 MAIN TEST ST", "10001")])
    _write(
        rec / "instrument_party" / "0.parquet",
        [{"instrument_uid": "mm", "party_id": "r1", "role": "borrower"}],
    )
    _deeds(lake, [("k0", "2024-06-01", ["36001-3"], ["g1"], ["g4"])])
    rows = _go(lake, tmp_path, record_owner_sources=["zz.records"])
    m = (
        duckdb.connect()
        .execute(
            "SELECT debtor_party_id, parcel_uid, rule_id, decision, owner_basis, owner_seen_on "
            "FROM "
            f"'{(tmp_path / 'out').as_posix()}/matches.parquet' ORDER BY ALL"
        )
        .fetchall()
    )
    print(m)
    print(_key(rows))
    assert [r for r in rows if r["parcel_uid"] == "36001-3"] == []


def test_father_to_son_deed_flags_the_son(tmp_path: Path) -> None:
    """The debtor is TESTOWNER JOHN Q JR, owner of p1. His father TESTOWNER JOHN Q SR deeded p1
    to him in 2024-06-01, before the son's debt. name_key drops JR/SR, so the father's deed
    reads as the son's sale. The matcher itself rejects JR vs SR."""
    lake = _lake(tmp_path)
    d, o = lake / "zz.debts", lake / "zz.parcels"
    _write(
        d / "party" / "0.parquet",
        [
            {
                "party_id": "d1",
                "raw_name": "TESTOWNER JOHN Q JR",
                "party_kind": "person",
                "org_name_norm": None,
                "address_id": "a1",
            }
        ],
    )
    _write(
        d / "instrument_party" / "0.parquet",
        [{"instrument_uid": "i1", "party_id": "d1", "role": "debtor"}],
    )
    _write(
        d / "instrument" / "0.parquet",
        [
            {
                "instrument_uid": "i1",
                "source_id": "zz.debts",
                "doc_type": "TAX_LIEN_STATE",
                "recorded_on": "2025-01-01",
                "principal_amount": 100.0,
            }
        ],
    )
    _write(
        o / "party" / "0.parquet",
        [
            {
                "party_id": "o1",
                "raw_name": "TESTOWNER JOHN Q JR",
                "party_kind": "person",
                "org_name_norm": None,
                "address_id": "m1",
            }
        ],
    )
    PARTIES["gs"] = ("TESTOWNER JOHN Q SR", "person", None)
    PARTIES["gj"] = ("TESTOWNER JOHN Q JR", "person", None)
    try:
        _deeds(lake, [("k0", "2024-06-01", ["p1"], ["gs"], ["gj"])])
        got = _key(_go(lake, tmp_path))
    finally:
        del PARTIES["gs"], PARTIES["gj"]
    print(got)
    assert got == [], got


def test_joint_debtor_dup_in_transfer_flags_too(tmp_path: Path) -> None:
    """Pre-existing? The same joint-debtor deed recorded after the debt."""
    lake = _lake(tmp_path)
    d = lake / "zz.debts"
    _write(
        d / "party" / "0.parquet",
        [
            {
                "party_id": "d1",
                "raw_name": "TESTOWNER JOHN Q AND TESTSPOUSE JANE",
                "party_kind": "person",
                "org_name_norm": None,
                "address_id": "a1",
            }
        ],
    )
    _write(
        d / "instrument_party" / "0.parquet",
        [{"instrument_uid": "i1", "party_id": "d1", "role": "debtor"}],
    )
    _write(
        d / "instrument" / "0.parquet",
        [
            {
                "instrument_uid": "i1",
                "source_id": "zz.debts",
                "doc_type": "TAX_LIEN_STATE",
                "recorded_on": "2025-01-01",
                "principal_amount": 100.0,
            }
        ],
    )
    PARTIES["g5"] = ("TESTSPOUSE JANE", "person", None)
    try:
        _deeds(lake, [("k0", "2025-06-01", ["p1"], ["g1", "g5"], ["g1"])])
        _go(lake, tmp_path)
    finally:
        del PARTIES["g5"]
    tf = (
        duckdb.connect()
        .execute(
            "SELECT debt_uid, deed_uid, parcel_uid, grantee_same_name FROM "
            f"'{(tmp_path / 'out').as_posix()}/transfer_flags.parquet' ORDER BY ALL"
        )
        .fetchall()
    )
    print(tf)
    assert len(tf) == 1, tf


def test_resold_after_buy_back_before_debt(tmp_path: Path) -> None:
    """Sold 2023, bought back 2023-09, sold again 2024-06, debt 2025: k2 should be the row."""
    lake = _lake(tmp_path)
    _deeds(
        lake,
        [
            ("k0", "2023-01-01", ["p1"], ["g1"], ["g4"]),
            ("k5", "2023-09-01", ["p1"], ["g4"], ["g1"]),
            ("k2", "2024-06-01", ["p1"], ["g1"], ["g4"]),
        ],
    )
    got = _key(_go(lake, tmp_path))
    assert [g[2] for g in got] == ["k2"], got
