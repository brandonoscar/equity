"""TaxSifter Sales Search: the disclaimer, WebForms paging, checks, and what is never kept."""

from __future__ import annotations

import html
import re
from collections.abc import Mapping
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

import pytest

from equity.adapters.base import FetchRequest
from equity.adapters.http import Response
from equity.adapters.registry import by_source_id
from equity.adapters.taxsifter import (
    HEADS,
    TaxSifterError,
    export_sales,
    form_fields,
    sales_rows,
)

AT = datetime(2026, 12, 23, tzinfo=UTC)
BOX = "ctl00$cphContent$"
FORM = f"""<input type="hidden" name="__VIEWSTATE" value="a&amp;b" />
<input name="{BOX}txtdateFrom" type="text" /><input name="{BOX}txtdateTo" type="text" />
<select name="{BOX}ddlSliceType"><option value="1">x</option>
<option selected="selected" value="0">y</option></select>
<select name="{BOX}ddlStyle"></select>
<select size="4" name="{BOX}lbxCodes" multiple="multiple"><option value="7">z</option></select>
<input type="submit" name="{BOX}searchbutton" value="Search" />"""
Sale = tuple[str, str, str, str, str]  # parcel, date, document, situs, price


def _table(sales: list[Sale]) -> str:
    head = "".join(f"<th>{h}</th>" for h in HEADS)
    rows = "<tr><td colspan='8'>Multiple Parcels in Sale</td></tr>"
    for parcel, day, doc, situs, price in sales:
        cells = (f"<a href='x'>{parcel}</a>", day, doc, "TESTOWNER A", html.escape(situs),
                 "11 - Residential", "0.46000", price)  # fmt: skip
        rows += "<tr>" + "".join(f"<td>{c}</td>" for c in cells) + "</tr>"
    return f'<table cellspacing="0" class="dataGrid"><tr>{head}</tr>{rows}</table>'


class Site:
    """A TaxSifter site holding `sales`; `count` overrides the number it says it found."""

    def __init__(self, sales: list[Sale], count: int | None = None, stuck: bool = False) -> None:
        self.sales, self.count, self.stuck = sales, count, stuck
        self.agreed = False
        self.posts: list[dict[str, str]] = []

    def _resp(self, url: str, body: str) -> Response:
        return Response(url, 200, body.encode(), "text/html", AT)

    def get(self, url: str) -> Response:
        if url.endswith("SalesSearch.aspx"):
            return self._resp(url, FORM)
        button = "" if self.agreed else f'<input type="submit" name="{BOX}btnAgree" />'
        return self._resp(url, f"<title>TaxSifter</title>{button}")

    def post_form(self, url: str, fields: Mapping[str, str]) -> Response:
        if url.endswith("Disclaimer.aspx"):
            assert not self.agreed
            assert fields[BOX + "btnAgree"] == "I Agree"
            self.agreed = True
            return self._resp(url, "")
        self.posts.append(dict(fields))
        page = 1 if BOX + "searchbutton" in fields else len(self.posts)
        if self.stuck:
            page = 1
        found = len(self.sales) if self.count is None else self.count
        links = "".join(
            f"<div{' class=' + chr(34) + 'selected' + chr(34) if n == page else ''}>\n"
            f'<a id="cphContent_lbNumberedLink{i}" href="x">{n}</a></div>'
            for i, n in enumerate((page, page + 1), start=1)
        )
        shown = self.sales[50 * (page - 1) : 50 * page]
        body = f'{FORM}{links}<div class="resultCount"> {found} records found. </div>'
        return self._resp(url, body + (_table(shown) if shown else ""))


def _sales(n: int) -> list[Sale]:
    return [(f"{i:06d}", "11/30/2026", f"SWD {i + 1}", "13 PINE ST", "$1,000") for i in range(n)]


def _export(site: Site) -> list[str]:
    got = export_sales(site, "https://x.test/", date(2026, 11, 1), date(2026, 12, 1))
    return got.content.decode().splitlines()


def test_the_form_is_sent_as_a_browser_sends_it() -> None:
    fields = form_fields(FORM)
    assert fields["__VIEWSTATE"] == "a&b"
    assert fields[BOX + "ddlSliceType"] == "0"
    # The server answers an error page to a value for an empty drop-down.
    assert not {BOX + "ddlStyle", BOX + "lbxCodes", BOX + "searchbutton"} & set(fields)


def test_every_page_is_read_and_the_disclaimer_is_agreed_to_once() -> None:
    site = Site(_sales(120))
    assert len(_export(site)) == 1 + 120
    assert site.posts[0][BOX + "txtdateFrom"] == "11/1/2026"
    assert [p.get("__EVENTTARGET") for p in site.posts[1:]] == [BOX + "lbNumberedLink2"] * 2
    site.posts.clear()
    assert len(_export(site)) == 1 + 120  # the second search of a session sees no disclaimer


def test_nothing_is_loaded_when_the_answer_does_not_add_up() -> None:
    assert _export(Site([])) == []
    for site, message in (
        (Site(_sales(20), count=21), "hold 20 sales, the search found 21"),
        (Site(_sales(20), count=70), "page 1 of 2 is not full"),
        (Site(_sales(60), stuck=True), "asked for page 2, got 1"),
        (Site([("1", "10/30/2026", "5", "", "$0")]), "outside the dates"),
    ):
        with pytest.raises(TaxSifterError, match=message):
            _export(site)
    with pytest.raises(TaxSifterError, match="columns changed"):
        sales_rows(_table([]).replace("Situs", "Buyer"))


def test_names_are_never_kept() -> None:
    page = _table([("1", "11/30/2026", "9", "TESTOWNER B ET UX, 1/3", "$0"),
                   ("2", "11/30/2026", "9", "13 PINE ST, REPUBLIC 99166", "$0"),
                   ("3", "11/30/2026", "9", "109 3RD ST", "$0")])  # fmt: skip
    rows = sales_rows(page)
    assert "TESTOWNER" not in str(rows)  # nor a name in the address column
    assert [(r["Street"], r["City"], r["Zip"]) for r in rows] == [
        ("", "", ""), ("13 PINE ST", "REPUBLIC", "99166"), ("109 3RD ST", "", "")]  # fmt: skip


def test_document_kinds_and_numbers() -> None:
    cells = ("SWD 303812", "3286407", "2026-11300019", "MH119433", "DEATH CERT", "")
    rows = sales_rows(_table([("7", "11/30/2026", c, "", "$0") for c in cells]))
    assert [(r["Document Type"], r["Document Number"]) for r in rows] == [
        ("SWD", "303812"), ("", "3286407"), ("", "2026-11300019"), ("", "MH119433"),
        ("DEATH CERT", ""), ("", "")]  # fmt: skip
    assert [r["Unnumbered Parcel"] for r in rows] == ["", "", "", "", "7", "7"]


def _normalized(source_id: str, sales: list[Sale]) -> dict[str, list[dict[str, Any]]]:
    a = by_source_id(source_id)(Site(sales))  # type: ignore[call-arg]
    out: dict[str, list[dict[str, Any]]] = {}
    params = {"from": "2026-01-01", "to": "2027-01-01"}
    for r in a.normalize(a.fetch(FetchRequest(params))):
        out.setdefault(r.table, []).append(dict(r.row))
    return out


def test_a_sale_of_several_parcels_is_one_instrument_with_one_price() -> None:
    rows = _normalized("wa.lincoln.property_sales", [
        ("001", "11/30/2026", "504295", "", "$392,000"),
        ("002", "11/30/2026", "504295", "", "$392,000"),
        ("003", "11/29/2026", "", "", "$0"), ("004", "11/29/2026", "", "", "$0"),
        ("005", "11/28/2026", "DEATH CERT", "", "$0"),
    ])  # fmt: skip
    sale = next(i for i in rows["instrument"] if i["instrument_number"] == "504295")
    assert (Decimal(sale["consideration"]), sale["doc_type"]) == (Decimal(392000), "DEED")
    lots = [p["parcel_uid"] for p in rows["instrument_parcel"]
            if p["instrument_uid"] == sale["instrument_uid"]]  # fmt: skip
    assert sorted(lots) == ["53043-001", "53043-002"]
    assert len(rows["instrument"]) == 4  # two sales with no number stay two
    assert [i["doc_type"] for i in rows["instrument"] if i["doc_type_raw"] == "DEATH CERT"] == [
        "OTHER"]  # fmt: skip
    assert "party" not in rows
    assert re.match(r"53043-", rows["instrument_parcel"][0]["parcel_uid"])
