"""DTS PAXWorld recorder index (DE, OH, PA): the guest session, the day search, the document block
and the rows it makes. Offline, pseudonymous."""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Mapping
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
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
SID = "oh.testcounty.recorder_index"
EXTRA = pax.PaxExtra(
    frozenset({"MTG", "FED T LIEN"}), "PrpId", re.compile(r"\d{10}(?:C[0-9A-Z]{4})?")
)
CONFIG = di.DayIndexConfig(
    platform=pax.PLATFORM,
    source_id=SID,
    name="Test County",
    state="OH",
    county_name="Test",
    county_fips="39999",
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


def test_a_site_without_a_disclaimer_opens_on_the_search_page() -> None:
    answers = iter([_result(1, [MORTGAGE])])
    a, site = _adapter(lambda m, u, f: (200, GUEST if u == BASE else next(answers)))
    assert a.search(DAY).read == 1
    assert [m for m, u, _ in site.calls if u == BASE] == ["GET"]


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
        "39999-1301300189", "39999-0900530001C0015"]  # fmt: skip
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


def test_a_label_inside_another_labels_cell_ends_its_value() -> None:
    # Trumbull prints "Recorded: ... Status: ..." in one cell.
    block = _block("201910210000010", "DEED").replace(
        "</span><span>&nbsp&nbsp<b> Prepared: ",
        "&nbsp;<b>Status: </b>Verified</span><span><b>Prepared: ",
    )
    doc = pax.parse_block(block, EXTRA)
    assert (doc["filed"], doc["status"]) == ("06/02/2025", "Verified")


def test_a_misspelled_lender_label_and_the_third_party_of_an_assignment() -> None:
    mortgage = _block("202506020000020", "MORTGAGE", _cell("Mortgagor", "TESTOWNER, ANN"),
                      _cell("Mortagee", "TESTOWNER BANK"))  # fmt: skip
    assignment = _block("202506020000021", "ASSIGNMENT", _cell("Assignor", "TESTOWNER BANK"),
                        _cell("Assignee", "TESTOWNER TRUST"),
                        _cell("3rd Party", "TESTOWNER, ANN / TESTOWNER, BEN"))  # fmt: skip
    a, _ = _adapter(_site([_result(2, [mortgage, assignment])]))
    fetched = a.fetch(FetchRequest({"day": "2025-06-02"}))
    out = _rows(a, fetched)
    names = {r["party_id"]: r["raw_name"] for r in _of(out, "party")}
    roles = sorted((r["instrument_uid"][-2:], r["role"], names[r["party_id"]])
                   for r in _of(out, "instrument_party"))  # fmt: skip
    assert ("20", "lender", "TESTOWNER BANK") in roles
    assert [x for x in roles if x[2] in ("TESTOWNER, ANN", "TESTOWNER, BEN")] == [
        ("20", "borrower", "TESTOWNER, ANN"),
        ("21", "other", "TESTOWNER, ANN"),
        ("21", "other", "TESTOWNER, BEN"),
    ]
    scrubbed = pax.DtsPaxworld.__dict__["scrub_fixture"].__func__(type(a), fetched.content)
    third = json.loads(scrubbed)["docs"][1]["third"]
    assert len(third) == 2 and not {"TESTOWNER, ANN", "TESTOWNER, BEN"} & set(third)


BOOKS = pax.PaxExtra(frozenset({"MORTGAGE"}), None, None, book_page_key=True)


def test_a_book_and_page_keys_the_document_a_release_cites() -> None:
    mortgage = _block("2022-1000", "MORTGAGE", _cell("Volume Page", "OR 512 88"))
    release = _block("2022-1001", "SATISFACTION OF MORTGAGE", _cell("Volume Page", "OR 512 91"),
                     _cell("Marginal", "OR 512 88 (MORTGAGE), OR 512 95 (MORTGAGE), "
                                       "2025-77 (MORTGAGE), OR 400 1 (DEED)"))  # fmt: skip
    a, _ = _adapter(_site([_result(2, [mortgage, release])]), BOOKS)
    out = _rows(a, a.fetch(FetchRequest({"day": "2025-06-02"})))
    first = _of(out, "instrument")[0]
    assert (first["instrument_uid"], first["instrument_number"]) == (
        f"{SID}:OR 512 88",
        "2022-1000",
    )
    assert (first["book_type"], first["book"], first["page"]) == ("OR", "512", "88")
    # Only the earlier mortgage: a later page, a later number and a deed are not refs.
    assert [(r["from_uid"], r["to_uid"]) for r in _of(out, "instrument_ref")] == [
        (f"{SID}:OR 512 91", f"{SID}:OR 512 88")]  # fmt: skip


def test_two_documents_of_one_number_are_both_loaded_by_book_and_page() -> None:
    first = _block("202500012345", "MORTGAGE", _cell("Volume Page", "OR 512 88"))
    second = _block("202500012345", "DEED", _cell("Volume Page", "OR 512 91"))
    a, _ = _adapter(_site([_result(2, [first, second])]), BOOKS)
    out = _rows(a, a.fetch(FetchRequest({"day": "2025-06-02"})))
    uids = [r["instrument_uid"] for r in _of(out, "instrument")]
    assert uids == [f"{SID}:OR 512 88", f"{SID}:OR 512 91"]
    assert {r["instrument_number"] for r in _of(out, "instrument")} == {"202500012345"}
    records = [r["record_key"] for r in _of(out, "source_record")]
    assert records == ["202500012345", "202500012345 OR 512 91 (2nd)"]
    assert not [r for r in _of(out, "data_issue") if r["issue_code"] == "number_repeated"]


def test_a_document_after_the_last_book_cites_books_and_earlier_numbers() -> None:
    codes = frozenset({"MORTGAGE"})
    line = "OR 512 88 (MORTGAGE), 2025-77 (MORTGAGE), 2026-900 (MORTGAGE)"
    assert pax.cited(line, "2026-100", codes, "") == ["OR 512 88", "2025-77"]
    assert pax.cited(line, "2026-100", codes) == []  # numbers of a county without the key


def test_a_conveyance_fee_is_kept_raw_and_never_an_amount() -> None:
    extra = pax.PaxExtra(frozenset(), None, None, fee_codes=frozenset({"MORTGAGE"}))
    a, _ = _adapter(_site([_result(1, [MORTGAGE])]), extra)
    fetched = a.fetch(FetchRequest({"day": "2025-06-02"}))
    assert json.loads(fetched.content)["docs"][0]["fee"] == "$35,000.00"
    row = _of(_rows(a, fetched), "instrument")[0]
    assert (row["principal_amount"], row["consideration"]) == (None, None)


def test_a_generic_lien_takes_the_type_its_creditor_names() -> None:
    extra = pax.PaxExtra(frozenset(), None, None,
                         retype={"LIEN": (re.compile("CONDO"), "LIEN (ASSOCIATION)")})  # fmt: skip
    condo = _block("202506020000030", "LIEN", _cell("Grantee", "TESTOWNER CONDO ASSN"))
    other = _block("202506020000031", "LIEN", _cell("Grantee", "TESTOWNER LLC"))
    assert pax.parse_block(condo, extra)["code"] == "LIEN (ASSOCIATION)"
    assert pax.parse_block(other, extra)["code"] == "LIEN"


def test_two_parcel_labels_and_an_escaped_comma() -> None:
    extra = pax.load_extra({"parcel": {"label": ["par", "Parcel"], "pattern": r"\d{2}-\d{6}"}})
    block = _block("1", "DEED", _cell("Legal Description", r"sec:1 par:11-111111\,11-111112<br/>"
                                      "Parcel:11-111113"))  # fmt: skip
    assert pax.parse_block(block, extra)["parcels"] == ["11-111111", "11-111112", "11-111113"]


OHIO = ("oh.adams", "oh.delaware", "oh.lucas", "oh.trumbull", "oh.union")


def test_configs_load_and_every_code_is_in_one_place() -> None:
    by_id = {c.source_id: c for c in pax.dts_paxworld_adapters()}
    assert {f"{c}.recorder_index" for c in OHIO} <= set(by_id)
    for cls in by_id.values():
        assert cls.config.first_day == date(2016, 12, 11) and cls.config.index_lag_days == 14
        assert any(c.ref == "releases" for c in cls.config.codes.values())
        extra: pax.PaxExtra = cls.__dict__["extra"]
        assert extra.fee_codes <= set(cls.config.codes)
        assert all(new in cls.config.codes for _, new in extra.retype.values())
    assert pax.recorded_day("no date") == ""


@pytest.mark.parametrize(
    ("county", "code", "want"),
    [
        ("oh.adams", "RELEASE", ("RELEASE", "borrower", "lender")),
        ("oh.delaware", "DISCHARGE", ("RELEASE", "borrower", "lender")),
        ("oh.lucas", "RELEASE", ("RELEASE", "lender", "borrower")),
        ("oh.trumbull", "MORTGAGE SATISFACTION", ("RELEASE", "lender", "borrower")),
        ("oh.trumbull", "FEDERAL TAX LIEN", ("TAX_LIEN_FEDERAL", "debtor", "creditor")),
        ("oh.trumbull", "CONDO LIEN/ NON-PAY OF COMMON EXP", ("HOA_LIEN", "debtor", "creditor")),
        ("oh.delaware", "LIEN (ASSOCIATION)", ("HOA_LIEN", "debtor", "creditor")),
        ("oh.delaware", "MECH LN", ("MECHANICS_LIEN", "debtor", "creditor")),
        ("oh.union", "COURT RELEASE", ("RELEASE", "lender", "borrower")),
        ("oh.lucas", "JUDGEMENT", ("COURT_ORDER", "other", "other")),
    ],
)
def test_ohio_types_and_sides(county: str, code: str, want: tuple[str, str, str]) -> None:
    by_id = {c.source_id: c for c in pax.dts_paxworld_adapters()}
    assert by_id[f"{county}.recorder_index"].config.codes[code].mapping == want


def test_ohio_fixtures_normalize_without_unknown_types() -> None:
    root = Path(__file__).parents[1] / "fixtures" / "adapters"
    by_id = {c.source_id: c for c in pax.dts_paxworld_adapters()}
    for county in OHIO:
        sid = f"{county}.recorder_index"
        (path,) = sorted((root / sid).glob("*.json"))
        a = by_id[sid](client=PoliteClient(min_interval_s=0))
        fetched = Fetched(
            source_id=sid,
            request="fixture",
            retrieved_at=AT,
            http_status=200,
            content=path.read_bytes(),
            content_type="application/json",
        )
        out = _rows(a, fetched)
        assert len(_of(out, "instrument")) == len(json.loads(path.read_bytes())["docs"]) > 5
        assert not {r["issue_code"] for r in _of(out, "data_issue")} - {"unparsable_parcel_number"}


def test_delaware_and_pennsylvania_configs_load() -> None:
    by_id = {c.source_id: c for c in pax.dts_paxworld_adapters()}
    assert {"de.newcastle.recorder_index", "pa.butler.recorder_index"} <= set(by_id)
    for sid in ("de.newcastle.recorder_index", "pa.butler.recorder_index"):
        cls = by_id[sid]
        assert cls.config.first_day == date(2016, 12, 11) and cls.config.index_lag_days == 14
        assert cls.config.codes["SATISFACTION OF MORTGAGE"].ref == "releases"
    assert pax.recorded_day("no date") == ""
