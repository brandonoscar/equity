"""The second adversarial review of the name reader (2026-12-30): an initial and a common surname.

Each case was read worse than main before the fix. Every name is invented; "main" in a
comment is origin/main's debtor_name_variants on the same string.

"""

from __future__ import annotations

import re

import pytest

from equity.matching.names import debtor_name_variants

STOP = set(
    [
        "JR",
        "SR",
        "II",
        "III",
        "IV",
        "AND",
        "OR",
        "ETAL",
        "ET",
        "AL",
        "TR",
        "TRUSTEE",
        "TTEE",
        "MR",
        "MRS",
        "MS",
        "DR",
        "THE",
        "OF",
        "C/O",
        "CO",
        "ATTN",
    ]
)


def key(s: str) -> str:
    """The matcher's name_key."""
    words = re.sub(r"[^A-Z0-9]+", " ", s.upper()).split()
    return " ".join(sorted({w for w in words if w not in STOP}))


def keys(raw: str) -> set[str]:
    return {key(v) for v, _ in debtor_name_variants(raw)}


# --- 1. BOTH trees: an initial + a common surname that is also a census first name (KIM,
# ROSE, DEAN, RAY, LYNN, SUNG) is read as a bare first name ('J KIM' like 'B JANE'), so the
# other part's surname is glued on: a person who is not in the string is invented and the
# printed one dropped. KIM, ROSE, DEAN, RAY are in first_and_surnames_1990.txt (the code's own
# list of top-300 surnames), which _printed_order honours but _bare does not.
@pytest.mark.parametrize(
    ("raw", "kept", "invented"),
    [
        # main: ['S KIM', 'J QUELLIN']; both: ['S KIM QUELLIN', 'J QUELLIN']
        ("S KIM & J QUELLIN", "S KIM", "S KIM QUELLIN"),
        # main: ['J KIM', 'P ZORVAN']; both: ['J KIM ZORVAN', 'P ZORVAN']
        ("J. KIM & P. ZORVAN", "J KIM", "J KIM ZORVAN"),
        # main: ['J KIM', 'ZORVAN PETER']; both: ['J KIM PETER', 'ZORVAN PETER']
        ("J KIM & ZORVAN PETER", "J KIM", "J KIM PETER"),
        # main: ['PETER ZORVAN', 'D ROSE']; both: ['PETER ZORVAN', 'D ROSE ZORVAN']
        ("PETER ZORVAN & D ROSE", "D ROSE", "D ROSE ZORVAN"),
        # main: ['J ROSE', 'M QUELLIN']; both: ['J ROSE QUELLIN', 'M QUELLIN']
        ("J. ROSE & M. QUELLIN", "J ROSE", "J ROSE QUELLIN"),
        # main: ['QUELLIN MARIA', 'R DEAN']; both: ['QUELLIN MARIA', 'QUELLIN R DEAN']
        ("QUELLIN MARIA & R DEAN", "R DEAN", "QUELLIN R DEAN"),
        # trust: main ['J KIM', 'ZORVAN PETER']; both ['J KIM PETER', 'ZORVAN PETER']
        ("J KIM TR & ZORVAN PETER TR", "J KIM", "J KIM PETER"),
        # estate: main ['J KIM', 'ZORVAN PETER']; both ['J KIM PETER', 'ZORVAN PETER']
        ("ESTATE OF J KIM & ZORVAN PETER", "J KIM", "J KIM PETER"),
    ],
)
def test_initial_and_common_surname_is_a_full_name(raw: str, kept: str, invented: str) -> None:
    got = keys(raw)
    assert key(invented) not in got, f"{raw!r} invented {invented!r}: {got}"
    assert key(kept) in got, f"{raw!r} dropped {kept!r}: {got}"


# --- 2. wt-names only: TOD closing the string is read out as a role (transfer on death), but
# 'ZORVAN MARY & TOD' is Mary and Tod Zorvan. main and wt-384: ['ZORVAN MARY', 'ZORVAN TOD'];
