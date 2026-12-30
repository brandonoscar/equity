"""Which printed dates cannot be true, and how to read a table without ordering by one.

A county index holds deeds recorded in the year 7202, judgments entered in 3036 and dates of
0001-01-01. Such a value is kept as printed (the column, and a data_issue `impossible_date`), but
it must never decide which lien came first, which deed is the latest or whether a debt has expired.

RULES names every date column of every fact table, by what it can be:

  PAST    something that happened: 1700 up to the day the file was read (a day's slack for time
          zones)
  AHEAD   something that can lie ahead: a maturity, a deadline, the end of a term: up to 100 years
  OURS    set by a loader or a rule, never printed: not checked

A real sale date stays: the listing of a coming sheriff or foreclosure sale (SALE_DOCS, SALE_LISTS)
may be dated up to three years after it was read.

    issues(by_table)        the data_issue rows of one fetch, before it is loaded
    cleaned(table, src, c)  SQL for a table's rows with every impossible date read as NULL
    impossible(...)         the same rule for one value
    latest(column, table)   SQL for a run's as_of date: the last record up to today

An unknown date (NULL) is what every query already handles: `NULLS LAST`, never before or after
another date, and "unknown" in the expiry rules.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from datetime import date, datetime, timedelta
from typing import Any

OLDEST = date(1700, 1, 1)
SLACK = 1  # days after the file was read
SALE_AHEAD = 3 * 366
TERM_AHEAD = 100 * 366

PAST, AHEAD, OURS = "past", "ahead", "ours"
ISSUE = "impossible_date"

# A listing of a coming sale: its recorded_on is the day of the sale. A lis pendens is one only
# in a list of sales; in a recorder's index it was recorded.
SALE_DOCS = ("EXECUTION", "NOTICE_OF_SALE")
SALE_LISTS = ("LIS_PENDENS", "%sale%")  # doc_type, source_id LIKE

RULES: dict[str, dict[str, str]] = {
    "area_fact": {"period_start": AHEAD, "period_end": AHEAD},
    "bankruptcy": {"petition_on": PAST, "discharge_on": PAST, "dismissed_on": PAST,
                   "converted_on": PAST},
    "bankruptcy_event": {"event_date": PAST},
    "business": {"formed_on": AHEAD, "status_date": AHEAD, "valid_from": AHEAD,
                 "valid_to": AHEAD},
    "business_role": {"valid_from": AHEAD, "valid_to": AHEAD},
    "claim_holder": {"held_from": PAST},
    "clock_event": {"event_date": PAST},
    "court_case": {"filed_on": PAST, "closed_on": PAST},
    "death_record": {"death_date": PAST, "listed_on": PAST},
    "docket_entry": {"entry_date": PAST},
    "env_site": dict.fromkeys(
        ("cimc_refreshed_on", "fec_last_case_on", "last_formal_action_on",
         "last_informal_action_on", "last_inspection_on", "last_penalty_on",
         "npl_construction_completed_on", "npl_deleted_on", "npl_listed_on", "npl_noid_on",
         "npl_proposed_on"), PAST),
    "env_site_boundary": {"created_on": PAST, "last_changed_on": PAST},
    "facility": {"valid_from": AHEAD, "valid_to": AHEAD},
    "flood_hazard_area": {"package_date": PAST},
    "flood_map_panel": {"eff_date": AHEAD, "package_date": PAST, "pre_date": AHEAD},
    "forced_sale": {"held_on": PAST, "scheduled_on": AHEAD, "redemption_deadline": AHEAD,
                    "surplus_claim_deadline": AHEAD},
    "instrument": {"recorded_on": PAST, "executed_on": PAST, "maturity_date": AHEAD},
    "instrument_fact": {"value_date": AHEAD},
    "judgment": {"entered_on": PAST},
    "judgment_detail": {"appeal_filed_on": PAST, "served_on": PAST, "vacate_motion_on": PAST},
    "judgment_event": {"event_date": PAST},
    "judgment_lien_filing": {"filed_on": PAST},
    "oil_gas_well": {"completion_date": PAST, "last_production_date": PAST, "permit_date": PAST,
                     "plug_date": PAST, "spud_date": PAST, "status_date": PAST},
    "owner_snapshot": {"observed_on": OURS},
    "ownership_period": {"valid_from": PAST, "valid_to": AHEAD},
    "parcel_assessment": {"valid_from": OURS, "valid_to": OURS},
    "parcel_geometry": {"valid_from": OURS, "valid_to": OURS},
    "parcel_lender_listing": {"observed_on": OURS},
    "record_coverage": {"covered_from": PAST, "covered_to": PAST, "refreshed_on": OURS},
    "surplus_claim": {"filed_on": PAST, "paid_on": PAST},
    "tax_bill": {"as_of": OURS, "first_half_paid_on": PAST, "second_half_paid_on": PAST},
    "tax_delinquency_snapshot": {"observed_on": OURS},
    "tax_sale_event": {"event_date": AHEAD},
    "title_vesting": {"valid_from": OURS, "valid_to": OURS},
    "value_estimate": {"as_of": OURS},
}  # fmt: skip


def _ahead(rule: str, table: str, column: str, doc_type: str, source_id: str) -> int:
    if rule == AHEAD:
        return TERM_AHEAD
    if (table, column) == ("instrument", "recorded_on") and (
        doc_type in SALE_DOCS
        or (doc_type == SALE_LISTS[0] and SALE_LISTS[1].strip("%") in source_id)
    ):
        return SALE_AHEAD
    return SLACK


def _day(value: Any) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def impossible(table: str, column: str, value: Any, read_on: date,
               doc_type: str = "", source_id: str = "") -> bool:  # fmt: skip
    """Whether a date printed in a file read on `read_on` cannot be true. A column without a
    rule, a blank or a value that is not a date is not judged."""
    rule = RULES.get(table, {}).get(column, OURS)
    day = None if value is None else _day(value)
    if rule == OURS or day is None:
        return False
    ahead = timedelta(_ahead(rule, table, column, doc_type, source_id))
    return day < OLDEST or day - read_on > ahead


def issues(by_table: Mapping[str, Iterable[Mapping[str, Any]]]) -> list[dict[str, Any]]:
    """One data_issue per source record with an impossible date, holding each value as printed.
    The rows themselves are left as they are."""
    from equity.schema.catalog import PROVENANCE_COLUMNS

    found: dict[tuple[str, str], dict[str, Any]] = {}
    for table in RULES:
        for row in by_table.get(table, ()):
            read_on = _day(row.get("retrieved_at"))
            if read_on is None:
                continue
            for column in RULES[table]:
                if not impossible(table, column, row.get(column), read_on,
                                  str(row.get("doc_type")), str(row.get("source_id"))):  # fmt: skip
                    continue
                key = (str(row.get("source_id")), str(row.get("record_key")))
                issue = found.setdefault(key, {
                    "issue_code": ISSUE, "target_table": table, "detail": {"dates": []},
                    **{c: row.get(c) for c in PROVENANCE_COLUMNS}})  # fmt: skip
                value = {"table": table, "column": column, "printed": str(row[column])[:10]}
                if value not in issue["detail"]["dates"]:
                    issue["detail"]["dates"].append(value)
    return [{**i, "detail": json.dumps(i["detail"], sort_keys=True)} for i in found.values()]


def too_late(table: str, column: str, have: Iterable[str]) -> str:
    """SQL: whether the column of a row lies further ahead than it can. `have`: the columns the
    table really has; without retrieved_at a date is held against today."""
    have = set(have)
    read_on = "current_date"
    if "retrieved_at" in have:
        read_on = "coalesce(CAST(retrieved_at AS DATE), current_date)"
    ahead = str(TERM_AHEAD if RULES[table][column] == AHEAD else SLACK)
    if (table, column) == ("instrument", "recorded_on") and "doc_type" in have:
        listed = f"doc_type IN ({', '.join(f"'{d}'" for d in SALE_DOCS)})"
        if "source_id" in have:
            listed += f" OR (doc_type = '{SALE_LISTS[0]}' AND source_id LIKE '{SALE_LISTS[1]}')"
        ahead = f"CASE WHEN {listed} THEN {SALE_AHEAD} ELSE {SLACK} END"
    return f"date_diff('day', {read_on}, TRY_CAST({column} AS DATE)) > {ahead}"


def too_old(column: str) -> str:
    return f"TRY_CAST({column} AS DATE) < DATE '{OLDEST}'"


def cleaned(table: str, src: str, have: Iterable[str]) -> str:
    """`src` (a table name or read_parquet call), as SQL to read FROM, with every impossible date
    of the table as NULL and all else unchanged. A table without a checked date comes back as is."""
    have = set(have)
    replace = ", ".join(
        f"CASE WHEN NOT ({too_old(c)} OR {too_late(table, c, have)}) THEN {c} END AS {c}"
        for c, rule in RULES.get(table, {}).items() if rule != OURS and c in have
    )  # fmt: skip
    return f"(SELECT * REPLACE ({replace}) FROM {src})" if replace else src  # noqa: S608


def latest(column: str, table: str) -> str:
    """SQL for the last day a table's records reach, for a run's as_of: never a day to come, as a
    listed sale's is, nor one that cannot be."""
    return (f"SELECT max({column}) FROM {table} "  # noqa: S608
            f"WHERE {column} BETWEEN DATE '{OLDEST}' AND current_date")  # fmt: skip
