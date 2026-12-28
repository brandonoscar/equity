"""One ledger: equity.deal_ledger writes into equity.ledger's file, an old deal ledger is copied
in once with every entry kept and the same totals. Made-up claims only."""

from __future__ import annotations

import datetime as dt
from decimal import Decimal
from pathlib import Path

from equity import deal_ledger
from equity import ledger as L

T = dt.datetime(2026, 12, 1, 12, 0, tzinfo=dt.UTC)


def _old_file(tmp: Path) -> tuple[Path, list[dict[str, object]]]:
    """An old deal_ledger.jsonl written by the tool as it was (one JSON line per entry)."""
    path = tmp / "old" / "deal_ledger.jsonl"
    old = tmp / "scratch.jsonl"  # built with the new tool, then turned into old-format lines
    rows = [
        deal_ledger.add("c1", "paid", "4500", on="2026-01-10", path=old, now=T),
        deal_ledger.add("c1", "spent", "150", on="2026-02-01", category="filing", path=old, now=T),
        deal_ledger.add(
            "c1", "collected", "2500.50", on="2026-06-01", category="garnishment", path=old, now=T
        ),
        deal_ledger.add("c2", "paid", "900", on="2026-03-01", path=old, now=T),
        deal_ledger.add("c2", "spent", "99", on="2026-03-02", path=old, now=T),
    ]
    rows.append(deal_ledger.add("c2", "void", of=str(rows[-1]["id"]), note="typed twice",
                                path=old, now=T))  # fmt: skip
    task = deal_ledger.add(
        "c1",
        "task",
        responsible="TESTOWNER CLERK",
        act="record the abstract",
        due="2027-01-15",
        path=old,
        now=T,
    )
    rows += [task, deal_ledger.add("c1", "done", of=str(task["id"]), proof="recorded 2027-1",
                                   on="2027-01-10", path=old, now=T)]  # fmt: skip
    import json

    path.parent.mkdir(parents=True)
    path.write_text("".join(json.dumps(r, sort_keys=True) + "\n" for r in rows))
    return path, rows


def test_merge_keeps_every_entry_and_the_same_totals(tmp_path: Path) -> None:
    src, rows = _old_file(tmp_path)
    folder = tmp_path / "ledger"
    L.add_event(
        "purchase",
        {"date": "2026-04-01", "amount": "100", "seller": "TESTOWNER SELLER"},
        claim="c9",
        ledger_dir=folder,
        now=T,
    )  # an event entered in the ledger first
    got = L.merge_deal_ledger(src, folder)
    assert got["totals_match"] is True
    assert (got["old_entries"], got["copied"], got["already_here"]) == (8, 8, 0)
    assert got["old_totals"] == {"paid": "5400.00", "spent": "150.00", "collected": "2500.50"}
    # every old entry is in the one ledger, verbatim
    merged = deal_ledger.read(folder / L.EVENTS_FILE)
    assert [m for m in merged if m["claim_uid"] != "c9"] == rows
    assert deal_ledger.summary(merged)[:2] == deal_ledger.summary(rows)
    # a second merge copies nothing; the old file is unchanged
    before = src.read_text()
    assert L.merge_deal_ledger(src, folder)["copied"] == 0
    assert src.read_text() == before
    # the ledger's own metrics count the same money
    book = L.metrics(L.read_jsonl(folder / L.EVENTS_FILE), dt.date(2027, 12, 31))["book"][0]
    assert (book["purchase_price"], book["costs"], book["receipts"]) == (
        "5500.00", "150.00", "2500.50")  # fmt: skip
    # the task and its proof survive, and the CLI agrees
    (t,) = deal_ledger.tasks(merged)
    assert t["completed"] is not None and t["completed"]["proof"] == "recorded 2027-1"
    assert L.main(["--dir", str(folder), "merge-deal-ledger", str(src)]) == 0


def test_deal_ledger_writes_into_the_one_ledger(tmp_path: Path) -> None:
    folder = tmp_path / "ledger"
    path = folder / L.EVENTS_FILE
    paid = deal_ledger.add("c1", "paid", "1000", on="2026-05-01", path=path, now=T)
    L.add_event("receipt", {"date": "2026-07-01", "amount": "300", "source": "levy"},
                claim="c1", ledger_dir=folder, now=T)  # fmt: skip
    events = L.read_jsonl(path)
    assert [e["kind"] for e in events] == ["purchase", "receipt"]
    assert events[0]["deal_entry"] == paid and events[0]["id"] == "ev-000001"
    (s,) = deal_ledger.summary(deal_ledger.read(path))
    assert (s["paid"], s["collected"], s["net"]) == ("1000.00", "300.00", "-700.00")
    # a correction entered in the ledger reads, in the deal ledger, as a void and a new entry
    L.add_event("receipt", {"amount": "350"}, corrects="ev-000002", ledger_dir=folder, now=T)
    (s,) = deal_ledger.summary(deal_ledger.read(path))
    assert s["collected"] == "350.00"
    # a void from the deal ledger withdraws the ledger's line too
    deal_ledger.add("c1", "void", of=str(paid["id"]), path=path, now=T)
    assert [e["kind"] for e in L.effective(L.read_jsonl(path))] == ["receipt"]


def test_recovered_by_grade_and_creditor_type(tmp_path: Path) -> None:
    folder = tmp_path / "ledger"
    for claim, grade, ctype, paid, got in (("c1", "A", "bank", "1000", "1500"),
                                            ("c2", "A", "medical", "500", "0.00"),
                                            ("c3", None, None, "200", "50")):  # fmt: skip
        L.add_event("purchase", {"date": "2026-01-01", "amount": paid, "seller": "TESTOWNER S",
                                 "grade": grade, "creditor_type": ctype},
                    claim=claim, ledger_dir=folder, now=T)  # fmt: skip
        L.add_event("receipt", {"date": "2026-06-01", "amount": got, "source": "payoff"},
                    claim=claim, ledger_dir=folder, now=T)  # fmt: skip
    rows = L.recovered_by(L.read_jsonl(folder / L.EVENTS_FILE), dt.date(2026, 12, 31))
    by = {(r["by"], r["value"]): r for r in rows}
    assert (by[("grade", "A")]["claims"], by[("grade", "A")]["recovered"]) == (2, "1500.00")
    assert by[("grade", "not entered")]["invested"] == "200.00"
    assert by[("creditor_type", "medical")]["recovered"] == "0.00"
    total = sum(Decimal(r["recovered"]) for r in rows if r["by"] == "grade")
    assert total == Decimal("1550.00")
