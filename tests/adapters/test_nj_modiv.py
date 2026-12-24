"""New Jersey MOD-IV bank codes: fixed-width records become one parcel_lender_listing per coded
property, named from the state's Bank Billing Code Book, keyed as nj.statewide.parcels."""

from __future__ import annotations

import io
import json
import zipfile
from datetime import UTC, datetime
from typing import Any

import pytest

from equity.adapters import nj_modiv
from equity.adapters.base import FetchRequest
from equity.adapters.http import PoliteClient
from equity.adapters.nj_modiv import (
    BOOK,
    COLUMNS,
    RECORD_LENGTH,
    NewJerseyModivLenders,
    county_rows,
    listing_kind,
    parse_record,
    zip_url,
)


def _record(**values: str) -> str:
    line = [" "] * RECORD_LENGTH
    for name, a, b in COLUMNS:
        line[a:b] = list(values.get(name, "").ljust(b - a)[: b - a])
    line[285:295] = list("LOAN123456")  # the mortgage account number: never read
    line[210:235] = list("1 TEST ST".ljust(25))  # the owner's mailing street: never read
    return "".join(line)


ESCROW = _record(municipality="1339", block="00075", block_suffix="02", lot="00169",
                 qualifier="C0001", bank_code="00660")  # fmt: skip
BANK = _record(municipality="1339", block="00006", lot="00012", bank_code="02640")
UNKNOWN = _record(municipality="1301", block="00007", lot="00009", bank_code="99999")
NONE = _record(municipality="1339", block="00001", lot="00001", bank_code="00000")
OTHER = _record(municipality="0101", block="00001", lot="00001", bank_code="00660")
ENTRIES = {"00660": {"name": "CoreLogic Tax Services, LLC", "tax_service": True},
           "02640": {"name": "Hudson City Savings Bank", "tax_service": False}}  # fmt: skip


def _zip(**files: list[str]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, lines in files.items():
            z.writestr(f"{name} 26 RE.txt", "\r\n".join(lines) + "\r\n")
    return buf.getvalue()


ZIP = _zip(Monmouth=[ESCROW, BANK, UNKNOWN, NONE, BANK], Atlantic=[OTHER])


@pytest.fixture
def adapter(monkeypatch: pytest.MonkeyPatch) -> NewJerseyModivLenders:
    def no_network(self: PoliteClient, url: str, *a: Any, **k: Any) -> Any:
        raise AssertionError(f"unexpected request {url}")

    monkeypatch.setattr(PoliteClient, "get", no_network)
    monkeypatch.setattr(nj_modiv, "_FILES", {BOOK: b"PK", zip_url("modiv-2026"): ZIP})
    monkeypatch.setattr(nj_modiv, "read_book", lambda content: ENTRIES)
    return NewJerseyModivLenders()


def test_a_record_gives_only_the_lot_and_its_bank_code() -> None:
    assert parse_record(ESCROW) == {"pin": "1339_75.02_169_C0001", "bank_code": "00660"}
    assert parse_record(NONE) is None  # zeros: the town gives no code
    assert [r["pin"] for r in county_rows(ZIP, "01")] == ["0101_1_1"]
    with pytest.raises(RuntimeError, match="no file for county 21"):
        county_rows(ZIP, "21")


def test_listings_carry_the_code_books_name(adapter: NewJerseyModivLenders) -> None:
    fetched = adapter.fetch(FetchRequest({"file": "modiv-2026", "county": "13"}))
    assert b"LOAN" not in fetched.content and b"TEST ST" not in fetched.content
    rows = [dict(r.row) for r in adapter.normalize(fetched) if r.table == "parcel_lender_listing"]
    assert [(r["parcel_uid"], r["listed_as"], r["code_name"], r["listing_kind"]) for r in rows] == [
        ("34025-1339_75.02_169_C0001", "00660", "CoreLogic Tax Services, LLC", "tax_service"),
        ("34025-1339_6_12", "02640", "Hudson City Savings Bank", "lender_name"),  # listed twice
        ("34025-1301_7_9", "99999", None, "code"),
    ]
    assert {r["tax_year"] for r in rows} == {2026}
    assert {r["source_field"] for r in rows} == {"BANK-CODE"}


def test_a_tax_service_is_known_by_the_books_mark_or_by_name() -> None:
    assert listing_kind({"name": "ZC Sterling", "tax_service": True}) == "tax_service"
    assert listing_kind({"name": "Wells Fargo Real Estate Tax Service", "tax_service": False}) == (
        "tax_service"
    )
    assert listing_kind({"name": "Kearny Bank", "tax_service": False}) == "lender_name"
    assert listing_kind(None) == "code"


def test_the_bot_checks_page_fails_the_partition(monkeypatch: pytest.MonkeyPatch) -> None:
    from equity.adapters.http import Response

    page = Response(BOOK, 200, b"<html>checking</html>", "text/html", datetime.now(UTC))
    monkeypatch.setattr(nj_modiv, "_FILES", {})
    monkeypatch.setattr(PoliteClient, "get", lambda self, url, *a, **k: page)
    a = NewJerseyModivLenders()
    with pytest.raises(RuntimeError, match="not a zip"):
        a.fetch(FetchRequest({"file": "modiv-2026", "county": "13"}))
    assert not a.health().ok


def test_recorded_fixture_reads(adapter: NewJerseyModivLenders) -> None:
    from pathlib import Path

    from equity.adapters.base import Fetched

    root = Path(__file__).resolve().parents[1] / "fixtures" / "adapters" / adapter.source_id
    for path in root.glob("*.json"):
        body = json.loads(path.read_bytes())
        f = Fetched(adapter.source_id, path.as_uri(), datetime(2026, 12, 23, tzinfo=UTC), 200,
                    path.read_bytes(), "application/json")  # fmt: skip
        rows = [r for r in adapter.normalize(f) if r.table == "parcel_lender_listing"]
        assert len(rows) == len(body["rows"]) == 25
