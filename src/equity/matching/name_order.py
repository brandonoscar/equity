"""How a source prints a person's name, and where a surname starts and ends in it.

Owner rolls print "SMITH JOHN" (last_first) or "JOHN SMITH" (first_last). Most of a
joint string's reading does not depend on it ("SMITH JOHN & JANE" can only be one way), but
"JOHN SMITH & JANE" can: in a last_first roll it is JOHN SMITH (the surname JOHN?) and JANE,
in a first_last roll JOHN SMITH and JANE SMITH. Each source's order is in
config/name_order.yaml, measured from its stored raw names (measure_order); a source not
listed is read as before, from the string alone.

A surname can be more than one word: VAN DYKE, DE LA CRUZ, O BRIEN (O'BRIEN once its
apostrophe is a space), VAN DER BERG. surname_span finds it from the particles that open
it (PARTICLES), so "VAN DYKE JOHN & MARY" gives MARY VAN DYKE, not VAN MARY. A particle
counts only where a given name is still left beside it ("LE ANH": LE is the whole surname).

Pure string rules and a fixed word list; no model and no lookup of people.
"""

from __future__ import annotations

from collections.abc import Iterable
from functools import cache
from pathlib import Path
from typing import Literal

import yaml

from equity.config import CONFIG_DIR

Order = Literal["last_first", "first_last"]
ORDERS: tuple[Order, ...] = ("last_first", "first_last")
CONFIG = CONFIG_DIR / "name_order.yaml"

# Words that open a surname of more than one word (Dutch, German, French, Spanish, Italian,
# Portuguese, Irish, Arabic). VAN DER BERG and DE LA CRUZ take two. One letter (O BRIEN,
# D ANGELO) counts only at the start of a LAST FIRST name: before a FIRST LAST surname it is
# far more often a middle initial (MARY D SMITH). Left out on purpose: LE, DO, LO (whole
# Vietnamese and Chinese surnames: LE MINH ANH is LE, given MINH ANH) and Y (an initial).
PARTICLES = frozenset({
    "VAN", "VON", "DER", "DEN", "DE", "DEL", "DELA", "DELLA", "DELLE", "DEGLI", "DEI", "DES",
    "DI", "DA", "DAL", "DALLA", "DOS", "DAS", "DU", "LA", "TER", "TEN",
    "ST", "STE", "SAINT", "BIN", "IBN", "AL", "EL", "MAC", "MC", "LOS", "LAS", "VANDER",
    "VANDEN", "VANDE", "SAN", "SANTA",
})  # fmt: skip
LETTER_PARTICLES = frozenset({"O", "D"})
SUFFIX = frozenset({"JR", "SR", "II", "III", "IV", "V", "2ND", "3RD"})


def _particle(w: str, letters: bool) -> bool:
    return w in PARTICLES or (letters and w in LETTER_PARTICLES)


def surname_span(words: list[str], order: Order) -> tuple[int, int]:
    """[start, end) of the surname in one person's words (suffixes JR, SR... aside).

    last_first: the first word, with the particles before it ("VAN DER BERG ANNA" -> 0, 3).
    first_last: the last word of two letters or more, with the particles before it ("ANNA
    VAN DER BERG" -> 1, 4).
    A particle is taken only when a given name is still left beside the surname."""
    core = [i for i, w in enumerate(words) if w not in SUFFIX]
    if not core:
        return (0, 0)
    if order == "last_first":
        i = core[0]
        j = i
        while j < len(words) - 1 and _particle(words[j], letters=j == i):
            j += 1
        # a given name of two letters or more must be left: in "DAS ANILKA K" DAS is the
        # whole surname, ANILKA the given name and K its initial
        rest = [k for k in core if k > j and len(words[k]) > 1]
        return (i, j + 1) if rest else (i, i + 1)
    full = [k for k in core if len(words[k]) > 1]  # a trailing initial is no surname
    i = full[-1] if full else core[-1]
    j = i
    while j - 1 > core[0] and _particle(words[j - 1], letters=False):
        j -= 1
    return (j, i + 1)


def surname(words: list[str], order: Order) -> list[str]:
    a, b = surname_span(words, order)
    return words[a:b]


@cache
def _config(path: Path = CONFIG) -> dict[str, Order]:
    if not path.exists():
        return {}
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    out: dict[str, Order] = {}
    for sid, row in (raw.get("sources") or {}).items():
        order = row.get("order") if isinstance(row, dict) else row
        if order not in ORDERS:
            raise ValueError(f"{path}: {sid}: order must be one of {ORDERS}, not {order!r}")
        out[str(sid)] = order
    return out


def source_order(source_id: str | None, path: Path = CONFIG) -> Order | None:
    """The word order a source prints person names in, or None when it is not measured."""
    return _config(path).get(source_id or "") if source_id else None


# measure_order: a source's order is called only when the names say it plainly. Of its
# two-word person names whose words are not both first names, a share of at least
# ORDER_MIN must open with the first name (first_last) or close with it (last_first), over
# at least ORDER_MIN_NAMES names; otherwise the source stays unmeasured (None).
ORDER_MIN = 0.9
ORDER_MIN_NAMES = 200


def measure_order(
    names: Iterable[str], first_names: set[str]
) -> tuple[Order | None, dict[str, int]]:
    """The order a list of raw person names is printed in, with the counts behind it.

    Counts only two-word names ("SMITH JOHN" / "JOHN SMITH"), where exactly one word is a
    first name (first_names: the 1990 Census lists): that word's place tells the order."""
    first = last = 0
    for raw in names:
        words = [w for w in (raw or "").upper().replace(",", " ").split() if w not in SUFFIX]
        if len(words) != 2:
            continue
        a, b = (w in first_names for w in words)
        if a and not b:
            first += 1
        elif b and not a:
            last += 1
    n = first + last
    counts = {"first_name_first": first, "first_name_last": last, "names": n}
    if n < ORDER_MIN_NAMES:
        return None, counts
    if first / n >= ORDER_MIN:
        return "first_last", counts
    if last / n >= ORDER_MIN:
        return "last_first", counts
    return None, counts


def measure_lake(
    lake: Path, source_ids: Iterable[str] | None = None
) -> dict[str, dict[str, object]]:
    """measure_order for each source in a local lake that has a party table, from its stored
    raw names (party_kind other than 'org'). Reads only; nothing is reloaded."""
    import duckdb

    from equity.matching.names import first_names

    con = duckdb.connect()
    fn = set(first_names())
    wanted = set(source_ids) if source_ids else None
    out: dict[str, dict[str, object]] = {}
    for party in sorted(lake.glob("*/party")):
        sid = party.parent.name
        if wanted is not None and sid not in wanted:
            continue
        rows = con.execute(
            "SELECT DISTINCT raw_name FROM read_parquet(?) WHERE raw_name IS NOT NULL "
            "AND coalesce(party_kind, '') <> 'org' AND superseded_at IS NULL",
            [str(party / "*.parquet")],
        ).fetchall()
        order, counts = measure_order((r[0] for r in rows), fn)
        out[sid] = {"order": order, **counts}
    return out


def main(argv: list[str] | None = None) -> int:
    import argparse

    p = argparse.ArgumentParser(
        description="Measure each source's person-name word order from its stored raw names "
        "(prints YAML for config/name_order.yaml)."
    )
    p.add_argument("--lake", type=Path, default=Path("data/lake"))
    p.add_argument("--source", action="append", help="only these source ids")
    args = p.parse_args(argv)
    rows = measure_lake(args.lake, args.source)
    print(yaml.safe_dump({"sources": {k: v for k, v in rows.items() if v["order"]}},
                         sort_keys=True), end="")  # fmt: skip
    for sid, v in rows.items():
        if not v["order"]:
            print(f"# not called: {sid} {v}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
