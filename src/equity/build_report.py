"""What a failed build says in a public log.

The hosted loader's log is public and a build's own log is not: an error message can quote a
record, and a record names people. So the public line holds only what comes from this
repository or is a plain code: the error's type, the line of our code that raised it, an HTTP
status and the name of a table. The message itself stays in the build's log on that machine.
"""

from __future__ import annotations

import json
import re
import traceback
from collections import Counter
from pathlib import Path
from typing import Any

MARK = "BUILD FAILED "
_PACKAGE = Path(__file__).resolve().parent
_STATUS = re.compile(r"\bHTTP ([1-5]\d\d)\b")
_TABLE = re.compile(r'\bon table "?([a-z_]+)\b')


def _chain(error: BaseException) -> list[BaseException]:
    """The error, then what caused it."""
    out: list[BaseException] = []
    at: BaseException | None = error
    while at is not None and at not in out:
        out.append(at)
        at = at.__cause__ or (None if at.__suppress_context__ else at.__context__)
    return out


def _one(error: BaseException) -> str:
    parts = [type(error).__name__]
    message = str(error)
    if m := _STATUS.search(message):
        parts.append(f"HTTP {m[1]}")
    if type(error).__module__.split(".")[0] in ("duckdb", "_duckdb") and (
        t := _TABLE.search(message)
    ):
        parts.append(f"table {t[1]}")
    ours = [f for f in traceback.extract_tb(error.__traceback__)
            if Path(f.filename).resolve().is_relative_to(_PACKAGE)]  # fmt: skip
    if ours:
        f = ours[-1]
        where = Path(f.filename).resolve().relative_to(_PACKAGE).as_posix()
        parts.append(f"at {where}:{f.lineno} in {f.name}: {(f.line or '').strip()[:120]}")
    return " ".join(parts)


def describe(error: BaseException) -> str:
    """One line on an error and its causes, with nothing a source sent."""
    return " <- ".join(_one(e) for e in _chain(error)[:4])


def left_summary(left: list[dict[str, Any]]) -> str:
    """ "12 parts left (00003, 00007, ...): 11x <error>; 1x <error>"."""
    numbers = ", ".join(x["part"] for x in left[:10]) + (", ..." if len(left) > 10 else "")
    causes = Counter(x["error"] for x in left).most_common(3)
    return f"{len(left)} parts left ({numbers}): " + "; ".join(f"{n}x {c}" for c, n in causes)


def failure_line(summary: str) -> str:
    """The line a build ends its log with; read back by failure_in."""
    return MARK + json.dumps(summary)


def failure_in(log: Path) -> str:
    """The summary a build's log ends with. Without one the build was killed, and the log's
    last lines are not repeated: they may quote a record."""
    found = ""
    if log.exists():
        for line in log.read_text(encoding="utf-8", errors="replace").splitlines():
            if line.startswith(MARK):
                found = str(json.loads(line[len(MARK) :]))
    return found or "no reason in its log: killed, or it failed before the build began"
