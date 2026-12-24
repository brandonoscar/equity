"""equity.deal_ledger: the private, append-only deal ledger (pseudonymous claim ids)."""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

import duckdb
import pytest

from equity import deal_ledger

T = dt.datetime(2026, 12, 15, 12, 0, tzinfo=dt.UTC)


def test_entries_only_append_and_a_void_cancels_one(tmp_path: Path) -> None:
    path = tmp_path / "ledger.jsonl"
    paid = deal_ledger.add("c1", "paid", "4,500", on="2026-12-01", category="purchase",
                           path=path, now=T)  # fmt: skip
    assert (paid["amount"], paid["on"], len(paid["id"])) == ("4500.00", "2026-12-01", 12)
    wrong = deal_ledger.add("c1", "spent", "$350.5", note="filing", path=path, now=T)
    assert (wrong["amount"], wrong["on"]) == ("350.50", "2026-12-15")  # today by default
    void = deal_ledger.add("c1", "void", of=wrong["id"], note="wrong claim", path=path, now=T)
    assert void["of"] == wrong["id"] and "amount" not in void
    deal_ledger.add("c1", "spent", "35.05", path=path, now=T)
    deal_ledger.add("c1", "collected", "12000", on="2027-03-01", path=path, now=T)
    deal_ledger.add("c2", "paid", "100", path=path, now=T)
    before = path.read_text().splitlines()
    assert len(before) == 6
    rows = deal_ledger.summary(deal_ledger.read(path))
    assert rows[0] == {"claim_uid": "c1", "entries": 3, "first_on": "2026-12-01",
                       "last_on": "2027-03-01", "paid": "4500.00", "spent": "35.05",
                       "collected": "12000.00", "net": "7464.95"}  # fmt: skip
    assert rows[1]["net"] == "-100.00"
    faces = {"c1": deal_ledger.Decimal("100000")}
    with_face = deal_ledger.summary(deal_ledger.read(path), faces)
    assert (with_face[0]["face"], with_face[0]["paid_cents"], with_face[0]["collected_cents"]) == (
        "100000.00", "4.50", "12.00")  # fmt: skip
    assert "face" not in with_face[1]
    # Nothing rewrote an earlier line.
    assert path.read_text().splitlines()[:6] == before


@pytest.mark.parametrize(("args", "error"), [
    (("", "paid", "1"), "needs a claim"),
    (("c1", "owed", "1"), "kind is one of"),
    (("c1", "paid", None), "needs an amount"),
    (("c1", "paid", "abc"), "not an amount"),
    (("c1", "paid", "-5"), "positive"),
    (("c1", "paid", "1.005"), "two decimals"),
    (("c1", "paid", "NaN"), "positive"),
    (("c1", "void", "1"), "has no amount"),
    (("c1", "void", None), "no entry"),
])  # fmt: skip
def test_bad_entries_are_refused(tmp_path: Path, args: tuple[str, str, str | None],
                                 error: str) -> None:  # fmt: skip
    with pytest.raises(ValueError, match=error):
        deal_ledger.add(*args, path=tmp_path / "l.jsonl")
    assert not (tmp_path / "l.jsonl").exists()


def test_a_void_names_one_live_entry_of_the_same_claim(tmp_path: Path) -> None:
    path = tmp_path / "l.jsonl"
    e = deal_ledger.add("c1", "paid", "10", path=path, now=T)
    with pytest.raises(ValueError, match="only a void"):
        deal_ledger.add("c1", "paid", "10", of=e["id"], path=path)
    with pytest.raises(ValueError, match="another claim"):
        deal_ledger.add("c2", "void", of=e["id"], path=path)
    v = deal_ledger.add("c1", "void", of=e["id"], path=path, now=T)
    with pytest.raises(ValueError, match="already void"):
        deal_ledger.add("c1", "void", of=e["id"], path=path)
    with pytest.raises(ValueError, match="is a void"):
        deal_ledger.add("c1", "void", of=v["id"], path=path)
    assert deal_ledger.summary(deal_ledger.read(path)) == []


def test_cli_with_the_runs_claim_amounts(tmp_path: Path, capsys: pytest.CaptureFixture[str]
                                         ) -> None:  # fmt: skip
    ledger = tmp_path / "l.jsonl"
    (tmp_path / "zz").mkdir()
    duckdb.connect().execute(
        f"COPY (SELECT * FROM (VALUES ('c1', 50000.00), ('c2', NULL)) t(claim_uid, amount)) "
        f"TO '{(tmp_path / 'zz' / 'claims.parquet').as_posix()}' (FORMAT PARQUET)")  # fmt: skip
    base = ["--ledger", str(ledger)]
    assert deal_ledger.main(["add", "--claim", "c1", "--kind", "paid", "--amount", "2500",
                             "--on", "2026-12-02", *base]) == 0  # fmt: skip
    assert deal_ledger.main(["add", "--claim", "c2", "--kind", "spent", "--amount", "40",
                             *base]) == 0  # fmt: skip
    capsys.readouterr()
    assert deal_ledger.main(["summary", "--run", "ZZ", "--derived", str(tmp_path), *base]) == 0
    out = [json.loads(x) for x in capsys.readouterr().out.splitlines()]
    assert (out[0]["paid_cents"], "face" in out[1]) == ("5.00", False)
    assert deal_ledger.main(["list", "--claim", "c2", *base]) == 0
    assert [json.loads(x)["kind"] for x in capsys.readouterr().out.splitlines()] == ["spent"]
    assert deal_ledger.main(["summary", "--run", "QQ", "--derived", str(tmp_path), *base]) == 1
    assert deal_ledger.main(["add", "--claim", "c1", "--kind", "paid", "--amount", "1",
                             "--on", "not a date", *base]) == 1  # fmt: skip
    assert deal_ledger.read(tmp_path / "missing.jsonl") == []


def test_tasks_name_who_and_what_and_done_carries_the_proof(tmp_path: Path) -> None:
    path = tmp_path / "ledger.jsonl"
    deal_ledger.add("c1", "paid", "1000", path=path, now=T)
    t1 = deal_ledger.add("c1", "task", responsible="TESTOWNER AGENT ONE",
                         act="record the abstract", due="2027-01-15", path=path, now=T)  # fmt: skip
    assert (t1["responsible"], t1["act"], t1["due"]) == (
        "TESTOWNER AGENT ONE", "record the abstract", "2027-01-15")  # fmt: skip
    assert "amount" not in t1 and "on" not in t1
    t2 = deal_ledger.add("c1", "task", responsible="TESTOWNER AGENT TWO", act="serve the writ",
                         path=path, now=T)  # fmt: skip
    t3 = deal_ledger.add("c2", "task", responsible="TESTOWNER AGENT ONE", act="call",
                         path=path, now=T)  # fmt: skip
    for bad, error in (
        ({"kind": "done", "of": t1["id"]}, "needs proof"),
        ({"kind": "done", "of": t3["id"], "proof": "x"}, "no task"),  # another claim's task
        ({"kind": "done", "of": "nope", "proof": "x"}, "no task"),
        ({"kind": "task", "act": "no one"}, "responsible person and an act"),
        (
            {"kind": "task", "responsible": "TESTOWNER AGENT ONE", "act": "x", "amount": "5"},
            "no amount",
        ),
        ({"kind": "paid", "amount": "5", "responsible": "TESTOWNER AGENT ONE"}, "only a task"),
        ({"kind": "paid", "amount": "5", "proof": "x"}, "only a done"),
    ):
        with pytest.raises(ValueError, match=error):
            deal_ledger.add("c1", path=path, now=T, **bad)
    done = deal_ledger.add("c1", "done", of=t1["id"], proof="recorded as 2027-000123",
                           on="2027-01-10", path=path, now=T)  # fmt: skip
    assert (done["of"], done["proof"], done["on"]) == (t1["id"], "recorded as 2027-000123",
                                                       "2027-01-10")  # fmt: skip
    with pytest.raises(ValueError, match="already done"):
        deal_ledger.add("c1", "done", of=t1["id"], proof="again", path=path, now=T)
    deal_ledger.add("c1", "void", of=t2["id"], note="not needed", path=path, now=T)
    with pytest.raises(ValueError, match="void"):
        deal_ledger.add("c1", "done", of=t2["id"], proof="x", path=path, now=T)
    entries = deal_ledger.read(path)
    listed = deal_ledger.tasks(entries)
    assert [(t["id"], t["completed"] and t["completed"]["proof"]) for t in listed] == [
        (t1["id"], "recorded as 2027-000123"), (t3["id"], None)]  # fmt: skip
    assert [t["id"] for t in deal_ledger.tasks(entries, open_only=True)] == [t3["id"]]
    # tasks are not money: the summary is the paid entry alone
    assert deal_ledger.summary(entries) == [
        {"claim_uid": "c1", "entries": 1, "first_on": "2026-12-15", "last_on": "2026-12-15",
         "paid": "1000.00", "spent": "0.00", "collected": "0.00", "net": "-1000.00"}]  # fmt: skip
