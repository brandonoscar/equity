"""config/match_sources/: extra debtor and owner sources, one file per run."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from equity.matching.resolve import (
    MATCH_SOURCES,
    STATES,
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
    states = _states()
    add_match_sources(states, tmp_path)
    assert states["ZZ"]["debtors"] == ["zz.debts", "zz.rec", "zz.taxes"]
    assert states["ZZ"]["owners"] == ["zz.parcels", "zz.owners"]
    # Only the named source is limited: the run's own lists keep every record they had.
    assert states["ZZ"]["debtor_doc_types"] == {"zz.rec": ["JUDGMENT_LIEN", "LIS_PENDENS"]}
    assert "i.source_id NOT IN ('zz.rec')" in doc_type_filter(states["ZZ"]["debtor_doc_types"])
    assert states["ZZ-CITY"]["debtor_doc_types"] == {
        "zz.city": ["TAX_LIEN_STATE"],
        "zz.rec": ["JUDGMENT_LIEN"],
    }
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

    for key in ("debtors", "owners"):
        for path in (MATCH_SOURCES / key).glob("*.yaml"):
            names = set(yaml.safe_load(path.read_text())["sources"])
            assert names <= set(STATES[path.stem][key])
            assert names <= set(state_sources(path.stem))
