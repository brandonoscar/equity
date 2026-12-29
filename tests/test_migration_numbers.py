"""ci/check_migration_numbers.py: two branches that take the same database step number."""

from __future__ import annotations

import importlib.util
from pathlib import Path
from typing import Any

import pytest

SPEC = importlib.util.spec_from_file_location(
    "check_migration_numbers", Path(__file__).parents[1] / "ci" / "check_migration_numbers.py"
)
assert SPEC is not None and SPEC.loader is not None
cmn = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(cmn)

MAIN = {"V0001__a.sql": "s1", "V0002__b.sql": "s2"}


def _api(pulls: dict[int, dict[str, str]]) -> Any:
    def get(path: str) -> Any:
        if path.startswith("pulls?"):
            return [{"number": n} for n in pulls] if path.endswith("page=1") else []
        ref = path.rsplit("ref=", 1)[1]
        steps = MAIN if ref == "main" else pulls[int(ref.split("/")[2])]
        return [{"name": n, "sha": s} for n, s in steps.items()] + [
            {"name": "__init__.py", "sha": "x"}
        ]

    return get


def test_two_open_pull_requests_with_one_number_both_fail() -> None:
    pulls = {7: {**MAIN, "V0003__mine.sql": "m"}, 8: {**MAIN, "V0003__theirs.sql": "t"}}
    for pr, other in ((7, 8), (8, 7)):
        found = cmn.check(_api(pulls), pr)
        assert len(found) == 1 and f"pull request {other} also adds V0003__" in found[0]


def test_a_number_main_took_after_the_branch_started_fails() -> None:
    old = {"V0001__a.sql": "s1", "V0002__mine.sql": "m"}  # branched before main had V0002__b
    assert cmn.check(_api({7: old}), 7) == [
        "V0002__mine.sql: main already has V0002__b.sql; take the next free number"
    ]


def test_no_clash_for_other_numbers_stacked_branches_or_no_new_step() -> None:
    mine = {**MAIN, "V0003__mine.sql": "m"}
    pulls = {7: mine, 8: {**mine, "V0004__next.sql": "n"}, 9: MAIN, 10: {"V0001__a.sql": "s1"}}
    assert [cmn.check(_api(pulls), n) for n in pulls] == [[], [], [], []]


def test_same_file_name_with_other_content_is_a_clash() -> None:
    pulls = {7: {**MAIN, "V0003__x.sql": "m"}, 8: {**MAIN, "V0003__x.sql": "t"}}
    assert len(cmn.check(_api(pulls), 7)) == 1


def test_outside_a_pull_request_there_is_nothing_to_compare(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.delenv("PR_NUMBER", raising=False)
    assert cmn.main() == 0
    assert "nothing to compare" in capsys.readouterr().out
