"""config/owner_list_dates.yaml and equity.owner_dates: the own date of an owner list that is a
year or more older than the day we read it. Made-up sources only, except the ids in the file."""

from __future__ import annotations

import re
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import pytest
import yaml

from equity import owner_dates
from equity.adapters.registry import REGISTRY
from equity.adapters.wv.statewide_parcels import WVStatewideParcels
from equity.config import CONFIG_DIR
from equity.owner_dates import OwnerDate

LIST = "oh.testcounty.parcels"
CHECKED = date(2026, 12, 28)
READ = date(2026, 12, 23)
GOOD = {"as_of": "2023-07", "basis": "release 'Test Parcels 202307'", "checked_on": CHECKED}


# -- the reader ----------------------------------------------------------------------------------


def test_a_day_or_a_month() -> None:
    got = owner_dates.parse(yaml.safe_load(
        "a.b.parcels: {as_of: 2020-08-24, basis: last edited that day, checked_on: 2026-12-28}\n"
        "c.d.parcels: {as_of: 2023-07, basis: release 202307, checked_on: 2026-12-28}\n"
    ))  # fmt: skip
    assert got == {"a.b.parcels": OwnerDate("2020-08-24", "last edited that day", CHECKED),
                   "c.d.parcels": OwnerDate("2023-07", "release 202307", CHECKED)}  # fmt: skip
    assert got["a.b.parcels"].first_day == date(2020, 8, 24)
    assert got["c.d.parcels"].first_day == date(2023, 7, 1)


def test_a_list_read_after_its_date_was_checked_says_so() -> None:
    d = OwnerDate("2023-07", "x", CHECKED)
    assert d.label(READ) == d.label(CHECKED) == d.label(None) == "owners as of 2023-07"
    assert d.label(date(2027, 3, 1)) == "owners as of 2023-07 when checked 2026-12-28"


@pytest.mark.parametrize(("change", "says"), [
    ({"as_of": "2023-13"}, "2023-13 is not a date"),
    ({"as_of": "2023-02-30"}, "2023-02-30 is not a date"),
    ({"as_of": "July 2023"}, "as_of must be YYYY-MM-DD or YYYY-MM"),
    ({"as_of": 2023}, "as_of must be YYYY-MM-DD or YYYY-MM"),
    ({"as_of": None}, "as_of must be YYYY-MM-DD or YYYY-MM"),
    ({"as_of": datetime(2023, 7, 1, 9, tzinfo=UTC)}, "as_of must be YYYY-MM-DD or YYYY-MM"),
    ({"as_of": "2027-01"}, "as_of 2027-01 is after checked_on 2026-12-28"),
    ({"as_of": date(2026, 12, 29)}, "as_of 2026-12-29 is after checked_on 2026-12-28"),
    ({"basis": " "}, "basis must say in one line"),
    ({"basis": "one\ntwo"}, "basis must say in one line"),
    ({"basis": 202307}, "basis must say in one line"),
    ({"checked_on": "28 Dec 2026"}, "checked_on must be YYYY-MM-DD"),
    ({"checked_on": datetime(2026, 12, 28, 9, tzinfo=UTC)}, "checked_on must be YYYY-MM-DD"),
    ({"checked_on": None}, "checked_on must be YYYY-MM-DD"),
    ({"source": "x"}, "must have as_of, basis, checked_on and nothing else"),
])  # fmt: skip
def test_a_bad_line_is_an_error_that_names_the_source(change: dict[str, Any], says: str) -> None:
    with pytest.raises(ValueError, match=re.escape(says)) as e:
        owner_dates.parse({"a.b.parcels": GOOD, LIST: {**GOOD, **change}})
    assert str(e.value).startswith(f"owner_list_dates.yaml: {LIST}: ")


@pytest.mark.parametrize("entry", ["2023-07", None, ["2023-07"],
                                   {k: v for k, v in GOOD.items() if k != "basis"}])  # fmt: skip
def test_a_line_must_have_the_three_keys(entry: Any) -> None:
    with pytest.raises(ValueError, match="must have as_of, basis, checked_on and nothing else"):
        owner_dates.parse({LIST: entry})


def test_a_county_whose_part_of_the_list_is_older() -> None:
    entry = {**GOOD, "counties": {"99001": date(2023, 1, 4)}}
    d = owner_dates.parse({LIST: entry})[LIST]
    assert (d.at("99001").as_of, d.at("99003").as_of, d.at(None).as_of) == (
        "2023-01-04", "2023-07", "2023-07")  # fmt: skip
    for bad in ({"99001": date(2023, 8, 1)}, {"9901": date(2023, 1, 4)}, {"99001": "2023"}, 5):
        with pytest.raises(ValueError, match="counties must give"):
            owner_dates.parse({LIST: {**GOOD, "counties": bad}})


def test_load_reads_a_config_folder(tmp_path: Path) -> None:
    f = tmp_path / owner_dates.CONFIG
    f.write_text(yaml.safe_dump({LIST: GOOD}))
    assert owner_dates.load(tmp_path) == {LIST: OwnerDate("2023-07", GOOD["basis"], CHECKED)}
    (tmp_path / "bad").mkdir()
    (tmp_path / "bad" / owner_dates.CONFIG).write_text("- a.b.parcels\n")
    with pytest.raises(ValueError, match="expected a mapping"):
        owner_dates.load(tmp_path / "bad")


# -- the file itself -----------------------------------------------------------------------------


def test_every_line_is_an_owner_list_the_repo_reads_and_a_year_old() -> None:
    lists = {c.source_id for c in REGISTRY
             if any(k.startswith("owner") for k in getattr(getattr(c, "config", None),
                                                           "fields", ()))}  # fmt: skip
    assert "Owner1" in WVStatewideParcels.fields  # a loader of its own, without a settings file
    lists.add(WVStatewideParcels.source_id)
    dates = owner_dates.load()
    assert dates and set(dates) <= lists
    # YAML keeps the last of two lines for one source without a word, so count the text's own
    ids = re.findall(r"^([^#\s]\S*):", (CONFIG_DIR / owner_dates.CONFIG).read_text(), re.M)
    assert ids == sorted(set(ids)) and set(ids) == set(dates)
    for source_id, d in dates.items():  # read on or before checked_on, a year or more after as_of
        assert (d.checked_on - d.first_day).days >= 365, source_id
        assert owner_dates.owners_as_of(source_id) == d
    assert owner_dates.owners_as_of(LIST) is None and owner_dates.field(LIST) == {}
