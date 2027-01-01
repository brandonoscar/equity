"""Ohio courts on CaseLook v3 (src/equity/adapters/caselook_courts.py)."""

from __future__ import annotations

import json
import re
import urllib.parse
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

import pytest

from equity.adapters import caselook_courts as c
from equity.adapters.base import Fetched, FetchRequest
from equity.adapters.http import PoliteClient
from equity.quality.gates import provenance_violations
from tests.test_adapter_contract import ADAPTER_FIXTURES, check_contract

HOST = "https://caselook.sandusky-county.org"
NOTICE = '<html>Notice<a href="{h}/search/{n}?accept=tok">Continue</a></html>'
FORM = """<form action="{h}/records/{n}" method="get" id="searchForm">
<input type="hidden" name="_token" value="abc">
<input type="text" id="fullName" name="fullName" value="">
<input type="date" id="fileDate" name="fileDate" value="">
<input type="checkbox" name="caseTypes[]" value="[&quot;CR&quot;]" checked=&quot;checked&quot;>
<input type="checkbox" name="caseTypes[]" value="[&quot;JL&quot;]" checked=&quot;checked&quot;>
<input type="checkbox" name="caseTypes[]" value="[&quot;CVF&quot;,&quot;CVG&quot;]">
<input type="radio" name="perPage" value="25"></form>"""
CERTIFICATE = (
    "CERTIFICATE OF JUDGMENT FILED FROM TESTVILLE MUNICIPAL COURT CASE<br>NUMBER 17CVF9 JUDGMENT "
    "RENDERED ON 1/2/18 IN THE AMOUNT OF $1,23<br>4.50 WITH 5% INTEREST FROM 1/2/18 WITH $99.5<br>"
    "0 COSTS, CLERK FEES $25.00 PAID BY ATTORNEY."
)


def party(side: str, name: str, outcome: str | None = None) -> str:
    out = "" if outcome is None else f"<br><label>Judgment:</label> {outcome}"
    return (f"<div><label>{side} 1:</label> {name}<br><label>D.B.A./A.K.A.:</label><br>"
            "<label>Address:</label> 12 TEST ST<br><label>City/Sate/ZIP:</label> TESTVILLE, "
            f"OH 43999<br></div><div><label>Attorney:</label> TESTLAW{out}<br></div>")  # fmt: skip


def page(number: str, parties: str, judged: str = "", amount: str = "$0", satisfied: str = "",
         rate: str = "") -> str:  # fmt: skip
    return (
        f"<main><h4>Test Court<br>Case Information - {number} - Civil </h4>"
        f'<a href="{HOST}/docket/7201/d-{number.split()[1]}">docket</a>{parties}'
        "<div><label>File Date:</label> 03/05/2018<br><label>Cause of Action:</label> ACCOUNT<br>"
        f"<label>Judgment Date:</label> {judged}<br><label>Judgment Amount:</label> {amount}<br>"
        f"<label>Satisfy Date:</label> {satisfied}<br><label>Interest Rate:</label> {rate}<br>"
        "<table><tr><td><label>Judgment:</label></td><td>$0.00</td></tr></table></main>"
    )


def docket(*entries: tuple[str, str]) -> str:
    return "".join(
        f'<h4 class="mb-0">{day}</h4><table><tr><td></td><td>{line}<br></td></tr></table>'
        for day, line in entries
    )


class Site:
    def __init__(self, cases: dict[str, tuple[str, str]], total: int | None = None,
                 lose: int = 0, twice: bool = False) -> None:  # fmt: skip
        self.cases, self.total, self.lose, self.twice = cases, total, lose, twice
        self.asked: list[str] = []

    def answer(self, url: str) -> str:
        at = urllib.parse.urlsplit(url)
        if at.path.startswith("/search/"):
            n = at.path.rsplit("/", 1)[1]
            return (
                (FORM if "accept=" in at.query else NOTICE).replace("{h}", HOST).replace("{n}", n)
            )
        if at.path.startswith("/records/"):
            if self.lose:
                self.lose -= 1
                return "<html>Page Expired</html>"
            self.query = urllib.parse.parse_qsl(at.query, keep_blank_values=True)
            rows = [k for k in self.cases for _ in range(2 if self.twice else 1)]
            at_row = (int(dict(self.query).get("page", 1)) - 1) * c.PER_PAGE
            shown = list(enumerate(rows, 1))[at_row : at_row + c.PER_PAGE]
            self.shown = {k for _, k in shown}
            hits = "".join(
                f'<h4 class="mb-0"><span class="badge badge-dark">{i}</span>{k.replace(" ", "")}'
                f'</h4><h4><a href="{HOST}/record/7201/{urllib.parse.quote(k)}">open</a></h4>'
                for i, k in shown
            )
            return f"<h4>{self.total or len(rows)} Matches Found</h4>{hits}"
        name = urllib.parse.unquote(at.path.rsplit("/", 1)[1])
        if at.path.startswith("/docket/"):
            return next(d for k, (_, d) in self.cases.items() if k.split()[1] == name[2:])
        # the site opens only the cases of the result page it showed last
        return self.cases[name][0] if name in self.shown else "An error occurred"

    def get(self, url: str, headers: Any, timeout: float) -> tuple[int, bytes, str]:
        if url.endswith("/robots.txt"):
            return 200, b"User-agent: *\nDisallow:\n", "text/plain"
        self.asked.append(url)
        return 200, self.answer(url).encode(), "text/html"

    def adapter(self, sid: str) -> c.CaseLook:
        cls = next(a for a in c.all_caselook_courts_adapters() if a.source_id == sid)
        return cls(PoliteClient(transport=self.get, sleep=lambda s: None))


LIENS, TRIAL = "oh.sandusky.judgment_liens", "oh.sandusky.county_civil_judgments"


def body(a: c.CaseLook) -> dict[str, Any]:
    out: dict[str, Any] = json.loads(a.fetch(FetchRequest({"day": "2018-03-05"})).content)
    return out


def rows_of(a: c.CaseLook) -> dict[str, list[dict[str, Any]]]:
    out: dict[str, list[dict[str, Any]]] = {}
    for r in a.normalize(a.fetch(FetchRequest({"day": "2018-03-05"}))):
        out.setdefault(r.table, []).append(dict(r.row))
    return out


def test_every_court_config_is_a_trial_or_lien_court() -> None:
    configs = [a.config for a in c.all_caselook_courts_adapters()]
    assert len(configs) >= 12
    assert all(x.case_types == ("JL",) for x in configs if x.kind == "liens")
    assert all(all(t.startswith("CV") for t in x.case_types) for x in configs if x.kind == "trial")
    assert all(x.first_day == date(2016, 12, 11) for x in configs)


def test_every_page_of_a_busy_day_is_read() -> None:
    site = Site({f"JL 2018{i:04d}": ("", "") for i in range(300)}, twice=True)
    total, cases = site.adapter(LIENS).day_cases(date(2018, 3, 5))
    assert total == 600 and len(cases) == 300  # 250 rows a page, one row per party
    assert [dict(urllib.parse.parse_qsl(u)).get("page") for u in site.asked[-3:]] == [
        None,
        "2",
        "3",
    ]


def test_the_cases_of_every_page_are_opened() -> None:
    people = party("Plaintiff", "TESTOWNER BANK NA") + party("Defendant", "TESTOWNER, ANN")
    names = [f"JL 2018{i:04d}" for i in range(300)]
    names = names[::2] + names[1::2]  # not listed by number
    site = Site(
        {n: (page(n, people), docket(("03/05/2018", "NOTHING"))) for n in names}, twice=True
    )
    day = body(site.adapter(LIENS))
    assert day["cases_opened"] == 300 and not day["broken"]
    assert sum("/records/" in u for u in site.asked) == 3 + 3  # listed, then page by page


def test_a_certificate_of_judgment() -> None:
    people = party("Plaintiff", "TESTOWNER BANK NA") + party("Defendant", "TESTOWNER, ANN")
    site = Site({"JL 20180001": (page("JL 20180001", people), docket(
        ("03/05/2018", CERTIFICATE), ("06/07/2019", "RELEASE AND SATISFACTION OF LIEN FILED.")))},
        twice=True)  # fmt: skip
    rows = rows_of(site.adapter(LIENS))
    assert sum("/record/" in u for u in site.asked) == 1  # listed once per party, opened once
    assert [v for k, v in site.query if k == "caseTypes[]"] == ['["JL"]']
    (j,) = rows["judgment"]
    assert (j["entered_on"], j["principal"]) == (date(2018, 1, 2), Decimal("1234.50"))
    assert (j["costs"], j["rate"]) == (Decimal("99.50"), Decimal("0.050000"))
    (f,) = rows["judgment_lien_filing"]
    assert (f["filing_kind"], f["filed_on"]) == ("certificate", date(2018, 3, 5))
    (e,) = rows["judgment_event"]
    assert (e["event"], e["event_date"]) == ("satisfied", date(2019, 6, 7))
    assert rows["address"][0]["zip5"] == "43999"
    assert "data_issue" not in rows


def test_a_certificate_the_rule_cannot_read_is_kept_and_flagged() -> None:
    people = party("Plaintiff", "TESTOWNER LLC") + party("Defendant", "TESTOWNER, ANN")
    entry = "CERTIFICATE OF JUDGMENT FILED. RECEIPT NO. 5 IN THE AMOUNT OF $ 30.00"
    site = Site({"JL 2": (page("JL 2", people), docket(("03/05/2018", entry)))})
    rows = rows_of(site.adapter(LIENS))
    assert rows["judgment"][0]["principal"] is None
    assert rows["judgment"][0]["entered_on"] == date(2018, 3, 5)  # the filing day
    assert [i["issue_code"] for i in rows["data_issue"]] == ["judgment_amount_unread"]


@pytest.mark.parametrize(
    ("entry", "released"),
    [
        ("AND SATISFACTION OF LIEN FILED.", True),
        ("RELEASE AND SATISFACTION OF JUDGMENT LIEN FILED", True),
        ("RELEASE OF LIEN FILED BY TESTOWNER", True),
        ("MOTION FOR SATISFACTION OF LIEN FILED", False),
        ("PARTIAL SATISFACTION OF LIEN FILED", False),
    ],
)
def test_what_counts_as_a_release(entry: str, released: bool) -> None:
    assert bool(c._LIEN_RELEASED.search(entry)) is released


def test_a_certificate_whose_amount_is_the_claim_amount() -> None:
    people = party("Plaintiff", "TESTOWNER LLC") + party("Defendant", "TESTOWNER, ANN")
    shown = page("JL 4", people, judged="02/01/2018").replace(
        "<label>Judgment Date:", "<label>Claim Amount:</label> $2,345.67<br><label>Judgment Date:"
    )
    entry = "CERTIFICATE OF JUDGMENT FILED/ISSUED FROM 17CV1 $25.00 PAID BY TESTOWNER"
    rows = rows_of(Site({"JL 4": (shown, docket(("03/05/2018", entry)))}).adapter(LIENS))
    (j,) = rows["judgment"]
    assert (j["principal"], j["entered_on"]) == (Decimal("2345.67"), date(2018, 2, 1))
    assert [i["issue_code"] for i in rows["data_issue"]] == ["judgment_amount_from_claim"]


@pytest.mark.parametrize(
    ("entry", "want"),
    [
        ("CERTIFICATE OF JUDGMENT FILED FROM X COURT JUDGMENT RENDERED ON 1/2/18 IN THE TOTAL SUM "
         "OF $7.50 WITH 5% INTEREST", ("7.50", date(2018, 1, 2), "0.050000", None, None)),
        ("CERTIFICATE OF JUDGMENT ISSUED FROM X COURT, JUDGMENT RENDERED ON 1/2/18, IN AN SUM OF "
         "$7.50, WITH 8% INTEREST FROM 1/2/18, AND $125 COURT COSTS, CLERK FEES $40",
         ("7.50", date(2018, 1, 2), "0.080000", "125.00", None)),
        ("JUDGMENT RENDERED 1/2/2018 IN FAVOR OF A AND AGAINST B IN THE SUM OF $1,007.50 AND COURT "
         "COSTS OF $90.00 (PAID)", ("1007.50", date(2018, 1, 2), None, "90.00", None)),
        ("PRECIPE/CERTIFICATE OF JUDGMENT FILED TAX TYPE: PERSONAL IN COME TAX SERIAL NO.: # "
         "ACCOUNT NO.: # AMOU NT: $1,234.50 SANDUSKY COU NTY CLERK FEES $40",
         ("1234.50", None, None, None, "STATE TAX: PERSONAL INCOME TAX")),
        ("TAX TYPE: STATE ANY OTHER NO.: # ACCOUNT NO.: # AMOUNT: $12.00",
         ("12.00", None, None, None, "STATE TAX")),
        ("CERTIFICATE OF JUDGMENT FILING FEE $30.00", (None, None, None, None, None)),
    ],
)  # fmt: skip
def test_the_certificate_wordings(entry: str, want: tuple[Any, ...]) -> None:
    got = c.certificate([{"day": "1/1/2020", "text": entry}])
    shown = (got["amount"], got["rendered"], got["rate"], got["costs"], got["tax"])
    assert tuple(str(x) if isinstance(x, Decimal) else x for x in shown) == want


def test_a_renewed_state_tax_lien_keeps_no_account_number() -> None:
    people = party("Plaintiff", "DEPARTMENT OF TAXATION") + party("Defendant", "TESTOWNER, ANN")
    entry = (
        "RENEWAL OF 15CJ123 PRECIPE/CERTIFICATE OF JUDGMENT FILED T<br>AX TYPE: SALES TAX "
        "SERIAL NO.: 02201234567890 ACCOUNT NO.: 123456789 AMOUNT: $900.10 FEES $40"
    )
    a = Site({"JL 5": (page("JL 5", people), docket(("03/05/2018", entry)))}).adapter(LIENS)
    assert "123456789" not in json.dumps(body(a))
    rows = rows_of(a)
    assert rows["judgment"][0]["principal"] == Decimal("900.10")
    assert rows["judgment_lien_filing"][0]["filing_kind"] == "renewal"
    assert rows["court_case"][0]["nature_of_suit"] == "STATE TAX: SALES TAX"


@pytest.mark.parametrize(
    "creditor",
    ["STATE OF OHIO", "TEST COUNTY CLERK OF COURTS", "TEST COUNTY CHILD SUPPORT ENFORCEMENT"],
)
def test_support_and_court_cost_creditors_are_only_counted(creditor: str) -> None:
    people = party("Plaintiff", creditor) + party("Defendant", "TESTOWNER, ANN")
    got = body(Site({"JL 3": (page("JL 3", people), "")}).adapter(LIENS))
    assert (got["cases"], got["left_out"]["creditor"]) == ([], 1)


def trial(outcomes: tuple[str | None, str | None], entry: str = "", **kw: str) -> Site:
    people = party("Plaintiff", "TESTOWNER LLC", outcomes[0]) + party(
        "Defendant", "TESTOWNER, ANN", outcomes[1]
    )
    return Site({"CVF 1800001": (page("CVF 1800001", people, **kw), docket(("04/02/2018", entry)))})


def test_a_trial_court_judgment_takes_its_cents_from_the_docket() -> None:
    site = trial(("J-FOR", "J-DEFAULT"), judged="04/02/2018", amount="$1,235", rate="8.000",
                 satisfied="05/01/2019",
                 entry="JUDGMENT: TESTOWNER, ANN IN THE AMOUNT OF $1234.50 + COSTS.")  # fmt: skip
    rows = rows_of(site.adapter(TRIAL))
    (j,) = rows["judgment"]
    assert (j["principal"], j["rate"]) == (Decimal("1234.50"), Decimal("0.080000"))
    assert j["entered_on"] == date(2018, 4, 2)
    assert rows["judgment_detail"][0]["entry_method"] == "default"
    assert rows["judgment_event"][0]["event_date"] == date(2019, 5, 1)
    assert "judgment_lien_filing" not in rows  # a lien only once a certificate is filed
    assert {p["role"] for p in rows["case_party"]} == {"debtor", "creditor"}


def test_a_judgment_against_the_plaintiff_makes_the_plaintiff_the_debtor() -> None:
    rows = rows_of(trial(("AGAINST", "FOR"), judged="04/02/2018", amount="$50").adapter(TRIAL))
    debtor = rows["judgment_obligor"][0]["party_id"]
    assert {p["raw_name"] for p in rows["party"] if p["party_id"] == debtor} == {"TESTOWNER LLC"}


def test_no_money_no_judgment() -> None:
    for outcomes in (("DISMISSED", "DISMISSED"), ("For", "Against")):
        rows = rows_of(trial(outcomes, judged="04/02/2018").adapter(TRIAL))
        assert set(rows) == {"source_record"}
    got = body(trial(("", "")).adapter(TRIAL))
    assert (got["cases"], got["left_out"]["no_judgment"]) == ([], 1)


def test_an_amount_only_the_docket_states_is_used_and_flagged() -> None:
    site = trial(("For", "Against"), judged="04/02/2018",
                 entry="ENTRY: JUDGEMENT FOR TESTOWNER FOR $310.00 AND COSTS")  # fmt: skip
    rows = rows_of(site.adapter(TRIAL))
    assert rows["judgment"][0]["principal"] == Decimal("310.00")
    assert [i["issue_code"] for i in rows["data_issue"]] == ["judgment_amount_from_docket"]


def test_a_court_without_outcomes_reads_the_defendants_as_debtors_and_says_so() -> None:
    rows = rows_of(trial((None, None), judged="04/02/2018", amount="$900").adapter(TRIAL))
    assert len(rows["judgment_obligor"]) == 1
    assert [i["issue_code"] for i in rows["data_issue"]] == ["judgment_sides_assumed"]


@pytest.mark.parametrize(
    ("outcomes", "debtor", "creditor"),
    [
        (("", "JUDGMENT"), "TESTOWNER, ANN", "TESTOWNER LLC"),
        (("", "J-DEFAULT"), "TESTOWNER, ANN", "TESTOWNER LLC"),
        (("AGAINST", ""), "TESTOWNER LLC", "TESTOWNER, ANN"),
        (("IJ-OTHER", "CT-AGAINST"), "TESTOWNER, ANN", "TESTOWNER LLC"),
    ],
)
def test_one_printed_side_gives_the_other(
    outcomes: tuple[str, str], debtor: str, creditor: str
) -> None:
    rows = rows_of(trial(outcomes, judged="04/02/2018", amount="$900").adapter(TRIAL))
    names = {p["party_id"]: p["raw_name"] for p in rows["party"]}
    assert [names[o["party_id"]] for o in rows["judgment_obligor"]] == [debtor]
    assert [names[h["holder_party_id"]] for h in rows["claim_holder"]] == [creditor]
    assert "data_issue" not in rows


@pytest.mark.parametrize(
    ("code", "method"),
    [("J-BOTH", "unknown"), ("J-AGREED", "agreed"), ("CONSENT", "consent"), ("OTHER", "unknown")],
)
def test_one_code_for_both_sides_reads_the_defendant_as_the_debtor(code: str, method: str) -> None:
    rows = rows_of(trial((code, code), judged="04/02/2018", amount="$900").adapter(TRIAL))
    debtor = rows["judgment_obligor"][0]["party_id"]
    assert [p["raw_name"] for p in rows["party"] if p["party_id"] == debtor] == ["TESTOWNER, ANN"]
    assert rows["judgment_detail"][0]["entry_method"] == method
    (issue,) = rows["data_issue"]
    assert (issue["issue_code"], issue["detail"]["outcomes"]) == ("judgment_sides_assumed", [code])


def test_outcomes_that_leave_no_debtor_are_flagged_unless_the_case_ended() -> None:
    for outcomes, codes in ((("J-FOR", "J-FOR"), ["judgment_sides_unread"]),
                            (("DISMISSED", "DISMISSED"), [])):  # fmt: skip
        rows = rows_of(trial(outcomes, judged="04/02/2018", amount="$900").adapter(TRIAL))
        assert "judgment" not in rows
        assert [i["issue_code"] for i in rows.get("data_issue", [])] == codes


def test_a_motion_or_garnishment_is_not_the_judgment_amount() -> None:
    lines = [{"text": "MOTION FOR DEFAULT JUDGMENT IN THE AMOUNT OF $5.00"},
             {"text": "GARNISHMENT ON JUDGMENT IN THE SUM OF $6.00"},
             {"text": "JUDGMENT IN THE SUM OF $7.00"}]  # fmt: skip
    assert c.judged_amounts(lines) == [Decimal("7.00")]


def test_a_captcha_stops_the_load_and_a_lost_session_is_opened_again() -> None:
    site = Site({}, lose=1)
    assert body(site.adapter(LIENS))["cases"] == []
    with pytest.raises(RuntimeError, match="not a result page"):
        body(Site({}, lose=9).adapter(LIENS))
    site = Site({})
    site.answer = lambda url: '<button class="g-recaptcha">'  # type: ignore[method-assign]
    with pytest.raises(RuntimeError, match="CAPTCHA"):
        body(site.adapter(LIENS))


def test_a_broken_case_page_is_flagged_and_several_stop_the_load() -> None:
    people = party("Plaintiff", "TESTOWNER LLC") + party("Defendant", "TESTOWNER, ANN")
    good = (page("JL 1", people), docket(("03/05/2018", CERTIFICATE)))
    bad = ("<h1>Server Error</h1>", "")
    rows = rows_of(Site({"JL 1": good, "JL 2": bad, "JL 3": bad}).adapter(LIENS))
    assert len(rows["judgment"]) == 1
    assert [(i["issue_code"], i["detail"]["case"]) for i in rows["data_issue"]] == [
        ("case_page_unavailable", "JL2"), ("case_page_unavailable", "JL3"),
    ]  # fmt: skip
    with pytest.raises(RuntimeError, match="not a case page"):
        body(Site({f"JL {i}": bad for i in range(4)}).adapter(LIENS))


def test_records_the_site_has_lost_are_flagged_after_a_second_session() -> None:
    lost = ("<p>The case information could not be found. Please return to the search page</p>", "")
    a = Site({f"JL {i}": lost for i in range(3)}).adapter(LIENS)
    waits: list[float] = []
    a.client.sleep = waits.append
    rows = rows_of(a)
    assert "judgment" not in rows
    assert [i["detail"]["case"] for i in rows["data_issue"]] == ["JL0", "JL1", "JL2"]
    assert 60.0 not in waits  # one new session told for all three
    with pytest.raises(RuntimeError, match="no record of a case it lists"):
        body(Site({f"JL {i}": lost for i in range(6)}).adapter(LIENS))
    # Another case of the day opens, so the site is working: every lost record is flagged.
    good = (page("JL 9", party("Plaintiff", "TEST BANK")), docket(("03/05/2018", CERTIFICATE)))
    rows = rows_of(Site({f"JL {i}": lost for i in range(6)} | {"JL 9": good}).adapter(LIENS))
    lost_ones = [i for i in rows["data_issue"] if i["issue_code"] == "case_page_unavailable"]
    assert len(lost_ones) == 6
    # None of the day's cases opens, but one filed two days before does.
    site = Site({f"JL {i}": lost for i in range(6)} | {"JL 9": good})
    listed = site.answer

    def by_day(url: str) -> str:
        if "/records/" not in url:
            return listed(url)
        every, before = site.cases, "fileDate=2018-03-03" in url
        site.cases = {k: v for k, v in every.items() if (k == "JL 9") == before}
        try:
            return listed(url)
        finally:
            site.cases = every

    site.answer = by_day  # type: ignore[method-assign]
    rows = rows_of(site.adapter(LIENS))
    lost_ones = [i for i in rows["data_issue"] if i["issue_code"] == "case_page_unavailable"]
    assert len(lost_ones) == 6 and "judgment" not in rows


def test_rows_that_do_not_add_up() -> None:
    with pytest.raises(RuntimeError, match="0 rows read of 4"):
        body(Site({}, total=4).adapter(LIENS))


def test_the_fixture_keeps_no_docket_name() -> None:
    raw = {
        "cases": [
            {
                "parties": [{"name": "A B", "address": "1 X ST", "city": "Y, OH 1"}],
                "docket": [{"day": "1/1/2020", "text": "JUDGMENT FOR SMITH FOR $5.00"}],
            }
        ]
    }
    out = json.loads(c.CaseLook.scrub_fixture(json.dumps(raw).encode()))
    assert out["cases"][0]["docket"][0]["text"] == "JUDGMENT FOR TEST FOR $5.00"
    assert re.match("TESTOWNER", out["cases"][0]["parties"][0]["name"])


def test_recorded_fixtures_hold_only_plain_docket_words() -> None:
    """The words of dockets and the cities of every adapter built on CaseLook."""
    from equity.adapters.benchmark_courts import all_benchmark_courts_adapters
    from equity.adapters.caselook_forms import all_caselook_forms_adapters
    from equity.adapters.courtview_municipal import all_courtview_municipal_adapters
    from equity.adapters.nv_clark_justice import all_nv_clark_justice_adapters

    checked = 0
    for cls in (
        *c.all_caselook_courts_adapters(), *all_caselook_forms_adapters(),
        *all_courtview_municipal_adapters(), *all_benchmark_courts_adapters(),
        *all_nv_clark_justice_adapters(),
    ):  # fmt: skip
        for path in (ADAPTER_FIXTURES / cls.source_id).glob("*.json"):
            for case in json.loads(path.read_bytes())["cases"]:
                assert {p["city"] for p in case["parties"]} <= {"", "TESTVILLE, OH 43999"}
                words = {w for x in case["docket"] for w in re.findall("[A-Za-z][A-Za-z']*",
                                                                       x["text"])}  # fmt: skip
                other = {w for w in words if w != "TEST" and not cls.plain_words.fullmatch(w)}
                assert other == set(), path
                checked += 1
    assert checked > 20


def test_recorded_courts_pass_the_source_contract(empty_db: Any) -> None:
    for cls in c.all_caselook_courts_adapters():
        files = sorted((ADAPTER_FIXTURES / cls.source_id).glob("*.json"))
        check_contract(cls, files, empty_db, gate=False)
    assert provenance_violations(empty_db) == []


def test_the_recorded_certificates() -> None:
    cls = next(a for a in c.all_caselook_courts_adapters() if a.source_id == LIENS)
    (path,) = (ADAPTER_FIXTURES / LIENS).glob("*.json")
    got = Fetched(LIENS, HOST, datetime(2026, 12, 23, tzinfo=UTC), 200, path.read_bytes(), "json")
    rows = [(r.table, r.row) for r in cls(PoliteClient(sleep=lambda s: None)).normalize(got)]
    assert all(r["principal"] for t, r in rows if t == "judgment")
    assert sum(t == "judgment" for t, _ in rows) == 6
    assert sum(t == "judgment_event" for t, _ in rows) == 4


def test_a_site_that_shows_the_first_page_again_is_not_taken_for_whole() -> None:
    class Deaf(Site):
        def answer(self, url: str) -> str:
            return super().answer(re.sub(r"&page=\d+", "", url))

    for total in (300, 500):  # 500: twice the first page is just the count
        site = Deaf({f"JL 2018{i:04d}": ("", "") for i in range(total)})
        with pytest.raises(RuntimeError, match="repeats an earlier one"):
            body(site.adapter(LIENS))
