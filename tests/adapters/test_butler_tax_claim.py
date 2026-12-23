"""Butler County PA tax claim lists. Offline, invented names."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from equity.adapters import butler_tax_claim as b
from equity.adapters.base import FetchRequest
from equity.adapters.berks_deeds import SiteChanged
from equity.adapters.http import PoliteClient
from equity.adapters.pdf_table import Text
from equity.adapters.registry import by_source_id

Line = tuple[int, list[Text]]


def _line(y: float, *runs: tuple[float, str]) -> Line:
    return 0, [Text(x, y, t, 0, end=x + 5.0 * len(t)) for x, t in runs]


def _pin(x: float, *parts: str) -> list[tuple[float, str]]:
    out: list[tuple[float, str]] = []
    for part in parts:
        out += [(x, part), (x + 12, "-")]
        x += 14
    return out[:-1]


UPSET = [
    _line(700, (72, "will commence on Monday, September 14, 2026 at 6:00 P.M.")),
    _line(690, (330, "TEST TWP")),
    _line(680, (72, "TESTOWNER ANN"), *_pin(180, "010", "3F55", "A20A", "0000"),
          (288, "7 ACS HSE"), (396, "199 TEST RD"), (470, "$13,066.90 ")),
    _line(670, (72, "TESTOWNER BOB"), *_pin(180, "030", "3F37", "A1AL", "522A"),
          (288, "TRLR ON LOT 3"), (470, "$1,000.10 ")),
    _line(660, (72, "Revised 9/11/2026 @ 4:21 PM")),
]  # fmt: skip


def _judicial(top: bool) -> list[Line]:
    """Two rows, the sale number on the first line of its row or on the last."""
    rows = [
        _line(546, (88, "MSD #"), (142, "TWP/BORO"), (232, "MAP #"), (300, "NAME"),
              (404, "DESCRIPTION"), (512, "APPROX. "), (566, "SOLD "), (642, "BUYER")),
        _line(535, (512, "JUDICIAL "), (565, "PRICE")),
    ]  # fmt: skip
    y = 513.0
    for n, (sold, buyer) in enumerate([("$2,588.38", "TESTBUYER LLC"), ("-", "")]):
        first = _line(y, (300, "TESTOWNER A & "), (404, "1 TEST ST"), (617, buyer))
        case = [(90.0, "2022"), (106.0, "-"), (108.0, f"4015{n}")]
        money = [(513.0, "$2,588.38"), (563.0, sold)]
        pin = _pin(232, "120", "S3", f"A7{n}", "0000")
        a = [t for t in first[1] if t.x < 600 or top]
        late = [t for t in first[1] if t not in a]
        anchor = _line(0, *case, *money, *pin)[1]
        up = [Text(t.x, y, t.text, 0, t.end) for t in (anchor if top else [])] + a
        low = [Text(t.x, y - 10, t.text, 0, t.end) for t in ([] if top else anchor) + late]
        low += [Text(300, y - 10, "TESTOWNER B", 0, 355)]
        rows += [(0, sorted(up, key=lambda t: t.x)), (0, sorted(low, key=lambda t: t.x))]
        y -= 25
    return [_line(570, (265, "BUTLER COUNTY TAX CLAIM BUREAU - JUDICIAL SALE")),
            _line(560, (273, "December 2, 2022 "), (368, "- 10:00 am")), *rows,
            _line(400, (193, "Updated 12/5/2022"))]  # fmt: skip


def _use(monkeypatch: pytest.MonkeyPatch, lines: list[Line]) -> None:
    monkeypatch.setattr(b, "pdf_lines", lambda _, advance=False: lines)


def test_upset_list(monkeypatch: pytest.MonkeyPatch) -> None:
    _use(monkeypatch, UPSET)
    one, two = b.upset_rows(b"", "x")
    assert one["map_number"] == "010-3F55-A20A-0000" and one["situs"] == "199 TEST RD"
    assert (one["sale_date"], one["revised_on"]) == ("2026-09-14", "2026-09-11")
    assert two["map_number"] == "030-3F37-A1AL-522A" and two["situs"] == ""


def test_a_priced_line_that_is_not_read_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    _use(monkeypatch, [*UPSET, _line(650, (72, "TESTOWNER CAL"), (470, "$5.00"))])
    with pytest.raises(SiteChanged, match="3 prices printed, 2 rows"):
        b.upset_rows(b"", "x")


@pytest.mark.parametrize("top", [True, False])
def test_judicial_rows_wrap_either_way(monkeypatch: pytest.MonkeyPatch, top: bool) -> None:
    _use(monkeypatch, _judicial(top))
    sold, unsold = b.judicial_rows(b"", "x")
    assert sold["map_number"] == "120-S3-A70-0000"
    assert sold["owner"] == "TESTOWNER A & TESTOWNER B"
    assert (sold["sold_price"], sold["buyer"]) == ("2,588.38", "TESTBUYER LLC")
    assert (unsold["sold_price"], unsold["buyer"], unsold["note"]) == ("", "", "")
    assert sold["sale_date"] == "2022-12-02" and unsold["result"].endswith("not sold")


def test_repository_and_surplus(monkeypatch: pytest.MonkeyPatch) -> None:
    _use(monkeypatch, [
        _line(700, (31, "020-1F120-6-0001"), (107, "TESTOWNER LLC"), (234, "100 Acres"),
              (383, "09/09/02"), (419, " $ 1,159.74 "), (472, "06/30/15"), (503, "$ "),
              (517, "2,549.51")),
        _line(690, (31, "Revised 10/01/2026")),
    ])  # fmt: skip
    [row] = b.repository_rows(b"", "x")
    assert (row["owner"], row["property_desc"]) == ("TESTOWNER LLC", "100 Acres")
    assert (row["last_sale_date"], row["last_sale_price"]) == ("2015-06-30", "2,549.51")
    _use(monkeypatch, [
        _line(700, (61, "UPSET TAX SALE")),
        _line(690, (70, "9/14/2020"), (156, "110-3F08-8-0000"), (266, "TESTOWNER ANN"),
              (454, "$ "), (464, "31,238.66")),
        _line(680, (143, "REVISED 8/10/2026")),
    ])  # fmt: skip
    [held] = b.surplus_rows(b"", "x")
    assert held["surplus_amount"] == "31,238.66" and "upset" in held["sale_kind"]


def test_judicial_sales_load(monkeypatch: pytest.MonkeyPatch) -> None:
    _use(monkeypatch, _judicial(True))
    names = ("5597/12-02-2022-Judicial-Sale-PDF", "10200/04032025-Judicial-Sale",
             "6878/Terms-and-Conditions-for-Judicial-Sale")  # fmt: skip
    page = "".join(f'<a href="/DocumentCenter/View/{n}">x</a>' for n in names)

    def get(url: str, headers: object, timeout: float) -> tuple[int, bytes, str]:
        return (404, b"", "") if url.endswith("robots.txt") else (200, page.encode(), "")

    adapter = by_source_id("pa.butler.judicial_sales")(
        PoliteClient(transport=get, sleep=lambda s: None)
    )
    rows = list(adapter.normalize(adapter.fetch(FetchRequest({"poll": "first"}))))
    events = {
        r.row["status_raw"].split(":")[0]: float(r.row["amount"])
        for r in rows
        if r.table == "tax_sale_event"
    }
    assert events == {"deed_sale": 2588.38, "offered": 2588.38}
    assert sum(r.table == "instrument" for r in rows) == 2  # the 2025 scan is not read


def test_fixture_names_are_invented() -> None:
    root = Path(__file__).parents[1] / "fixtures" / "adapters"
    for path in root.glob("pa.butler.[urjt][epua]*/*.json"):
        if "recorder" in str(path):
            continue
        for row in json.loads(path.read_text(encoding="utf-8"))["rows"]:
            assert row["owner"].startswith("TEST")
