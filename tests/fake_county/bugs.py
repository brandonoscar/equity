"""Planted bugs: each breaks one thing the matcher must get right, for one run, so the made-up
towns can show they would catch it (each must lower the towns' score). They patch module
constants and functions the matcher reads at run time; the matcher's code is not changed."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager, ExitStack, contextmanager
from typing import Any
from unittest import mock

from equity.matching import nicknames, resolve, review

NOOP = "SELECT 1;"


def _swap(obj: Any, attr: str, new: Any) -> Callable[[], AbstractContextManager[Any]]:
    return lambda: mock.patch.object(obj, attr, new)


def _sql(attr: str, old: str, new: str) -> Callable[[], AbstractContextManager[Any]]:
    """resolve.<attr> with `old` replaced by `new` (it must be there)."""

    @contextmanager
    def patch() -> Iterator[None]:
        sql = getattr(resolve, attr)
        assert old in sql, f"{attr} no longer holds {old!r}: update the bug"
        with mock.patch.object(resolve, attr, sql.replace(old, new)):
            yield

    return patch


def _reversed_ranks() -> AbstractContextManager[Any]:
    worst_first = tuple((r, d, -n) for r, d, n in resolve.RULES)
    return mock.patch.object(resolve, "RULES", worst_first)


def _no_trust_words() -> AbstractContextManager[Any]:
    kept = tuple(w for w in resolve.STOP if w not in {"TR", "TRUSTEE", "TTEE"})
    return mock.patch.object(resolve, "STOP", kept)


@contextmanager
def _all(*makers: Callable[[], AbstractContextManager[Any]]) -> Iterator[None]:
    with ExitStack() as stack:
        for make in makers:
            stack.enter_context(make())
        yield


# name -> (what it breaks, a context manager factory)
BUGS: dict[str, tuple[str, Callable[[], AbstractContextManager[Any]]]] = {
    "suffix_ignored": (
        "JR and SR no longer keep a father and son apart",
        _sql("MATCH_SQL", "AND NOT suffix_conflict(d.suffix_key, o.suffix_key)", ""),
    ),
    "trust_words_kept": (
        "TR, TRUSTEE and TTEE stay in the name key",
        _no_trust_words,
    ),
    "no_name_variants": (
        "joint names (SMITH JOHN & MARY) are not split into each person",
        _swap(
            __import__("equity.matching.names", fromlist=["x"]),
            "debtor_name_variants",
            lambda raw: [],
        ),
    ),
    "street_words_unread": (
        "STREET and ST are no longer one word in an address",
        _swap(review, "WORDS", {}),
    ),
    "nicknames_unread": (
        "BILL is no longer read as WILLIAM",
        _swap(nicknames, "nickname_map", lambda: {}),
    ),
    "typo_rule_off": (
        "a one-letter typo in a name at the same address is not caught",
        _sql("TYPO_SQL", resolve.TYPO_SQL, NOOP),
    ),
    "middle_rule_off": (
        "a middle name against its initial at the same address is not caught",
        _sql("MIDDLE_SQL", resolve.MIDDLE_SQL, NOOP),
    ),
    "unit_rule_off": (
        "an address with an APT is not the same building",
        _sql("UNIT_SQL", resolve.UNIT_SQL, NOOP),
    ),
    "lien_on_parcel_off": (
        "a debt recorded against a parcel does not link to its owner",
        _sql("PARCEL_ON_LIEN_SQL", resolve.PARCEL_ON_LIEN_SQL, NOOP),
    ),
    "worst_rule_wins": (
        "when several rules match a pair, the weakest one decides",
        _reversed_ranks,
    ),
}
