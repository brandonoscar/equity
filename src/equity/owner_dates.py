"""The own date of a published owner list, where it is a year or more older than the day we read
the list (config/owner_list_dates.yaml). Exact look-ups, no AI.

owners.observed_on is the day we read a list. A list can be a copy its source made years before,
and then an owner on it was the owner as of the list's own date. The reports that use this give
both days: "read 2026-12-23, owners as of 2023-07". A source that is not in the file gets
nothing: its own date is not known here, which does not say that it is current."""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from dataclasses import field as made
from datetime import date
from functools import cache
from pathlib import Path
from typing import Any

from equity.config import _load

CONFIG = "owner_list_dates.yaml"
KEYS = ("as_of", "basis", "checked_on")


@dataclass(frozen=True)
class OwnerDate:
    as_of: str  # YYYY-MM-DD, or YYYY-MM where only the month is known
    basis: str  # what in the source says so
    checked_on: date
    # county FIPS -> the as_of of its older part of a statewide list
    counties: Mapping[str, str] = made(default_factory=dict)

    def at(self, county: str | None) -> OwnerDate:
        """The date of one county's part of a statewide list."""
        older = self.counties.get(county or "")
        return self if older is None else replace(self, as_of=older)

    @property
    def first_day(self) -> date:
        """The earliest day as_of can mean: that day, or the first of that month."""
        return date.fromisoformat(self.as_of if len(self.as_of) == 10 else f"{self.as_of}-01")

    def label(self, read_on: date | None) -> str:
        """The words "owners as of 2023-07". A list read again after checked_on may be a newer
        edition, so its label also gives the day its date was checked."""
        again = read_on is not None and read_on > self.checked_on
        return f"owners as of {self.as_of}" + (f" when checked {self.checked_on}" if again else "")


def _entry(source_id: str, d: Any) -> OwnerDate:
    where = f"{CONFIG}: {source_id}"
    if not isinstance(d, dict) or set(d) - {"counties"} != set(KEYS):
        raise ValueError(f"{where}: must have {', '.join(KEYS)} and nothing else")
    as_of, basis, checked_on = (d[k] for k in KEYS)
    text = as_of.isoformat() if isinstance(as_of, date) else as_of  # YAML reads a full date
    if not isinstance(text, str) or not re.fullmatch(r"\d{4}-\d{2}(-\d{2})?", text):
        raise ValueError(f"{where}: as_of must be YYYY-MM-DD or YYYY-MM, not {as_of!r}")
    if type(checked_on) is not date:  # a datetime is a date too
        raise ValueError(f"{where}: checked_on must be YYYY-MM-DD, not {checked_on!r}")
    if not isinstance(basis, str) or not basis.strip() or "\n" in basis:
        raise ValueError(f"{where}: basis must say in one line what in the source gives the date")
    out = OwnerDate(text, basis, checked_on)
    try:
        first = out.first_day
    except ValueError as e:
        raise ValueError(f"{where}: as_of {text} is not a date") from e
    if first > checked_on:
        raise ValueError(f"{where}: as_of {text} is after checked_on {checked_on}")
    counties = d.get("counties", {})
    if not isinstance(counties, dict) or not all(
            re.fullmatch(r"\d{5}", str(c)) and type(day) is date and day < first
            for c, day in counties.items()):  # fmt: skip
        raise ValueError(f"{where}: counties must give a county's five digits a day before as_of")
    return replace(out, counties={str(c): day.isoformat() for c, day in counties.items()})


def parse(data: Mapping[str, Any]) -> dict[str, OwnerDate]:
    return {str(source_id): _entry(str(source_id), d) for source_id, d in data.items()}


@cache
def load(config_dir: Path | None = None) -> dict[str, OwnerDate]:
    """source id -> its owner list's own date. One wrong line is an error for the whole file."""
    return parse(_load(CONFIG, config_dir))


def owners_as_of(source_id: str, county: str | None = None) -> OwnerDate | None:
    """The own date of a source's owner list, or of one county's part of it; None for a source
    that is not in the file."""
    d = load().get(source_id)
    return d and d.at(county)


def field(source_id: str, county: str | None = None) -> dict[str, str]:
    """{"owners_as_of": "2023-07"} to stand beside observed_on in an owner row; {} for a source
    that is not in the file, so its rows stay as they are."""
    d = owners_as_of(source_id, county)
    return {} if d is None else {"owners_as_of": d.as_of}


def gaps(parcel_uid: str, owners: Iterable[Mapping[str, Any]]) -> list[str]:
    """What a parcel's owner rows (ref, observed_on) leave unknown: one line for each source in
    the file, with the date after which its list may not show who the owner is."""
    read: dict[str, date | None] = {}
    for o in sorted(owners, key=lambda o: o["observed_on"] or date.min):  # the latest read stays
        read[str(o["ref"]).split(":", 1)[0]] = o["observed_on"]
    out = []
    for source_id, on in sorted(read.items()):
        if (d := owners_as_of(source_id, parcel_uid[:5])) is not None:
            out.append(f"owners of {parcel_uid} after {d.as_of}: {source_id}, read "
                       f"{on or 'date not known'}, lists {d.label(on)}")  # fmt: skip
    return out
