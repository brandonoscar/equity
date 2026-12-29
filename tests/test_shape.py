"""A county day that comes back in the wrong shape is noticed before it is stored. Offline.

The site is Copiah County's recorded answer, a day at a time, through its own adapter and a real
build; the lines the loader needs (docs/day_shape.md) are applied here by `with_guard`.
"""

from __future__ import annotations

import copy
import json
from collections.abc import Callable, Iterator, Mapping
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import duckdb
import pytest

from equity import lake
from equity.adapters.base import Adapter, Fetched, FetchRequest
from equity.adapters.registry import by_source_id
from equity.adapters.rows import canonical_json
from equity.lake_sync import STOPPED
from equity.quality import shape

SID = "ms.copiah.recorder_index"
SAMPLE = Path(__file__).parent / "fixtures" / "adapters" / SID / "day-2025-06-02_limit-2.json"
FIRST = date(2025, 6, 2)
Doc = dict[str, Any]
Damage = Callable[[list[Doc]], None]


def answer(day: date, damage: Damage | None = None) -> dict[str, Any]:
    body: dict[str, Any] = json.loads(SAMPLE.read_text())
    body["day"] = day.isoformat()
    docs = [copy.deepcopy(d) for d in body["docs"] for _ in range(3)]
    for i, d in enumerate(docs):
        d["number"] = str(int(d["number"]) + 100 * (day - FIRST).days + 1000 * i)
        d["filed"] = f"{day.month}/{day.day}/{day.year}"
    if damage is not None:
        damage(docs)
    body.update(docs=docs, read=len(docs), total=len(docs))
    return body


class County:
    """The county's site and the machine that loads it, `days` in all."""

    def __init__(self, root: Path, patch: pytest.MonkeyPatch, days: int) -> None:
        self.root, self.damaged = root, dict[int, Damage]()
        self.out = root / "lake" / SID
        county, real = self, by_source_id(SID)

        class Offline(real):  # type: ignore[misc, valid-type]
            def partitions(self) -> Iterator[dict[str, str]]:
                for i in range(days):
                    yield {"day": (FIRST + timedelta(days=i)).isoformat()}

            def fetch(self, request: FetchRequest) -> Fetched:
                day = date.fromisoformat(request.params["day"])
                body = answer(day, county.damaged.get((day - FIRST).days))
                at = datetime(2026, 12, 10, tzinfo=UTC)
                return Fetched(SID, "https://x.test/x", at, 200, canonical_json(body),
                               "application/json")  # fmt: skip

        adapter: type[Adapter] = Offline
        patch.setattr("equity.adapters.registry.by_source_id", lambda s: adapter)
        patch.setattr(lake, "LAKE", root / "lake")
        patch.setattr(lake, "WORK", root / "work")

    def build(self) -> None:
        lake.build(SID, raw_dir=self.root / "raw")

    def stored(self) -> set[int]:
        return {int(p.stem) for p in (self.out / "instrument").glob("*.parquet")}


def with_guard(patch: pytest.MonkeyPatch, on: bool) -> None:
    export, leaves = lake.export_part, lake._leaves_the_rest

    def export_part(work_db: Path, out: Path, part: str) -> dict[str, int]:
        params = json.loads((out / "_plan.json").read_text())[int(part)]
        with duckdb.connect(str(work_db), read_only=True) as con:
            shape.guard(con, out, part, params, on=on)
        return export(work_db, out, part)

    patch.setattr(lake, "export_part", export_part)
    patch.setattr(lake, "_leaves_the_rest",
                  lambda a, e: not isinstance(e, shape.Paused) and leaves(a, e))  # fmt: skip


def renamed(docs: list[Doc]) -> None:
    for d in docs:
        d["grantors_2"] = d.pop("grantors")
        d["grantors"] = []


def swapped(docs: list[Doc]) -> None:
    for d in docs:
        d["number"], d["page"] = d["page"] + d["number"], d["number"]


def unknown_types(docs: list[Doc]) -> None:
    for d in docs:
        d["code"] = "K" + str(len(d["code"]))


def test_without_the_check_a_damaged_day_is_stored(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """What happens today."""
    county = County(tmp_path, monkeypatch, 24)
    county.damaged[23] = renamed
    county.build()
    assert 23 in county.stored()


@pytest.mark.parametrize(("damage", "named"), [
    (renamed, "instrument"), (swapped, "instrument.page"), (unknown_types, "instrument.doc_type"),
])  # fmt: skip
def test_a_damaged_day_is_set_aside_and_read_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, damage: Damage, named: str
) -> None:
    with_guard(monkeypatch, on=True)
    county = County(tmp_path, monkeypatch, 26)
    county.damaged[23] = damage
    with pytest.raises(lake.PartitionsLeft):
        county.build()
    assert county.stored() == set(range(26)) - {23}  # the days after it are not held up
    aside = json.loads((county.out / "_aside" / "00023.json").read_text())
    assert aside["params"] == {"day": "2025-06-25"} and named in " ".join(aside["why"])
    kept = (county.out / "_aside" / "00023" / "instrument.parquet").as_posix()
    assert duckdb.execute(f"SELECT count(*) FROM '{kept}'").fetchall() == [(27,)]
    assert "00023" not in shape.history(county.out)  # it does not become the normal shape

    county.damaged.clear()  # the site is itself again
    county.build()
    assert county.stored() == set(range(26))
    assert not (county.out / "_aside" / "00023.json").exists()


def test_a_few_damaged_days_in_a_row_stop_the_source(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with_guard(monkeypatch, on=True)
    county = County(tmp_path, monkeypatch, 40)
    county.damaged = dict.fromkeys(range(22, 40), renamed)
    with pytest.raises(shape.Paused):
        county.build()
    assert county.stored() == set(range(22))
    stop = json.loads((county.out / STOPPED).read_text())
    assert stop["error"] == "Paused" and "3 days in a row" in stop["message"]
    assert sorted(p.stem for p in (county.out / "_aside").glob("*.json")) == [
        "00022", "00023", "00024"]  # fmt: skip


def test_switched_off_it_only_says_so(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    with_guard(monkeypatch, on=False)
    county = County(tmp_path, monkeypatch, 24)
    county.damaged[23] = renamed
    county.build()
    assert 23 in county.stored()
    assert "shape warning ms.copiah.recorder_index 00023: " in capsys.readouterr().out
    assert (county.out / "_quality" / "00023.shape.json").exists()
    assert not (county.out / "_aside").exists()


def test_undamaged_days_pass_and_a_new_source_is_not_judged(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with_guard(monkeypatch, on=True)
    county = County(tmp_path, monkeypatch, 30)
    county.damaged[3] = renamed  # too few days before it to say
    county.build()
    assert county.stored() == set(range(30))


def test_a_real_change_is_accepted_and_learned_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with_guard(monkeypatch, on=True)
    county = County(tmp_path, monkeypatch, 30)
    county.damaged = dict.fromkeys(range(25, 30), unknown_types)
    with pytest.raises(shape.Paused):
        county.build()
    argv = ["--lake", str(tmp_path / "lake"), "accept", SID]
    assert shape.main([*argv, "no such"]) == 1
    assert shape.main(argv) == 0
    assert not (county.out / STOPPED).exists()
    county.build()
    assert county.stored() == set(range(30))


# --- the arithmetic ----------------------------------------------------------------------------


def days(share: Callable[[int], float], n: int = 100, size: int = 40) -> list[shape.Day]:
    out = []
    for i in range(n):
        k = round(size * share(i))
        out.append({"m": {c: v for c, v in (("yes", k), ("no", size - k)) if v}})
    return out


def flagged(normal: shape.Normal, yes: int, no: int) -> bool:
    return bool(shape.judge(normal, {"m": {"yes": yes, "no": no}}))


def test_a_steady_share_is_held_tighter_than_one_that_moves() -> None:
    steady, moving = shape.learn(days(lambda i: 0.9)), shape.learn(days(lambda i: (i % 5) / 4))
    assert flagged(steady, 10, 30) and not flagged(steady, 34, 6)
    assert not flagged(moving, 0, 40) and not flagged(moving, 40, 0)


def test_a_small_day_or_a_small_move_is_not_flagged() -> None:
    normal = shape.learn(days(lambda i: 0.9))
    assert not flagged(normal, 0, shape.MIN_SEEN - 1)
    assert not flagged(normal, 720, 280)  # 0.72: a long way for 1,000 values, but under MIN_SHIFT
    assert not shape.learn(days(lambda i: 0.9, n=shape.MIN_DAYS - 1)).measures


def test_a_value_the_loader_calls_other_is_not_counted_as_unseen() -> None:
    """The party role "other" once fell into the bucket for values never seen before."""
    normal = shape.learn([{"m": {"other": 30, "grantor": 10}}] * 30)
    assert not shape.judge(normal, {"m": {"other": 30, "grantor": 10}})
    assert shape.judge(normal, {"m": {"debtor": 40}})[0].category in ("other", shape.OTHER)


def test_the_chance_is_the_tail_of_the_beta_binomial() -> None:
    s = shape.Share(0.5, 1 / 3)  # a = b = 1: every count from 0 to n is as likely
    assert shape.chance(0, 9, s) == pytest.approx(0.1)
    assert shape.chance(9, 9, s) == pytest.approx(0.1)
    assert shape.chance(1, 9, s) == pytest.approx(0.2)


@pytest.mark.parametrize(("value", "kind", "pattern"), [
    ("2026-0012345", "mix", "9-99"), ("482", "number", "9"), ("124400", "number", "99"),
    ("6/2/2025", "date", "9/9/9"), ("$1,200.00", "amount", "$9,9.9"), ("22L", "mix", "9A"),
    ("LOT", "words", "A"), (" ", "blank", "blank"),
])  # fmt: skip
def test_what_a_text_looks_like(value: str, kind: str, pattern: str) -> None:
    assert (shape.text_kind(value), shape.pattern(value)) == (kind, pattern)


def test_a_day_is_described_without_its_values() -> None:
    row = {"instrument_uid": "u", "instrument_number": "2025-123456", "doc_type": "OTHER",
           "recorded_on": date(2025, 6, 9), "consideration": 1500}  # fmt: skip
    rows: Mapping[str, list[dict[str, Any]]] = {
        "source_record": [{"source_record_id": "r"}],
        "instrument": [row],
        "party": [{"party_id": "p", "raw_name": "TESTOWNER A", "party_kind": "person"}],
        "instrument_party": [{"instrument_uid": "u", "party_id": "p", "role": "grantor"}],
    }
    got = shape.describe(rows, (date(2025, 6, 2), date(2025, 6, 2)))
    assert got["instrument.doc_type"] == {"OTHER": 1}
    assert got["instrument.recorded_on"] == {"after": 1}
    assert got["instrument.consideration"] == {"10^3": 1}
    assert got["instrument parties"] == {"one": 1}
    assert got["instrument sides"] == {"first": 1}
    assert got["instrument_party grantor"] == {"person": 1}
    assert got["records with instrument_parcel"] == {"yes": 0, "no": 1}
    assert not any(v in json.dumps(got) for v in ("TESTOWNER", "123456", "2025"))


def test_records_that_all_go_missing_are_told_from_a_day_with_none() -> None:
    normal = shape.learn([{"answer": {"loaded": 30}}] * 30)
    assert shape.judge(normal, shape.describe({}, None, 30))
    assert not shape.judge(normal, shape.describe({}, None, 0))


def test_the_replay_counts_each_damage_of_a_saved_sample() -> None:
    results = shape.replay_sample(SID, "day", SAMPLE.read_bytes())
    of = {(r["damage"], r["what"]): r["result"] for r in results}
    assert of["renamed", "number"] == "stopped"
    assert of["blanked", "code"] == "caught" and of["shifted", "every column"] != "missed"
    assert {r["result"] for r in results} <= {"stopped", "caught", "missed", "small", "no change"}
