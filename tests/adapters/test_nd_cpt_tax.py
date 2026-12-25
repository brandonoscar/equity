"""North Dakota county tax search by Counties Providing Technology: made-up pages in its layout."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import UTC, datetime

import pytest

from equity.adapters.http import Response
from equity.adapters.nd_cpt_tax import NdCptError, delinquent, owner, parcel_numbers, unpaid

HEAD = ("Year", "Net Tax", "DIS/PN/IN", "Special Asmt", "Special Asmt Penalty", "Advertising",
        "Total Due")  # fmt: skip


def _row(*cells: str) -> str:
    return "<tr>" + "".join(f"<td>{c}</td>" for c in cells) + "</tr>"


def _unpaid(*rows: str) -> str:
    return f"<td>Unpaid Taxes</td><table>{_row(*HEAD)}{''.join(rows)}</table>"


NEW = _row("2026", "99.25", "-4.96", "0.00", "0.00", "0.00", "94.29")
OLD = _row("2025", "128.58", "11.57", "70.00", "2.50", "0.00", "212.65")
OLDER = _row("2024", "1,000.00", "150.00", "0.00", "0.00", "10.00", "1,160.00")
OWNER = """<td class="STitle">Taxpayer #1</td></tr>
 <td width="240" class="rText"> TESTOWNER ONE &<br>
 TESTOWNER TWO<br> 12 TEST ST<br> TESTVILLE ND 58000-1234<br> <tr valign="top">
 <td class="STitle">MP #2&nbsp;Re/Mh: <font class="oText">{kind}</font></td>
 <td class="STitle">Property Address</td></tr><tr><td class="rText"> 14 TEST AVE</td>"""


def test_only_years_past_their_last_due_date_are_read() -> None:
    page = _unpaid(NEW, _row("As of"), OLD, OLDER, _row("12/31/2026"), _row("Total Due", "1.00"))
    assert unpaid(page) == {
        "past_due": "1372.65", "net_tax": "1128.58", "penalty_interest": "161.57",
        "special_assessment": "72.50", "advertising": "10.00", "tax_years": "2024 2025",
        "as_of": "2026-12-31"}  # fmt: skip
    # the bill just printed is not a debt, nor is last year's before 15 October
    assert unpaid(_unpaid(NEW, _row("As of", "12/31/2026"))) is None
    assert unpaid(_unpaid(OLD, _row("As of 9/30/2026"))) is None
    assert unpaid(_unpaid(_row("No Unpaid"))) is None
    for bad in ("<html></html>", _unpaid(NEW), _unpaid(_row("Paid?")), "Unpaid Taxes<td>Year</td>"):
        with pytest.raises(NdCptError):
            unpaid(bad)


def test_owner_lines() -> None:
    assert owner(OWNER.format(kind="REAL ESTATE")) == {
        "owner": "TESTOWNER ONE & TESTOWNER TWO", "mail_street": "12 TEST ST",
        "mail_city": "TESTVILLE", "mail_state": "ND", "mail_zip": "58000", "kind": "REAL ESTATE",
        "site_address": "14 TEST AVE"}  # fmt: skip
    with pytest.raises(NdCptError):
        owner("<html></html>")


class _Site:
    """Two parcels under '0' (one owes 2025), a mobile home under '9' that owes too."""

    def __init__(self) -> None:
        self.asked: list[str] = []

    def _answer(self, url: str, body: str) -> Response:
        return Response(url, 200, body.encode("cp1252"), "text/html", datetime.now(UTC))

    def post_form(self, url: str, fields: Mapping[str, str]) -> Response:
        pids = {"0*": ("01-1", "02-2"), "9*": ("99-9",)}.get(fields["ParcelNo"], ())
        return self._answer(url, "".join(f"<a href='Parcel.asp?pid={p}&tid=0'>" for p in pids))

    def get(self, url: str, params: Mapping[str, str] | None = None) -> Response:
        assert params is not None
        self.asked.append(f"{params['pid']}/{params['tid']}")
        if params["tid"] == "4":
            late = params["pid"] != "02-2"
            return self._answer(url, _unpaid(OLD if late else NEW, _row("As of", "12/31/2026")))
        kind = "MOBILE HOME" if params["pid"] == "99-9" else "REAL ESTATE"
        return self._answer(url, OWNER.format(kind=kind))


def test_delinquent_parcels() -> None:
    site = _Site()
    numbers = parcel_numbers(site, "http://x/tax", "02")
    assert numbers == ["01-1", "02-2", "99-9"]
    rows = delinquent(site, "http://x/tax", "02", numbers)
    assert [(r["parcel"], r["land_parcel"], r["past_due"]) for r in rows] == [
        ("01-1", "01-1", "212.65"), ("99-9", "", "212.65")]  # fmt: skip
    assert "02-2/0" not in site.asked  # the owner page is opened only for a debt
