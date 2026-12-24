"""Ohio courts on Benchmark: Columbiana, Warren and Wayne counties (benchmark_courts.py)."""

from __future__ import annotations

import json
import urllib.parse
from collections.abc import Mapping
from datetime import date
from decimal import Decimal
from typing import Any

import pytest

from equity.adapters import benchmark_courts as bc
from equity.adapters.base import FetchRequest
from equity.adapters.caselook_courts import SessionLost
from equity.adapters.http import PoliteClient
from equity.quality.gates import provenance_violations
from tests.test_adapter_contract import ADAPTER_FIXTURES, check_contract

LIENS, NO_ADDRESS = "oh.columbiana.judgment_liens", "oh.warren.judgment_liens"
CIVIL = "oh.wayne.municipal_civil_judgments"
MIXED = "oh.wayne.judgment_liens"  # certificates among other miscellaneous cases
TYPES = (
    "JUDGMENT LIEN",
    "CERT OF JUDG",
    "CIVIL (MUNI)",
    "SMALL CLAIMS",
    "CRIMINAL (MUNI)",
    "MISC CIVIL CP",
)
LIBRARY = '<script src="https://www.google.com/recaptcha/api.js"></script>'
BOX = '<div class="g-recaptcha" data-sitekey="x"></div>'
FORM = (
    '<form action="/x" class="searchform" method="post">'
    '<input name="__RequestVerificationToken" type="hidden" value="t" />'
    '<input type="hidden" name="type" value="Name" /><input type="hidden" name="openedFrom" />'
    '<input type="hidden" name="openedTo" /><input type="hidden" name="courtTypes" />'
    '<input type="text" name="search" /></form><select id="courTypes">'
    + "".join(f'<option value="{i}">{t}&#160;</option>' for i, t in enumerate(TYPES, 1))
    + "</select>"
)
COLUMNS = ("nameCol", "partyTypeCol", "caseNumberCol", "statusCol")

Party = tuple[str, str]  # (the site's word for a side, name)
BANK, ANN, BOB = (
    ("PLAINTIFF", "TESTOWNER BANK NA"), ("DEFENDANT", "TESTOWNER, ANN"),
    ("ADD. DEFENDANT", "TESTOWNER, BOB"),
)  # fmt: skip
OTHERS = (("JUDGE", "TESTJUDGE, A"), ("ATTORNEY", "TESTLAWYER, B"), ("EMPLOYER", "TESTCO"))


def case(*docket: tuple[str, str], parties: tuple[Party, ...] = (BANK, ANN, *OTHERS),
         cause: str = "MONEY COMPLAINT", status: str = "OPEN") -> dict[str, Any]:  # fmt: skip
    return {"docket": docket, "parties": parties, "cause": cause, "status": status}


def summary(c: dict[str, Any]) -> str:
    rows = "".join(
        f"<tr><td>{side}</td><td><div><a href='#'>{name}</a></div><div>AKA OTHER NAME</div></td>"
        "<td>12 TEST ST<br />TESTVILLE, OH 43999</td><td>TESTLAWYER, B</td></tr>"
        for side, name in c["parties"]
    )
    return (
        f"<dt>Case Type:</dt><dd>{c['cause']}&#160;</dd><dt>Status:</dt><dd>{c['status']} </dd>"
        "<dt>Clerk File Date:</dt><dd><span>6/4/2019</span></dd>"
        '<table id="gridParties"><tr><th>Type </th><th>Party Name </th><th>Address</th>'
        f"<th>Attorney </th></tr>{rows}</table>"
    )  # fmt: skip


def docket(c: Mapping[str, Any]) -> str:
    rows = "".join(f"<tr><td></td><td></td><td>{d}</td><td>{t}</td></tr>" for d, t in c["docket"])
    return f"<table><tr><th>Image</th><th>Date</th><th>Entry</th></tr>{rows}</table>"


class Site:
    """The portal: its form, one day's list and the cases on it."""

    def __init__(self, cases: Mapping[str, dict[str, Any]], box: bool = False) -> None:
        self.cases, self.box = cases, box
        self.asked: list[str] = []
        self.sent: list[dict[str, str]] = []
        self.next_day: set[str] = set()  # cases filed at the midnight that ends the day
        self.midnight = False  # whether that midnight alone was asked for
        self.lost = 0  # cases that answer with the front page before the site works

    @property
    def rows(self) -> list[tuple[int, str, str, str, str]]:
        return [(i, n, side, name, c["status"]) for i, (n, c) in enumerate(self.cases.items(), 1)
                if not self.midnight or n in self.next_day
                for side, name in c["parties"]]  # fmt: skip

    def answer(self, url: str) -> str:
        path = urllib.parse.urlsplit(url).path.split("/", 2)[2]
        self.asked.append(path)
        if path == "Home.aspx/Search":
            return LIBRARY + (BOX if self.box else "") + FORM
        if self.lost:
            self.lost -= 1
            return LIBRARY
        name, cid = path.removeprefix("CourtCase.aspx/").split("/")
        assert url.endswith(f"?digest=D{cid}%3D")
        c = list(self.cases.values())[int(cid) - 1]
        return {"DetailsSummary": summary, "CaseDockets": docket}[name](c)

    def get(self, url: str, headers: Mapping[str, str], timeout: float) -> tuple[int, bytes, str]:
        if url.endswith("robots.txt"):
            return 404, b"", "text/html"
        return 200, self.answer(url).encode(), "text/html"

    def post(
        self, url: str, headers: Mapping[str, str], body: bytes, timeout: float
    ) -> tuple[int, bytes, str]:
        said = dict(urllib.parse.parse_qsl(body.decode(), keep_blank_values=True))
        self.sent.append(said)
        if url.endswith("/Search.aspx/CaseSearch"):
            start = int(said["start"])
            data = [
                {"0": "", "1": name, "2": f" {side} ", "4": status,
                 "3": f'<a href="/x/CourtCase.aspx/Details/{i}?digest=D{i}%3D&amp;a=1">{n}</a>'}
                for i, n, side, name, status in self.rows[start : start + int(said["length"])]
            ]  # fmt: skip
            out = json.dumps({"recordsTotal": len(self.rows), "data": data})
            return 200, out.encode(), "text/html"
        first, last = (date(int(y), int(m), int(d)) for m, d, y in
                       (said[k].split("/") for k in ("openedFrom", "openedTo")))  # fmt: skip
        self.midnight = first > last
        listed = [n for n in self.cases if not self.midnight or n in self.next_day]
        if not listed:
            out = "<style>#gridSearchResults {}</style><div>Cases Found</div> 0 </div>"
        elif len(listed) == 1:  # the site skips the list
            cid = list(self.cases).index(listed[0]) + 1
            out = f"var cid = {cid}; var caseDigest = 'D{cid}%3D'; var caseNumber = '{listed[0]}';"
        else:
            heads = "".join(f'<th class="{c}"></th>' for c in ("x", *COLUMNS))
            out = f'{LIBRARY}<table id="gridSearchResults">{heads}</table>'
        return 200, out.encode(), "text/html"

    def adapter(self, source_id: str) -> bc.BenchmarkCourt:
        cls = next(a for a in bc.all_benchmark_courts_adapters() if a.source_id == source_id)
        return cls(PoliteClient(transport=self.get, post_transport=self.post,
                                sleep=lambda s: None))  # fmt: skip


def rows_of(site: Site, source_id: str) -> dict[str, list[dict[str, Any]]]:
    a = site.adapter(source_id)
    out: dict[str, list[dict[str, Any]]] = {}
    for r in a.normalize(a.fetch(FetchRequest({"day": "2019-06-04"}))):
        out.setdefault(r.table, []).append(dict(r.row))
    return out


def names(rows: dict[str, list[dict[str, Any]]], table: str, key: str) -> list[str]:
    ids = {r[key] for r in rows.get(table, [])}
    return [p["raw_name"] for p in rows["party"] if p["party_id"] in ids]


GRANTED = ("07/18/2019", "JUDGMENT GRANTED IN FAVOR OF PLAINTIFF IN THE AMOUNT OF $1,163.76 PLUS "
           "COURT COSTS AND INTEREST AT THE RATE OF 3% PER ANNUM")  # fmt: skip
UNPRICED = ("07/18/2019", "JUDGMENT GRANTED IN FAVOR OF PLT (S) AGAINST THE DEF (S) - CC MAIL")
CLAIM = ("06/04/2019", "COMPLAINT FILED IN THE AMT OF $900.00 WITH INT AT 5%")


def test_the_form_asks_for_the_days_civil_cases_only() -> None:
    site = Site({})
    assert rows_of(site, CIVIL) == {}
    asked = site.sent[0]
    assert (asked["type"], asked["courtTypes"]) == ("All", "3,4")
    assert asked["openedFrom"] == asked["openedTo"] == "6/4/2019"
    assert asked["__RequestVerificationToken"] == "t"


def test_a_captcha_box_stops_the_adapter_and_the_library_alone_does_not() -> None:
    with pytest.raises(RuntimeError, match="CAPTCHA"):
        rows_of(Site({}, box=True), CIVIL)
    assert "judgment" in rows_of(Site({"2019 CV-F 1": case(GRANTED)}), CIVIL)


def test_a_money_judgment() -> None:
    paid = ("06/10/2021", "SATISFACTION OF JUDGMENT FILED. JUDGMENT IS SATISFIED")
    rows = rows_of(Site({"2019 CV-F 000001": case(paid, GRANTED, CLAIM)}), CIVIL)
    (j,) = rows["judgment"]
    assert (j["principal"], j["entered_on"]) == (Decimal("1163.76"), date(2019, 7, 18))
    assert names(rows, "judgment_obligor", "party_id") == ["TESTOWNER, ANN"]
    assert names(rows, "claim_holder", "holder_party_id") == ["TESTOWNER BANK NA"]
    assert [(e["event"], e["event_date"]) for e in rows["judgment_event"]] == [
        ("satisfied", date(2021, 6, 10))
    ]
    assert {a["city"] for a in rows["address"]} == {"TESTVILLE"}
    assert len(rows["party"]) == 2 and "data_issue" not in rows


def test_a_judgment_without_an_amount_is_kept_for_a_money_claim_only() -> None:
    second = ("07/18/2019", "JUDGMENT ENTRY SIGNED BY JUDGE AND FILED. SECOND CAUSE HEARING HELD. "
              "JUDGMENT GRANTED TO PLAINTIFF")  # fmt: skip
    rows = rows_of(Site({
        "2019 CV-F 1": case(UNPRICED, CLAIM),
        "2019 CV-G 2": case(UNPRICED, cause="FORCIBLE ENTRY AND DETAINER"),
        "2019 CV-G 3": case(second, cause="FORCIBLE ENTRY AND DETAINER"),
    }), CIVIL)  # fmt: skip
    assert [j["principal"] for j in rows["judgment"]] == [None, None]
    assert {i["issue_code"] for i in rows["data_issue"]} == {"judgment_amount_unread"}
    assert ["900.00" in str(i["detail"]) for i in rows["data_issue"]] == [True, False]


def test_one_judgment_entered_twice_is_one_and_several_debtors_are_flagged() -> None:
    again = ("07/20/2019", GRANTED[1])
    rows = rows_of(Site({"2019 CV-I 1": case(again, GRANTED, parties=(BANK, ANN, BOB))}), CIVIL)
    (j,) = rows["judgment"]
    assert j["entered_on"] == date(2019, 7, 18) and len(rows["judgment_obligor"]) == 2
    assert rows["judgment_detail"][0]["court_level"] == "small_claims"
    assert [i["issue_code"] for i in rows["data_issue"]] == ["judgment_sides_assumed"]


@pytest.mark.parametrize(
    ("said", "amount", "how"),
    [
        ("Judgment Docket Entry (001) Judgment For Plaintiff by Default Damages : $1,082.94 and "
         "Costs of $200.00 plus Interest at 3% per annum", "1082.94", "default"),
        ("JUDGMENT ENTRY SIGNED BY JUDGE AND FILED. COURT ORDERS THAT THE DEFENDANT PAY THE "
         "PLAINTIFF $3000.00 WITH INTEREST AT A RATE OF 3%", "3000.00", "unknown"),
        ("CONSENT JUDGMENT ENTRY GRANTED.", None, "consent"),
        ("AGREED JUDGMENT ENTRY FILED", None, "agreed"),
        ("ENTRY FOR SUMMARY JUDGMENT", None, "summary"),
        ("AGREED/CONSENT JUDGMENT GRANTED IN FAVOR OF PLAINTIFF AND AGAINST DEF(S)", None,
         "consent"),
    ],
)  # fmt: skip
def test_the_wordings_of_a_judgment(said: str, amount: str | None, how: str) -> None:
    j = bc.judgment(said)
    assert j is not None and not j["defendant_won"]
    assert (j["amount"], j["how"]) == (Decimal(amount) if amount else None, how)


@pytest.mark.parametrize(
    "said",
    [
        CLAIM[1], "MOTION FOR DEFAULT JUDGMENT FILED", "COPIES OF JUDGMENT ENTRY ISSUED",
        "AMOUNT CLAIMED $1,082.94 PLUS 3% FROM JUDGMENT", "SATISFACTION OF JUDGMENT FILED",
        "CERTIFICATE OF JUDGMENT ISSUED TO ATTORNEY FOR PLAINTIFF",
        "JUDGMENT ENTRY SIGNED BY JUDGE AND FILED. MOTION TO CONTINUE GRANTED.",
        "JUDGMENT GRANTED IN FAVOR OF DEFENDANT", "CERTIFIED COPY OF JUDGMENT ENTRY",
        "ORDER OF GARNISHMENT ON A JUDGMENT IN THE AMOUNT OF $500.00",
    ],
)  # fmt: skip
def test_what_is_not_a_judgment(said: str) -> None:
    assert bc.judgment(said) is None


@pytest.mark.parametrize(
    ("said", "yes"),
    [
        ("SATISFACTION OF JUDGEMENT", True), ("OFFICIAL SATISFACTION", True),
        ("SATISFACTION OF JUDGMENT FILED - CC MAIL", True), ("SATISFACTION", True),
        ("SATISFIED WRIT OF RESTITUTION", False), ("RELEASE OF GARNISHEE", False),
        ("SATISFACTION OF GARNISHMENT", False),
    ],
)  # fmt: skip
def test_what_satisfies_a_judgment(said: str, yes: bool) -> None:
    assert bool(bc._SATISFIED.search(said)) is yes


def test_certificates_without_addresses_are_read_off_the_list() -> None:
    primary = ("PRIMARY DEF.", "TESTOWNER, ANN")
    released = ("08/01/2019", "CERTIFICATE OF JUDGMENT STATE RELEASED (JOURNAL BOOK 1 PAGE 2)")
    site = Site({
        "19CJ000001": case(parties=(BANK, ("PLAINTIFF", "TEST BK (Alias)"), primary)),
        "19CJ000002": case(released, parties=(BANK, primary, BOB), status="CLOSED"),
    })  # fmt: skip
    rows = rows_of(site, NO_ADDRESS)
    assert site.asked == ["Home.aspx/Search", "CourtCase.aspx/CaseDockets/2"]
    assert [j["entered_on"] for j in rows["judgment"]] == [date(2019, 6, 4)] * 2
    assert len(rows["judgment_obligor"]) == 3 and "address" not in rows
    assert {f["filing_kind"] for f in rows["judgment_lien_filing"]} == {"certificate"}
    assert [e["event_date"] for e in rows["judgment_event"]] == [date(2019, 8, 1)]


def test_a_certificate_with_addresses_and_a_creditor_that_is_not_kept() -> None:
    support = ("PLAINTIFF", "TEST COUNTY CHILD SUPPORT ENFORCEMENT AGENCY")
    a = Site({"2019 JL 1": case(), "2019 JL 2": case(parties=(support, ANN))}).adapter(LIENS)
    raw = a.fetch(FetchRequest({"day": "2019-06-04"}))
    data = json.loads(raw.content)
    assert data["left_out"]["creditor"] == 1 and len(data["cases"]) == 1
    assert "address" in {r.table for r in a.normalize(raw)}


def test_a_court_that_names_creditors_and_debtors_and_mixes_case_types() -> None:
    creditor, debtor = ("CREDITOR", "TEST BANK"), ("DEBTOR", "TESTOWNER, ANN")
    released = ("1/16/2025", "RELEASE OF CERTIFICATE OF JUDGMENT")
    site = Site({
        "2019 CVCJ-X 1": case(parties=(creditor, debtor), cause="CERTIFICATE OF JUDGMENT/STATE"),
        "2019 CVCJ-X 2": case(released, parties=(creditor, debtor, BOB), status="CLOSED",
                              cause="CERTIFICATE OF JUDGMENT"),
        "2019 CVCJ-X 3": case(cause="MISCELLANEOUS CASES"),
    })  # fmt: skip
    a = site.adapter(MIXED)
    raw = a.fetch(FetchRequest({"day": "2019-06-04"}))
    data = json.loads(raw.content)
    assert data["left_out"]["other_type"] == 1 and len(data["cases"]) == 2
    rows = list(a.normalize(raw))
    tables = [x.table for x in rows]
    assert tables.count("judgment") == 2 and tables.count("judgment_obligor") == 3
    assert tables.count("claim_holder") == 2 and "address" in tables
    assert [x.row["event_date"] for x in rows if x.table == "judgment_event"] == [date(2025, 1, 16)]


@pytest.mark.parametrize(
    ("said", "side"),
    [("DEBTOR", "Defendant"), ("CREDITOR", "Plaintiff"), ("PRIMARY DEF.", "Defendant"),
     ("CREDITOR ATTORNEY", ""), ("JUDGE", ""), ("EMPLOYER", "")],
)  # fmt: skip
def test_the_side_a_party_is_on(said: str, side: str) -> None:
    assert bc.side_of(said) == side


def test_every_page_of_the_list_is_read() -> None:
    cases = {f"2019 JL {n:05}": case(parties=(BANK, ANN, BOB)) for n in range(70)}
    site = Site(cases)
    total, found = site.adapter(LIENS).day_cases(date(2019, 6, 4))
    assert (total, len(found)) == (210, 70)
    assert [s["start"] for s in site.sent if "start" in s] == ["0", "100", "200"]


def test_the_next_days_cases_are_left_to_their_own_day() -> None:
    primary = ("PRIMARY DEF.", "TESTOWNER, ANN")
    site = Site({f"19CJ00000{n}": case(parties=(BANK, primary)) for n in (1, 2, 3)})
    for later in ({"19CJ000002"}, {"19CJ000002", "19CJ000003"}):  # a lone case skips the list
        site.next_day, site.sent = later, []
        rows = rows_of(site, NO_ADDRESS)
        kept = {f"19CJ00000{n}" for n in (1, 2, 3)} - later
        assert {c["case_number_raw"] for c in rows["court_case"]} == kept
        asked = [(s["openedFrom"], s["openedTo"]) for s in site.sent if "openedFrom" in s]
        assert asked == [("6/4/2019", "6/4/2019"), ("6/5/2019", "6/4/2019")]


def test_a_case_page_with_another_day_stops_the_load() -> None:
    a = Site({"2019 JL 1": case(), "2019 JL 2": case()}).adapter(LIENS)
    with pytest.raises(RuntimeError, match="a case filed on another day"):
        a.fetch(FetchRequest({"day": "2019-06-03"}))


def test_a_lost_session_lists_the_day_again() -> None:
    site = Site({"2019 CV-F 1": case(GRANTED), "2019 CV-F 2": case(GRANTED)})
    site.lost = 1
    assert len(rows_of(site, CIVIL)["judgment"]) == 2
    assert site.asked.count("Home.aspx/Search") == 2


def test_pages_that_changed_are_errors() -> None:
    with pytest.raises(SessionLost):
        bc.summary(LIBRARY)
    with pytest.raises(SessionLost):
        bc.docket(LIBRARY)
    site = Site({})
    site.answer = lambda url: FORM.replace("CIVIL (MUNI)", "OTHER")  # type: ignore[method-assign]
    with pytest.raises(RuntimeError, match="court types not offered"):
        rows_of(site, CIVIL)


def test_a_scrubbed_fixture_reads_the_same() -> None:
    real = tuple((s, n.replace("TESTOWNER", "REALNAME")) for s, n in (BANK, ANN))
    a = Site({"2019 CV-F 1": case(GRANTED, UNPRICED, CLAIM, parties=real)}).adapter(CIVIL)
    raw = a.fetch(FetchRequest({"day": "2019-06-04"})).content
    assert not any(x in raw for x in (b"TESTLAWYER", b"TESTJUDGE", b"AKA"))
    content = a.scrub_fixture(raw)
    assert b"REALNAME" not in content
    before, after = (json.loads(x)["cases"][0]["docket"] for x in (raw, content))
    assert [bc.judgment(x["text"]) for x in before] == [bc.judgment(x["text"]) for x in after]


def test_recorded_courts_pass_the_source_contract(empty_db: Any) -> None:
    for cls in bc.all_benchmark_courts_adapters():
        files = sorted((ADAPTER_FIXTURES / cls.source_id).glob("*.json"))
        check_contract(cls, files, empty_db, gate=False)
    assert provenance_violations(empty_db) == []
