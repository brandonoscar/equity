"""Salt Lake County's delinquent list: letters, pages, and the count and total it prints."""

from __future__ import annotations

import csv
import io
from collections.abc import Mapping
from datetime import UTC, datetime
from decimal import Decimal

import pytest

from equity.adapters.http import Response
from equity.adapters.salt_lake_tax import HEAD, SaltLakeTaxError, export_letter, partitions, rows

AT = datetime(2026, 12, 23, tzinfo=UTC)
URL = "https://slco.test/current-delinquent/"
FONT = '<td><font color="#333333">{}</font></td>'


def _row(n: int) -> list[str]:
    return [f"{n:014d}", f"TESTOWNER {n} &amp; CO ", "102", "General Tax", "IN BANKRUPTCY",
            "$1,000.00", "$10.00", "$0.00", "$1,010.00", "Y", "C/O TESTOWNER"]  # fmt: skip


class County:
    def __init__(self, count: int, short: int = 0, head: list[str] = HEAD) -> None:
        self.rows, self.short, self.head = [_row(n) for n in range(count)], short, head
        self.state = 0

    def _resp(self, body: str) -> Response:
        return Response(URL, 200, body.encode(), "text/html", AT)

    def _list(self, page: int) -> Response:
        self.state += 1
        shown = self.rows[(page - 1) * 25 : page * 25]
        shown = shown[: len(shown) - self.short]
        total = Decimal(1010) * len(self.rows)
        body = "".join("<tr>\n" + "".join(FONT.format(c) for c in r) + "</tr>" for r in shown)
        return self._resp(
            f'<input type="hidden" name="__VIEWSTATE" id="v" value="s{self.state}" />'
            f"<span>beginning with. There are {len(self.rows):,} records totaling "
            f'<span class="money">${total:,.2f}</span></span><table><tr class="Pager"><td colspan='
            '"11"><table><tr><td>1</td><td>2</td></tr></table></td></tr><tr>'
            + "".join(f"<th><font>{h}</font></th>" for h in self.head) + f"</tr>{body}</table>"
        )  # fmt: skip

    def get(self, url: str) -> Response:
        return self._resp('<input type="hidden" name="__VIEWSTATE" id="v" value="s0" />')

    def post_form(self, url: str, fields: Mapping[str, str]) -> Response:
        assert fields["__VIEWSTATE"] == f"s{self.state}"  # each page posts the last one's state
        if fields["__EVENTTARGET"].endswith("LinkButton17"):
            return self._list(1)
        assert fields["__EVENTTARGET"] == "ctl00$MainContent$GridView1"
        return self._list(int(fields["__EVENTARGUMENT"].removeprefix("Page$")))


def _export(county: County, **params: str) -> list[dict[str, str]]:
    content = export_letter(county, URL, {"letter": "17", **params}).content
    return list(csv.DictReader(io.StringIO(content.decode())))


def test_every_page_of_a_letter_is_read() -> None:
    got = _export(County(60))
    assert len({r["Parcel Number"] for r in got}) == 60
    assert got[0]["Owner Name"] == "TESTOWNER 0 & CO"
    assert (got[0]["Taxes Due"], got[0]["Prior Year Delinquent"]) == ("$1,010.00", "Y")
    assert _export(County(0)) == []
    assert len(_export(County(60), limit="30")) == 30


def test_a_short_page_is_refused() -> None:
    with pytest.raises(SaltLakeTaxError, match="57 rows read, not the 60 rows"):
        _export(County(60, short=1))


def test_changed_columns_and_a_page_without_a_count_are_refused() -> None:
    with pytest.raises(SaltLakeTaxError, match="columns changed"):
        rows("<th>Parcel</th>")
    with pytest.raises(SaltLakeTaxError, match="columns changed"):
        _export(County(3, head=["Parcel Number"]))
    county = County(3)
    county._list = lambda page: county._resp("Server error")  # type: ignore[method-assign]
    with pytest.raises(SaltLakeTaxError, match="no record count"):
        _export(county)


def test_one_partition_per_letter() -> None:
    assert [p["letter"] for p in partitions()] == [str(n) for n in range(1, 28)]
