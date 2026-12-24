"""Minnesota eCRV public search adapter, on synthetic pages (pseudonymized names)."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import UTC, date, datetime
from decimal import Decimal
from urllib.parse import parse_qs

import pytest

from equity.adapters import mn_ecrv as ec
from equity.adapters.base import FetchRequest
from equity.adapters.http import PoliteClient

AT = datetime(2026, 12, 22, 12, tzinfo=UTC)
OVER = "<script>if(true) {\n   $('#maxRecordDiv').modal('show');\n}</script>"
NOT_OVER = "<script>if(false) {\n   $('#maxRecordDiv').modal('show');\n}</script>"


def _row(n: int, sold: str, buyer: str, seller: str, price: str = "$147,000.00") -> str:
    return (f'<tr><td><a href="/openPublicEcrvView?ecrvId={n}&amp;countyFinal=true">{n}</a></td>'
            f"<td>{sold}</td><td>Aitkin</td><td>Hill City</td><td></td><td>{buyer}</td>"
            f"<td>{seller}</td><td>{price}</td></tr>")  # fmt: skip


def _page(rows: list[str], over: bool = False) -> bytes:
    table = "" if over else ('<table id="searchReultTable"><tr><th>eCRV ID</th></tr>'
                             + "".join(rows) + "</table>")  # fmt: skip
    return ((OVER if over else NOT_OVER) + table).encode()


class Site:
    """Answers each post from `answer(county, beg, end)`."""

    def __init__(self, answer):  # type: ignore[no-untyped-def]
        self.answer = answer
        self.posts: list[dict[str, str]] = []
        self.gets: list[str] = []

    def get(self, url: str, headers: Mapping[str, str], timeout: float) -> tuple[int, bytes, str]:
        if url.endswith("/robots.txt"):
            return 404, b"", "text/html"
        self.gets.append(url)
        return 200, b"<form id='searchFormId'></form>", "text/html"

    def post(self, url: str, headers: Mapping[str, str], body: bytes, timeout: float
             ) -> tuple[int, bytes, str]:  # fmt: skip
        assert url == ec.SEARCH
        q = {k: v[0] for k, v in parse_qs(body.decode()).items()}
        self.posts.append(q)
        m, d, y = (int(x) for x in q["begDate"].split("/"))
        beg = date(y, m, d)
        m, d, y = (int(x) for x in q["endDate"].split("/"))
        end = date(y, m, d)
        return 200, self.answer(q["counties"], beg, end), "text/html"


def _adapter(site: Site) -> ec.MnEcrv:
    client = PoliteClient(min_interval_s=0, retries=0, transport=site.get,
                          post_transport=site.post, sleep=lambda _s: None,
                          now=lambda: AT)  # fmt: skip
    return ec.MnEcrv(client=client)


def test_a_month_is_one_post_per_county_after_the_form_page() -> None:
    site = Site(lambda c, b, e: _page([_row(int(c) * 10, "2025-06-06", "TESTOWNER A",
                                            "TESTOWNER B")]))  # fmt: skip
    a = _adapter(site)
    out = list(a.normalize(a.fetch(FetchRequest({"month": "2025-06", "counties": "01,27"}))))
    assert site.gets == [ec.FORM]
    assert [(p["counties"], p["begDate"], p["endDate"], p["countyFinal"]) for p in site.posts] == [
        ("01", "06/01/2025", "06/30/2025", "true"),
        ("27", "06/01/2025", "06/30/2025", "true"),
    ]
    inst = [r.row for r in out if r.table == "instrument"]
    assert [(i["instrument_number"], i["doc_type"], i["recorded_on"], i["consideration"])
            for i in inst] == [("10", "DEED", date(2025, 6, 6), Decimal("147000.00")),
                               ("270", "DEED", date(2025, 6, 6), Decimal("147000.00"))]  # fmt: skip
    assert inst[0]["legal_desc_raw"] == "Jurisdiction Hill City"
    roles = sorted((r.row["role"]) for r in out if r.table == "instrument_party")
    assert roles == ["grantee", "grantee", "grantor", "grantor"]
    counties = {r.row["jurisdiction"] for r in out if r.table == "instrument"}
    assert counties == {"27001", "27053"}


def test_a_range_over_the_maximum_is_halved_until_it_fits() -> None:
    def answer(c: str, b: date, e: date) -> bytes:
        if (e - b).days > 7:
            return _page([], over=True)
        return _page([_row(b.day, b.isoformat(), "TESTOWNER A", "TESTOWNER B")])

    site = Site(answer)
    a = _adapter(site)
    data = a.fetch(FetchRequest({"month": "2025-06", "counties": "27"}))
    spans = [(p["begDate"], p["endDate"]) for p in site.posts]
    assert spans[0] == ("06/01/2025", "06/30/2025")
    assert ("06/01/2025", "06/08/2025") in spans and ("06/24/2025", "06/30/2025") in spans
    out = list(a.normalize(data))
    assert len([r for r in out if r.table == "instrument"]) == 4


def test_a_single_day_over_the_maximum_refuses_the_month() -> None:
    a = _adapter(Site(lambda c, b, e: _page([], over=True)))
    with pytest.raises(ec.OverMaximum):
        a.fetch(FetchRequest({"month": "2025-06", "counties": "27"}))


def test_a_page_without_the_table_raises() -> None:
    a = _adapter(Site(lambda c, b, e: b"<html>maintenance</html>"))
    with pytest.raises(RuntimeError, match="no result table"):
        a.fetch(FetchRequest({"month": "2025-06", "counties": "01"}))


def test_a_county_without_sales_in_the_range_reads_as_empty() -> None:
    none = b'<form></form><div class="tabFromLeft"> <strong>No eCRV found</strong> </div>'
    a = _adapter(Site(lambda c, b, e: none))
    out = list(a.normalize(a.fetch(FetchRequest({"month": "2025-06", "counties": "44"}))))
    assert [r for r in out if r.table == "instrument"] == []


def test_county_numbers_map_to_fips_and_months_wait_for_the_lag() -> None:
    assert (ec.county_fips(1), ec.county_fips(27), ec.county_fips(87)) == ("27001", "27053",
                                                                          "27173")  # fmt: skip
    with pytest.raises(ValueError, match="no Minnesota county"):
        ec.county_fips(88)
    months = [p["month"] for p in ec.month_partitions(date(2025, 3, 20), date(2024, 12, 1))]
    assert months == ["2024-12", "2025-01"]
