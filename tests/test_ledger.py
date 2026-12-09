"""The purchase and return ledger (equity.ledger)."""

from __future__ import annotations

import json
import runpy
import sys
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path

import pytest

from equity.ledger import LedgerError, connect, import_csv, main, returns
from equity.schema.clock import fixed_clock

AT = fixed_clock(datetime(2026, 12, 9, tzinfo=UTC))


def _csv(path: Path, text: str) -> Path:
    path.write_text(text.strip() + "\n", encoding="utf-8")
    return path


def _books(tmp_path: Path) -> dict[str, Path]:
    return {
        "bid": _csv(
            tmp_path / "bids.csv",
            """
bid_id,claim_uid,bid_on,amount,face_amount,outcome,equity_share_est
b1,j1,2026-01-05,4000,20000,won,65000
b2,j2,2026-01-06,1000,9000,lost,
""",
        ),
        "acquisition": _csv(
            tmp_path / "acq.csv",
            """
acquisition_id,claim_uid,bid_id,acquired_on,seller_name,price_paid,face_amount,status
a1,j1,b1,2026-01-10,FIRST BANK,4000,20000,collecting
""",
        ),
        "cost": _csv(
            tmp_path / "cost.csv",
            """
cost_id,acquisition_id,spent_on,category,amount,payee
c1,a1,2026-01-20,recording_fee,35.50,COUNTY CLERK
c2,a1,2026-03-01,attorney_fee,2000,
""",
        ),
        "recovery": _csv(
            tmp_path / "rec.csv",
            """
recovery_id,acquisition_id,received_on,amount,method,reference
r1,a1,2026-03-01,6000,wage_garnishment,CHECK 101
""",
        ),
    }


def test_import_and_returns(tmp_path: Path) -> None:
    con = connect(clock=AT)
    for table, path in _books(tmp_path).items():
        import_csv(con, table, path, AT)
    (row,) = returns(con, date(2026, 12, 9))
    assert row["acquisition_id"] == "a1" and row["status"] == "collecting"
    assert row["price_paid"] == Decimal("4000.00")
    assert row["cost_total"] == Decimal("2035.50")
    assert row["recovered"] == Decimal("6000.00")
    assert row["net"] == Decimal("-35.50")  # 6000 - 4000 - 2035.50
    assert row["days_held"] == 333  # open: to today
    assert row["recovered_share_of_face"] == Decimal("0.3000")


def test_a_file_imports_twice_but_a_changed_row_is_refused(tmp_path: Path) -> None:
    con = connect(clock=AT)
    books = _books(tmp_path)
    assert import_csv(con, "bid", books["bid"], AT) == {"inserted": 2, "skipped": 0}
    assert import_csv(con, "bid", books["bid"], AT) == {"inserted": 0, "skipped": 2}
    changed = _csv(
        tmp_path / "b.csv",
        """
bid_id,claim_uid,bid_on,amount,face_amount,outcome
b2,j2,2026-01-06,1500,9000,lost
b3,j3,2026-01-07,100,900,pending
""",
    )
    with pytest.raises(LedgerError, match="line 2: bid_id 'b2' is already"):
        import_csv(con, "bid", changed, AT)
    # One file, one transaction: b3 was not loaded either.
    assert con.execute("SELECT count(*) FROM bid").fetchone() == (2,)


def test_corrections_replace_a_row_and_keep_its_costs(tmp_path: Path) -> None:
    con = connect(clock=AT)
    for table, path in _books(tmp_path).items():
        import_csv(con, table, path, AT)
    # The price was 4,500, not 4,000, and the claim is now closed: a replacement row.
    fix = _csv(
        tmp_path / "fix.csv",
        """
acquisition_id,claim_uid,bid_id,acquired_on,seller_name,price_paid,face_amount,status,closed_on,replaces_id
a1b,j1,b1,2026-01-10,FIRST BANK,4500,20000,closed_partial,2026-06-30,a1
""",
    )
    import_csv(con, "acquisition", fix, AT)
    (row,) = returns(con, date(2026, 12, 9))
    assert row["acquisition_id"] == "a1b"
    assert row["cost_total"] == Decimal("2035.50")  # entered against a1, carried to a1b
    assert row["net"] == Decimal("-535.50")
    assert row["days_held"] == 171  # closed: to closed_on


@pytest.mark.parametrize(
    ("table", "text", "message"),
    [
        (
            "cost",
            "cost_id,acquisition_id,spent_on,category,amount\nc9,a1,2026-01-01,lunch,5",
            "line 2",
        ),  # not a listed category
        (
            "cost",
            "cost_id,acquisition_id,spent_on,category,amount\nc9,zz,2026-01-01,travel,5",
            "line 2",
        ),  # no such acquisition
        (
            "recovery",
            "recovery_id,acquisition_id,received_on,amount\nr9,a1,2026-01-01,5",
            r"missing \['method'\]",
        ),
        (
            "bid",
            "bid_id,claim_uid,bid_on,amount,outcome,color\nb9,j,2026-01-01,1,won,red",
            r"unknown columns \['color'\]",
        ),
    ],
)
def test_bad_rows_are_refused(tmp_path: Path, table: str, text: str, message: str) -> None:
    con = connect(clock=AT)
    books = _books(tmp_path)
    import_csv(con, "bid", books["bid"], AT)
    import_csv(con, "acquisition", books["acquisition"], AT)
    with pytest.raises(LedgerError, match=message):
        import_csv(con, table, _csv(tmp_path / "x.csv", text), AT)


def test_unknown_table() -> None:
    with pytest.raises(LedgerError, match="unknown table"):
        import_csv(connect(clock=AT), "loans", Path("x.csv"), AT)


def test_cli(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = str(tmp_path / "private" / "ledger.duckdb")
    lines: list[str] = []
    for table, path in _books(tmp_path).items():
        assert main(["--db", db, "import", table, str(path)], AT, lines.append) == 0
    assert json.loads(lines[0]) == {"inserted": 2, "skipped": 0}
    lines.clear()
    assert main(["--db", db, "returns", "--today", "2026-12-09"], AT, lines.append) == 0
    got = json.loads(lines[0])
    assert got["net"] == "-35.50" and got["acquired_on"] == "2026-01-10"
    lines.clear()
    assert main(["--db", db, "returns"], AT, lines.append) == 0  # today from the clock
    assert json.loads(lines[0])["days_held"] == 333
    bad = _csv(tmp_path / "bad.csv", "bid_id,color\nb1,red")
    assert main(["--db", db, "import", "bid", str(bad)], AT, lines.append) == 1
    assert "unknown columns" in capsys.readouterr().err


def test_module_entry_point(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                            capsys: pytest.CaptureFixture[str]) -> None:  # fmt: skip
    db = str(tmp_path / "ledger.duckdb")
    monkeypatch.setattr(sys, "argv", ["equity.ledger", "--db", db, "returns"])
    with pytest.raises(SystemExit) as done:
        runpy.run_module("equity.ledger", run_name="__main__")
    assert done.value.code == 0
    assert capsys.readouterr().out == ""  # an empty ledger has no acquisitions
