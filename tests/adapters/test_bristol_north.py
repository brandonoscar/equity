"""Northern Bristol County (MA) registry index. Offline: a fake site answers the form, the
letter searches and the page links with the page's own markup."""

from __future__ import annotations

import itertools
import json
import urllib.parse
from collections.abc import Mapping
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import pytest

from equity.adapters.base import Fetched, FetchRequest, NormalizedRow
from equity.adapters.bristol_north import (
    STARTS,
    BristolNorth,
    form_fields,
    parse_pager,
    parse_rows,
)
from equity.adapters.day_index import SearchRefused
from equity.adapters.http import PoliteClient
from equity.adapters.registry import by_source_id
from equity.config import source_params

AT = datetime(2026, 12, 22, 12, tzinfo=UTC)
SID = "ma.bristol_north.recorder_liens"
FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "adapters" / SID
P = "ctl00$cphMainContent$"
EXEC, RELEASE = "100356", "101196"
NAMES = {EXEC: "EXECUTION OR SEIZURE", RELEASE: "RELEASE  OF EXECUTION"}

FORM = """<form><input type="hidden" name="__VIEWSTATE" id="v" value="s{state}" />
<input type="text" value="4/4/1735" name="ctl00_cphMainContent_txtStartDate_dateInput_text" />
<input name="ctl00$cphMainContent$txtLastName$vtbTextBox" type="text" value="" />
<input type="radio" name="ctl00$cphMainContent$rdoGrantorGrantee" value="D" />
<select name="ctl00$cphMainContent$ddlDocType$vddlDropDown" id="d">
<option selected="selected" value="">All Doc Types</option><option value="100356">E</option>
</select><select name="ctl00$cphMainContent$ddlTown$vddlDropDown" id="t">
<option selected="selected" value="">All Towns</option></select>
<input type="submit" name="ctl00$cphMainContent$btnSearch" value="Search" />{grid}</form>"""


def _row(name: str, side: str, doc: int, kind: str = NAMES[EXEC], town: str = "TAUNTON",
         what: str = "1 TEST ST", cited: tuple[tuple[int, str], ...] = (),
         filed: str = "6/2/2020") -> str:  # fmt: skip
    links = "".join(
        f'<a id="x_rptDetails_ctl01_hypDetail" href="/ViewDocument.aspx?DocID={i}" '
        f'target="_blank">{label}</a><br />' for i, label in cited)  # fmt: skip
    cells = "".join(f"<td>{c}</td>" for c in ("Y", name, filed, side, kind, "26012", doc, town))
    return (
        f'<tr class="gridRow" onmouseover="x">{cells}<td align="left" width="250">'
        f'<span id="x_lblDescription"> {what}</span><hr />{links}</td><td>{doc}</td>'
        f'<td><a id="x_lnkView" href="/ViewDocument.aspx?DocID={doc}">View</a></td></tr>'
    )


def _pager(now: int, last: int) -> str:
    cells = "".join(
        f"<td><span>{n}</span></td>" if n == now
        else f"<td><a href=\"javascript:__doPostBack('g','Page${n}')\">{n}</a></td>"
        for n in range(1, last + 1))  # fmt: skip
    return f'<tr class="gridPager"><td><table border="0"><tr>{cells}</tr></table></td></tr>'


class FakeSite:
    """answers[(type id, letter)]: that search's rows, shown 20 a page."""

    def __init__(self, answers: Mapping[tuple[str, str], list[str]], stuck: bool = False) -> None:
        self.answers, self.stuck = answers, stuck
        self.posts: list[dict[str, str]] = []
        self.rows: list[str] = []

    def page(self, number: int) -> bytes:
        last = max(1, -(-len(self.rows) // 20))
        shown = self.rows[(number - 1) * 20 : number * 20]
        grid = "".join(shown) or "<p>Sorry, no records were found matching that criteria.</p>"
        if last > 1:
            grid = _pager(number, last) + grid
        return FORM.format(state=len(self.posts), grid=grid).encode()

    def get(self, url: str, headers: Mapping[str, str], timeout: float
            ) -> tuple[int, bytes, str]:  # fmt: skip
        if url.endswith("/robots.txt"):
            return 404, b"", "text/plain"
        return 200, FORM.format(state=0, grid="").encode(), "text/html"

    def post(self, url: str, headers: Mapping[str, str], body: bytes, timeout: float
             ) -> tuple[int, bytes, str]:  # fmt: skip
        sent = dict(urllib.parse.parse_qsl(body.decode(), keep_blank_values=True))
        assert sent["__VIEWSTATE"] == f"s{len(self.posts)}"  # the state of the page before it
        self.posts.append(sent)
        if sent["__EVENTTARGET"]:
            number = int(sent["__EVENTARGUMENT"].removeprefix("Page$"))
            return 200, self.page(1 if self.stuck else number), "text/html"
        kind = sent[P + "ddlDocType$vddlDropDown"]
        self.rows = self.answers.get((kind, sent[P + "txtLastName$vtbTextBox"]), [])
        return 200, self.page(1), "text/html"


def _adapter(site: FakeSite) -> BristolNorth:
    cls = by_source_id(SID)
    assert issubclass(cls, BristolNorth)
    client = PoliteClient(min_interval_s=0, retries=0, transport=site.get,
                          post_transport=site.post, sleep=lambda _: None,
                          now=lambda: AT)  # fmt: skip
    return cls(client)


def _load(site: FakeSite, kind: str = EXEC, start: str = "2020-01-01") -> Fetched:
    return _adapter(site).fetch(FetchRequest({"type": kind, "from": start}))


def _rows(fetched: Fetched) -> list[NormalizedRow]:
    return list(by_source_id(SID)().normalize(fetched))


def _of(rows: list[NormalizedRow], table: str) -> list[dict[str, Any]]:
    return [dict(r.row) for r in rows if r.table == table]


def test_a_document_is_put_together_from_the_searches_of_its_parties() -> None:
    site = FakeSite({(EXEC, "D"): [_row("DOE, JANE", "TOR", 71)],
                     (EXEC, "A"): [_row("ACME FUNDING LLC", "TEE", 71)]})  # fmt: skip
    rows = _rows(_load(site))
    [inst] = _of(rows, "instrument")
    assert inst["instrument_uid"] == f"{SID}:71"
    assert inst["instrument_number"] == "2020-00071"
    assert (inst["book"], inst["page"]) == ("26012", "71")
    assert inst["doc_type"] == "EXECUTION"
    assert inst["recorded_on"] == date(2020, 6, 2)
    assert inst["legal_desc_raw"] == "TAUNTON: 1 TEST ST"
    names = {p["party_id"]: p["raw_name"] for p in _of(rows, "party")}
    roles = {(names[p["party_id"]], p["role"]) for p in _of(rows, "instrument_party")}
    assert roles == {("DOE, JANE", "debtor"), ("ACME FUNDING LLC", "creditor")}


def test_every_letter_and_digit_is_searched_with_the_span_and_the_type() -> None:
    site = FakeSite({})
    fetched = _load(site)
    assert "".join(p[P + "txtLastName$vtbTextBox"] for p in site.posts) == STARTS
    first = site.posts[0]
    assert first[P + "txtStartDate"] == "2020-01-01"
    assert first["ctl00_cphMainContent_txtStartDate_dateInput_text"] == "1/1/2020"
    assert first[P + "txtEndDate"] > "2020-12-31"
    assert first[P + "ddlDocType$vddlDropDown"] == EXEC
    assert first[P + "rdoGrantorGrantee"] == "Both"
    assert json.loads(fetched.content)["docs"] == []


def test_every_page_of_a_letter_is_read_with_the_state_of_the_page_before() -> None:
    site = FakeSite({(EXEC, "D"): [_row(f"DOE, J{n}", "TOR", n) for n in range(1, 46)]})
    body = json.loads(_load(site).content)
    assert len(body["docs"]) == 45 and body["pages"] == 35 + 3
    assert [p["__EVENTARGUMENT"] for p in site.posts if p["__EVENTTARGET"]] == ["Page$2", "Page$3"]


def test_a_page_link_that_answers_the_first_page_again_is_refused() -> None:
    site = FakeSite({(EXEC, "D"): [_row(f"DOE, J{n}", "TOR", n) for n in range(1, 46)]}, stuck=True)
    with pytest.raises(SearchRefused, match="asked for page 2, got page 1"):
        _load(site)


def test_rows_of_another_type_are_refused() -> None:
    """The site drops the type filter when the form's list is not sent back."""
    with pytest.raises(SearchRefused, match="another type"):
        _load(FakeSite({(EXEC, "D"): [_row("DOE, JANE", "TOR", 71, kind="DEED")]}))


def test_an_answer_with_neither_rows_nor_the_message_is_refused() -> None:
    site = FakeSite({})
    site.page = lambda number: FORM.format(  # type: ignore[method-assign]
        state=len(site.posts), grid="").encode()  # fmt: skip
    with pytest.raises(SearchRefused, match="neither rows"):
        _load(site)


def test_a_release_points_at_the_lien_it_links_and_not_at_a_deed() -> None:
    cited = ((71, "26012-71, EXECUTION OR SEIZURE"), (55, "22371-170, DEED"))
    row = _row("DOE, JANE", "TEE", 90, kind=NAMES[RELEASE], cited=cited)
    rows = _rows(_load(FakeSite({(RELEASE, "D"): [row]}), RELEASE))
    [ref] = _of(rows, "instrument_ref")
    assert (ref["from_uid"], ref["to_uid"], ref["ref_type"]) == (
        f"{SID}:90", f"{SID}:71", "releases")  # fmt: skip
    assert _of(rows, "instrument")[0]["doc_type"] == "RELEASE"


def test_a_document_in_two_towns_keeps_both_lines_and_no_town_is_no_prefix() -> None:
    site = FakeSite(
        {
            (EXEC, "D"): [
                _row("DOE, JANE", "TOR", 71),
                _row("DOE, JANE", "TOR", 71, town="EASTON", what="2 TEST ST"),
                _row("DOE, JOHN", "TOR", 72, town="NONE", what="SEE INSTR"),
            ]
        }
    )
    legal = [i["legal_desc_raw"] for i in _of(_rows(_load(site)), "instrument")]
    assert legal == ["TAUNTON: 1 TEST ST | EASTON: 2 TEST ST", "SEE INSTR"]


def test_a_long_span_splits_into_two_year_pieces() -> None:
    adapter = _adapter(FakeSite({}))
    whole = next(p for p in adapter.partitions() if p["from"] == "2016-12-11")
    pieces = adapter.split_partition(whole)
    assert pieces[0] == {**whole, "to": "2017-12-31"}
    assert len(pieces) > 1
    days = [(date.fromisoformat(p["from"]), date.fromisoformat(p["to"])) for p in pieces]
    assert all((b[0] - a[1]).days == 1 for a, b in itertools.pairwise(days))
    assert adapter.split_partition(pieces[0]) == [pieces[0]]


def test_partitions_keep_their_names_as_days_pass() -> None:
    parts = list(_adapter(FakeSite({})).partitions())
    assert parts[0] == {"type": EXEC, "from": "2016-12-11"}
    assert len({(p["type"], p["from"]) for p in parts}) == len(parts)
    spans = [p["from"] for p in parts if p["type"] == EXEC]
    assert spans == ["2016-12-11", "2021-01-01", "2026-01-01"]
    rare = by_source_id(SID).years  # type: ignore[attr-defined]
    for code, type_id in by_source_id(SID).type_ids.items():  # type: ignore[attr-defined]
        if rare[code] is None:
            assert [p["from"] for p in parts if p["type"] == type_id] == ["2016-12-11"]


def test_an_unknown_type_is_refused() -> None:
    with pytest.raises(ValueError, match="not in the config"):
        _load(FakeSite({}), "1")


def test_small_parsers() -> None:
    fields = form_fields(FORM.format(state=7, grid=""))
    assert fields["__VIEWSTATE"] == "s7"
    assert P + "rdoGrantorGrantee" not in fields and P + "btnSearch" not in fields
    assert parse_pager("<p>one page</p>") == (1, False)
    assert parse_pager(_pager(2, 3)) == (2, True)
    assert parse_pager(_pager(3, 3)) == (3, False)
    with pytest.raises(SearchRefused, match="TOR or TEE"):
        parse_rows(_row("DOE, JANE", "BOTH", 1))
    with pytest.raises(SearchRefused, match="columns"):
        parse_rows('<tr class="gridRow"><td>Y</td></tr>')


def test_health_reads_a_year_of_the_first_type() -> None:
    ok = _adapter(FakeSite({(EXEC, "S"): [_row("SMITH, JANE", "TOR", 71)]})).health()
    assert ok.ok and ok.detail == "ok"
    assert not _adapter(FakeSite({})).health().ok


def test_every_ref_names_what_it_acts_on_and_the_spacing_is_set() -> None:
    cls = by_source_id(SID)
    assert issubclass(cls, BristolNorth)
    for code, spec in cls.config.codes.items():
        assert (spec.ref is None) == (not cls.cites[code]), code
        assert cls.cites[code] <= set(cls.config.codes), code
    assert float(source_params(SID)["min_interval_s"]) >= 2.0


def test_the_recorded_sample_normalizes() -> None:
    [path] = sorted(FIXTURES.glob("*.json"))
    content = path.read_bytes()
    rows = _rows(Fetched(SID, "fixture", AT, 200, content, "application/json"))
    docs = json.loads(content)["docs"]
    assert len(_of(rows, "instrument")) == len(docs) > 0
    assert not _of(rows, "data_issue")
