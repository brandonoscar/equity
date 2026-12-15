"""Liens ahead of a claim on its debtor's linked parcels, for the intake sheet.

For each auto-linked parcel (lead_export: `parcels`), the search index's lien stack
(equity.forensic.priority_stack) lists every encumbrance recorded against the parcel. Ahead
of a claim are the open ones (no recorded release) that are tax liens or were recorded on or
before the claim's date (same day counts as ahead: the order is unknown), and any delinquent
property tax listing (ahead at an amount the list does not state). Each counts at its stated
amount, the buyer's rule ("every lien ahead at its stated maximum until a document proves
less"); one with no stated amount is listed as unknown, never guessed.

    liens_ahead    per parcel: count, the known amount ahead, the ids with no amount
    net_equity     per parcel: value as the source gives it (tax year) minus the known
                   amount ahead, only when every amount ahead is known

Recording order is not always priority (purchase-money mortgages, federal tax liens): the
lien stack's note says so, and the sheet says to confirm with a title search.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from typing import Any

from equity import forensic

TAX_LIENS = forensic.TAX_LIENS
Stack = Callable[[str], dict[str, Any]]


def ahead(stack: dict[str, Any], as_of: str | None) -> dict[str, Any]:
    """The open encumbrances and tax listings ahead of a claim dated `as_of` on one parcel."""
    docs = [d for d in stack.get("encumbrances") or [] if not d.get("released")]
    senior = [
        d
        for d in docs
        if d.get("doc_type") in TAX_LIENS
        or as_of is None
        or (d.get("recorded_on") is not None and str(d["recorded_on"]) <= as_of)
    ]
    known = sum(float(d["amount"]) for d in senior if d.get("amount") is not None)
    unknown = [str(d["instrument_uid"]) for d in senior if d.get("amount") is None]
    unknown += [
        f"{t['source_id']}:{t.get('certificate_no') or 'delinquent'}"
        for t in stack.get("tax_delinquencies") or []
    ]
    value = stack.get("value")
    net = round(float(value) - known, 2) if value is not None and not unknown else None
    return {
        "parcel": stack.get("parcel_uid"),
        "count": len(senior) + len(stack.get("tax_delinquencies") or []),
        "known": round(known, 2),
        "unknown": unknown,
        "value": value,
        "tax_year": stack.get("value_tax_year"),
        "net": net,
    }


def describe(rows: Iterable[dict[str, Any]]) -> tuple[str, str]:
    """(liens ahead text, net equity text) for the sheet, one clause per parcel."""
    liens, equity = [], []
    for a in rows:
        text = f"{a['parcel']}: {a['count']} ahead, ${a['known']:,.0f} stated"
        if a["unknown"]:
            text += f", amount not stated for {', '.join(a['unknown'])}"
        liens.append(text)
        if a["net"] is not None:
            year = f" (tax year {a['tax_year']})" if a["tax_year"] else ""
            less = f"less ${a['known']:,.0f} = ${a['net']:,.0f}"
            equity.append(f"{a['parcel']}: ${a['value']:,.0f}{year} {less}")
    return "; ".join(liens), "; ".join(equity)


def fill(rows: list[dict[str, Any]], stack: Stack) -> int:
    """Add the index's liens ahead to liens_ahead and fill net_equity on rows with linked
    parcels; returns rows filled."""
    n = 0
    for r in rows:
        parcels = [p for p in str(r.get("parcels") or "").split("; ") if p]
        if not parcels:
            continue
        as_of = r.get("entry_date") or r.get("first_lien_date")
        found = [ahead(stack(p), str(as_of) if as_of else None) for p in parcels]
        text, net = describe(found)
        # After the run's own liens ahead (equity.matching.liens_ahead), never in their place.
        r["liens_ahead"] = "; ".join(
            x for x in (r.get("liens_ahead"), f"search index: {text}") if x
        )
        r["net_equity"] = net or None
        n += 1
    return n
