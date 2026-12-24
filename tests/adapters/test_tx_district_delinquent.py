"""Delinquent rolls posted by Texas appraisal districts, on made-up rows."""

from __future__ import annotations

import io
import json
import re
import zipfile
from datetime import UTC, date, datetime
from types import SimpleNamespace
from typing import Any

import pytest

from equity.adapters.base import Fetched
from equity.adapters.tx import real_delinquent
from equity.adapters.tx.district_delinquent import (
    COLL,
    DISTRICT_DELINQUENT,
    TRW,
    AngelinaDelinquent,
    BellDelinquent,
    BrownDelinquent,
    CalhounDelinquent,
    HoodDelinquent,
    KendallDelinquent,
    RealDelinquent,
    SanPatricioDelinquent,
    TrinityDelinquent,
    WalkerDelinquent,
    bell_accounts,
    hood_accounts,
    kendall_accounts,
    pacs_accounts,
    trw_accounts,
)
from equity.adapters.tx.pacs_districts import newest_export

TODAY = date(2026, 12, 23)
AT = datetime(2026, 12, 23, tzinfo=UTC)


def _coll(**f: str) -> bytes:
    line = [" "] * 1457
    base = {"prop_id": "000000000042", "prop_type": "R", "owner": "TESTOWNER, ONE",
            "addr1": "PO BOX 1", "city": "HUNTSVILLE", "state": "TX", "zip": "77340-0001",
            "year": "2024", "due_on": "01312025", "mno_due": "0000000000010000",
            "ins_due": "0000000000000050", "code": "N"}  # fmt: skip
    for k, a, _ in COLL:
        v = {**base, **f}.get(k, "")
        line[a - 1 : a - 1 + len(v)] = list(v)
    return "".join(line).encode("cp1252")


def _tables(cls: Any, rows: list[dict[str, Any]]) -> list[tuple[str, dict[str, Any]]]:
    body = json.dumps({"file": "x", "rows": rows}).encode()
    f = Fetched(cls.source_id, "u", AT, 200, body, "application/json")
    return [(r.table, dict(r.row)) for r in cls().normalize(f)]


def test_pacs_bills_are_summed_in_cents() -> None:
    rows = pacs_accounts([
        _coll(),
        _coll(year="2019", due_on="01312020", mno_due="-1545", ins_due="0000000000005545",
              suit="T20-001", deferral_begin="01012019"),
        _coll(year="2026", due_on="01312027", mno_due="0000000099999999"),  # not yet due
        _coll(prop_id="000000000043", mno_due="0000000000000000", ins_due="0"),  # paid
        _coll(prop_id="000000000044", owner="**CONFIDENTIAL**"),
        _coll(prop_id="000000000045", prop_type="P", owner="TEST SHOP LLC"),
    ], TODAY)  # fmt: skip
    assert [r["account"] for r in rows] == ["42", "45"]
    r = rows[0]
    assert (r["amount"], r["years"], r["lawsuits"], r["deferred"]) == (
        "140.50", [2019, 2024], ["T20-001"], True)  # fmt: skip
    out = _tables(WalkerDelinquent, rows)
    inst = {x["instrument_number"]: x for t, x in out if t == "instrument"}
    assert (inst["42"]["doc_type"], str(inst["42"]["recorded_on"])) == (
        "TAX_LIEN_STATE", "2019-01-01")  # fmt: skip
    assert "lawsuit T20-001" in inst["42"]["doc_type_raw"]
    assert "real property" in inst["42"]["doc_type_raw"]
    # Only real property is linked to a parcel.
    assert [x["parcel_uid"] for t, x in out if t == "instrument_parcel"] == ["48471-42"]


def _hood(**f: str) -> dict[str, str]:
    return {"yr": "2020", "id": "R000012345", "owner_name": "TESTOWNER A", "owner_line1": "1 MAIN",
            "owner_line2": "", "owner_line3": "", "owner_city": "GRANBURY", "owner_state": "TX",
            "owner_zip": "76048", "tax": "100.00", "paid": "0", "pidt": "1/1/1900",
            "isdefer": "False", "isinstall": "False", "suitnum": "",
            "suitjdgdt": "1/1/1900", **f}  # fmt: skip


def test_hood_judgments() -> None:
    rows = hood_accounts([
        _hood(suitnum="T2021001", suitjdgdt="3/2/2022", paid="40.00"),
        _hood(yr="2021", tax="5.50", suitnum="T2021001", suitjdgdt="3/2/2022"),
        _hood(yr="9999", tax="245.00"),  # suit costs
        _hood(yr="2026", tax="900.00"),  # due January 31, 2027
        _hood(id="R000000002", suitjdgdt="3/2/2027"),  # a mistyped year
        _hood(id="N000000003", owner_name="UNKNOWN % TEST OIL CO"),
    ], TODAY)  # fmt: skip
    assert [(r["account"], r["amount"], r["judged"]) for r in rows] == [
        ("R000000002", "100.00", None), ("R000012345", "65.50", "2022-03-02")]  # fmt: skip
    out = _tables(HoodDelinquent, rows)
    inst = {x["instrument_number"]: x for t, x in out if t == "instrument"}
    j = inst["R000012345"]
    assert (j["doc_type"], str(j["recorded_on"])) == ("COURT_ORDER", "2022-03-02")
    assert inst["R000000002"]["doc_type"] == "TAX_LIEN_STATE"
    assert {x["parcel_uid"] for t, x in out if t == "instrument_parcel"} == {
        "48221-12345", "48221-2"}  # fmt: skip


def test_kendall_columns() -> None:
    row = ["clerk", "32927", "MH   ", "TESTOWNER A &", "TESTOWNER B", "1 MAIN ST", "", "BOERNE",
           "TX", "78006", "1 MAIN", "LOT 1", "1046.05", "1710.81", "2021-2025"]  # fmt: skip
    care = ["clerk", "9", "R", "TESTOWNER C", "% TESTOWNER D", *row[5:12], "10", "12", "2025-2025"]
    rows = kendall_accounts([[str(i) for i in range(15)], row, care])
    assert [(r["owner1"], r["owner2"], r["amount"], r["years"]) for r in rows] == [
        ("TESTOWNER A", "TESTOWNER B", "1046.05", [2021, 2025]),
        ("TESTOWNER C", "", "10.00", [2025])]  # fmt: skip
    assert "clerk" not in json.dumps(rows)
    out = _tables(KendallDelinquent, rows)
    assert sum(t == "instrument_party" and x["role"] == "debtor" for t, x in out) == 3
    assert [x["parcel_uid"] for t, x in out if t == "instrument_parcel"] == ["48259-9"]


def _trw(count: str = "6", due: str = "151.50") -> bytes:
    base = {"account": "42", "year": "2024", "due_date": "20250201", "owner": "TESTOWNER ONE",
            "addr2": "1 TEST ST", "city": "LUFKIN", "state": "TX", "zip": "759010000",
            "roll": "R", "agreement": "N", "levy_due": "00000010000"}  # fmt: skip
    lines = []
    for f in (
        {"year": "2019", "due_date": "20200201", "levy_due": "00000004050", "suit": "J",
         "cause": "T-1", "owner": "TESTOWNER OLD", "deferral": "D"},
        {},
        {"year": "2025", "due_date": "20260201", "levy_due": "00000000100"},  # not due that day
        {"account": "43", "roll": "M", "levy_due": "00000000500", "bankrupt": "B",
         "bankrupt_no": "B-1"},
        {"account": "44", "roll": "N", "levy_due": "00000000300", "agreement": "Y"},
        {"account": "45", "owner": "UNKNOWN", "levy_due": "00000000200"},
    ):  # fmt: skip
        line = [" "] * 534
        for k, a, _ in TRW:
            v = {**base, **f}.get(k, "")
            line[a - 1 : a - 1 + len(v)] = list(v)
        lines.append("".join(line))
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        z.writestr("usr2/act/flat404.TEST.20251104.1", "\n".join(lines) + "\n")
        z.writestr("usr2/act/tcs404p.TEST.20251104.1", f"Final Totals   {count}   999.99  {due}\n")
    return out.getvalue()


def test_trw_unpaid_levy_as_of_the_run_date() -> None:
    a, b, c = trw_accounts(_trw())
    assert (a["account"], a["amount"], a["years"], a["owner1"], a["lawsuits"], a["deferred"]) == (
        "42", "140.50", [2019, 2024], "TESTOWNER ONE", ["J T-1"], True)  # fmt: skip
    assert "bankruptcies" not in a and b["bankruptcies"] == ["B-1"] and c["installment"]
    out = _tables(AngelinaDelinquent, [a, b, c])
    inst = {x["instrument_number"]: x for t, x in out if t == "instrument"}
    assert {x["doc_type"] for x in inst.values()} == {"TAX_LIEN_STATE"}  # a suit is no judgment
    assert "mobile home" in inst["43"]["doc_type_raw"]
    assert [x["parcel_uid"] for t, x in out if t == "instrument_parcel"] == ["48005-42"]


@pytest.mark.parametrize("change", [{"count": "7"}, {"due": "151.51"}])
def test_trw_must_equal_its_report(change: dict[str, str]) -> None:
    with pytest.raises(ValueError, match="the report prints"):
        trw_accounts(_trw(**change))


def test_san_patricio_links_only_district_ids_and_takes_the_latest_run() -> None:
    a = trw_accounts(_trw())[0]
    rows = [{**a, "account": n} for n in ("0042", "R00042", "000000000000042")]
    rows.append({**a, "account": "77", "prop_type": "I"})
    out = _tables(SanPatricioDelinquent, rows)
    assert [x["parcel_uid"] for t, x in out if t == "instrument_parcel"] == ["48409-42"]
    raw = {x["instrument_number"]: x["doc_type_raw"] for t, x in out if t == "instrument"}
    assert "roll code I" in raw["77"]
    page = b"".join(b'<a href="/page/open/1/0/trwfile.%s.zip">' % n for n in (b"99", b"100"))
    s = SanPatricioDelinquent()
    s.ranges = SimpleNamespace(get=lambda _u: SimpleNamespace(status=200, content=page))  # type: ignore[assignment]
    assert s.file_url().endswith("trwfile.100.zip")


def _cells(*rows: list[tuple[int, str]]) -> list[list[tuple[float, str]]]:
    return [[(float(x), t) for x, t in row] for row in rows]


REAL = _cells(
    [(28, "Acct:"), (58, "1042"), (223, "Owner:"), (269, "TESTOWNER ONE")],
    [(28, "Legal:"), (56, "LOT 1 TEST SUBDIVISION"), (269, "PO BOX 1")],
    [(56, "BLK 2"), (269, "LEAKEY,  TX   78873")],
    [(34, "01R"), (66, "2024"), (100, "Improvement"), (477, "50.00"), (543, "40.00")],
    [(66, "2023"), (100, "Land")],  # a balance equal to the one above is left blank
    [(66, "2024"), (100, "Land"), (477, "50.00"), (543, "40.00")],
    [(382, "Totals:"), (466, "100.00"), (532, "80.00")],
    [(28, "Acct:"), (58, "1043"), (223, "Owner:"), (269, "TEST RANCH LLC")],
    [(28, "Legal:"), (56, "ABS 1")],
    [(34, "01R"), (66, "2025"), (477, "5.00"), (543, "5.00")],
    [(382, "Totals:"), (466, "5.00"), (532, "5.00")],
    [(28, "Grand Totals:"), (447, "105.00")],
    [(514, "85.00")],
    [(28, "Number of Accounts:"), (158, "2")],
)


def test_real_roll_takes_the_printed_account_total(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(real_delinquent, "_rows", lambda _pdf: iter(REAL))
    a = RealDelinquent()
    a.ranges = SimpleNamespace(get=lambda _u: SimpleNamespace(status=200, content=b""))  # type: ignore[assignment]
    rows = a.accounts("u", TODAY)
    assert [(r["account"], r["amount"], r["years"]) for r in rows] == [
        ("1042", "80.00", [2023, 2024]), ("1043", "5.00", [2025])]  # fmt: skip
    assert (rows[0]["addr1"], rows[0]["city"], rows[0]["zip"]) == ("PO BOX 1", "LEAKEY", "78873")
    out = _tables(RealDelinquent, rows)
    inst = [x for t, x in out if t == "instrument"]
    assert inst[0]["legal_desc_raw"] == "LOT 1 TEST SUBDIVISION BLK 2"
    assert [x["parcel_uid"] for t, x in out if t == "instrument_parcel"] == [
        "48385-1042", "48385-1043"]  # fmt: skip


@pytest.mark.parametrize("drop", [6, 12, 13])
def test_real_roll_must_equal_its_last_page(drop: int, monkeypatch: pytest.MonkeyPatch) -> None:
    rows = REAL[:drop] + REAL[drop + 1 :]
    monkeypatch.setattr(real_delinquent, "_rows", lambda _pdf: iter(rows))
    with pytest.raises(ValueError, match="real_accounts"):
        real_delinquent.real_accounts(b"")


def test_angelina_newest_link() -> None:
    page = b"".join(b'<a href="/files/x/trwfile.%s.zip">' % d for d in (b"120124", b"110125"))
    a = AngelinaDelinquent()
    a.ranges = SimpleNamespace(get=lambda _u: SimpleNamespace(status=200, content=page))  # type: ignore[assignment]
    assert a.file_url() == "https://www.angelinacounty.net/files/x/trwfile.110125.zip"


def test_the_newest_prior_year_roll_is_read() -> None:
    base = "https://hoodcad.net/wp-content/uploads/2026/"
    page = "".join(f'<a href="{base}{p}">Download</a>' for p in (
        "12/2026-TAXES-PAID-AND-UNPAID-12-3-2026-1.zip",
        "11/DELINQUENT-TAXES-2025-PRIOR-11-3-2026.zip",
        "12/DELINQUENT-TAXES-2025-AND-PRIOR-12-3-2026.zip"))  # fmt: skip
    got = newest_export(page, HoodDelinquent.page, HoodDelinquent.link)
    assert got == base + "12/DELINQUENT-TAXES-2025-AND-PRIOR-12-3-2026.zip"
    sheet = "https://kendallad.org/wp-content/uploads/2026/12/Kendall-County-as-of-11-30-26.xlsx"
    page = f'<a href="{sheet}">Delinquent Tax Roll</a>'
    k = KendallDelinquent
    assert newest_export(page, k.page, k.link, k.anchor) == sheet
    up = "/wp-content/uploads/2026/11/"
    for c, f in ((CalhounDelinquent, "Delinquent-Tax-Roll-as-of-November-8-2026.zip"),
                 (TrinityDelinquent, "DTR-AS-OF-11.02.2026.zip")):  # fmt: skip
        page = f'<a href="{up}2026-PAID-UNPAID.zip">Roll</a><a href="{up}{f}">Delinquent</a>'
        assert (newest_export(page, c.page, c.link) or "").endswith(f)
    assert len({c.county for c in DISTRICT_DELINQUENT}) == 11


def test_bell_condensed_roll() -> None:
    head = ["prop_id", "prop_type", "Base_Tax_Due", "years_owed", "situs_address", "situs_city",
            "situs_state", "situs_zip", "Ownr_Name", "Ownr_Addr", "DataDate"]  # fmt: skip
    a = ["0000000005", "R", "1071.7", "20252024", "5 OAK", "KILLEEN", "TX", "76542",
         "TESTOWNER, ONE", "1  MAIN ST KILLEEN, TX 76542", "2026-12-21"]  # fmt: skip
    b = ["0000000006", "P", "20", "2019", "", "", "", "", "TESTOWNER CO",
         "PO BOX 1 OTHERTOWN, NY 10001-0001", "2026-12-21"]  # fmt: skip
    gone = [*b[:8], "UNKNOWN", *b[9:]]
    x, y = bell_accounts([head, a, b, gone])
    [cut] = bell_accounts([head, [*a[:3], "20252024202320199680", *a[4:]]])
    assert cut["years"] == [2023, 2024, 2025] and cut["years_cut"] and not x["years_cut"]
    [raw] = [r for t, r in _tables(BellDelinquent, [cut]) if t == "instrument"]
    assert "cut off" in raw["doc_type_raw"] and str(raw["recorded_on"]) == "2023-01-01"
    assert (x["account"], x["amount"], x["years"], x["addr1"], x["city"], x["zip"]) == (
        "5", "1071.70", [2024, 2025], "1 MAIN ST", "KILLEEN", "76542")  # fmt: skip
    assert (y["addr1"], y["city"], y["state"]) == ("PO BOX 1 OTHERTOWN", "", "NY")
    out = _tables(BellDelinquent, [x, y])
    assert [r["parcel_uid"] for t, r in out if t == "instrument_parcel"] == ["48027-5"]
    with pytest.raises(ValueError, match="does not read"):
        bell_accounts([head, [*a[:3], "202", *a[4:]]])


def test_brown_link_and_member() -> None:
    assert BrownDelinquent.link.search("/f/2026/12/Brown-CAD-Delq-12-8-2026-with-Layout.zip")
    names = ["brown cad delq 12-8-2026.txt", "brown cad delq totals 12-8-2026.txt"]
    assert [n for n in names if re.fullmatch(BrownDelinquent.member, n)] == names[:1]
    assert re.fullmatch(CalhounDelinquent.member, "coll_dat.txt")
