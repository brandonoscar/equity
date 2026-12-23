"""Nebraska Assessors Online owner searches (equity.adapters.nebraska_assessors)."""

from __future__ import annotations

import csv
import io
import re
from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Any

import pytest

from equity.adapters.http import Response
from equity.adapters.nebraska_assessors import (
    HEADS,
    STYLES,
    AssessorSearchError,
    export_parcels,
    owner_lines,
    parts,
    slices,
)

URL = "https://nebraska.test"
AT = datetime(2026, 12, 23, tzinfo=UTC)
NONE = "<p>No Records were found for your search.</p>"


class Site:
    """A county of (parcel, name cell) pairs, 20 to a page, its pager as the site prints it."""

    def __init__(self, rows: list[tuple[str, str]], **odd: Any) -> None:
        self.rows, self.odd = rows, odd
        self.asked: list[str] = []
        self.term = ""

    def _resp(self, url: str, body: str) -> Response:
        return Response(url, 200, body.encode(), "text/html", AT)

    def get(self, url: str) -> Response:
        assert url.endswith("/search.aspx?county=Scotts%20Bluff")
        form = '<form><input type="text" name="txtName" value="" />'
        form += '<input type="submit" name="btnSubmit1" value="Search" />'
        return self._resp(url, self.odd.get("form", form + "</form>"))

    def post_form(self, url: str, fields: Mapping[str, str]) -> Response:
        first = 1
        if "results.aspx" in url:
            first = int(fields["__EVENTTARGET"].removeprefix("p"))
        else:
            assert fields["btnSubmit3"] == "Search" and "btnSubmit1" not in fields
            self.term = fields["txtName"].partition("&")[0]  # as the site cuts it
            self.asked.append(self.term)
        hits = [r for r in self.rows if self.term in re.sub("<br />", "\n", r[1])]
        if not hits:
            return self._resp(url, NONE)
        head = "".join(f"<td><b>{h}</b></td>" for h in self.odd.get("heads", HEADS))
        lines = "".join(
            f"<tr><td><a href=propdetail.aspx?x==>{p}</a></td><td></td><td>{n}</td>"
            "<td>9 TEST ST TESTVILLE NE 68970</td><td>LOT 1</td></tr>"
            for p, n in hits[20 * (first - 1) : 20 * first]
        )
        pages = (len(hits) + 19) // 20
        block = (first - 1) // 10 * 10
        links = [(n, str(n)) for n in range(block + 1, min(block + 10, pages) + 1) if n != first]
        links += [(block + 11, "...")] if block + 10 < pages else []
        links = ([(block, "...")] if block else []) + links
        pager = "".join(f"<a href=\"javascript:__doPostBack(&#39;p{n}&#39;,&#39;&#39;)\">{x}</a>"
                        for n, x in links)  # fmt: skip
        return self._resp(
            url,
            (
                '<form method="post" action="./results.aspx?tok%3d"><input type="hidden" '
                'name="__VIEWSTATE" value="v" /></form>'
                f"{self.odd.get('count', len(hits)):,} Records Found"
                f'<table id="dtaResults"><tr>{head}</tr>{lines}<tr><td>{pager}</td></tr></table>'
            ),
        )


def _read(site: Site, term: str, limit: int | None = None) -> tuple[list[dict[str, str]], int]:
    found = export_parcels(site, URL, "Scotts Bluff", term, ["TESTVILLE"], limit)
    return list(csv.DictReader(io.StringIO(found.content.decode()))), found.hidden


def _people(n: int, first: str = "JANE") -> list[tuple[str, str]]:
    return [(f"{i:010d}", f"TESTOWNER, {first}<br />{i} TEST ST") for i in range(1, n + 1)]


def test_every_page_of_an_answer_is_read() -> None:
    rows, hidden = _read(Site(_people(253)), ", J")
    assert (len({r["Parcel"] for r in rows}), hidden) == (253, 0)
    assert rows[0] == {
        "Parcel": "0000000001", "Owner": "TESTOWNER, JANE", "Owner 2": "",
        "Mail Street": "1 TEST ST", "Mail Street 2": "", "Site Address": "9 TEST ST",
        "Site City": "TESTVILLE", "Site Zip": "68970"}  # fmt: skip


def test_a_long_answer_is_split_and_its_missing_parcels_counted() -> None:
    rows = [(f"{i:010d}", f"TESTOWNER, J{'AEO'[i % 3]}N<br />1 TEST ST") for i in range(600)]
    site = Site([*rows, ("0000009999", "TESTOWNER, J<br />1 TEST ST")])  # just 'J': in no part
    found, hidden = _read(site, ", J")
    assert (len(found), hidden) == (600, 1)
    assert site.asked[:2] == [", J", ", JA"]


def test_a_long_answer_whose_parts_miss_too_much_is_read_page_by_page(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    odd = [(f"9{i:09d}", "TESTOWNER], J<br />1 TEST ST") for i in range(100)]
    rows, hidden = _read(Site([*_people(390), *odd]), ", J")
    assert (len(rows), hidden) == (490, 0)
    monkeypatch.setattr("equity.adapters.nebraska_assessors.MAX_PAGED", 489)
    with pytest.raises(AssessorSearchError, match="hold 390 of 490 parcels"):
        _read(Site([*_people(390), *odd]), ", J")


def test_a_word_after_the_separator_is_split_by_the_letters_before_it() -> None:
    rows = [(f"{i:010d}", f"TEST {['FARM', 'RANCH', 'CROP'][i % 3]}S, LLC<br />1 TEST ST")
            for i in range(500)]  # fmt: skip
    rows += [(f"8{i:09d}", f"TEST {['OIL', 'WELL', 'FUND'][i % 3]}, LLC") for i in range(120)]
    found, hidden = _read(Site([(p, n.replace("CROPS", "CROP")) for p, n in rows]), ", L")
    assert (len(found), hidden) == (620, 0)


def test_a_company_word_inside_a_longer_one_is_found() -> None:
    names = [f"TEST{'ANR'[i % 3]} INC" for i in range(500)] + ["TESTOWNER, VINCENT"] * 60
    names += ["TESTOWNER, A (INC)"] * 60
    site = Site([(f"{i:010d}", f"{n}<br />1 TEST ST") for i, n in enumerate(names)])
    found, hidden = _read(site, "INC")
    assert (len(found), hidden) == (620, 0)


def test_a_company_word_is_split_by_the_letter_before_it() -> None:
    assert next(parts("LLC", ", ", 0))[0] == "A LLC"
    assert next(parts("N LLC", ", ", 1))[0] == "AN LLC"
    assert next(parts("L P", "/", 0))[0] == "A L P"
    assert next(parts(" CO", "/", 0))[0] == "A CO"
    assert next(parts(" J", " ", 0))[0] == " JA"
    assert next(parts("/J", "/", 0))[0] == "/JA"


@pytest.mark.parametrize(
    ("cell", "owner", "second", "street", "more"),
    [
        ("TESTOWNER, A<br />TESTOWNER, B<br />1 TEST ST", "TESTOWNER, A", "TESTOWNER, B",
         "1 TEST ST", ""),
        ("TEST OF NEBRASKA<br />DEPARTMENT OF TESTS<br />PO BOX 1<br />",
         "TEST OF NEBRASKA DEPARTMENT OF TESTS", "", "PO BOX 1", ""),
        ("4K TESTOWNER LLC<br />C/O TESTAGENT<br />2 TEST ST", "4K TESTOWNER LLC", "",
         "2 TEST ST", "C/O TESTAGENT"),
        ("TESTOWNER, A<br />2 TEST DR<br />UNIT 118", "TESTOWNER, A", "", "2 TEST DR", "UNIT 118"),
        ("TEST CEMETERY", "TEST CEMETERY", "", "", ""),
    ],
)  # fmt: skip
def test_the_name_cell(cell: str, owner: str, second: str, street: str, more: str) -> None:
    got = owner_lines(cell)
    assert (got["Owner"], got["Owner 2"], got["Mail Street"], got["Mail Street 2"]) == (
        owner, second, street, more)  # fmt: skip


def test_no_hits_is_empty_and_anything_else_is_refused() -> None:
    assert _read(Site(_people(3)), ", Q") == ([], 0)
    for odd, message in (
        ({"form": "<form></form>"}, "no owner search form"),
        ({"heads": ["Parcel", "Name", "x", "y", "z"]}, "columns changed"),
        ({"count": 45}, "page 1 of 45 parcels holds 3"),
    ):
        with pytest.raises(AssessorSearchError, match=message):
            _read(Site(_people(3), **odd), ", J")


def test_a_sample_reads_only_the_first_pages() -> None:
    site = Site(_people(900))
    rows, _ = _read(site, ", J", 5)
    assert (len(rows), site.asked) == (5, [", J"])


@pytest.mark.parametrize(
    ("style", "cell", "owner", "second"),
    [
        ("/", "TESTOWNER/ANN R &<br />TESTER/BO<br />1 TEST ST", "TESTOWNER, ANN R", "TESTER, BO"),
        ("/", "TESTOWNER/ANN R & BO I<br />TRUSTEES<br />1 TEST ST",
         "TESTOWNER, ANN R & BO I TRUSTEES", ""),
        ("/ ", "TESTOWNER JR/ ANN R<br />BO TESTER ETAL<br />1 TEST ST", "TESTOWNER JR, ANN R",
         "BO TESTER ETAL"),
        (",", "TESTOWNER,ANN R &<br />BO TESTOWNER  %C TESTAGENT<br />1 TEST ST",
         "TESTOWNER, ANN R & BO TESTOWNER", ""),
        (" ", "TESTOWNER ANN J, BO TESTER, &<br />CY TESTER<br />1 TEST ST",
         "TESTOWNER ANN J, BO TESTER, & CY TESTER", ""),
        (" ", "TESTOWNER ANN J<br />TESTER BO<br />1 TEST ST", "TESTOWNER ANN J", "TESTER BO"),
    ],
)  # fmt: skip
def test_each_county_s_way_of_writing_names(style: str, cell: str, owner: str, second: str) -> None:
    got = owner_lines(cell, style)
    assert (got["Owner"], got["Owner 2"], got["Mail Street"]) == (owner, second, "1 TEST ST")


def test_no_search_holds_an_ampersand() -> None:
    assert not [t for s in STYLES for t in slices(s) if "&" in t]
    assert not [t for d in (0, 1) for n in (", J", "LLC") for ts in parts(n, ", ", d)
                for t in ts if "&" in t]  # fmt: skip


def test_the_slices_follow_the_county_s_style() -> None:
    assert slices("/")[0] == "/A" and "LLC" in slices("/")
    assert (slices(" ")[0], len(slices(" "))) == (" A", 26)
    with pytest.raises(AssessorSearchError, match="is none of"):
        export_parcels(Site([]), URL, "Scotts Bluff", ";J", ["TESTVILLE"], None, ";")
