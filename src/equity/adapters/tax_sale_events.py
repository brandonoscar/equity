"""Tax-sale stage events from a tax-sale list loaded as a lien source (config key
`tax_sale_events` in config/liens/*.yaml; equity.adapters.liens calls `events`).

A list says where a parcel stands in the tax-sale process: on the delinquent list, a
certificate sold, forfeited to the state, adjudicated to a parish or city, offered at an
auction, a deed issued, redeemed. Each spec names one stage the list prints and where its
date, amount, tax year, certificate and printed status are:

    tax_sale_events:
      - stage: certificate_sale        # one of STAGES
        date: CertificateDate          # the field holding the stage's printed date, or
                                       # `listed`: the list's own date (list_date, else the
                                       # day it was read), for a list printing no per-row date
        amount: SaleAmount             # optional field: the amount printed with the stage
        tax_year: TaxYear              # optional field: the tax year printed (a year)
        certificate: CertificateNumber # optional field: the certificate or sale number
        status: SaleStatus             # optional field: the printed status, kept as given
        when: {SaleStatus: "OPEN|.*"}  # optional: only rows whose field fully matches the
                                       # regex (case-blind; a blank field is '')

Every spec gives one `tax_sale_event` row per parcel the lien names and per distinct
(date, tax year, certificate, status) among the lien's rows (the amount of the first such row
in content order); a row whose date field
is blank, not a full date (a bare year names no day) or later than the day the list was read
gives none. Nothing is computed: no deadline from a statute, no date from a year.

tax_sale_event.event (V0006) has no value for some stages, and none says whether a sale
or a deed was printed with its own date. So the stage is always the start of `status_raw`
(`<stage>` or `<stage>: <printed status>`), and a stage dated `listed`, or one with no event
value of its own, is written as `status_reported`: the list, as of that date, shows the
parcel at that stage. A migration adding the missing event values (forfeited, adjudicated,
offered) and redemption columns would let these move out of status_raw.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterator, Mapping, Sequence
from datetime import date
from decimal import Decimal
from typing import Any

from equity.adapters.base import NormalizedRow
from equity.adapters.rows import RecordContext

LISTED = "listed"
# stage -> event when the list prints the stage's own date. Stages with no event value of
# their own, and any stage dated `listed`, are `status_reported`.
STAGES: dict[str, str] = {
    "delinquent": "listed_delinquent",  # on a delinquent tax list or defaulted roll
    "certified": "certified_to_auditor",  # certified delinquent to the auditor / state
    "certificate_sale": "sold",  # a tax lien certificate sold to a bidder
    "struck_off": "status_reported",  # no bid at the sale: struck off to the county or state
    "deed_sale": "sold",  # the parcel sold at a tax deed or forfeited land sale
    "deed_application": "status_reported",  # a tax deed applied for (Florida)
    "deed_issued": "deed_issued",  # a tax deed issued (to a buyer or the state)
    "redeemed": "redeemed",  # the delinquency or certificate redeemed
    "forfeited": "status_reported",  # forfeited to the county, state or treasurer
    "adjudicated": "status_reported",  # adjudicated to a parish or city (Louisiana)
    "offered": "status_reported",  # offered at an upcoming tax lien, deed or land sale
}
# A listed-dated stage keeps its event only where being on the list is the stage itself.
LISTED_KEEPS = frozenset({"delinquent"})
SPEC_KEYS = frozenset({"stage", "date", "amount", "tax_year", "certificate", "status", "when"})
YEAR = re.compile(r"(1[89][0-9]{2}|2[01][0-9]{2}|2200)(?![0-9])")  # 2024, 2024-01-01


def check(specs: Any, year_fields: Sequence[str] = (), listed_field: str | None = None) -> None:
    """Raise ValueError when the `tax_sale_events` config is malformed. year_fields are the
    config's year_dates (a year is not a date); listed_field its listed_on field, which holds
    the day the list was read, not a printed date (so `listed` is written instead)."""
    if not isinstance(specs, list) or not specs:
        raise ValueError("tax_sale_events must be a non-empty list")
    for i, spec in enumerate(specs):
        if not isinstance(spec, dict):
            raise ValueError(f"tax_sale_events[{i}] must be a mapping")
        unknown = set(spec) - SPEC_KEYS
        if unknown:
            raise ValueError(f"tax_sale_events[{i}]: unknown keys {sorted(unknown)}")
        if spec.get("stage") not in STAGES:
            raise ValueError(f"tax_sale_events[{i}]: stage must be one of {sorted(STAGES)}")
        when_date = spec.get("date")
        if not isinstance(when_date, str) or not when_date:
            raise ValueError(f"tax_sale_events[{i}]: date needs a field or '{LISTED}'")
        if when_date in year_fields:
            raise ValueError(f"tax_sale_events[{i}]: {when_date} is a year, not a date")
        if listed_field and when_date == listed_field:
            raise ValueError(f"tax_sale_events[{i}]: {when_date} is the listed_on date: "
                             f"write date: {LISTED}")  # fmt: skip
        for key in ("amount", "tax_year", "certificate", "status"):
            if key in spec and not isinstance(spec[key], str):
                raise ValueError(f"tax_sale_events[{i}]: {key} must be one field name")
        when = spec.get("when") or {}
        if not isinstance(when, dict):
            raise ValueError(f"tax_sale_events[{i}]: when must map fields to regexes")
        for pattern in when.values():
            re.compile(str(pattern))


def _text(value: Any) -> str:
    return " ".join(str(value).split()) if value is not None else ""


def _tax_year(value: Any) -> int | None:
    m = YEAR.match(_text(value))
    return int(m.group(1)) if m else None


def _matches(when: Mapping[str, Any], row: Mapping[str, Any]) -> bool:
    return all(
        re.fullmatch(str(p), _text(row.get(f)), flags=re.IGNORECASE) for f, p in when.items()
    )


def events(
    ctx: RecordContext,
    specs: Sequence[Mapping[str, Any]],
    rows: Sequence[Mapping[str, Any]],
    parcel_uids: Sequence[str],
    listed: date,
    read_on: date,
    parse_date: Callable[[Any], date | None],
    parse_amount: Callable[[Any], Decimal | None],
) -> Iterator[NormalizedRow]:
    """tax_sale_event rows for one lien (its rows in content order and its parcels)."""
    if not parcel_uids:
        return  # tax_sale_event needs a parcel
    for spec in specs:
        stage = str(spec["stage"])
        when = spec.get("when") or {}
        seen: dict[tuple[Any, ...], Decimal | None] = {}
        for row in rows:
            if when and not _matches(when, row):
                continue
            if spec["date"] == LISTED:
                on: date | None = listed
                event = STAGES[stage] if stage in LISTED_KEEPS else "status_reported"
            else:
                raw = row.get(str(spec["date"]))
                on = None if YEAR.fullmatch(_text(raw)) else parse_date(raw)
                event = STAGES[stage]
            if on is None or on > read_on:
                continue  # no printed day, or not yet happened when the list was read
            printed_amount = row.get(spec["amount"]) if spec.get("amount") else None
            amount = parse_amount(printed_amount) if _text(printed_amount) else None
            year = _tax_year(row.get(spec["tax_year"])) if spec.get("tax_year") else None
            cert = _text(row.get(spec["certificate"])) if spec.get("certificate") else ""
            printed = _text(row.get(spec["status"])) if spec.get("status") else ""
            status = f"{stage}: {printed}" if printed else stage
            key = (event, on, year, cert or None, status)
            if key not in seen:  # the first row in content order gives the amount
                seen[key] = amount
        for parcel_uid in parcel_uids:
            for (event, on, year, cert, status), amount in seen.items():
                yield ctx.fact(
                    "tax_sale_event", parcel_uid=parcel_uid, tax_year=year, event=event,
                    event_date=on, amount=amount, certificate_no=cert, status_raw=status,
                    purchaser_party_id=None,
                )  # fmt: skip
