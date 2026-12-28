"""PDF and HTML lists of judgments and tax warrants: sheriff sale lists (Grant and Morgan
County IN), sheriff's sale notices (Douglas County CO) and the Oklahoma Tax Commission Top
100, plus the PDF reading they need (the transformation matrix, Form XObjects)."""

from __future__ import annotations

import zlib
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
import yaml

from equity.adapters import liens
from equity.adapters.base import Fetched, FetchRequest
from equity.adapters.liens import (
    LIENS_DIR,
    html_blocks,
    lien_adapter_for,
    load_lien_config,
    notice_text,
    split_address,
)
from equity.adapters.pdf_table import Text, page_texts
from equity.config import CONFIG_DIR
from tests.adapters.test_liens import _cfg, _client, _pdf, _rows_of

FIX = Path(__file__).parents[1] / "fixtures" / "adapters"


def _stream(n: int, data: bytes, extra: bytes = b"") -> bytes:
    body = zlib.compress(data)
    return b"%d 0 obj <<%s/Filter/FlateDecode/Length %d>>stream\n%s\nendstream endobj" % (
        n, extra, len(body), body)  # fmt: skip


def test_text_is_placed_through_the_ctm_and_inside_form_xobjects() -> None:
    """A spreadsheet export positions each cell with 'q ... cm' (its text matrix stays at the
    origin), and a word processor pastes a table as a Form XObject drawn with Do whose font's
    ToUnicode maps a range of codes to a list of characters."""
    page = (b"q 1 0 0 1 100 200 cm BT 10 0 0 10 0 0 Tm /F1 1 Tf (HELLO) Tj ET Q "
            b"q 1 0 0 1 300 0 cm /Fm1 Do Q")  # fmt: skip
    form = b"BT /F2 1 Tf 10 0 0 10 5 7 Tm <0102> Tj ET"
    cmap = b"begincmap 1 beginbfrange <01> <02> [<0041> <0042>] endbfrange endcmap"
    objs = [
        b"1 0 obj <</Type/Catalog/Pages 2 0 R>> endobj",
        b"2 0 obj <</Type/Pages/Kids[3 0 R]/Count 1>> endobj",
        b"3 0 obj <</Type/Page/Resources<</Font<</F1 4 0 R>>/XObject<</Fm1 6 0 R>>>>"
        b"/Contents 5 0 R>> endobj",
        b"4 0 obj <</Type/Font/Subtype/TrueType>> endobj",
        _stream(5, page),
        _stream(
            6,
            form,
            b"/Type/XObject/Subtype/Form/Matrix[2 0 0 2 0 0]/Resources<</Font<</F2 7 0 R>>>>",
        ),
        b"7 0 obj <</Type/Font/Subtype/TrueType/ToUnicode 8 0 R>> endobj",
        _stream(8, cmap),
    ]
    pdf = b"%PDF-1.4\n" + b"\n".join(objs) + b"\n%%EOF"
    assert [(t.x, t.y, t.text) for t in page_texts(pdf)] == [
        (100.0, 200.0, "HELLO"), (310.0, 14.0, "AB")]  # fmt: skip


def _list_cfg(tmp_path: Path, **over: Any) -> Path:
    base: dict[str, Any] = {"portal": None, "dataset": None, "parcel": None,
                            "released_on": None, "state": "IN", "county_fips": "18053"}  # fmt: skip
    return _cfg(tmp_path, **{**base, **over})


def test_grant_style_sheriff_sale_list(tmp_path: Path) -> None:
    """The sale date prints on a day's first line only (fill_down); a status after the name
    is cut into sale_note and a 'RESET TO' line is dropped; 'street, CITY' is split."""
    cfg = _list_cfg(
        tmp_path, api="pdf", url="https://g.test/list.pdf", header="DATE",
        pdf_columns={"names": ["date", "name", "address", "judgment"], "cuts": [80, 200, 330],
                     "require": {"name": r"\S", "judgment": r"^\$\s*[0-9,]+\.[0-9]{2}$"}},
        fill_down=["date"], us_dates=["date"],
        split_note={"field": "name", "pattern": r"\s*(-\s*(CANCELL?ED|RESET\b.*)|\*+)\s*$",
                    "into": "sale_note"},
        skip_rows={"sale_note": "^RESET"},
        address_split={"field": "address", "prefix": "p_", "form": "street_city"},
        date_field="date", uid=["name", "address"], amount="judgment", doc_type="EXECUTION",
        parties=[{"role": "debtor", "name": "name",
                  "address": {"line1": "p_line1", "city": "p_city", "state_const": "IN"}}],
    )  # fmt: skip
    cls = lien_adapter_for(load_lien_config(cfg))
    pdf = _pdf([(36, 700, "DATE"), (90, 700, "NAME"), (210, 700, "ADDRESS  JUDGMENT"),
                (36, 680, "9/2/2026"), (90, 680, "DOE, JANE-"), (150, 680, "CANCELLED"),
                (210, 680, "1 MAIN ST, MARION"), (340, 680, "$1,000.00"),
                (90, 668, "ROE, RICK-"), (150, 668, "RESET TO 9/30/2026"),
                (210, 668, "2 ELM ST, MARION"), (340, 668, "$5.00"),
                (36, 656, "9/30/2026"), (90, 656, "ROE, RICK"), (150, 656, "**"),
                (210, 656, "2 ELM ST, MARION"), (335, 656, "$ 7,000.00"),
                (36, 630, "** ROE SALE RESET, JUDGMENT CORRECTED**")])  # fmt: skip
    out = _rows_of(cls, {"list.pdf": pdf})
    inst = {r["instrument_number"]: r for t, r in out if t == "instrument"}
    assert {k: (str(v["recorded_on"]), str(v["principal_amount"])) for k, v in inst.items()} == {
        "DOE, JANE-1 MAIN ST, MARION": ("2026-09-02", "1000.00"),
        "ROE, RICK-2 ELM ST, MARION": ("2026-09-30", "7000.00")}  # fmt: skip
    assert {r["line1"]: r["city"] for t, r in out if t == "address"} == {
        "1 MAIN ST": "MARION", "2 ELM ST": "MARION"}  # fmt: skip
    assert split_address("NO COMMA HERE", "street_city")["line1"] == "NO COMMA HERE"


MORGAN = b"""<html><body><main><p>NAME OF DEFENDANT<br />ADDRESS OF PROPERTY<br />DATE</p>
<p>Ann Lee----------<strong>CANCELLED</strong><br />1 Big Bend Road<br />Martinsville<br />
November 9, 2026<br />$107,563.33<br />Brock &amp; Scott<br />844-856-6646</p>
<p>Acme Investments, Bo Ray&nbsp;<br />12 Lake Hart<br />Mooresville<br />January 25, 2027<br />
$170,387.77<br />Hocker Law, LLC<br />317-505-0453</p>
<p><strong>* All sales are held at 2:00 p.m.</strong><br />* Cashier's check only.</p>
</main></body></html>"""


def test_morgan_style_paragraph_list(tmp_path: Path) -> None:
    names = ["name", "street", "city", "sale_date", "judgment", "attorney", "phone"]
    need = {"sale_date": r"[0-9]{4}$", "judgment": r"^\$[0-9,]+\.[0-9]{2}$"}
    assert len(html_blocks(MORGAN, names, need)) == 3  # the header row and two sales
    cfg = _list_cfg(
        tmp_path, api="html", url="https://m.test/sales", county_fips="18109",
        html_blocks={"names": names, "require": need},
        split_note={"field": "name", "pattern": r"\s*-+\s*CANCELL?ED\b.*$", "into": "note"},
        text_dates=["sale_date"], date_field="sale_date", uid=["name", "street"],
        amount="judgment", doc_type="EXECUTION",
        parties=[{"role": "debtor", "name": "name", "split": ", ",
                  "address": {"line1": "street", "city": "city", "state_const": "IN"}}],
    )  # fmt: skip
    cls = lien_adapter_for(load_lien_config(cfg))
    out = _rows_of(cls, {"m.test/sales": MORGAN})
    inst = sorted((r for t, r in out if t == "instrument"), key=lambda r: r["instrument_number"])
    assert [(str(r["recorded_on"]), str(r["principal_amount"])) for r in inst] == [
        ("2027-01-25", "170387.77"), ("2026-11-09", "107563.33")]  # fmt: skip
    assert sorted(r["raw_name"] for t, r in out if t == "party") == [
        "Acme Investments", "Ann Lee", "Bo Ray"]  # fmt: skip


def test_html_blocks_reads_the_named_element() -> None:
    """A bulleted list (tag: li) gives a row per matching <li>; the default still reads <p>."""
    page = (b"<ul><li><a href='/x'>Home</a></li><li>ANN LEE &#8211; A010 Case 1 $5.00</li>"
            b"<li>BO RAY &#8211; A020 Case 2 $7.50</li></ul><p>Total $12.50</p>")  # fmt: skip
    need = {"entry": r"\$[0-9]+\.[0-9]{2}$"}
    assert html_blocks(page, ["entry"], need, "li") == [
        ["entry"],
        ["ANN LEE \u2013 A010 Case 1 $5.00"],
        ["BO RAY \u2013 A020 Case 2 $7.50"],
    ]
    assert html_blocks(page, ["entry"], need) == [["entry"], ["Total $12.50"]]


def test_ok_style_warrants_group_co_obligors(tmp_path: Path) -> None:
    """A reference number is a case key plus a party suffix: the co-obligors' lines (no
    amount) and the export's repeated blocks merge into the taxpayer's one warrant."""
    cfg = _list_cfg(
        tmp_path, api="pdf", url="https://o.test/Top100.pdf", state="OK", county_fips="40",
        header="REFERENCE NUMBER",
        pdf_columns={"names": ["ref", "name", "tax_type", "amount"], "cuts": [150, 300, 400],
                     "require": {"ref": "^[A-Z0-9]{5,}$", "tax_type": r"\S"}},
        regex_fields={"key": {"field": "ref", "pattern": "^([A-Z]{3}[0-9]{10})[0-9]{2}$"}},
        listed_on="listed", date_field="listed", uid="key", amount="amount",
        doc_type="TAX_LIEN_STATE", parties=[{"role": "debtor", "name": "name"}],
    )  # fmt: skip
    cls = lien_adapter_for(load_lien_config(cfg))
    rows = [("STS199600037000", "ACME INC", "Sales", "2620423.55"),
            ("STS199600037001", "BO RAY", "Sales", ""), ("STS199600037000", "ACME INC", "Sales",
            "2620423.55"), ("376045568", "OLD CO", "Withholding", "955069.12")]  # fmt: skip
    lines = [(36, 720, "TOP 100"), (36, 700, "REFERENCE NUMBER"), (160, 700, "NAME")]
    for i, row in enumerate(rows):
        lines += [(x, 680 - 12 * i, v) for x, v in zip((36, 160, 310, 410), row, strict=True) if v]
    out = _rows_of(cls, {"Top100.pdf": _pdf(lines)})
    inst = {r["instrument_number"]: str(r["principal_amount"]) for t, r in out
            if t == "instrument"}  # fmt: skip
    assert inst == {"STS1996000370": "2620423.55", "376045568": "955069.12"}
    assert sorted(r["raw_name"] for t, r in out if t == "party") == ["ACME INC", "BO RAY",
                                                                       "OLD CO"]  # fmt: skip


def test_douglas_style_notice_one_row_per_file(tmp_path: Path) -> None:
    """A word processor splits words across runs and prints its own spaces, so a line's runs
    join with no space added; a notice with no text layer (a scan) gives no row."""
    page = (b'<a href="https://d.test/documents/sheriff-sale-26000170.pdf/">a</a>'
            b'<a href="https://d.test/documents/26002185-notice-of-sheriff-sale.pdf/">b</a>'
            b'<a href="https://d.test/documents/guidelines.pdf/">c</a>')  # fmt: skip
    cfg = _list_cfg(
        tmp_path, api="pdf", url="https://d.test/sales/", state="CO", county_fips="08035",
        header="SHERIFF",
        link_from={"page": "https://d.test/sales/", "all": True,
                   "pattern": r"/documents/(?:[a-z-]*?)([0-9]{8})(?:-[a-z-]+)?\.pdf/?$"},
        pdf_fields={"fields": {"sale_no": r"SALE NO\.?\s*([0-9]{6,})",
                               "defendants": r"v\.\s+(.+?)\s+Defendant",
                               "entered_on": r"entered on\s+([A-Za-z]+ [0-9]{1,2}, [0-9]{4})",
                               "amount": r"amount of\s*(\$[0-9,]+\.[0-9]{2})"},
                    "require": ["sale_no", "defendants", "entered_on"]},
        text_dates=["entered_on"], date_field="entered_on", uid="sale_no", amount="amount",
        doc_type="EXECUTION", parties=[{"role": "debtor", "name": "defendants", "split": ";"}],
    )  # fmt: skip
    cls = lien_adapter_for(load_lien_config(cfg))
    notice = _pdf([(36, 700, "SHERIFF'S SALE NO. 26000170"), (36, 680, "Plain"),
                   (60, 680, "tiff: v. ANN "), (110, 680, "LEE; BO RAY Defendant(s)"),
                   (36, 660, "Decree enter"), (90, 660, "ed on December 11, 2025, the"),
                   (36, 640, "amount of $423,251.60")])  # fmt: skip
    assert "tiff: v. ANN LEE; BO RAY Defendant(s) Decree entered on" in notice_text(notice)
    client = _client({"d.test/sales/": page, "sheriff-sale-26000170.pdf": notice,
                      "26002185-notice": _pdf([])})  # fmt: skip
    a = cls(client)
    assert list(a.partitions()) == [{"file": "26000170"}, {"file": "26002185"}]
    one = [(r.table, dict(r.row)) for r in a.normalize(a.fetch(FetchRequest({"file": "26000170"})))]
    (inst,) = [r for t, r in one if t == "instrument"]
    assert (inst["instrument_number"], str(inst["recorded_on"]), str(inst["principal_amount"])) == (
        "26000170", "2025-12-11", "423251.60")  # fmt: skip
    assert sorted(r["raw_name"] for t, r in one if t == "party") == ["ANN LEE", "BO RAY"]
    scan = a.fetch(FetchRequest({"file": "26002185"}))
    assert list(a.normalize(scan)) == []


def test_manitowoc_style_page_joins_every_sale_table(tmp_path: Path) -> None:
    """One small table per month: html_tables joins the rows with the right number of cells
    that match `require`, so headings and other tables on the page are left out."""
    page = (b"<html><body><table><tr><td>Menu</td><td>x</td></tr></table>"
            b"<table><tr><th>Date</th><th>Property</th><th>Status</th></tr>"
            b"<tr><td>1/5/2027</td><td>1 Main St</td><td>Cancelled</td></tr></table>"
            b"<table><tr><td>2/9/2027</td><td>2 Oak Ave</td><td></td></tr>"
            b"<tr><td>No sales in March</td></tr></table></body></html>")  # fmt: skip
    cfg = _list_cfg(
        tmp_path, api="html", url="https://w.test/sales", state="WI", county_fips="55071",
        adapter_version="2",
        html_tables={"names": ["sale_date", "address", "status"],
                     "require": {"sale_date": r"^[0-9]+/"}},
        us_dates=["sale_date"], date_field="sale_date", uid=["sale_date", "address"],
        amount=None, doc_type="EXECUTION",
        forced_sale={"sale_type": "mortgage_judicial", "date": "sale_date",
                     "status": {"field": "status", "map": {"cancel": "cancelled"},
                                "default": "scheduled"}},
        parties=[{"role": "other", "const": "CITED PROPERTY",
                  "address": {"line1": "address", "state_const": "WI"}}],
    )  # fmt: skip
    out = _rows_of(lien_adapter_for(load_lien_config(cfg)), {"w.test/sales": page})
    assert sorted((str(r["scheduled_on"]), r["status"]) for t, r in out if t == "forced_sale") == [
        ("2027-01-05", "cancelled"), ("2027-02-09", "scheduled")]  # fmt: skip
    assert len([r for t, r in out if t == "instrument"]) == 2


def test_pdf_columns_may_move_from_file_to_file(tmp_path: Path) -> None:
    """Winona County's yearly lists: `cuts` and `require` keyed by the config's `files`."""
    cfg = _list_cfg(
        tmp_path, api="pdf", url="https://w.test/2026.pdf", state="MN", county_fips="27169",
        header="Date", files={"2025": "https://w.test/2025.pdf", "2026": "https://w.test/2026.pdf"},
        pdf_columns={"names": ["listing", "name"], "cuts": {"2025": [200], "2026": [300]},
                     "require": {"2025": {"listing": r"^[0-9/]+/2025 "},
                                 "2026": {"listing": r"^[0-9/]+/2026 "}}},
        regex_fields={"sold": {"field": "listing", "pattern": r"^(\S+)"}}, us_dates=["sold"],
        date_field="sold", uid="listing", amount=None, doc_type="LIS_PENDENS",
        parties=[{"role": "debtor", "name": "name"}],
    )  # fmt: skip
    old = _pdf([(36, 700, "Date"), (36, 680, "3/4/2025 1 Elm St"), (210, 680, "ANN LEE"),
                (36, 660, "1/6/2026 2 Elm St"), (210, 660, "BO RAY")])  # fmt: skip
    new = _pdf([(36, 700, "Date"), (36, 680, "1/6/2026 2 Elm"), (250, 680, "St"),
                (310, 680, "BO RAY")])  # fmt: skip
    a = lien_adapter_for(load_lien_config(cfg))(_client({"2025.pdf": old, "2026.pdf": new}))
    got = {}
    for part in a.partitions():
        rows = [(r.table, dict(r.row)) for r in a.normalize(a.fetch(FetchRequest(part)))]
        got[part["file"]] = [r["raw_name"] for t, r in rows if t == "party"]
    assert got == {"2025": ["ANN LEE"], "2026": ["BO RAY"]}


@pytest.mark.parametrize(
    ("source_id", "count", "doc_type", "debtors"),
    [
        ("il.adams.sheriff_sales", 7, "EXECUTION", True),
        ("in.hancock.sheriff_sales", None, "EXECUTION", True),
        ("il.kane.sheriff_sales", 15, "EXECUTION", False),
        ("mn.lake.foreclosure_sales", 15, "LIS_PENDENS", True),
        ("mn.sherburne.foreclosure_sales", 15, "LIS_PENDENS", True),
        ("mn.winona.foreclosure_sales", 15, "LIS_PENDENS", True),
        ("mn.wright.foreclosure_sales", 15, "LIS_PENDENS", True),
        ("wi.columbia.sheriff_sales", 5, "EXECUTION", None),
        ("wi.manitowoc.sheriff_sales", None, "EXECUTION", False),
        ("wi.ozaukee.sheriff_sales", 7, "EXECUTION", False),
        ("wi.wood.sheriff_sales", 9, "EXECUTION", None),
    ],
)
def test_midwest_sheriff_sale_fixtures(
    source_id: str, count: int | None, doc_type: str, debtors: bool | None
) -> None:
    """Each sale is one instrument and one forced sale; a list that prints no names cites the
    property and never makes a debtor. (None: the masked caption no longer has its 'v.'.)"""
    cls = lien_adapter_for(load_lien_config(LIENS_DIR / f"{source_id}.yaml"))
    out: list[tuple[str, dict[str, Any]]] = []
    for path in sorted((FIX / source_id).glob("*.json")):
        got = Fetched(source_id, path.as_uri(), datetime(2026, 12, 23, tzinfo=UTC), 200,
                      path.read_bytes(), "application/json")  # fmt: skip
        out += [(r.table, dict(r.row)) for r in cls().normalize(got)]
    inst = [r for t, r in out if t == "instrument"]
    sales = [r for t, r in out if t == "forced_sale"]
    assert inst and len(sales) == len(inst) and count in (None, len(inst))
    assert {r["doc_type"] for r in inst} == {doc_type}
    assert all(r["recorded_on"] and str(r["recorded_on"]) >= "2016-12-11" for r in inst)
    assert {r["status"] for r in sales} <= {"scheduled", "postponed", "held", "cancelled",
                                            "unknown"}  # fmt: skip
    roles = {r["role"] for t, r in out if t == "instrument_party"}
    if debtors is not None:
        assert ("debtor" in roles) is debtors
        assert [r for t, r in out if t == "address"]


def _notice(sid: str, lines: list[str], monkeypatch: pytest.MonkeyPatch) -> dict[str, str]:
    spec = yaml.safe_load((CONFIG_DIR / f"liens/{sid}.yaml").read_text(encoding="utf-8"))
    monkeypatch.setattr(liens, "_block_lines",
                        lambda *_: [[Text(0.0, 0.0, t, 0)] for t in lines])  # fmt: skip
    head, row = liens.pdf_block_rows(b"", spec["pdf_blocks"])
    return dict(zip(head, row, strict=True))


def test_henry_sheriff_notice_names_run_over_the_lines_above_their_label(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    row = _notice("oh.henry.sheriff_sales", [
        "TUESDAY, MAY 8, 2018 AND TUESDAY, MAY 22, 2018 (IF NEEDED)",
        "FIRST FLOOR 10:00 AM", "TESTBANK ", "MORTGAGE ", "PLAINTIFF:LLC",
        "TESTOWNER A, ", "DEFENDANT:ET AL", "CASE #:18CV0001", "ADDRESS:1 TEST ST, NAPOLEON",
        "PARCEL #:11-222222.0100; 11-222222.0200", "APPRAISED: $1.00", "START BID:$1.00",
        "PLAINTIFF ATTORNEY:TESTCOUNSEL", "SALE STATUS:WITHDRAWN 05/04/18",
    ], monkeypatch)  # fmt: skip
    assert (row["sale_day"], row["plaintiff"], row["defendant"], row["case_number"]) == (
        "MAY 8, 2018", "TESTBANK MORTGAGE LLC", "TESTOWNER A, ET AL", "18CV0001")  # fmt: skip
    assert (row["address"], row["outcome"]) == ("1 TEST ST, NAPOLEON", "WITHDRAWN 05/04/18")
    assert row["parcels"] == "11-222222.0100; 11-222222.0200"


def test_henry_tax_sale_notice(monkeypatch: pytest.MonkeyPatch) -> None:
    row = _notice("oh.henry.tax_sales", [
        "DELINQUENT LAND TAX SALES", "PLAINTIFFTESTCLERK, TREASURER", "DEFENDANTTESTOWNER B, ",
        "UNKNOWN HEIRS", "CASE #:18CV0002", "FIRST SALE DATE:TUESDAY, JULY 10, 2018",
        "SECOND SALE DATE:TUESDAY, JULY 24, 2018", "PARCEL NUMBERADDRESSAMOUNT OF JUDGMENT",
        "11-222222.0300 1 TEST RD, NAPOLEON$1,234.56", "SALE STATUS:SOLD TO 3PARTY FOR $6,000.00",
    ], monkeypatch)  # fmt: skip
    assert (row["sale_day"], row["defendant"]) == ("JULY 10, 2018", "TESTOWNER B, UNKNOWN HEIRS")
    assert (row["case_number"], row["parcel"], row["address"], row["amount"]) == (
        "18CV0002", "11-222222.0300", "1 TEST RD, NAPOLEON", "$1,234.56")  # fmt: skip
    assert row["outcome"] == "SOLD TO 3PARTY FOR $6,000.00"


def test_coshocton_past_sales_name_printed_in_the_parcel_run(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    config = yaml.safe_load(
        (CONFIG_DIR / "liens" / "oh.coshocton.sheriff_sales.yaml").read_text(encoding="utf-8")
    )
    page = [
        [(3, "2020 CI 0001"), (56, "001-00000001-00-   Tester, Ann ( Del Tax )"), (262, "1 CR 1"),
         (333, "Warsaw"), (492, "$1,000.00 9/4/2020 & 9/18/2020"), (638, "no bid")],
        [(56, "001-00000002-00")],
        [(3, "20CI0002"), (56, "001-00000003-00"), (126, "Tester, Bob"), (262, "2 CR 2"),
         (333, "Warsaw"), (532, "9/4/2020 & 9/18/2020"), (638, "Buyer"), (744, "$12,34.00")],
    ]  # fmt: skip
    runs = [[Text(x, 100.0 - i, s, 0) for x, s in line] for i, line in enumerate(page)]
    monkeypatch.setattr(liens, "_block_lines", lambda *_: runs)
    head, *rows = liens.pdf_block_rows(b"", config["pdf_blocks"])
    first, second = (dict(zip(head, r, strict=True)) for r in rows)
    assert (first["owner"].strip(), first["second_parcel"]) == ("Tester, Ann", "001-00000002-00")
    assert (first["purchaser"], first["price"], first["sale_day"]) == ("no bid", "", "9/4/2020")
    assert (second["owner"].strip(), second["tax_foreclosure"]) == ("Tester, Bob", "")
    assert second["price"] == ""  # a misprinted amount is not guessed at
