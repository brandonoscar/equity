"""Wayne County PA tax claim sale lists. Offline, invented names."""

from __future__ import annotations

from collections import Counter
from pathlib import Path

import pytest

from equity.adapters import wayne_sale_lists as w
from equity.adapters.base import FetchRequest
from equity.adapters.http import PoliteClient
from equity.adapters.registry import by_source_id

HOST = "https://taxservices.waynecountypa.gov"
ROWS = (
    ("01-0-0040-0001", "2016-0016", "000001", "TESTOWNER ANN &amp; BOB", "$549.00"),
    ("07-0-0227-0031.    -L0031", "1996-0051", "000002", "TESTOWNER CAL", "&nbsp;"),
)


def _table(rows: tuple[tuple[str, ...], ...]) -> str:
    body = "".join(
        f'<tr id="gvRepositorySaleList_DXDataRow{n}">'
        + "".join(f'<td class="x">{c}</td>' for c in r) + "</tr>"
        for n, r in enumerate(rows)
    )  # fmt: skip
    return f'<table id="gvRepositorySaleList_DXMainTable"><tbody>{body}</tbody></table>'


def _page(count: int) -> bytes:
    return (
        f"{_table(ROWS[:1])}<div>Page 1 of 1 ({count} items)</div>"
        "<script>x({'stateObject':{'selection':'','callbackState':'AbC+/='},"
        "'routes':{'0':'/SaleLists/RepositorySaleListPartial'}});</script>"
    ).encode()


def _client(count: int, sent: list[tuple[str, bytes]]) -> PoliteClient:
    def get(url: str, headers: object, timeout: float) -> tuple[int, bytes, str]:
        return (404, b"", "") if url.endswith("robots.txt") else (200, _page(count), "text/html")

    def post(url: str, headers: object, body: bytes, timeout: float) -> tuple[int, bytes, str]:
        sent.append((url, body))
        html = _table(ROWS).replace("'", "\\'")
        return 200, f"/*DX*/({{'id':0,'result':{{'html':'{html}'}}}})".encode(), "text/plain"

    return PoliteClient(transport=get, post_transport=post, sleep=lambda s: None)


def test_reads_every_row_in_one_callback() -> None:
    sent: list[tuple[str, bytes]] = []
    adapter = by_source_id("pa.wayne.repository_list")(_client(2, sent))
    fetched = adapter.fetch(FetchRequest({"list": "all"}))
    rows = list(adapter.normalize(fetched))
    assert [u for u, _ in sent] == [f"{HOST}/SaleLists/RepositorySaleListPartial"]
    assert b"PAGERONCLICK5%7CPSP-1" in sent[0][1]
    tables = Counter(r.table for r in rows)
    assert tables["instrument"] == tables["tax_sale_event"] == 2
    parcels = {r.row["parcel_uid"] for r in rows if r.table == "instrument_parcel"}
    assert parcels == {"42127-01-0-0040-0001", "42127-07-0-0227-0031.-L0031"}
    assert all(r.row["principal_amount"] is None for r in rows if r.table == "instrument")


def test_a_short_read_fails() -> None:
    adapter = by_source_id("pa.wayne.repository_list")(_client(3, []))
    with pytest.raises(w.SiteChanged, match="read 2 of 3 rows"):
        adapter.fetch(FetchRequest({"list": "all"}))


def test_a_page_without_the_grid_fails() -> None:
    with pytest.raises(w.SiteChanged):
        w.grid_request("<html>There are currently no properties.</html>")


def test_fixture_names_are_invented() -> None:
    for list_name, (source_id, *_) in w.LISTS.items():
        for f in (Path(__file__).parents[1] / "fixtures" / "adapters" / source_id).glob("*.json"):
            assert "TESTOWNER" in f.read_text(encoding="utf-8"), list_name
