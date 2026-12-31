"""Time the index's lookups, cold and warm, and fingerprint their answers.

    uv run python -m equity.search_timing --out data/derived/search_timing/before.json
    uv run python -m equity.search_timing --out after.json --against before.json

The same records are asked every time (picked by the hash of their id, and kept in the output
file, so `--against` asks exactly those). Kinds: `name` (as written), `typo` (one letter
dropped), `address`, `show` (one party), `parcel`, `facts` (a lead's fact sheet), `leads`
(a state's best leads), `judgments` (a state's ranked judgments, and one debt kind's),
`judgment` (one judgment's sheet), `business` (one registered business) and `category` (every
opportunity category, in one state and in all). A cold time is the first run on a new
connection with the operating system's file cache dropped (Linux, as root; `cold_cache` says
whether it could be); a warm time is the next run on that connection. Each answer's SHA-256 is
kept, never the answer: `--against` reports the queries whose answer differs. A lookup the
database refuses (out of memory or disk) is timed and kept as its error, which matches
nothing. The file names real records: keep it under data/derived/ (git-ignored)."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time
from collections.abc import Callable
from datetime import date
from functools import partial
from pathlib import Path
from typing import Any

import duckdb

from equity.search_index import DEFAULT_DB, connect

AS_OF = date(2026, 12, 24)  # fact sheets count ages to it: fixed, so runs compare
KINDS = ("name", "typo", "address", "show", "parcel", "facts", "leads", "judgments", "judgment",
         "business", "category")  # fmt: skip
DROP_CACHES = Path("/proc/sys/vm/drop_caches")


def pick(con: duckdb.DuckDBPyConnection, n: int) -> dict[str, list[Any]]:
    """n queries of each kind: half the parties and parcels from leads (many records), half
    from the whole index (most have few)."""

    def ids(sql: str) -> list[Any]:
        return [r[0] if len(r) == 1 else list(r) for r in con.execute(sql).fetchall()]

    half = max(1, n // 2)
    names = ids(f"""
        SELECT raw_name, name_key FROM names
        WHERE hash(party_id) % 1009 = 7 AND party_kind <> 'org' AND name_flag IS NULL
          AND contains(name_key, ' ') AND length(name_key) >= 8
        ORDER BY hash(party_id || source_id) LIMIT {n}""")  # noqa: S608
    typos = []
    for _raw, key in names:
        longest = max(key.split(" "), key=len)
        typos.append(key.replace(longest, longest[:2] + longest[3:], 1))
    leads = ids(f"""
        SELECT lead_id FROM leads WHERE grade IN ('A', 'B')
        ORDER BY hash(lead_id) LIMIT {n}""")  # noqa: S608
    lead_rows = con.execute(
        "SELECT debtor_refs[1], parcel_uids[1] FROM leads WHERE lead_id IN "  # noqa: S608
        f"({', '.join(str(x) for x in leads) or 'NULL'}) ORDER BY hash(lead_id)"
    ).fetchall()[:half]
    # indexes built before the judgments tables, and an empty one, have none to ask for
    ranked = "court_judgments" if _filled(con, "court_judgments") else "judgments_ranked"
    states = ids(f"SELECT state FROM {ranked} GROUP BY 1 ORDER BY count(*) DESC, 1 LIMIT {n}") if (  # noqa: S608
        _filled(con, ranked)) else []  # fmt: skip
    kinds = ids(f"SELECT debt_kind FROM {ranked} GROUP BY 1 ORDER BY count(*) DESC, 1 LIMIT 2") if (  # noqa: S608
        states) else []  # fmt: skip
    from equity.opportunities import list_categories

    cats = [c["id"] for c in list_categories()]
    return {
        "name": [r for r, _k in names],
        "typo": typos,
        "address": ids(f"""
            SELECT line1, zip5 FROM addresses WHERE hash(address_id) % 1009 = 7
              AND line1 IS NOT NULL AND zip5 IS NOT NULL AND regexp_matches(line1, '^[0-9]+ ')
            ORDER BY hash(address_id) LIMIT {n}"""),  # noqa: S608
        "show": [r[0] for r in lead_rows]
        + ids(f"""
            SELECT source_id || ':' || party_id FROM names WHERE hash(party_id) % 1009 = 8
            ORDER BY hash(party_id || source_id) LIMIT {n - half}"""),  # noqa: S608
        "parcel": [r[1] for r in lead_rows]
        + ids(f"""
            SELECT DISTINCT parcel_uid FROM parcels WHERE hash(parcel_uid) % 1009 = 7
            ORDER BY hash(parcel_uid) LIMIT {n - half}"""),  # noqa: S608
        "facts": leads,
        "leads": ids(f"SELECT state FROM leads GROUP BY 1 ORDER BY count(*) DESC, 1 LIMIT {n}"),  # noqa: S608
        "judgments": [[st, None] for st in states] + [[None, k] for k in kinds],
        "judgment": ids(f"""
            SELECT judgment_ref FROM {ranked} GROUP BY 1 ORDER BY hash(judgment_ref)
            LIMIT {n}""")  # noqa: S608
        if states
        else [],
        "business": ids(f"""
            SELECT source_id || ':business:' || sos_id FROM businesses
            WHERE hash(sos_id) % 1009 = 7 ORDER BY hash(sos_id || source_id) LIMIT {n}"""),  # noqa: S608
        "category": [[c, st] for st in ("OH", None) for c in cats],
    }


def _filled(con: duckdb.DuckDBPyConnection, table: str) -> bool:
    has = con.execute("SELECT 1 FROM duckdb_tables() WHERE table_name = ?", [table]).fetchone()
    return bool(has and con.execute(f"SELECT 1 FROM {table} LIMIT 1").fetchone())  # noqa: S608


def ask(con: duckdb.DuckDBPyConnection, kind: str, q: Any) -> Any:
    from equity import collect, facts, opportunities, search

    if kind in ("name", "typo"):
        return [h.__dict__ for h in search.search(con, q, limit=10)]
    if kind == "address":
        return search.address_search(con, q[0], q[1])
    if kind == "show":
        e = search.show(con, q)
        return None if e is None else e.__dict__
    if kind == "parcel":
        return search.show_parcel(con, q)
    if kind == "facts":
        return facts.fact_sheet(con, q, as_of=AS_OF)
    if kind == "judgments":
        return search.judgments(con, q[0], kinds=[q[1]] if q[1] else None, grades="ABC",
                                as_of=AS_OF)  # fmt: skip
    if kind == "judgment":
        return collect.judgment_sheet(con, q, AS_OF)
    if kind == "business":
        return search.show_business(con, q)
    if kind == "category":
        return opportunities.category_rows(con, q[0], q[1], as_of=AS_OF)
    return facts.top_leads(con, q, 50)


def _try(con: duckdb.DuckDBPyConnection, kind: str, q: Any) -> str:
    """The answer's fingerprint, or "error: ..." when the database could not finish it."""
    try:
        return fingerprint(ask(con, kind, q))
    except (duckdb.OutOfMemoryException, duckdb.IOException) as e:
        return f"error: {type(e).__name__}"


def _plain(x: Any) -> Any:
    """x with sets sorted and every other value as text JSON can hold."""
    if isinstance(x, dict):
        return {str(k): _plain(v) for k, v in x.items()}
    if isinstance(x, (set, frozenset)):
        return sorted((_plain(v) for v in x), key=str)
    if isinstance(x, (list, tuple)):
        return [_plain(v) for v in x]
    return x if x is None or isinstance(x, (str, int, float, bool)) else str(x)


def fingerprint(answer: Any) -> str:
    return hashlib.sha256(json.dumps(_plain(answer), sort_keys=True).encode()).hexdigest()


def drop_file_cache() -> bool:
    """Drop the operating system's file cache; False where that is not allowed."""
    try:
        os.sync()
        DROP_CACHES.write_text("3")
    except OSError:
        return False
    return True


def _spread(times: list[float]) -> dict[str, float]:
    t = sorted(times)
    return {"median_s": round(t[len(t) // 2], 3), "max_s": round(t[-1], 3)}


def run(db: Path, queries: dict[str, list[Any]], kinds: tuple[str, ...] = KINDS,
        drop: Callable[[], bool] = drop_file_cache,
        log: Any = lambda _m: None, save: Any = lambda _o: None) -> dict[str, Any]:  # fmt: skip
    out: dict[str, Any] = {"queries": queries, "cold_cache": True, "kinds": {}, "answers": {}}
    for kind in (k for k in kinds if queries.get(k)):
        cold, warm, prints = [], [], []
        for q in queries[kind]:
            out["cold_cache"] &= drop()
            con = connect(db, read_only=True)
            try:
                t0 = time.perf_counter()
                first = _try(con, kind, q)
                t1 = time.perf_counter()
                second = _try(con, kind, q)
                warm.append(time.perf_counter() - t1)
                cold.append(t1 - t0)
            finally:
                con.close()
            prints.append(first if first == second else "unstable")
        out["kinds"][kind] = {"n": len(cold), "cold": _spread(cold), "warm": _spread(warm),
                              "each": [[round(c, 3), round(w, 3)]
                                       for c, w in zip(cold, warm, strict=True)]}  # fmt: skip
        out["answers"][kind] = prints
        save(out)  # a long run cut off keeps the kinds it finished
        k = out["kinds"][kind]
        log(f"{kind}: cold {k['cold']} warm {k['warm']}")
    return out


def differing(a: dict[str, Any], b: dict[str, Any]) -> list[tuple[str, Any]]:
    """The queries both runs asked whose answers differ, or were not the same twice in one."""
    out = []
    for kind in sorted(set(a["answers"]) & set(b["answers"])):
        for q, x, y in zip(a["queries"][kind], a["answers"][kind], b["answers"][kind],
                           strict=True):  # fmt: skip
            if x != y or x == "unstable" or x.startswith("error"):
                out.append((kind, q))
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="equity.search_timing")
    ap.add_argument("--db", type=Path, default=DEFAULT_DB)
    ap.add_argument("--n", type=int, default=8, help="queries of each kind")
    ap.add_argument("--kinds", nargs="*", default=list(KINDS), choices=KINDS)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--against", type=Path, help="an earlier output: ask its queries, compare")
    args = ap.parse_args(argv)
    before = json.loads(args.against.read_text()) if args.against else None
    if before is None:
        con = connect(args.db, read_only=True)
        queries = pick(con, args.n)
        con.close()
    else:
        queries = before["queries"]
    args.out.parent.mkdir(parents=True, exist_ok=True)
    got = run(args.db, queries, tuple(args.kinds), log=partial(print, flush=True),
              save=lambda o: args.out.write_text(json.dumps(o, indent=1, default=str)))  # fmt: skip
    if not got["cold_cache"]:
        print("the file cache could not be dropped: cold times are of a new connection only")
    if before is None:
        return 0
    diff = differing(before, got)
    for kind, q in diff:
        print(f"DIFFERS {kind}: {q}")
    print(f"{len(diff)} answers differ")
    return 1 if diff else 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
