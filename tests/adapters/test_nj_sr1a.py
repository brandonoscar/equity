"""New Jersey SR1A sales file: fixed-width records become one DEED per municipality and serial
number, served one county per partition, linked to the PAMS_PIN lots nj.statewide.parcels
keys."""

from __future__ import annotations

import io
import json
import zipfile
from collections.abc import Mapping
from datetime import UTC, date, datetime

import pytest

from equity.adapters.base import Fetched, FetchRequest
from equity.adapters.http import PoliteClient
from equity.adapters.nj_sr1a import (
    _ZIP,
    COLUMNS,
    RECORD_LENGTH,
    NewJerseySR1A,
    county_name,
    county_rows,
    pams_pin,
    sr1a_date,
    zip_url,
)

AT = datetime(2026, 12, 10, tzinfo=UTC)


def _record(**values: str) -> str:
    """One 663-column record with the given fields (right-justified numbers are the caller's
    job), blanks elsewhere."""
    line = [" "] * RECORD_LENGTH
    for name, a, b in COLUMNS:
        if name in values:
            text = values[name].ljust(b - a)[: b - a]
            line[a:b] = list(text)
    return "".join(line)


SOLD = _record(county="13", district="01", u_n_type="U", reported_price="000640000",
               verified_price="000640000", transfer_fee="0005609.0", serial="7717745",
               property_address="1 TEST ST", deed_book="20116", deed_page="01589",
               deed_date="260820", date_recorded="260831", block="00027", block_suffix="3",
               lot="00030", lot_suffix="517", qualifier="C0001", property_class="2",
               addl_block1="00027    ", addl_lot1="00031    ")  # fmt: skip
GIFT = _record(county="13", district="28", u_n_type="N", nu_code="25",
               reported_price="000000001", serial="7735861", deed_date="991231",
               date_recorded="000000", block="00066", block_suffix="48", lot="00014")  # fmt: skip
OTHER_COUNTY = _record(county="01", district="01", u_n_type="U", reported_price="000135000",
                       serial="7597682", date_recorded="260819", block="00290",
                       lot="00001")  # fmt: skip
NO_DATE = _record(county="13", district="02", serial="1", block="1", lot="1")


def _zip(*lines: str) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("YTDSR1A2027.txt", "\r\n".join(lines) + "\r\n")
    return buf.getvalue()


def test_layout_helpers() -> None:
    assert county_name("01") == "Atlantic County" and county_name("21") == "Warren County"
    assert county_name("13") == "Monmouth County" and county_name("22") is None
    assert sr1a_date("260819", 2026) == "2026-08-19" and sr1a_date("991231", 2026) == "1999-12-31"
    assert sr1a_date("000000", 2026) is None and sr1a_date("261301", 2026) is None
    assert pams_pin("0436", "02401", "02", "00023", "", "") == "0436_2401.02_23"
    assert pams_pin("1212", "00027", "3", "00030", "517", "C0001") == "1212_27.03_30.517_C0001"
    assert pams_pin("0101", "00000", "", "00001", "A", "") == "0101_0_1.A"
    assert pams_pin("0101", "", "", "00001", "", "") is None
    assert pams_pin("0101", "00000", "", "00000", "", "") is None  # an unused slot
    assert zip_url("Sales2026").endswith("/lpt/statdata/Sales2026.zip")


def test_county_rows_keep_one_county_and_drop_undated_records() -> None:
    rows = county_rows(_zip(SOLD, GIFT, OTHER_COUNTY, NO_DATE), "13", 2026)
    assert [r["sr1a_id"] for r in rows] == ["1301-7717745", "1328-7735861"]
    sold, gift = rows
    assert sold["recorded_on"] == "2026-08-31" and sold["price"] == "640000.00"
    assert sold["transfer_fee"] == "5609.00" and sold["kind"] == "SR1A usable"
    assert sold["pin1"] == "1301_27.03_30.517_C0001" and sold["pin2"] == "1301_27_31"
    assert gift["recorded_on"] == "1999-12-31"  # no recording date: the deed date
    assert gift["kind"] == "SR1A non-usable 25" and gift["price"] == "1.00"
    assert "pin2" not in gift and "property_address" not in gift


def _fetched(content: bytes, county: str = "13") -> Fetched:
    body = json.dumps({"url": zip_url("YTDSR1A2027"), "county": county,
                       "rows": county_rows(content, county, 2026)}).encode()  # fmt: skip
    return Fetched("nj.treasury.sr1a", "x", AT, 200, body, "application/json")


def test_normalize_makes_nameless_deeds_on_pams_pin_lots() -> None:
    out = list(NewJerseySR1A().normalize(_fetched(_zip(SOLD, GIFT))))
    inst = {r.row["instrument_number"]: dict(r.row) for r in out if r.table == "instrument"}
    assert set(inst) == {"1301-7717745", "1328-7735861"}
    sold = inst["1301-7717745"]
    assert sold["doc_type"] == "DEED" and sold["recorded_on"] == date(2026, 8, 31)
    assert str(sold["consideration"]) == "640000.00" and sold["doc_type_raw"] == "SR1A usable"
    lots = sorted(r.row["parcel_uid"] for r in out if r.table == "instrument_parcel")
    assert lots == ["34025-1301_27.03_30.517_C0001", "34025-1301_27_31", "34025-1328_66.48_14"]
    assert not [r for r in out if r.table in ("party", "instrument_party")]


def _client(routes: Mapping[str, bytes], calls: list[str]) -> PoliteClient:
    def transport(url: str, headers: Mapping[str, str], timeout: float) -> tuple[int, bytes, str]:
        calls.append(url)
        if url in routes:
            return 200, routes[url], ""
        return 404, b"", ""

    return PoliteClient(min_interval_s=0, transport=transport, sleep=lambda s: None)


def test_partitions_follow_the_page_and_fetch_downloads_each_zip_once() -> None:
    page = (b'<a href="statdata/YTDSR1A2027.zip">YTD</a> <a href="statdata/Sales2026.zip">'
            b'2026</a> <a href="../pdf/lpt/modiv-2026.zip">MOD-IV</a>')  # fmt: skip
    calls: list[str] = []
    client = _client({"https://www.nj.gov/treasury/taxation/lpt/statdata.shtml": page,
                      zip_url("YTDSR1A2027"): _zip(SOLD, OTHER_COUNTY)}, calls)  # fmt: skip
    adapter = NewJerseySR1A(client)
    parts = list(adapter.partitions())
    assert len(parts) == 42 and parts[0] == {"file": "Sales2026", "county": "01"}
    assert {p["file"] for p in parts} == {"Sales2026", "YTDSR1A2027"}
    _ZIP.clear()
    for county in ("01", "13"):
        f = adapter.fetch(FetchRequest({"file": "YTDSR1A2027", "county": county}))
        assert len(json.loads(f.content)["rows"]) == 1
    assert calls.count(zip_url("YTDSR1A2027")) == 1
    assert adapter.health().ok
    _ZIP.clear()
    assert not NewJerseySR1A(_client({}, [])).health().ok
    wall = {"https://www.nj.gov/treasury/taxation/lpt/statdata.shtml": b"<html>check</html>"}
    with pytest.raises(RuntimeError, match="no SR1A zip linked"):
        list(NewJerseySR1A(_client(wall, [])).partitions())
    blocked = NewJerseySR1A(_client({zip_url("Sales2026"): b"<html>bot check</html>"}, []))
    with pytest.raises(RuntimeError, match="not a zip"):
        blocked.fetch(FetchRequest({"file": "Sales2026", "county": "01"}))
