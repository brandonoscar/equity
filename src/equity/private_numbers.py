"""Social Security numbers an office printed by mistake: cut before anything is saved.

Owner instruction 2026-12-24: such a number is never stored, and the office is to be told. Every
source's rows pass through `cut` (equity.ingest.load_fetched), which removes

  * a number labelled as one ("SSN 123...", "Social Security No. XXX-XX-1234"), in any text, and
  * a number in the format 3-2-4 digits, in a name. (Parcel and case numbers use that format
    too, so outside names an unlabelled one is left alone.)

Each row that held one gets a `private_number_removed` data_issue: the source, the table and the
column, never the number. It is how the office to tell is found.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any

PROVENANCE = ("source_record_id", "source_id", "jurisdiction", "record_key", "source_uri",
              "retrieved_at", "content_sha256")  # fmt: skip
ISSUE = "private_number_removed"
REMOVED = "NUMBER REMOVED"  # a name that was nothing but the number

LABELLED = re.compile(
    r"\b(?:SSN|S\.S\.N\.?|SOC(?:IAL)?\.?\s?SEC(?:URITY)?\b\.?(?:\s?(?:NO|NUM|NUMBER)\b\.?)?)"
    r"[\s:.#]*[0-9X*][0-9X*-]{3,}",
    re.I,
)
# 000, 666 and 900-999 are never issued as the first part, nor 00 and 0000 as the others.
FORMAT = re.compile(
    r"(?<![0-9A-Za-z.-])(?!000|666|9)[0-9]{3}([- ])(?!00)[0-9]{2}\1(?!0000)[0-9]{4}(?![0-9A-Za-z-])"
)
NAME = re.compile(r"name|caption|care_of|vesting_raw")
IDS = re.compile(r"(?:_uid|_id|_key|_hash|_uri|_sha256)$")


def _clean(value: Any, name: bool) -> Any:
    if isinstance(value, str):
        out = LABELLED.sub(" ", value)
        if name:
            out = FORMAT.sub(" ", out)
        return value if out == value else re.sub(r"\s+", " ", out).strip(" ,;:#-")
    if isinstance(value, Mapping):
        return {k: _clean(v, name or bool(NAME.search(str(k)))) for k, v in value.items()}
    if isinstance(value, list):
        return [_clean(v, name) for v in value]
    return value


def cut(table: str, row: dict[str, Any]) -> dict[str, Any] | None:
    """Clean the row in place; the data_issue row to store when a number was cut."""
    held = []
    for column, value in row.items():
        if value is None or IDS.search(column):
            continue
        name = bool(NAME.search(column))
        clean = _clean(value, name)
        if clean != value:
            row[column] = clean if clean or not name else REMOVED
            held.append(column)
    if not held or any(row.get(k) is None for k in PROVENANCE):
        return None
    return {"issue_code": ISSUE, "target_table": table, "detail": {"columns": held},
            **{k: row[k] for k in PROVENANCE}}  # fmt: skip
