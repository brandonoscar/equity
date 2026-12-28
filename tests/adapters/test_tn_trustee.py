"""Tennessee Trustee search: splitting cut answers, which bills are late, and the tax card."""

from __future__ import annotations

import csv
import io
from collections.abc import Mapping
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

import pytest

from equity.adapters.base import FetchRequest
from equity.adapters.http import Response
from equity.adapters.registry import by_source_id
from equity.adapters.tn_trustee import TrusteeError, export_unpaid, is_late, parcel_id

AT = datetime(2026, 12, 23, tzinfo=UTC)
URL = "https://trustee.test"
HEADS = ("Owner/Co-Owner", "Property Address", "Receipt Number", "Receipt Year", "Control Map",
         "Group", "Parcel", "Sl", "Subdivision", "Lot", "Amount Due", "Status")  # fmt: skip


def _bill(n: int, map_no: str, owner: str, year: int = 2026, **more: Any) -> dict[str, Any]:
    return {"id": n, "map": map_no, "owner": owner, "year": year, "status": "Unpaid", **more}


class Site:
    """A trustee site holding `bills`; an answer holds the 500 newest."""

    def __init__(self, bills: list[dict[str, Any]], **odd: Any) -> None:
        self.bills, self.odd = bills, odd
        self.asked: list[tuple[str, str]] = []
        self.opened: list[int] = []

    def _resp(self, url: str, body: str) -> Response:
        return Response(url, 200, body.encode(), "text/html", AT)

    def get(self, url: str) -> Response:
        if "index.php" in url:
            box = '<input type="hidden" name="search[86:>:0]" value="use" />'
            form = f'<form action="search.php">{box}</form>'
            return self._resp(url, self.odd.get("form", form))
        bill = next(b for b in self.bills if b["id"] == int(url.split("=")[1]))
        self.opened.append(bill["id"])
        if bill.get("broken"):
            return Response(url, 500, b"<title>Error</title>", "text/html", AT)
        pairs = {
            "Receipt Year:": bill["year"],
            "Receipt Number:": self.odd.get("receipt", bill["id"]),
            "Property ID:": bill.get("pid", f"{bill['map']}  B   00206   000"),
            "County #:": "56",
            "Owner:": bill["owner"],
            "Co-Owner/Agent:": bill.get("co", ""),
            "Owner's Address:": "9 TEST ST",
        }
        rows = "".join(f"<tr><td>{k}</td><td>{v}</td></tr>" for k, v in pairs.items())
        rows += '<tr><td colspan="2">LAFAYETTE, TN</td></tr><tr><td colspan="2">370830000</td></tr>'
        rows += "<tr><th>Property Class</th></tr><tr><td>Type:</td><td>Residential</td></tr>"
        rows += "<tr><td>Assessed Value:</td><td>$5,647.00</td></tr>"
        return self._resp(url, f"<table>{rows}</table>")

    def post_form(self, url: str, fields: Mapping[str, str]) -> Response:
        assert fields["showAll"] == "on"
        end, start = fields["search[6]"], fields["search[15]"]
        self.asked.append((end, start))
        named = [b for b in self.bills if b["owner"].upper().startswith(start)]
        hits = [b for b in named if b["map"].upper().endswith(end)]
        hits = sorted(hits, key=lambda b: -b["year"])[: self.odd.get("cap", 500)]
        rows = "".join(
            f"<tr><td>{b['owner']}</td><td>9 TEST ST</td><!--<td>x</td>--><td>{b['id']}</td>"
            f"<td>{b['year']}</td><td>{b['map']}</td><td>B</td><td>2.06</td><td></td><td></td>"
            f"<td></td><td>$1,042.50</td><td>{b['status']}</td>"
            f'<td><img data-open-card="{b["id"]}" /></td></tr>'
            for b in hits
        )
        head = "".join(f"<th>{h}</th>" for h in HEADS)
        note = "Property tax information last updated: December 21, 2026"
        body = f"<tr>{head}</tr><tbody>{rows}</tbody>" if hits else "<p>No Results Found</p>"
        return self._resp(url, f"<p>{note}</p><table>{self.odd.get('page', body)}</table>")


def _export(site: Site, ends: str = "0", **more: str) -> list[dict[str, str]]:
    found = export_unpaid(site, URL, {"entity": "TEST", "ends": ends, **more})
    return list(csv.DictReader(io.StringIO(found.content.decode())))


def test_a_cut_answer_is_split_by_map_then_by_owner() -> None:
    bills = [_bill(i, "010", f"{'AB'[i % 2]}{i}") for i in range(1, 901)]
    bills += [_bill(1000, "010", "BZ", 2020), _bill(1001, "120", "TESTOWNER", 2019)]
    site = Site(bills)
    assert [r["Bill"] for r in _export(site)] == ["2019-1001", "2020-1000"]
    assert site.asked[0] == ("0", "")
    assert ("010", "B") in site.asked
    assert ("120", "A") not in site.asked  # that map came back whole
    assert site.opened == [1001, 1000]


def test_searches_the_site_cannot_answer_are_not_sent() -> None:
    bills = [_bill(i, "010", f"S{'ABC'[i % 3]} TEST", 2025) for i in range(1, 700)]
    site = Site([*bills, _bill(900, "01o", "TESTOWNER A", 2025)])
    found = export_unpaid(site, URL, {"entity": "TEST", "ends": "0O"})
    assert (len(found.content.splitlines()), found.hidden) == (701, 0)  # '01o' is map 01O
    assert not [o for _, o in site.asked if set(o) & set(" ',")]


def test_only_unpaid_bills_past_march_1_are_kept() -> None:
    site = Site([
        _bill(1, "010", "TESTOWNER A", 2026),
        _bill(2, "010", "TESTOWNER A", 2025),
        _bill(3, "010", "TESTOWNER A", 2025, status="PENDING"),
        _bill(4, "010", "TESTOWNER A", 2010, status="DISMISSED"),
    ])  # fmt: skip
    (row,) = _export(site)
    assert (row["Bill"], row["Amount Due"], row["As Of"]) == ("2025-2", "1042.50", "2026-12-21")
    assert row["Lien Date"] == "2025-01-01"
    assert [is_late("2025", d) for d in (date(2026, 2, 28), date(2026, 3, 1))] == [False, True]


@pytest.mark.parametrize(
    ("co", "owner", "street"),
    [
        ("TESTOWNER B", "TESTOWNER A | TESTOWNER B", "9 TEST ST"),
        ("&amp; WIFE B", "TESTOWNER A & WIFE B", "9 TEST ST"),
        ("Inc", "TESTOWNER A Inc", "9 TEST ST"),
        ("C/O TESTOWNER C", "TESTOWNER A", "C/O TESTOWNER C, 9 TEST ST"),
        ("", "TESTOWNER A", "9 TEST ST"),
    ],
)
def test_the_tax_card(co: str, owner: str, street: str) -> None:
    (row,) = _export(Site([_bill(2, "010J", "TESTOWNER A", 2025, co=co)]), "J")
    assert (row["Owner"], row["Mail Street"]) == (owner, street)
    assert (row["Mail City"], row["Mail State"], row["Mail Zip"]) == ("LAFAYETTE", "TN", "37083")
    assert (row["Parcel Id"], row["Property Class"]) == ("056010JB00206", "Residential")
    assert row["Assessed Value"] == "5647.00"


@pytest.mark.parametrize(
    ("property_id", "gislink"),
    [
        ("050 00704 000", "05605000704"),
        ("050J B 00206 000", "056050JB00206"),
        ("050 04011P 000", ""),  # a business's equipment
        ("047A E 00700 231", ""),  # a special interest
    ],
)
def test_parcel_ids(property_id: str, gislink: str) -> None:
    assert parcel_id("56", property_id) == gislink


@pytest.mark.parametrize(
    ("odd", "message"),
    [
        ({"form": "<p>closed</p>"}, "no search form"),
        ({"page": "<tr><td>captcha</td></tr>"}, "CAPTCHA"),
        ({"page": "<tr><th>Owner</th></tr>"}, "not a search answer"),
        ({"receipt": "99"}, "is not receipt 2 of 2025"),
    ],
)
def test_an_answer_that_is_not_the_search_is_refused(odd: dict[str, Any], message: str) -> None:
    with pytest.raises(TrusteeError, match=message):
        _export(Site([_bill(2, "010", "TESTOWNER A", 2025)], **odd))


def test_an_unknown_status_is_refused() -> None:
    with pytest.raises(TrusteeError, match="status 'Partial'"):
        _export(Site([_bill(2, "010", "TESTOWNER A", 2025, status="Partial")]))


def test_bills_that_show_only_in_cut_answers_are_counted_or_refused() -> None:
    def hidden(n: int, year: int) -> int:
        bills = [_bill(i, "010", f"A{i}", 2024) for i in range(1, 600)]
        # a name no split asks for
        bills += [_bill(2000 + i, "010", "~X", year) for i in range(n)]
        return export_unpaid(Site(bills), URL, {"entity": "TEST", "ends": "0"}).hidden

    assert hidden(1, 2025) == 1
    assert hidden(9, 2027) == 0  # not late yet: people pay these while we read
    with pytest.raises(TrusteeError, match="9 of 608 late bills show only in answers that were"):
        hidden(9, 2025)
    with pytest.raises(TrusteeError, match="40 of 639 bills show only in answers that were cut"):
        hidden(40, 2027)


def test_a_bill_whose_page_fails_is_kept_from_the_list_without_a_parcel() -> None:
    good = [_bill(i, "010", "TESTOWNER A", 2025) for i in range(1, 4)]
    broken = [
        _bill(11, "010", "TESTOWNER B / TESTOWNER C", 2016, broken=True),
        _bill(12, "010", "TESTOWNER D / C/O TESTAGENT", 2017, broken=True),
        _bill(13, "010", "TESTOWNER E / LLC", 2018, broken=True),
    ]
    rows = {r["Receipt"]: r for r in _export(Site([*good, *broken]))}
    assert [rows[n]["Owner"] for n in ("11", "12", "13")] == [
        "TESTOWNER B | TESTOWNER C", "TESTOWNER D", "TESTOWNER E LLC"]  # fmt: skip
    assert (rows["12"]["Mail Street"], rows["12"]["Amount Due"]) == ("C/O TESTAGENT", "1042.50")
    assert [bool(rows[n]["Parcel Id"]) for n in ("1", "11")] == [True, False]
    with pytest.raises(TrusteeError, match="HTTP 500 for 3 of 4 tax cards"):
        _export(Site([good[0], *broken]))


def test_a_county_config_loads_the_bills() -> None:
    adapter: Any = by_source_id("tn.macon.delinquent_taxes")(  # type: ignore[call-arg]
        Site([_bill(2, "010J", "TESTOWNER A", 2025), _bill(3, "010", "T", 2024, pid="010 1P 000")])
    )
    ends = [p["ends"] for p in adapter.partitions()]
    assert "".join(ends) == "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    assert [p["ends"] for p in adapter.split_partition({"ends": "A-Z"})] == ends[10:]
    assert adapter.split_partition({"ends": "AB"}) == [{"ends": "A"}, {"ends": "B"}]
    assert adapter.split_partition({"ends": "7"}) == [{"ends": "7"}]
    fetched = adapter.fetch(FetchRequest({"ends": "0A-Z"}))
    rows = [(r.table, dict(r.row)) for r in adapter.normalize(fetched)]
    liens = [r for t, r in rows if t == "instrument"]
    assert [(r["recorded_on"], r["principal_amount"]) for r in liens] == [
        (date(2024, 1, 1), Decimal("1042.50")),
        (date(2025, 1, 1), Decimal("1042.50")),
    ]
    assert [r["parcel_uid"] for t, r in rows if t == "instrument_parcel"] == ["47111-056010JB00206"]
