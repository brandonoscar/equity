"""Augusta-Richmond County GA civil dockets (src/equity/adapters/ga/richmond_civil.py) on a
synthetic site shaped like the clerk's (names are pseudonyms)."""

from __future__ import annotations

import json
from collections.abc import Mapping
from datetime import UTC, date, datetime
from typing import Any
from urllib.parse import parse_qs, parse_qsl, urlsplit

import pytest

from equity.adapters.base import FetchRequest
from equity.adapters.ga import richmond_civil as rc
from equity.adapters.http import PoliteClient

AT = datetime(2026, 12, 24, tzinfo=UTC)
CFG = rc.load_config()
FORM = (
    '<form><input type="hidden" name="__VIEWSTATE" value="VS1" />'
    '<input name="ctl00$UserName" type="text" /><input name="ctl00$Password" type="password" />'
    f'<input name="{rc.FIELD}tbCaseNumber" type="text" />'
    f'<input name="{rc.FIELD}tbFiledFrom" type="text" />'
    f'<input name="{rc.FIELD}tbFiledTo" type="text" /></form>'
)


def _listed(case_id: int, number: str, kind: str, code: str) -> str:
    cells = (number, "STYLE WITHHELD", "JUDGE", "CL", "6/12/2018", "12/3/2018", "NT", code, kind)
    return (
        f"<tr><td><img src=\"add.png\" onclick=\"javascript:GetChildGrid('{case_id}','AUGUSTA',2, "
        "'civil');\" /> </td>" + "".join(f"<td>{c}</td>" for c in cells)
        + '<td class="InvisibleCol"><tr id="tr1"><td colspan="10"><div></div></td></tr></td></tr>'
    )  # fmt: skip


def _results(*rows: str, pager: str = "") -> str:
    grid = f'<table id="CivilPublicGrid"><tr><th>Case #</th></tr>{"".join(rows)}{pager}</table>'
    return FORM + (grid if rows else "")


def _docket(parties: list[tuple[str, str]], entries: list[tuple[str, str]]) -> str:
    ps = "".join(f"<tr> <td>{n}</td><td>{t}</td><td>&nbsp;</td> </tr>" for n, t in parties)
    es = "".join(f"<tr> <td>{d}</td><td>&nbsp;</td><td>{t}</td> </tr>" for d, t in entries)
    return (
        '<span id="lblPartyGrid">Parties</span><table cellspacing="0" id="PartyGrid">'
        f'<tr style="x"> <th>Name</th> </tr>{ps}</table>'
        '<table id="AttorneyGrid"><tr><td>TESTLAWYER , A </td><td>P</td></tr></table>'
        f'<table id="EventGrid"><tr> <th>Date</th> </tr>{es}</table>'
    )


STATE = _results(
    _listed(11, "2018RCSC00011", "CONTRACT", "DEFJUD"),
    _listed(12, "2018RCSC00012", "CONTRACT", "JUDPLE"),
    _listed(13, "2018RCSC00013", "GARNISHMENT", "DISMIS"),
)
SUPERIOR = _results(
    _listed(21, "2018RCD00021", "FAMILY VIOLENCE", "JUDPLE"),
    _listed(22, "2018RCCV00022", "Contract", "SETTLE"),
)
DOCKETS = {
    "11": _docket(
        [("TESTLENDER LLC , ", "PLAINTIFF"), ("TESTOWNER , ANN", "DEFENDANT")],
        [("6/12/2018", "COMPLAINT"), ("8/29/2018", "MOTION FOR DEFAULT JUDGMENT"),
         ("12/6/2018", "EFILED DOCUMENT: DEFAULT JUDGMENT"), ("12/6/2018", "DEFAULT JUDGMENT"),
         ("2/26/2019", "FI. FA. ISSUED"),
         ("10/7/2019", "EFILED DOCUMENT: SATISFACTION OF JUDGMENT"),
         ("12/11/2019", "CANCELLATION OF FI FA")],
    ),
    # closed with a judgment code, but the docket shows a dismissal
    "12": _docket(
        [("TESTLENDER LLC , ", "PLAINTIFF"), ("TESTOWNER , BOB", "DEFENDANT")],
        [("11/14/2018", "FINAL ORDER OF DISMISSAL")],
    ),
    "22": _docket(
        [("TESTLENDER LLC , ", "PLAINTIFF"), ("TESTOWNER , CARL", "DEFENDANT"),
         ("TESTOWNER , DORA", "DEFENDANT"), ("TESTFIRM INC , ", "UNK")],
        [("1/2/2019", "FIFA ISSUED"), ("3/4/2019", "FINAL JUDGMENT"),
         ("3/5/2019", "JUDGMENT ENTERED ON THE VERDICT FOR TESTOWNER")],
    ),
}  # fmt: skip


class Site:
    def __init__(self, state: str = STATE, superior: str = SUPERIOR) -> None:
        self.state, self.superior = state, superior
        self.opened: list[str] = []
        self.searches: list[dict[str, str]] = []

    def get(self, url: str, headers: Mapping[str, str], timeout: float) -> tuple[int, bytes, str]:
        if url.endswith("/robots.txt"):
            return 404, b"", "text/html"
        if "CivilPublic.aspx" in url:
            q = dict(parse_qsl(urlsplit(url).query))
            assert (q["County"], q["search"]) == ("AUGUSTA", "civil")
            self.opened.append(q["ID"])
            return 200, DOCKETS[q["ID"]].encode(), "text/html"
        return 200, FORM.encode(), "text/html"

    def post(self, url: str, headers: Mapping[str, str], body: bytes, timeout: float
             ) -> tuple[int, bytes, str]:  # fmt: skip
        form = {k: v[0] for k, v in parse_qs(body.decode(), keep_blank_values=True).items()}
        self.searches.append(form)
        state = rc.FIELD + "cblCivilCourtTypes$cblCivilCourtTypes_2" in form
        return 200, (self.state if state else self.superior).encode(), "text/html"


def _adapter(site: Site) -> rc.RichmondCivilJudgments:
    client = PoliteClient(min_interval_s=0, retries=0, transport=site.get,
                          post_transport=site.post, sleep=lambda _s: None,
                          now=lambda: AT)  # fmt: skip
    return rc.RichmondCivilJudgments(client=client)


def _day(site: Site) -> tuple[dict[str, Any], list[tuple[str, dict[str, Any]]]]:
    a = _adapter(site)
    fetched = a.fetch(FetchRequest({"day": "2018-06-12"}))
    return json.loads(fetched.content), [(r.table, dict(r.row)) for r in a.normalize(fetched)]


def test_a_day_opens_only_civil_cases_and_keeps_only_judgments() -> None:
    site = Site()
    body, _ = _day(site)
    assert body["listed"] == {"RCSC": 3, "RCCV": 2}
    assert site.opened == ["11", "12", "22"]  # never the garnishment or the family case
    assert body["not_opened"] == {"FAMILY VIOLENCE": 1, "GARNISHMENT": 1}
    assert body["no_judgment"] == 1  # the dismissed case closed with a judgment code
    assert [c["id"] for c in body["cases"]] == ["11", "22"]
    kept = json.dumps(body)
    assert "TESTOWNER , BOB" not in kept and "STYLE" not in kept and "TESTLAWYER" not in kept
    assert "VERDICT" not in kept  # an unread entry is counted, its text is not stored
    state, superior = site.searches
    assert state[rc.FIELD + "tbFiledFrom"] == state[rc.FIELD + "tbFiledTo"] == "06/12/2018"
    assert "ctl00$UserName" not in state and "ctl00$Password" not in state
    assert rc.FIELD + "cblCivilCourtTypes$cblCivilCourtTypes_1" in superior


def test_judgments_obligors_and_events() -> None:
    _, rows = _day(Site())
    names = {r["party_id"]: r["raw_name"] for t, r in rows if t == "party"}
    judgments = [r for t, r in rows if t == "judgment"]
    assert [(j["judgment_uid"], j["entered_on"], j["principal"], j["judgment_type"])
            for j in judgments] == [
        ("ga.richmond:2018RCSC00011:2018-12-06:default", date(2018, 12, 6), None, "default"),
        ("ga.richmond:2018RCCV00022:2019-03-04:other", date(2019, 3, 4), None, "other"),
    ]  # fmt: skip
    # the default judgment runs against the defendant; "FINAL JUDGMENT" does not say for whom
    obligors = [(r["judgment_uid"], names[r["party_id"]]) for t, r in rows
                if t == "judgment_obligor"]  # fmt: skip
    assert obligors == [("ga.richmond:2018RCSC00011:2018-12-06:default", "TESTOWNER , ANN")]
    details = [(r["entry_method"], r["court_level"]) for t, r in rows if t == "judgment_detail"]
    assert details == [("default", "other"), ("unknown", "superior")]
    events = [(r["event"], r["event_date"]) for t, r in rows if t == "judgment_event"]
    assert events == [("execution_issued", date(2019, 2, 26)), ("satisfied", date(2019, 10, 7))]
    issues = {r["issue_code"] for t, r in rows if t == "data_issue"}
    assert issues == {"execution_cancelled", "execution_issued_without_judgment",
                      "judgment_entry_unread"}  # fmt: skip
    roles = {names[r["party_id"]]: r["role"] for t, r in rows if t == "case_party"}
    assert roles["TESTFIRM INC"] == "other" and roles["TESTLENDER LLC"] == "plaintiff"
    courts = {r["court_id"] for t, r in rows if t == "court_case"}
    assert courts == {"ga.richmond.state", "ga.richmond.superior"}


@pytest.mark.parametrize(
    ("entry", "read"),
    [
        ("DEFAULT JUDGMENT", "default"),
        ("EFILED DOCUMENT:DEFAULTJUDGMENT", "default"),
        ("EFILED DOCUMENT:DEFAULT JUDGMENT ORDER", "default"),
        ("DEFAULT JUDGMENT AND ORDER AGAINST DEFENDANTS A AND B", "default"),
        ("EFILED DOCUMENT:FINAL CONSENT JUDGMENT", "consent"),
        ("DEFAULT AND JUDGMENT", "default"),
        ("ORDER GRANTING PLAINTIFF'S DEFAULT JUDGMENT", "default"),
        ("JUDGMENT", "other"),
        ("ORDER GRANTING FOREIGN JUDGMENT", "other"),
        ("SATISFACTIONOFJUDGMENT", "satisfied"),
        ("AMENDED FI. FA.", "execution_issued"),
        ("FIFA CANCELLED", "cancelled_execution"),
        ("FI. FA. CANCELLATION", "cancelled_execution"),
        ("FI. FA. NULLA BONA", None),
        ("NOTICE OF FOREIGN JUDGMENT", None),
        ("DEFAULT JUDGMENT AS TO LIABILITY", None),  # not the whole judgment: unread
        ("MOTION FOR DEFAULT JUDGMENT", None),
        ("REQUEST TO ISSUE FI FA", None),
        ("PLAINTIFF’S MOTION FOR DEFAULT JUDGMENT AND CERTIFICATE", None),  # noqa: RUF001
        ("CLERKS CERTIFICATION OF UNSATISFIED JUDGMENT PER OCGA 40-9-60", None),
        ("PETITION TO REVIVE DORMANT JUDGMENT", None),
    ],
)
def test_entry_rules(entry: str, read: str | None) -> None:
    found = rc.parse_docket(_docket([], [("1/2/2019", entry)]), CFG)
    assert [e["value"] for e in found["entries"]] == ([read] if read else [])
    assert found["unread"] == (1 if "LIABILITY" in entry else 0)


def _paged(*pages: list[str], shown: Mapping[int, int] | None = None) -> list[str]:
    """Results pages as the site draws them: a pager row with the page shown as plain text."""
    out = []
    for n, rows in enumerate(pages, 1):
        now = (shown or {}).get(n, n)
        cells = "".join(
            f"<td><font><b><span>{i}</span></b></font></td>" if i == now
            else f"<td><a href=\"javascript:__doPostBack('g','Page${i}')\">{i}</a></td>"
            for i in range(1, len(pages) + 1)
        )  # fmt: skip
        out.append(_results(*rows, pager=f"<tr>{cells}</tr>"))
    return out


class PagedSite(Site):
    """A search answers its first page; a postback of that page's form answers another."""

    def __init__(self, pages: list[str]) -> None:
        super().__init__(state=pages[0])
        self.pages = pages

    def post(self, url: str, headers: Mapping[str, str], body: bytes, timeout: float
             ) -> tuple[int, bytes, str]:  # fmt: skip
        form = {k: v[0] for k, v in parse_qs(body.decode(), keep_blank_values=True).items()}
        if form.get("__EVENTTARGET") != rc.GRID_TARGET:
            return super().post(url, headers, body, timeout)
        assert rc.FIELD + "btnSearch.x" not in form and form["__VIEWSTATE"] == "VS1"
        self.searches.append(form)
        page = int(form["__EVENTARGUMENT"].removeprefix("Page$"))
        return 200, self.pages[page - 1].encode(), "text/html"


def _garnishments(first: int, n: int) -> list[str]:
    return [
        _listed(i, f"2018RCSC{i:05d}", "GARNISHMENT", "DISMIS") for i in range(first, first + n)
    ]


def test_every_page_of_a_busy_day_is_read() -> None:
    last = [_listed(11, "2018RCSC00011", "CONTRACT", "DEFJUD")]
    site = PagedSite(_paged(_garnishments(100, 3), _garnishments(200, 3), last))
    body, _ = _day(site)
    assert body["listed"] == {"RCSC": 7, "RCCV": 2}
    assert [c["id"] for c in body["cases"]] == ["11", "22"]  # the case on the last page
    assert [f["__EVENTARGUMENT"] for f in site.searches if "__EVENTARGUMENT" in f] == [
        "Page$2", "Page$3"]  # fmt: skip


@pytest.mark.parametrize(
    ("pages", "why"),
    [
        (_paged(_garnishments(1, 3), _garnishments(4, 2), _garnishments(6, 3)), "lists 2 cases"),
        (_paged(_garnishments(1, 3), _garnishments(3, 2)), "listed twice"),
        (_paged(_garnishments(1, 3), _garnishments(4, 2), shown={2: 1}), "page 1 shown"),
        ([_paged(_garnishments(1, 3), [])[0], _results()], "page 2 lists 0 cases"),
    ],
)
def test_pages_that_do_not_add_up_are_refused(pages: list[str], why: str) -> None:
    with pytest.raises(RuntimeError, match=why):
        _day(PagedSite(pages))


def test_an_entry_no_rule_reads_is_counted() -> None:
    for entry in ("FINAL JUDGMENT & DECREE FOR DEFENDANT", "FI. FA. RETURNED",
                  "DECISION FROM THE COURT OF APPEALS - JUDGMENT AFFIRMED"):  # fmt: skip
        found = rc.parse_docket(_docket([], [("1/2/2019", entry)]), CFG)
        assert (found["entries"], found["unread"]) == ([], 1), entry


def test_answers_that_are_incomplete_are_refused() -> None:
    pager = "<tr><td><a href=\"javascript:__doPostBack('g','Page$2')\">2</a></td></tr>"
    row = _listed(11, "2018RCSC00011", "CONTRACT", "DEFJUD")
    for state, why in (
        (_results(row, pager=pager), "does not show which page"),
        (_results(row.replace("<td>NT</td>", "")), "1 cases listed, 0 read"),
        ("We're sorry, an internal error has occurred.", "no search answer"),
    ):
        with pytest.raises(RuntimeError, match=why):
            _day(Site(state=state))


def test_an_empty_day_has_no_rows() -> None:
    body, rows = _day(Site(state=_results(), superior=_results()))
    assert body["listed"] == {"RCSC": 0, "RCCV": 0} and rows == []


def test_partitions_wait_for_the_lag() -> None:
    days = [p["day"] for p in _adapter(Site()).partitions()]
    assert (days[0], days[-1]) == ("2016-12-11", "2025-12-24")
