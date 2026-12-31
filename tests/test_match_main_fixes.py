"""Four wrong answers in the matcher (docs/reviews/2026-12-28-match-trial.md items 5-7): a
judgment given every debtor of its case, ties settled by input order, and two runs that
ignored the parcel a lien names. Synthetic lakes; every name is invented."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

import duckdb
import pytest

from equity.matching import resolve
from equity.matching.resolve import STATES, run
from tests.test_resolve import _addr, _write


def _party(pid: str, name: str, aid: str | None, kind: str = "person") -> dict[str, Any]:
    return {
        "party_id": pid,
        "raw_name": name,
        "party_kind": kind,
        "org_name_norm": None,
        "address_id": aid,
    }


def _owners(lk: Path, rows: list[tuple[str, str, str, str]]) -> None:
    """Owner roll zz.parcels: (party, name, parcel, mailing line) in ZIP 99001, county 99001."""
    o = lk / "zz.parcels"
    _write(o / "address" / "0.parquet", [_addr(f"m{p}", line, "99001") for p, _, _, line in rows])
    _write(o / "party" / "0.parquet", [_party(p, n, f"m{p}") for p, n, _, _ in rows])
    _write(
        o / "owner_snapshot" / "0.parquet",
        [{"parcel_uid": u, "party_id": p} for p, _, u, _ in rows],
    )
    _write(
        o / "parcel" / "0.parquet",
        [{"parcel_uid": u, "situs_address_id": None} for _, _, u, _ in rows],
    )


def _matches(out: Path, cols: str) -> list[tuple[Any, ...]]:
    sql = f"SELECT {cols} FROM '{out.as_posix()}/matches.parquet' ORDER BY ALL"
    return duckdb.connect().execute(sql).fetchall()


# 1. A judgment reaches only the parties it is entered against.


@pytest.fixture
def court_lake(tmp_path: Path) -> Path:
    lk = tmp_path / "lake"
    c = lk / "zz.court"
    _owners(
        lk,
        [
            ("oa", "TESTOWNER ALPHA", "99001-1", "1 TEST ST"),
            ("ob", "TESTOWNER BRAVO", "99001-2", "2 TEST ST"),
            ("oc", "TESTOWNER CHARLIE", "99001-3", "3 TEST ST"),
            ("od", "TESTOWNER DELTA", "99001-4", "4 TEST ST"),
        ],
    )
    _write(
        c / "address" / "0.parquet", [_addr(f"k{n}", f"{n} TEST ST", "99001") for n in (1, 2, 3, 4)]
    )
    _write(
        c / "party" / "0.parquet",
        [
            _party("da", "TESTOWNER ALPHA", "k1"),
            _party("db", "TESTOWNER BRAVO", "k2"),
            _party("dc", "TESTOWNER CHARLIE", "k3"),
            _party("dd", "TESTOWNER DELTA", "k4"),
        ],
    )
    # Case c1: two debtors, a judgment against each, and the source says which (obligors).
    # Case c2: two debtors, one judgment, and no obligor rows: can't tell which owes it.
    _write(
        c / "case_party" / "0.parquet",
        [
            {"case_uid": "c1", "party_id": "da", "role": "debtor"},
            {"case_uid": "c1", "party_id": "db", "role": "debtor"},
            {"case_uid": "c2", "party_id": "dc", "role": "debtor"},
            {"case_uid": "c2", "party_id": "dd", "role": "debtor"},
        ],
    )
    _write(
        c / "judgment" / "0.parquet",
        [
            {
                "judgment_uid": u,
                "case_uid": case,
                "source_id": "zz.court",
                "entered_on": "2025-01-01",
                "principal": amt,
                "jurisdiction": "99001",
                "judgment_type": "money",
            }
            for u, case, amt in (("j1", "c1", 100.0), ("j2", "c1", 200.0), ("j3", "c2", 300.0))
        ],
    )
    _write(
        c / "judgment_obligor" / "0.parquet",
        [
            {
                "judgment_uid": "j1",
                "party_id": "da",
                "role": "principal",
                "liability": "unknown",
                "source_id": "zz.court",
            },
            {
                "judgment_uid": "j2",
                "party_id": "db",
                "role": "principal",
                "liability": "unknown",
                "source_id": "zz.court",
            },
        ],
    )
    _write(c / "judgment_event" / "0.parquet", [{"judgment_uid": "none", "event": "satisfied"}])
    return lk


def test_a_judgment_reaches_only_its_obligors(court_lake: Path, tmp_path: Path) -> None:
    out = tmp_path / "out"
    run(court_lake, out, ["zz.none"], ["zz.parcels"], court_sources=["zz.court"])
    got = _matches(out, "debtor_party_id, instrument_uid, owner_party_id, judgment_debtor")
    # j1 is against ALPHA only and j2 against BRAVO only; j3's source does not say which of
    # its case's debtors owes it, so both keep it, marked "can't tell" (never "no").
    assert got == [
        ("da", "j1", "oa", "named"),
        ("db", "j2", "ob", "named"),
        ("dc", "j3", "oc", "cant_tell"),
        ("dd", "j3", "od", "cant_tell"),
    ]
    claims = (
        duckdb.connect()
        .execute(
            f"SELECT claim_uid, debtor_party_ids, judgment_debtor"
            f" FROM '{out.as_posix()}/claims.parquet' ORDER BY 1"
        )
        .fetchall()
    )
    assert claims == [
        ("j1", ["da"], "named"),
        ("j2", ["db"], "named"),
        ("j3", ["dc", "dd"], "cant_tell"),
    ]


# 2. The same input gives the same answer, whatever its order or the thread count.


def _tie_lake(lk: Path, order: Callable[[list[Any]], list[Any]]) -> None:
    d, o = lk / "zz.debts", lk / "zz.parcels"

    def w(path: Path, rows: list[dict[str, Any]]) -> None:
        _write(path, order(rows))

    w(
        d / "address" / "0.parquet",
        [
            _addr("a1", "1 TEST ST", "99001"),
            _addr("a2", "2 TEST ST", "99001"),
            _addr("a3", "3 TEST ST", "99001"),
        ],
    )
    # TRUST owes and TRUST owns: the whole names agree, and so do the settlors' (one rule, two
    # keys). The same person on two liens under two spellings. A debtor at a lot no roll
    # names an owner for.
    w(
        d / "party" / "0.parquet",
        [
            _party("dt", "TESTOWNER JOHN Q TRUST", "a1"),
            _party("s1", "TESTOWNER MARY K", "a2"),
            _party("s2", "MARY K TESTOWNER", "a2"),
            _party("dn", "TESTOWNER NAMELESS P", "a3"),
        ],
    )
    w(
        d / "instrument_party" / "0.parquet",
        [
            {"instrument_uid": i, "party_id": p, "role": "debtor"}
            for i, p in (("it", "dt"), ("i1", "s1"), ("i2", "s2"), ("in", "dn"))
        ],
    )
    w(
        d / "instrument" / "0.parquet",
        [
            {
                "instrument_uid": i,
                "source_id": "zz.debts",
                "doc_type": "TAX_LIEN_STATE",
                "recorded_on": "2025-01-01",
                "principal_amount": 10.0,
            }
            for i in ("it", "i1", "i2", "in")
        ],
    )
    w(
        o / "address" / "0.parquet",
        [
            _addr("m1", "1 TEST ST", "99001"),
            _addr("m2", "2 TEST ST", "99001"),
            _addr("s3", "3 TEST ST", "99001"),
        ],
    )
    w(
        o / "party" / "0.parquet",
        [_party("ot", "TESTOWNER JOHN Q TRUST", "m1"), _party("om", "TESTOWNER MARY K", "m2")],
    )
    w(
        o / "owner_snapshot" / "0.parquet",
        [{"parcel_uid": "99001-1", "party_id": "ot"}, {"parcel_uid": "99001-2", "party_id": "om"}],
    )
    w(
        o / "parcel" / "0.parquet",
        [
            {"parcel_uid": "99001-1", "situs_address_id": None},
            {"parcel_uid": "99001-2", "situs_address_id": None},
            {"parcel_uid": "99001-3", "situs_address_id": "s3"},
        ],
    )
    # Two values and two homestead answers for one tax year: which one is "the latest"?
    w(
        o / "parcel_assessment" / "0.parquet",
        [
            {
                "parcel_uid": "99001-1",
                "tax_year": 2025,
                "appraised_total": v,
                "assessed_value": None,
                "homestead": None,
                "source_id": "zz.parcels",
            }
            for v in (100000.0, 250000.0)
        ]
        + [
            {
                "parcel_uid": "99001-2",
                "tax_year": 2025,
                "appraised_total": v,
                "assessed_value": None,
                "homestead": None,
                "source_id": "zz.parcels",
            }
            for v in (90000.0, 60000.0)
        ]
        + [
            {
                "parcel_uid": "99001-3",
                "tax_year": 2025,
                "appraised_total": 70000.0,
                "assessed_value": None,
                "homestead": h,
                "source_id": "zz.parcels",
            }
            for h in (True, False)
        ],
    )


def _dump(out: Path) -> bytes:
    """Every output table's rows, sorted, as bytes (columns that hold the run's own clock
    left out)."""
    con = duckdb.connect()
    parts = []
    for path in sorted(out.glob("*.parquet")):
        if path.name == "match_decision_log.parquet":
            continue
        cols = [
            r[0]
            for r in con.execute(f"DESCRIBE SELECT * FROM '{path.as_posix()}'").fetchall()
            if "TIMESTAMP" not in r[1] and r[0] not in ("run_id", "as_of", "decided_at")
        ]
        if not cols:
            continue
        sel = ", ".join(f'"{c}"' for c in cols)
        rows = con.execute(f"SELECT {sel} FROM '{path.as_posix()}' ORDER BY ALL").fetchall()
        parts.append(f"{path.name}\n{cols}\n{rows!r}".encode())
    return b"\n".join(parts)


def test_ties_never_depend_on_input_order_or_threads(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    real = duckdb.connect

    def threads(n: int) -> Callable[..., duckdb.DuckDBPyConnection]:
        def connect(*a: Any, **k: Any) -> duckdb.DuckDBPyConnection:
            con = real(*a, **k)
            con.execute(f"SET threads = {n}")
            return con

        return connect

    dumps = []
    for name, order, n in (
        ("fwd", list, 1),
        ("rev", lambda r: r[::-1], 1),
        ("fwd4", list, 4),
        ("rev4", lambda r: r[::-1], 4),
    ):
        lk, out = tmp_path / f"lake_{name}", tmp_path / f"out_{name}"
        _tie_lake(lk, order)
        monkeypatch.setattr(resolve.duckdb, "connect", threads(n))
        run(lk, out, ["zz.debts"], ["zz.parcels"])
        monkeypatch.setattr(resolve.duckdb, "connect", real)
        dumps.append(_dump(out))
    assert all(d == dumps[0] for d in dumps[1:])
    m = {
        r[0]: r[1:]
        for r in _matches(tmp_path / "out_fwd", "debtor_party_id, key, decision, rule_id")
    }
    # The trust's own whole name beats its settlor's name under the same rule, so it is auto.
    assert m["dt"] == ("JOHN Q TESTOWNER TRUST", "auto", "person_name_address")
    # A tie in the latest year's homestead answer reads as owner-occupied (a flag, never a cut).
    assert m["dn"][2] == "person_at_owner_occupied_property"
    con = duckdb.connect()
    vals = dict(
        con.execute(
            f"SELECT debtor_party_id, parcel_value FROM "
            f"'{(tmp_path / 'out_fwd').as_posix()}/debtor_summary.parquet'"
        ).fetchall()
    )
    # Two values for one year: the lower one, so equity is never overstated.
    assert vals["dt"] == 100000.0 and vals["s1"] == 60000.0
    (name,) = con.execute(
        f"SELECT name FROM '{(tmp_path / 'out_fwd').as_posix()}/people.parquet' "
        "WHERE person_id IN ('s1', 's2')"
    ).fetchone() or (None,)
    assert name == "MARY K TESTOWNER"  # one lien each: the first name in letter order


# 3 and 4. Runs whose debt sources name roll parcels read them.


def test_texas_and_baton_rouge_runs_read_the_parcel_on_the_lien() -> None:
    # TX-REAL's recorder indexes (Lubbock, Tom Green) name the parcel by its roll id: 5,254
    # more debts are confirmed with it (docs/reviews/2026-12-28-match-trial.md item 5).
    assert STATES["TX-REAL"].get("parcel_on_lien") is True
    # la.ebr.adjudicated_parcels names 4,496 parcels, 4,495 on la.eastbatonrouge.parcels
    # (measured 2026-12-28).
    assert STATES["LA-EBR"].get("parcel_on_lien") is True
    # The others name no parcel: Travis' account is not the CAD PROP_ID, and the TX-COUNTIES
    # debt lists carry none (their adapters write no instrument_parcel).
    assert not STATES["TX-TRAVIS"].get("parcel_on_lien")
