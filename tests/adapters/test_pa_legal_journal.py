"""Judgments printed in Pennsylvania county legal journals. Offline: made-up lines and pages, and a
fixture that is one live issue with pseudonymized names."""

from __future__ import annotations

import json
from collections.abc import Mapping
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from equity.adapters.base import Fetched, FetchRequest, NormalizedRow
from equity.adapters.http import PoliteClient
from equity.adapters.pa import legal_journal as lj
from equity.adapters.pa.legal_journal import SITE
from equity.adapters.pdf_table import Text
from equity.adapters.registry import by_source_id
from equity.adapters.rows import canonical_json
from equity.config import CONFIG_DIR
from equity.matching.resolve import STATES, debt_kinds

SID = "pa.montgomery.civil_judgments"
AT = datetime(2026, 12, 23, 12, tzinfo=UTC)
CFG = lj.load_config(CONFIG_DIR / "courts_state" / f"{SID}.yaml")
L, M, R, S = 30.2, 39.2, 228.2, 237.2  # the two columns' entry edges and their indents
LINES = [
    (62.0, "EXECUTIONS ISSUED"),
    (L, "ROE, RICHARD - ACME BANK; 202300001; WRIT/EXEC."),
    (62.0, "JUDGMENTS AND LIENS ENTERED"),
    (77.0, "Week Ending December 8, 2026"),
    (70.0, "The Defendant Name Appears"),
    (L, "DOE, JANE: JOHN: ACME WIDGETS LLC - FIRST"),
    (M, "BANK, N.A.; 202600001; Certification of"),
    (M, "Judgment; $1,234.56."),
    (202.0, "— 32 —"),
    (138.0, "Copyright © Montgomery Bar Association 2026"),
    (R, "ROE, RICHARD - COFFEE LLC; 202600002; Complaint in Confession of Judgment; $POSSESSION."),
    (R, "SMITH, ANN - BUILDERS INC; 202600003; Mechanics Lien Claim; $900.00."),
    (R, "UNITED STATES INTERNAL REV. -"),
    (S, "entered claims against:"),
    (R, "Poe, Edgar; 202670001; $3,819. 10."),
    (R, "ABINGTON TWP. - entered municipal claims against:"),
    (R, "Poe, Edgar: Virginia; 202600004; $400.00."),
    (270.0, "LETTERS OF ADMINISTRATION"),
    (R, "NOT, READ - ANYONE; 202600009; Foreign Judgment; $5.00."),
]  # fmt: skip


def _adapter(pages: Mapping[str, bytes] | None = None) -> lj.LegalJournalJudgments:
    def answer(url: str, headers: Any, timeout: float) -> tuple[int, bytes, str]:
        if url.endswith("/robots.txt"):
            return 404, b"", "text/plain"
        return 200, (pages or {})[url], "text/html"

    client = PoliteClient(transport=answer, min_interval_s=0, now=lambda: AT)
    return by_source_id(SID)(client=client)  # type: ignore[call-arg, return-value]


def adapter_issues(fetched: Fetched) -> list[str]:
    return [i["issue"] for i in json.loads(fetched.content)["issues"]]


def _normalize(body: Mapping[str, Any]) -> dict[str, list[dict[str, Any]]]:
    content = canonical_json({"issues": [{"issue": "x", **body}]})
    fetched = Fetched(SID, "https://x.test/a.pdf", AT, 200, content, "application/json")
    return _rows(list(_adapter().normalize(fetched)))


def _rows(rows: list[NormalizedRow]) -> dict[str, list[dict[str, Any]]]:
    out: dict[str, list[dict[str, Any]]] = {}
    for r in rows:
        out.setdefault(r.table, []).append(dict(r.row))
    return out


def test_the_section_is_read_entry_by_entry() -> None:
    body = lj.read_section(LINES, CFG.entry_edges, CFG)
    assert (body["unread"], body["left_out"]) == (0, 1)  # the mechanics lien claim
    got = [(e["number"], e["kind"], e["amount"], e["creditors"]) for e in body["entries"]]
    assert got == [
        ("202600001", "CERTIFICATION OF JUDGMENT", "1234.56", ["FIRST BANK, N.A."]),
        ("202600002", "COMPLAINT IN CONFESSION OF JUDGMENT", None, ["COFFEE LLC"]),
        ("202670001", "FEDERAL TAX LIEN", "3819.10", ["UNITED STATES INTERNAL REV."]),
        ("202600004", "MUNICIPAL CLAIM", "400.00", ["ABINGTON TWP."]),
    ]
    assert body["entries"][0]["debtors"] == ["DOE, JANE", "DOE, JOHN", "ACME WIDGETS LLC"]
    assert body["entries"][1]["amount_word"] == "POSSESSION"
    assert {e["week_ending"] for e in body["entries"]} == {"2026-12-08"}


def test_an_entry_may_end_in_a_word_instead_of_an_amount() -> None:
    word = "DOE, JANE - Inn, L.P.; 202000001; Complaint In Confession of Judgment; WRIT/EXEC."
    body = lj.read_section([*LINES[2:4], (L, word), (L, f"{word[:-10]}unclear.")],
                           CFG.entry_edges, CFG)  # fmt: skip
    got = [(e["kind"], e["amount"], e["amount_word"]) for e in body["entries"]]
    assert got == [("COMPLAINT IN CONFESSION OF JUDGMENT", None, "WRIT/EXEC")]
    assert body["unread"] == 1


def test_an_entry_that_does_not_read_is_counted_and_a_missing_section_raises() -> None:
    lines = [*LINES[2:4], (L, "DOE, JANE; no number here; $5.00."), (L, "DOE; 202600005; $5.00.")]
    body = lj.read_section(lines, CFG.entry_edges, CFG)
    assert (body["entries"], body["unread"]) == ([], 2)  # the second names no creditor
    with pytest.raises(ValueError, match="no section"):
        lj.read_section(LINES[:2], CFG.entry_edges, CFG)


def test_an_issue_without_the_section_is_logged_only_when_its_neighbours_are_there() -> None:
    lines = [LINES[0], LINES[1], (62.0, "SUITS BROUGHT"), (77.0, "Week Ending December 17, 2021")]
    body = lj.read_section(lines, CFG.entry_edges, CFG)
    assert (body["entries"], body["not_printed"]) == ([], ["2021-12-17"])
    for changed in (lines[2:], lines[:2], [*lines, (62.0, "Judgments and Liens")]):
        with pytest.raises(ValueError, match="no section"):
            lj.read_section(changed, CFG.entry_edges, CFG)


def test_an_issue_printed_without_any_court_list_is_logged() -> None:
    lines = [
        (30.0, "ESTATE NOTICES"),
        (30.0, "Doe, Jane, late of Abington."),
        (47.0, "Executions, Judgments & Liens, Suits Brought,"),
    ]
    body = lj.read_section(lines, CFG.entry_edges, CFG)
    rows = _normalize(body)
    assert [r["issue_code"] for r in rows["data_issue"]] == ["issue_without_court_lists"]
    with pytest.raises(ValueError, match="no section"):
        lj.read_section([*lines, (62.0, "SUITS BROUGHT")], CFG.entry_edges, CFG)


def test_an_issue_put_up_without_its_file_is_logged() -> None:
    page = f"{SITE}/legal-ads/{CFG.slug}/Vol.-1"
    empty = _adapter({page: b'<a href="x/../journals/pdf/">PDF</a>'})
    _, body = empty.read_issue("Vol.-1")
    rows = _normalize(body)
    assert [r["issue_code"] for r in rows["data_issue"]] == ["issue_not_posted"]
    gone = _adapter({page: f'<a href="{SITE}/x/../journals/pdf/a.pdf">'.encode(),
                     f"{SITE}/journals/pdf/a.pdf": b"<html><title>Page Not Found - X"})  # fmt: skip
    assert gone.read_issue("Vol.-1")[1]["not_posted"]
    with pytest.raises(RuntimeError, match="links no PDF"):
        _adapter({page: b"<a href='/'>Home</a>"}).read_issue("Vol.-1")


def test_a_week_that_missed_the_press_is_an_issue_not_a_failure() -> None:
    lines = [*LINES[2:4], (260.0, "Not available during time of print."), (62.0, "SUITS BROUGHT")]
    body = lj.read_section(lines, CFG.entry_edges, CFG)
    assert (body["entries"], body["unread"], body["not_printed"]) == ([], 0, ["2026-12-08"])
    rows = _normalize(body)
    assert [r["issue_code"] for r in rows["data_issue"]] == ["week_not_printed"]
    assert "judgment" not in rows


def test_runs_that_touch_are_one_word() -> None:
    runs = [Text(10, 5, "PERKIOMEN V", 1, 60), Text(58.7, 5, "ALLEY", 1, 80), Text(83, 5, "TWP", 1)]
    assert lj.join_runs(runs) == "PERKIOMEN VALLEY TWP"


def test_a_page_set_on_a_wider_margin_is_moved_back() -> None:
    usual = [30.2] * 9 + [39.2] * 9 + [228.2] * 9
    assert lj.page_shift(usual, CFG.entry_edges) == 0
    assert lj.page_shift([x + 21 for x in usual], CFG.entry_edges) == 21
    indented = [51.0] * 9 + [60.0] * 60 + [249.0] * 7 + [258.0] * 57
    assert lj.page_shift(indented, CFG.entry_edges) == 21
    assert lj.page_shift([47.0] * 20, CFG.entry_edges) == 0  # an advertisement, not two columns


def test_a_line_out_of_place_counts_as_unread() -> None:
    body = lj.read_section([*LINES[2:8], (51.0, "Doe, Jane - a line")], CFG.entry_edges, CFG)
    assert (len(body["entries"]), body["unread"]) == (1, 1)


def test_rows_of_a_judgment() -> None:
    rows = _normalize(lj.read_section(LINES, CFG.entry_edges, CFG))
    j = {r["judgment_uid"]: r for r in rows["judgment"]}
    first = j["pa.montgomery:2026-00001:J1"]
    assert (first["entered_on"], first["principal"]) == (date(2026, 12, 8), Decimal("1234.56"))
    assert j["pa.montgomery:2026-00002:J1"]["principal"] is None
    assert j["pa.montgomery:2026-70001:J1"]["judgment_type"] == "other"
    assert len([o for o in rows["judgment_obligor"]
                if o["judgment_uid"] == first["judgment_uid"]]) == 3  # fmt: skip
    detail = {r["judgment_uid"]: r["entry_method"] for r in rows["judgment_detail"]}
    assert detail["pa.montgomery:2026-00002:J1"] == "confession"
    assert {r["filing_kind"] for r in rows["judgment_lien_filing"]} == {
        "certified_copy",
        "docketed",
    }
    assert "data_issue" not in rows
    parties = {p["party_id"] for p in rows["party"]}
    assert {r["party_id"] for r in rows["case_party"]} == parties


def test_one_number_with_one_amount_is_one_judgment() -> None:
    e = {"number": "202600007", "week_ending": "2026-12-08", "kind": "SOMETHING NEW",
         "amount": "10.00", "amount_word": None, "creditors": ["ACME LLC"]}  # fmt: skip
    same = [{**e, "debtors": ["DOE, JANE"]}, {**e, "debtors": ["ROE, JO"]}]
    rows = _normalize({"entries": [*same, {**e, "amount": "20.00", "debtors": ["DOE, JANE"]}]})
    assert [r["principal"] for r in rows["judgment"]] == [Decimal("10.00"), Decimal("20.00")]
    assert len(rows["judgment_obligor"]) == 3
    assert {r["issue_code"] for r in rows["data_issue"]} == {"case_category_unmapped"}


def test_issues_are_planned_once_back_to_the_oldest() -> None:
    base = f"{lj.SITE}/legal-ads/montgomery-county"
    link = '<a href="' + base + '/{}">x</a><a href="' + base + '/page/2">2</a>'

    def page(*slugs: str) -> bytes:
        return "".join(link.format(s) for s in slugs).encode()

    new, again, old = "M-Vol.-163,-Issue-51", "M,-Vol.-163,-Issue-51", "M-Vol.-153,-Issue-50"
    first = "M-Vol.-153,-Issue-51"
    adapter = _adapter({base: page(new, again, "Special"), f"{base}/page/2": page(first, old),
                        f"{base}/page/3": page("M-Vol.-153,-Issue-49")})  # fmt: skip
    assert [p["issue"] for p in adapter.partitions()] == [new, "Special", first]
    with pytest.raises(RuntimeError, match="lists no issues"):
        list(_adapter({base: b""}).partitions())


def test_a_poll_reads_the_newest_issues(monkeypatch: pytest.MonkeyPatch) -> None:
    base = f"{lj.SITE}/legal-ads/montgomery-county"
    slugs = [f"M-Vol.-163,-Issue-{n}" for n in range(51, 41, -1)]
    pages = {base: "".join(f'<a href="{base}/{s}">' for s in slugs).encode()}
    for s in slugs:
        pages[f"{base}/{s.replace(',', '%2C')}"] = (
            f'<object data="{lj.SITE}/../journals/pdf/{s[-2:]}.pdf#view">'.encode())  # fmt: skip
        pages[f"{lj.SITE}/journals/pdf/{s[-2:]}.pdf"] = b"%PDF"
    monkeypatch.setattr(lj, "column_lines", lambda pdf, split, edges: LINES)
    fetched = _adapter(pages).fetch(FetchRequest({"poll": AT.isoformat()}))
    rows = _rows(list(_adapter().normalize(fetched)))
    assert fetched.request == base
    assert len(rows["judgment"]) == 4  # the same entries in four issues are one judgment each
    assert adapter_issues(fetched) == slugs[:4]


def test_registered_and_matched() -> None:
    assert debt_kinds()[SID] == "court_judgment"
    assert SID in STATES["PA"]["courts"]
    fixture = Path(__file__).resolve().parents[1] / "fixtures" / "adapters" / SID
    assert any(fixture.iterdir())
