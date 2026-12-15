"""equity.ledger over a synthetic ledger in tmp_path (TESTOWNER names, made-up amounts)."""

from __future__ import annotations

import csv
import datetime as dt
import json
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from equity import ledger

NOW = dt.datetime(2026, 12, 1, 12, 0, tzinfo=dt.UTC)
AS_OF = dt.date(2026, 12, 31)


def _add(
    d: Path, kind: str, claim: str | None = None, corrects: str | None = None, **fields: Any
) -> dict[str, Any]:
    return ledger.add_event(kind, fields, claim=claim, corrects=corrects, ledger_dir=d, now=NOW)


def _book(d: Path) -> None:
    """Two bought claims in different quarters, states and sellers, plus one passed deal."""
    _add(
        d,
        "purchase",
        "C1",
        date="2025-01-15",
        amount="1,000",
        seller="TESTSELLER A",
        rights="judgment,assignment",
        debtor="TESTOWNER ALPHA",
        state="oh",
        ref="oh.test.judgments:J1",
    )
    _add(d, "cost", "C1", date="2025-02-01", amount="100", category="filing")
    _add(d, "receipt", "C1", date="2025-07-15", amount="600", source="garnishment")
    _add(d, "receipt", "C1", date="2026-01-15", amount="$700.00", source="payoff")
    _add(d, "remittance", "C1", date="2026-01-20", amount="100", payee="TESTCOUNSEL")
    _add(
        d,
        "purchase",
        "C2",
        date="2026-04-01",
        amount="3000",
        seller="TESTSELLER B",
        rights="judgment,lien",
        debtor="TESTOWNER BETA",
        state="NJ",
        ref="case:TEST-2",
    )
    _add(d, "mark", "C2", date="2026-06-30", amount="2500")
    _add(d, "mark", "C2", date="2026-11-30", amount="3500", note="owner's view")
    _add(d, "deal", "C3", date="2026-05-01", status="passed", reason="debtor in bankruptcy")


def test_xirr_matches_known_answers() -> None:
    d0 = dt.date(2025, 1, 1)
    assert ledger.xirr(
        [(d0, Decimal(-1000)), (d0 + dt.timedelta(days=365), Decimal(1100))]
    ) == pytest.approx(0.10, abs=1e-6)
    # The worked example of the spreadsheet XIRR function: 37.34%.
    flows = [
        (dt.date(2008, 1, 1), Decimal(-10000)),
        (dt.date(2008, 3, 1), Decimal(2750)),
        (dt.date(2008, 10, 30), Decimal(4250)),
        (dt.date(2009, 2, 15), Decimal(3250)),
        (dt.date(2009, 4, 1), Decimal(2750)),
    ]
    assert ledger.xirr(flows) == pytest.approx(0.373363, abs=1e-5)
    assert ledger.xirr(list(reversed(flows))) == ledger.xirr(flows)  # order does not matter
    # A near-total loss is still a rate; flows all one way have none.
    assert ledger.xirr([(d0, Decimal(-1000)), (dt.date(2026, 1, 1), Decimal(1))]) < -0.9  # type: ignore[operator]
    assert ledger.xirr([(d0, Decimal(-1000))]) is None
    assert ledger.xirr([(d0, Decimal(-1000)), (d0, Decimal(500))]) is None
    assert ledger.xirr([(d0, Decimal(-1000)), (d0, Decimal(1000))]) is not None


def test_events_append_and_corrections_replace_without_editing(tmp_path: Path) -> None:
    _book(tmp_path)
    path = tmp_path / ledger.EVENTS_FILE
    before = path.read_text()
    # Correct the second receipt's amount: the other fields carry over.
    fix = _add(tmp_path, "receipt", corrects="ev-000004", amount="650")
    assert (fix["id"], fix["claim"], fix["date"], fix["source"], fix["amount"]) == (
        "ev-000010",
        "C1",
        "2026-01-15",
        "payoff",
        "650.00",
    )
    gone = _add(tmp_path, "void", corrects="ev-000002", note="entered twice")
    after = path.read_text()
    assert after.startswith(before) and len(after.splitlines()) == 11  # append-only
    events = ledger.read_jsonl(path)
    live = {e["id"] for e in ledger.effective(events)}
    assert {"ev-000004", "ev-000002", gone["id"]}.isdisjoint(live) and "ev-000010" in live
    rows = ledger.list_events(events, claim="C1", include_replaced=True)
    assert [(r["id"], r["status"]) for r in rows][:2] == [
        ("ev-000001", "counts"),
        ("ev-000002", "replaced"),
    ]
    assert [r["id"] for r in ledger.list_events(events, kind="receipt")] == [
        "ev-000003",
        "ev-000010",
    ]
    first = rows[0]
    assert (
        first["ref"] == "oh.test.judgments:J1" and "rights=judgment,assignment" in first["detail"]
    )
    assert "state=OH" in first["detail"]
    mark = next(e for e in events if e["kind"] == "mark")
    assert mark["basis"] == "owner_mark"
    # Rules a correction must follow.
    with pytest.raises(ValueError, match="already corrected"):
        _add(tmp_path, "receipt", corrects="ev-000004", amount="1")
    with pytest.raises(ValueError, match="keeps the kind"):
        _add(tmp_path, "cost", corrects="ev-000003", amount="1")
    with pytest.raises(ValueError, match="is a void"):
        _add(tmp_path, "void", corrects=gone["id"])
    with pytest.raises(ValueError, match="belongs to claim C1"):
        _add(tmp_path, "receipt", "C2", corrects="ev-000003", amount="1")
    with pytest.raises(ValueError, match="no event"):
        _add(tmp_path, "receipt", corrects="ev-999999", amount="1")
    assert len(path.read_text().splitlines()) == 11  # refused events write nothing


@pytest.mark.parametrize(
    ("kind", "claim", "fields", "message"),
    [
        ("receipt", "C1", {"date": "2026-01-01", "amount": "5"}, "needs source"),
        ("receipt", None, {"date": "2026-01-01", "amount": "5", "source": "x"}, "needs a claim"),
        ("receipt", "C1", {"date": "01/02/2026", "amount": "5", "source": "x"}, "not a date"),
        ("receipt", "C1", {"date": "2026-01-01", "amount": "-5", "source": "x"}, "zero or more"),
        ("receipt", "C1", {"date": "2026-01-01", "amount": "five", "source": "x"}, "not an amount"),
        ("receipt", "C1", {"date": "2026-01-01", "amount": "5", "seller": "x"}, "takes no seller"),
        (
            "purchase",
            "C1",
            {"date": "2026-01-01", "amount": "5", "seller": "x", "rights": "judgment,mortgage"},
            "rights are",
        ),
        (
            "purchase",
            "C1",
            {"date": "2026-01-01", "amount": "5", "seller": "x", "state": "Ohio"},
            "2-letter",
        ),
        ("deal", "C1", {"date": "2026-01-01", "status": "maybe"}, "not one of"),
        ("due", "C1", {"due_on": "2030-01-01", "action": "extend"}, "not one of"),
        ("void", "C1", {}, "names the event"),
        ("refund", "C1", {}, "unknown kind"),
    ],
)
def test_events_are_validated(
    tmp_path: Path, kind: str, claim: str | None, fields: dict[str, str], message: str
) -> None:
    with pytest.raises(ValueError, match=message):
        _add(tmp_path, kind, claim, **fields)
    assert not (tmp_path / ledger.EVENTS_FILE).exists()


def test_metrics_from_the_ledger_only(tmp_path: Path) -> None:
    _book(tmp_path)
    events = ledger.read_jsonl(tmp_path / ledger.EVENTS_FILE)
    m = ledger.metrics(events, AS_OF)
    c1, c2 = m["claims"]
    assert (c1["claim"], c1["invested"], c1["net_cash"], c1["profit"]) == (
        "C1",
        "1100.00",
        "1200.00",
        "100.00",
    )
    assert c1["moic"] == pytest.approx(1200 / 1100, abs=1e-4)
    assert (c1["first_cash_on"], c1["days_to_first_cash"]) == ("2025-07-15", 181)
    # Trailing 12 months to 2026-12-31: the payoff (700) less the remittance (100).
    assert c1["cash_on_cash_12m"] == pytest.approx(600 / 1100, abs=1e-4)
    flows = [
        (dt.date(2025, 1, 15), Decimal(-1000)),
        (dt.date(2025, 2, 1), Decimal(-100)),
        (dt.date(2025, 7, 15), Decimal(600)),
        (dt.date(2026, 1, 15), Decimal(700)),
        (dt.date(2026, 1, 20), Decimal(-100)),
    ]
    assert c1["xirr"] == ledger.xirr(flows) and c1["xirr"] > 0
    assert (c1["owner_mark"], c1["moic_with_owner_mark"], c1["rights"]) == (
        None,
        None,
        "judgment,assignment",
    )
    # C2: no cash yet, so no rate on cash; the owner's latest mark (3500) is labelled.
    assert (c2["moic"], c2["xirr"], c2["days_to_first_cash"]) == (0.0, None, None)
    assert (c2["owner_mark"], c2["owner_mark_on"]) == ("3500.00", "2026-11-30")
    assert c2["moic_with_owner_mark"] == pytest.approx(3500 / 3000, abs=1e-4)
    assert c2["xirr_with_owner_mark"] > 0
    assert all("hurdle" not in k for row in m["claims"] + m["book"] + m["cohorts"] for k in row)
    (book,) = m["book"]
    assert (book["claims"], book["invested"], book["net_cash"]) == (2, "4100.00", "1200.00")
    assert book["owner_mark"] == "3500.00"
    # C3 was only a deal: no money, no row.
    shares = {(r["by"], r["value"]): r["share_of_invested"] for r in m["concentration"]}
    assert shares == {
        ("debtor", "TESTOWNER BETA"): pytest.approx(3000 / 4100, abs=1e-4),
        ("debtor", "TESTOWNER ALPHA"): pytest.approx(1100 / 4100, abs=1e-4),
        ("state", "NJ"): pytest.approx(3000 / 4100, abs=1e-4),
        ("state", "OH"): pytest.approx(1100 / 4100, abs=1e-4),
        ("seller", "TESTSELLER B"): pytest.approx(3000 / 4100, abs=1e-4),
        ("seller", "TESTSELLER A"): pytest.approx(1100 / 4100, abs=1e-4),
    }
    assert [r["value"] for r in m["concentration"][:2]] == ["TESTOWNER BETA", "TESTOWNER ALPHA"]
    assert [(r["cohort"], r["claims"], r["invested"]) for r in m["cohorts"]] == [
        ("2025Q1", 1, "1100.00"),
        ("2026Q2", 1, "3000.00"),
    ]
    # As of an earlier date, later events do not count.
    early = ledger.metrics(events, dt.date(2025, 6, 30))
    assert [c["claim"] for c in early["claims"]] == ["C1"]
    assert (early["claims"][0]["net_cash"], early["claims"][0]["first_cash_on"]) == ("0.00", None)
    # A hurdle rate, when the owner sets one, is reported beside the rate.
    hurdled = ledger.metrics(events, AS_OF, hurdle=0.15)
    h1, h2 = hurdled["claims"]
    assert h1["xirr_minus_hurdle"] == pytest.approx(c1["xirr"] - 0.15, abs=1e-6)
    assert (h2["hurdle_rate"], h2["xirr_minus_hurdle"]) == (0.15, None)


def test_concentration_and_cohorts_with_missing_facts(tmp_path: Path) -> None:
    _add(tmp_path, "cost", "C9", date="2026-02-01", amount="50", category="research")
    m = ledger.metrics(ledger.read_jsonl(tmp_path / ledger.EVENTS_FILE), AS_OF)
    assert {r["value"] for r in m["concentration"]} == {"(not entered)"}
    assert [r["cohort"] for r in m["cohorts"]] == ["(no purchase)"]
    assert m["claims"][0]["moic"] == 0.0


def test_due_lists_what_the_owner_entered_soonest_first(tmp_path: Path) -> None:
    _add(
        tmp_path, "due", "C2", due_on="2031-04-01", action="renewal", proof="https://example.test/2"
    )
    _add(
        tmp_path,
        "due",
        "C1",
        due_on="2030-01-15",
        action="re-recording",
        proof="docs/test-proof.pdf",
        ref="oh.test.judgments:J1",
    )
    old = _add(tmp_path, "due", "C1", due_on="2027-01-15", action="revival")
    _add(tmp_path, "due", corrects=old["id"], done_on="2026-11-30")
    events = ledger.read_jsonl(tmp_path / ledger.EVENTS_FILE)
    today = dt.date(2026, 12, 15)
    rows = ledger.due_items(events, today=today)
    assert [(r["due_on"], r["claim"], r["action"]) for r in rows] == [
        ("2030-01-15", "C1", "re-recording"),
        ("2031-04-01", "C2", "renewal"),
    ]
    assert rows[0]["days_left"] == (dt.date(2030, 1, 15) - today).days
    assert rows[0]["proof"] == "docs/test-proof.pdf"
    every = ledger.due_items(events, include_done=True, today=today)
    assert every[0]["due_on"] == "2027-01-15" and every[0]["done_on"] == "2026-11-30"
    assert len(ledger.due_items(events, until=dt.date(2030, 12, 31), today=today)) == 1
    assert len(ledger.due_items(events, claim="C2", today=today)) == 1


def _tape(tmp_path: Path) -> tuple[Path, dict[str, Any]]:
    tape = tmp_path / "tape.csv"
    tape.write_text(
        "Case No,Debtor,ST,Balance,Ask,Judgment Date,Notes\n"
        'case:TEST-2,TESTOWNER BETA,nj,"$12,500.00",3000,03/15/2019,x\n'
        "TEST-9,TESTOWNER GAMMA,OH,800,,,\n"
        "oh.test.judgments:J1,TESTOWNER ALPHA,OH,400,100,01/02/2018,y\n"
    )
    mapping = tmp_path / "map.yaml"
    mapping.write_text(
        "columns:\n  claim_ref: Case No\n  debtor: Debtor\n  state: ST\n"
        "  balance: Balance\n  price: Ask\n  judgment_date: Judgment Date\n"
        "date_format: '%m/%d/%Y'\n"
    )
    return tape, ledger.load_mapping(mapping)


def test_tape_import_is_private_append_only_and_compares(tmp_path: Path) -> None:
    _book(tmp_path)
    tape, mapping = _tape(tmp_path)
    got = ledger.import_tape(tape, mapping, "seller_b", tmp_path, now=NOW)
    assert got == {"import_id": "tape-0001", "tape": "seller_b", "rows": 3, "file": "tape.csv"}
    rows = ledger.read_jsonl(tmp_path / ledger.TAPES_FILE)
    assert rows[0]["fields"] == {
        "claim_ref": "case:TEST-2",
        "debtor": "TESTOWNER BETA",
        "state": "NJ",
        "balance": "12500.00",
        "price": "3000.00",
        "judgment_date": "2019-03-15",
    }
    assert rows[0]["unmapped"] == {"Notes": "x"} and rows[1]["fields"]["price"] is None
    with pytest.raises(ValueError, match="already imported"):
        ledger.import_tape(tape, mapping, "seller_b", tmp_path)
    events = ledger.read_jsonl(tmp_path / ledger.EVENTS_FILE)
    cmp = ledger.compare_tape("seller_b", events, rows, AS_OF)
    assert [(r["tape_claim_ref"], r["match_on"], r["ledger_claim"]) for r in cmp] == [
        ("case:TEST-2", "ref", "C2"),
        ("TEST-9", "none", None),
        ("oh.test.judgments:J1", "ref", "C1"),
    ]
    assert (cmp[0]["tape_price"], cmp[0]["ledger_purchase_price"], cmp[0]["ledger_owner_mark"]) == (
        "3000.00",
        "3000.00",
        "3500.00",
    )
    with pytest.raises(ValueError, match="no tape"):
        ledger.compare_tape("nope", events, rows, AS_OF)


def test_tape_mapping_and_rows_are_checked(tmp_path: Path) -> None:
    tape, mapping = _tape(tmp_path)
    bad = tmp_path / "bad.yaml"
    bad.write_text("columns:\n  borrower_ssn: SSN\n")
    with pytest.raises(ValueError, match="unknown tape fields"):
        ledger.load_mapping(bad)
    bad.write_text("nothing: here\n")
    with pytest.raises(ValueError, match="needs a `columns`"):
        ledger.load_mapping(bad)
    bad.write_text("columns: {claim_ref: Case No}\ndate_format: 5\n")
    with pytest.raises(ValueError, match="date_format"):
        ledger.load_mapping(bad)
    with pytest.raises(ValueError, match="no column Missing"):
        ledger.import_tape(
            tape, {"columns": {"claim": "Missing"}, "date_format": None}, "t", tmp_path
        )
    with pytest.raises(ValueError, match="row 1, column Judgment Date"):
        ledger.import_tape(tape, {**mapping, "date_format": None}, "t", tmp_path)
    with pytest.raises(ValueError, match="needs a label"):
        ledger.import_tape(tape, mapping, " ", tmp_path)
    assert not (tmp_path / ledger.TAPES_FILE).exists()


def test_settings_hurdle_is_optional_and_checked(tmp_path: Path) -> None:
    path = tmp_path / "ledger.yaml"
    assert ledger.load_settings(path) == {}
    path.write_text("hurdle_rate: 0.12\n")
    assert ledger.load_settings(path)["hurdle_rate"] == 0.12
    path.write_text("hurdle_rate: twelve\n")
    with pytest.raises(ValueError, match="must be a number"):
        ledger.load_settings(path)
    path.write_text("- a list\n")
    with pytest.raises(ValueError, match="must be a mapping"):
        ledger.load_settings(path)


def _csv(path: Path) -> list[dict[str, str]]:
    with path.open() as f:
        return list(csv.DictReader(f))


def test_cli_reads_and_writes_only_its_folder(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    d = tmp_path / "ledger"
    base = ["--dir", str(d)]
    assert (
        ledger.main(
            [
                *base,
                "add",
                "purchase",
                "--claim",
                "C1",
                "--date",
                "2026-01-15",
                "--amount",
                "1000",
                "--seller",
                "TESTSELLER A",
                "--rights",
                "judgment",
                "--ref",
                "case:TEST-1",
            ]
        )
        == 0
    )
    assert json.loads(capsys.readouterr().out)["id"] == "ev-000001"
    assert (
        ledger.main(
            [
                *base,
                "add",
                "receipt",
                "--claim",
                "C1",
                "--date",
                "2026-07-15",
                "--amount",
                "1500",
                "--source",
                "payoff",
            ]
        )
        == 0
    )
    assert (
        ledger.main(
            [
                *base,
                "add",
                "due",
                "--claim",
                "C1",
                "--due-on",
                "2031-01-15",
                "--action",
                "renewal",
                "--proof",
                "https://example.test/p",
            ]
        )
        == 0
    )
    assert ledger.main([*base, "add", "receipt", "--claim", "C1", "--date", "2026-07-15"]) == 1
    assert "needs amount" in capsys.readouterr().err
    assert ledger.main([*base, "list", "--csv", str(d / "reports" / "events.csv")]) == 0
    out = capsys.readouterr().out
    assert "ev-000001" in out and "case:TEST-1" in out
    assert [r["id"] for r in _csv(d / "reports" / "events.csv")] == [
        "ev-000001",
        "ev-000002",
        "ev-000003",
    ]
    assert ledger.main([*base, "due", "--until", "2031-12-31"]) == 0
    assert "renewal" in capsys.readouterr().out
    assert ledger.main([*base, "due", "--until", "2030-12-31"]) == 0
    assert "(none)" in capsys.readouterr().out
    settings = tmp_path / "ledger.yaml"
    assert (
        ledger.main([*base, "metrics", "--as-of", "2026-12-31", "--settings", str(settings)]) == 0
    )
    claims = _csv(d / "reports" / "claims_2026-12-31.csv")
    assert (claims[0]["moic"], claims[0]["days_to_first_cash"]) == ("1.5", "181")
    assert "xirr_minus_hurdle" not in claims[0]
    settings.write_text("hurdle_rate: 0.2\n")
    assert (
        ledger.main([*base, "metrics", "--as-of", "2026-12-31", "--settings", str(settings)]) == 0
    )
    claims = _csv(d / "reports" / "claims_2026-12-31.csv")
    assert float(claims[0]["xirr_minus_hurdle"]) == pytest.approx(
        float(claims[0]["xirr"]) - 0.2, abs=1e-6
    )
    for name in ("book", "concentration", "cohorts"):
        assert (d / "reports" / f"{name}_2026-12-31.csv").exists()
    tape, _ = _tape(tmp_path)
    mapping = tmp_path / "map.yaml"
    assert (
        ledger.main([*base, "import-tape", str(tape), "--map", str(mapping), "--tape", "t1"]) == 0
    )
    assert ledger.main([*base, "compare", "--tape", "t1", "--as-of", "2026-12-31"]) == 0
    cmp = _csv(d / "reports" / "tape_t1.csv")
    assert len(cmp) == 3 and {r["match_on"] for r in cmp} == {"none"}
    assert ledger.main([*base, "compare", "--tape", "t2"]) == 1
    capsys.readouterr()
    assert ledger.table([]) == "(none)"
    assert sorted(p.name for p in d.iterdir()) == ["ledger.jsonl", "reports", "tapes.jsonl"]
