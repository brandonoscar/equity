"""config/match_sources/: extra debtor and owner sources, one file per run."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import duckdb
import pytest

from equity.matching import resolve
from equity.matching.debts_only import trimmed_lake
from equity.matching.resolve import (
    COLUMNS,
    MATCH_SOURCES,
    STATES,
    TABLES_READ,
    add_match_sources,
    doc_type_filter,
    state_sources,
)


def _states() -> dict[str, dict[str, Any]]:
    return {
        "ZZ": {"debtors": ["zz.debts"], "owners": ["zz.parcels"]},
        "ZZ-CITY": {
            "debtors": ["zz.city"],
            "owners": ["zz.parcels"],
            "debtor_doc_types": {"zz.city": ["TAX_LIEN_STATE"]},
        },
        "ZZ-LIST": {
            "debtors": ["zz.a"],
            "owners": ["zz.parcels"],
            "debtor_doc_types": ["JUDGMENT_LIEN"],
        },
    }


def _write(folder: Path, name: str, text: str) -> None:
    path = folder / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def test_files_add_to_their_own_run(tmp_path: Path) -> None:
    _write(
        tmp_path,
        "debtors/ZZ.yaml",
        "sources:\n  zz.rec: [JUDGMENT_LIEN, LIS_PENDENS]\n  zz.taxes: all\n",
    )
    _write(tmp_path, "debtors/ZZ-CITY.yaml", "sources:\n  zz.rec: [JUDGMENT_LIEN]\n")
    _write(tmp_path, "owners/ZZ.yaml", "sources:\n  - zz.owners\n")
    _write(tmp_path, "courts/ZZ.yaml", "sources:\n  - zz.court\n")
    states = _states()
    add_match_sources(states, tmp_path)
    assert states["ZZ"]["debtors"] == ["zz.debts", "zz.rec", "zz.taxes"]
    assert states["ZZ"]["owners"] == ["zz.parcels", "zz.owners"]
    assert states["ZZ"]["courts"] == ["zz.court"]
    # Only the named source is limited: the run's own lists keep every record they had.
    assert states["ZZ"]["debtor_doc_types"] == {"zz.rec": ["JUDGMENT_LIEN", "LIS_PENDENS"]}
    assert "i.source_id NOT IN ('zz.rec')" in doc_type_filter(states["ZZ"]["debtor_doc_types"])
    assert states["ZZ-CITY"]["debtor_doc_types"] == {
        "zz.city": ["TAX_LIEN_STATE"],
        "zz.rec": ["JUDGMENT_LIEN"],
    }
    assert states["ZZ"]["debts_only"] == ["zz.rec"]
    assert states["ZZ-LIST"] == _states()["ZZ-LIST"]


def test_no_files_change_nothing(tmp_path: Path) -> None:
    states = _states()
    add_match_sources(states, tmp_path)
    assert states == _states()


@pytest.mark.parametrize(
    ("name", "text", "says"),
    [
        ("debtors/QQ.yaml", "sources:\n  q.a: all\n", "not a run"),
        ("debtors/ZZ.yaml", "sources:\n  zz.debts: all\n", "already read"),
        ("owners/ZZ.yaml", "sources: [zz.parcels]\n", "already read"),
        ("owners/ZZ.yaml", "sources: [zz.x, zz.x]\n", "already read"),
        ("debtors/ZZ.yaml", "sources:\n  zz.rec:\n", "list of doc types"),
        ("debtors/ZZ.yaml", "sources:\n  zz.rec: []\n", "list of doc types"),
        ("debtors/ZZ.yaml", "sources: [zz.rec]\n", "README"),
        ("owners/ZZ.yaml", "sources: {zz.x: all}\n", "README"),
        ("debtors/ZZ.yaml", "", "not empty"),
        ("debtors/ZZ.yaml", "source:\n  zz.rec: all\n", "not empty"),
        ("debtors/ZZ-LIST.yaml", "sources:\n  zz.rec: all\n", "one list"),
    ],
)
def test_a_mistake_names_the_file(tmp_path: Path, name: str, text: str, says: str) -> None:
    _write(tmp_path, name, text)
    with pytest.raises(ValueError, match=says) as err:
        add_match_sources(_states(), tmp_path)
    assert name in str(err.value)


def test_committed_files_are_read_by_their_runs() -> None:
    import yaml

    for key in ("debtors", "courts", "owners"):
        for path in (MATCH_SOURCES / key).glob("*.yaml"):
            names = set(yaml.safe_load(path.read_text())["sources"])
            assert names <= set(STATES[path.stem][key])
            assert names <= set(state_sources(path.stem))


def test_the_weekly_job_downloads_what_the_matcher_reads() -> None:
    """A source or table the matcher reads but state_sources or TABLES_READ leaves out is not
    downloaded, and reads as empty without an error."""
    for run, spec in STATES.items():
        assert {*(spec.get("courts") or []), *(spec.get("writs") or [])} <= set(state_sources(run))
    read: set[str] = set(COLUMNS)
    for path in Path(resolve.__file__).parent.glob("*.py"):
        read |= set(re.findall(r'_view\(\s*con,[^()]*?,\s*"([a-z_]+)"\s*[,)]', path.read_text()))
    # The bankruptcy and death screens read their own sources' tables.
    assert {"judgment_lien_filing", "clock_event", "title_vesting"} <= read
    assert read <= set(TABLES_READ), sorted(read - set(TABLES_READ))


def test_recorder_indexes_name_their_debt_types() -> None:
    """A clerk's index holds deeds, mortgages and releases too, and a release names a debtor."""
    import yaml

    for path in (MATCH_SOURCES / "debtors").glob("*.yaml"):
        for source, types in yaml.safe_load(path.read_text())["sources"].items():
            if source.endswith(("recorder_index", "clerk_index")):
                assert isinstance(types, list), source
                assert not {"RELEASE", "DEED", "MORTGAGE", "OTHER"} & set(types), source


def _table(lake: Path, source: str, table: str, sql: str) -> None:
    (lake / source / table).mkdir(parents=True, exist_ok=True)
    duckdb.sql(sql).write_parquet(str(lake / source / table / "00000.parquet"))


def _recorder(lake: Path, source: str = "zz.rec") -> None:
    _table(
        lake,
        source,
        "instrument",
        """SELECT * FROM (VALUES ('j1', 'JUDGMENT_LIEN'), ('r1', 'RELEASE'), ('r2', 'RELEASE'),
           ('d1', 'DEED'), ('t1', 'TAX_LIEN_STATE')) t(instrument_uid, doc_type)""",
    )
    _table(
        lake,
        source,
        "instrument_party",
        """SELECT * FROM (VALUES ('j1', 'pj'), ('r1', 'pr'), ('r2', 'px'), ('d1', 'pd'),
           ('t1', 'pt'), ('d1', 'pj')) t(instrument_uid, party_id)""",
    )
    _table(
        lake,
        source,
        "party",
        """SELECT * FROM (VALUES ('pj'), ('pr'), ('px'), ('pd'), ('pt')) t(party_id)""",
    )
    _table(
        lake,
        source,
        "instrument_ref",
        """SELECT * FROM (VALUES ('r1', 'j1'), ('r2', 'd1')) t(from_uid, to_uid)""",
    )
    _table(lake, source, "address", "SELECT 'a1' AS address_id")
    (lake / source / "_counts.json").write_text("{}")


def _ids(lake: Path, table: str, column: str) -> set[str]:
    files = str(lake / "zz.rec" / table / "*.parquet")
    return {r[0] for r in duckdb.sql(f"SELECT {column} FROM read_parquet('{files}')").fetchall()}


def test_trimmed_lake_keeps_debts_and_what_cites_them(tmp_path: Path) -> None:
    lake, work = tmp_path / "lake", tmp_path / "out"
    _recorder(lake)
    _recorder(lake, "zz.other")
    before = sorted(p for p in lake.rglob("*"))
    with trimmed_lake(lake, {"zz.rec": ["JUDGMENT_LIEN", "TAX_LIEN_STATE"]}, work) as got:
        assert _ids(got, "instrument", "instrument_uid") == {"j1", "t1", "r1"}
        assert _ids(got, "instrument_party", "instrument_uid") == {"j1", "t1", "r1"}
        assert _ids(got, "party", "party_id") == {"pj", "pr", "pt"}
        assert _ids(got, "instrument_ref", "from_uid") == {"r1"}
        assert _ids(got, "address", "address_id") == {"a1"}
        assert (got / "zz.rec" / "_counts.json").exists()
        assert (got / "zz.other").resolve() == (lake / "zz.other").resolve()
    assert not list(work.iterdir())
    assert sorted(p for p in lake.rglob("*")) == before


def test_trimmed_lake_is_the_lake_when_nothing_is_there(tmp_path: Path) -> None:
    with trimmed_lake(tmp_path, {"zz.rec": ["JUDGMENT_LIEN"]}, tmp_path / "out") as got:
        assert got == tmp_path


def test_a_source_read_for_deeds_too_is_not_trimmed(monkeypatch: pytest.MonkeyPatch) -> None:
    spec = {
        "debts_only": ["zz.a", "zz.b"],
        "deeds": ["zz.b"],
        "debtor_doc_types": {"zz.a": ["JUDGMENT_LIEN"], "zz.b": ["JUDGMENT_LIEN"]},
    }
    monkeypatch.setitem(STATES, "ZZ", spec)
    assert resolve.debts_only("ZZ") == {"zz.a": ["JUDGMENT_LIEN"]}
