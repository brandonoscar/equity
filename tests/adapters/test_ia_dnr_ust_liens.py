"""Iowa DNR UST Fund liens: a PDF table whose wrapped cells print above the lien number's line,
read as one block per row (config/liens/ia.dnr.ust_liens.yaml). Offline."""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from equity.adapters.base import Fetched, FetchRequest
from equity.adapters.registry import by_source_id
from equity.matching.resolve import debt_kinds

from .test_liens import _client, _pdf

SOURCE = "ia.dnr.ust_liens"
FIX = Path(__file__).parents[1] / "fixtures" / "adapters" / SOURCE

# Two rows laid out as the 2026-10-23 list prints them (x, y as in the PDF): the filed date
# and its 'renewed' line, the owner's first name and the street line sit above the row's
# main line; the footer cites the lien statute.
LINES = [
    (67.6, 619.9, "Lien #"), (116.2, 619.9, "County"), (409.3, 619.9, "Lien Amount"),
    (466.8, 595.7, "2/16/2007; "), (310.8, 585.0, "ANN Q. "), (470.6, 585.0, "renewed "),
    (514.1, 585.0, "Book 6, Pg "), (63.4, 574.3, "0702023"), (107.4, 574.3, "Montgomery"),
    (162.6, 574.3, "8607574"), (209.2, 574.3, "15013"), (252.1, 574.3, "Testville IA "),
    (315.1, 574.3, "TESTOWNER"), (360.8, 574.3, "10/30/2006"), (416.2, 574.3, "$2,795.00"),
    (470.3, 574.3, "1/9/2017"), (523.9, 574.3, "275-6"),
    (466.8, 560.3, "5/17/2007;  "), (250.3, 549.6, "100 Test "), (470.6, 549.6, "renewed "),
    (513.4, 549.6, "Book 2017 - "), (63.4, 538.9, "0704025"), (119.8, 538.9, "Tama"),
    (162.6, 538.9, "9017159"), (209.2, 538.9, "14005"), (248.9, 538.9, "St., Chelsea"),
    (304.8, 538.9, "TESTOWNER B"), (363.2, 538.9, "12/7/2006"), (413.9, 538.9, "$17,839.00"),
    (468.0, 538.9, "4/28/2017"), (525.2, 538.9, "1371"),
    (115.4, 473.8, "LIEN REFERENCE:  SECTION 424.11, CODE 2016"),
]  # fmt: skip


def rows(content: bytes | None = None) -> list[tuple[str, dict[str, Any]]]:
    cls: Any = by_source_id(SOURCE)
    if content is None:
        a = cls(_client({"/media/8397/download": _pdf(LINES)}))
        fetched = a.fetch(FetchRequest({"file": "all"}))
    else:
        a = cls()
        fetched = Fetched(SOURCE, "x", datetime(2026, 12, 15, tzinfo=UTC), 200, content, "")
    return [(r.table, dict(r.row)) for r in a.normalize(fetched)]


def test_ust_liens_read_wrapped_rows_and_the_recorded_fixture() -> None:
    out = rows()
    inst = {r["instrument_number"]: r for t, r in out if t == "instrument"}
    assert sorted(inst) == ["0702023", "0704025"]
    first, second = inst["0702023"], inst["0704025"]
    assert (first["recorded_on"], first["principal_amount"]) == (date(2007, 2, 16),
                                                                 Decimal("2795.00"))  # fmt: skip
    assert (second["recorded_on"], second["principal_amount"]) == (date(2007, 5, 17),
                                                                   Decimal("17839.00"))  # fmt: skip
    assert {r["doc_type"] for r in inst.values()} == {"STATUTORY_LIEN"}
    assert (first["jurisdiction"], second["jurisdiction"]) == ("19137", "19171")
    assert second["legal_desc_raw"] == "100 Test St., Chelsea, IA"
    names = {r["raw_name"] for t, r in out if t == "party"}
    creditor = "Iowa Underground Storage Tank Fund Program"
    assert names == {"ANN Q. TESTOWNER", "TESTOWNER B", creditor}
    roles = sorted(r["role"] for t, r in out if t == "instrument_party")
    assert roles == ["creditor", "creditor", "debtor", "debtor"]
    addr = [(r["line1"], r["city"]) for t, r in out if t == "address"]
    assert ("100 TEST ST", "CHELSEA") in addr
    assert debt_kinds()[SOURCE] == "statutory_lien"
    # The recorded list (three liens, names and streets pseudonymized) normalizes the same way.
    fixture = rows(next(FIX.glob("*.json")).read_bytes())
    recorded = [r for t, r in fixture if t == "instrument"]
    assert len(recorded) == 3 and {r["doc_type"] for r in recorded} == {"STATUTORY_LIEN"}
    assert all(r["principal_amount"] > 0 and r["recorded_on"].year == 2007 for r in recorded)
