"""New Jersey town tax pages: a fake site that answers in GWT's format, no network."""

from __future__ import annotations

import csv
import io
from collections.abc import Mapping
from datetime import UTC, date, datetime
from typing import Any

import pytest

from equity.adapters.http import Response
from equity.adapters.nj_wipp import (
    LAYOUTS,
    STRING,
    WippError,
    block_key,
    decode,
    export_debts,
    partitions,
    request,
    split_key,
)

URL = "https://wipp.example.com/Wipp"
TODAY = date(2026, 12, 23)
LIST, DAY = "java.util.ArrayList/4159755760", "wipp.client.Day/3930035761"
INT = "java.lang.Integer/3438268394"
TAX, LIEN = (n for n in LAYOUTS if "TaxAcct" in n or "LienAcct" in n)


class Writer:
    """GWT's answer format: values last to first, then the string table."""

    def __init__(self) -> None:
        self.names: list[str] = []
        self.out: list[str] = []

    def name(self, text: str) -> None:
        if text not in self.names:
            self.names.append(text)
        self.out.append(str(self.names.index(text) + 1))

    def put(self, thing: Any) -> None:
        if thing is None:
            self.out.append("0")
        elif isinstance(thing, list):
            self.name(LIST)
            self.out.append(str(len(thing)))
            for t in thing:
                self.put(t)
        elif isinstance(thing, str):
            self.name(STRING)
            self.name(thing)
        elif isinstance(thing, int):
            self.name(INT)
            self.out.append(str(thing))
        elif isinstance(thing, date):
            self.name(DAY)
            self.out += [str(thing.day), str(thing.month), str(thing.year)]
        else:
            kind, values = thing
            self.name(kind)
            for code, v in zip(LAYOUTS[kind], values, strict=True):
                if code == "O":
                    self.put(v)
                elif code == "S":
                    self.name(v)
                else:
                    self.out.append(str(v))

    def text(self) -> str:
        table = ",".join('"' + n.replace("'", "\\x27") + '"' for n in self.names)
        return f"//OK[{','.join(reversed(self.out))},[{table}],0,7]"


def _answer(thing: Any) -> str:
    w = Writer()
    w.put(thing)
    return w.text()


def _key(block: str, lot: str, qualifier: str = "") -> str:
    return f"{block:>5}    {lot:>5}    {qualifier:<11}"


def _quarter(due: date, balance: int, interest: int = 0) -> list[Any]:
    return [str(due.year), due, 50000, 0, balance, interest, " ", date(1000, 1, 1), 0]


def _lien(key: str, number: str, sold: int, later: int, years: str = "20242025") -> Any:
    return (LIEN, [key, number, "0199", 0, "TESTHOLDER LLC   ", "Tax,Sewer   ", sold + later, 7,
                   8, sold, date(2025, 12, 5), later, years])  # fmt: skip


def _account(key: str, **odd: Any) -> Any:
    blank = {"S": "", "N": 0, "B": 0, "O": None}
    v: list[Any] = [blank[c] for c in LAYOUTS[TAX]]
    v[0], v[4], v[5] = "      19", odd.get("bankrupt", 78), key
    v[6], v[14] = odd.get("bills", []), odd.get("liens", [])
    v[20], v[21] = "TESTTOWN, NJ     ", odd.get("owner", "TESTOWNER, ANN & O'NEIL   ")
    v[22], v[24], v[26], v[27] = "9 TEST ST   ", "08000    ", " 2", "1 SAMPLE AVE   "
    v[39] = odd.get("in_sale", 78)
    return (TAX, v)


class Site:
    """A town's accounts, listed three to a page from the key asked for (that key included)."""

    def __init__(self, accounts: list[Any], reply: str = "") -> None:
        self.accounts = {a[1][5]: a for a in accounts}
        self.reply, self.opened = reply, 0

    def post_bytes(self, url: str, body: bytes, headers: Mapping[str, str]) -> Response:
        assert url == f"{URL}/wipp/wipp"
        assert headers["X-GWT-Module-Base"] == f"{URL}/wipp/"
        parts = body.decode().split("|")
        table = parts[3 : 3 + int(parts[2])]
        n_args = int(parts[3 + len(table) + 4])
        args = [table[int(x) - 1] for x in parts[3 + len(table) + 5 + n_args :][:2]]
        assert args[0] == "0199"
        assert "getParams" not in table
        if self.reply:
            text = self.reply
        elif "taxBlqIdSearch" in table:
            keys = [k for k in sorted(self.accounts) if k >= args[1]][:3]
            text = _answer([[k, "1 SAMPLE AVE  "] for k in keys])
        else:
            self.opened += 1
            text = _answer(self.accounts[args[1]])
        return Response(url, 200, text.encode(), "text/plain", datetime(2026, 12, 23, tzinfo=UTC))


def _rows(site: Site, **params: str) -> list[dict[str, str]]:
    found = export_debts(site, URL, "0199", params, "Testtown Tax Collector", TODAY)
    return list(csv.DictReader(io.StringIO(found.content.decode())))


def test_the_request_is_what_the_page_sends() -> None:
    module = "https://wipp.example.com/Wipp/wipp/"
    assert request(module, "taxBlqIdSearch", ("0199", "", "", True)).decode() == (
        f"7|0|8|{module}|D5E8FE1926F7761CD5A2EA6F4F52F53E|wipp.client.WippService|taxBlqIdSearch|"
        f"{STRING}|Z|0199||1|2|3|4|4|5|5|5|6|7|8|8|1|"
    )


def test_a_certificate_is_a_debt_to_its_holder() -> None:
    key = _key("264", "6", "C0102")
    [row] = _rows(Site([_account(key, liens=[_lien(key, "  25-00001", 973242, 8103924)],
                                 bankrupt=89, in_sale=89)]))  # fmt: skip
    assert {k: row[k] for k in ("Ref", "Pin", "Amount", "Sale Amount", "Later Charges", "Creditor",
                                "Years In Sale", "Date", "Label", "Owner", "Mail Line 1",
                                "Mail City", "Mail State", "Mail Zip", "Bankruptcy",
                                "In Tax Sale")} == {
        "Ref": "0199_264_6_C0102-C-25-00001-2025-12-05", "Pin": "0199_264_6_C0102",
        "Amount": "90771.66", "Sale Amount": "9732.42", "Later Charges": "81039.24",
        "Creditor": "TESTHOLDER LLC", "Years In Sale": "2024 2025", "Date": "2025-12-05",
        "Label": "Tax sale certificate", "Owner": "TESTOWNER, ANN & O'NEIL",
        "Mail Line 1": "9 TEST ST", "Mail City": "TESTTOWN", "Mail State": "NJ",
        "Mail Zip": "08000", "Bankruptcy": "Y", "In Tax Sale": "Y",
    }  # fmt: skip


def test_overdue_quarters_add_up_by_tax_year() -> None:
    bills = [
        [_quarter(date(2027, 2, 1), 50000)],  # not due
        [_quarter(date(2026, 8, 1), 30000, 900), _quarter(date(2026, 11, 1), 50000, 700),
         _quarter(date(2026, 12, 15), 50000)],  # the last is within the grace period
        [_quarter(date(2025, 11, 1), 999)],  # under $10
        [_quarter(date(2024, 11, 1), -5000)],  # a credit
    ]  # fmt: skip
    [row] = _rows(Site([_account(_key("1", "2"), bills=bills)]))
    assert (row["Ref"], row["Date"], row["Amount"], row["Interest"], row["Creditor"]) == (
        "0199_1_2-T-2026", "2026-08-01", "800.00", "16.00", "Testtown Tax Collector")  # fmt: skip


def test_an_account_that_owes_nothing_is_not_kept() -> None:
    site = Site([_account(_key("1", str(n))) for n in range(1, 8)])
    assert _rows(site) == []
    assert site.opened == 7


def test_blocks_are_read_once_between_partitions() -> None:
    owed = [[_quarter(date(2026, 2, 1), 5000)]]
    keys = [_key(b, lot) for b in ("1", "2", "10", "11") for lot in ("1", "2", "3")]
    site = Site([_account(k, bills=owed) for k in keys])
    got = [r["Pin"] for p in partitions(["0", "2", "11"]) for r in _rows(site, **p)]
    assert len(got) == len(set(got)) == 12
    assert len(_rows(site, limit="2")) == 2


def test_a_name_the_town_blanked_stays_blank() -> None:
    owed = [[_quarter(date(2026, 2, 1), 5000)]]
    [row] = _rows(Site([_account(_key("1", "2"), bills=owed, owner="REDACTED - DANIEL'S LAW")]))
    assert row["Owner"] == row["Mail Line 1"] == row["Mail City"] == row["Mail Zip"] == ""


def test_keys() -> None:
    assert split_key("  264  02    6  02           ") == ("264.02", "6.02", "")
    assert split_key("   56  16    2       C0326   ") == ("56.16", "2", "C0326")
    assert split_key(" 3201        1 1-2           ") == ("3201", "1.1-2", "")
    assert block_key("264.02") == "  264  02" + " " * 20
    with pytest.raises(WippError, match="not a block"):
        split_key("264 6")


def test_a_long_answer_is_joined_and_shared_values_are_followed() -> None:
    assert decode(f'//OK[-1,1,1,["{LIST}"],0,7]') == [None]
    long = _answer([["  A", "B"]]).replace("[", "[", 1)
    head, tail = long.split(",", 1)
    assert decode(f"{head}].concat([{tail}") == [["  A", "B"]]


@pytest.mark.parametrize(
    ("reply", "error"),
    [
        ("//EX[1,2]", "the site answered"),
        ('//OK[1,["wipp.client.TaxAcct/99"],0,7]', "unknown kind"),
        (f'//OK[5,0,1,["{LIST}"],0,7]', "left over"),
        (f'//OK[1,["{LIST}"],0,7]', "does not fit"),
    ],
)
def test_a_changed_site_is_refused(reply: str, error: str) -> None:
    with pytest.raises(WippError, match=error):
        _rows(Site([], reply=reply))
