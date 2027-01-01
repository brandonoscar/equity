"""Northampton County (PA) on CountySuite's older ASP.NET search. Offline: a fake portal answers
the entry page, searches, case openings and the case page's judgment call."""

from __future__ import annotations

import dataclasses
import html
import json
import urllib.parse
from collections.abc import Mapping
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import pytest

from equity.adapters import countysuite_listing as cl
from equity.adapters.base import Fetched, FetchRequest
from equity.adapters.countysuite_listing import (
    HEADERS,
    CountySuiteListing,
    all_countysuite_listing_adapters,
    form_fields,
    listing_rows,
    load_listing_config,
    split_amount,
    us_day,
)
from equity.adapters.http import PoliteClient
from equity.adapters.registry import by_source_id
from equity.config import CONFIG_DIR, source_params
from equity.matching.resolve import debt_kinds

AT = datetime(2026, 12, 22, 12, tzinfo=UTC)
FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "adapters"
CIVIL, SUIT = "pa.northampton.civil_judgments", "pa.northampton.suit_judgments"
BASE = "https://web.northamptoncounty.org/CountySuite.CivilPublic/"
ROOT = BASE + "(S(abc))/"
Row = tuple[str, str, str, str, str, str, str, str]


def _row(number: str, category: str, debtor: str, amount: str, sub: str = "",
         creditor: str = "ACME FUNDING LLC", status: str = "OPEN") -> Row:  # fmt: skip
    parties = "&nbsp;<b>PLA:</b> ACME FUNDING LLC<br>&nbsp;<b>DEF:</b> DOE, JANE"
    return (f"<b>C-48-CV-{number}</b>", parties, f"{category} <br/> {sub}", creditor, debtor,
            f"&nbsp;&nbsp;{amount}", "01/26/2018<br/>10 Days", status)  # fmt: skip


def _page(rows: list[Row] | None, state: str = "S", capped: bool = False) -> str:
    form = (
        f'<body data-root-url="{ROOT}"><input type="hidden" name="__VIEWSTATE" value="{state}" />'
        '<input type="checkbox" name="ctl00$MainContent$chkJudgmentOnly" />'
        "<input type=\"text\" name='wd' value='Select Date' />"
        '<select name="ctl00$MainContent$ddlSortOrder"><option value="-1">x</option></select>'
    )
    if rows is None:
        return form
    count = f"Returned {'2000 of ' if capped else str(len(rows) or 1)} Cases"
    form += f'<div id="ctl00_MainContent_searchResultCount" class="x">{count}</div>'
    if rows:
        form += "<tr>" + "".join(f'<th scope="col">{h}</th>' for h in HEADERS) + "</tr>"
    for i, r in enumerate(rows):
        link = html.escape(f"javascript:__doPostBack('grid$ctl{i}$btnViewCase','')", quote=True)
        link = link.replace("&#x27;", "&#39;")
        form += ('<tr title="Click to View">' + "".join(f"<td>{c}</td>" for c in r)
                 + f'<td><a href="{link}">View</a></td></tr>')  # fmt: skip
    return form


def _entry(case_id: int, filed: str, amount: float, note: str, debtor: str,
           role: str = "Defendant", **extra: Any) -> dict[str, Any]:  # fmt: skip
    def contact(name: str, category: str) -> dict[str, Any]:
        return {"CaseContactCategoryName": category, "IsPrivate": False,
                "Contact": {"LastNameFirstFullName": name, "DateOfBirth": "1970-01-01",
                            "ContactAddresses": [{"Address1": "1 SECRET ST"}]}}  # fmt: skip

    return {"CaseId": case_id, "CaseJudgmentId": 1, "FilingDate": f"{filed}T09:00:00.0000000",
            "Amount": amount, "Notes": note, "DispositionCategoryName": None,
            "DispositionDate": None, "DebtorContact": contact(debtor, role),
            "CreditorContact": contact("ACME FUNDING LLC", "Plaintiff"), **extra}  # fmt: skip


class FakePortal:
    def __init__(self, rows: list[Row], entries: list[dict[str, Any]] | None = None,
                 state: str = "S", cap: int = 2000) -> None:  # fmt: skip
        self.rows, self.entries, self.state, self.cap = rows, entries or [], state, cap
        self.searches: list[tuple[str, str]] = []
        self.opened: list[str] = []
        self.asked: list[list[int]] = []
        self.shown: list[Row] = []

    def get(self, url: str, headers: Mapping[str, str], timeout: float) -> tuple[int, bytes, str]:
        if url.endswith("/robots.txt"):
            return 404, b"", "text/html"
        return 200, _page(None).encode(), "text/html"

    def post(self, url: str, headers: Mapping[str, str], body: bytes,
             timeout: float) -> tuple[int, bytes, str]:  # fmt: skip
        assert url.startswith(ROOT)
        if url.endswith("api/Case/Judgments"):
            ids = json.loads(body)["CaseIds"]
            self.asked.append(ids)
            hits = [e for e in self.entries if e["CaseId"] in ids]
            return 200, json.dumps({"CaseJudgments": hits}).encode(), "application/json"
        f = dict(urllib.parse.parse_qsl(body.decode(), keep_blank_values=True))
        if f["__EVENTTARGET"]:
            row = self.shown[int(f["__EVENTTARGET"].split("$ctl")[1].split("$")[0])]
            number = cl.cell(row[0])
            self.opened.append(number)
            where = f"{ROOT}Case.aspx?CaseID={int(number[-5:])}&CaseNumber={number}"
            return 302, where.encode(), "text/plain"
        prefix = f["ctl00$MainContent$txtSearchText"]
        assert f["ctl00$MainContent$chkJudgmentOnly"] == "on"
        self.searches.append((prefix, f["ctl00$MainContent$ddlRequestCategory"]))
        self.shown = [r for r in self.rows if f"CV-{prefix}" in r[0]]
        capped = len(self.shown) >= self.cap
        small = len(prefix) > len("2018-00")
        return 200, _page(self.shown, "S" if small else self.state, capped).encode(), "text/html"


def _adapter(portal: FakePortal, sid: str = CIVIL, addresses: bool = False) -> CountySuiteListing:
    """The county's adapter on a fake portal; plain cases are opened only with `addresses` (the
    config's open_for_addresses), so the listing's own reading is tested without it."""
    client = PoliteClient(min_interval_s=0, retries=0, transport=portal.get,
                          post_transport=portal.post, sleep=lambda _s: None,
                          now=lambda: AT)  # fmt: skip
    cls = by_source_id(sid)
    assert issubclass(cls, CountySuiteListing)
    cfg = dataclasses.replace(cls.config, open_for_addresses=addresses)
    return type(cls.__name__, (cls,), {"config": cfg})(client=client)


def _load(portal: FakePortal, sid: str = CIVIL, addresses: bool = False,
          **params: str) -> tuple[dict[str, Any], dict[str, list[Mapping[str, Any]]]]:  # fmt: skip
    adapter = _adapter(portal, sid, addresses)
    fetched = adapter.fetch(FetchRequest({"year": "2018", "block": "00", **params}))
    tables: dict[str, list[Mapping[str, Any]]] = {}
    for r in adapter.normalize(fetched):
        tables.setdefault(r.table, []).append(r.row)
    return json.loads(fetched.content), tables


DJ, TAX = "Judgment: District Justice", "Municipal Lien Claim"


def test_registered_with_rates_and_debt_kinds() -> None:
    assert {c.source_id for c in all_countysuite_listing_adapters()} == {CIVIL, SUIT}
    for sid in (CIVIL, SUIT):
        cfg = by_source_id(sid).config  # type: ignore[attr-defined]
        assert cfg.fips == "42095" and cfg.first_day == date(2016, 12, 11)
        assert float(source_params(sid)["min_interval_s"]) >= 2.0
        assert debt_kinds()[sid] == "court_judgment"
    civil, suit = (by_source_id(s).config for s in (CIVIL, SUIT))  # type: ignore[attr-defined]
    assert set(civil.elsewhere) == set(suit.categories)  # no case is read twice or by neither


def test_config_checks(tmp_path: Path) -> None:
    src = (CONFIG_DIR / "courts_state" / f"{CIVIL}.yaml").read_text("utf-8")
    bad = tmp_path / "x.yaml"
    for old, new, why in (("blocks: 16", "blocks: 0", "blocks"),
                          ("countysuite_listing\n", "countysuite\n", "platform")):  # fmt: skip
        bad.write_text(src.replace(old, new, 1), "utf-8")
        with pytest.raises(ValueError, match=why):
            load_listing_config(bad)


def test_partitions_are_blocks_newest_year_first() -> None:
    parts = list(_adapter(FakePortal([])).partitions())
    assert parts[0] == {"year": "2026", "block": "00"} and parts[-1] == {
        "year": "2016",
        "block": "15",
    }
    assert len(parts) == 11 * 16


def test_field_helpers() -> None:
    assert split_amount("$1,950.10 (S - Satisfied - 10/30/2023)") == (
        "1950.10", "S - Satisfied", "2023-10-30T00:00:00")  # fmt: skip
    assert split_amount("$5.00") == ("5.00", "", None) and split_amount("") == ("", "", None)
    assert us_day("13/45/2020") is None and us_day("none") is None
    f = form_fields(_page(None))
    assert f == {"__VIEWSTATE": "S", "wd": "Select Date", "ctl00$MainContent$ddlSortOrder": "-1"}


def test_a_plain_case_is_read_from_the_listing() -> None:
    portal = FakePortal([
        _row("2018-00001", DJ, "DOE, JANE", "$950.10 (S - Satisfied - 10/30/2023)"),
        _row("2018-00001", DJ, "DOE, JOHN", "$950.10 (S - Satisfied - 10/30/2023)"),
        _row("2018-00002", "Judgment of Sentencing", "ROE, R", "$5.00"),
        _row("2018-00003", "Civil: Contract", "ROE, R", "$5.00"),
        _row("2018-00004", "Something New", "ROE, R", "$0.00"),
    ])  # fmt: skip
    data, t = _load(portal)
    assert portal.searches == [("2018-00", "0")] and portal.opened == [] and data["opened"] == 0
    assert [c["CaseNumber"][-5:] for c in data["cases"]] == ["00001", "00004"]
    (j,) = t["judgment"]
    assert j["judgment_uid"] == "pa.northampton:C-48-CV-2018-00001:J2018-01-26:950.10"
    assert j["entered_on"] == date(2018, 1, 26) and str(j["principal"]) == "950.10"
    assert len(t["judgment_obligor"]) == 2 and len(t["claim_holder"]) == 1
    assert [(e["event"], e["event_date"]) for e in t["judgment_event"]] == [
        ("satisfied", date(2023, 10, 30))
    ]
    assert {i["issue_code"] for i in t["data_issue"]} == {
        "case_category_unmapped", "judgment_date_missing"}  # fmt: skip


def _garnished() -> FakePortal:
    """A transcript, then a writ with a garnishee: the listing crosses debtors and amounts."""
    n, bank = "2018-00805", "BIG BANK NA"
    done = "$1861.31 (Attachment Dissolved - 06/24/2019)"
    return FakePortal(
        [_row(n, DJ, d, a, status="CLOSED") for d in ("DOE, JANE", bank)
         for a in ("$1468.78 (S - Satisfied - 09/11/2019)", done,
                   "$1861.31 (S - Satisfied - 09/11/2019)")],
        [_entry(805, "2018-01-26", 1468.78, "JUDGMENT TRANSCRIPT INDEXED", "DOE, JANE"),
         _entry(805, "2018-05-22", 1861.31, "WRIT OF EXECUTION INDEXED ", "DOE, JANE"),
         _entry(805, "2018-05-22", 1861.31, "WRIT OF EXECUTION INDEXED ", bank, "Garnishee",
                DispositionCategoryName="Attachment Dissolved",
                DispositionDate="2019-06-24T00:00:00.0000000"),
         _entry(805, "2018-10-24", 348.15, "PRAECIPE FOR JUDGMENT", bank, "Garnishee")],
    )  # fmt: skip


def test_writs_and_garnishees_are_not_judgments() -> None:
    portal = _garnished()
    data, t = _load(portal)
    assert portal.opened == ["C-48-CV-2018-00805"] and portal.asked == [[805]]
    (j,) = t["judgment"]
    assert str(j["principal"]) == "1468.78" and j["entered_on"] == date(2018, 1, 26)
    names = {p["party_id"]: p["raw_name"] for p in t["party"]}
    assert [names[o["party_id"]] for o in t["judgment_obligor"]] == ["DOE, JANE"]
    assert "BIG BANK NA" not in names.values()
    # The judgment has no disposition of its own, so the case's, printed beside it, is used.
    assert [(e["event"], e["event_date"]) for e in t["judgment_event"]] == [
        ("satisfied", date(2019, 9, 11))
    ]
    assert len(data["cases"][0]["Entries"]) == 4
    raw = json.dumps(data)
    assert "SECRET" not in raw and "1970" not in raw


def test_a_big_results_page_is_narrowed_before_opening() -> None:
    portal = _garnished()
    portal.state = "X" * (cl.BIG_STATE + 1)
    _load(portal)
    assert portal.searches == [("2018-00", "0"), ("2018-008", "0")]
    assert portal.opened == ["C-48-CV-2018-00805"]


def test_suits_are_opened_and_dated_by_entry() -> None:
    portal = FakePortal(
        [_row("2018-00001", "Civil: Contract", "DOE, JANE", "$5969.01", "Debt Collection"),
         _row("2018-00001", "Civil: Contract", "DOE, JANE", "$3469.01 (Vacated - 03/21/2019)"),
         _row("2018-00002", "Civil: Contract", "ROE, R", "$0.00")],
        [_entry(1, "2018-04-23", 5969.01, "DEFAULT JUDGMENT INDEXED", "DOE, JANE"),
         _entry(1, "2018-09-17", 3469.01, "AMENDED PRAECIPE FOR JUDGMENT", "DOE, JANE",
                DispositionCategoryName="Vacated",
                DispositionDate="2019-03-21T00:00:00.0000000")],
    )  # fmt: skip
    data, t = _load(portal, SUIT)
    assert [c for _, c in portal.searches] == ["130", "132", "133", "134", "135", "137"]
    assert "C-48-CV-2018-00002" not in portal.opened  # nothing but $0.00
    assert len(data["cases"]) == 2
    assert sorted((str(j["principal"]), j["entered_on"]) for j in t["judgment"]) == [
        ("3469.01", date(2018, 9, 17)), ("5969.01", date(2018, 4, 23))]  # fmt: skip
    assert [(e["judgment_uid"][-7:], e["event"]) for e in t["judgment_event"]] == [
        ("3469.01", "vacated")
    ]
    assert "judgment_date_missing" in {i["issue_code"] for i in t["data_issue"]}


def test_a_capped_block_is_searched_one_digit_longer() -> None:
    rows = [_row(f"2018-00{i}00", TAX, "ROE, R", "$5.00") for i in range(3)]
    portal = FakePortal(rows, cap=3)
    data, _ = _load(portal)
    assert [p for p, _ in portal.searches] == ["2018-00", *(f"2018-00{d}" for d in range(10))]
    assert len(data["cases"]) == 3 and data["capped"] == []


class Hangs(FakePortal):
    """Never answers a search that would list one of the numbers in `stuck`."""

    stuck: tuple[str, ...] = ()

    def post(self, url: str, headers: Mapping[str, str], body: bytes,
             timeout: float) -> tuple[int, bytes, str]:  # fmt: skip
        form = dict(urllib.parse.parse_qsl(body.decode(), keep_blank_values=True))
        prefix = form.get("ctl00$MainContent$txtSearchText", "")
        if any(n.startswith(prefix) for n in self.stuck):
            raise TimeoutError("The read operation timed out")
        return super().post(url, headers, body, timeout)


def test_a_search_never_answered_is_split_down_to_the_case_that_hangs_it() -> None:
    portal = Hangs([_row("2018-00100", TAX, "ROE, R", "$5.00"),
                    _row("2018-00123", TAX, "ROE, R", "$5.00")])  # fmt: skip
    portal.stuck = ("2018-00123",)
    data, t = _load(portal)
    assert [c["CaseNumber"][-5:] for c in data["cases"]] == ["00100"]
    assert data["unread"] == ["2018-00123"]
    issues = [i for i in t["data_issue"] if i["issue_code"] == "search_unanswered"]
    assert len(issues) == 1 and "2018-00123" in str(issues[0]["detail"])


def test_an_outage_fails_the_block() -> None:
    portal = Hangs([])
    portal.stuck = tuple(f"2018-00{n:03d}" for n in range(cl.MAX_UNREAD + 1))
    with pytest.raises(TimeoutError):
        _load(portal)


def test_debtors_with_different_dispositions_are_an_issue() -> None:
    group = [{"opened": "2018-01-26T00:00:00", "debtor": d, "creditor": "A", "amount": a}
             for d, a in (("X", "$5.00"), ("Y", "$5.00 (Satisfied - 01/02/2020)"))]  # fmt: skip
    (j,) = cl.judgments_from_rows(group)
    assert j["DispositionCategoryName"] == "Differs by debtor: none; Satisfied 2020-01-02"
    assert j["DispositionDate"] is None


def test_page_changes_and_failures_stop_the_read() -> None:
    with pytest.raises(RuntimeError, match="no result count"):
        listing_rows(_page(None))
    page = _page([_row("2018-00001", DJ, "X", "$1.00")])
    with pytest.raises(RuntimeError, match="columns changed"):
        listing_rows(page.replace('"col">Debtor', '"col">Payor'))
    with pytest.raises(RuntimeError, match="cells"):
        listing_rows(page.replace("<td>OPEN</td>", ""))
    assert listing_rows(_page([])) == ([], False)

    class Down(FakePortal):
        def post(self, *a: Any, **k: Any) -> tuple[int, bytes, str]:
            return 500, b"", "text/html"

    with pytest.raises(RuntimeError, match="HTTP 500"):
        _load(Down([]))
    assert not _adapter(Down([])).health().ok
    assert _adapter(FakePortal([_row("2025-01001", DJ, "X", "$1.00")])).health().ok


def test_recorded_fixtures_normalize() -> None:
    for sid, n_judgments in ((CIVIL, 5), (SUIT, 1)):
        (path,) = (FIXTURES / sid).glob("*.json")
        adapter = by_source_id(sid)()
        rows = list(adapter.normalize(
            Fetched(sid, "fixture", AT, 200, path.read_bytes(), "application/json")))  # fmt: skip
        assert sum(r.table == "judgment" for r in rows) == n_judgments
        assert all(r.row["raw_name"].startswith("TESTOWNER") for r in rows if r.table == "party")


def test_an_opened_case_keeps_its_debtors_address() -> None:
    placed = {"CaseContactCategoryName": "Defendant", "IsPrivate": False, "ContactId": 4,
              "Contact": {"ContactId": 4, "LastNameFirstFullName": "DOE, JANE",
                          "DateOfBirth": "1970-01-01",
                          "ContactAddresses": [{"IsMailing": True, "IsPrivate": False,
                                                "EndDate": None,
                                                "Address": {"Address1": "12 TEST RD",
                                                            "City": "EASTON", "State": "PA",
                                                            "PostalCode": "18042",
                                                            "Phone": "555-0100"}}]}}  # fmt: skip
    portal = FakePortal(
        [_row("2018-00001", "Civil: Contract", "DOE, JANE", "$5969.01", "Debt Collection")],
        [_entry(1, "2018-04-23", 5969.01, "DEFAULT JUDGMENT INDEXED", "DOE, JANE",
                DebtorContact=placed)],
    )  # fmt: skip
    data, t = _load(portal, SUIT)
    assert data["cases"][0]["DebtorAddresses"] == [
        {"ContactId": 4, "Name": "DOE, JANE", "Address1": "12 TEST RD", "Address2": None,
         "City": "EASTON", "State": "PA", "PostalCode": "18042"}
    ]  # fmt: skip
    assert "555-0100" not in json.dumps(data) and "1970-01-01" not in json.dumps(data)
    (address,) = t["address"]
    assert (address["line1"], address["city"], address["zip5"]) == ("12 TEST RD", "EASTON", "18042")
    placed_parties = [p for p in t["party"] if p["address_id"] == address["address_id"]]
    assert len(placed_parties) == 1
    assert {o["party_id"] for o in t["judgment_obligor"]} == {placed_parties[0]["party_id"]}


def test_with_open_for_addresses_a_plain_case_is_opened_for_its_debtors_address_only() -> None:
    placed = {"CaseContactCategoryName": "Defendant", "IsPrivate": False, "ContactId": 4,
              "Contact": {"ContactId": 4, "LastNameFirstFullName": "DOE, JANE",
                          "ContactAddresses": [{"IsPrimary": True, "Address": {
                              "Address1": "12 TEST RD", "City": "EASTON", "State": "PA",
                              "PostalCode": "18042"}}]}}  # fmt: skip
    rows = [_row("2018-00001", DJ, "DOE, JANE", "$950.10 (S - Satisfied - 10/30/2023)"),
            _row("2018-00001", DJ, "DOE, JOHN", "$950.10 (S - Satisfied - 10/30/2023)"),
            _row("2018-00004", "Something New", "ROE, R", "$0.00")]  # fmt: skip
    # An entry that would change the judgment if it were read as one.
    entries = [_entry(1, "2019-02-02", 1.0, "SOMETHING", "DOE, JANE", DebtorContact=placed)]
    plain, plain_t = _load(FakePortal(rows, entries))
    portal = FakePortal(rows, entries)
    data, t = _load(portal, addresses=True)
    # Only the case with an amount is opened; its judgment is the listing's, as without the
    # switch, and its debtor now has the address.
    assert portal.opened == ["C-48-CV-2018-00001"] and "Entries" not in data["cases"][0]
    assert data["opened"] == 0 and data["opened_for_addresses"] == 1  # "opened" keeps its sense
    assert data["addresses_unread"] == []
    for table, fields in (("judgment", ("judgment_uid", "entered_on", "principal")),
                          ("judgment_event", ("judgment_uid", "event", "event_date")),
                          ("judgment_obligor", ("judgment_uid", "party_id"))):  # fmt: skip
        assert [[r[f] for f in fields] for r in t[table]] == [
            [r[f] for f in fields] for r in plain_t[table]
        ]
    (address,) = t["address"]
    assert (address["line1"], address["zip5"]) == ("12 TEST RD", "18042")
    placed_ids = {p["party_id"] for p in t["party"] if p["address_id"] == address["address_id"]}
    owed = {o["party_id"] for o in t["judgment_obligor"]}
    assert len(placed_ids) == 1 and placed_ids < owed  # DOE, JOHN has no address on record
    assert "DebtorAddresses" not in plain["cases"][0] and "address" not in plain_t


def test_northampton_opens_plain_cases_for_addresses() -> None:
    cls = by_source_id(CIVIL)
    assert issubclass(cls, CountySuiteListing)
    assert cls.config.open_for_addresses


def test_an_address_only_open_that_fails_loses_only_the_addresses() -> None:
    class NoRedirect(FakePortal):
        def post(self, url: str, headers: Mapping[str, str], body: bytes,
                 timeout: float) -> tuple[int, bytes, str]:  # fmt: skip
            if "__EVENTTARGET=grid" in body.decode():
                return 200, b"<html>no case here</html>", "text/html"
            return super().post(url, headers, body, timeout)

    rows = [_row("2018-00001", DJ, "DOE, JANE", "$950.10 (S - Satisfied - 10/30/2023)")]
    _, plain_t = _load(FakePortal(rows))
    data, t = _load(NoRedirect(rows), addresses=True)
    assert data["addresses_unread"] == ["C-48-CV-2018-00001"] and "address" not in t
    assert [j["judgment_uid"] for j in t["judgment"]] == [
        j["judgment_uid"] for j in plain_t["judgment"]
    ]
    assert "debtor_addresses_unread" in {i["issue_code"] for i in t["data_issue"]}


def test_a_garnishees_address_is_not_kept() -> None:
    portal = _garnished()
    bank = portal.entries[2]["DebtorContact"]
    bank["Contact"]["ContactAddresses"] = [
        {"IsMailing": True, "Address": {"Address1": "77 GARNISHEE AVE", "City": "EASTON",
                                        "State": "PA", "PostalCode": "18042"}}]  # fmt: skip
    data, t = _load(portal, addresses=True)
    assert "GARNISHEE AVE" not in json.dumps(data) and "address" not in t
