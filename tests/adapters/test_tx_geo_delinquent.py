"""Kerr and Red River delinquent rolls, on made-up rows."""

from __future__ import annotations

import io
import zipfile
from datetime import date
from types import SimpleNamespace
from typing import Any

import pytest

from equity.adapters.tx.geo_delinquent import (
    MM,
    MR,
    KerrDelinquent,
    RedRiverDelinquent,
    geo_ids,
    kerr_accounts,
    kerr_name,
    red_river_accounts,
)

TODAY = date(2026, 12, 23)


def _line(width: int, geo: str, spans: dict[str, tuple[int, int]], **values: str) -> str:
    out = list(geo.ljust(width))
    for k, v in values.items():
        a, b = spans[k]
        out[a:b] = list(v.ljust(b - a)[: b - a])
    return "".join(out)


def _zip(printed: str = "2024\t2\t30.25\r\n2026\t1\t99.00") -> bytes:
    mm = [_line(950, "0-00001-00000-0010-00", MM, owner1="TESTOWNER ANN", addr1="% PAT TESTOWNER",
                addr2="1 TEST ST", city="TESTVILLE", state="TX", zip="75000", legal="LOT 1"),
          _line(950, "0-00002-00000-0010-00", MM, owner1="UNKNOWN OWNER", addr1="1 TEST ST"),
          _line(950, "0-00003-00000-0010-00", MM, owner1="TESTOWNER", addr1="PO 1")]  # fmt: skip
    mr = [("0-00001-00000-0010-00", "2024", "000000020.25", "02/01/2025"),
          ("0-00002-00000-0010-00", "2024", "000000010.00", "02/01/2025"),
          ("0-00003-00000-0010-00", "2026", "000000099.00", "02/01/2027")]  # fmt: skip
    bills = [_line(224, g, MR, year=y, due=d, late_from=t) for g, y, d, t in mr]
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        z.writestr("MM121926.DAT", "\r\n".join(mm))
        z.writestr("MR121926.DAT", "\r\n".join(bills))
        z.writestr("MS121926.DAT", f"Year\tCount\tAmountDue\r\n{printed}\r\nALL\t3\t129.25\r\n")
    return out.getvalue()


def test_red_river_past_due_bills() -> None:
    [a] = red_river_accounts(_zip(), TODAY)  # not the unknown owner, not the bill due in February
    assert (a["account"], a["owner1"], a["amount"], a["years"]) == (
        "0-00001-00000-0010-00", "TESTOWNER ANN", "20.25", [2024])  # fmt: skip
    assert (a["addr1"], a["addr2"], a["city"], a["legal"]) == (
        "% PAT TESTOWNER", "1 TEST ST", "TESTVILLE", "LOT 1")  # fmt: skip
    with pytest.raises(ValueError, match="2024"):
        red_river_accounts(_zip("2024\t2\t30.26\r\n2026\t1\t99.00"), TODAY)


def _kerr(geo: str, year: int, due: int, pieces: tuple[str, str, str, str],
          late: str = "01312026") -> list[str]:  # fmt: skip
    packed = "0" * 44 + "GKR  " + str(year) + "0" * 42 + late
    unpaid = f"{500:016}{300:016}{due:016}{'-01':>16}" + "SF15      07-000-A"
    return [geo, "0" * 11 + "7" + pieces[0], *pieces[1:], "", "1 TEST ST", "TESTVILLE", "TX",
            "75000" + " " * 45 + "X", "YLOT 1, TEST ADDN", packed, unpaid, "0", "FL",
            *"0000", '"']  # fmt: skip


def test_kerr_csv_pieces() -> None:
    pieces = ("TESTOWNER,", "ANN &", "B", "OB")
    ids = geo_ids([{"GEO_ID": "0001-0001-000001", "PROP_ID": "5",
                    "OWNER_NAME": "TESTOWNER, ANN & BOB"},
                   {"GEO_ID": "0001-0001-000002", "PROP_ID": "6"},
                   {"GEO_ID": "0001-0001-000002", "PROP_ID": "7"}])  # fmt: skip
    assert ids == {"0001-0001-000001": ("5", "TESTOWNER, ANN & BOB")}  # one property per id
    rows = [_kerr("0001-0001-000001", 2024, 1001, pieces),
            _kerr("0001-0001-000001", 2025, 1001, pieces),
            _kerr("0001-0001-000001", 2026, 9999, pieces, late="01312027"),
            _kerr("P10", 2025, 501, ("TESTCO", "", "", ""))]  # fmt: skip
    a, p = kerr_accounts(rows, ids, TODAY)
    assert (a["owner1"], a["amount"], a["years"], a["lawsuits"], a["codes"]) == (
        "TESTOWNER, ANN & BOB", "20.00", [2024, 2025], ["07-000-A"], ["SF15"])  # fmt: skip
    assert (a["legal"], a["zip"], p["prop_type"], p["owner1"]) == (
        "LOT 1, TEST ADDN", "75000", "P", "TESTCO")  # fmt: skip
    # a short piece ended in a space; after a full one the space is lost and stays lost
    assert kerr_name(["TESTOWNER", "ANN", "", ""]) == "TESTOWNER ANN"
    assert kerr_name(["TESTOWNER,", "ANN &", "B", "OB"]) == "TESTOWNER, ANN & B OB"
    with pytest.raises(ValueError, match="layout"):
        kerr_accounts([["x"] * 20], ids, TODAY)


@pytest.mark.parametrize(("cls", "links", "want"), [
    (KerrDelinquent, ("/tax/docs/K Co &amp; coll_dat - 12-03-2026.csv",
                      "/tax/docs/K Co &amp; coll_dat - 01-05-2026.csv"),
     "/tax/docs/K%20Co%20&%20coll_dat%20-%2012-03-2026.csv"),
    (RedRiverDelinquent, ("/u/TaxRoll_RedRiver_Flat_V1_2026_11_28.zip",
                          "/u/TaxRoll_RedRiver_Flat_V1_2026_12_19.zip"),
     "/u/TaxRoll_RedRiver_Flat_V1_2026_12_19.zip"),
])  # fmt: skip
def test_the_newest_file_and_the_parcel_id(
    cls: Any, links: tuple[str, ...], want: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    a = cls()
    page = "".join(f'<a href="{x}">roll</a>' for x in links).encode()
    monkeypatch.setattr(a.ranges, "get", lambda _u: SimpleNamespace(status=200, content=page))
    assert a.file_url().endswith(want) and a.file_url().startswith("https://")
    monkeypatch.setattr(a, "ids", lambda: {"1-1": ("5", "")})
    monkeypatch.setattr(a, "read", lambda *_: [{"account": "1-1"}, {"account": "P1"}])
    linked, other = a.accounts("https://example.test/x", TODAY)
    assert a.parcel_key(linked) == "5" and a.parcel_key(other) is None
