"""The links from a later filing to the filings it names (lien config `amendments`).

A partial release says which parcel it frees; the schema refuses an instrument_ref of type
partial_release without one (V0004). Filing offices print none (Connecticut's UCC partial
releases free some collateral, not land), so no link is stored: the filing stays as a
PARTIAL_RELEASE document and a data_issue names the filing it was filed on, as New York City's
register does (equity.adapters.ny.acris). It is never stored as a full release.
"""

from __future__ import annotations

from collections.abc import Iterator

from equity.adapters.base import NormalizedRow
from equity.adapters.rows import RecordContext


def amendment_refs(
    ctx: RecordContext, from_uid: str, originals: list[str], ref_type: str
) -> Iterator[NormalizedRow]:
    for to_uid in originals:
        if ref_type == "partial_release":
            yield ctx.fact(
                "data_issue", issue_code="partial_release_scope_ambiguous",
                target_table="instrument_ref",
                detail={"instrument_uid": from_uid, "target": to_uid, "parcels": 0},
            )  # fmt: skip
            continue
        yield ctx.fact(
            "instrument_ref", from_uid=from_uid, to_uid=to_uid, ref_type=ref_type,
            scope_parcel_uid=None, method="index_xref",
        )  # fmt: skip
