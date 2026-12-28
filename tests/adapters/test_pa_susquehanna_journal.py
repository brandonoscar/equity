"""Mortgages and deeds printed in the Susquehanna County (PA) Legal Journal. Offline: made-up
lines, and a fixture that is one live issue with pseudonymized names."""

from __future__ import annotations

import json
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

import pytest

from equity.adapters.base import Fetched, FetchRequest
from equity.adapters.http import PoliteClient
from equity.adapters.pa import susquehanna_journal as sj
from equity.adapters.pdf_table import Text
from equity.adapters.registry import by_source_id
from equity.adapters.rows import canonical_json

from ..test_adapter_contract import ADAPTER_FIXTURES, check_contract

SID = "pa.susquehanna.journal_deeds"
AT = datetime(2026, 12, 23, 12, tzinfo=UTC)
DAY = date(2022, 1, 7)
WHOLE = {"issue": "2022-01-07", "recorded_from": "2021-12-23", "recorded_to": "2021-12-30",
         "unread": 0, "year_misprinted": False}  # fmt: skip
PERIOD = (9, [(55.0, "RECORDED FROM DECEMBER 23, 2021 TO DECEMBER 30, 2021", 300.0)])


def line(left: str, right: str = "") -> sj.Line:
    return 9, [(36.0, left, 150.0), *([(198.0, right, 280.0)] if right else [])]


MORTGAGE = [
    line("Information:", "Consideration: $125,000.00"),
    line("Mortgagor: DOE, JANE", "Mortgagee: EXAMPLE FEDERAL"),
    (9, [(229.0, "BANK (MERS)", 280.0)]),
    (9, [(57.0, "2 - DOE,JOHN (AKA)", 150.0), (220.0, "2 - ACME ELECTRONIC", 300.0)]),
    line("Locations: Parcel #", "Municipality"),
    (9, [(57.0, "1 - 123.00-1,023.00,000.", 150.0), (198.0, "RUSH TOWNSHIP", 280.0)]),
    (9, [(57.0, "2 - 123.00-1.024.00,000.", 150.0), (198.0, "RUSH TOWNSHIP", 280.0)]),
]
FURNITURE = [
    (9, [(36.0, "January 7, 2022 • Vol. 6, No. 40", 170.0), (330.0, "9", 335.0)]),
    (10, [(133.0, "* MORTGAGES AND DEEDS *", 260.0)]),
    line("DEEDS"),
]
DEED = [
    line("information:", "consideration: $1.00"),
    line("Grantor: roe, richard (estate)", "Grantee: acme widgets llc"),
    line("Locations: Parcel #", "Municipality"),
    (10, [(57.0, "1 - n/a", 90.0), (198.0, "NeW MiLforD toWNshiP", 280.0)]),
]
LINES = [PERIOD, *MORTGAGE, *FURNITURE, *DEED]


def _adapter(pages: dict[str, bytes] | None = None) -> sj.SusquehannaJournalDeeds:
    def answer(url: str, headers: Any, timeout: float) -> tuple[int, bytes, str]:
        if url.endswith("/robots.txt"):
            return 404, b"", "text/plain"
        return 200, (pages or {})[url], "text/html"

    client = PoliteClient(transport=answer, min_interval_s=0, now=lambda: AT)
    return sj.SusquehannaJournalDeeds(client=client)


def _rows(issues: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    content = canonical_json({"issues": issues})
    fetched = Fetched(SID, "https://x.test/", AT, 200, content, "application/json")
    rows: dict[str, list[dict[str, Any]]] = {}
    for r in _adapter().normalize(fetched):
        rows.setdefault(r.table, []).append(dict(r.row))
    return rows


def test_an_issue_is_read_across_its_two_columns() -> None:
    got = sj.read_issue(LINES, DAY)
    assert (got["recorded_from"], got["recorded_to"]) == ("2021-12-23", "2021-12-30")
    mortgage, deed = got["entries"]
    assert (mortgage["kind"], mortgage["amount"], mortgage["page"]) == ("MORTGAGE", "125000.00", 9)
    assert mortgage["from"] == ["DOE, JANE", "DOE, JOHN (AKA)"]
    assert mortgage["to"] == ["EXAMPLE FEDERAL BANK (MERS)", "ACME ELECTRONIC"]
    assert mortgage["parcels"] == ["123.00-1,023.00,000.", "123.00-1.024.00,000."]
    # A font whose small capitals read as lower-case letters is put back in capitals.
    assert (deed["kind"], deed["from"], deed["to"], deed["places"]) == (
        "DEED", ["ROE, RICHARD (ESTATE)"], ["ACME WIDGETS LLC"], ["NEW MILFORD TOWNSHIP"]
    )  # fmt: skip


def test_a_lot_beside_the_amount_goes_with_the_land() -> None:
    lot = (10, [(36.0, "Information: LOT 6 EXAMPLE ACRES Consideration: $85.000.00", 290.0)])
    entry = sj.read_entries([lot, *DEED[1:]])[0]
    assert (entry["about"], entry["amount"]) == ("LOT 6 EXAMPLE ACRES", "85000.00")
    assert (entry["from"], entry["to"]) == (["ROE, RICHARD (ESTATE)"], ["ACME WIDGETS LLC"])
    rows = _rows([{**WHOLE, "entries": [entry, {**entry, "amount": None}]}])
    assert rows["instrument"][0]["legal_desc_raw"] == "NEW MILFORD TOWNSHIP; LOT 6 EXAMPLE ACRES"
    assert [r["issue_code"] for r in rows["data_issue"]] == ["amount_unreadable"]


@pytest.mark.parametrize(
    ("text", "amount"),
    [("$1.00", "1.00"), ("$250.000.00", "250000.00"), ("$1,250,000", "1250000.00"),
     ("$90,000,.50", "90000.50"), ("", None), ("N/A", None)],
)  # fmt: skip
def test_amounts(text: str, amount: str | None) -> None:
    assert sj.printed_amount(text) == amount


def test_misprints_of_the_list_are_read() -> None:
    head, _, places, _ = DEED
    entry = sj.read_entries([
        (9, [(36.0, "\u00d3Information:", 90.0), (198.0, "Consideration: $5.00", 280.0)]),
        line("Mortgagee: DOE, JANE", "Mortgagee: EXAMPLE BANK"),  # the left one is the borrower
        (9, [(36.0, "January 7, 2022 \u2022 Vol. 6, No. 40", 170.0)]),
        (10, [(60.0, "* L E G A L J O U R N A L *", 260.0)]),
        (10, [(57.0, "2 - DOE, JOHN", 150.0)]),
        places,
        (10, [(36.0, "1 - 123.00-1,023.00,000. RUSH TOWNSHIP", 190.0)]),
        (10, [(57.0, "2 - NIA", 90.0), (198.0, "RUSH TOWNSHIP", 280.0)]),
    ])[0]  # fmt: skip
    assert (entry["kind"], entry["from"]) == ("MORTGAGE", ["DOE, JANE", "DOE, JOHN"])
    assert entry["parcels"] == ["123.00-1,023.00,000.", "N/A"]
    assert entry["places"] == ["RUSH TOWNSHIP", "RUSH TOWNSHIP"]
    entry = sj.read_entries([head, line("Grantor ROE, ANN", "Grantee: DOE, JANE"),
                             line("No Municipality Information")])[0]  # fmt: skip
    assert (entry["kind"], entry["from"], entry["parcels"]) == ("DEED", ["ROE, ANN"], [])


def test_a_year_printed_too_early_is_put_right_and_said() -> None:
    period = (9, [(55.0, "RECORDED FROM DECEMBER 23, 2020 TO DECEMBER 30, 2020", 300.0)])
    got = sj.read_issue([period, *DEED], DAY)
    assert (got["recorded_to"], got["year_misprinted"]) == ("2021-12-30", True)
    rows = _rows([{"issue": "2022-01-07", **got}])
    assert rows["data_issue"][0]["issue_code"] == "recording_year_misprinted"
    assert rows["instrument"][0]["recorded_on"] == date(2021, 12, 30)


def test_one_of_the_two_years_can_be_misprinted() -> None:
    for text in (
        "DECEMBER 23, 2021 TO DECEMBER 30, 2020",
        "DECEMBER 23, 2020 TO DECEMBER 30, 2021",
    ):
        got = sj.read_period([(9, [(55.0, f"RECORDED FROM {text}", 300.0)])], DAY)
        assert got == (date(2021, 12, 23), date(2021, 12, 30), True)


def test_a_long_note_or_first_party_runs_on_to_a_second_line() -> None:
    entry = sj.read_entries([
        line("Information:Easement And Rights"),
        (9, [(67.0, "Agreement", 110.0), (198.0, "Consideration:$10.00", 280.0)]),
        line("Grantor: ROE FAMILY EXAMPLE TRUST"),
        (9, [(65.0, "AND TRUSTEE", 130.0), (198.0, "Grantee:", 240.0), (240.0, "DOE,JANE", 290.0)]),
        *DEED[2:],
    ])[0]  # fmt: skip
    assert (entry["about"], entry["amount"]) == ("EASEMENT AND RIGHTS AGREEMENT", "10.00")
    assert (entry["from"], entry["to"]) == (["ROE FAMILY EXAMPLE TRUST AND TRUSTEE"], ["DOE, JANE"])


def test_an_entry_without_its_second_party_is_counted_and_the_next_one_read() -> None:
    broken = [line("Information:"), line("Mortgagor: EXAMPLE HOLDINGS LLC"),
              (9, [(57.0, "2-DOE, JOHN", 150.0)])]  # fmt: skip
    entries = sj.read_entries([*broken, *DEED])
    assert [e["kind"] for e in entries] == [None, "DEED"]
    got = sj.read_issue([PERIOD, *broken, *DEED * 20], DAY)
    assert (got["unread"], len(got["entries"])) == (1, 20)


def test_an_issue_without_the_list_is_said_and_gives_no_documents() -> None:
    got = sj.read_issue([(0, [(36.0, "ESTATE NOTICES", 90.0)])], DAY)
    rows = _rows([{"issue": "2022-01-07", **got}])
    assert "instrument" not in rows
    assert [r["issue_code"] for r in rows["data_issue"]] == ["list_not_printed"]


@pytest.mark.parametrize(
    ("about", "raw", "doc_type"),
    [
        ("QUIT CLAIM", "QUITCLAIM DEED", "DEED"),
        ("QUITCLAIM OIL GAS MINERAL DEED", "MINERAL DEED", "OTHER"),
        ("DEED OF EASEMENT", "DEED OF EASEMENT", "EASEMENT"),
        ("TAX CLAIM BUREAU DEED", "TAX DEED", "DEED"),
        ("LOT 6 LAS VEGAS ACRES", "DEED", "DEED"),
        (None, "DEED", "DEED"),
    ],
)
def test_the_kind_printed_beside_a_deed(about: str | None, raw: str, doc_type: str) -> None:
    assert _adapter().doc_type("DEED", about) == (raw, doc_type)
    assert _adapter().doc_type("MORTGAGE", about) == ("MORTGAGE", "MORTGAGE")


def test_columns_that_touch_are_split_at_the_label_or_flagged() -> None:
    head, _, *rest = DEED
    touching = (10, [(36.0, "Grantor: ROE FAMILY TRUST (TRUST BY TRUSTEE) Grantee: DOE", 260.0)])
    entry = sj.read_entries([head, touching, *rest])[0]
    assert entry["from"] == ["ROE FAMILY TRUST (TRUST BY TRUSTEE)"]
    assert (entry["to"], entry["run_on"]) == (["DOE"], False)
    items = (10, [(57.0, "2 - ROE, A VERY LONG NAME 2 - POE, ANN", 290.0)])
    entry = sj.read_entries([head, DEED[1], items, *rest])[0]
    assert (entry["from"][1], entry["to"][1]) == ("ROE, A VERY LONG NAME", "POE, ANN")
    unclear = (10, [(57.0, "2 - ROE, A VERY LONG NAME AND THE REST", 290.0)])
    entry = sj.read_entries([head, DEED[1], unclear, *rest])[0]
    assert entry["run_on"] and len(entry["to"]) == 1
    rows = _rows([{**WHOLE, "entries": [entry]}])
    assert [r["issue_code"] for r in rows["data_issue"]] == ["columns_run_together"]


@pytest.mark.parametrize(
    ("lines", "says"),
    [
        (LINES[1:], "no recording period"),
        ([(9, [(55.0, "RECORDED FROM MAY 9, 2022 TO MAY 2, 2022", 300.0)]), *DEED], "reads"),
        (
            [(9, [(55.0, "RECORDED FROM MAY 2, 2021 TO MAY 9, 2021", 300.0)]), *DEED],
            "period reads 2021-05-02",
        ),
        ([PERIOD], "0 of 0 entries do not read"),
        ([PERIOD, DEED[0], line("Grantor: ROE", "x"), *DEED[2:]], "1 of 1 entries do not read"),
        ([PERIOD, line("Information:")], "no consideration"),
    ],
)
def test_a_print_that_does_not_read_raises(lines: list[sj.Line], says: str) -> None:
    with pytest.raises(ValueError, match=says):
        sj.read_issue(lines, DAY)


def test_rows_of_a_mortgage_and_a_deed() -> None:
    issue = {"issue": "2022-01-07", **sj.read_issue(LINES, DAY)}
    rows = _rows([issue, {**issue, "issue": "2022-01-14"}])  # the period printed twice
    mortgage, deed = rows["instrument"]
    assert (mortgage["doc_type"], mortgage["principal_amount"], mortgage["consideration"]) == (
        "MORTGAGE", Decimal("125000.00"), None)  # fmt: skip
    assert (deed["doc_type"], deed["principal_amount"], deed["consideration"]) == (
        "DEED", None, Decimal("1.00"))  # fmt: skip
    assert mortgage["recorded_on"] == date(2021, 12, 30)
    assert mortgage["legal_desc_raw"].startswith("123.00-1,023.00,000. RUSH TOWNSHIP; ")
    assert deed["legal_desc_raw"] == "NEW MILFORD TOWNSHIP"
    assert (mortgage["instrument_number"], mortgage["book_type"], mortgage["page"]) == (
        None, "law_journal", "9")  # fmt: skip
    roles = [(p["instrument_uid"] == deed["instrument_uid"], p["role"])
             for p in rows["instrument_party"]]  # fmt: skip
    assert roles == [(False, "borrower")] * 2 + [(False, "lender")] * 2 + [
        (True, "grantor"), (True, "grantee")]  # fmt: skip
    names = [p["raw_name"] for p in rows["party"]]
    assert "DOE, JOHN" in names and "ROE, RICHARD (ESTATE)" in names  # an alias mark goes
    assert [p["parcel_uid"] for p in rows["instrument_parcel"]] == [
        "42115-12300102300000", "42115-12300102400000"]  # fmt: skip


def test_an_issue_stored_under_the_older_date_names_reads_the_same() -> None:
    entries = sj.read_entries([*MORTGAGE, *DEED])
    older = {**WHOLE, "from": WHOLE["recorded_from"], "to": WHOLE["recorded_to"]}
    del older["recorded_from"], older["recorded_to"]
    keys = [
        [r["instrument_uid"] for r in _rows([{**i, "entries": entries}])["instrument"]]
        for i in (WHOLE, older)
    ]
    assert keys[0] == keys[1] and len(keys[0]) == 2


def test_two_entries_alike_in_one_issue_are_two_documents() -> None:
    issue = {"issue": "2022-01-07", **sj.read_issue([PERIOD, *DEED, *DEED], DAY)}
    uids = [i["instrument_uid"] for i in _rows([issue])["instrument"]]
    assert len(set(uids)) == 2 and uids[1] == f"{uids[0]}-2"


def test_an_odd_parcel_number_is_reported_and_a_later_day_is_not_stored() -> None:
    issue = {"issue": "2022-01-07", **sj.read_issue([PERIOD, *DEED], DAY)}
    issue["entries"][0]["parcels"] = ["12-34"]
    rows = _rows([issue])
    assert "instrument_parcel" not in rows
    assert rows["data_issue"][0]["issue_code"] == "unparsable_parcel_number"
    rows = _rows([{**issue, "recorded_to": "2027-01-02"}])
    assert "instrument" not in rows
    assert rows["data_issue"][0]["issue_code"] == "recorded_after_retrieval"


def test_issues_are_listed_newest_first_and_a_poll_reads_four(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    base = sj.SITE + sj.INDEX
    files = [f"guid{n}/{name}.pdf" for n, name in enumerate(
        ["December-2-2016", "December-31-2021", "January-7-2022", "January-14-2022",
         "January-21-2022", "Index-of-notices"])]  # fmt: skip
    pages = {
        base: f'<a href="{sj.INDEX}/2016-2017">'.encode(),
        f"{base}/2016-2017": "".join(f'<a href="/getmedia/{f}">' for f in files).encode(),
        **{f"{sj.SITE}/getmedia/{f}": b"%PDF" for f in files},
    }
    lines = [(p, [Text(x, 0.0, t, p, end) for x, t, end in runs]) for p, runs in LINES]
    monkeypatch.setattr(sj, "pdf_lines", lambda pdf: lines)
    adapter = _adapter(pages)
    assert [p["issue"] for p in adapter.partitions()] == [
        "2022-01-21", "2022-01-14", "2022-01-07", "2021-12-31"]  # fmt: skip
    assert adapter.health().ok
    fetched = adapter.fetch(FetchRequest({"poll": AT.isoformat()}))
    issues = json.loads(fetched.content)["issues"]
    assert [i["issue"] for i in issues] == [p["issue"] for p in adapter.partitions()]
    one = adapter.fetch(FetchRequest({"issue": "2022-01-21", "file": files[4]}))
    assert json.loads(one.content)["issues"] == issues[:1]
    pages[base] = b"<html>moved</html>"
    assert not adapter.health().ok


def test_registered_and_its_fixture_meets_the_contract(empty_db: Any) -> None:
    assert by_source_id(SID) is sj.SusquehannaJournalDeeds
    assert _adapter().source_row()["kind"] == "recorder"
    files = sorted((ADAPTER_FIXTURES / SID).glob("*.json"))
    assert files
    check_contract(sj.SusquehannaJournalDeeds, files, empty_db)
