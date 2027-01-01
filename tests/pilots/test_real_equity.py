"""Golden equity cases run through the platform's OWN netting logic.

Gross equity by value source is computed in production by equity.forensic.equity_by_value: each
value less the stated principal of the open (unreleased) mortgages and deeds of trust. That
function is pure (it takes a value list and a doc list), so these golden cases call it directly and
assert the netted figure and the "mortgage states no amount" flag per source. All values here are
synthetic round figures — no real lead data.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from equity import forensic

HERE = Path(__file__).parent
CASES: list[dict[str, Any]] = json.loads((HERE / "golden_equity.json").read_text())["cases"]


def test_equity_by_value_matches_the_real_forensic_logic() -> None:
    wrong: list[str] = []
    for c in CASES:
        rows = forensic.equity_by_value(c["values"], c["docs"])
        by_source = {r["source_id"]: r for r in rows}
        for want in c["expect"]:
            r = by_source.get(want["source_id"])
            if r is None:
                wrong.append(f"{c['id']}: no row for source {want['source_id']}")
                continue
            if r["value_less_open_mortgages"] != want["value_less"]:
                wrong.append(
                    f"{c['id']}/{want['source_id']}: value_less "
                    f"{r['value_less_open_mortgages']}, expected {want['value_less']}"
                )
            if r["open_mortgages_without_amount"] != want["without_amount"]:
                wrong.append(
                    f"{c['id']}/{want['source_id']}: without_amount "
                    f"{r['open_mortgages_without_amount']}, expected {want['without_amount']}"
                )
    assert not wrong, "equity_by_value disagrees with recorded cases:\n" + "\n".join(wrong)


def test_equity_fixtures_are_synthetic() -> None:
    # doc types must be real ontology values; amounts are round synthetic figures, never real.
    allowed_doc_types = {"MORTGAGE", "DEED_OF_TRUST", "DEED", "LAND_CONTRACT", "TAX_LIEN_STATE"}
    for c in CASES:
        for d in c["docs"]:
            assert d["doc_type"] in allowed_doc_types, f"{c['id']} bad doc_type {d['doc_type']}"
            assert d["amount"] is None or float(d["amount"]) % 1 == 0, f"{c['id']} non-round amount"
