"""Tyler EagleWeb treasurer sites: the walk over account numbers, the balances, the late years."""

from __future__ import annotations

import csv
import io
import re
import urllib.parse
from collections.abc import Mapping
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

import pytest

from equity.adapters.eagle_treasurer import (
    CLEAR,
    SUMMARY,
    EagleTreasurerError,
    Site,
    balances,
    debt,
    details,
    export_overdue,
    late,
)
from equity.adapters.http import Response

AT = datetime(2026, 12, 23, tzinfo=UTC)
TODAY = date(2026, 12, 23)
URL = "https://eagle.test/treasurer"
GUEST = '<input type="hidden" name="guest" value="true"/>'


def _tx(years: Mapping[int, tuple[str, ...]], head: Any = SUMMARY) -> str:
    body = "".join(
        "<tr><td>" + "</td><td style='text-align: right'>".join([str(y), *a]) + "</td></tr>"
        for y, a in years.items()
    )
    cells = "".join(f"<th>{h}</th>" for h in head)
    return (
        "<h1>Tax Account</h1><h2>Summary</h2><table class='account'><thead><tr>"
        f"{cells}</tr></thead><tbody>{body}</tbody></table><h2>Transaction Details</h2>"
        "<table class='account stripe'><tbody><tr><td>2025</td></tr></tbody></table>"
    )


def _owes(year: int, tax: str, lien: str = "0.00") -> dict[int, tuple[str, ...]]:
    total = str(Decimal(tax.replace(",", "")) + Decimal(lien))
    return {year: (f"${tax}", "$0.00", "$0.00", "$0.00", f"${lien}", "$0.00", f"${total}")}


def _summary(account: str) -> str:
    row = (
        "<div class='hasLabel'><div class='label thead-label d-table-cell p-5' valign='top'>{}"
        "</div><fieldset class='x'><legend></legend><div class='label' valign='top' >{}</div>"
        "</fieldset></div>\n"
    )
    return "<h1>Tax Account</h1>" + "".join(
        row.format(k, v)
        for k, v in {
            "Account&nbsp;Id": account,
            "Parcel&nbsp;Number": "0900522111",
            "Owners": "TESTOWNER A &amp;<br>TESTOWNER B",
            "Address": "C/O TESTOWNER C<br>PO BOX 9 <br>TESTVILLE , KY 413011234",
            "Situs&nbsp;Address": "9 TEST RD",
            "Legal": "E½ LOT 8",
        }.items()
    )


class Eagle:
    """A treasurer's site: `accounts` is account number -> its unpaid years."""

    def __init__(self, accounts: Mapping[str, dict[int, tuple[str, ...]]], **odd: Any) -> None:
        self.accounts, self.odd = accounts, odd
        self.found: list[str] = []
        self.opened: list[str] = []
        self.searches: list[str] = []

    def _resp(self, url: str, body: str) -> Response:
        return Response(url, 200, body.encode("cp1252"), "text/html", AT)

    def _balance(self, account: str) -> Decimal:
        years = self.accounts[account].values()
        return sum((Decimal(a[-1].replace("$", "")) for a in years), Decimal(0))

    def _results(self, rows: list[str]) -> str:
        if not self.found:
            return "No accounts found, please refine your search Nothing found to display."
        n = "One item" if len(self.found) == 1 else f"{min(len(self.found), 1000):,} items"
        ranks = self.odd.get("ranks", "<option value='Balance' >Balance</option>")
        return (
            f'{ranks}<a href="x?searchId=4">y</a><span class="pagebanner">{n} found, x</span>'
            + "".join(f"<a href='account.jsp?account={urllib.parse.quote(r)}'>x</a>" for r in rows)
        )

    def post_form(self, url: str, fields: Mapping[str, str]) -> Response:
        if url.endswith("loginPOST.jsp"):
            assert fields == {"submit": "Login", "guest": "true"}
            return self._resp(url, self.odd.get("form", (
                '<form name="docSearch"><input name="AccountId"/><input name="TaxAParcelID"/>'
                '<select name="TaxAOwnerIDSearchType"></select></form>')))  # fmt: skip
        assert set(fields) == {"AccountId", "TaxAParcelID", "TaxAOwnerIDSearchType"}
        want = fields["AccountId"]
        self.searches.append(want)
        exact = re.compile(re.escape(want).replace(r"\*", ".*"))
        self.found = [a for a in self.accounts if exact.fullmatch(a)]
        return self._resp(url, self._results(self.found[:20]))

    def get(self, url: str) -> Response:
        query = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(url).query))
        if url.endswith("login.jsp"):
            return self._resp(url, self.odd.get("login", GUEST))
        if "searchResults" in url:
            assert (query["searchId"], query["sort"], query["dir"]) == ("4", "Balance", "dsc")
            rows = sorted(self.found[:1000], key=self._balance, reverse=True)
            at = int(query["page"])
            short = int(self.odd.get("short", 0))
            return self._resp(url, self._results(rows[(at - 1) * 20 : at * 20 - short]))
        if query.get("action") == "tx":
            self.opened.append(query["account"])
            return self._resp(url, _tx(self.accounts[query["account"]]))
        return self._resp(url, _summary(self.odd.get("answers", query["account"])))


def _export(site: Eagle, prefixes: tuple[str, ...] = ("R",), **params: str) -> list[dict[str, str]]:
    content = export_overdue(site, URL, params, prefixes, "CO", TODAY).content
    return list(csv.DictReader(io.StringIO(content.decode())))


CLEAN: dict[int, tuple[str, ...]] = {2025: ("$0.00",) * 7}


def test_a_full_search_is_split_by_the_next_digit() -> None:
    accounts = {f"R{n:04d}": CLEAN for n in range(1500)} | {"R1": CLEAN, "RX7": CLEAN, "M2": CLEAN}
    site = Site(Eagle(accounts), URL)
    leaves = [p for start in ("M", "R") for p in site.leaves(start)]
    assert leaves == ["M*", "R00*", "R01*", "R02*", "R03*", "R04*", "R05*", "R06*", "R07*", "R08*",
                      "R09*", "R1*", "RX*"]  # fmt: skip


def test_only_the_accounts_that_owe_are_opened() -> None:
    accounts = {f"R{n:03d}": CLEAN for n in range(100)}
    accounts |= {"R050": _owes(2025, "70.00"), "R099": _owes(2024, "10.00", lien="500.00")}
    site = Eagle(accounts)
    rows = _export(site)
    assert [(r["Account"], r["Past Due"]) for r in rows] == [("R099", "510.00"), ("R050", "70.00")]
    assert len(site.opened) == 2 + CLEAR
    assert (rows[0]["Lien Due"], rows[0]["Tax Years"]) == ("500.00", "2024")
    assert rows[0]["Legal"] == "E½ LOT 8"  # sent in Windows-1252


def test_slices_share_out_the_prefixes() -> None:
    accounts = {f"{c}{n}": _owes(2025, "5.00") for c in "MPR" for n in range(3)}
    got = [
        [r["Account"] for r in _export(Eagle(accounts), ("M", "P", "R"), slice=i, slices="2")]
        for i in "01"
    ]
    assert [sorted({a[0] for a in part}) for part in got] == [["M", "R"], ["P"]]
    assert sum(len(p) for p in got) == 9
    assert len(_export(Eagle(accounts), ("M", "P", "R"), limit="2")) == 2


def test_the_last_day_to_pay_decides_what_is_past_due() -> None:
    assert not late(2025, "CO", date(2026, 6, 15))
    assert late(2025, "CO", date(2026, 6, 16))
    years = balances(_tx(_owes(2025, "80.00") | _owes(2026, "90.00")))
    owed = debt(years, "CO", TODAY)
    assert owed is not None
    assert (owed["Past Due"], owed["Not Yet Late"], owed["Oldest Tax Year"]) == (
        "80.00", "90.00", "2025"
    )  # fmt: skip
    assert debt(balances(_tx(_owes(2026, "90.00"))), "CO", TODAY) is None


def test_an_account_page() -> None:
    row = details(_summary("R001043"))
    assert row["Owner"] == "TESTOWNER A & | TESTOWNER B"
    assert [row[f"Mail {f}"] for f in ("Street", "City", "State", "Zip")] == [
        "PO BOX 9", "TESTVILLE", "KY", "41301"
    ]  # fmt: skip
    assert (row["Parcel Number"], row["Site Address"], row["Legal"]) == (
        "0900522111", "9 TEST RD", "E½ LOT 8"
    )  # fmt: skip


@pytest.mark.parametrize(
    ("odd", "message"),
    [
        ({"login": "<p>staff only</p>"}, "no public button"),
        ({"login": GUEST + "g-recaptcha"}, "CAPTCHA"),
        ({"form": "<p>closed</p>"}, "no account search form"),
        ({"short": 1}, "19 accounts on page 1"),
        ({"ranks": ""}, "do not sort by balance"),
        ({"answers": "R999"}, "asked for account R000, got R999"),
    ],
)
def test_an_answer_that_is_not_the_search_is_refused(odd: dict[str, Any], message: str) -> None:
    with pytest.raises(EagleTreasurerError, match=message):
        _export(Eagle({f"R{n:03d}": _owes(2025, "5.00") for n in range(40)}, **odd))


def test_a_posted_new_roll_stops_the_read() -> None:
    with pytest.raises(EagleTreasurerError, match="new roll is posted"):
        _export(Eagle({f"R{n:03d}": _owes(2026, "90.00") for n in range(40)}))
    few = {f"R{n:03d}": _owes(2026, "90.00") for n in range(5)} | {"R9": _owes(2025, "1.00")}
    assert [r["Account"] for r in _export(Eagle(few))] == ["R9"]


def test_changed_columns_and_unknown_states_are_refused() -> None:
    with pytest.raises(EagleTreasurerError, match="columns changed"):
        balances(_tx(CLEAN, head=["Tax Year", "Owed"]))
    with pytest.raises(EagleTreasurerError, match="no late date"):
        export_overdue(Eagle({}), URL, {}, ["R"], "ZZ", TODAY)
