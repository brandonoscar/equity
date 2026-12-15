"""Union County (NJ) Clerk land-records date search: form, results parsing, doc-type mapping,
the search quota and normalize. Offline."""

from __future__ import annotations

import dataclasses
import json
import urllib.parse
from collections.abc import Mapping
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
import yaml

from equity.adapters.base import Fetched, FetchRequest
from equity.adapters.http import PoliteClient
from equity.adapters.nj import union_recorder_index as m
from equity.adapters.nj.union_recorder_index import (
    FORM_URL,
    SEARCH_URL,
    QuotaExceeded,
    SearchQuota,
    UnionRecorderIndex,
    book_page,
    instrument_key,
    load_config,
    next_page,
    parse_config,
    parse_results,
    search_fields,
    us_date,
)
from equity.adapters.registry import by_source_id
from equity.adapters.rows import canonical_json
from equity.config import CONFIG_DIR, source_params
from equity.schema.enums import DOC_TYPES

AT = datetime(2026, 12, 11, 15, tzinfo=UTC)
FIX = Path(__file__).parents[1] / "fixtures" / "adapters" / "nj.union.recorder_index"
# What each recorded day loads as. 2026-12-01 (first 3 rows of each type): 3 discharges, 3 lis
# pendens discharges and 1 construction lien discharge are the 7 releases; the 3 notices of
# settlement are OTHER; the one foreclosure is LIS_PENDENS. 2025-06-02 (first 2 rows of each
# type): 2 mortgage cancellations, 2 discharges and 2 lis pendens discharges are the 6 releases;
# the 2 foreclosures are LIS_PENDENS; the one release is a PARTIAL_RELEASE.
FIXTURE_DOC_TYPES = {
    "day-2026-12-01_limit-3.json": {"DEED": 3, "MORTGAGE": 3, "ASSIGNMENT": 3, "RELEASE": 7,
                                    "FIXTURE_FILING": 3, "OTHER": 3, "LIS_PENDENS": 1,
                                    "MECHANICS_LIEN": 1},
    "day-2025-06-02_limit-2.json": {"DEED": 2, "MORTGAGE": 2, "ASSIGNMENT": 2, "RELEASE": 6,
                                    "PARTIAL_RELEASE": 1, "FIXTURE_FILING": 2, "OTHER": 2,
                                    "LIS_PENDENS": 2},
}  # fmt: skip
FIXTURE_ROLES = {"grantor", "grantee", "borrower", "lender", "assignor", "assignee", "debtor",
                 "creditor", "other"}  # fmt: skip


def _row(
    dt: str,
    doc: str,
    ptype: str,
    name: str,
    rtype: str,
    rname: str,
    bp: str,
    inst: str,
    day: str = "12/01/2026",
    i: int = 0,
) -> str:
    """One result row as the site writes it (read 2026-12-11)."""
    return f"""
      <TABLE width="755" cellpadding="0" cellspacing="0" border="0">
        <TBODY>
          <TR>
            <TD width="86" rowspan="2" valign="top" align="left">
              {doc}
            </TD>
            <TD width="84" rowspan="2" valign="top" align="left">
              <FONT color="#000000">{ptype}</FONT></TD>
            <TD width="420" colspan="2" valign="top">
               <B><FONT color="#0000ff">
               <A href="NameDetails?dt={dt}&sd={day}&ip=&im={inst}&is=">
                 {name}
               </A>
               </FONT></B>
            </TD>
            <TD width="94">
              <B>{day}</B>
            </TD>
            <TD width="71" rowspan="2" style="text-align: center; vertical-align: middle;">
              <A href="RequestList?i={i}" style="text-decoration:none;">
                <IMG src="grfx/certified.png" title="Request Certified Copy"></A>
              <A href="Viewer?id=CAAB0000&dt={doc}&in={inst}&bp={bp}" onclick="waitOn()">
                <IMG src="grfx/pdf.png" title="View PDF document"></A>
            </TD>
          </TR>
          <TR>
            <TD width="85" valign="top"><FONT color="#000000">{rtype}</FONT></TD>
            <TD width="335" valign="top"><FONT color="#000000">{rname}</FONT></TD>
            <TD width="94" valign="top"><FONT color="#660000"><B>{bp}</B></FONT></TD>
          </TR>
        </TBODY>
      </TABLE>
      <HR width="755" align="left" size="1">"""


NAV = """<TABLE width='755' cellpadding='0' cellspacing='0' border='0'><TR>
    <TD align='center' width='59'></TD><TD align='center' width='52'>{link}</TD>
    <TD align='right' width='644'><A href='/UCPA/DocIndex?s=Date'>Back to Date Search Form</A>
    </TD></TR></TABLE>"""
NEXT = (
    "<A href='DateResults?page=2&amp;rpp=500&amp;search=abc-123'>"
    "<IMG src='/UCPA/grfx/nextwd.gif'></A><BR>"
    "<A href='DateResults?page=2&amp;rpp=500&amp;search=abc-123'>Next</A>"
)
HEADER = """<TABLE width="755" cellpadding="0" cellspacing="0"
    style="border: 1px solid black; background-color:#f3f3f3;"><TBODY>
    <TR><TD width="86" rowspan="2">Document</TD><TD width="84" rowspan="2">Party</TD>
    <TD width="420"><B>Search Name</B></TD><TD width="165"><B>Recorded Date</B></TD></TR>
    <TR><TD width="420">First Reverse Party Type and Name</TD>
    <TD width="165"><B>Book/Page or File #</B></TD></TR></TBODY></TABLE>"""
FOOTER = "<FONT>This Index is copyrighted 1997-2026. All rights reserved.</FONT></HTML>"


def _page(*rows: str, more: bool = False) -> str:
    nav = NAV.format(link=NEXT if more else "")
    return (
        "<HTML><TABLE class='resultsHeader'><TR><TD>Public Land Records</TD>"
        "<TD>Search by Date Results</TD></TR></TABLE>" + nav + HEADER + "".join(rows) + nav + FOOTER
    )


EMPTY = (
    "<HTML><TD>Search by Date Results</TD><BR>Sorry, no results were found. Try the following "
    "hints: ...<A href='/UCPA/DocIndex?s=Date'>Back to Date Search Form</A>" + FOOTER
)
TIMEOUT = "<HTML><P>Your session has timed out at the <A href='DocIndex'>Land Records</A></HTML>"
FORM = '<FORM method="POST" action="/UCPA/DateResults" name="searchForm"><SELECT name="dt">'

MORTGAGES = _page(
    _row(
        "2", "Mortgage", "Mortgagor", "DOE, JANE", "Mortgagee", "TEST BANK NA", "15887/1", "99580"
    ),
    _row(
        "2",
        "Mortgage",
        "Mortgagor",
        "ROE, RICHARD JR",
        "Mortgagee",
        "MORTGAGE ELECTRONIC REGISTRATION SYSTEMS INC",
        "15887/26",
        "99762",
        i=1,
    ),
)
DEEDS_1 = _page(
    _row("1", "Deed", "Grantor", "DOE, JANE", "Grantee", "DOE, JOHN", "6640/46", "59696"),
    more=True,
)
DEEDS_2 = _page(
    _row(
        "1", "Deed", "Grantor", "TEST HOLDINGS LLC", "Grantee", "ROE, RICHARD", "6640/57", "59697"
    ),
)


def test_config_maps_to_known_vocabularies() -> None:
    cfg = load_config()
    assert cfg.first_day == date(2016, 12, 11)  # owner decision 2026-12-11: 10 years
    assert cfg.terms["owner_decision"].startswith("2026-12-11: owner allowed search-form")
    assert "2026-12-15: a bare copyright footer is not a bar" in cfg.terms["owner_decision"]
    assert "TODO(Brandon)" not in cfg.terms["summary"]
    assert len(cfg.types) == 20 and all(code.isdigit() for code in cfg.types)
    for code, spec in cfg.types.items():
        assert set(spec.docs.values()) <= set(DOC_TYPES), code
        assert set(spec.parties.values()) <= m.ROLES, code
    assert cfg.codes()[:3] == ["1", "2", "3"] and cfg.codes()[-1] == "59"
    assert by_source_id("nj.union.recorder_index") is UnionRecorderIndex


def test_doc_type_mapping() -> None:
    t = load_config().types
    docs = {(code, label): doc_type for code, s in t.items() for label, doc_type in s.docs.items()}
    assert docs == {
        ("1", "Deed"): "DEED",
        ("2", "Mortgage"): "MORTGAGE",
        ("3", "Mortgage Cancellation"): "RELEASE",
        ("4", "Assignment"): "ASSIGNMENT",
        ("5", "Release"): "PARTIAL_RELEASE",
        ("6", "Discharge"): "RELEASE",
        ("7", "Lis Pendens"): "LIS_PENDENS",
        ("7", "Lis Pendens Discharge"): "RELEASE",
        ("10", "Federal Tax Lien"): "TAX_LIEN_FEDERAL",
        ("11", "UCC Initial"): "FIXTURE_FILING",
        ("15", "Notice of Settlement"): "OTHER",
        ("17", "Foreclosure"): "LIS_PENDENS",
        ("30", "Federal Tax Lien Release"): "RELEASE",
        ("31", "NUB"): "OTHER",
        ("32", "Construction Lien"): "MECHANICS_LIEN",
        ("33", "Construction Lien Amend"): "MODIFICATION",
        ("34", "Construction Lien BondRel"): "RELEASE",
        ("35", "Construction Lien Dischar"): "RELEASE",
        ("50", "NUB Discharge"): "RELEASE",
    }
    # Party roles follow the party-type label, whichever side it is on.
    assert t["2"].parties == {"Mortgagor": "borrower", "Mortgagee": "lender"}
    assert t["3"].parties == t["2"].parties  # a cancellation lists Mortgagor first too
    assert t["6"].parties == {"Dischargor": "lender", "Dischargee": "borrower"}
    assert t["7"].parties == {"Complainant": "other", "Defendant": "other"}
    assert t["17"].parties == {"Defendant": "debtor", "Complainant": "creditor"}
    assert t["10"].parties == t["30"].parties == {"Taxpayer": "debtor"}
    assert t["32"].parties == {"Owner": "debtor", "Claimant": "creditor"}
    # No rows seen yet: labels unknown, so their rows load as OTHER with a data_issue.
    assert t["36"].docs == {} and t["59"].docs == {}
    # Inheritance tax waivers and trade names are not searched.
    assert not {"39", "57", "58"} & set(t)


def _raw() -> tuple[dict[str, Any], dict[str, Any]]:
    recorder = yaml.safe_load((CONFIG_DIR / m.CONFIG).read_text(encoding="utf-8"))
    return recorder, dict(source_params(m.SOURCE_ID))


def test_config_may_not_exceed_the_terms() -> None:
    recorder, params = _raw()
    cfg = parse_config(recorder, params)
    assert cfg.max_searches_per_day <= 500 and cfg.max_searches_per_hour <= 150
    assert cfg.min_interval_s >= 24  # 3600 s / 150 searches
    for key, bad, why in (
        ("max_searches_per_day", 501, "terms of use"),
        ("max_searches_per_day", 0, "terms of use"),
        ("max_searches_per_hour", 151, "terms of use"),
        ("min_interval_s", 20.0, "at least 24 s"),
        ("results_per_page", 0, "must be positive"),
    ):
        with pytest.raises(ValueError, match=why):
            parse_config(recorder, {**params, key: bad})
    assert (
        parse_config(recorder, {**params, "max_searches_per_day": 500}).max_searches_per_day == 500
    )
    with pytest.raises(ValueError, match="before the index starts"):
        parse_config({**recorder, "first_day": "1977-05-31"}, params)
    mortgage = recorder["types"]["2"]
    with pytest.raises(ValueError, match="unknown doc_type"):
        parse_config({**recorder, "types": {"2": {**mortgage, "docs": {"Mortgage": "LOAN"}}}},
                     params)  # fmt: skip
    with pytest.raises(ValueError, match="unknown party role"):
        parse_config({**recorder, "types": {"2": {**mortgage, "parties": {"Mortgagor": "x"}}}},
                     params)  # fmt: skip
    with pytest.raises(ValueError, match="numeric"):
        parse_config({**recorder, "types": {"MTG": recorder["types"]["2"]}}, params)
    assert parse_config({**recorder, "first_day": None}, params).first_day is None


def test_search_form_fields() -> None:
    assert search_fields("2", date(2026, 12, 1), 500) == {
        "dt": "2",
        "from": "12/01/2026",
        "to": "12/01/2026",
        "rpp": "500",
        "pOpt": "1",
    }
    assert search_fields("17", date(1977, 6, 1), 6)["from"] == "06/01/1977"


def test_parse_results() -> None:
    rows, bad = parse_results(MORTGAGES)
    assert bad == 0 and len(rows) == 2
    assert rows[0] == {
        "doc": "Mortgage",
        "party_type": "Mortgagor",
        "name": "DOE, JANE",
        "recorded": "12/01/2026",
        "reverse_type": "Mortgagee",
        "reverse_name": "TEST BANK NA",
        "book_page": "15887/1",
        "instrument": "99580",
        "dt": "2",
    }
    assert rows[1]["reverse_name"] == "MORTGAGE ELECTRONIC REGISTRATION SYSTEMS INC"
    assert next_page(MORTGAGES) is None
    assert next_page(DEEDS_1) == "DateResults?page=2&rpp=500&search=abc-123"
    assert parse_results(EMPTY) == ([], 0)
    broken = _page("<TABLE><TR><TD><A href='NameDetails?dt=2&im=1'>X</A></TD></TR></TABLE>")
    assert parse_results(broken) == ([], 1)
    assert us_date("12/01/2026") == date(2026, 12, 1)
    assert us_date("13/01/2026") is None and us_date("") is None
    assert book_page("15887/1") == ("15887", "1") and book_page("UCC 2026-12") is None
    row = rows[0]
    assert instrument_key("2", row) == "2-15887-1"
    assert instrument_key("11", {**row, "book_page": ""}) == "11-99580"
    assert (
        instrument_key("11", {**row, "book_page": "2026 / 0012A", "instrument": ""})
        == "11-2026_0012A"
    )
    assert instrument_key("11", {**row, "book_page": "", "instrument": ""}) is None


# --- the quota -------------------------------------------------------------------------------


class Clock:
    def __init__(self, at: datetime = AT) -> None:
        self.at = at

    def __call__(self) -> datetime:
        return self.at


def test_quota_caps_a_day_and_an_hour() -> None:
    clock = Clock()
    q = SearchQuota(per_hour=3, per_day=5, now=clock)
    for _ in range(3):
        q.take("s")
    with pytest.raises(QuotaExceeded, match="in an hour"):
        q.take("s")
    clock.at += timedelta(minutes=61)
    q.take("s")
    q.take("s")
    assert q.used() == (2, 5) and q.remaining() == 0
    with pytest.raises(QuotaExceeded, match="in 24 hours"):
        q.take("s")
    with pytest.raises(QuotaExceeded, match="2 searches needed, 0 left"):
        q.require(2)
    clock.at += timedelta(hours=23)  # the first three leave the 24-hour window
    assert q.remaining() == 3
    q.require(3)


def test_quota_ledger_spans_runs(tmp_path: Path) -> None:
    ledger = tmp_path / "work" / "searches.log"
    clock = Clock()
    first = SearchQuota(per_hour=100, per_day=4, ledger=ledger, now=clock)
    for _ in range(3):
        first.take("https://x/UCPA/DateResults dt=2")
    assert len(ledger.read_text().splitlines()) == 3
    second = SearchQuota(per_hour=100, per_day=4, ledger=ledger, now=clock)  # a later run
    assert second.remaining() == 1
    second.take("s")
    with pytest.raises(QuotaExceeded):
        second.take("s")
    ledger.unlink()  # a deleted ledger does not reset a run's own count
    first.take("s")
    with pytest.raises(QuotaExceeded):
        first.take("s")
    clock.at += timedelta(days=1, minutes=1)
    third = SearchQuota(per_hour=100, per_day=4, ledger=ledger, now=clock)
    assert third.remaining() == 4


def test_configured_daily_cap_is_enforced() -> None:
    cfg = load_config()
    clock = Clock()
    q = SearchQuota(per_hour=10_000, per_day=cfg.max_searches_per_day, now=clock)
    for i in range(cfg.max_searches_per_day):
        clock.at = AT + timedelta(seconds=30 * i)
        q.take("s")
    with pytest.raises(QuotaExceeded):
        q.take("s")
    assert q.used()[1] == cfg.max_searches_per_day <= 500


# --- fetch against a fake site ---------------------------------------------------------------


class FakeSite:
    """The clerk's site: robots.txt 404, the form page, the search post (its 303 followed, as
    the cookie transport does) and further results pages. `pages[dt]` lists a search's pages."""

    def __init__(self, pages: Mapping[str, list[str]], timeouts: int = 0) -> None:
        self.pages = pages
        self.timeouts = timeouts
        self.calls: list[str] = []
        self.posts: list[dict[str, str]] = []
        self.current = ""

    def get(self, url: str, headers: Mapping[str, str], timeout: float) -> tuple[int, bytes, str]:
        self.calls.append("GET " + url)
        if url.endswith("/robots.txt"):
            return 404, b"Not Found", "text/html"
        if url == FORM_URL:
            return 200, FORM.encode("latin-1"), "text/html"
        q = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)
        n = int(q["page"][0])
        return 200, self.pages[self.current][n - 1].encode("latin-1"), "text/html"

    def post(
        self, url: str, headers: Mapping[str, str], body: bytes, timeout: float
    ) -> tuple[int, bytes, str]:
        self.calls.append("POST " + url)
        fields = dict(urllib.parse.parse_qsl(body.decode()))
        self.posts.append(fields)
        if self.timeouts:
            self.timeouts -= 1
            return 200, TIMEOUT.encode("latin-1"), "text/html"
        self.current = fields["dt"]
        pages = self.pages.get(fields["dt"], [EMPTY])
        return 200, pages[0].encode("latin-1"), "text/html"


def _adapter(
    site: FakeSite, per_day: int = 450, types: tuple[str, ...] = ("1", "2", "7")
) -> UnionRecorderIndex:
    client = PoliteClient(
        min_interval_s=0,
        retries=0,
        transport=site.get,
        post_transport=site.post,
        sleep=lambda _s: None,
        now=lambda: AT,
    )
    quota = SearchQuota(per_hour=150, per_day=per_day, now=lambda: AT)
    a = UnionRecorderIndex(client=client, quota=quota)
    a.config = dataclasses.replace(
        a.config, types={k: v for k, v in a.config.types.items() if k in types}
    )
    return a


def test_fetch_one_day() -> None:
    site = FakeSite({"1": [DEEDS_1, DEEDS_2], "2": [MORTGAGES]})
    a = _adapter(site)
    f = a.fetch(FetchRequest({"day": "2026-12-01"}))
    body = json.loads(f.content)
    assert body["day"] == "2026-12-01"
    assert [(s["dt"], s["pages"], len(s["rows"])) for s in body["searches"]] == [
        ("1", 2, 2),
        ("2", 1, 2),
        ("7", 1, 0),
    ]
    assert not any(s["more_pages"] for s in body["searches"])
    # The form page first (the session cookie), then one post per type and the deeds' page 2.
    assert site.calls[1] == "GET " + FORM_URL
    assert [c.split(" ")[0] for c in site.calls[2:]] == ["POST", "GET", "POST", "POST"]
    assert site.posts[0] == search_fields("1", date(2026, 12, 1), 100)  # the site's page cap
    assert a.quota.used() == (4, 4)  # 3 posts + 1 further page; robots and the form page free
    assert f.request == SEARCH_URL + "?day=2026-12-01" and f.retrieved_at == AT


def test_fetch_limit_reads_first_pages_only() -> None:
    site = FakeSite({"1": [DEEDS_1, DEEDS_2], "2": [MORTGAGES]})
    body = json.loads(
        _adapter(site).fetch(FetchRequest({"day": "2026-12-01", "limit": "1"})).content
    )
    assert [len(s["rows"]) for s in body["searches"]] == [1, 1, 0]
    assert sum(c.startswith("GET") and "DateResults" in c for c in site.calls) == 0


def test_fetch_refuses_a_day_the_quota_cannot_finish() -> None:
    site = FakeSite({"2": [MORTGAGES]})
    a = _adapter(site, per_day=2)  # three types need three searches
    with pytest.raises(QuotaExceeded, match="3 searches needed, 2 left"):
        a.fetch(FetchRequest({"day": "2026-12-01"}))
    assert site.calls == []  # nothing was sent


def test_quota_stops_requests_mid_day() -> None:
    site = FakeSite({"1": [DEEDS_1, DEEDS_2], "2": [MORTGAGES]})
    a = _adapter(site, per_day=3)  # the deeds' second page uses the third type's search
    with pytest.raises(QuotaExceeded):
        a.fetch(FetchRequest({"day": "2026-12-01"}))
    assert [c.split(" ")[0] for c in site.calls if "DateResults" in c] == ["POST", "GET", "POST"]


def test_retries_count_as_searches() -> None:
    calls: list[str] = []

    def post(
        url: str, headers: Mapping[str, str], body: bytes, timeout: float
    ) -> tuple[int, bytes, str]:
        calls.append(url)
        return 503, b"busy", "text/html"

    def get(url: str, headers: Mapping[str, str], timeout: float) -> tuple[int, bytes, str]:
        return (200, FORM.encode(), "text/html") if url == FORM_URL else (404, b"", "text/html")

    client = PoliteClient(
        min_interval_s=0,
        retries=2,
        backoff_s=0,
        transport=get,
        post_transport=post,
        sleep=lambda _s: None,
        now=lambda: AT,
    )
    quota = SearchQuota(per_hour=150, per_day=450, now=lambda: AT)
    a = UnionRecorderIndex(client=client, quota=quota)
    with pytest.raises(RuntimeError, match="HTTP 503"):
        a._search("2", date(2026, 12, 1), limit=None)
    assert len(calls) == 3 and quota.used() == (3, 3)


def test_session_timeout_opens_a_new_session_once() -> None:
    site = FakeSite({"2": [MORTGAGES]}, timeouts=1)
    a = _adapter(site, types=("2",))
    body = json.loads(a.fetch(FetchRequest({"day": "2026-12-01"})).content)
    assert len(body["searches"][0]["rows"]) == 2
    assert [c for c in site.calls if "robots" not in c] == [
        "GET " + FORM_URL,
        "POST " + SEARCH_URL,
        "GET " + FORM_URL,
        "POST " + SEARCH_URL,
    ]
    site = FakeSite({"2": [MORTGAGES]}, timeouts=2)
    with pytest.raises(RuntimeError, match="unexpected answer"):
        _adapter(site, types=("2",)).fetch(FetchRequest({"day": "2026-12-01"}))


def test_fetch_rejects_days_before_the_index() -> None:
    with pytest.raises(ValueError, match="before the index starts"):
        _adapter(FakeSite({})).fetch(FetchRequest({"day": "1977-05-31"}))


def test_partitions_held_until_terms_approved() -> None:
    a = _adapter(FakeSite({}))
    assert load_config().terms_approved  # owner ruling 2026-12-15: the footer is not a bar
    a.config = dataclasses.replace(a.config, terms_approved=False)
    with pytest.raises(RuntimeError, match="terms_approved is not set"):
        list(a.partitions())


def test_partitions_need_the_owner_first_day() -> None:
    a = _adapter(FakeSite({}))
    a.config = dataclasses.replace(a.config, terms_approved=True)
    a.config = dataclasses.replace(a.config, first_day=None)
    with pytest.raises(RuntimeError, match="first_day is not set"):
        list(a.partitions())
    a.config = dataclasses.replace(a.config, first_day=date(2026, 11, 13), index_lag_days=14)
    days = [p["day"] for p in a.partitions()]
    # 2026-12-11 less 14 days is Friday 2026-11-27; weekends are skipped.
    assert days == [
        "2026-11-13",
        "2026-11-16",
        "2026-11-17",
        "2026-11-18",
        "2026-11-19",
        "2026-11-20",
        "2026-11-23",
        "2026-11-24",
        "2026-11-25",
        "2026-11-26",
        "2026-11-27",
    ]


def test_health_is_one_search() -> None:
    site = FakeSite({"1": [DEEDS_2]})
    a = _adapter(site)
    report = a.health()
    assert report.ok and report.detail == "deeds 2026-12-01: 1 rows"
    assert "name" in report.shape and a.quota.used() == (1, 1)
    bad = _adapter(FakeSite({"1": ["<html>maintenance</html>"]}))
    assert not bad.health().ok


# --- normalize -------------------------------------------------------------------------------


def _norm(
    searches: list[dict[str, Any]], day: str = "2026-12-01"
) -> list[tuple[str, dict[str, Any]]]:
    body = canonical_json({"day": day, "searches": searches})
    f = Fetched(UnionRecorderIndex.source_id, SEARCH_URL, AT, 200, body, "application/json")
    return [(r.table, dict(r.row)) for r in UnionRecorderIndex().normalize(f)]


def _of(out: list[tuple[str, dict[str, Any]]], table: str) -> list[dict[str, Any]]:
    return [r for t, r in out if t == table]


def _search(dt: str, page: str, **extra: Any) -> dict[str, Any]:
    rows, bad = parse_results(page)
    return {
        "dt": dt,
        "label": load_config().types[dt].label,
        "pages": 1,
        "more_pages": False,
        "unparsed": bad,
        "rows": rows,
        **extra,
    }


def test_normalize() -> None:
    second_party = _page(_row("2", "Mortgage", "Mortgagor", "DOE, JOHN", "Mortgagee",
                              "TEST BANK NA", "15887/1", "99580"))  # fmt: skip
    # The Lis Pendens search lists both lis pendens (Defendant first) and their discharges
    # (Complainant first), as read live.
    lis_pendens = _page(
        _row("7", "Lis Pendens", "Defendant", "ROE, RICHARD", "Complainant", "TEST BANK NA",
             "3301/12", "4417", day="12/31/2026"),
        _row("7", "Lis Pendens", "Defendant", "ROE, RICHARD", "Complainant", "TEST BANK NA",
             "", ""),
        _row("7", "Lis Pendens Discharge", "Complainant", "TEST BANK NA", "Defendant",
             "DOE, JANE", "3301/40", "4418"),
        _row("7", "Lis Pendens Amendment", "Intervenor", "TEST CITY", "Defendant", "DOE, JANE",
             "3301/44", "4419"),
    )  # fmt: skip
    foreclosure = _page(_row("17", "Foreclosure", "Defendant", "ROE, RICHARD", "Complainant",
                             "TEST BANK NA", "92/712", "2963"))  # fmt: skip
    out = _norm([
        _search("1", DEEDS_1 + DEEDS_2),
        _search("2", MORTGAGES + second_party),
        _search("7", lis_pendens, more_pages=True, unparsed=2),
        _search("17", foreclosure),
    ])  # fmt: skip
    inst = {i["instrument_uid"].split(":")[1]: i for i in _of(out, "instrument")}
    assert sorted(inst) == ["1-6640-46", "1-6640-57", "17-92-712", "2-15887-1", "2-15887-26",
                            "7-3301-40", "7-3301-44"]  # fmt: skip
    assert all(i["instrument_uid"].startswith("nj.union.recorder_index:") for i in inst.values())
    mtg = inst["2-15887-1"]
    assert mtg["doc_type"] == "MORTGAGE" and mtg["doc_type_raw"] == "Mortgage"
    assert (mtg["book_type"], mtg["book"], mtg["page"]) == ("Mortgage", "15887", "1")
    assert mtg["instrument_number"] == "99580" and mtg["recorded_seq"] == 99580
    assert mtg["recorded_on"] == date(2026, 12, 1) and mtg["principal_amount"] is None
    assert inst["1-6640-46"]["doc_type"] == "DEED"
    assert inst["7-3301-40"]["doc_type"] == "RELEASE"
    assert inst["7-3301-40"]["doc_type_raw"] == "Lis Pendens Discharge"
    assert inst["7-3301-44"]["doc_type"] == "OTHER"  # a label the config does not know
    assert inst["17-92-712"]["doc_type"] == "LIS_PENDENS"
    names = {p["party_id"]: p["raw_name"] for p in _of(out, "party")}
    roles = sorted((p["instrument_uid"].split(":")[1], names[p["party_id"]], p["role"], p["seq"])
                   for p in _of(out, "instrument_party"))  # fmt: skip
    assert roles == [
        ("1-6640-46", "DOE, JANE", "grantor", 1),
        ("1-6640-46", "DOE, JOHN", "grantee", 1),
        ("1-6640-57", "ROE, RICHARD", "grantee", 1),
        ("1-6640-57", "TEST HOLDINGS LLC", "grantor", 1),
        # Foreclosure: the Defendant (listed first) is the debtor.
        ("17-92-712", "ROE, RICHARD", "debtor", 1),
        ("17-92-712", "TEST BANK NA", "creditor", 1),
        # Two rows of one document (one per mortgagor) are one instrument, both borrowers.
        ("2-15887-1", "DOE, JANE", "borrower", 1),
        ("2-15887-1", "DOE, JOHN", "borrower", 2),
        ("2-15887-1", "TEST BANK NA", "lender", 1),
        ("2-15887-26", "MORTGAGE ELECTRONIC REGISTRATION SYSTEMS INC", "lender", 1),
        ("2-15887-26", "ROE, RICHARD JR", "borrower", 1),
        ("7-3301-40", "DOE, JANE", "other", 2),
        ("7-3301-40", "TEST BANK NA", "other", 1),
        ("7-3301-44", "DOE, JANE", "other", 2),
        ("7-3301-44", "TEST CITY", "other", 1),
    ]
    issues = sorted(i["issue_code"] for i in _of(out, "data_issue"))
    assert issues == ["no_book_page_or_number", "recorded_after_retrieval",
                      "search_more_pages_not_read", "unknown_doc_code", "unknown_party_type",
                      "unparsed_result_rows"]  # fmt: skip
    unknown = [i for i in _of(out, "data_issue") if i["issue_code"] == "unknown_party_type"]
    assert unknown[0]["detail"]["party_type"] == "Intervenor"
    assert _norm([_search("2", EMPTY)]) == []


def test_unknown_code_loads_as_other() -> None:
    page = _page(
        _row(
            "39",
            "Inheritance Tax Waivers",
            "Grantor",
            "DOE, JANE",
            "Grantee",
            "STATE OF NEW JERSEY",
            "77/1",
            "5",
        )
    )
    rows, _ = parse_results(page)
    out = _norm(
        [{"dt": "39", "label": "x", "pages": 1, "more_pages": False, "unparsed": 0, "rows": rows}]
    )
    assert [i["doc_type"] for i in _of(out, "instrument")] == ["OTHER"]
    # An unsearched type: its label and both party types are unknown; the parties load as other.
    assert [i["issue_code"] for i in _of(out, "data_issue")] == [
        "unknown_doc_code",
        "unknown_party_type",
        "unknown_party_type",
    ]
    assert {p["role"] for p in _of(out, "instrument_party")} == {"other"}


def test_scrub_fixture_pseudonymizes_names() -> None:
    rows, _ = parse_results(MORTGAGES)
    body = canonical_json(
        {
            "day": "2026-12-01",
            "searches": [
                {
                    "dt": "2",
                    "label": "Mortgage",
                    "pages": 1,
                    "more_pages": False,
                    "unparsed": 0,
                    "rows": rows,
                }
            ],
        }
    )
    data = json.loads(UnionRecorderIndex.scrub_fixture(body))
    out = data["searches"][0]["rows"]
    assert all(r["name"].startswith("TESTOWNER ") for r in out)
    assert out[1]["reverse_name"].startswith("TESTOWNER ") and out[1]["reverse_name"].endswith(
        " INC"
    )
    assert [r["book_page"] for r in out] == ["15887/1", "15887/26"]


def test_recorded_fixture() -> None:
    cfg = load_config()
    files = sorted(FIX.glob("*.json"))
    assert files, "no recorded fixture"
    for path in files:
        data = json.loads(path.read_text(encoding="utf-8"))
        searches = data["searches"]
        assert [s["dt"] for s in searches] == cfg.codes()
        for s in searches:
            for row in s["rows"]:
                assert row["name"].startswith("TESTOWNER") or not row["name"]
                assert row["reverse_name"].startswith("TESTOWNER") or not row["reverse_name"]
                assert row["dt"].isdigit() and row["doc"] in cfg.types[s["dt"]].docs
                assert row["party_type"] in cfg.types[s["dt"]].parties
                assert row["reverse_type"] in cfg.types[s["dt"]].parties or not row["reverse_name"]
        f = Fetched(UnionRecorderIndex.source_id, path.as_uri(), AT, 200, path.read_bytes(), "")
        out = [(r.table, dict(r.row)) for r in UnionRecorderIndex().normalize(f)]
        inst = _of(out, "instrument")
        assert len(inst) == sum(len(s["rows"]) for s in searches)
        assert not _of(out, "data_issue")
        assert all(i["recorded_on"] == date.fromisoformat(data["day"]) for i in inst)
        assert len(_of(out, "instrument_party")) == len(_of(out, "party"))
    assert sorted(FIXTURE_DOC_TYPES) == sorted(p.name for p in files)
    for name, expected in FIXTURE_DOC_TYPES.items():
        data = json.loads((FIX / name).read_text(encoding="utf-8"))
        f = Fetched(UnionRecorderIndex.source_id, "x", AT, 200, canonical_json(data), "")
        out = [(r.table, dict(r.row)) for r in UnionRecorderIndex().normalize(f)]
        kinds: dict[str, int] = {}
        for i in _of(out, "instrument"):
            kinds[i["doc_type"]] = kinds.get(i["doc_type"], 0) + 1
        assert kinds == expected, name
        roles = {r["role"] for r in _of(out, "instrument_party")}
        assert roles == FIXTURE_ROLES, name
