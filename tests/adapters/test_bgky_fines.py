"""City of Bowling Green KY code-enforcement final orders: the listing table, the per-citation
detail page, and the whole lien pipeline (synthetic, pseudonymized)."""

from __future__ import annotations

import csv
import io
from datetime import UTC, datetime

import pytest

from equity.adapters.base import FetchRequest
from equity.adapters.bgky_fines import BgkyError, citation, export_fines, listing_rows
from equity.adapters.http import Response
from equity.adapters.liens import LIENS_DIR, lien_adapter_for, load_lien_config

AT = datetime(2026, 12, 28, tzinfo=UTC)
BASE = "https://bgky.org/code-enforcement-nuisance-board/final-orders"

# Two citations, one a Final Order with a fine, one Pending with none. Names are pseudonyms.
CITES = {
    "101": {
        "num": "2026-00000101.1",
        "date": "Dec 18, 2026",
        "addr": "9 TEST ST",
        "status": "Final Order",
        "name": "TESTOWNER ANN",
        "amount": "$1,234.50",
    },
    "102": {
        "num": "2026-00000102.3",
        "date": "Dec 22, 2026",
        "addr": "14 SAMPLE AVE",
        "status": "Pending",
        "name": "TESTOWNER BEN",
        "amount": "$0.00",
    },
}


def _listing() -> str:
    rows = "".join(
        f'<tr><td><a href="{BASE}/citation/{cid}">{c["date"]}</a></td>'
        f"<td>{c['num']}</td><td>{c['addr']}</td><td>{c['status']}</td></tr>"
        for cid, c in CITES.items()
    )
    return (
        "<table><tr><th>Date Issued</th><th>Citation Number</th>"
        f"<th>Property Address</th><th>Status</th></tr>{rows}</table>"
    )


def _detail(c: dict[str, str]) -> str:
    return (
        f"<dl><dt>Citation Number:</dt><dd>{c['num']}</dd>"
        f"<dt>Date Issued:</dt><dd>Fri, {c['date']} 8:24 AM</dd>"
        f"<dt>Status:</dt><dd>{c['status']}</dd>"
        f"<dt>Name of Person Cited:</dt><dd>{c['name']}</dd>"
        f"<dt>Total Citation Amount:</dt><dd>{c['amount']}</dd></dl>"
    )


class Site:
    """Serves the final-orders listing and each citation's detail page."""

    def __init__(self) -> None:
        self.opened: list[str] = []

    def get(self, url: str) -> Response:
        if url.rstrip("/") == BASE:
            return Response(url, 200, _listing().encode(), "text/html", AT)
        cid = url.rsplit("/citation/", 1)[1]
        self.opened.append(cid)
        return Response(url, 200, _detail(CITES[cid]).encode(), "text/html", AT)

    def post_form(self, url: str, fields: object) -> Response:  # pragma: no cover - unused
        raise AssertionError("bgky_fines does not post")


def test_listing_rows_parsed() -> None:
    rows = listing_rows(_listing())
    assert [r["citation_number"] for r in rows] == ["2026-00000101.1", "2026-00000102.3"]
    assert rows[0] == {
        "date_issued": "2026-12-18",
        "citation_number": "2026-00000101.1",
        "property_address": "9 TEST ST",
        "status": "Final Order",
        "path": "/code-enforcement-nuisance-board/final-orders/citation/101",
    }


def test_citation_reads_name_and_amount() -> None:
    row = listing_rows(_listing())[0]
    full = citation(_detail(CITES["101"]), row)
    assert full["name"] == "TESTOWNER ANN"
    assert full["amount"] == "1234.50"
    assert full["status"] == "Final Order"


def test_citation_rejects_mismatched_page() -> None:
    row = listing_rows(_listing())[0]
    with pytest.raises(BgkyError, match="asked for citation"):
        citation(_detail(CITES["102"]), row)  # page is a different citation


def test_export_fines_csv() -> None:
    site = Site()
    export = export_fines(site, BASE)
    rows = list(csv.DictReader(io.StringIO(export.content.decode())))
    assert site.opened == ["101", "102"]
    assert rows[0]["name"] == "TESTOWNER ANN" and rows[0]["amount"] == "1234.50"
    assert rows[1]["status"] == "Pending" and rows[1]["amount"] == "0.00"


def test_export_fines_limit() -> None:
    export = export_fines(Site(), BASE, {"limit": "1"})
    assert len(list(csv.DictReader(io.StringIO(export.content.decode())))) == 1


def test_pipeline_makes_lien_debtor_and_creditor() -> None:
    cfg = load_lien_config(LIENS_DIR / "ky.bowling_green.code_fines.yaml")
    adapter = lien_adapter_for(cfg)(client=Site())
    fetched = adapter.fetch(FetchRequest(params={"file": "all"}))
    tables: dict[str, list[dict[str, object]]] = {}
    for nr in adapter.normalize(fetched):
        tables.setdefault(nr.table, []).append(nr.row)
    instruments = {i["instrument_number"]: i for i in tables["instrument"]}
    first = instruments["2026-00000101.1"]
    assert first["doc_type"] == "STATUTORY_LIEN"
    assert first["doc_type_raw"] == "Final Order"
    assert str(first["recorded_on"]) == "2026-12-18"
    assert str(first["principal_amount"]) == "1234.50"
    roles = {(ip["instrument_uid"], ip["role"]) for ip in tables["instrument_party"]}
    uid = first["instrument_uid"]
    assert (uid, "debtor") in roles and (uid, "creditor") in roles
    assert any(p["org_name_norm"] == "CITY OF BOWLING GREEN" for p in tables["party"])
