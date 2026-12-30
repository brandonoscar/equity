"""Fail a pull request whose new database step number is already taken: by another step on main
now, or by a step another open pull request adds.

Two branches can each add V0066, each pass its own tests, and break main once both are merged
(equity.schema.migrate.discover refuses the pair). The number is compared with main as it is at
this moment, not as it was when the branch started. The same file in two pull requests (one
stacked on the other) is no clash.

Runs in CI on pull requests (GITHUB_REPOSITORY, GITHUB_TOKEN and PR_NUMBER set); anywhere else
it reports that there is nothing to compare.
"""

from __future__ import annotations

import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Mapping
from typing import Any

DIR = "src/equity/schema/migrations"
STEP = re.compile(r"^V(\d{4})__[a-z0-9_]+\.sql$")
Steps = Mapping[str, str]  # file name -> git blob id


def clashes(mine: Steps, main: Steps, others: Mapping[int, Steps]) -> list[str]:
    """What stops this pull request from adding its new steps, one line each."""

    def number(name: str) -> str:
        return name[:5]

    found = []
    for name in sorted(set(mine) - set(main)):
        for taken in sorted(n for n in main if number(n) == number(name)):
            found.append(f"{name}: main already has {taken}; take the next free number")
        for pr, steps in sorted(others.items()):
            for other in sorted(set(steps) - set(main)):
                if number(other) == number(name) and (other, steps[other]) != (name, mine[name]):
                    found.append(f"{name}: pull request {pr} also adds {other}; one of the two "
                                 "takes the next free number")  # fmt: skip
    return found


def _get(url: str, token: str) -> Any:
    req = urllib.request.Request(  # noqa: S310  (https api.github.com only)
        url, headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"}
    )
    for wait in (2, 8, None):
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:  # noqa: S310
                return json.load(resp)
        except (urllib.error.URLError, TimeoutError):
            if wait is None:
                raise
            time.sleep(wait)
    return None


def steps_at(get: Callable[[str], Any], ref: str) -> dict[str, str]:
    rows = get(f"contents/{DIR}?ref={ref}")
    return {r["name"]: r["sha"] for r in rows if STEP.match(r["name"])}


def open_pulls(get: Callable[[str], Any]) -> list[int]:
    out: list[int] = []
    page = 1
    while rows := get(f"pulls?state=open&base=main&per_page=100&page={page}"):
        out += [int(r["number"]) for r in rows]
        page += 1
    return out


def check(get: Callable[[str], Any], pr: int) -> list[str]:
    main_steps = steps_at(get, "main")
    others = {n: steps_at(get, f"refs/pull/{n}/head") for n in open_pulls(get) if n != pr}
    return clashes(steps_at(get, f"refs/pull/{pr}/head"), main_steps, others)


def main() -> int:
    repo, token, pr = (os.environ.get(k, "") for k in ("GITHUB_REPOSITORY", "GITHUB_TOKEN",
                                                       "PR_NUMBER"))  # fmt: skip
    if not (repo and token and pr):
        print("migration numbers: not a pull request, nothing to compare")
        return 0
    root = f"https://api.github.com/repos/{repo}/"
    found = check(lambda path: _get(root + path, token), int(pr))
    for line in found:
        print(line)
    print(f"migration numbers: {len(found)} clash(es)")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
