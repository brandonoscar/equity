"""Tyler EagleWeb recorder search (Chester County, PA). Offline: a fake site answers the
disclaimer, public login, search and result pages."""

from __future__ import annotations

import json
from collections.abc import Mapping
from datetime import UTC, date, datetime
from typing import Any
from urllib.parse import parse_qsl, urlsplit

import pytest
import yaml

from equity.adapters.base import FetchRequest, NormalizedRow
from equity.adapters.registry import REGISTRY, by_source_id
from equity.adapters.tyler_eagleweb import (
    TylerEagleWeb,
    all_tyler_eagleweb_adapters,
    book_pages,
    parse_results,
    parse_total,
    plain_names,
    split_names,
)
from equity.adapters.tyler_selfservice import (
    ROLES,
    CaptchaRequired,
    SearchRefused,
    SessionTransport,
    TylerClient,
    TylerSelfService,
)
from equity.config import CONFIG_DIR, source_params
from equity.gaps import INSTRUMENT_SOURCES
from equity.schema.enums import DOC_TYPES, REF_TYPES

AT = datetime(2026, 12, 17, 12, tzinfo=UTC)
SID = "pa.chester.recorder_index"
MUSCOGEE = "ga.muscogee.recorder_index"

SPLASH = "<html>DISCLAIMER ... <form action='../web/login.jsp'><input value='I Acknowledge'>"
LOGIN = (
    '<form action="../web/loginPOST.jsp;jsessionid=ABC123" method="POST">'
    '<input type="submit" name="submit" value="Public Login"/>'
    '<input type="hidden" name="guest" value="true"/></form>'
)
FORM = (
    '<form action="../eagleweb/docSearchPOST.jsp" method="post" name="docSearch">'
    '<input type="text" name="RecordingDateIDStart" value="09/15/1905">'
    '<input type="text" name="RecordingDateIDEnd" value="12/16/2026">'
    '<input type="checkbox" name="AllDocuments" value="ALL">'
    '<input type="hidden" name="docTypeTotal" value="53"></form>'
)


def _row(node: str, desc: str, number: str, bp: str, rel_bp: str, grantor: str,
         location: str, grantee: str) -> str:  # fmt: skip
    return (
        f"<tr class=\"odd\"> <td><strong><a href='../eagleweb/viewDoc.jsp?node={node}'>{desc}"
        f"<br/> {number}</a></strong></td> <td><a href='../eagleweb/viewDoc.jsp?node={node}'>"
        f"<b> Rec. Date: </b>12/01/2026 08:43:43 AM <b>Book Page: </b>{bp} <b> Related: </b> "
        f'<b>Rel Book Page: </b>{rel_bp}<b> <table cellspacing=0 width="100%"><tr>'
        f'<td width="50%" valign="top"><b>Grantor:</b>{grantor}</td>'
        f'<td width="50%" valign="top">{location}&nbsp;</td></tr><tr><td valign="top">'
        f'<b>Grantee:</b>{grantee}</td><td valign="top"> <Remarks>&nbsp;</td></tr></table> '
        "Num Pages: 2</a></td> <td></td></tr>"
    )


ROWS = [
    _row("DOC1", "Satisfaction", "12152817", "B: 11691 P: 1207, B: 11691 P: 1208",
         "B: 10598 P: 674", "TESTBANK NA, MERS", "TESTTOWN 1-2-3.4", ""),
    _row("DOC2", "Mortgage", "12152819", "B: 11691 P: 1211, B: 11691 P: 1212",
         "", "DOE, JANE A, DOE, JOHN", "TESTTOWN 1-2-5", "MERS, TESTLENDER LLC"),
    _row("DOC3", "A Type Nobody Mapped", "12152820", "B: 11691 P: 1213", "",
         "ROE, RICHARD, LONELY", "", "ROE, RICHARD"),
]  # fmt: skip
PAGE1 = (
    "<ul><li><strong><a href='../eagleweb/docSearchResults.jsp?searchId=0&c=1'>*3 results"
    "</a></strong></li></ul><table id='searchResultsTable'><tbody>" + "".join(ROWS)
    + "</tbody></table><a href='/ChesterRecorder/eagleweb/docSearchResults.jsp?searchId=0'>"
)  # fmt: skip


class FakeSite(SessionTransport):
    def __init__(self, routes: Mapping[str, Any] | None = None) -> None:
        super().__init__()
        self.calls: list[tuple[str, str, bytes | None]] = []
        self.routes: dict[str, Any] = {
            "/robots.txt": (404, "not found"),
            "/ChesterRecorder/web/splash.jsp GET": (200, SPLASH),
            "/ChesterRecorder/web/login.jsp GET": (200, LOGIN),
            "/ChesterRecorder/web/loginPOST.jsp;jsessionid=ABC123 POST": (200, FORM),
            "/ChesterRecorder/eagleweb/docSearchPOST.jsp POST": (200, PAGE1),
        }
        self.routes.update(routes or {})

    def _open(
        self, url: str, headers: Mapping[str, str], data: bytes | None, timeout: float
    ) -> tuple[int, bytes, str]:
        method = "GET" if data is None else "POST"
        path = urlsplit(url).path
        self.calls.append((method, url, data))
        answer = self.routes.get(f"{path} {method}", self.routes.get(path))
        if answer is None:
            raise AssertionError(f"unexpected {method} {url}")
        if isinstance(answer, list):
            answer = answer.pop(0) if len(answer) > 1 else answer[0]
        status, body = answer
        self.last_headers = {}
        return status, body.encode(), "text/html"


def _adapter(site: FakeSite | None = None) -> tuple[TylerEagleWeb, FakeSite]:
    site = site or FakeSite()
    client = TylerClient(min_interval_s=0, retries=0, sleep=lambda _s: None, now=lambda: AT,
                         session=site)  # fmt: skip
    adapter = by_source_id(SID)(client=client)
    assert isinstance(adapter, TylerEagleWeb)
    return adapter, site


def _of(rows: list[NormalizedRow], table: str) -> list[Mapping[str, Any]]:
    return [r.row for r in rows if r.table == table]


def test_chester_is_registered_and_not_a_self_service_county() -> None:
    sids = [c.source_id for c in all_tyler_eagleweb_adapters()]
    assert sorted(sids) == [MUSCOGEE, SID]
    registered = [c.source_id for c in REGISTRY if issubclass(c, TylerEagleWeb)]
    assert sorted(registered) == [MUSCOGEE, SID]
    assert MUSCOGEE in INSTRUMENT_SOURCES
    assert not issubclass(by_source_id(SID), TylerSelfService)
    assert SID in INSTRUMENT_SOURCES
    assert float(source_params(SID)["min_interval_s"]) >= 2.0


def test_config_maps_to_known_vocabularies() -> None:
    cfg = by_source_id(SID).config  # type: ignore[attr-defined]
    raw = yaml.safe_load((CONFIG_DIR / "recorders" / f"{SID}.yaml").read_text())
    assert raw["first_day"] == date(2016, 12, 11)
    assert cfg.state == "PA" and cfg.fips == "42029"
    assert len(cfg.codes) == 53
    for spec in cfg.codes.values():
        assert spec.doc_type in DOC_TYPES, spec
        assert {spec.grantors, spec.grantees} <= ROLES, spec
        assert spec.ref is None or (spec.ref in REF_TYPES and spec.ref != "partial_release")
    assert cfg.by_desc["SATISFACTION"].ref == "releases"
    assert cfg.by_desc["MORTGAGE"].grantors == "borrower"


@pytest.mark.parametrize(
    ("joined", "names", "ambiguous"),
    [
        ("DOE, JANE A, DOE, JOHN", ["DOE, JANE A", "DOE, JOHN"], False),
        ("MERS, TESTLENDER LLC", ["MERS", "TESTLENDER LLC"], False),
        ("TESTBANK NA, MERS", ["TESTBANK NA", "MERS"], False),
        ("WELLS TEST BANK, N.A., DOE, JOHN", ["WELLS TEST BANK, N.A.", "DOE, JOHN"], False),
        ("DOE, JOHN, JR, DOE, MARY", ["DOE, JOHN, JR", "DOE, MARY"], False),
        ("ROE, RICHARD, LONELY", ["ROE, RICHARD", "LONELY"], True),
        ("", [], False),
    ],
)
def test_split_names(joined: str, names: list[str], ambiguous: bool) -> None:
    assert split_names(joined) == (names, ambiguous)


def test_book_pages_and_total() -> None:
    assert book_pages("B: 11691 P: 1207, B: 11691 P: 1208") == [("11691", "1207"),
                                                               ("11691", "1208")]  # fmt: skip
    assert book_pages("") == [] and book_pages("B: 0 P: 0") == []
    assert parse_total(PAGE1) == 3 and parse_total("<p>nothing</p>") is None


def test_parse_results_rows() -> None:
    rows = parse_results(PAGE1)
    assert [r["number"] for r in rows] == ["12152817", "12152819", "12152820"]
    first = rows[0]
    assert first["desc"] == "Satisfaction" and first["volref"] == "V: 11691 P: 1207"
    assert first["related_book_pages"] == [["10598", "674"]]
    assert first["cols"]["Legal Description"]["values"] == ["TESTTOWN 1-2-3.4"]
    assert first["cols"]["Grantee"]["values"] == []
    assert rows[2]["split_ambiguous"] is True


def test_fetch_logs_in_as_guest_and_searches_the_day() -> None:
    adapter, site = _adapter()
    fetched = adapter.fetch(FetchRequest({"day": "2026-12-01"}))
    calls = [(m, urlsplit(u).path) for m, u, _ in site.calls if "robots" not in u]
    assert calls == [
        ("GET", "/ChesterRecorder/web/splash.jsp"),
        ("GET", "/ChesterRecorder/web/login.jsp"),
        ("POST", "/ChesterRecorder/web/loginPOST.jsp;jsessionid=ABC123"),
        ("POST", "/ChesterRecorder/eagleweb/docSearchPOST.jsp"),
    ]
    login = dict(parse_qsl(site.calls[-2][2].decode()))  # type: ignore[union-attr]
    assert login == {"submit": "Public Login", "guest": "true"}  # no user id, no password
    search = dict(parse_qsl(site.calls[-1][2].decode()))  # type: ignore[union-attr]
    assert search["RecordingDateIDStart"] == search["RecordingDateIDEnd"] == "12/01/2026"
    assert search["AllDocuments"] == "ALL" and search["docTypeTotal"] == "53"
    body = json.loads(fetched.content)
    assert body["total"] == 3 and body["listed"] == 3 and body["pages"] == 1


def test_fetch_reads_every_page() -> None:
    page2 = PAGE1.replace("*3 results", "*150 results")
    site = FakeSite({
        "/ChesterRecorder/eagleweb/docSearchPOST.jsp POST": (200, page2),
        "/ChesterRecorder/eagleweb/docSearchResults.jsp GET": (200, "<table></table>"),
    })  # fmt: skip
    adapter, site = _adapter(site)
    body = json.loads(adapter.fetch(FetchRequest({"day": "2026-12-01"})).content)
    assert body["pages"] == 2
    assert any("page=2" in u for _, u, _ in site.calls)


def test_captcha_and_failed_login_stop_the_search() -> None:
    site = FakeSite({"/ChesterRecorder/web/splash.jsp GET": (
        200, '<script src="https://www.google.com/recaptcha/api.js"></script>')})  # fmt: skip
    adapter, _ = _adapter(site)
    with pytest.raises(CaptchaRequired):
        adapter.fetch(FetchRequest({"day": "2026-12-01"}))
    site = FakeSite({"/ChesterRecorder/web/loginPOST.jsp;jsessionid=ABC123 POST": (
        200, "<p>Incorrect Login</p>")})  # fmt: skip
    adapter, _ = _adapter(site)
    with pytest.raises(SearchRefused):
        adapter.fetch(FetchRequest({"day": "2026-12-01"}))


def test_normalize_keys_by_book_page_and_links_refs() -> None:
    adapter, _ = _adapter()
    fetched = adapter.fetch(FetchRequest({"day": "2026-12-01"}))
    rows = list(adapter.normalize(fetched))
    inst = {r["instrument_number"]: r for r in _of(rows, "instrument")}
    assert inst["12152817"]["instrument_uid"] == f"{SID}:V11691-1207"
    assert inst["12152817"]["doc_type"] == "RELEASE"
    assert inst["12152819"]["doc_type"] == "MORTGAGE"
    assert inst["12152819"]["legal_desc_raw"] == "TESTTOWN 1-2-5"
    refs = _of(rows, "instrument_ref")
    assert refs == [r for r in refs if r["ref_type"] == "releases"]
    assert [(r["from_uid"], r["to_uid"]) for r in refs] == [
        (f"{SID}:V11691-1207", f"{SID}:V10598-674")
    ]
    roles = sorted((p["instrument_uid"].rsplit("-", 1)[1], p["role"]) for p in
                   _of(rows, "instrument_party"))  # fmt: skip
    assert ("1211", "borrower") in roles and ("1211", "lender") in roles
    assert ("1207", "lender") in roles
    issues = {(i["issue_code"], i["detail"]["document"]) for i in _of(rows, "data_issue")}
    assert ("party_list_split_ambiguous", "12152820") in issues
    assert ("unknown_doc_code", "12152820") in issues
    assert not any(code == "ref_target_not_found" for code, _ in issues)


def test_plain_names_split_at_every_comma_but_keep_a_company_tail() -> None:
    assert plain_names("DOE JANE A, ROE RICHARD, TESTBANK, N.A.") == (
        ["DOE JANE A", "ROE RICHARD", "TESTBANK, N.A."],
        False,
    )


def _new_row(node: str, desc: str, number: str, related: str, grantor: str, grantee: str) -> str:
    """A result row of the 2026 version: no link in the heading, a labelled legal line."""
    return (
        f'<tr class="odd"> <td><strong>{desc}<br/> {number}</strong></td> <td>'
        f"<a href='../eagleweb/viewDoc.jsp?node={node}'><b>Rec Date: </b>06/04/2025 10:55:41 AM"
        f"&nbsp;&nbsp;<b>BookPage: </b>B: 926 P: 222 &nbsp;&nbsp;Pages: 1&nbsp;&nbsp;"
        f'<b>Related: </b>{related} &nbsp;<table width="100%"><tr><td valign="top"><b>Grantor: '
        f'</b> {grantor}&nbsp;</td><td valign="top"><b>Grantee: </b> {grantee}&nbsp;</td></tr>'
        '<tr><td valign="top">&nbsp;</td><td valign="top"><b>Legal: </b>TEST SD Lot: 12 &nbsp;'
        "</td></tr></table></a></td> <td></td></tr>"
    )


def test_2026_version_row() -> None:
    page = _new_row("DOC9", "CANCELLATION OF LIEN", "20250009564", "B: 900 P: 12",
                    "DOE, JANE", "TESTBANK NA")  # fmt: skip
    (row,) = parse_results(page)
    assert (row["desc"], row["number"]) == ("CANCELLATION OF LIEN", "20250009564")
    assert row["volref"] == "V: 926 P: 222" and row["stamp"].startswith("06/04/2025")
    assert row["related_book_pages"] == [["900", "12"]]
    assert row["cols"]["Grantor"]["values"] == ["DOE, JANE"]
    assert row["cols"]["Legal Description"]["values"] == ["TEST SD Lot: 12"]
    old = parse_results(page.replace("DOE, JANE", "DOE JANE, ROE RICHARD"), plain=True)[0]
    assert old["cols"]["Grantor"]["values"] == ["DOE JANE", "ROE RICHARD"]


def _site_with_later_pages(first: str) -> FakeSite:
    return FakeSite(
        {
            "/ChesterRecorder/eagleweb/docSearchPOST.jsp POST": (200, first),
            "/ChesterRecorder/eagleweb/docSearchResults.jsp GET": (200, PAGE1),
        }
    )


LINK = "<a href='../eagleweb/docSearchResults.jsp?searchId=0&c=1'>*3 results</a>"


def test_later_pages_use_the_search_id_of_this_search() -> None:
    assert LINK in PAGE1
    site = _site_with_later_pages(
        PAGE1.replace(
            LINK,
            "<a href='docSearchResults.jsp?searchId=7&c=1'>*101 results</a></li>"
            "<li><a href='docSearchResults.jsp?searchId=0&c=1'>3 results</a>",
        )
    )
    adapter, _ = _adapter(site)
    adapter.fetch(FetchRequest({"day": "2026-12-01"}))
    asked = [u for _, u, _ in site.calls if "docSearchResults" in u]
    assert len(asked) == 1 and asked[0].endswith("?searchId=7&page=2")


def test_a_second_page_without_a_search_id_stops_the_day() -> None:
    page = PAGE1.replace(LINK, "<b>*101 results</b>").replace("searchId=", "id=")
    adapter, _ = _adapter(_site_with_later_pages(page))
    with pytest.raises(SearchRefused, match="no searchId"):
        adapter.fetch(FetchRequest({"day": "2026-12-01"}))
