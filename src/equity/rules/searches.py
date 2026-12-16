"""Saved searches over a match run's derived facts, lien status and match outputs.

    uv run python -m equity.rules.searches --run NY                  # every config/searches/*.yaml
    uv run python -m equity.rules.searches --run NY --search more_than_one_home

A search is where opinion lives (docs/definitions.md "Searches"): its thresholds, screens and
order. Each is one file, config/searches/<name>.yaml:

  name: more_than_one_home          # letters, digits, - and _ (the output file's name)
  description: ...
  requires: [derived_fact, people]  # run tables it reads; a run without one skips it
  params: {min_residential_parcels: 2}
  sql: |
    SELECT ... FROM derived_fact ... WHERE value_num >= $min_residential_parcels

The SQL is one SELECT (or WITH ... SELECT) over the run's tables, each a view of
<derived>/<run>/<table>.parquet (derived_fact, lien_status, matches, people, person_of,
debtor_summary, transfer_flags, ...). Parameters are bound by name ($name), never pasted
into the SQL text; every parameter must be used and every $name given. A parameter set to
null makes the tests that use it false: an unset threshold selects nothing through it, and
code never substitutes a value.

Two views come from outside the run folder (a search lists them in requires like a table):
  run_info   one row: the run's name and, for a two-letter run, its state (upper case)
  sol_rule   the state judgment clocks of config/sol.yaml that count (a statute and a
             confirmer, as equity.collect.clock reads them): years to enforce, lien years,
             renewal fields, the statute and confirmed_by as written, and verification:
             'unverified' when confirmed_by says the values are unverified research (every
             entry promoted from config/sol_proposed.yaml says so), else 'confirmed'.
             Read when the search runs, never stored: a deadline is a search's arithmetic.

Results: <derived>/<run>/searches/<name>.parquet (git-ignored with the rest of the run).
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

import duckdb
import yaml

from equity.config import CONFIG_DIR, _load
from equity.matching.resolve import DERIVED

SEARCH_DIR = CONFIG_DIR / "searches"
_NAME = re.compile(r"[A-Za-z0-9_-]+")
_TABLE = re.compile(r"[a-z][a-z0-9_]*")
_PARAM = re.compile(r"\$([A-Za-z_][A-Za-z0-9_]*)")
KEYS = {"name", "description", "requires", "params", "sql"}
BUILTIN = ("run_info", "sol_rule")
SOL_COLUMNS = (
    "state VARCHAR, judgment_enforceable_years DOUBLE, lien_years DOUBLE, renewable BOOLEAN, "
    "renewal_years DOUBLE, renewal_keeps_priority BOOLEAN, statute VARCHAR, "
    "confirmed_by VARCHAR, verification VARCHAR"
)


def sol_rules(config_dir: Path | None = None) -> list[tuple[Any, ...]]:
    """The config/sol.yaml entries that count (a statute and a confirmer), one per state."""
    out = []
    for st, e in sorted((_load("sol.yaml", config_dir).get("states") or {}).items()):
        e = e or {}
        if not (e.get("statute") and e.get("confirmed_by")):
            continue
        by = str(e["confirmed_by"])
        out.append((
            str(st).upper(), e.get("judgment_enforceable_years"), e.get("lien_years"),
            e.get("renewable"), e.get("renewal_years"), e.get("renewal_keeps_priority"),
            str(e["statute"]), by, "unverified" if "unverified" in by.lower() else "confirmed",
        ))  # fmt: skip
    return out


def _builtin_views(con: duckdb.DuckDBPyConnection, run: str, skip: set[str]) -> None:
    """run_info and sol_rule (module docstring), unless the run folder has a table so named."""
    if "run_info" not in skip:
        state = run.upper() if re.fullmatch(r"[A-Za-z]{2}", run) else None
        con.execute("CREATE TABLE run_info AS SELECT ? AS run, ? AS state", [run.upper(), state])
    if "sol_rule" not in skip:
        con.execute(f"CREATE TABLE sol_rule ({SOL_COLUMNS})")
        rows = sol_rules()
        if rows:
            con.executemany("INSERT INTO sol_rule VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", rows)


def load(path: Path) -> dict[str, Any]:
    spec = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(spec, dict):
        raise ValueError(f"{path}: expected a mapping")
    return spec


def validate(spec: dict[str, Any]) -> tuple[str, str, dict[str, Any], list[str]]:
    """(name, sql, params used by the SQL, required tables), or ValueError."""
    unknown = set(spec) - KEYS
    if unknown:
        raise ValueError(f"unknown keys {sorted(unknown)}")
    name = str(spec.get("name") or "")
    if not _NAME.fullmatch(name):
        raise ValueError(f"search name {name!r}: letters, digits, - and _ only")
    sql = str(spec.get("sql") or "").strip().rstrip(";").strip()
    if not re.match(r"(?is)^(select|with)\b", sql) or ";" in sql:
        raise ValueError(f"{name}: sql must be one SELECT statement")
    params = dict(spec.get("params") or {})
    for k, v in params.items():
        ok = (
            v is None
            or isinstance(v, bool | int | float | str)
            or (isinstance(v, list) and all(isinstance(x, bool | int | float | str) for x in v))
        )
        if not ok:
            raise ValueError(f"{name}: parameter {k} must be a number, text, yes/no or a list")
    used = set(_PARAM.findall(sql))
    if used - set(params):
        raise ValueError(f"{name}: parameters not given: {sorted(used - set(params))}")
    if set(params) - used:
        raise ValueError(f"{name}: parameters not used: {sorted(set(params) - used)}")
    requires = [str(t) for t in spec.get("requires") or []]
    if not all(_TABLE.fullmatch(t) for t in requires):
        raise ValueError(f"{name}: requires must name run tables")
    return name, sql, params, requires


def run_search(spec: dict[str, Any], run: str, derived: Path = DERIVED) -> dict[str, Any]:
    """Run one search on one run; write its rows and return counts."""
    name, sql, params, requires = validate(spec)
    folder = derived / run.lower()
    tables = {p.stem: p for p in sorted(folder.glob("*.parquet")) if _TABLE.fullmatch(p.stem)}
    missing = sorted(set(requires) - set(tables) - set(BUILTIN))
    if missing:
        return {"search": name, "run": run.upper(), "skipped": f"missing {', '.join(missing)}"}
    con = duckdb.connect()
    for table, path in tables.items():
        src = path.as_posix().replace("'", "''")
        con.execute(f"CREATE VIEW {table} AS SELECT * FROM read_parquet('{src}')")  # noqa: S608
    _builtin_views(con, run, set(tables))
    # Null parameters are typed by their use; DuckDB binds an untyped NULL fine.
    con.execute(f"CREATE TEMP TABLE result AS {sql}", params)
    out = folder / "searches"
    out.mkdir(parents=True, exist_ok=True)
    con.execute(f"COPY result TO '{(out / name).as_posix()}.parquet' (FORMAT PARQUET)")
    row = con.execute("SELECT count(*) FROM result").fetchone()
    return {"search": name, "run": run.upper(), "rows": row[0] if row else 0}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="equity.rules.searches")
    ap.add_argument("--run", action="append", required=True, help="a match run, e.g. NY")
    ap.add_argument("--search", action="append", help="search names (default: every one)")
    ap.add_argument("--dir", type=Path, default=SEARCH_DIR, help="folder of search files")
    ap.add_argument("--derived", type=Path, default=DERIVED)
    args = ap.parse_args(argv)
    files = sorted(args.dir.glob("*.yaml"))
    if args.search:
        files = [f for f in files if f.stem in set(args.search)]
        unknown = sorted(set(args.search) - {f.stem for f in files})
        if unknown:
            ap.error(f"no such searches in {args.dir}: {', '.join(unknown)}")
    if not files:
        print(f"no searches in {args.dir}", file=sys.stderr)
        return 0
    for run in args.run:
        for f in files:
            print(json.dumps(run_search(load(f), run, args.derived)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
