"""Mortgages and deeds printed in the Wayne County (PA) Legal Journal. Offline, made-up lines."""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

import pytest

from equity.adapters.base import Fetched, FetchRequest
from equity.adapters.http import PoliteClient
from equity.adapters.pa import wayne_recordings as wr
from equity.adapters.pa.legal_journal import SITE
from equity.adapters.registry import by_source_id
from equity.adapters.rows import canonical_json

SID = "pa.wayne.journal_deeds"
AT = datetime(2026, 12, 23, 12, tzinfo=UTC)
Line = tuple[int, float, str]


def _two(page: int, left: str, right: str, x: float = 45.0) -> list[Line]:
    return [(page, a, t) for a, t in ((x, left), (x + 162, right)) if t]


LINES: list[Line] = [
    (2, 45.0, "MORTGAGES & DEEDS . . . 16"),
    (15, 45.0, "December 18, 2026 • Vol. 16, No. 50"),
    (15, 64.0, "RECORDED FROM NOVEMBER 23, 2026 TO NOVEMBER 27, 2026"),
    (15, 90.0, "ACCURACY OF THE ENTRIES IS NOT GUARANTEED."),
    (15, 45.0, "MORTGAGES"),
    *_two(15, "Information: 250,000.00", "Consideration: $250.000.00"),
    *_two(15, "Mortgagor: DOE, JANE", "Mortgagee: EXAMPLE MORTGAGE"),
    *_two(15, "2 - DOE, JOHN", "2 - MORTGAGE ELECTRONIC", 74.0),
    (15, 238.0, "REGISTRATION SYSTEMS"),
    *_two(15, "Locations: Tax Map", "Municipality"),
    *_two(15, "1 - 07-0-0205-0026-0003-", "DAMASCUS TOWNSHIP", 66.0),
    (15, 45.0, "DEEDS"),
    *_two(15, "Information: Lot 4", "Consideration: $1.00"),
    *_two(15, "Grantor: Acme Holdings LLC", "Grantee: ROE, ANN"),
    (15, 66.0, "2 - Acme Holdings L L C"),
    (15, 45.0, "For further information on the listings, call the Recorder of Deed"),
    *_two(16, "LEGAL JOUR NAL OF WAYNE", "COUNTY", 115.0),
    *_two(16, "Locations: C -Map -Blk-Lot-unit", "Municipality"),
    *_two(16, "1 - N/-A", "PALMYRA TOWNSHIP", 66.0),
    (16, 49.0, "COURT CALENDAR"),
    (16, 99.0, "9:30 AM"),
]


def _adapter(pages: dict[str, bytes] | None = None) -> wr.WayneRecordings:
    def answer(url: str, headers: Any, timeout: float) -> tuple[int, bytes, str]:
        if url.endswith("/robots.txt"):
            return 404, b"", "text/plain"
        return 200, (pages or {})[url], "text/html"

    return wr.WayneRecordings(
        client=PoliteClient(transport=answer, min_interval_s=0, now=lambda: AT)
    )


def test_blocks_are_read_in_two_columns_across_pages() -> None:
    body = wr.read_recordings(LINES, 200)
    assert (body["recorded"], body["misprinted"], body["unread"]) == (
        ["2026-11-23", "2026-11-27"], False, 0)  # fmt: skip
    m, d = body["entries"]
    assert (m["kind"], m["out"], m["into"]) == (
        "MORTGAGE", ["DOE, JANE", "DOE, JOHN"],
        ["EXAMPLE MORTGAGE", "MORTGAGE ELECTRONIC REGISTRATION SYSTEMS"])  # fmt: skip
    assert (m["parcels"], m["places"], m["information"]) == (
        ["07-0-0205-0026-0003"], ["DAMASCUS TOWNSHIP"], "")  # fmt: skip
    assert (d["out"], d["parcels"], d["odd_parcels"], d["information"], d["places"]) == (
        ["Acme Holdings LLC"], [], [], "Lot 4", ["PALMYRA TOWNSHIP"])  # fmt: skip


def test_an_entry_without_a_side_is_counted() -> None:
    lines = [x for x in LINES if not x[2].startswith("Grantee")]
    body = wr.read_recordings(lines, 200)
    assert (len(body["entries"]), body["unread"]) == (1, 1)


def test_a_misprinted_year_is_put_right_and_a_far_period_raises() -> None:
    lines = [(p, x, t.replace("NOVEMBER 27, 2026", "NOVEMBER 27, 2025")) for p, x, t in LINES]
    assert wr.recorded_period(lines) == (date(2026, 11, 23), date(2026, 11, 27), True)
    with pytest.raises(ValueError, match="the period ends"):
        wr.recorded_period([(p, x, t.replace("NOVEMBER", "MARCH")) for p, x, t in LINES])
    with pytest.raises(ValueError, match="no recording period"):
        wr.recorded_period(LINES[:2])


def test_rows_of_a_mortgage_and_a_deed() -> None:
    issue = {"issue": "Wayne-Vol.-16-No.-50", **wr.read_recordings(LINES, 200)}
    content = canonical_json({"issues": [issue, issue]})  # printed again: stored once
    rows: dict[str, list[dict[str, Any]]] = {}
    for r in _adapter().normalize(Fetched(SID, "https://x.test/", AT, 200, content, "a/json")):
        rows.setdefault(r.table, []).append(dict(r.row))
    m, d = rows["instrument"]
    assert (m["doc_type"], m["principal_amount"], m["consideration"], m["recorded_on"]) == (
        "MORTGAGE", Decimal("250000.00"), None, date(2026, 11, 27))  # fmt: skip
    assert (d["doc_type"], d["principal_amount"], d["consideration"], d["legal_desc_raw"]) == (
        "DEED", None, Decimal("1.00"), "Lot 4; PALMYRA TOWNSHIP")  # fmt: skip
    assert [p["parcel_uid"] for p in rows["instrument_parcel"]] == ["42127-07-0-0205-0026-0003"]
    assert [p["role"] for p in rows["instrument_party"]] == [
        "borrower", "borrower", "lender", "lender", "grantor", "grantee"]  # fmt: skip


def test_a_poll_reads_the_newest_issues(monkeypatch: pytest.MonkeyPatch) -> None:
    base = f"{SITE}/legal-ads/wayne-county"
    slugs = [f"W-Vol.-16-No.-{n}" for n in range(50, 44, -1)]
    pages = {base: "".join(f'<a href="{base}/{s}">' for s in slugs).encode()}
    for s in slugs:
        pages[f"{base}/{s}"] = f'<object data="{SITE}/x/../journals/pdf/{s}.pdf#a">'.encode()
        pages[f"{SITE}/journals/pdf/{s}.pdf"] = b"%PDF"
    pages[f"{base}/page/2"] = b""
    monkeypatch.setattr(wr, "rows_of", lambda pdf, split: LINES)
    adapter = _adapter(pages)
    assert [p["issue"] for p in adapter.partitions()] == slugs
    fetched = adapter.fetch(FetchRequest({"poll": AT.isoformat()}))
    assert [i["issue"] for i in wr.json.loads(fetched.content)["issues"]] == slugs[:4]


@pytest.mark.parametrize(
    ("lines", "code"),
    [
        ([(2, 243.0, "© 2023 Legal Journal of Wayne County"), LINES[1]], "issue_without_list"),
        ([(2, 212.0, "© Copyright 2024 Pike County Legal Journal")], "issue_of_another_county"),
    ],
)
def test_an_issue_without_the_list_is_logged(
    lines: list[Line], code: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(wr.WayneRecordings, "_pdf", lambda self, issue: ("", b"%PDF"))
    monkeypatch.setattr(wr, "rows_of", lambda pdf, split: lines)
    adapter = _adapter()
    content = canonical_json({"issues": [adapter.read_issue("Wayne-Vol.-14-No.-6")]})
    rows = adapter.normalize(Fetched(SID, "https://x.test/", AT, 200, content, "a/json"))
    assert [r.row["issue_code"] for r in rows if r.table == "data_issue"] == [code]


def test_a_price_printed_twice_is_read_once() -> None:
    lines = [(p, x, t.replace("$1.00", "$1.00 $1.00")) for p, x, t in LINES]
    assert wr.read_recordings(lines, 200)["entries"][1]["amount"] == "1.00"


def test_registered() -> None:
    assert by_source_id(SID) is wr.WayneRecordings
    assert _adapter().source_row()["kind"] == "recorder"
