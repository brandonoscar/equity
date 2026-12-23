"""DTS PAXWorld recorder index (DE, PA): the guest session, the day search, the document block
and the rows it makes. Offline, pseudonymous."""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Mapping
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any
from urllib.parse import parse_qs

import pytest

from equity.adapters import day_index as di
from equity.adapters import dts_paxworld as pax
from equity.adapters.base import Fetched, FetchRequest
from equity.adapters.http import PoliteClient
from equity.adapters.recorder_platform import ChallengeError, CodeSpec

AT = datetime(2026, 12, 23, 12, tzinfo=UTC)
DAY = date(2025, 6, 2)  # a Monday
BASE = "https://pax.test/PAXWorld/"
SID = "pa.testcounty.recorder_index"
EXTRA = pax.PaxExtra(
    frozenset({"MTG", "FED T LIEN"}), "PrpId", re.compile(r"\d{10}(?:C[0-9A-Z]{4})?")
)
CONFIG = di.DayIndexConfig(
    platform=pax.PLATFORM,
    source_id=SID,
    name="Test County",
    state="PA",
    county_name="Test",
    county_fips="42019",
    base_url=BASE,
    first_day=date(2026, 12, 1),
    index_lag_days=14,
    skip_names=frozenset({"PUBLIC"}),
    codes={
        "MORTGAGE": CodeSpec("MORTGAGE", "borrower", "lender"),
        "SATISFACTION OF MORTGAGE": CodeSpec("RELEASE", "borrower", "lender", "releases"),
        "FEDERAL TAX LIEN": CodeSpec("TAX_LIEN_FEDERAL", "debtor", "creditor"),
    },
    creditor_sides={},
    excluded=frozenset({"CHANGE OF NAME"}),
    terms={},
)
ENTRY = (
    '<input type="hidden" name="__VIEWSTATE" id="__VIEWSTATE" value="a&amp;b" />'
    "<script>var loginRequired = 'False';</script>"
)
GUEST = "<script>var cs={'RowsPerPage':10,'SessionId':'sid-1','SessionTicket':'TICKET-1'};</script>"


def _cell(label: str, value: str) -> str:
    return f"<tr><td valign='Top' colspan='2'><b>{label}: </b>{value}</td></tr>"


def _block(number: str, code: str, *cells: str, recorded: str = "6/2/2025 8:50:40 AM",
           status: str = "Verified", price: str = "$0.00") -> str:  # fmt: skip
    return (
        "<table><tr><td><table><tbody><tr><td><table class='detail-table'><tr><td><span>"
        f'<a href="#"><b>Instrument:</b></a> {number}</span><span></span></td></tr>'
        f"<tr><td><span><b>Recorded: </b>{recorded}</span><span>&nbsp&nbsp<b> Prepared: </b>"
        f"05/27/2025</span><span>&nbsp<b> Status: </b>{status}</span></td></tr>"
        f"<tr><td><span><b>Document Type: </b>{code}</span><span><b>Consideration: </b>{price}"
        "</span></td></tr>"
        + "".join(cells)
        + "</table></td></tr></tbody></table></td></tr></table>"
    )


MORTGAGE = _block(
    "202506020000010", "MORTGAGE ",
    _cell("Mortgagor", "TESTOWNER, ANN B / TESTOWNER, CARL"),
    _cell("Mortgagee", "TESTOWNER BANK &amp; TRUST"),
    _cell("Legal Description", "Sub:TEST Lt:3 PrpId:1301300189 AdrStr:TEST RD<br/>\r\n"
          "PrpId:0900530001C0015<br/>\r\nPrpId:1301300189M0001<br/>"),
    _cell("Marginal", "202507010000001 (SAT)"),
    price="$35,000.00",
)  # fmt: skip
SATISFACTION = _block(
    "202506020000011", "SATISFACTION OF MORTGAGE",
    _cell("Mortgagor", "TESTOWNER, DEE"), _cell("Mortgagee", "TESTOWNER BANK"),
    _cell("Marginal", "<a href=\"#\">202004010000107 (MTG)</a>, 202103010000001 (ASG), MTG 12 34 "
          "(MTG), 202506020000099 (MTG)"),
    status="Not Verified",
)  # fmt: skip
LIEN = _block("202506020000012", "FEDERAL TAX LIEN", _cell("Indexed Name      ", "TESTOWNER LLC"),
              _cell("Indirect", ""), recorded="Jun  2 2025  8:16AM")  # fmt: skip
NEXT_DAY = _block("202506030000001", "MORTGAGE", recorded="6/3/2025 12:00:00 AM")

Handler = Callable[[str, str, dict[str, str]], tuple[int, str]]


class Site:
    """Answers (method, url, form) with a handler; robots.txt is 404."""

    def __init__(self, handler: Handler) -> None:
        self.handler = handler
        self.calls: list[tuple[str, str, dict[str, str]]] = []

    def get(self, url: str, headers: Mapping[str, str], timeout: float) -> tuple[int, bytes, str]:
        if url.endswith("/robots.txt"):
            return 404, b"", "text/html"
        return self._answer("GET", url, {})

    def post(
        self, url: str, headers: Mapping[str, str], body: bytes, timeout: float
    ) -> tuple[int, bytes, str]:
        form = {k: v[0] for k, v in parse_qs(body.decode(), keep_blank_values=True).items()}
        return self._answer("POST", url, form)

    def _answer(self, method: str, url: str, form: dict[str, str]) -> tuple[int, bytes, str]:
        self.calls.append((method, url, form))
        status, text = self.handler(method, url, form)
        return status, text.encode(), "text/html"

    def searches(self) -> list[dict[str, str]]:
        return [f for m, u, f in self.calls if u.endswith("api/SearchDetail")]


def _adapter(handler: Handler, extra: pax.PaxExtra = EXTRA) -> tuple[di.DayIndexAdapter, Site]:
    site = Site(handler)
    cls = type("T", (pax.DtsPaxworld,), {"source_id": SID, "config": CONFIG, "extra": extra})
    client = PoliteClient(min_interval_s=0, retries=0, transport=site.get,
                          post_transport=site.post, sleep=lambda _s: None,
                          now=lambda: AT)  # fmt: skip
    return cls(client=client), site


def _result(total: int, blocks: list[str], messages: list[dict[str, str]] | None = None) -> str:
    rows = [[str(i + 1), str(900 + i), b] for i, b in enumerate(blocks)]
    # The API answers a JSON string that holds the JSON.
    return json.dumps(json.dumps({"recordsTotal": total, "aaData": rows,
                                  "Messages": messages or []}))  # fmt: skip


def _site(answers: list[str]) -> Handler:
    left = iter(answers)

    def handler(method: str, url: str, form: dict[str, str]) -> tuple[int, str]:
        if url == BASE:
            return 200, ENTRY if method == "GET" else GUEST
        assert (method, url) == ("POST", BASE + "api/SearchDetail")
        return 200, next(left)

    return handler


def _rows(a: di.DayIndexAdapter, fetched: Fetched) -> list[tuple[str, dict[str, Any]]]:
    return [(r.table, dict(r.row)) for r in a.normalize(fetched)]


def _of(out: list[tuple[str, dict[str, Any]]], table: str) -> list[dict[str, Any]]:
    return [r for t, r in out if t == table]


def test_search_opens_one_guest_session_and_reads_a_day_with_no_name() -> None:
    a, site = _adapter(
        _site([_result(4, [MORTGAGE, SATISFACTION, LIEN, NEXT_DAY]), _result(1, [NEXT_DAY])])
    )
    found = a.search(DAY)
    assert (found.total, found.read, found.pages, found.cap) == (4, 4, 1, None)
    # The row recorded at midnight belongs to the 3rd.
    assert [d["number"] for d in found.docs] == [
        "202506020000010", "202506020000011", "202506020000012"]  # fmt: skip
    a.search(date(2025, 6, 3))
    assert [m for m, u, _ in site.calls if u == BASE] == ["GET", "POST"]  # one session, two days
    entry = next(f for m, u, f in site.calls if m == "POST" and u == BASE)
    assert entry == {"__VIEWSTATE": "a&b", "txtUsername": "", "txtPassword": ""}
    ask = site.searches()[0]
    assert (ask["RecordedDate1"], ask["RecordedDate2"]) == ("06/02/2025", "06/02/2025")
    assert ask["NameOrganization"] == "" and ask["SearchTypeResults"] == "Detail"
    assert (ask["SessionId"], ask["SessionTicket"]) == ("sid-1", "TICKET-1")


def test_a_long_day_is_read_page_by_page(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(pax, "PAGE_SIZE", 2)
    a, site = _adapter(_site([_result(3, [MORTGAGE, SATISFACTION]), _result(3, [LIEN])]))
    found = a.search(DAY)
    assert [(f["FirstRecordNum"], f["LastRecordNum"]) for f in site.searches()] == [
        ("1", "2"), ("3", "4")]  # fmt: skip
    assert (found.total, found.read, found.pages) == (3, 3, 2)
    b, _ = _adapter(_site([_result(3, [MORTGAGE, SATISFACTION]), _result(3, [])]))
    short = b.search(DAY)
    assert (short.total, short.read) == (3, 2)  # normalize() reports the missing row


def test_an_old_session_is_replaced_before_an_answer_is_believed() -> None:
    a, site = _adapter(
        _site([_result(1, [MORTGAGE]), "<html>expired</html>", _result(1, [LIEN]),
               _result(0, []), _result(1, [LIEN]), _result(0, [])])
    )  # fmt: skip
    a.search(DAY)
    assert a.search(DAY).docs[0]["number"] == "202506020000012"  # not an answer: asked again
    assert a.search(DAY).total == 1  # an empty weekday: asked again in a new session
    assert a.search(date(2025, 6, 7)).total == 0  # an empty Saturday is believed
    assert len([1 for m, u, _ in site.calls if m == "GET"]) == 3


def test_refuses_a_login_a_challenge_and_an_error_message() -> None:
    a, _ = _adapter(lambda m, u, f: (200, ENTRY.replace("False", "True")))
    with pytest.raises(ChallengeError, match="login"):
        a.search(DAY)
    a, _ = _adapter(lambda m, u, f: (200, ENTRY if m == "GET" else "<html></html>"))
    with pytest.raises(di.SearchRefused, match="guest session"):
        a.search(DAY)
    a, _ = _adapter(lambda m, u, f: (200, '<div class="g-recaptcha">'))
    with pytest.raises(ChallengeError):
        a.search(DAY)
    a, _ = _adapter(_site([_result(1, [MORTGAGE], [{"Msg": "server busy"}])]))
    with pytest.raises(di.SearchRefused, match="not a result list"):
        a.search(DAY)


def test_rows_carry_roles_amount_refs_parcels_and_the_unverified_flag() -> None:
    a, _ = _adapter(_site([_result(3, [MORTGAGE, SATISFACTION, LIEN])]))
    out = _rows(a, a.fetch(FetchRequest({"day": "2025-06-02"})))
    inst = {r["instrument_number"]: r for r in _of(out, "instrument")}
    mortgage = inst["202506020000010"]
    assert (mortgage["doc_type"], mortgage["principal_amount"]) == ("MORTGAGE", Decimal("35000.00"))
    assert (mortgage["recorded_on"], mortgage["executed_on"]) == (DAY, date(2025, 5, 27))
    assert inst["202506020000012"]["recorded_on"] == DAY  # 'Jun  2 2025  8:16AM'
    parties = {r["party_id"]: r["raw_name"] for r in _of(out, "party")}
    roles = sorted((r["instrument_uid"][-2:], r["role"], parties[r["party_id"]])
                   for r in _of(out, "instrument_party"))  # fmt: skip
    assert roles == [
        ("10", "borrower", "TESTOWNER, ANN B"),
        ("10", "borrower", "TESTOWNER, CARL"),
        ("10", "lender", "TESTOWNER BANK & TRUST"),
        ("11", "borrower", "TESTOWNER, DEE"),
        ("11", "lender", "TESTOWNER BANK"),
        ("12", "debtor", "TESTOWNER LLC"),
    ]
    # The later mortgage, the assignment and the book-and-page citation are not refs.
    assert [(r["from_uid"], r["to_uid"], r["ref_type"]) for r in _of(out, "instrument_ref")] == [
        (f"{SID}:202506020000011", f"{SID}:202004010000107", "releases")]  # fmt: skip
    assert [r["parcel_uid"] for r in _of(out, "instrument_parcel")] == [
        "42019-1301300189", "42019-0900530001C0015"]  # fmt: skip
    issues = sorted((r["issue_code"], r["record_key"][-2:]) for r in _of(out, "data_issue"))
    assert issues == [("index_unverified", "11"), ("unparsable_parcel_number", "10")]


def test_a_county_without_a_parcel_source_keeps_the_number_in_the_legal_text() -> None:
    a, _ = _adapter(_site([_result(1, [MORTGAGE])]), pax.PaxExtra(frozenset(), None, None))
    out = _rows(a, a.fetch(FetchRequest({"day": "2025-06-02"})))
    assert not _of(out, "instrument_parcel") and not _of(out, "data_issue")
    assert "PrpId:1301300189" in _of(out, "instrument")[0]["legal_desc_raw"]


def test_scrub_replaces_names_legal_text_and_parcels() -> None:
    a, _ = _adapter(_site([_result(1, [MORTGAGE])]))
    raw = a.fetch(FetchRequest({"day": "2025-06-02"})).content
    doc = json.loads(pax.DtsPaxworld.__dict__["scrub_fixture"].__func__(type(a), raw))["docs"][0]
    assert doc["parcels"] == ["0000000000"] and set(doc["legal"]) == {di.TEST_LEGAL}
    assert not {"TESTOWNER, ANN B", "TESTOWNER, CARL"} & set(doc["grantors"])


def test_configs_load_and_every_code_is_in_one_place() -> None:
    by_id = {c.source_id: c for c in pax.dts_paxworld_adapters()}
    assert {"de.newcastle.recorder_index", "pa.butler.recorder_index"} <= set(by_id)
    for cls in by_id.values():
        assert cls.config.first_day == date(2016, 12, 11) and cls.config.index_lag_days == 14
        assert cls.config.codes["SATISFACTION OF MORTGAGE"].ref == "releases"
    assert pax.recorded_day("no date") == ""
