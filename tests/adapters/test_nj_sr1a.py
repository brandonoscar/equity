"""NJ SR-1A sales files: fixed-width parsing, PAMS_PIN lots, dates, grouping, fetch, fixture."""

from __future__ import annotations

import json
import zipfile
from datetime import UTC, date, datetime
from pathlib import Path

import pytest

from equity.adapters.base import Fetched, FetchRequest
from equity.adapters.nj_sr1a import (
    LAYOUT,
    NewJerseySR1A,
    fields,
    fips,
    lots,
    pams_pin,
    sale_key,
    yymmdd,
)

AT = datetime(2026, 12, 13, tzinfo=UTC)
FIXTURES = Path(__file__).parents[1] / "fixtures" / "adapters" / "nj.treasury.sr1a_sales"


def _line(**over: str) -> str:
    """A 664-column SR-1A record with the given fields set (others blank)."""
    buf = [" "] * 664
    for name, a, b in LAYOUT:
        value = over.get(name, "")
        width = b - a + 1
        buf[a - 1 : b] = list(value.ljust(width)[:width])
    return "".join(buf)


def test_fips_and_pams_pin() -> None:
    assert fips("01") == "34001" and fips("20") == "34039" and fips("21") == "34041"
    # Checked against the NJOGIS layer: suffixes keep their digits, numbers lose leading zeros.
    assert pams_pin("0101", "00096", "02  ", "00034", "    ", "     ") == "0101_96.02_34"
    assert pams_pin("0101", "00237", "", "00030", "08", "") == "0101_237_30.08"
    assert pams_pin("0101", "00009", "02", "00004", "", "C0C47") == "0101_9.02_4_C0C47"
    assert pams_pin("0102", "00028", "", "00001", "02", "C2603") == "0102_28_1.02_C2603"
    assert pams_pin("0101", "     ", "", "00001", "", "") is None


def test_lots_include_additional_lots() -> None:
    r = fields(
        _line(
            county="01",
            district="01",
            block="00330",
            lot="00003",
            addl_block_1="00330    ",
            addl_lot_1="00004    ",
            addl_block_2="03801    ",
            addl_lot_2="00054  01",
            addl_qual_2="QFARM",
        )
    )
    assert lots(r) == ["34001-0101_330_3", "34001-0101_330_4", "34001-0101_3801_54.01_QFARM"]


def test_yymmdd() -> None:
    today = date(2026, 12, 13)
    assert yymmdd("260819", today) == date(2026, 8, 19)
    assert yymmdd("991231", today) == date(1999, 12, 31)
    assert yymmdd("000000", today) is None and yymmdd("", today) is None
    assert yymmdd("261231", today) is None  # future
    assert yymmdd("260230", today) is None  # impossible


def test_sale_key() -> None:
    base = {"county": "01", "district": "01", "serial": "0007597"}
    assert sale_key({**base, "deed_book": "15966", "deed_page": "36561"}) == "0101:15966:36561"
    assert sale_key({**base, "deed_book": "", "deed_page": ""}) == "0101:sr7597"
    assert sale_key({"county": "", "district": "", "deed_book": "1", "deed_page": "2"}) is None


def _zip(tmp_path: Path, lines: list[str]) -> Path:
    path = tmp_path / "YTDSR1A2027.zip"
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("YTDSR1A2027.txt", "\r\n".join(lines) + "\r\n")
    return path


def test_fetch_reads_one_county_from_a_saved_zip(tmp_path: Path) -> None:
    lines = [
        _line(county="01", district="01", reported_price="000420000", deed_book="15966",
              deed_page="36561", deed_date="260807", recorded="260819", block="00096",
              block_suffix="02", lot="00034"),
        _line(county="20", district="01", reported_price="000100000", deed_book="00100",
              deed_page="00001", recorded="260101", block="00001", lot="00001"),
        "short line",
    ]  # fmt: skip
    path = _zip(tmp_path, lines)
    a = NewJerseySR1A()
    got = a.fetch(FetchRequest({"file": "YTD", "county": "01", "path": str(path)}))
    body = json.loads(got.content)
    assert [r["county"] for r in body["rows"]] == ["01"]
    rows = list(a.normalize(got))
    (inst,) = [r.row for r in rows if r.table == "instrument"]
    assert (inst["doc_type"], inst["book_type"], inst["book"], inst["page"]) == (
        "DEED",
        "DEED",
        "15966",
        "36561",
    )
    assert inst["recorded_on"] == date(2026, 8, 19)
    assert inst["consideration"] == "420000.00" and inst["executed_on"] == date(2026, 8, 7)
    assert [r.row["parcel_uid"] for r in rows if r.table == "instrument_parcel"] == [
        "34001-0101_96.02_34"
    ]
    assert not [r for r in rows if r.table in ("party", "instrument_party")]


def test_one_deed_on_several_rows_is_one_instrument(tmp_path: Path) -> None:
    common = {"county": "01", "district": "01", "deed_book": "15969", "deed_page": "37503",
              "recorded": "260824", "reported_price": "000083333", "block": "00029",
              "block_suffix": "01"}  # fmt: skip
    path = _zip(tmp_path, [_line(**common, lot="00002"), _line(**common, lot="00003")])
    a = NewJerseySR1A()
    rows = list(a.normalize(a.fetch(FetchRequest({"file": "YTD", "county": "01",
                                                  "path": str(path)}))))  # fmt: skip
    assert len([r for r in rows if r.table == "instrument"]) == 1
    assert sorted(r.row["parcel_uid"] for r in rows if r.table == "instrument_parcel") == [
        "34001-0101_29.01_2",
        "34001-0101_29.01_3",
    ]


def test_unknown_partition_is_refused() -> None:
    with pytest.raises(ValueError, match="unknown partition"):
        NewJerseySR1A().fetch(FetchRequest({"file": "Sales1999", "county": "01"}))
    with pytest.raises(ValueError, match="unknown partition"):
        NewJerseySR1A().fetch(FetchRequest({"file": "YTD", "county": "22"}))


def test_partitions_cover_every_county_and_file() -> None:
    parts = list(NewJerseySR1A().partitions())
    assert {"file": "YTD", "county": "21"} in parts and {
        "file": "Sales2020",
        "county": "01",
    } in parts
    assert len(parts) == 8 * 21


def test_fixture_has_no_names_and_normalizes() -> None:
    (path,) = FIXTURES.glob("*.json")
    data = json.loads(path.read_text())
    assert data["rows"] and all(set(r) == {n for n, _, _ in LAYOUT} for r in data["rows"])
    fetched = Fetched("nj.treasury.sr1a_sales", path.as_uri(), AT, 200, path.read_bytes(), "")
    rows = list(NewJerseySR1A().normalize(fetched))
    assert any(r.table == "instrument_parcel" for r in rows)


def test_health(monkeypatch: pytest.MonkeyPatch) -> None:
    a = NewJerseySR1A()
    monkeypatch.setattr(a, "file_url", lambda name: "https://x.test/YTDSR1A2027.zip")
    assert a.health().ok

    def boom(name: str) -> str:
        raise RuntimeError("down")

    monkeypatch.setattr(a, "file_url", boom)
    assert not a.health().ok
