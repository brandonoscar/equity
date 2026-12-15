"""Sheriff and constable sales under a writ of execution (Duval, Palm Beach, Tarrant Pct. 3,
Fort Bend Pcts. 1 and 3): notice parsing, court rows, fetch with a fake client, fixtures.
Offline."""

from __future__ import annotations

import json
from collections import Counter
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from equity.adapters.base import Fetched, FetchRequest
from equity.adapters.fl.duval_sheriff_sales import DuvalSheriffWritSales, notice_text
from equity.adapters.fl.duval_sheriff_sales import parse_notice as duval_parse
from equity.adapters.fl.palm_beach_sheriff_sales import (
    PalmBeachSheriffWritSales,
    listing_rows,
    property_address,
)
from equity.adapters.fl.palm_beach_sheriff_sales import parse_notice as pbso_parse
from equity.adapters.http import Response
from equity.adapters.registry import by_source_id
from equity.adapters.rows import canonical_json
from equity.adapters.tx.fort_bend_constable_sales import FortBendConstableSales, court_of
from equity.adapters.tx.fort_bend_constable_sales import parse_notice as fort_bend_parse
from equity.adapters.tx.tarrant_constable_writs import (
    TarrantConstable3Writs,
    parse_block,
    sale_date_of,
    writ_blocks,
)
from equity.adapters.writ_sales import (
    WritSale,
    debtor_name,
    flat,
    florida_court,
    parse_address,
    parse_date,
    pseudonymize,
    sale_rows,
)
from equity.matching.resolve import STATES, debt_kinds

AT = datetime(2026, 12, 1, 15, tzinfo=UTC)
FIX = Path(__file__).parents[1] / "fixtures" / "adapters"
SOURCES = {
    DuvalSheriffWritSales: "fl.duval.sheriff_writ_sales",
    PalmBeachSheriffWritSales: "fl.palm_beach.sheriff_writ_sales",
    TarrantConstable3Writs: "tx.tarrant.constable3_writ_sales",
    FortBendConstableSales: "tx.fort_bend.constable_sales",
}

DUVAL_TEXT = (
    "Pursuant to a writ of execution issued on August 5, 2025 out of the Circuit Court of "
    "Duval County, Florida, Case No. 16-2023-CA-000001-XXXX-MA, in the matter of ACME "
    "LENDING, LLC, Plaintiff vs. ROE HOLDINGS, LLC, ANN B DOE, JOHN ROE, Defendant, I have "
    "this September 3, 2026 levied upon all the right, title and interest of the defendant, "
    "ANN B DOE on the following described property:\nAddress: 12 Oak ST W 32254.\n"
    "Description: Lot 15, Block 38.\nRE #: 012345-0000\nOn December 8, 2026 at 10am the "
    "Sheriff will sell this property"
)
PBSO_TEXT = (
    "NOTICE OF SHERIFF'S SALE\nNOTICE IS HEREBY GIVEN THAT I, Ric L. Bradshaw, Sheriff of Palm "
    "Beach County, Florida, by virtue of\na Writ of Execution, Case# 50-2024-CA-000001-XXXA-MB, "
    "issued out of the Circuit Court in and for PALM\nBEACH County, Florida on the 24th day of "
    "January, 2025 in that certain cause wherein, ACME RESOURCES INC., Plaintiff and ANN DOE; "
    "BOB DOE, Defendant, and on the 27th day of July, 2026 on behalf of the Plaintiff, ACME "
    "RESOURCES INC., have made levy upon the following described property:\nAll rights, title "
    "and interest of BOB DOE,the within named defendant, to wit:\nLOT 10 OF BLOCK 42\nThe "
    "property may be seen prior to the sale at 300 NW 16TH COURT BOYNTON BEACH, FL 33435. "
    "Further I shall offer this property for sale without recourse on Tuesday\nthe 22nd day of "
    "September, 2026, from 10:00 a.m."
)
FORT_BEND_PCT3 = (
    "CONSTABLE'S SALE\nNotice is hereby Given, that by virtue of a certain ORDER OF SALE\nTH\n"
    "Issued by the Clerk of the 400 JUDICIAL DISTRICT COURT Court of FORT BEND\nTH\nCounty, on "
    "the 26 day of OCTOBER, 2026, in a certain cause number 26-DCV-300001\nwherein OAK "
    "VILLAGE HOMEOWNERS ASSOCIATION, INC plaintiff\n, and ANN DOE AND BOB DOE, JOINTLY AND\n"
    "SEVERALLY defendant, in which cause a judgment was rendered on the 8 day of JUNE,\n2026, "
    "in favor of the said plaintiff, for the sum of $5,038.49 AS PAST-DUE ASSESSMENTS; THE SUM "
    "OF $2,278.15 AS ATTORNEY'S FEES; THE SUM OF $300.00 FOR FINES; INTEREST AT THE RATE OF "
    "7.5% PER ANNUM, I levied upon, and will, on the 10 day of NOVEMBER, 2026 within legal "
    "hours, proceed to sell all the right, title and interest of ANN DOE AND BOB DOE, JOINTLY "
    "AND SEVERALLY in and to the following described REAL property\nDate of Levy NOVEMBER 10, "
    "2026\nDate of Sale JANUARY 5, 2027"
)
FORT_BEND_PCT1 = (
    "Notice is hereby given, that by virtue of a certain Order of Sale issued by the clerk of "
    "the 434th\nJudicial District Court of Fort Bend County, Texas on November 3rd 2026, in "
    "cause numbered 25-\nDCV-300002 styled Lakes Property Owners Association vs. Robert S.\n"
    "Doe & Lillian M. Doe in which a judgment was rendered on August 7th 2026, in favor of "
    "Lakes Property Owners Association. for Six-Thousand Dollars. ($6,125.95); plus fees\nI have "
    "levied upon the below listed property on November 18 2026, and will on January 05,\n2027, "
    "Tuesday, proceed to sell all the Right, Title, and Interest of Robert S. Doe & Lillian M. "
    "Doe to and in the following described Real Property: LOT 34 MORE COMMONLY KNOWN AS 11 "
    "SLICK ROCK DR, RICHMOND, TX 77406"
)
TARRANT_PAGE = """<html><div class="text section"><p>DELINQUENT TAX</p></div>
<div class="text section"><p><span>WRITS OF EXECUTION   </span></p></div>
<div class="text section"><p><img src="/divider.png" alt=""/> </p></div>
<div class="text section">
<p><b>236-300001-25       Oak Vista H. A., Inc.<i> vs. </i>Ann Doe</b></p>
<p><b>PROPERTY ADDRESS: 12 Pima Lane, Fort Worth, Texas 76119</b> </p>
<p><b>WITHDRAWN</b></p><p> </p><p>Lot 9, in Block C, of Oak Vista.</p></div>
<div class="text section">
<p><b>DC-26-07123 </b>   Bob Roe d/b/a Roe Restoration<i> vs.</i><b> Mayas One, LLC</b></p>
<p>PROPERTY ADDRESS:<b> 2215 Harriett Street, Arlington, Texas 76010</b></p></div>
</div><div class="modifiedDate">This page was last modified</div>
<div class="text section"><p>footer</p></div></html>"""


def _fetched(cls: type, notices: list[dict[str, Any]]) -> Fetched:
    body = canonical_json({"index": "https://x.test/", "notices": notices})
    return Fetched(cls.source_id, "https://x.test/", AT, 200, body, "application/json")


def _rows(cls: type, notices: list[dict[str, Any]]) -> list[tuple[str, dict[str, Any]]]:
    return [(r.table, dict(r.row)) for r in cls().normalize(_fetched(cls, notices))]


def _of(out: list[tuple[str, dict[str, Any]]], table: str) -> list[dict[str, Any]]:
    return [r for t, r in out if t == table]


class FakeClient:
    """Serves fixed pages by URL; anything else is a 404."""

    def __init__(self, pages: dict[str, bytes]) -> None:
        self.pages = pages
        self.asked: list[str] = []

    def get(self, url: str, params: dict[str, str] | None = None) -> Response:
        self.asked.append(url)
        body = self.pages.get(url)
        return Response(url, 200 if body is not None else 404, body or b"", "text/html", AT)


# -- shared helpers ------------------------------------------------------------------------
def test_dates_addresses_and_names() -> None:
    assert parse_date("the 24th day of January, 2025") == date(2025, 1, 24)
    assert parse_date("26 day of OCTOBER, 2026") == date(2026, 10, 26)
    assert parse_date("November 3rd 2026") == date(2026, 11, 3)
    assert parse_date("Sept. 3, 2026") == date(2026, 9, 3)
    assert parse_date("the 25th day of August, A.D., 2026") == date(2026, 8, 25)
    assert parse_date("12/08/2026") == date(2026, 12, 8)
    assert parse_date("February 30, 2026") is None and parse_date("Case 2025") is None
    a = parse_address("2937 Pima Lane, Fort Worth, Texas 76119", "TX")
    assert a is not None and (a["line1"], a["city"], a["state"], a["zip5"]) == (
        "2937 PIMA LANE", "FORT WORTH", "TX", "76119")  # fmt: skip
    b = parse_address("2935 8th ST W 32254.", "FL")
    assert b is not None and (b["line1"], b["city"], b["state"], b["zip5"]) == (
        "2935 8TH ST W", None, "FL", "32254")  # fmt: skip
    assert parse_address("Lot 4, Block 2", "TX") is None and parse_address(None, "TX") is None
    assert debtor_name("ANN DOE AND BOB DOE, JOINTLY AND SEVERALLY") == "ANN DOE AND BOB DOE"
    assert debtor_name("ROE CHURCH, INC., the within named defendant") == "ROE CHURCH, INC."
    assert flat("the 26\nTH\nday ,of") == "the 26 day,of"
    assert florida_court("Circuit Court in and for HILLSBOROUGHCounty") == "fl.hillsborough.circuit"
    assert florida_court("County Court of Palm Beach County") == "fl.palm_beach.county"
    assert florida_court("a court") == "fl.unknown_court"


def test_pseudonymize_replaces_names_across_line_breaks() -> None:
    out = pseudonymize("of ANN B\nDOE, the within named; ann b doe", ["ANN B DOE"], [])
    assert "DOE" not in out.upper().replace("TESTOWNER", "") and out.count("TESTOWNER") == 2


# -- Duval ---------------------------------------------------------------------------------
def test_duval_notice_rows() -> None:
    page = (f'<div class="NewsTitle introductory_message">Notice of Sheriff\'s Sale - December 8, '
            f'2026</div><div class="NewsContent">{DUVAL_TEXT.replace(chr(10), "<br />")}'
            f'</div><div class="SocialMediaShare">')  # fmt: skip
    title, text = notice_text(page)
    sale = duval_parse({"title": title, "text": text})
    assert sale is not None
    assert (sale.case_number, sale.court_id, sale.creditor, sale.debtors) == (
        "16-2023-CA-000001-XXXX-MA", "fl.duval.circuit", "ACME LENDING, LLC",
        ("ANN B DOE",))  # fmt: skip
    assert (sale.writ_on, sale.levy_on, sale.sale_on, sale.status) == (
        date(2025, 8, 5), date(2026, 9, 3), date(2026, 12, 8), "Scheduled")  # fmt: skip
    assert sale.address is not None and sale.address["zip5"] == "32254"
    assert sale.extra == {"parcel": "012345-0000"}
    out = _rows(DuvalSheriffWritSales, [{"url": "https://x.test/n1", "title": title, "text": text}])
    (case,) = _of(out, "court_case")
    assert case["case_uid"] == "fl.duval.writ:16-2023-CA-000001-XXXX-MA"
    assert case["jurisdiction"] == "12031" and case["source_uri"].endswith("https://x.test/n1")
    roles = {r["role"] for r in _of(out, "case_party")}
    assert roles == {"creditor", "debtor"}
    debtor = next(p for p in _of(out, "party") if p["raw_name"] == "ANN B DOE")
    assert debtor["address_id"] is not None
    (j,) = _of(out, "judgment")
    assert j["entered_on"] == date(2025, 8, 5) and j["judgment_type"] == "money"
    (e,) = _of(out, "judgment_event")
    assert (e["event"], e["event_date"]) == ("execution_issued", date(2025, 8, 5))
    cancelled = duval_parse({"title": "***Cancelled*** Notice", "text": text})
    assert cancelled is not None and cancelled.status == "Cancelled"
    assert duval_parse({"title": "Auction", "text": "Abandoned vehicles for sale"}) is None


def test_duval_fetch_reads_the_list_and_each_notice() -> None:
    base = "https://www.jaxsheriff.org"
    listing = (b'<a href="/Notices/Public-Auctions/20261208-Notice-of-Sheriff-s-Sale.aspx">x</a>'
               b'<a href="/Notices/Public-Auctions/20261209-Gone.aspx">y</a>')  # fmt: skip
    page = (f'<div class="NewsTitle introductory_message">Sale</div><div class="NewsContent">'
            f'{DUVAL_TEXT}</div><div class="SocialMediaShare">').encode()  # fmt: skip
    client = FakeClient({
        base + "/Notices/Public-Auctions.aspx": listing,
        base + "/Notices/Public-Auctions/20261208-Notice-of-Sheriff-s-Sale.aspx": page,
    })  # fmt: skip
    f = DuvalSheriffWritSales(client).fetch(FetchRequest({}))  # type: ignore[arg-type]
    notices = json.loads(f.content)["notices"]
    assert len(notices) == 1 and "ANN B DOE" in notices[0]["text"]
    assert len(client.asked) == 3


# -- Palm Beach ----------------------------------------------------------------------------
def test_palm_beach_notice_and_address() -> None:
    n = {"url": "https://x.test/a.pdf", "item": "Real Estate, Boynton Beach, FL 33435",
         "status": "Sold", "sale_date": "9/22/2026", "text": PBSO_TEXT}  # fmt: skip
    sale = pbso_parse(n)
    assert sale is not None
    assert (sale.case_number, sale.court_id, sale.creditor, sale.debtors, sale.status) == (
        "50-2024-CA-000001-XXXA-MB", "fl.palm_beach.circuit", "ACME RESOURCES INC.",
        ("BOB DOE",), "Sold")  # fmt: skip
    assert (sale.writ_on, sale.levy_on, sale.sale_on) == (
        date(2025, 1, 24), date(2026, 7, 27), date(2026, 9, 22))  # fmt: skip
    assert sale.address is not None
    assert (sale.address["line1"], sale.address["city"]) == ("300 NW 16TH COURT", "BOYNTON BEACH")
    # A vehicle is seen at a towing yard: no address for the debtor.
    assert property_address(flat(PBSO_TEXT), "2020 Toyota RAV4 (Mileage 96,431)") is None
    out = _rows(PalmBeachSheriffWritSales, [n])
    assert Counter(t for t, _ in out)["judgment"] == 1
    assert {r["court_id"] for r in _of(out, "court_case")} == {"fl.palm_beach.circuit"}


def test_palm_beach_listing_rows() -> None:
    row = ('<div class="vc_row wpb_row vc_inner row x"><a href="/wp-content/uploads/2026/07/A.pdf">'
           '</a><div class="wpb_text_column wpb_content_element" >\n<div class="wpb_wrapper">'
           "<p>{}</p></div>\n</div>")  # fmt: skip
    cells = "".join(
        '<div class="wpb_text_column wpb_content_element" >\n<div class="wpb_wrapper"><p>'
        f"{c}</p></div>\n</div>"
        for c in ("Online", "9/22/2026", "Sold")
    )
    page = row.format("Real Estate, Jupiter, FL 33477") + cells
    rows = listing_rows(page + page)  # a PDF listed twice is read once
    assert rows == [{"url": "https://www.pbso.org/wp-content/uploads/2026/07/A.pdf",
                     "item": "Real Estate, Jupiter, FL 33477", "location": "Online",
                     "sale_date": "9/22/2026", "status": "Sold"}]  # fmt: skip


# -- Tarrant -------------------------------------------------------------------------------
def test_tarrant_writ_blocks() -> None:
    blocks = writ_blocks(TARRANT_PAGE)
    assert len(blocks) == 2 and blocks[0][0].startswith("236-300001-25")
    a = parse_block({"lines": blocks[0], "sale_date": "december-1--2026"})
    assert a is not None
    assert (a.case_number, a.court_id, a.creditor, a.debtors, a.status, a.sale_on) == (
        "236-300001-25", "tx.tarrant.district.236", "Oak Vista H. A., Inc.", ("Ann Doe",),
        "Withdrawn", date(2026, 12, 1))  # fmt: skip
    assert a.address is not None and a.address["city"] == "FORT WORTH"
    b = parse_block({"lines": blocks[1], "sale_date": "december-1--2026"})
    assert b is not None and (b.court_id, b.status, b.debtors) == (
        "tx.dallas.district", "Listed", ("Mayas One, LLC",))  # fmt: skip
    assert parse_block({"lines": ["no caption here"]}) is None
    assert sale_date_of("january-5--2027") == date(2027, 1, 5) and sale_date_of("x") is None
    out = _rows(TarrantConstable3Writs, [{"url": "u", "sale_date": "december-1--2026",
                                          "lines": blocks[0]}])  # fmt: skip
    (j,) = _of(out, "judgment")
    assert j["entered_on"] == date(2026, 12, 1) and not _of(out, "judgment_event")


def test_tarrant_fetch_follows_month_links() -> None:
    base = "https://www.tarrantcountytx.gov"
    path = "/en/constables/constable-3/delinquent-tax-sales/monthly-tax-sales-listings"
    index = f'<a href="{path}/december-1--2026.html">Dec</a>'.encode()
    client = FakeClient({f"{base}{path}.html": index,
                         f"{base}{path}/december-1--2026.html": TARRANT_PAGE.encode()})  # fmt: skip
    f = TarrantConstable3Writs(client).fetch(FetchRequest({}))  # type: ignore[arg-type]
    notices = json.loads(f.content)["notices"]
    assert [n["sale_date"] for n in notices] == ["december-1--2026"] * 2


# -- Fort Bend -----------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("text", "case", "court", "creditor", "debtor", "judged", "principal", "costs", "rate"),
    [(FORT_BEND_PCT3, "26-DCV-300001", "tx.fort_bend.district.400",
      "OAK VILLAGE HOMEOWNERS ASSOCIATION, INC", "ANN DOE AND BOB DOE", date(2026, 6, 8),
      Decimal("5038.49"), Decimal("2578.15"), Decimal("0.075")),
     (FORT_BEND_PCT1, "25-DCV-300002", "tx.fort_bend.district.434",
      "Lakes Property Owners Association", "Robert S. Doe & Lillian M. Doe", date(2026, 8, 7),
      Decimal("6125.95"), None, None)],
)  # fmt: skip
def test_fort_bend_both_forms(text: str, case: str, court: str, creditor: str, debtor: str,
                              judged: date, principal: Decimal, costs: Decimal | None,
                              rate: Decimal | None) -> None:  # fmt: skip
    sale = fort_bend_parse({"text": text, "title": "Notice", "entry": "x"})
    assert sale is not None
    assert (sale.case_number, sale.court_id, sale.creditor, sale.debtors) == (
        case, court, creditor, (debtor,))  # fmt: skip
    assert (sale.judgment_on, sale.principal, sale.costs, sale.rate) == (
        judged, principal, costs, rate)  # fmt: skip
    assert sale.levy_on is not None and sale.sale_on is not None and sale.writ_on is not None
    out = _rows(FortBendConstableSales, [{"url": "u", "text": text, "title": "", "entry": ""}])
    (j,) = _of(out, "judgment")
    assert j["entered_on"] == judged and j["principal"] == principal


def test_fort_bend_status_court_and_scans() -> None:
    sale = fort_bend_parse({"text": FORT_BEND_PCT1, "entry": "/x/hoa-sale-cancelled-2"})
    assert sale is not None and sale.status == "Cancelled"
    assert sale.address is not None and sale.address["zip5"] == "77406"
    assert court_of("COUNTY COURT AT LAW NO. 2") == "tx.fort_bend.ccl.2"
    assert court_of("JUSTICE COURT") == "tx.fort_bend.unknown_court"
    assert fort_bend_parse({"text": ""}) is None  # a scanned notice has no text


# -- wiring and fixtures -------------------------------------------------------------------
def test_registered_labeled_and_in_runs() -> None:
    kinds = debt_kinds()
    courts = {s for spec in STATES.values() for s in spec.get("courts") or []}
    for cls, sid in SOURCES.items():
        assert by_source_id(sid) is cls and kinds[sid] == "court_judgment" and sid in courts
        assert cls().source_row()["cost_model"] == "free"


@pytest.mark.parametrize("cls", list(SOURCES))
def test_fixtures_parse_and_hold_only_pseudonyms(cls: type) -> None:
    from equity.adapters.fl.duval_sheriff_sales import names_of as duval_names
    from equity.adapters.fl.palm_beach_sheriff_sales import names_of as pbso_names
    from equity.adapters.tx.fort_bend_constable_sales import names_of as fort_bend_names
    from equity.adapters.tx.tarrant_constable_writs import names_of as tarrant_names

    names_of = {DuvalSheriffWritSales: duval_names, PalmBeachSheriffWritSales: pbso_names,
                TarrantConstable3Writs: tarrant_names,
                FortBendConstableSales: fort_bend_names}[cls]  # fmt: skip
    paths = sorted((FIX / cls.source_id).glob("*.json"))
    assert paths, cls.source_id
    for path in paths:
        notices = json.loads(path.read_text())["notices"]
        f = _fetched(cls, notices)
        out = [(r.table, dict(r.row)) for r in cls().normalize(f)]
        assert _of(out, "judgment"), path.name
        for p in _of(out, "party"):
            assert p["raw_name"].startswith("TESTOWNER"), (path.name, p["raw_name"][:3])
        for a in _of(out, "address"):
            assert a["line1"] is None or a["line1"].endswith("TEST ST"), path.name
        for n in notices:
            names, streets = names_of(n)
            assert all(x.strip(" ,.").upper().startswith("TESTOWNER") for x in names), path.name
            assert all(s.upper().rstrip(" .").endswith("TEST ST") for s in streets), path.name


def _word_pdf(stream: bytes) -> bytes:
    """A one-page PDF whose font F1 has widths: every glyph 500/1000 em, space 250."""
    import zlib

    widths = " ".join("250" if c == 32 else "500" for c in range(32, 123)).encode()
    objs = [b"1 0 obj <</Type/Page/Resources <</Font <</F1 3 0 R>> >>/Contents 2 0 R>> endobj",
            b"2 0 obj <</Filter/FlateDecode>>stream\n" + zlib.compress(stream)
            + b"\nendstream endobj",
            b"3 0 obj <</Type/Font/Subtype/TrueType/FirstChar 32/LastChar 122/Widths ["
            + widths + b"]>> endobj"]  # fmt: skip
    return b"%PDF-1.4\n" + b"\n".join(objs) + b"\n%%EOF"


def test_flow_text_rebuilds_words_from_runs() -> None:
    from equity.adapters.pdf_table import flow_text, page_texts

    # 10 pt: 'ab' ends at x=20 and 'cd' starts there (one word); 'ef' starts 3 pt after 'cd'
    # ends (a space); ',' never takes a space; the next line is its own line.
    pdf = _word_pdf(b"BT /F1 10 Tf 1 0 0 1 10 100 Tm (ab) Tj ET BT /F1 10 Tf 1 0 0 1 20 100 Tm "
                    b"[(c) 20 (d)] TJ ET BT /F1 10 Tf 1 0 0 1 32.8 100 Tm (ef) Tj ET "
                    b"BT /F1 10 Tf 1 0 0 1 45 100 Tm (,) Tj ET "
                    b"BT /F1 10 Tf 1 0 0 1 10 80 Tm (gh) Tj (ij) Tj ET")  # fmt: skip
    assert flow_text(pdf) == "abcd ef,\nghij"
    texts = page_texts(pdf, advance=True)
    assert [t.end for t in texts][:2] == [20.0, 29.8] and texts[-1].x == 20.0
    assert all(t.end is None for t in page_texts(pdf))  # off by default
    # Word's drift: a run measured short by 3% of its width still joins with slack.
    drift = _word_pdf(b"BT /F1 10 Tf 1 0 0 1 0 100 Tm (abcdefghij) Tj ET "
                      b"BT /F1 10 Tf 1 0 0 1 51.5 100 Tm (k) Tj ET")  # fmt: skip
    assert flow_text(drift) == "abcdefghij k"
    assert flow_text(drift, gap=0.3, slack=0.035) == "abcdefghijk"


@pytest.mark.parametrize("cls", list(SOURCES), ids=list(SOURCES.values()))
def test_contract_on_fixtures(cls: type, empty_db: Any) -> None:
    from tests.test_adapter_contract import ADAPTER_FIXTURES, check_contract

    check_contract(cls, sorted((ADAPTER_FIXTURES / cls.source_id).glob("*")), empty_db)


def test_each_levied_debtor_owes_the_judgment() -> None:
    sale = WritSale(case_number="2026-CC-1", court_id="fl.duval.county",
                    creditor="TESTCREDIT LLC", debtors=("ANN TESTOWNER", "BOB TESTOWNER"),
                    writ_on=date(2026, 9, 1))  # fmt: skip
    f = _fetched(DuvalSheriffWritSales, [])
    out = [
        (r.table, dict(r.row))
        for r in sale_rows(f, "12031", "fl.duval.writ", sale, "https://x.test/n1", {}, AT.date())
    ]
    names = {p["party_id"]: p["raw_name"] for p in _of(out, "party")}
    (j,) = _of(out, "judgment")
    obligors = _of(out, "judgment_obligor")
    assert sorted(names[o["party_id"]] for o in obligors) == ["ANN TESTOWNER", "BOB TESTOWNER"]
    assert {(o["judgment_uid"], o["role"], o["liability"]) for o in obligors} == {
        (j["judgment_uid"], "principal", "unknown")}  # fmt: skip
    for cls in (
        DuvalSheriffWritSales,
        PalmBeachSheriffWritSales,
        TarrantConstable3Writs,
        FortBendConstableSales,
    ):
        assert cls.adapter_version == "2"
