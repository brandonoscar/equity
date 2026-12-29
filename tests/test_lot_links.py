"""Mortgages tied to the one property their printed lot can mean (equity.lot_links). Offline,
synthetic lake."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import duckdb
import pytest

from equity import deed_links, lot_links
from equity.legal_lots import County, Layout
from tests.test_deed_links import _part

REC, ROLL = "zz.rec", "zz.parcels"
LAY = Layout(
    "12061", REC, ((0, 2), (2, 2), (4, 2)), (0, 11), ((11, 3),), ((15, 5),), tie=True
)  # fmt: skip
OAK, PINE = "12333900001", "12333900002"


def uid(sub: str, lot: int, block: int = 0) -> str:
    return f"12061-{sub}{block:03d}0{lot:05d}.0"


PARCELS = [uid(OAK, n, b) for b in (1, 2) for n in (1, 2, 3)] + [uid(PINE, 1), uid(PINE, 2)]
DEEDS = {"d1": ("TEST OAKS LOT 1 BLK 1", uid(OAK, 1, 1)), "d2": ("TEST PINES LOT 1", uid(PINE, 1))}


def _doc(key: str, legal: str | None, doc_type: str = "MORTGAGE") -> dict[str, Any]:
    return {"instrument_uid": key, "doc_type": doc_type, "legal_desc_raw": legal,
            "recorded_on": "2026-05-01", "jurisdiction": "12061", "source_id": REC,
            "source_record_id": f"sr-{key}", "record_key": key, "source_uri": "https://x.test",
            "retrieved_at": "2026-12-01T00:00:00Z", "content_sha256": "a" * 64,
            "superseded_at": None}  # fmt: skip


def _links(lake: Path, name: str, rows: list[tuple[str, str]]) -> None:
    _part(lake, REC, "instrument_parcel", [
        {"instrument_uid": k, "parcel_uid": p, "superseded_at": None} for k, p in rows
    ])  # fmt: skip
    folder = lake / REC / "instrument_parcel"
    (folder / "00000.parquet").rename(folder / name)


@pytest.fixture
def lake(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    lake = tmp_path / "lake"
    _part(lake, REC, "instrument", [
        *(_doc(k, legal, "DEED") for k, (legal, _) in DEEDS.items()),
        _doc("m1", "L2 BLK 2 TEST OAKS"),
        _doc("m2", "TEST OAKS LOT 2"),  # blocks 1 and 2
        _doc("m3", "TEST PINES LOT 2"),  # tied by another rule
        _doc("m4", "TEST PINES LOT 2", "DEED"),
        _doc("m5", None),
    ])  # fmt: skip
    _part(lake, ROLL, "parcel", [{"parcel_uid": p, "superseded_at": None} for p in PARCELS])
    _links(lake, "deed_links.parquet", [(k, p) for k, (_, p) in DEEDS.items()])
    _links(lake, "mortgage_links.parquet", [("m3", uid(PINE, 2))])
    spec = {REC: deed_links.RecorderSpec(ROLL, ("DEED",))}
    monkeypatch.setattr("equity.deed_links.load", lambda: spec)
    monkeypatch.setattr("equity.lot_links.layouts", lambda _dir=None: [LAY])
    return lake


@pytest.mark.parametrize(
    ("legal", "want"),
    [
        ("TEST OAKS LOT 2 BLK 2", uid(OAK, 2, 2)),
        ("TEST PINES LOTS 2-3", uid(PINE, 2)),  # one house on two lots
        ("TEST OAKS LOT 2", None),  # in two blocks
        ("TEST OAKS LOT 2 BLK 9", None),  # no such block
        ("TEST PINES LOTS 2-9", None),  # a developer's lots: more than MAX_LOTS
        ("TEST PINES LOT 2 ETC", None),  # not read in full
        ("TEST PINES LOT 2; TEST PINES LOT 1", None),  # two properties
        ("TEST PINETREE LOT 1", None),  # not a known name
        ("TEST PINES", None),  # no lot
        (None, None),
    ],
)
def test_tie(legal: str | None, want: str | None) -> None:
    county = County.learn(LAY, PARCELS, [(legal, [p]) for legal, p in DEEDS.values()])
    got = lot_links.tie(county, legal)
    assert (got and got[0]) == want


def test_a_property_left_only_because_its_number_cannot_be_read_is_not_tied() -> None:
    odd = f"12061-{PINE}000AAAAAA.0"
    county = County.learn(LAY, [odd], [("TEST PINES LOT 1", [uid(PINE, 1)])])
    assert county.places("TEST PINES LOT 5") == ({odd: "lot"}, True)
    assert lot_links.tie(county, "TEST PINES LOT 5") is None


def test_run(lake: Path) -> None:
    src = lake / REC
    (src / "_counts.json").write_text(json.dumps({"instrument": 7}))
    assert lot_links.run(lake, save=False) == {REC: 1}
    assert not (src / "instrument_parcel" / lot_links.FILE).exists()
    for _ in range(2):  # its own rows are never read back in
        assert lot_links.run(lake) == {REC: 1}
    with duckdb.connect() as con:
        rows = con.execute(
            "SELECT instrument_uid, parcel_uid, method, evidence, source_record_id "
            f"FROM read_parquet('{(src / 'instrument_parcel' / lot_links.FILE).as_posix()}')"
        ).fetchall()
    ((key, parcel, method, evidence, record),) = rows
    assert (key, parcel, method, record) == ("m1", uid(OAK, 2, 2), "legal_desc_rule", "sr-m1")
    assert json.loads(evidence) == {"label": "linked by rule", "rule": "lot_link.one_property@1",
                                    "subdivisions": ["TEST OAKS"], "blocks": [2],
                                    "lots": [2]}  # fmt: skip
    # every link file beside the build is counted
    assert json.loads((src / "_counts.json").read_text())["instrument_parcel"] == 4


def test_run_refuses(lake: Path) -> None:
    with pytest.raises(SystemExit, match="not marked"):
        lot_links.run(lake, ["zz.other"])
    parts = lake / REC / "_parts"
    parts.mkdir()
    (parts / "00001.json").write_text(json.dumps({"counts": {"instrument": 5}}))
    with pytest.raises(RuntimeError, match="1 finished parts"):
        lot_links.run(lake)
    (parts / "00001.json").unlink()
    (lake / ROLL / "parcel" / "00000.parquet").unlink()
    with pytest.raises(RuntimeError, match="no parcel parts"):
        lot_links.run(lake)
    (lake / REC / "instrument_parcel" / "deed_links.parquet").unlink()
    with pytest.raises(RuntimeError, match=r"run equity\.deed_links"):
        lot_links.run(lake)


def test_every_marked_county_can_learn_from_its_deeds() -> None:
    """A county marked `tie` needs its recorder in config/deed_links.yaml."""
    from equity.legal_lots import layouts

    marked = [x.source_id for x in layouts() if x.tie]
    assert marked == ["fl.hernando.or"]
    assert set(marked) <= set(deed_links.load())
