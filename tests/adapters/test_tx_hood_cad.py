"""Hood CAD transfer history: untyped rows, real property only, nobody as a grantor."""

from __future__ import annotations

import io
import zipfile
from pathlib import Path

import pytest

from equity.adapters.base import FetchRequest
from equity.adapters.tx.hood_cad import HoodTransfers
from tests.adapters.test_tx_district_exports import _Fake, _rows


def test_hood_transfers(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    lines = [
        "websale_id,websale_seq,websale_dt,websale_deeddate,websale_deedpage,websale_deedvol,"
        "websale_grantor,websale_instrument",
        "R000010000,1,3/1/2021 12:00:00 AM,3/4/2021 12:00:00 AM,,,TESTOWNER  ONE,2021-0000001",
        "R000010000,2,5/2/2022 12:00:00 AM,5/2/2022 12:00:00 AM,,,** NO PREVIOUS OWNER **,P-001",
        "R000010001,3,5/2/2022 12:00:00 AM,5/2/5202 12:00:00 AM,,,TESTOWNER TWO,2022-0000002",
        "R000010001,4,5/2/2001 12:00:00 AM,5/2/2001 12:00:00 AM,,,TESTOWNER TWO,2001-0000002",
        "M000000030,5,5/2/2022 12:00:00 AM,5/2/2022 12:00:00 AM,,,TESTOWNER SIX,2022-0000003",
    ]
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(HoodTransfers.member, "\r\n".join(lines))
    url = "https://hoodcad.net/f/2026-CERTIFIED-WEB-FILE-TAXPAYER-COPY.zip"
    page = f'<a href="{url}">Certified Roll</a><a href="/f/2025-App-Roll.zip">2025</a>'
    monkeypatch.setattr(HoodTransfers, "cache_dir", tmp_path)
    a = HoodTransfers(_Fake({HoodTransfers.page: page.encode()}, {url: buf.getvalue()}))
    out = list(a.normalize(a.fetch(FetchRequest({"slice": "0", "slices": "1"}))))

    got = {
        (r["instrument_number"], r["doc_type"], str(r["executed_on"]))
        for r in _rows(out, "instrument")
    }
    assert got == {
        ("2021-0000001", "OTHER", "2021-03-01"),
        ("CAD transfer 10000 2022-05-02", "OTHER", "None"),
    }
    assert [r["raw_name"] for r in _rows(out, "party")] == ["TESTOWNER ONE"]
    assert {r["parcel_uid"] for r in _rows(out, "instrument_parcel")} == {"48221-10000"}
