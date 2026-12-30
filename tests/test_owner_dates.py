"""config/owner_list_dates.yaml and equity.owner_dates: the own date of an owner list that is a
year or more older than the day we read it, and the outputs that give it beside that day.
Made-up sources and names only, except the ids of the lists in the file."""

from __future__ import annotations

import copy
import re
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import pytest
import yaml

from equity import (
    claim_package,
    collect,
    facts,
    forensic,
    freshness,
    owner_dates,
    search,
    title_report,
)
from equity.adapters.registry import REGISTRY
from equity.adapters.wv.statewide_parcels import WVStatewideParcels
from equity.config import CONFIG_DIR
from equity.owner_dates import OwnerDate
from tests.e2e.test_judgments import LIENS, WORLD, _index
from tests.e2e.test_lawyer_packet import _fetch_log
from tests.e2e.world import write_sources

LIST = "oh.testcounty.parcels"
PARCEL = "39001-0001"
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


# -- the outputs ---------------------------------------------------------------------------------


@pytest.fixture
def listed(monkeypatch: pytest.MonkeyPatch) -> None:
    """The made-up list is a release of July 2023."""
    dates = {LIST: OwnerDate("2023-07", str(GOOD["basis"]), CHECKED)}
    monkeypatch.setattr(owner_dates, "load", lambda: dates)


def _read_on_23_december(tmp: Path, world: dict[str, Any]) -> Any:
    """An index of the world whose owner list was read on 2026-12-23."""
    for row in world[LIST]["owner_snapshot"]:
        row["observed_on"] = str(READ)
    write_sources(tmp / "lake", world)
    _fetch_log(tmp / "lake", LIST, datetime(READ.year, READ.month, READ.day, tzinfo=UTC))
    return _index(tmp / "lake", tmp / "i.duckdb")


@pytest.fixture(scope="module")
def place(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return tmp_path_factory.mktemp("owner_dates")


@pytest.fixture(scope="module")
def con(place: Path) -> Any:
    return _read_on_23_december(place, copy.deepcopy(WORLD))


def _report(con: Any, place: Path) -> str:
    r = title_report.report(con, PARCEL, lake=place / "lake", cache=place / "none.json")
    assert r is not None
    return title_report.markdown(r)


GAP = f"owners of {PARCEL} after 2023-07: {LIST}, read 2026-12-23, lists owners as of 2023-07"
ON = date(2026, 12, 29)


@pytest.mark.usefixtures("listed")
def test_the_title_report_gives_both_dates_beside_the_owner(con: Any, place: Path) -> None:
    md = _report(con, place)
    (owner,) = [x for x in md.splitlines() if x.startswith("- TESTOWNER ALPHA SMITH")]
    assert f"`{LIST}:o1`" in owner
    assert owner.endswith("[read 2026-12-23, owners as of 2023-07]")
    # the table of sources says how the date is known
    assert f"| {LIST} | 2026-12-23 | fetched |" in md
    assert f"\n\n- {LIST}: owners as of 2023-07 (release 'Test Parcels 202307')" in md
    assert f"- {LIENS}: owners as of" not in md


@pytest.mark.usefixtures("listed")
def test_show_and_parcel_give_both_dates(con: Any) -> None:
    both = {"observed_on": READ, "owners_as_of": "2023-07"}
    e = search.show(con, f"{LIST}:o1")
    assert e is not None and e.parcels
    assert all(p.items() >= both.items() for p in e.parcels)
    (rec,) = search.show_parcel(con, PARCEL)
    (owner,) = rec["owners"]
    assert owner["raw_name"] == "TESTOWNER ALPHA SMITH"
    assert {k: owner[k] for k in both} == both
    (old,) = search.show_parcel(con, PARCEL, as_of=date(2026, 12, 24))
    (then,) = old["as_of"]["snapshot_owners"]
    assert {k: then[k] for k in both} == both


@pytest.mark.usefixtures("listed")
def test_the_sheets_say_what_is_not_known_after_the_lists_date(con: Any, place: Path) -> None:
    s = collect.judgment_sheet(con, f"{LIENS}:i1", ON)
    assert s is not None and s["unknown"].count(GAP) == 1
    assert s["property"][0]["owners"][0]["owners_as_of"] == "2023-07"
    p = claim_package.package(con, f"{LIENS}:i1", ON, lake=place / "lake",
                              cache=place / "none.json")  # fmt: skip
    assert p is not None
    assert GAP in claim_package.markdown(p) and GAP in claim_package.page(p)
    leads = con.execute("SELECT lead_id FROM leads WHERE name_key = name_key(?)",
                        ["TESTOWNER ALPHA SMITH"]).fetchall()  # fmt: skip
    sheet = facts.fact_sheet(con, int(leads[0][0]), as_of=ON)
    assert sheet is not None and sheet["gaps"].count(GAP) == 1


def test_a_list_that_is_not_in_the_file_reads_as_before(con: Any, place: Path) -> None:
    md = _report(con, place)
    assert "[read 2026-12-23]" in md and "owners as of" not in md
    s = collect.judgment_sheet(con, f"{LIENS}:i1", ON)
    assert "owners_as_of" not in str([s, search.show_parcel(con, PARCEL)])
    assert "owners as of" not in str(s)


@pytest.mark.usefixtures("listed")
def test_one_line_for_each_list_with_its_latest_read() -> None:
    rows = [{"ref": f"{LIST}:o1", "observed_on": None}, {"ref": "x.y:o2", "observed_on": READ}]
    assert owner_dates.gaps(PARCEL, rows) == [GAP.replace("2026-12-23", "date not known")]
    rows.append({"ref": f"{LIST}:o3", "observed_on": READ})
    assert owner_dates.gaps(PARCEL, rows) == [GAP]
    label = freshness.Read(LIST, None, "not known").label()
    assert label == "read date not known, owners as of 2023-07"


# -- the badge that rests on an owner list's date ------------------------------------------------


@pytest.fixture(scope="module")
def deeds_out(tmp_path_factory: pytest.TempPathFactory) -> Any:
    """The debtor deeds the parcel out on 2024-06-01 and again on 2024-06-15, after the debt."""
    world = copy.deepcopy(WORLD)
    world[LIST]["party"].append({"party_id": "g1", "raw_name": "TESTOWNER HOLDINGS LLC"})
    days = {"2024-06-01": "dd1", "2024-06-15": "dd2"}
    world[LIST] |= {
        "instrument": [{"instrument_uid": u, "doc_type": "DEED", "recorded_on": day}
                       for day, u in days.items()],
        "instrument_party": [{"instrument_uid": u, "party_id": who, "role": role}
                             for u in days.values()
                             for who, role in (("o1", "grantor"), ("g1", "grantee"))],
        "instrument_parcel": [{"instrument_uid": u, "parcel_uid": PARCEL}
                              for u in days.values()],
    }  # fmt: skip
    return _read_on_23_december(tmp_path_factory.mktemp("deeds"), world)


@pytest.mark.parametrize(("own_date", "given_for"), [
    (None, ["2024-06-01", "2024-06-15"]),  # not in the file: the read day counts, as before
    ("2024-07", ["2024-06-01", "2024-06-15"]),  # the list is of a later month than both deeds
    ("2024-06-02", ["2024-06-01"]),  # the day after the first deed, before the second
    ("2024-06-01", []),  # the day of the first deed
    ("2024-06", []),  # the month of both deeds: not known to be after either
    ("2023-07", []),  # the list was made before both deeds
])  # fmt: skip
def test_still_listed_counts_from_the_lists_own_date(
    deeds_out: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, own_date: str | None,
    given_for: list[str],
) -> None:  # fmt: skip
    dates = {LIST: OwnerDate(own_date, "x", CHECKED)} if own_date else {}
    monkeypatch.setattr(owner_dates, "load", lambda: dates)
    (tmp_path / "rules.yaml").write_text(
        yaml.safe_dump({"transfer_flags": {"nominal_consideration_max": None}})
    )
    deeds = forensic.transfer_badges(deeds_out, f"{LIENS}:d1", config_dir=tmp_path)["deeds"]
    assert len(deeds) == 2
    says = (f"debtor listed as an owner by {LIST} (read 2026-12-23, owners as of {own_date}), "
            "not known to be after the deed")  # fmt: skip
    for d in deeds:  # the badge, or the reason it is not given: always one of the two
        given = str(d["recorded_on"]) in given_for
        assert ("debtor_still_listed" in d["badges"]) is given, d
        assert (says in d["evidence"]) is not given, d
