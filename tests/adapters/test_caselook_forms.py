"""Butler County (OH) Area Courts on the older CaseLook (src/equity/adapters/caselook_forms.py)."""

from __future__ import annotations

import json
import urllib.parse
from collections.abc import Mapping
from datetime import date
from decimal import Decimal
from typing import Any

import pytest

from equity.adapters import caselook_courts as c
from equity.adapters import caselook_forms as cf
from equity.adapters.base import FetchRequest
from equity.adapters.http import PoliteClient
from equity.quality.gates import provenance_violations
from tests.test_adapter_contract import ADAPTER_FIXTURES, check_contract

AREA1 = "oh.butler_area1.county_civil_judgments"
NOTICE = '<a href="recordSearch.php?k=acceptAgreementsearchForm0999">Accept</a>'
FORM = """<form id="searchForm" method="post" action="/recordSearch.php">
<input type="text" name="searchName" value=""><input type="text" name="searchCase" value="">
<input type="checkbox" name="searchAgency[]" value="0910" checked="true">
<input type="checkbox" name="searchAgency[]" value="0911" checked="true">
<input type="radio" name="searchBlock" value="25" checked>
<input type="hidden" name="searchType" value="mainSearch" />
<input type="hidden" name="k" value="search0999tok"></form>"""
WON = "JUDGMENT: J-FOR TESTOWNER BANK NATIONAL ASSOC IN THE AMOUNT OF $1234.50. INTEREST FROM"
LOST = "JUDGMENT: J-DEFAULT TESTOWNER, ANN IN THE AMOUNT OF $1234.50. INTEREST FROM"


def person(side: str, name: str) -> str:
    return (
        f"<tr><td><h4>{side}(s)</h4></td></tr><tr><th>{side} 1:</th> <td>{name}</td>"
        "<th>Attorney:</th> <td>TESTLAW</td></tr><tr><th>Address:</th> <td>12 TEST ST</td></tr>"
        "<tr><th>C/S/Z:</th> <td>TESTVILLE, OH 43999</td></tr>"
    )


def page(number: str, outcome: str = "J-DEFAULT", judged: str = "04/02/2018",
         amount: str = "$ 1,234.50", satisfied: str = "") -> str:  # fmt: skip
    return (
        f"<h3>Case Information: {number}</h3><table>"
        + person("Plaintiff", "TESTOWNER BANK NATIONAL ASSOCIATION")
        + person("Defendant", "TESTOWNER, ANN")
        + "<h4>Miscellaneous Information</h4><th>Filing Date:</th><td>03/05/2018</td>"
        "<th>Cause of Action:</th><td>CONTRACT/NOTE</td>"
        "<h4>Fines and Costs (this case/charge only)</h4><th>Judgment:</th><td>$7.00</td>"
        "<h4>Transactions (this case/charge only)</h4><th>Interest Rate:</th><td>9.000</td>"
        f"<h4>Disposition Information</h4><th>Judgment Date:</th><td>{judged}</td>"
        f"<th>Disposition:</th><td>{outcome}</td><th>Interest Rate:</th><td>5.000</td>"
        f"<th>Amount:</th><td>{amount}</td><th>Satisfied:</th><td>{satisfied}</td></table>"
    )


def docket(*lines: str, day: str = "04/02/2018") -> str:
    items = "".join(f"<li>{x}<br></li>" for x in lines)
    return (
        '<div id="docketInformation"></div>'
        f'<div class="docketEntryDate">{day}</div><div class="docketEntryLines"><ul>{items}</ul>'
        "</div>"
    )


class Site:
    def __init__(self, cases: Mapping[str, tuple[str, str]], total: int | None = None,
                 form: str = FORM) -> None:  # fmt: skip
        self.cases, self.total, self.form = cases, total, form
        self.asked: list[str] = []
        self.sent: list[dict[str, str]] = []

    def get(self, url: str, headers: Mapping[str, str], timeout: float) -> tuple[int, bytes, str]:
        if url.endswith("robots.txt"):
            return 200, b"User-agent: *\nDisallow: /quickCheck.php", "text/plain"
        key = urllib.parse.urlsplit(url).query.removeprefix("k=")
        self.asked.append(key)
        if key.startswith("page"):
            self.shown = int(key.partition("&p=")[2])
            return 200, self.listing(self.shown).encode(), "text/html"
        if not key:
            body = NOTICE
        elif key.startswith("acceptAgreement"):
            body = self.form
        else:
            kind, number = key.split("Multi")
            on = list(self.cases).index(number) // cf.PER_PAGE
            # the site opens only the cases of the result page it showed last
            body = self.cases[number][kind == "docket"] if on == self.shown else "An error occurred"
        return 200, body.encode(), "text/html"

    def post(
        self, url: str, headers: Mapping[str, str], body: bytes, timeout: float
    ) -> tuple[int, bytes, str]:
        self.sent.append(dict(urllib.parse.parse_qsl(body.decode(), keep_blank_values=True)))
        self.shown = 0
        return 200, self.listing(0).encode(), "text/html"

    def listing(self, n: int) -> str:
        """One page of the day's rows, with links to the others when there are more."""
        rows = "".join(
            f'<div class="record"><span class="fullCaseNumber">{n}</span>'
            f'<a href="recordSearch.php?k=caseMulti{n}">Case</a>'
            f'<a href="recordSearch.php?k=docketMulti{n}">Docket</a></div>'
            for n in list(self.cases)[n * cf.PER_PAGE : (n + 1) * cf.PER_PAGE]
        )
        total = len(self.cases) if self.total is None else self.total
        pages = "".join(f'<a href="recordSearch.php?k=page0999tok&p={p}">{p + 1}</a>'
                        for p in range(-(-total // cf.PER_PAGE)) if p != n)  # fmt: skip
        return f"<p>{total} matches were found</p>{rows}{pages if self.total is None else ''}"

    def adapter(self) -> cf.CaseLookForms:
        cls = next(a for a in cf.all_caselook_forms_adapters() if a.source_id == AREA1)
        return cls(PoliteClient(transport=self.get, post_transport=self.post,
                                sleep=lambda s: None))  # fmt: skip


def rows_of(site: Site) -> dict[str, list[dict[str, Any]]]:
    a = site.adapter()
    out: dict[str, list[dict[str, Any]]] = {}
    for r in a.normalize(a.fetch(FetchRequest({"day": "2018-03-05"}))):
        out.setdefault(r.table, []).append(dict(r.row))
    return out


def names(rows: dict[str, list[dict[str, Any]]], table: str, key: str) -> list[str]:
    ids = {r[key] for r in rows.get(table, [])}
    return [p["raw_name"] for p in rows["party"] if p["party_id"] in ids]


def test_only_civil_cases_of_one_court_are_opened() -> None:
    site = Site({"TRD1800001A": ("", ""), "CVF1800001": (page("CVF1800001"), docket(WON, LOST)),
                 "CRB1800002": ("", "")})  # fmt: skip
    rows = rows_of(site)
    assert site.asked == ["", "acceptAgreementsearchForm0999", "caseMultiCVF1800001",
                          "docketMultiCVF1800001"]  # fmt: skip
    (sent,) = site.sent
    assert (sent["searchAgency[]"], sent["searchBlock"], sent["k"]) == (
        "0910", "250", "search0999tok",
    )  # fmt: skip
    assert (sent["searchFMonth"], sent["searchFDay"], sent["searchFYear"]) == ("3", "5", "2018")
    assert [r["case_number_raw"] for r in rows["court_case"]] == ["CVF1800001"]


def test_a_default_judgment() -> None:
    case = (page("CVF1800001", satisfied="08/20/2020"), docket(WON, LOST, "ANSWER FILED"))
    rows = rows_of(Site({"CVF1800001": case}))
    (j,) = rows["judgment"]
    assert (j["principal"], j["entered_on"], j["rate"]) == (
        Decimal("1234.50"), date(2018, 4, 2), Decimal("0.050000"),
    )  # fmt: skip
    assert names(rows, "judgment_obligor", "party_id") == ["TESTOWNER, ANN"]
    # The docket cuts the bank's name short.
    assert names(rows, "claim_holder", "holder_party_id") == ["TESTOWNER BANK NATIONAL ASSOCIATION"]
    assert rows["judgment_detail"][0]["entry_method"] == "default"
    assert rows["judgment_event"][0]["event_date"] == date(2020, 8, 20)
    assert rows["court_case"][0]["nature_of_suit"] == "CONTRACT/NOTE"
    assert "data_issue" not in rows


def test_the_latest_docket_line_for_a_party_counts() -> None:
    lines = [
        {"day": day, "text": line}
        for day, line in (
            ("05/01/2018", "JUDGMENT: DISMISSED TESTOWNER, ANN IN THE AMOUNT OF $."),
            ("04/02/2018", LOST),
            ("04/02/2018", "JUDGMENT: J-FOR OTHER IN THE AMOUNT OF $5.00"),
            ("", WON),
        )
    ]
    assert cf.party_outcomes(lines, ["TESTOWNER, ANN", "TESTOWNER, BOB", ""]) == {
        "TESTOWNER, ANN": "DISMISSED"
    }


@pytest.mark.parametrize(
    ("whole", "issues", "judged"),
    [("J-DEFAULT", [], 1), ("J-FOR", ["judgment_sides_assumed"], 1), ("DISMISSED", [], 0)],
)
def test_without_a_docket_line_the_disposition_is_read(
    whole: str, issues: list[str], judged: int
) -> None:
    rows = rows_of(Site({"CVF1": (page("CVF1", whole), docket("DEFAULT JUDGMENT GRANTED"))}))
    assert [i["issue_code"] for i in rows.get("data_issue", [])] == issues
    assert len(rows.get("judgment", [])) == judged


def test_an_open_case_reads_no_docket() -> None:
    site = Site({"CVF1": (page("CVF1", "", judged="", amount="$ 0.00"), "")})
    a = site.adapter()
    data = json.loads(a.fetch(FetchRequest({"day": "2018-03-05"})).content)
    assert data["left_out"] == {"creditor": 0, "no_judgment": 1}
    assert not any(x.startswith("docket") for x in site.asked)


def test_every_page_of_a_busy_day_is_read() -> None:
    site = Site({f"TRD{i:07d}": ("", "") for i in range(600)})
    total, cases = site.adapter().day_cases(date(2018, 3, 5))
    assert total == 600 and len(cases) == 600
    assert site.asked[-2:] == ["page0999tok&p=1", "page0999tok&p=2"]


def test_the_cases_of_every_page_are_opened() -> None:
    cases = {f"TRD{i:07d}": ("", "") for i in range(600)}
    ours = [f"CVF180000{i}" for i in range(4)]
    order = list(cases)
    for at, number in zip((10, 300, 560, 20), ours, strict=True):  # not in the pages' order
        order.insert(at, number)
    judged = {n: (page(n), docket(LOST)) for n in ours}
    rows = rows_of(Site({n: judged.get(n) or cases[n] for n in order}))
    assert len(rows["judgment"]) == 4


def test_a_day_without_cases() -> None:
    assert rows_of(Site({})) == {}


def test_the_site_changing_stops_the_load() -> None:
    day = date(2018, 3, 5)
    with pytest.raises(RuntimeError, match="0 rows read of 4"):
        Site({}, total=4).adapter().day_cases(day)
    with pytest.raises(RuntimeError, match="search form has changed"):
        Site({}, form=FORM.replace("0910", "0999")).adapter().day_cases(day)
    with pytest.raises(c.SessionLost, match="no search form"):
        Site({}, form="Sorry").adapter().day_cases(day)
    with pytest.raises(RuntimeError, match="CAPTCHA"):
        Site({}, form=FORM + '<div class="g-recaptcha"></div>').adapter().day_cases(day)
    with pytest.raises(c.SessionLost, match="not a docket page"):
        cf.docket_lines("<p>Sorry</p>")


def test_contract_on_the_recorded_days(empty_db: Any) -> None:
    for cls in cf.all_caselook_forms_adapters():
        files = sorted((ADAPTER_FIXTURES / cls.source_id).glob("*.json"))
        assert files, cls.source_id
        check_contract(cls, files, empty_db, gate=False)
    assert not provenance_violations(empty_db)


def test_a_site_that_shows_the_first_page_again_is_not_taken_for_whole() -> None:
    class Deaf(Site):
        def listing(self, n: int) -> str:
            return super().listing(0)

    site = Deaf({f"18CVF{i:05d}": ("", "") for i in range(300)})
    with pytest.raises(RuntimeError, match="repeats an earlier one"):
        site.adapter().day_cases(date(2018, 3, 5))
