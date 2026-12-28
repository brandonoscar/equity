"""Texas clerks' monthly court activity reports: reading the print, its printed counts, a
style's parties, the rows, and the page that lists the reports. Names are made up."""

from __future__ import annotations

import json
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import pytest

from equity.adapters.base import Fetched, FetchRequest
from equity.adapters.http import Response
from equity.adapters.pdf_table import _ENGINE, Text
from equity.adapters.registry import by_source_id
from equity.adapters.rows import canonical_json
from equity.adapters.tx import oca_reports
from equity.adapters.tx.oca_reports import (
    config_paths,
    kind_key,
    load_config,
    party_names,
    read_report,
    sides,
    us_date,
)

from ..test_adapter_contract import ADAPTER_FIXTURES, check_contract

DALLAS = "tx.dallas.county_civil_judgments"
SOURCES = [DALLAS, "tx.tarrant.county_civil_judgments", "tx.angelina.district_civil_judgments",
           "tx.calhoun.district_civil_judgments"]  # fmt: skip
AT = datetime(2026, 12, 23, tzinfo=UTC)


# -- a report as printed ----------------------------------------------------------------------
def _page(n: int, lines: list[tuple[float, float, str]]) -> list[Text]:
    head = [(41.5, 740.5, "TXOCA 2010 Statutory Civil Report "),
            (41.5, 724.1, "Reporting Period: October, 2026"),
            (41.5, 710.6, "County Court at Law No. 1; County Court at Law No. 2"),
            (493.8, 42.8, f"Page  {n}  of  2")]  # fmt: skip
    return [Text(x, y, t, n) for x, y, t in head + lines]


def _report(default_total: int = 3) -> list[Text]:
    """Two pages: a new-filings line that is not read, default judgments in two kinds of case
    (the first two with number, date and activity in one run as Dallas prints them, one of them
    running over the page), an agreed one in separate runs (Tarrant), and a name change."""
    return _page(1, [
        (41.5, 692.3, "2. New Cases Filed"), (41.5, 669.7, "Motor Vehicle"),
        (41.5, 650.0, "CC-26-00001-A10/01/2026New Case"), (118.0, 651.2, "NOBODY READS vs. THIS"),
        (41.5, 630.0, "Motor Vehicle Total:  1"), (41.5, 615.0, "2. New Cases Filed Total:  1"),
        (41.5, 600.0, "12. Default Judgments"), (41.5, 580.0, "Consumer/Commercial/Debt"),
        (118.0, 560.0, "Style"), (41.5, 560.0, "Case NumberActivity Type"),
        (343.0, 560.0, "Activity Date"),
        (41.5, 540.0, "CC-26-04321-A10/02/2026DEFAULT JUDGMENT"),
        (118.0, 541.2, "TESTBANK NA"), (118.0, 532.0, "vs."), (118.0, 522.8, "ANN TESTDEBTOR"),
        (41.5, 500.0, "CC-26-04322-B10/05/2026DEFAULT JUDGMENT"),
        (118.0, 501.2, "TESTLENDER LLC"), (118.0, 492.0, "vs."),
    ]) + _page(2, [
        (118.0, 690.0, "BOB TESTDEBTOR AND CAL TESTDEBTOR"),
        (41.5, 670.0, "Consumer/Commercial/Debt Total:  2"),
        (41.5, 650.0, "Other Contract"),
        (41.5, 630.0, "CC-26-04323-C10/06/2026DEFAULT JUDGMENT"),
        (118.0, 631.2, "TESTLANDLORD LP"), (118.0, 622.0, "vs."),
        (118.0, 612.8, "DEE TESTTENANT, & ALL OTHER OCCUPANTS"),
        (41.5, 600.0, "Other Contract Total:  1"),
        (41.5, 585.0, f"12. Default Judgments Total:  {default_total}"),
        (41.5, 570.0, "13. Agreed Judgments"), (41.5, 555.0, "Motor Vehicle"),
        (41.5, 540.0, "2026-001234-1 "), (118.0, 541.1, " EVE TESTDRIVER "),
        (343.0, 540.0, "10/07/2026 Agreed Judgment "), (118.0, 532.0, "vs "),
        (118.0, 523.0, "FAY TESTDRIVER"),
        (41.5, 510.0, "Motor Vehicle Total:  1"), (41.5, 500.0, "All other Civil Cases"),
        (41.5, 485.0, "CC-26-04324-D10/08/2026AGREED JUDGMENT"),
        (118.0, 486.2, "GIL TESTNAME"),
        (41.5, 470.0, "All other Civil Cases Total:  1"),
        (41.5, 455.0, "13. Agreed Judgments Total:  2"),
    ])  # fmt: skip


def _read(monkeypatch: pytest.MonkeyPatch, texts: list[Text]) -> dict[str, Any]:
    monkeypatch.setattr(oca_reports, "page_texts", lambda _pdf: texts)
    return read_report(b"")


def _rows(sid: str, *reports: dict[str, Any]) -> list[tuple[str, dict[str, Any]]]:
    fetched = Fetched(sid, "x", AT, 200, canonical_json({"reports": list(reports)}),
                      "application/json")  # fmt: skip
    return [(r.table, dict(r.row)) for r in by_source_id(sid)().normalize(fetched)]


def test_reads_the_judgment_sections_only(monkeypatch: pytest.MonkeyPatch) -> None:
    got = _read(monkeypatch, _report())
    assert got["period"] == "October 2026"
    assert got["without_sides"] == 1  # the name change: counted, its name dropped
    assert [(j["number"], j["date"], j["kind"], j["section"]) for j in got["judgments"]] == [
        ("CC-26-04321-A", "10/02/2026", "Consumer/Commercial/Debt", "DEFAULT JUDGMENTS"),
        ("CC-26-04322-B", "10/05/2026", "Consumer/Commercial/Debt", "DEFAULT JUDGMENTS"),
        ("CC-26-04323-C", "10/06/2026", "Other Contract", "DEFAULT JUDGMENTS"),
        ("2026-001234-1", "10/07/2026", "Motor Vehicle", "AGREED JUDGMENTS"),
    ]
    assert got["judgments"][1]["style"] == [
        "TESTLENDER LLC", "vs.", "BOB TESTDEBTOR AND CAL TESTDEBTOR"]  # fmt: skip


def test_a_long_name_that_touches_its_date(monkeypatch: pytest.MonkeyPatch) -> None:
    """The second reader (pdfminer) joins a name that fills its column to the date after it."""
    lines = [(41.5, 600.0, "12. Default Judgments"), (41.5, 580.0, "Motor Vehicle"),
             (41.5, 560.0, "CC-26-04325-A "), (401.6, 560.0, "DEFAULT JUDGMENT "),
             (118.0, 551.0, "vs."), (118.0, 542.0, "ANN TESTDEBTOR"),
             (41.5, 520.0, "Motor Vehicle Total: 1"),
             (41.5, 500.0, "12. Default Judgments Total: 1")]  # fmt: skip
    long = Text(118.0, 560.0, "1-800-TESTCO OF TEXAS INC. 10/02/2026 ", 1, 385.0)
    [j] = _read(monkeypatch, [*_page(1, lines), long])["judgments"]
    assert (j["date"], j["style"][0]) == ("10/02/2026", "1-800-TESTCO OF TEXAS INC.")


def test_the_second_reader_is_tried_when_the_first_reads_no_period(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def texts(_pdf: bytes) -> list[Text]:
        return _report() if _ENGINE.get() == "pdfminer" else [Text(60.0, 228.0, "\uffff9", 1)]

    monkeypatch.setattr(oca_reports, "page_texts", texts)
    assert len(read_report(b"")["judgments"]) == 4


def test_a_count_that_does_not_match_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(RuntimeError, match=r"DEFAULT JUDGMENTS / .*\(3, 4\)"):
        _read(monkeypatch, _report(default_total=4))


def test_another_document_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(RuntimeError, match="no reporting period"):
        _read(monkeypatch, [Text(41.5, 600.0, "12. Default Judgments", 1)])


# -- parties ----------------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("style", "want"),
    [
        ("A TEST vs. B TEST", ("A TEST", "B TEST")),
        ("A TEST vs B TEST", ("A TEST", "B TEST")),
        ("A TEST VS. B TEST vs C", ("A TEST", "B TEST vs C")),
        ("A TEST vs.B TEST", ("A TEST", "B TEST")),
        ("In the Matter of A TEST", None),
        ("A TEST vs.", None),
    ],
)
def test_sides(style: str, want: tuple[str, str] | None) -> None:
    assert sides(style) == want


@pytest.mark.parametrize(
    ("side", "want"),
    [
        ("ANN TESTONE", ["ANN TESTONE"]),
        ("ANN TESTONE, BOB TESTTWO, CAL TEST", ["ANN TESTONE", "BOB TESTTWO", "CAL TEST"]),
        ("ANN TESTONE and BOB TESTTWO", ["ANN TESTONE", "BOB TESTTWO"]),
        ("ANN TESTONE, & ALL OTHER OCCUPANTS", ["ANN TESTONE"]),
        ("ANN TESTONE.ET AL", ["ANN TESTONE"]),
        ("ACME TEST, INC.; ANN TESTONE", ["ACME TEST, INC.", "ANN TESTONE"]),
        ("SMITH & JONES TEST LLC", ["SMITH & JONES TEST LLC"]),  # a company's own '&'
        ("TESTONE, ANN", ["TESTONE, ANN"]),  # last name first: not two people
        ("ANN TESTONE, INDIVIDUALLY AND AS HEIR OF BOB TESTTWO",
         ["ANN TESTONE, INDIVIDUALLY AND AS HEIR OF BOB TESTTWO"]),
        ("ALL OCCUPANTS", []),
    ],
)  # fmt: skip
def test_party_names(side: str, want: list[str]) -> None:
    assert party_names(side) == want


def test_small_helpers() -> None:
    assert kind_key("Contract: Consumer/Commercial/Debt") == kind_key("Consumer/Commercial/Debt")
    assert us_date("10/02/2026") == date(2026, 10, 2)
    assert us_date("13/02/2026") is None
    assert us_date("") is None


# -- rows -------------------------------------------------------------------------------------
def test_rows(monkeypatch: pytest.MonkeyPatch) -> None:
    rows = _rows(DALLAS, _read(monkeypatch, _report()))
    judgments = {r["case_uid"].rsplit(":", 1)[-1]: r for t, r in rows if t == "judgment"}
    assert {n: (r["entered_on"], r["judgment_type"], r["principal"])
            for n, r in judgments.items()} == {
        "CC-26-04321-A": (date(2026, 10, 2), "default", None),
        "CC-26-04322-B": (date(2026, 10, 5), "default", None),
        "CC-26-04323-C": (date(2026, 10, 6), "other", None),  # a suit for possession
        "2026-001234-1": (date(2026, 10, 7), "other", None),  # agreed, but not a debt case
    }  # fmt: skip
    method = {r["judgment_uid"].rsplit(":", 1)[-1] for t, r in rows if t == "judgment_detail"}
    assert method == {"default", "agreed"}
    name = {r["party_id"]: r["raw_name"] for t, r in rows if t == "party"}
    owed = sorted(name[r["party_id"]] for t, r in rows if t == "judgment_obligor")
    assert owed == ["ANN TESTDEBTOR", "BOB TESTDEBTOR", "CAL TESTDEBTOR"]
    courts = {r["case_number_raw"]: r["court_id"] for t, r in rows if t == "court_case"}
    assert courts["CC-26-04321-A"] == "tx.dallas.county.a"


def test_an_agreed_debt_judgment_binds_the_defendant() -> None:
    entry = {"number": "CC-26-00009-A", "date": "10/02/2026", "kind": "Consumer/Commercial/Debt",
             "section": "AGREED JUDGMENTS", "style": ["TESTBANK NA vs. ANN TEST"]}  # fmt: skip
    rows = _rows(DALLAS, {"judgments": [entry]}, {"judgments": [entry]})  # in two months' reports
    assert [r["judgment_type"] for t, r in rows if t == "judgment"] == ["consent"]
    assert sum(t == "judgment_obligor" for t, _ in rows) == 1


def test_a_date_that_cannot_be_is_an_issue_and_a_skipped_kind_is_left_out() -> None:
    late = {"number": "TEST-1-01", "date": "10/02/2099", "kind": "Motor Vehicle",
            "section": "DEFAULT JUDGMENTS", "style": ["ANN TESTONE vs. BOB TESTTWO"]}  # fmt: skip
    bond = {**late, "number": "TEST-2-01", "date": "10/02/2020",
            "kind": "Other Civil Cases Related to Criminal Matters"}  # fmt: skip
    rows = _rows("tx.angelina.district_civil_judgments", {"judgments": [late, bond]})
    assert [r["issue_code"] for t, r in rows if t == "data_issue"] == ["judgment_date_missing"]
    assert [r["case_number_raw"] for t, r in rows if t == "court_case"] == ["TEST-1-01"]


# -- the site ---------------------------------------------------------------------------------
class _Client:
    def __init__(self, pages: dict[str, bytes]) -> None:
        self.pages, self.asked = pages, list[str]()

    def now(self) -> datetime:
        return AT

    def get(self, url: str) -> Response:
        self.asked.append(url)
        body = self.pages.get(url)
        return Response(url, 404 if body is None else 200, body or b"", "text/html", AT)


SITE = "https://www.dallascounty.org"
FOLDER = "/Assets/uploads/docs/county-clerk/monthly-reporting"
LINKS = [f"{FOLDER}/2026/October-2026-CC-Combined.pdf",
         f"{FOLDER}/2026/September-2026-OCA-Combined.pdf",
         f"{FOLDER}/2026/August-2026-CC-Combined-2.pdf",
         f"{FOLDER}/2025/August-2025-County-Clerk-Courts-at-Law-Combined.pdf"]  # fmt: skip


def _dallas(pages: dict[str, bytes]) -> Any:
    return by_source_id(DALLAS)(_Client(pages))  # type: ignore[call-arg]


def test_partitions_are_the_listed_reports() -> None:
    index = load_config(next(p for p in config_paths() if p.stem == DALLAS)).index
    assert index is not None
    # The December 2025 link points into a folder that answers 403.
    other = [
        "/Assets/uploads/docs/intranet/it-services/forms/December-2025-CC-Combined.pdf",
        "/Assets/uploads/docs/county-clerk/vital-records/Request%202021.pdf",
        LINKS[0],
    ]
    page = "".join(f'<a href="{h}">x</a>' for h in LINKS + other).encode()
    assert [p["file"] for p in _dallas({index: page}).partitions()] == [SITE + h for h in LINKS]
    assert _dallas({index: page}).health().ok
    with pytest.raises(RuntimeError, match="no report listed"):
        list(_dallas({index: b"<html></html>"}).partitions())
    assert not _dallas({}).health().ok


def test_a_poll_reads_the_newest_two(monkeypatch: pytest.MonkeyPatch) -> None:
    index = load_config(next(p for p in config_paths() if p.stem == DALLAS)).index
    assert index is not None
    page = "".join(f'<a href="{h}">x</a>' for h in LINKS).encode()
    monkeypatch.setattr(oca_reports, "page_texts", lambda _pdf: _report())
    adapter = _dallas({index: page} | {SITE + h: b"%PDF" for h in LINKS})
    got = json.loads(adapter.fetch(FetchRequest({"poll": "2026-12-23"})).content)
    assert [r["url"] for r in got["reports"]] == [SITE + h for h in LINKS[:2]]
    one = json.loads(adapter.fetch(FetchRequest({"file": SITE + LINKS[2], "limit": "1"})).content)
    assert len(one["reports"][0]["judgments"]) == 3  # the first of each section and kind
    with pytest.raises(RuntimeError, match="HTTP 404"):
        adapter.fetch(FetchRequest({"file": f"{SITE}/gone.pdf"}))


def test_scrubbed_fixture_keeps_no_name(monkeypatch: pytest.MonkeyPatch) -> None:
    report = _read(monkeypatch, _report())
    raw = canonical_json({"reports": [{"url": "x", **report}]})
    clean = by_source_id(DALLAS).scrub_fixture(raw).decode()  # type: ignore[attr-defined]
    for word in ("TESTDEBTOR", "TESTBANK", "TESTTENANT", "04321"):
        assert word not in clean
    assert "ALL OTHER OCCUPANTS" in clean


@pytest.mark.parametrize("sid", SOURCES)
def test_contract(sid: str, empty_db: Any) -> None:
    files = sorted((ADAPTER_FIXTURES / sid).glob("*.json"))
    check_contract(by_source_id(sid), files, empty_db)


def test_config_needs_one_way_to_find_reports(tmp_path: Path) -> None:
    src = next(p for p in config_paths() if p.stem == DALLAS)
    bad = tmp_path / "x.yaml"
    bad.write_text(src.read_text(encoding="utf-8") + "\nfiles: [https://example.org/a.pdf]\n")
    with pytest.raises(ValueError, match="index page"):
        load_config(bad)
