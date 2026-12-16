"""A person's match decisions (equity.match_review) in the run's append-only decision log
(equity.matching.decisions): recorded with who, when and why, undone by a later row, never
changed, and never in the way of a rule run. Synthetic ids only."""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path
from typing import Any

import duckdb
import pytest

from equity import match_review as mr
from equity.matching import decisions

T0 = dt.datetime(2026, 12, 1, 15, 0, tzinfo=dt.UTC)
DEBTOR, OWNER = "zz.debts:d1", "zz.parcels:o1"

MATCHES = [  # debtor, instrument, owner, parcel, rule, decision
    ("d1", "i1", "o1", "39001-0001", "person_name_zip", "review"),
    ("d1", "i1", "o1", "39001-0002", "person_name_zip", "review"),
    ("d2", "i2", "o2", "39001-0003", "person_name_address", "auto"),
    ("d3", "i3", None, "39001-0004", "person_at_property", "review"),
]


def rule_run(out: Path, matches: list[tuple[Any, ...]] = MATCHES) -> dict[str, int]:
    """What a match run does with its matches: build match_decision and append the log."""
    con = duckdb.connect()
    con.execute("CREATE TABLE debtors AS SELECT DATE '2025-01-15' AS recorded_on")
    con.execute("CREATE TABLE matches (debtor_party_id VARCHAR, instrument_uid VARCHAR, "
                "owner_party_id VARCHAR, parcel_uid VARCHAR, rule_id VARCHAR, "
                "decision VARCHAR, key VARCHAR)")  # fmt: skip
    con.executemany("INSERT INTO matches VALUES (?, ?, ?, ?, ?, ?, 'k')", matches)
    decisions.build(con)
    got = decisions.append_log(con, out)
    con.close()
    return got


def log_rows(out: Path, where: str = "true") -> list[tuple[Any, ...]]:
    con = duckdb.connect()
    con.execute("SET TimeZone = 'UTC'")
    rows = con.execute(f"SELECT * FROM read_parquet('{(out / decisions.LOG).as_posix()}') "
                       f"WHERE {where} ORDER BY decision_id").fetchall()  # fmt: skip
    con.close()
    return rows


@pytest.fixture
def run(tmp_path: Path) -> Path:
    out = tmp_path / "derived" / "zz"
    rule_run(out)
    return out


def test_decide_records_who_when_why_on_every_rule_pair(run: Path) -> None:
    rules_before = log_rows(run)
    rows = mr.decide(run, DEBTOR, OWNER, "rejected", " TESTOWNER  REVIEWER ",
                     "the deed gives another middle name", now=T0)  # fmt: skip
    assert [(json.loads(r["evidence"])["parcel_uid"], r["level"]) for r in rows] == [
        ("39001-0001", "rejected"), ("39001-0002", "rejected")]  # fmt: skip
    r = rows[0]
    assert r["decided_by"] == "TESTOWNER REVIEWER" and r["decided_at"] == T0
    assert r["reason"] == "the deed gives another middle name" and r["superseded_at"] is None
    ev = json.loads(r["evidence"])
    assert ev["action"] == "decide" and ev["instrument_uid"] == "i1"
    assert ev["debtor_ref"] == DEBTOR and ev["owner_ref"] == OWNER and ev["grade"] is None
    assert len(ev["rule_decisions_seen"]) == 1
    # The rule rows are copied unchanged; the person rows are added after them.
    assert log_rows(run, "decided_by LIKE 'rule:%'") == rules_before
    assert len(log_rows(run)) == len(rules_before) + 2
    # one pair only, when named
    one = mr.decide(run, DEBTOR, OWNER, "confirmed", "TESTOWNER REVIEWER", "seen the deed",
                    instrument="i1", parcel="39001-0002", now=T0)  # fmt: skip
    assert len(one) == 1 and json.loads(one[0]["evidence"])["parcel_uid"] == "39001-0002"


def test_undo_appends_a_row_and_the_earlier_decision_stands_again(run: Path) -> None:
    kw = {"instrument": "i1", "parcel": "39001-0001"}
    [first] = mr.decide(run, DEBTOR, OWNER, "confirmed", "TESTOWNER A", "same mailing", now=T0,
                        **kw)  # fmt: skip
    [second] = mr.decide(run, DEBTOR, OWNER, "rejected", "TESTOWNER B", "other middle name",
                         now=T0 + dt.timedelta(hours=1), **kw)  # fmt: skip
    view = mr.review(run, "ZZ", DEBTOR, OWNER, **kw)
    assert view["pairs"][0]["person_decision"]["decision_id"] == second["decision_id"]
    before = log_rows(run)
    u = mr.undo(run, second["decision_id"], "TESTOWNER A", "wrong pair",
                now=T0 + dt.timedelta(hours=2))  # fmt: skip
    ev = json.loads(u["evidence"])
    assert ev == {"action": "undo", "undoes": second["decision_id"], "instrument_uid": "i1",
                  "parcel_uid": "39001-0001", "debtor_ref": DEBTOR, "owner_ref": OWNER}  # fmt: skip
    assert u["level"] == "rejected" and u["superseded_at"] == u["decided_at"]
    # nothing written before is changed or removed
    after = log_rows(run)
    assert [r for r in after if r[0] != u["decision_id"]] == before
    hist = mr.history(run, DEBTOR)
    assert [(h["action"], h["level"], h["in_force"]) for h in hist] == [
        ("decide", "confirmed", True), ("decide", "rejected", False),
        ("undo", "rejected", False)]  # fmt: skip
    assert mr.history(run, by="TESTOWNER B")[0]["decision_id"] == second["decision_id"]
    # undo the first too: no person decision in force on the pair
    mr.undo(run, first["decision_id"], "TESTOWNER A", "not reviewed yet", now=T0)
    view = mr.review(run, "ZZ", DEBTOR, OWNER, **kw)
    assert view["pairs"][0]["person_decision"] is None
    assert len(view["history"]) == 4
    # and decide again: a new row with a new id
    [again] = mr.decide(run, DEBTOR, OWNER, "confirmed", "TESTOWNER A", "same mailing", now=T0,
                        **kw)  # fmt: skip
    assert again["decision_id"] != first["decision_id"]
    assert again["decided_at"] > T0 + dt.timedelta(hours=2)  # after the pair's latest row


def test_undo_refuses_what_it_cannot_withdraw(run: Path) -> None:
    kw = {"instrument": "i1", "parcel": "39001-0001"}
    [first] = mr.decide(run, DEBTOR, OWNER, "confirmed", "TESTOWNER A", "x", now=T0, **kw)
    [second] = mr.decide(run, DEBTOR, OWNER, "rejected", "TESTOWNER A", "y", now=T0, **kw)
    u = mr.undo(run, second["decision_id"], "TESTOWNER A", "z", now=T0)
    rule_id = log_rows(run, "decided_by LIKE 'rule:%'")[0][0]
    for did, msg in ((rule_id, "rule's decision"), (u["decision_id"], "undo is not undone"),
                     (second["decision_id"], "not the decision in force"),
                     ("nope", "no decision nope")):  # fmt: skip
        with pytest.raises(ValueError, match=msg):
            mr.undo(run, did, "TESTOWNER A", "why")
    with pytest.raises(ValueError, match="reason"):
        mr.undo(run, first["decision_id"], "TESTOWNER A", "  ")


def test_same_clock_time_still_orders_the_pair(run: Path) -> None:
    kw = {"instrument": "i1", "parcel": "39001-0001"}
    [a] = mr.decide(run, DEBTOR, OWNER, "likely", "TESTOWNER A", "x", now=T0, **kw)
    [b] = mr.decide(run, DEBTOR, OWNER, "likely", "TESTOWNER A", "x", now=T0, **kw)
    assert b["decided_at"] == a["decided_at"] + dt.timedelta(microseconds=1)
    assert a["decision_id"] != b["decision_id"]
    view = mr.review(run, "ZZ", DEBTOR, OWNER, **kw)
    assert view["pairs"][0]["person_decision"]["decision_id"] == b["decision_id"]


@pytest.mark.parametrize(("kwargs", "msg"), [
    ({"by": "rule:person_name_zip@1"}, "--by"),
    ({"by": "  "}, "--by"),
    ({"by": "X" * 81}, "--by"),
    ({"reason": ""}, "--reason"),
    ({"level": "maybe"}, "level must be one of"),
    ({"debtor_ref": "d1"}, "not a source_id:party_id ref"),
    ({"owner_ref": None}, "name the owner"),
    ({"debtor_ref": "zz.debts:d9"}, "no rule decision in this run"),
    ({"instrument": "i9", "parcel": "39001-0001"}, "search index is needed"),
])  # fmt: skip
def test_decide_refuses_incomplete_input(run: Path, kwargs: dict[str, Any], msg: str) -> None:
    args: dict[str, Any] = {"debtor_ref": DEBTOR, "owner_ref": OWNER, "level": "rejected",
                            "by": "TESTOWNER A", "reason": "x"} | kwargs  # fmt: skip
    extra = {k: args.pop(k) for k in ("instrument", "parcel") if k in args}
    with pytest.raises(ValueError, match=msg):
        mr.decide(run, args["debtor_ref"], args["owner_ref"], args["level"], args["by"],
                  args["reason"], **extra)  # fmt: skip
    assert log_rows(run, "decided_by NOT LIKE 'rule:%'") == []


def test_a_lot_with_no_named_owner_is_decided_by_parcel(run: Path) -> None:
    [row] = mr.decide(run, "zz.debts:d3", None, "rejected", "TESTOWNER A",
                      "the debtor rents there", parcel="39001-0004", now=T0)  # fmt: skip
    assert (row["right_kind"], row["right_id"]) == ("parcel", "39001-0004")
    view = mr.review(run, "ZZ", "zz.debts:d3", None, parcel="39001-0004")
    assert view["owner"] is None and view["right"] == {"kind": "parcel", "id": "39001-0004"}
    assert view["pairs"][0]["rule_decisions"][0]["rule_id"] == "person_at_property"
    assert view["pairs"][0]["person_decision"]["level"] == "rejected"
    assert "parcel 39001-0004" in mr.render(view)


def test_a_later_rule_run_keeps_person_rows_and_counts_only_decisions_in_force(
    tmp_path: Path,
) -> None:
    plain, reviewed = tmp_path / "plain", tmp_path / "reviewed"
    first = rule_run(plain)
    assert rule_run(reviewed) == first
    rows = mr.decide(reviewed, DEBTOR, OWNER, "rejected", "TESTOWNER A", "x", now=T0)
    again = rule_run(reviewed)
    assert again == {**rule_run(plain), "log_rows": first["log_rows"] + 2,
                     "under_person_decision": 2}  # fmt: skip
    # The rule rows are the same, value for value, with or without a person's rows.
    rule = "decided_by LIKE 'rule:%'"
    assert log_rows(reviewed, rule) == log_rows(plain, rule)
    # A rule run drops a pair: its rule row is superseded, the person's row stays as written.
    person = log_rows(reviewed, "decided_by NOT LIKE 'rule:%'")
    rule_run(reviewed, MATCHES[1:])
    rule_run(plain, MATCHES[1:])
    assert log_rows(reviewed, "decided_by NOT LIKE 'rule:%'") == person
    assert log_rows(reviewed, rule) == log_rows(plain, rule)
    # Undone, a decision no longer counts.
    mr.undo(reviewed, rows[1]["decision_id"], "TESTOWNER A", "y", now=T0)
    assert rule_run(reviewed, MATCHES[1:])["under_person_decision"] == 0


def test_append_rows_refuses_rows_it_does_not_own(run: Path) -> None:
    [row] = mr.decide(run, DEBTOR, OWNER, "likely", "TESTOWNER A", "x", instrument="i1",
                      parcel="39001-0001", now=T0)  # fmt: skip
    assert decisions.append_rows(run, []) == 0
    with pytest.raises(ValueError, match="already in the log"):
        decisions.append_rows(run, [row])
    with pytest.raises(ValueError, match=r"not 'rule:\.\.\.'"):
        decisions.append_rows(run, [{**row, "decision_id": "x", "decided_by": "rule:r@1"}])
    with pytest.raises(ValueError, match="exactly the columns"):
        decisions.append_rows(run, [{"decision_id": "x"}])


def test_a_run_without_a_log_gets_one_in_the_log_shape(tmp_path: Path) -> None:
    out = tmp_path / "zz"
    con = duckdb.connect()
    assert decisions.read_log(con, out) is False
    con.close()
    row = {"decision_id": "p1", "left_kind": "party", "left_id": "d1", "right_kind": "party",
           "right_id": "o1", "level": "possible",
           "evidence": json.dumps({"instrument_uid": "i1", "parcel_uid": "39001-0001"}),
           "decided_by": "TESTOWNER A", "decided_at": T0, "reason": "x",
           "superseded_at": None}  # fmt: skip
    assert decisions.append_rows(out, [row]) == 1
    got = rule_run(out)  # a rule run then reads it like any log
    assert got["log_rows"] == 5 and got["under_person_decision"] == 1


def test_cli_decide_undo_history_and_show_without_index(
    run: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    derived = ["--derived", str(run.parent), "--run", "zz",
               "--index", str(run.parent / "absent.duckdb")]  # fmt: skip
    pair = ["--debtor", DEBTOR, "--owner", OWNER, "--instrument", "i1", "--parcel", "39001-0001"]
    assert mr.main(["decide", *derived, *pair, "--level", "possible", "--by", "TESTOWNER A",
                    "--reason", "name only"]) == 0  # fmt: skip
    row = json.loads(capsys.readouterr().out)
    assert row["level"] == "possible" and row["evidence"]["action"] == "decide"
    assert mr.main(["history", *derived]) == 0
    assert json.loads(capsys.readouterr().out)["decision_id"] == row["decision_id"]
    assert mr.main(["show", *derived, *pair]) == 0
    text = capsys.readouterr().out
    assert "no search index" in text and "person decision in force: possible" in text
    assert "never lift or lower a grade or a level" in text
    assert mr.main(["show", *derived, *pair, "--json"]) == 0
    view = json.loads(capsys.readouterr().out)
    assert view["pairs"][0]["rule_decisions"][0]["level"] == "likely"
    assert mr.main(["undo", *derived, "--decision", row["decision_id"], "--by", "TESTOWNER A",
                    "--reason", "wrong pair"]) == 0  # fmt: skip
    assert json.loads(capsys.readouterr().out)["evidence"]["undoes"] == row["decision_id"]
    assert mr.main(["show", "--derived", str(run.parent), "--run", "qq", *pair]) == 1
    assert "no run folder" in capsys.readouterr().err
    with pytest.raises(SystemExit):  # --by is required: never taken from git or the environment
        mr.main(["decide", *derived, *pair, "--level", "rejected", "--reason", "x"])


def test_show_carries_the_review_queue_label(run: Path) -> None:
    con = duckdb.connect()
    con.execute(f"""COPY (SELECT 'd1' AS debtor_party_id, 'i1' AS instrument_uid,
                    'o1' AS owner_party_id, '39001-0001' AS parcel_uid,
                    'different' AS category, 2 AS owners_with_name_in_zip)
                    TO '{(run / "review_queue.parquet").as_posix()}' (FORMAT PARQUET)""")
    con.close()
    view = mr.review(run, "ZZ", DEBTOR, OWNER)
    labels = [p["review_queue"] for p in view["pairs"]]
    assert labels == [{"category": "different", "owners_with_name_in_zip": 2}, None]
    assert "review queue: different, owners with the name in the ZIP 2" in mr.render(view)
