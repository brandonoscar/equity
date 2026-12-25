"""Mortgages printed in the Carbon County (PA) Law Journal. Offline: made-up lines, and a fixture
that is one live issue with pseudonymized names."""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

import pytest

from equity.adapters.base import Fetched, FetchRequest
from equity.adapters.http import PoliteClient
from equity.adapters.pa import carbon_journal as cj
from equity.adapters.pa.legal_journal import SITE
from equity.adapters.registry import by_source_id
from equity.adapters.rows import canonical_json

SID = "pa.carbon.journal_mortgages"
AT = datetime(2026, 12, 23, 12, tzinfo=UTC)
CFG = cj.load_config()
LINES = [
    (4, 69.0, "ESTATE NOTICES"),
    (5, 105.0, "MORTGAGES"),
    (5, 81.0, "The name of the mortgagor"),
    (5, 69.0, "appears first, followed by mortgagee, and"),
    (5, 69.0, "date of recording."),
    (5, 69.0, "DOE, JANE A., JR., Mort-"),
    (5, 81.0, "gage Example Inc., E. Penn, $60,-"),
    (5, 81.0, "000.00, 03/18/"),
    (5, 81.0, "24"),
    (5, 212.0, "12"),
    (5, 222.0, "ACME WIDGETS LLC, LENDER 4"),
    (5, 234.0, "LLC, Lehighton $85,000.00, 05/06/25"),
    (5, 222.0, "McROE, JOHN, Secretary of Housing, Kidder, $83,-951.00, 12/01/16"),
    (5, 222.0, "ROE, NO AMOUNT, Kidder, 05/06/25"),
]


def _adapter(pages: dict[str, bytes] | None = None) -> cj.CarbonJournalMortgages:
    def answer(url: str, headers: Any, timeout: float) -> tuple[int, bytes, str]:
        if url.endswith("/robots.txt"):
            return 404, b"", "text/plain"
        return 200, (pages or {})[url], "text/html"

    client = PoliteClient(transport=answer, min_interval_s=0, now=lambda: AT)
    return cj.CarbonJournalMortgages(client=client)


def test_entries_are_read_across_broken_lines() -> None:
    body = cj.read_mortgages(LINES, CFG.entry_edges)
    got = [(e["borrower"], e["lender"], e["place"], e["amount"], e["recorded"])
           for e in body["entries"]]  # fmt: skip
    assert got == [
        ("DOE, JANE A., JR.", "Mortgage Example Inc.", "E. Penn", "60000.00", "2024-03-18"),
        ("ACME WIDGETS LLC", "LENDER 4 LLC", "Lehighton", "85000.00", "2025-05-06"),
        ("McROE, JOHN", "Secretary of Housing", "Kidder", "83951.00", "2016-12-01"),
    ]
    assert body["unread"] == 1


def test_the_list_ends_at_the_next_heading() -> None:
    more = [(6, 132.0, "CARBON COUNTY LAW JOURNAL"), (6, 222.0, "ROE, ANN, Bank, Kidder, $1.00,"),
            (6, 234.0, "05/06/25"), (7, 160.0, "SEARCH UNCLAIMED PROPERTY"),
            (7, 78.0, "Doe Jane")]  # fmt: skip
    body = cj.read_mortgages([*LINES, *more], CFG.entry_edges)
    assert (len(body["entries"]), body["unread"]) == (4, 1)


def test_an_opinion_right_after_the_list_is_not_an_entry() -> None:
    opinion = [(6, 81.0, "Criminal Law"), (6, 69.0, "The court held"), (6, 81.0, "that.")]
    body = cj.read_mortgages([*LINES[:-1], *opinion], CFG.entry_edges)
    assert (len(body["entries"]), body["unread"]) == (3, 0)
    # Between entries, text that belongs to none is still counted.
    body = cj.read_mortgages([*LINES[:-1], *opinion, LINES[-2]], CFG.entry_edges)
    assert (len(body["entries"]), body["unread"]) == (4, 1)


def test_a_heading_with_nothing_under_it_is_an_empty_list() -> None:
    top = next(i for i, x in enumerate(LINES) if x[2].endswith("recording.")) + 1
    ad = [(7, 160.0, "SEARCH UNCLAIMED PROPERTY"), (7, 73.0, "Doe Jane")]
    body = cj.read_mortgages([*LINES[:top], *ad], CFG.entry_edges)
    assert body == {"entries": [], "unread": 0, "list_empty": True}


def test_an_issue_without_the_list_is_empty_and_a_changed_list_raises() -> None:
    assert cj.read_mortgages(LINES[:1], CFG.entry_edges) == {"entries": [], "unread": 0}
    with pytest.raises(ValueError, match="does not open"):
        cj.read_mortgages(LINES[:3], CFG.entry_edges)


def test_a_double_name_keeps_its_hyphen() -> None:
    assert cj.run_on("DOE-", "ROE, JANE") == "DOE-ROE, JANE"


def test_rows_of_a_mortgage() -> None:
    body = cj.read_mortgages(LINES, CFG.entry_edges)
    issue = {"issue": "Carbon-County-Vol.-XXVI-No.-51", **body}
    content = canonical_json({"issues": [issue, issue]})  # a reprint is one mortgage
    fetched = Fetched(SID, "https://x.test/", AT, 200, content, "application/json")
    rows: dict[str, list[dict[str, Any]]] = {}
    for r in _adapter().normalize(fetched):
        rows.setdefault(r.table, []).append(dict(r.row))
    assert len(rows["instrument"]) == 2  # the 2016-12-01 one is before the window
    i = rows["instrument"][0]
    assert (i["doc_type"], i["principal_amount"], i["recorded_on"]) == (
        "MORTGAGE", Decimal("60000.00"), date(2024, 3, 18))  # fmt: skip
    assert (i["instrument_number"], i["book_type"], i["book"], i["page"]) == (
        None, "law_journal", "Carbon County Vol. XXVI No. 51", "5")  # fmt: skip
    assert {p["role"] for p in rows["instrument_party"]} == {"borrower", "lender"}


def test_a_poll_reads_the_newest_issues(monkeypatch: pytest.MonkeyPatch) -> None:
    base = f"{SITE}/legal-ads/carbon-county"
    slugs = [f"C-Vol.-XXVI-No.-{n}" for n in range(51, 44, -1)]
    pages = {base: "".join(f'<a href="{base}/{s}">' for s in slugs).encode()}
    for s in slugs:
        pages[f"{base}/{s}"] = f'<object data="{SITE}/x/../journals/pdf/{s}.pdf#a">'.encode()
        pages[f"{SITE}/journals/pdf/{s}.pdf"] = b"%PDF"
    pages[f"{base}/page/2"] = b""
    monkeypatch.setattr(cj, "page_lines", lambda pdf, split: LINES)
    adapter = _adapter(pages)
    assert [p["issue"] for p in adapter.partitions()] == slugs
    fetched = adapter.fetch(FetchRequest({"poll": AT.isoformat()}))
    assert [i["issue"] for i in cj.json.loads(fetched.content)["issues"]] == slugs[:4]


def test_registered() -> None:
    assert by_source_id(SID) is cj.CarbonJournalMortgages
    assert _adapter().source_row()["kind"] == "recorder"
