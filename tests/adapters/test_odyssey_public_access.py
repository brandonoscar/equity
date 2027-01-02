"""Odyssey Public Access court portals (src/equity/adapters/odyssey_public_access.py) on a
synthetic site shaped like the real ones (names are pseudonyms)."""

from __future__ import annotations

import gzip
import http.client
import json
import re
import urllib.parse
from collections.abc import Mapping
from dataclasses import replace
from datetime import UTC, date, datetime
from decimal import Decimal
from email.message import Message
from pathlib import Path
from typing import Any

import pytest

from equity.adapters import odyssey_public_access as opa
from equity.adapters.base import FetchRequest
from equity.adapters.http import PoliteClient

AT = datetime(2026, 12, 22, tzinfo=UTC)
DAY = FetchRequest({"day": "2025-03-04"})
LANDING = (
    '<select id="sbxControlID2"><option value="">Pick</option>'
    '<option value="10,20">All Courts</option></select>'
)
FORM = (
    '<form id="SearchParameters"><input type="hidden" name="__VIEWSTATE" value="VS1" />'
    '<input type="text" name="DateFiledOnAfter" /></form>'
)


def _row(case_id: int, court: str, kind: str, status: str, wide: bool = False) -> str:
    extra = "<td>CIT-1</td>" if wide else ""
    return (
        f'<tr><td><a href="CaseDetail.aspx?CaseID={case_id}">T-{case_id}</a></td>{extra}'
        f"<td>Style withheld</td><td><div>03/04/2025</div><div>{court}</div></td>"
        f"<td><div>{kind}</div><div>{status}</div></td>{'<td></td>' if wide else ''}</tr>"
    )


def _results(rows: list[str], count: int | None = None) -> str:
    n = len(rows) if count is None else count
    return f"<div>Record Count:</div><div>{n}</div><table>{''.join(rows)}</table>"


def _party(n: int, role: str, name: str, address: str = "") -> str:
    ids = f"&#xD;&#xA; PIr0{n} &#xD;&#xA; PIr1{n}"
    return (
        f'<tr><th rowspan="2" id="PIr0{n}">{role}</th><th id="PIr1{n}">{name}</th>'
        f'<td rowspan="2" headers="{ids}"></td>'
        f'<td rowspan="2" headers="{ids} &#xD;&#xA; PIc5&#xD;&#xA; "><b>Test Counsel</b><br />'
        f'555-010-0000(W)</td></tr><tr><td class="x" headers="{ids}">{address}</td></tr>'
        '<tr><td colspan="5">&nbsp;</td></tr>'
    )


def _disp(on: str, name: str, amount: str = "", to: str = "", against: str = "") -> str:
    award = (
        f"<table><tr><td><nobr>Judgment of $<span>{amount}</span></nobr></td></tr><tr><td>Awarded "
        f"To: <nobr>{to}</nobr></td></tr><tr><td>Awarded Against: <nobr>{against}</nobr></td></tr>"
        "</table>"
        if amount
        else "<i>Comment (free text)</i>"
    )
    return f'<tr><th id="RDISPDATE1">{on}<br /></th><td><b>{name}</b> {award}</td></tr>'


def _event(on: str, name: str) -> str:
    return f'<tr><th id="RCDER1">{on}</th><td>&nbsp;</td><td><b>{name}</b></td></tr>'


def _case(parties: str, disps: str = "", events: str = "") -> str:
    shown = f'<tr><th id="CDisp">DISPOSITIONS</th></tr>{disps}' if disps else ""
    return (
        f'<div class="ssCaseDetailCaseNbr">Case No.</div><table>{parties}</table><table>{shown}'
        f'<tr><th id="COtherEventsAndHearings">OTHER EVENTS</th></tr>{events}</table>'
    )


CASES = {
    "11": _case(
        _party(
            1,
            "Defendant",
            "TESTOWNER, ANN B",
            "&nbsp;&nbsp;1 TEST ST<br />&nbsp;&nbsp;TESTVILLE , TX 75000-1234<br />",
        )
        + _party(2, "Defendant", "TESTOWNER, CARL")
        + _party(3, "Plaintiff", "TESTLENDER FUNDING LLC"),
        _disp(
            "05/01/2025",
            "Default Judgment to Plaintiff",
            "4,210.55",
            "TESTLENDER FUNDING LLC",
            "ANN TESTOWNER",
        )
        + _disp("09/02/2025", "Release of Judgment"),
        _event("09/02/2025", "Release of Judgment")
        + _event("06/01/2025", "Abstract of Judgment")
        + _event("04/01/2025", "Motion for Default Judgment"),
    ),
    "12": _case(
        _party(1, "Defendant", "TESTOWNER, DORA") + _party(2, "Plaintiff", "TESTBANK NA"),
        _disp("05/02/2025", "Default Judgment") + _disp("05/02/2025", "Default Judgment"),
    ),
    "13": _case(
        _party(1, "Defendant", "TESTOWNER, EVE") + _party(2, "Plaintiff", "TEST COUNTY"),
        _disp("05/03/2025", "Default Judgment"),
    ),
    "14": _case(
        _party(1, "Defendant", "TESTOWNER, FAY") + _party(2, "Plaintiff", "TESTBANK NA"),
        _disp("05/04/2025", "Final Judgment")
        + _disp("05/05/2025", "Take Nothing Judgment")
        + _disp("05/06/2025", "Dismissed"),
    ),
    "15": _case(
        _party(1, "Defendant", "TESTOWNER, GIL") + _party(2, "Plaintiff", "TESTBANK NA"),
        events=_event("05/07/2025", "JUDGMENT DEFAULT (OCA)")
        + _event("05/07/2025", "Default Judgment Notice Issued"),
    ),
}
ALL = [
    _row(11, "JP1", "Debt Claim", "Disposed"),
    _row(12, "County Court at Law", "Debt Claim", "Disposed"),
    _row(13, "271st Judicial District Court", "Tax Case", "Disposed"),
    _row(14, "Municipal Hall", "Debt Claim", "Disposed", wide=True),
    _row(15, "JP2", "Debt Claim", "Disposed"),
    _row(16, "JP2", "Debt Claim", "Dismissed - WOP"),
    _row(17, "JP2", "Divorce", "Disposed"),
]


class Site:
    """Loses the session once per entry of `lose` ('form', 'search' or 'case'), and opens a
    case only from the search that listed it, as the real site does."""

    def __init__(self, lists: Mapping[str, str], lose: tuple[str, ...] = ()) -> None:
        self.lists, self.lose = dict(lists), list(lose)
        self.reads: list[str] = []
        self.searches: list[dict[str, str]] = []
        self.shown: set[str] = set()

    def _lost(self, step: str) -> bool:
        if step in self.lose:
            self.lose.remove(step)
            self.shown = set()
            return True
        return False

    def get(self, url: str, headers: Mapping[str, str], timeout: float) -> tuple[int, bytes, str]:
        if url.endswith("/robots.txt"):
            return 404, b"", "text/html"
        if "CaseDetail.aspx" in url and not self._lost("case"):
            if url not in self.shown:
                return 200, b"Public Access Error", "text/html"
            self.reads.append(url.rsplit("=", 1)[1])
            return 200, CASES[self.reads[-1]].encode(), "text/html"
        return 200, LANDING.encode(), "text/html"

    def post(
        self, url: str, headers: Mapping[str, str], body: bytes, timeout: float
    ) -> tuple[int, bytes, str]:
        fields = dict(urllib.parse.parse_qsl(body.decode(), keep_blank_values=True))
        step = "search" if "SearchBy" in fields else "form"
        if self._lost(step):
            return 200, LANDING.encode(), "text/html"
        if step == "form":
            return 200, FORM.encode(), "text/html"
        self.searches.append(fields)
        page = self.lists[fields["NodeID"]]
        self.shown = {CFG.base_url + u for u in re.findall(r"CaseDetail[^\"']+", page)}
        return 200, page.encode(), "text/html"


CFG = opa.OdysseyConfig(
    source_id="tx.wise.civil_judgments",
    base_url="https://court.example.gov/PublicAccess/",
    county="Test",
    county_fips="48497",
    uid_prefix="tx.test",
    search_id=200,
    locations=("All Courts",),
    result_cap=200,
    refused_nodes=frozenset(),
    cut_nodes=frozenset(),
    first_day=date(2025, 3, 1),
    index_lag_days=150,
    case_types={"Debt Claim": "money", "Tax Case": "tax"},
    event_judgments=True,
    terms={},
)


def _adapter(site: Site, **changes: Any) -> opa.OdysseyPublicAccess:
    client = PoliteClient(min_interval_s=0, retries=0, transport=site.get,
                          post_transport=site.post, sleep=lambda _s: None,
                          now=lambda: AT)  # fmt: skip
    return opa.adapter_for(replace(CFG, **changes))(client=client)


def _tables(a: opa.OdysseyPublicAccess, fetched: Any) -> dict[str, list[dict[str, Any]]]:
    out: dict[str, list[dict[str, Any]]] = {}
    for r in a.normalize(fetched):
        out.setdefault(r.table, []).append(dict(r.row))
    return out


def test_a_day_opens_only_kept_types_that_did_not_end_without_a_judgment() -> None:
    site = Site({"10,20": _results(ALL)})
    a = _adapter(site)
    fetched = a.fetch(DAY)
    body = json.loads(fetched.content)
    assert site.reads == ["11", "12", "13", "14", "15"]
    assert body["listed"] == {"All Courts": 7}
    assert body["skipped_types"] == {"Divorce": 1}
    assert body["skipped_statuses"] == {"Dismissed - WOP": 1}
    s = site.searches[0]
    assert (s["SearchBy"], s["DateFiledOnAfter"], s["DateFiledOnBefore"], s["__VIEWSTATE"]) == (
        "6", "03/04/2025", "03/04/2025", "VS1")  # fmt: skip
    assert "chkFamily" not in s and "chkCriminal" not in s and "chkProbate" not in s
    # counsel, phone numbers, comments and unmapped events are never kept
    text = fetched.content.decode()
    assert "Counsel" not in text and "555-" not in text and "free text" not in text
    assert [e["label"] for e in body["cases"][0]["events"]] == [
        "Release of Judgment", "Abstract of Judgment"]  # fmt: skip


def test_rows_name_the_debtor_and_type_a_judgment_by_what_the_page_says() -> None:
    a = _adapter(Site({"10,20": _results(ALL)}))
    t = _tables(a, a.fetch(DAY))
    name = {p["party_id"]: p["raw_name"] for p in t["party"]}
    roles = {name[r["party_id"]]: r["role"] for r in t["case_party"] if name[r["party_id"]]}
    assert roles["TESTOWNER, ANN B"] == "debtor"  # "ANN TESTOWNER": the middle initial left out
    assert roles["TESTOWNER, CARL"] == "defendant"
    assert roles["TESTLENDER FUNDING LLC"] == "creditor"
    assert roles["TESTOWNER, DORA"] == "defendant"  # no award printed: no debtor named

    judgments = {
        j["case_uid"]: (j["judgment_type"], j["principal"], j["entered_on"]) for j in t["judgment"]
    }
    assert judgments == {
        "tx.test:T-11": ("default", Decimal("4210.55"), date(2025, 5, 1)),
        "tx.test:T-12": ("default", None, date(2025, 5, 2)),  # printed twice, one judgment
        "tx.test:T-13": ("other", None, date(2025, 5, 3)),  # a tax suit that awards no sum
        "tx.test:T-14": ("other", None, date(2025, 5, 4)),  # does not say it awards money
        "tx.test:T-15": ("default", None, date(2025, 5, 7)),  # the state's reporting code
    }
    assert len(t["judgment"]) == 5
    levels = {d["judgment_uid"].split(":")[1]: d["court_level"] for d in t["judgment_detail"]}
    assert levels == {"T-11": "justice", "T-12": "county", "T-13": "district", "T-14": "other",
                      "T-15": "justice"}  # fmt: skip
    owes = {(o["judgment_uid"].split(":")[1], name[o["party_id"]]) for o in t["judgment_obligor"]}
    assert owes == {("T-11", "TESTOWNER, ANN B"), ("T-12", "TESTOWNER, DORA"),
                    ("T-15", "TESTOWNER, GIL")}  # fmt: skip
    events = [(e["event"], e["event_date"]) for e in t["judgment_event"]]
    assert sorted(events) == [("abstracted", date(2025, 6, 1)), ("satisfied", date(2025, 9, 2))]
    [address] = t["address"]
    assert (address["line1"], address["city"], address["zip5"]) == (
        "1 TEST ST", "TESTVILLE", "75000")  # fmt: skip


def test_two_cases_of_a_day_with_one_number_stay_two_cases() -> None:
    a = _adapter(Site({"10,20": _results(ALL)}))
    fetched = a.fetch(DAY)
    body = json.loads(fetched.content)
    for case in body["cases"][:2]:
        case["number"] = "2849"
    t = _tables(a, replace(fetched, content=json.dumps(body).encode()))
    uids = {c["case_uid"] for c in t["court_case"]}
    assert {"tx.test:2849-11", "tx.test:2849-12", "tx.test:T-13"} <= uids
    assert len({r["source_record_id"] for r in t["source_record"]}) == len(uids)
    assert [c["case_number_norm"] for c in t["court_case"]][:2] == ["2849", "2849"]


def test_event_codes_count_only_where_the_portal_is_configured_for_them() -> None:
    a = _adapter(Site({"10,20": _results(ALL[4:5])}), event_judgments=False)
    assert "judgment" not in _tables(a, a.fetch(DAY))


def test_a_debt_or_contract_type_missing_from_the_config_is_read_as_money() -> None:
    renamed = "Consumer/Commercial Debt - Under $325,000"
    site = Site({"10,20": _results([_row(11, "JP1", renamed, "Disposed")])})
    a = _adapter(site)
    fetched = a.fetch(DAY)
    assert json.loads(fetched.content)["kept"] == 1
    assert _tables(a, fetched)["judgment"]
    assert [a._kind(t) for t in ("Other Contract", "Tax Case", "Divorce")] == ["money", "tax", None]


def test_a_list_at_the_cap_is_searched_court_by_court() -> None:
    lists = {"10,20": _results(ALL[:2]), "10": _results(ALL[:1]), "20": _results(ALL[1:2])}
    site = Site(lists)
    body = json.loads(_adapter(site, result_cap=2).fetch(DAY).content)
    # Each court's search is sent again before its cases are opened: the site opens a case only
    # from the search that listed it.
    assert [s["NodeID"] for s in site.searches] == ["10,20", "10", "20", "10", "20"]
    assert body["kept"] == 2 and len(site.reads) == 2


def test_a_court_code_refused_alone_is_not_asked_and_a_missing_case_still_stops() -> None:
    site = Site({"10,20": _results(ALL[:2]), "10": _results(ALL[:1])})
    with pytest.raises(RuntimeError, match="fewer cases"):
        _adapter(site, result_cap=2, refused_nodes=frozenset({"20"})).fetch(DAY)
    assert [s["NodeID"] for s in site.searches] == ["10,20", "10"]
    travis = next(p for p in opa.config_paths() if "travis" in p.name)
    refused = opa.load_config(travis).refused_nodes
    assert len(refused) == 16 and "310" not in refused


def test_a_court_at_the_cap_or_courts_that_miss_a_case_are_refused() -> None:
    full = {"10,20": _results(ALL[:2]), "10": _results(ALL[:2]), "20": _results([])}
    with pytest.raises(RuntimeError, match="the site's cap"):
        _adapter(Site(full), result_cap=2).fetch(DAY)
    short = {"10,20": _results(ALL[:2]), "10": _results(ALL[:1]), "20": _results([])}
    with pytest.raises(RuntimeError, match="fewer cases"):
        _adapter(Site(short), result_cap=2).fetch(DAY)


def _two_locations(lists: Mapping[str, str], **changes: Any) -> opa.OdysseyPublicAccess:
    more = {"30,40": _results([_row(31, "JP3", "Divorce", "Open"), ALL[5]]),
            "30": _results(ALL[5:6]), "40": _results([])}  # fmt: skip
    a = _adapter(Site({**lists, **more}), **changes, locations=("All Courts", "More Courts"))
    a._open = lambda: a._nodes.update(  # type: ignore[method-assign]
        {"All Courts": "10,20", "More Courts": "30,40"}
    )
    return a


def test_a_day_at_the_cap_names_the_courts_it_could_not_ask() -> None:
    site = Site({"10,20": _results(ALL[:2]), "10": _results(ALL[:1] + ALL[1:2])})
    a = _adapter(site, result_cap=2, refused_nodes=frozenset({"20"}), cut_nodes=frozenset())
    with pytest.raises(RuntimeError, match="the site's cap"):
        a.fetch(DAY)
    lists = {"10,20,30": _results(ALL[:2]), "10": _results(ALL[:1]), "20": _results(ALL[1:2])}
    a = _adapter(Site(lists), result_cap=2, refused_nodes=frozenset({"30"}))
    a._open = lambda: a._nodes.update({"All Courts": "10,20,30"})  # type: ignore[method-assign]
    fetched = a.fetch(DAY)
    assert json.loads(fetched.content)["unasked_courts"] == ["30"]
    assert [i["issue_code"] for i in _tables(a, fetched)["data_issue"]] == ["search_capped"]


def test_a_court_without_debt_cases_may_be_cut_and_the_day_says_so() -> None:
    """Denton 2023-09-05: the Probate Court's old files fill the location's list and its own."""
    old = [_row(n, "Probate Court", "Kofile Conversion", "Disposed") for n in (21, 22, 23)]
    lists = {"10,20": _results(old[:2]), "10": _results(ALL[:1]), "20": _results(old[1:])}
    day: dict[str, Any] = {"result_cap": 2, "cut_nodes": frozenset({"20"})}
    a = _adapter(Site(lists), **day)
    fetched = a.fetch(DAY)
    body = json.loads(fetched.content)
    assert (body["kept"], body["cut_courts"]) == (1, {"20": 2})
    (issue,) = _tables(a, fetched)["data_issue"]
    assert issue["issue_code"] == "search_capped"
    # Another court at the cap, or a debt case in the cut list, still stops the day.
    with pytest.raises(RuntimeError, match="the site's cap"):
        _adapter(Site(lists), result_cap=2).fetch(DAY)
    mixed = {**lists, "20": _results([old[0], ALL[1]])}
    with pytest.raises(RuntimeError, match="lists 1 to load"):
        _adapter(Site(mixed), **day).fetch(DAY)
    # So does a debt case of the location that no court lists.
    with pytest.raises(RuntimeError, match="fewer cases"):
        _adapter(Site({**lists, "10,20": _results([old[0], ALL[1]])}), **day).fetch(DAY)
    # A cut court of one location does not excuse the next location's missing case.
    with pytest.raises(RuntimeError, match="fewer cases"):
        _two_locations(lists, **day).fetch(DAY)
    # The next day, whose list is not cut, says nothing of it.
    site = Site(lists)
    a = _adapter(site, **day)
    a.fetch(DAY)
    site.lists["10,20"] = _results(ALL[:1])
    assert "cut_courts" not in json.loads(a.fetch(DAY).content)


def test_a_count_that_disagrees_with_the_list_is_refused() -> None:
    with pytest.raises(RuntimeError, match="record count 9"):
        _adapter(Site({"10,20": _results(ALL[:1], count=9)})).fetch(DAY)


def test_a_lost_session_is_opened_again_and_given_up_on_in_the_end() -> None:
    lists = {"10,20": _results(ALL[:1])}
    site = Site(lists, lose=("form", "search", "case"))
    assert json.loads(_adapter(site).fetch(DAY).content)["kept"] == 1
    assert [s["NodeID"] for s in site.searches] == ["10,20"] * 2  # sent again before the case
    with pytest.raises(RuntimeError, match="no result list"):
        _adapter(Site(lists, lose=("form",) * opa.SESSION_TRIES)).fetch(DAY)
    with pytest.raises(RuntimeError, match="no case page"):
        _adapter(Site(lists, lose=("case",) * opa.SESSION_TRIES)).fetch(DAY)


def test_a_captcha_or_an_error_status_stops_the_read(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(globals(), "FORM", FORM + '<img src="LanapCaptcha.aspx?get=image">')
    with pytest.raises(RuntimeError, match="LanapCaptcha"):
        _adapter(Site({"10,20": _results([])})).fetch(DAY)
    site = Site({"10,20": _results([])})
    site.post = lambda *_a: (403, b"no", "text/html")  # type: ignore[method-assign]
    with pytest.raises(RuntimeError, match="HTTP 403"):
        _adapter(site).fetch(DAY)


def test_a_location_missing_from_the_landing_page_is_refused_and_unhealthy() -> None:
    a = _adapter(Site({}), locations=("Moved Court",))
    with pytest.raises(RuntimeError, match="Moved Court"):
        a.fetch(DAY)
    assert not a.health().ok and _adapter(Site({})).health().ok


def test_days_are_planned_newest_first_and_only_after_the_lag() -> None:
    days = [p["day"] for p in _adapter(Site({})).partitions()]
    assert days[0] == "2026-07-25" and days[-1] == "2025-03-01"


@pytest.mark.parametrize(
    ("label", "kind"),
    [
        ("Default Judgment to Plaintiff", "default"),
        ("Agreed Final Judgment", "consent"),
        ("Summary Judgment", "money"),
        ("Final Judgment after Non-Jury Trial", "money"),
        ("Final Non Jury", "money"),
        ("Judgment for Plaintiff", "money"),
        ("Judgment for Defendant", None),
        ("Take Nothing Judgment", None),
        ("Order Vacating Judgment", None),
        ("Release of Judgment", None),
        ("Judgment Nisi", None),
        ("Dismissed for Want of Prosecution", None),
    ],
)
def test_disposition_names(label: str, kind: str | None) -> None:
    rule = opa.load_rules().judgment(label)
    assert (rule.judgment_type if rule else None) == kind


@pytest.mark.parametrize(
    ("label", "event"),
    [
        ("Release of Judgment", "satisfied"),
        ("Notice of Satisfaction and Release of Judgment", "satisfied"),
        ("Received Notice of Judgment Satisfaction", "satisfied"),
        ("Partial Release of Judgment", "partial_satisfaction"),
        ("Order Setting Aside Default Judgment", "vacated"),
        ("Motion to Vacate Judgment", None),
        ("Release of Judgment or Lien", None),
        ("Writ of Execution Issued", "execution_issued"),
        ("Assignment of Judgment", "assigned"),
    ],
)
def test_event_names(label: str, event: str | None) -> None:
    assert opa.load_rules().event(label) == event


def test_configs_and_rules_refuse_unknown_values(tmp_path: Path) -> None:
    paths = opa.config_paths()
    assert {p.name for p in paths} >= {"tx.denton.jp_civil_judgments.yaml"}
    path = next(p for p in paths if p.name == "tx.denton.jp_civil_judgments.yaml")
    text = path.read_text(encoding="utf-8")
    other = tmp_path / "tx.other.yaml"
    other.write_text(text, encoding="utf-8")
    with pytest.raises(ValueError, match="must match the file name"):
        opa.load_config(other)
    bad = tmp_path / path.name
    bad.write_text(text.replace("Small Claims: money", "Small Claims: gold"), encoding="utf-8")
    with pytest.raises(ValueError, match="gold"):
        opa.load_config(bad)
    rules = opa.RULES.read_text(encoding="utf-8")
    for i, (a, b, message) in enumerate((
        ("type: consent", "type: maybe", "unknown type"),
        ("entry: agreed", "entry: maybe", "unknown entry"),
        ("event: satisfied", "event: maybe", "judgment_event"),
        ("level: county", "level: maybe", "court level"),
    )):  # fmt: skip
        path = tmp_path / f"rules{i}.yaml"
        path.write_text(rules.replace(a, b), encoding="utf-8")
        with pytest.raises(ValueError, match=message):
            opa.load_rules(path)


def test_scrub_replaces_names_addresses_and_case_numbers() -> None:
    a = _adapter(Site({"10,20": _results(ALL[:1])}))
    raw = a.fetch(DAY).content.replace(b"TESTOWNER, ANN B", b"REALNAME, ANN B")
    raw = raw.replace(b"ANN TESTOWNER", b"ANN REALNAME").replace(b"1 TEST ST", b"1 REAL RD")
    out = a.scrub_fixture(raw)
    assert b"REAL" not in out and b"T-11" not in out
    [case] = json.loads(out)["cases"]
    assert case["dispositions"][0]["awarded_against"] == [case["parties"][0]["name"]]


class _Reply:
    def __init__(self, status: int, body: bytes = b"", close: bool = False, **h: str) -> None:
        self.status, self.body, self.will_close = status, body, close
        self.headers = Message()
        for k, v in h.items():
            self.headers[k.replace("_", "-")] = v

    def read(self) -> bytes:
        return self.body

    def info(self) -> Message:
        return self.headers


class _Connection:
    """Answers from a script; an exception in it is raised instead."""

    def __init__(self, script: list[_Reply | Exception]) -> None:
        self.script, self.sent, self.closed = script, list[tuple[Any, ...]](), False

    def request(self, method: str, path: str, body: bytes | None, headers: dict[str, str]) -> None:
        self.sent.append((method, path, body, headers))

    def getresponse(self) -> _Reply:
        step = self.script.pop(0)
        if isinstance(step, Exception):
            raise step
        return step

    def close(self) -> None:
        self.closed = True


def _transport(
    monkeypatch: pytest.MonkeyPatch, *scripts: list[_Reply | Exception]
) -> tuple[opa.SessionTransport, list[_Connection]]:
    made: list[_Connection] = []
    left = list(scripts)

    def connect(_self: opa.SessionTransport, _host: str, _timeout: float) -> _Connection:
        made.append(_Connection(left.pop(0)))
        return made[-1]

    monkeypatch.setattr(opa.SessionTransport, "connect", connect)
    return opa.SessionTransport(), made


URL = "https://court.example.gov/PublicAccess/default.aspx"


def test_the_transport_keeps_one_connection_and_the_session_cookie(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    t, made = _transport(monkeypatch, [
        _Reply(302, Location="Login.aspx", Set_Cookie="sid=1; path=/"),
        _Reply(200, gzip.compress(b"landing"), Content_Encoding="gzip", Content_Type="text/html"),
        _Reply(200, b"form"),
    ])  # fmt: skip
    assert t.get(URL, {"User-Agent": "x"}, 5) == (200, b"landing", "text/html")
    assert t.post(URL, {"User-Agent": "x"}, b"a=1", 5)[1] == b"form"
    [conn] = made
    assert [(m, p) for m, p, _, _ in conn.sent] == [
        ("GET", "/PublicAccess/default.aspx"), ("GET", "/PublicAccess/Login.aspx"),
        ("POST", "/PublicAccess/default.aspx")]  # fmt: skip
    assert conn.sent[1][3]["Cookie"] == "sid=1" and conn.sent[2][2] == b"a=1"


def test_a_closed_connection_is_opened_again_once(monkeypatch: pytest.MonkeyPatch) -> None:
    gone = http.client.RemoteDisconnected("closed")
    t, made = _transport(monkeypatch, [_Reply(200, b"1"), gone], [_Reply(200, b"2", close=True)],
                         [gone])  # fmt: skip
    assert [t.get(URL, {}, 5)[1], t.get(URL, {}, 5)[1]] == [b"1", b"2"]
    assert [c.closed for c in made] == [True, True] and t.connections == {}
    with pytest.raises(http.client.RemoteDisconnected):  # a new connection that fails is an error
        t.get(URL, {}, 5)


def test_a_307_is_followed_with_the_same_request(monkeypatch: pytest.MonkeyPatch) -> None:
    # Angelina County TX moves its robots.txt this way; unfollowed, it read as "disallow all".
    t, made = _transport(monkeypatch, [
        _Reply(307, Location="https://court.example.gov/PublicAccess/robots.txt"), _Reply(404),
        _Reply(308, Location="Search.aspx"), _Reply(200, b"found"),
    ])  # fmt: skip
    assert t.get("https://court.example.gov/robots.txt", {}, 5)[0] == 404
    assert t.post(URL, {}, b"a=1", 5)[1] == b"found"
    assert made[0].sent[-1][:3] == ("POST", "/PublicAccess/Search.aspx", b"a=1")


def test_redirects_end_and_never_leave_https(monkeypatch: pytest.MonkeyPatch) -> None:
    loop: list[_Reply | Exception] = [_Reply(302, Location=URL) for _ in range(9)]
    t, _ = _transport(monkeypatch, loop)
    assert t.get(URL, {}, 5)[0] == 302
    t, _ = _transport(monkeypatch, [_Reply(302, Location="http://court.example.gov/")])
    with pytest.raises(RuntimeError, match="not an https URL"):
        t.get(URL, {}, 5)


def test_connections_go_through_the_proxy_when_one_is_set(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("urllib.request.proxy_bypass", lambda _h: False)
    monkeypatch.setattr("urllib.request.getproxies", lambda: {"https": "http://127.0.0.1:8080"})
    conn = opa.SessionTransport().connect("court.example.gov", 5)
    assert (conn.host, conn.port) == ("127.0.0.1", 8080)
    monkeypatch.setattr("urllib.request.getproxies", dict)
    assert opa.SessionTransport().connect("court.example.gov", 5).host == "court.example.gov"
