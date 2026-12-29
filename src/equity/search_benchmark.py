"""Does search find a name written another way? Fixed cases on made-up names, and the same
changes made to real names of the index at hand.

    uv run python -m equity.search_benchmark                 # the made-up cases
    uv run python -m equity.search_benchmark --db data/search_index.duckdb --real 10

Each made-up case is a question, the record it must find in the first ten, and namesake traps:
records that share words with the question but are somebody else, which must rank below it. The
real ones take indexed names each change applies to (a surname in O', a company's L.L.C.), write
the question the other way, and count how often the record's name comes back in the first ten,
with the time taken. No real name is printed or stored.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import duckdb

from equity import name_spellings, search
from equity.search_index import DEFAULT_DB, connect

TOP = 10


@dataclass(frozen=True)
class Case:
    kind: str
    query: str
    want: str
    traps: tuple[str, ...] = ()
    floor: float = 0.74  # the least score the wanted record may have


# Made-up people and companies: common name words put together at random, no record copied.
CASES = (
    Case("apostrophe", "TESTOWEN O'BRIEN", "OBRIEN TESTOWEN",
         ("BRIEN TESTOWEN", "OBRIEN TESTINA"), 0.9),
    Case("apostrophe", "TESTOWEN OBRIEN", "O'BRIEN, TESTOWEN", ("BRIEN TESTOWEN",), 0.9),
    Case("apostrophe", "TESTOWEN O\u2019BRIEN", "OBRIEN TESTOWEN", ("BRIEN TESTOWEN",), 0.9),
    Case("apostrophe", "TESTLIA D'ANGELO", "DANGELO TESTLIA", ("ANGELO TESTLIA",), 0.9),
    Case("surname_start", "TESTIAN MC DONALD", "MCDONALD TESTIAN", ("DONALD TESTIAN",), 0.9),
    Case("surname_start", "TESTIAN MCDONALD", "MC DONALD TESTIAN", ("DONALD TESTIAN",), 0.9),
    Case("surname_start", "TESTINA DE LA CRUZ", "DELACRUZ TESTINA", ("CRUZ TESTINA",), 0.9),
    Case("surname_start", "TESTINA DELACRUZ", "DE LA CRUZ TESTINA", ("CRUZ TESTINA",), 0.9),
    Case("surname_start", "TESTDICK VANDYKE", "VAN DYKE TESTDICK", ("DYKE TESTDICK",), 0.9),
    Case("hyphen", "TESTMARY SMITH-JONES", "SMITHJONES TESTMARY", ("JONES TESTMARY",), 0.9),
    Case("hyphen", "TESTMARY SMITH-JONES", "JONES TESTMARY", ("JONES TESTMARK",)),
    Case("accent", "TESTJOSE MU\u00d1OZ", "MUNOZ TESTJOSE", ("MUNIZ TESTJOSE",), 0.9),
    Case("accent", "TESTJOSE MUNOZ", "MU\u00d1OZ TESTJOSE", ("MUNIZ TESTJOSE",), 0.9),
    Case("accent", "TESTANA GARC\u00cdA", "GARCIA TESTANA", ("GARZA TESTANA",), 0.9),
    Case("legal_form", "TESTACME HOLDINGS LLC", "TESTACME HOLDINGS, L.L.C.",
         ("TESTACME HOLDINGS INC",), 0.9),
    Case("legal_form", "TESTACME HOLDINGS L.L.C.", "TESTACME HOLDINGS LLC",
         ("TESTACME HOLDINGS INC",), 0.9),
    Case("legal_form", "TESTACME HOLDINGS LLC", "TESTACME HOLDINGS LIMITED LIABILITY COMPANY",
         ("TESTACME HOLDINGS INC",), 0.9),
    Case("legal_form", "TESTBOLT INC", "TESTBOLT INCORPORATED", ("TESTBOLT LLC",), 0.9),
    Case("legal_form", "TESTBOLT LLC", "TESTBOLT L.L.C.", ("TESTBOLT INC", "LEE C TESTBOLT"), 0.9),
    Case("company_word", "TESTPINE PROPERTIES LLC", "TESTPINE PROPS LLC",
         ("TESTPINE PROPANE LLC",), 0.9),
    Case("company_word", "TESTPINE PROP MGMT", "TESTPINE PROPERTY MANAGEMENT",
         ("TESTPINE MANOR MANAGEMENT",), 0.85),
    Case("company_word", "TESTPINE 1ST NATL BANK", "TESTPINE FIRST NATIONAL BANK",
         ("TESTPINE SECOND NATIONAL BANK",), 0.85),
    Case("name_cut_short", "WM TESTBORN", "TESTBORN WILLIAM", ("TESTBORN WILMA",), 0.9),
    Case("name_cut_short", "CHARLES TESTBORN", "TESTBORN CHAS", ("TESTBORN CHASE",), 0.9),
    Case("nickname", "BILL TESTSON", "TESTSON WILLIAM ALLEN",
         ("TESTSON ALLEN", "TESTSON WILMA ALLEN"), 0.8),
    Case("nickname", "PAT O'TESTLEY", "OTESTLEY PATRICK", ("TESTLEY PATTON",), 0.85),
    Case("nickname", "BOB A TESTSON", "TESTSON ROBERT ALLEN", ("TESTSON ROBERTA B",), 0.8),
    Case("middle_name", "TESTLEE ALLEN CARTWRIGHT", "CARTWRIGHT TESTLEE", ("CARTWRIGHT TESTLEAH",)),
    Case("middle_name", "TESTLEE CARTWRIGHT", "CARTWRIGHT TESTLEE ALLEN",
         ("CARTWRIGHT TESTLEAH ALLEN",), 0.9),
    Case("middle_initial", "TESTLEE A CARTWRIGHT", "CARTWRIGHT TESTLEE ALLEN",
         ("CARTWRIGHT TESTLEE BRUCE",), 0.8),
    Case("one_letter", "TESTSTEPHENSN GRAY", "GRAY TESTSTEPHENSON", ("GRAY TESTSTEWART",), 0.8),
    Case("one_letter", "TESTMAIA GONZALES", "GONZALEZ TESTMAIA", ("GONSALVES TESTMARK",), 0.8),
    Case("sound", "TESTANN PHLOYD", "FLOYD TESTANN", ("FLOOD TESTANN",), 0.8),
    Case("word_order", "TESTWOOD, GRACE M", "GRACE M TESTWOOD", ("GRACIE N TESTWOOD",), 1.0),
)  # fmt: skip


def catalog(db: Path) -> duckdb.DuckDBPyConnection:
    """A small index of every record and trap in CASES."""
    con = connect(db)
    con.execute(
        "INSERT INTO sources (source_id, state, version, indexed_at) "
        "VALUES ('oh.testcounty.parcels', 'OH', 'v1', now())"
    )
    raws = sorted({n for c in CASES for n in (c.want, *c.traps)})
    con.executemany(
        "INSERT INTO names (source_id, party_id, raw_name, name_key, name_flag) VALUES "
        "('oh.testcounty.parcels', ?, ?, name_key(?), name_flag(?))",
        [(f"p{i}", n, n, n) for i, n in enumerate(raws)],
    )
    con.execute("INSERT INTO name_words SELECT DISTINCT unnest(string_split(name_key, ' ')) AS "
                "word, name_key, source_id FROM names")  # fmt: skip
    con.execute("INSERT INTO word_sounds SELECT DISTINCT word, soundex(word) FROM name_words")
    con.execute("""
        INSERT INTO word_edits SELECT DISTINCT word, unnest(list_append(list_transform(
            range(1, length(word) + 1), lambda i: word[:i - 1] || word[i + 1:]), word)) AS del
        FROM word_sounds WHERE length(word) >= 4 ORDER BY del""")
    return con


def check(con: duckdb.DuckDBPyConnection, case: Case) -> str | None:
    """What is wrong with the answer to one case, or None."""
    hits = search.search(con, case.query, limit=TOP)
    at = {h.raw_name: (i, h.score) for i, h in reversed(list(enumerate(hits)))}
    if case.want not in at:
        return f"{case.query!r} does not find {case.want!r}"
    i, score = at[case.want]
    if score < case.floor:
        return f"{case.query!r}: {case.want!r} scores {score}, under {case.floor}"
    over = [t for t in case.traps if t in at and at[t][0] < i]
    return f"{case.query!r}: {over} above {case.want!r}" if over else None


def _swap(pairs: dict[str, str]) -> Callable[[str], str]:
    def change(raw: str) -> str:
        return " ".join(pairs.get(w, w) for w in re.split(r"[^A-Z0-9'&-]+", raw.upper()) if w)

    return change


# (kind, SQL on raw_name and name_key for the names it applies to, how to ask for them)
REAL: tuple[tuple[str, str, Callable[[str], str]], ...] = (
    ("O'X asked as OX", r"regexp_matches(upper(raw_name), '\b[OD]''[A-Z]{4}')",
     lambda s: s.upper().replace("'", "")),
    ("MC X asked as MCX", r"regexp_matches(upper(raw_name), '\bMC [A-Z]{4}')",
     lambda s: re.sub(r"\bMC ", "MC", s.upper())),
    ("MCX asked as MC X", r"regexp_matches(upper(raw_name), '\bMC[A-Z]{5}')",
     lambda s: re.sub(r"\bMC", "MC ", s.upper())),
    ("DE LA X asked as DELAX", r"regexp_matches(upper(raw_name), '\bDE LA [A-Z]{4}')",
     lambda s: s.upper().replace("DE LA ", "DELA")),
    ("L.L.C. asked as LLC", r"regexp_matches(upper(raw_name), '\bL\. ?L\. ?C\b')",
     lambda s: re.sub(r"\bL\. ?L\. ?C\b\.?", "LLC", s.upper())),
    ("LLC asked as L.L.C.", r"regexp_matches(upper(raw_name), '\bLLC$')",
     lambda s: re.sub(r"\bLLC$", "L.L.C.", s.upper())),
    ("INCORPORATED asked as INC", r"regexp_matches(upper(raw_name), '\bINCORPORATED\b')",
     _swap({"INCORPORATED": "INC"})),
    ("PROPERTIES asked as PROPS", r"regexp_matches(upper(raw_name), '\bPROPERTIES\b')",
     _swap({"PROPERTIES": "PROPS"})),
    ("WM asked as WILLIAM", r"regexp_matches(upper(raw_name), '\bWM\b')", _swap({"WM": "WILLIAM"})),
    ("WILLIAM X asked as BILL",
     r"regexp_matches(upper(raw_name), '\bWILLIAM\b') AND party_kind <> 'org'",
     _swap({"WILLIAM": "BILL"})),
    ("accents typed without", r"regexp_matches(upper(raw_name), '[ÁÉÍÓÚÑÇ]')", name_spellings.fold),
    ("as written", "party_kind <> 'org'", str.upper),
)  # fmt: skip


def measure(con: duckdb.DuckDBPyConnection, n: int, seed: int = 7) -> list[dict[str, Any]]:
    """Per change, how many of n real names asked for that way come back in the first TOP."""
    con.execute("SET threads = 1")  # the same sample every time
    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE _asked AS SELECT raw_name, name_key, party_kind FROM (
            SELECT * FROM names USING SAMPLE 1% (system, {int(seed)}))
        WHERE name_flag IS NULL AND length(name_key) >= 8
          AND len(string_split(name_key, ' ')) BETWEEN 2 AND 5""")  # noqa: S608
    con.execute("RESET threads")
    out = []
    for kind, applies, ask in REAL:
        rows = con.execute(f"""
            SELECT DISTINCT raw_name, name_key FROM _asked WHERE {applies}
            ORDER BY hash(raw_name) LIMIT {int(n)}""").fetchall()  # noqa: S608  # fmt: skip
        found, times = 0, []
        for raw, key in rows:
            t0 = time.perf_counter()
            hits = search.search(con, ask(str(raw)), limit=TOP)
            times.append(time.perf_counter() - t0)
            found += any(h.name_key == key for h in hits)
        times.sort()
        out.append({"change": kind, "asked": len(rows), "found": found,
                    "median_s": round(times[len(times) // 2], 2) if times else None,
                    "slowest_s": round(times[-1], 2) if times else None})  # fmt: skip
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--db", type=Path, default=DEFAULT_DB)
    ap.add_argument("--real", type=int, default=0, help="real names per change, from --db")
    a = ap.parse_args(argv)
    if a.real:
        for row in measure(connect(a.db, read_only=True), a.real):
            print(json.dumps(row))
        return 0
    con = catalog(Path(":memory:"))
    wrong: dict[str, list[str]] = defaultdict(list)
    for c in CASES:
        if said := check(con, c):
            wrong[c.kind].append(said)
    for kind in dict.fromkeys(c.kind for c in CASES):
        total = sum(c.kind == kind for c in CASES)
        print(f"{kind:16} {total - len(wrong[kind])} of {total}")
        for said in wrong[kind]:
            print(f"    {said}")
    return 1 if any(wrong.values()) else 0


if __name__ == "__main__":
    sys.exit(main())
