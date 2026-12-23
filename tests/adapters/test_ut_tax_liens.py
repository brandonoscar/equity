"""Utah state tax warrants: the page's files, the record layout, and what is never kept."""

from __future__ import annotations

import csv
import io
import zipfile
from collections.abc import Mapping
from datetime import UTC, datetime

import pytest

from equity.adapters.http import Response
from equity.adapters.ut_tax_liens import UtahLienError, export_liens, files, records

AT = datetime(2026, 12, 23, tzinfo=UTC)
URL = "https://courts.test/liens/tax/"
PAGE = """<h3>Beaver County</h3><a href="files/t0126348_new.zip">x</a>
<a href="files/t0126355_new.zip">x</a><h3>Fillmore County</h3>
<a href="files/t1426355_new.zip">x</a>"""
MASKED, TAX_ACCOUNT = "xxxxx7731", "5550001112"


def _a(case: str, status: str = "F", cents: int = 185_94, dates: str = "261116") -> str:
    head = f"D0102{case:9}A{status}66600001111{TAX_ACCOUNT}"
    return f"{head}{'INCOME TAX 1/2025 to 12/2025':70}{cents:012d}{dates:12}".ljust(163) + "\\"


def _n(case: str, name: str) -> str:
    who = f"{name:50}{MASKED}P{'9 TEST ST':30}{'APT 2':30}{'BEAVER':16}UT{'847139999':10}"
    return f"D0102{case:9}N{who}\\"


COURT = "D0102" + " " * 9 + "A" + " " * 22 + "FTH DISTRICT COURT - BEAVER".ljust(126) + "\\"
TEXT = "\r\n".join(
    [COURT, _a("266100001"), _n("266100001", "TESTOWNER,A B"), _n("266100001", "TESTOWNER,C"),
     _a("256100002", "V", 1_990_576, "251026261207"), _n("256100002", "TESTOWNER LLC"), ""]
)  # fmt: skip


class Courts:
    def __init__(self, text: str = TEXT) -> None:
        self.text = text

    def get(self, url: str) -> Response:
        if url == URL:
            return Response(url, 200, PAGE.encode(), "text/html", AT)
        packed = io.BytesIO()
        with zipfile.ZipFile(packed, "w") as z:
            z.writestr(url.rsplit("/", 1)[1].replace(".zip", ".txt"), self.text)
        return Response(url, 200, packed.getvalue(), "application/zip", AT)

    def post_form(self, url: str, fields: Mapping[str, str]) -> Response:
        raise AssertionError("nothing is posted")


def test_a_warrant_and_a_release() -> None:
    filed, released = records(TEXT, "Beaver", "t.txt")
    assert (filed["Case Number"], filed["Amount"], filed["Docketed"], filed["Released"]) == (
        "266100001", "185.94", "2026-11-16", ""
    )  # fmt: skip
    assert (filed["Name 1"], filed["Name 2"]) == ("TESTOWNER,A B", "TESTOWNER,C")
    assert [filed[f"{f} 1"] for f in ("Street", "City", "State", "Zip")] == [
        "9 TEST ST APT 2", "BEAVER", "UT", "84713"
    ]  # fmt: skip
    assert (released["Amount"], released["Docketed"], released["Released"]) == (
        "19905.76", "2025-10-26", "2026-12-07"
    )  # fmt: skip


def test_the_masked_number_and_the_tax_account_are_never_kept() -> None:
    content = export_liens(Courts(), URL, {}).content.decode()
    assert "TESTOWNER" in content
    assert "7731" not in content and TAX_ACCOUNT not in content


def test_every_file_is_read_under_its_county() -> None:
    assert [c for c, _ in files(PAGE)] == ["Beaver", "Beaver", "Fillmore"]
    rows = list(csv.DictReader(io.StringIO(export_liens(Courts(), URL, {}).content.decode())))
    assert (len(rows), rows[-1]["County"]) == (6, "Fillmore")
    assert export_liens(Courts(), URL, {"limit": "1"}).content.count(b"\n") == 2


@pytest.mark.parametrize(
    ("text", "message"),
    [
        (_a("1"), "without a name"),
        (_n("1", "TESTOWNER"), "without a name"),
        (_a("1")[:100], "not as published"),
        (_a("1", "Q") + "\n" + _n("1", "TESTOWNER"), "a warrant is not as published"),
        (_a("1", dates="26-1-1") + "\n" + _n("1", "TESTOWNER"), "not YYMMDD"),
        ("\n".join([_a("1"), *(_n("1", f"TESTOWNER {i}") for i in range(11))]), "names 11 debtors"),
    ],
)
def test_a_changed_layout_is_refused_without_showing_the_record(text: str, message: str) -> None:
    with pytest.raises(UtahLienError, match=message) as e:
        records(text, "Beaver", "t.txt")
    assert "TESTOWNER" not in str(e.value)


def test_a_page_without_files_or_out_of_order_is_refused() -> None:
    with pytest.raises(UtahLienError, match="lists no file"):
        files("<p>moved</p>")
    with pytest.raises(UtahLienError, match="below its county"):
        files(files(PAGE.replace("<h3>Fillmore County</h3>", "")))
