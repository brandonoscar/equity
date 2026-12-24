"""Utah district court judgment papers. Offline, made-up papers."""

from __future__ import annotations

import io
import json
import zipfile
from collections import defaultdict
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

import pytest

from equity.adapters import ut_judgment_documents as ut
from equity.adapters.base import FetchRequest
from equity.adapters.http import PoliteClient
from equity.adapters.registry import by_source_id

AT = datetime(2026, 12, 24, 12, tzinfo=UTC)
BASE = ut.UtJudgmentDocuments.config.base_url
HEAD = [
    ("", "The Order of the Court is stated below:"),
    ("", "Dated: December 16, 2026 /s/ PAT EXAMPLE"),
    ("", "District Court Clerk"),
    ("Pat Lawyer (12345)", ""), ("Attorney for Plaintiff", ""), ("PO Box 1", ""),
    ("IN THE THIRD JUDICIAL DISTRICT COURT, STATE OF UTAH", ""),
]  # fmt: skip


def _paper(
    caption: list[ut.Line], body: list[str], county: str = "SALT LAKE COUNTY"
) -> list[ut.Line]:
    return [*HEAD, (f"{county}, SOME DEPARTMENT", ""), *caption, *((b, "") for b in body)]


TABLE = _paper(
    [("EXAMPLE RECOVERY LLC,", ""), ("a Debt Collection Company", ""),
     ("Plaintiff,", "DEFAULT JUDGMENT"), ("vs.", "Case No.: 269900001 DC"),
     ("JANE Q DOE", ""), ("Defendant.", "Judge: SOME JUDGE")],
    ["Defendant has failed to plead or otherwise defend.", "Principal $1,000.00",
     "Interest $150.50", "Less Payments Received $-100.50", "Total Judgment $1,050.00"],
)  # fmt: skip
TWO = _paper(
    [("ACME BILLING & COLLECTIONS, INC.", ""), ("Plaintiff", ""), ("vs. DEFAULT JUDGMENT", ""),
     ("JOHN ROE", ""), ("ANN ROE", ""), ("12 E 300 S APT 4", ""), ("PROVO UT 84601-1234", ""),
     ("Defendant(s) CIVIL # 260400002", "")],
    ["judgment against defendants JOHN ROE and ANN ROE in the principal sum of $5,000.00 plus "
     "costs incurred in this action in the amount of $125.00, plus interest"],
    "UTAH COUNTY",
)  # fmt: skip
PAID = _paper(
    [("EXAMPLE BANK, N.A., successor by merger to", ""), ("Other Bank", ""),
     ("Plaintiff,", "SATISFACTION OF JUDGMENT"), ("v.", ""), ("Acme Llc dba Acme Shop, a Utah", ""),
     ("Limited Liability Company and Jim", "Case No. 259900003"), ("Poe an individual,", ""),
     ("Defendants.", "")],
    ["The judgment entered in this case has been satisfied in full by the defendant."],
)  # fmt: skip


def test_a_table_of_amounts() -> None:
    d = ut.read_document(TABLE)
    assert (d["case"], d["stamped"], d["county"], d["kind"]) == (
        "269900001", "2026-12-16", "49035", "default")  # fmt: skip
    assert (d["plaintiffs"], d["defendants"]) == (
        [{"name": "EXAMPLE RECOVERY LLC"}], [{"name": "JANE Q DOE"}])  # fmt: skip
    assert (d["total"], d["adds_up"]) == ("1050.00", True)
    assert d["parts"][-1] == ["Less Payments Received", "-100.50"]


def test_two_debtors_with_an_address_and_costs_on_top() -> None:
    d = ut.read_document(TWO)
    home = {"line1": "12 E 300 S APT 4", "city": "PROVO", "state": "UT", "zip": "84601"}
    assert d["defendants"] == [{"name": n, "address": home} for n in ("JOHN ROE", "ANN ROE")]
    assert (d["county"], d["total"], d["costs"], "against" in d) == (
        "49049", "5000.00", "125.00", False)  # fmt: skip


def test_a_satisfaction_and_what_follows_a_name() -> None:
    d = ut.read_document(PAID)
    assert d["kind"] == "satisfaction" and "total" not in d
    assert [p["name"] for p in d["plaintiffs"]] == ["EXAMPLE BANK, N.A."]
    assert [p["name"] for p in d["defendants"]] == ["Acme Llc", "Jim Poe"]


def test_parts_of_a_social_security_number_are_never_kept() -> None:
    for line in ("JOHN ROE, SSN XXX-XX-0000", "JOHN ROE (SSN: ***-**-0000)", "JOHN ROE XXX-XX-0000",
                 "JOHN ROE, 000-00-0000", "JOHN ROE DOB: 01/01/1900", "JOHN ROE last four 0000",
                 "***-**-0000 JOHN ROE", "JOHN ROE XX-0000",
                 'JOHN ROE, "whose true name is unknown,"'):  # fmt: skip
        assert [p["name"] for p in ut.read_side([ut._bare(line)])] == ["JOHN ROE"], line
    two = [ut._bare(x) for x in ("JOHN ROE, SSN", "XXX-XX-0000")]
    assert [p["name"] for p in ut.read_side([x for x in two if x])] == ["JOHN ROE"]
    for kept in ("SS, INC.", "ACME SPV-XX, LLC", "DOBSON ROE"):
        assert ut._bare(kept) == kept


def test_a_caption_without_the_word_defendant_is_not_guessed() -> None:
    caption = [("ACME, INC., A", "JUDGMENT"), ("Plaintiff,", ""), ("v.", "Case No. 260900005"),
               ("JOHN ROE", ""), ("Principal: $ 10.00", "")]  # fmt: skip
    body = ["Judgment is entered for", "the plaintiff"]
    assert ut.read_document(_paper(caption, body))["skip"] == "caption_unread"
    no_vs = [("" if left == "v." else left, right) for left, right in caption]
    late = [*no_vs, ("Costs: $ 1.00", ""), ("Defendant", "")]
    assert ut.read_document(_paper(late, body))["skip"] == "caption_unread"
    told = [*caption[:-1], ("Defendant", "")]
    assert ut.read_document(_paper(told, body))["plaintiffs"] == [{"name": "ACME, INC."}]


def test_only_the_defendant_the_judgment_names_owes_it() -> None:
    caption = [("ACME LLC,", "JUDGMENT"), ("Plaintiff,", ""), ("v.", "Case No. 260900004"),
               ("JOHN ROE and ANN POE", ""), ("Defendants.", "")]  # fmt: skip
    d = ut.read_document(_paper(caption, [
        "Judgment is entered against JOHN ROE in the amount of $900.00."]))  # fmt: skip
    assert d["against"] == ["JOHN ROE"] and d["total"] == "900.00"


@pytest.mark.parametrize(
    ("said", "total"),
    [("until paid which now totals $1,642.69.", "1642.69"),
     ("in the amount of $10.00, fee of $5.00 for a total judgment of $15.00, and", "15.00"),
     ("in the sum of $361.19, which amount is inclusive of fees in the sum of $75.00", "361.19"),
     ("costs in the amount of $45.00 and fees in the amount of $105.00", None),
     ("judgment as set out in the exhibit", None)],
)  # fmt: skip
def test_amounts_in_sentences(said: str, total: str | None) -> None:
    assert ut.read_amount([said])["total"] == total


@pytest.mark.parametrize(
    ("lines", "why"),
    [([("x", "")], "no_text"),
     ([(a, b.replace("269900001", "264900001")) for a, b in TABLE], "not_civil"),
     ([*TABLE, ("An order of restitution may issue.", "")], "eviction"),
     ([x for x in TABLE if x[0] not in ("vs.", "Defendant.")] + [("Case 269900001", "")],
      "caption_unread")],
)  # fmt: skip
def test_papers_not_kept(lines: list[ut.Line], why: str) -> None:
    assert ut.read_document(lines)["skip"] == why


def _adapter(monkeypatch: pytest.MonkeyPatch) -> ut.UtJudgmentDocuments:
    papers = {"1.PDF": TABLE, "2.pdf": TWO, "3.PDF": PAID, "4.pdf": [("scan", "")]}
    monkeypatch.setattr(ut, "pdf_page_lines", lambda pdf: papers[pdf.decode()[4:]])
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name in papers:
            z.writestr(name, b"%PDF" + name.encode())
        z.writestr("5.tif", b"II*")

    def answer(url: str, headers: Any, timeout: float) -> tuple[int, bytes, str]:
        if url.endswith("/robots.txt"):
            return 404, b"", "text/plain"
        if url.endswith(".zip"):
            return 200, buf.getvalue(), "application/zip"
        place = url.rsplit("=", 1)[1]
        folder = {"third": "slccity/slc", "fourth": "4th/4th", "davis": "farmington/frm"}.get(
            place, f"{place}/{place[:3]}")  # fmt: skip
        return (
            200,
            "".join(f'<a href="{folder}{d}.zip">' for d in ("20261201", "20261216")).encode(),
            "",
        )

    return ut.UtJudgmentDocuments(
        client=PoliteClient(transport=answer, min_interval_s=0, now=lambda: AT)
    )


def test_a_day_becomes_judgments_and_docket_entries(monkeypatch: pytest.MonkeyPatch) -> None:
    a = _adapter(monkeypatch)
    parts = list(a.partitions())
    assert len(parts) == 10 and {"file": "slccity/slc20261216.zip"} in parts
    got = a.fetch(FetchRequest({"file": "slccity/slc20261216.zip"}))
    rows: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in a.normalize(got):
        rows[r.table].append(dict(r.row))
    assert [(j["principal"], j["costs"], j["entered_on"], j["judgment_type"], j["jurisdiction"])
            for j in rows["judgment"]] == [
        (Decimal("1050.00"), None, date(2026, 12, 16), "default", "49035"),
        (Decimal("5000.00"), Decimal("125.00"), date(2026, 12, 16), "default", "49049"),
    ]  # fmt: skip
    assert len(rows["judgment_obligor"]) == 3 and len(rows["claim_holder"]) == 2
    assert [e["text"] for e in rows["docket_entry"]] == ["Satisfaction of judgment"]
    assert rows["address"][0]["zip5"] == "84601"
    assert [i["detail"] for i in rows["data_issue"]] == [
        {"file": "slccity/slc20261216.zip", "no_text": 1, "not_pdf": 1}]  # fmt: skip
    assert not rows["judgment_event"] and not rows["judgment_lien_filing"]


def test_a_poll_reads_the_last_days_and_a_fixture_is_masked(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    a = _adapter(monkeypatch)
    got = a.fetch(FetchRequest({"poll": "1"}))
    assert {f["day"] for f in json.loads(got.content)["files"]} == {"2026-12-16"}
    masked = a.scrub_fixture(got.content).decode()
    assert "JANE Q DOE" not in masked and "300 S" not in masked


def test_registered() -> None:
    assert by_source_id("ut.courts.judgment_documents") is ut.UtJudgmentDocuments


def test_bare_id_digits_and_address_lines_are_not_kept_as_names() -> None:
    assert ut.split_names("TESTOWNER ALPHA 1234") == ["TESTOWNER ALPHA"]
    assert ut.split_names("TESTOWNER 1234 BRAVO") == ["TESTOWNER BRAVO"]
    assert ut.split_names("PROVO, UT 84601") == []
    assert ut.split_names("TESTHOUSE FLATS AT 1400 W") == ["TESTHOUSE FLATS AT 1400 W"]
    assert ut.split_names("TESTFUND 2019 LLC") == ["TESTFUND 2019 LLC"]
