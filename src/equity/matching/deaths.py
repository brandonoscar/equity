"""Deceased-debtor flag: "check probate before acting" on debtors whose name is on a death list.

Implements docs/death_flag_proposal.md as a warning only: a flag never removes a match,
changes an amount or links anyone. It feeds the action gate (equity.matching.gate:
deceased_flag), where any flag blocks acting until a person has checked; the proposal's two
owner choices (whether to show the flag, and whether to limit it to names of three or more
words or to deaths before the debtor's latest debt) are filters on the columns written here,
not on what is computed.

Death lists (death_record, schema V0022) carry a name, a date and a county, never an address
or a birth date, so a flag is a name match only:

  same_name   a person debtor's name has the same words as a death record's name, in any
              order, punctuation dropped (equity.suppression.name_keys, full key: a middle
              initial on one side only is not the same name). Alternate names on the record
              count too. Companies are never flagged.

A run is death-checked only where its debtors' county is covered by a death list
(COVERAGE): today Cook County, Illinois (four Medical Examiner lists). Elsewhere no flags are
written and the gate reports death_not_checked.

    uv run python -m equity.matching.deaths --state IL-COOK

Output death_flags.parquet in the run's derived folder (git-ignored: it names people):
  debtor_party_id, debtor_name, name_words, case_number, record_kind, death_date, listed_on,
  source_id, latest_debt_on, debt_after_death
and counts in summary.json under "death_flags" (no names).
"""

from __future__ import annotations

import argparse
import json
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import duckdb

from equity.suppression import name_keys

# Runs whose debtors a death list covers -> the death-record sources that cover them.
COVERAGE: dict[str, tuple[str, ...]] = {
    "IL-COOK": ("il.cook.me_unclaimed_persons", "il.cook.me_indigent_cremations",
                "il.cook.me_burials", "il.cook.me_heights_crematory"),
}  # fmt: skip
TABLE = "death_flags"
COLUMNS = (
    "debtor_party_id VARCHAR, debtor_name VARCHAR, name_words INTEGER, case_number VARCHAR, "
    "record_kind VARCHAR, death_date DATE, listed_on DATE, source_id VARCHAR, "
    "latest_debt_on DATE, debt_after_death BOOLEAN"
)


def flags(
    debtors: list[tuple[str, str, Any]],
    deaths: Sequence[Mapping[str, Any]],
) -> list[tuple[Any, ...]]:
    """debtors: (party_id, name, latest_debt_on); deaths: death_record rows with source_id.
    One row per (debtor, death record) whose full name keys meet."""
    by_key: dict[str, list[Mapping[str, Any]]] = {}
    for d in deaths:
        names = [d.get("raw_name"), d.get("name_norm"), *(d.get("alternate_names") or [])]
        keys = {max(name_keys(n), key=len) for n in names if name_keys(n)}
        for k in keys:
            by_key.setdefault(k, []).append(d)
    out = []
    for party, name, latest in sorted(debtors, key=lambda r: (r[0], r[1] or "")):
        mine = name_keys(name)
        if not mine:
            continue
        full = max(mine, key=len)
        seen: set[str] = set()
        for d in by_key.get(full, []):
            if d["case_number"] in seen:
                continue
            seen.add(d["case_number"])
            died = d.get("death_date")
            after = latest > died if died and latest else None
            out.append((party, name, len(full.split()), d["case_number"], d["record_kind"],
                        died, d.get("listed_on"), d["source_id"], latest, after))  # fmt: skip
    return out


def build(state: str, derived_root: Path | None = None, lake: Path | None = None
          ) -> dict[str, Any] | None:  # fmt: skip
    """Write the run's death flags; None (nothing written) when no death list covers it."""
    from equity.matching.gate import DEBT_SQL, _debt_part
    from equity.matching.resolve import DERIVED, LAKE, STATES, _glob, _view

    run = state.upper()
    if run not in COVERAGE:
        return None
    lake = lake or LAKE
    derived = (derived_root or DERIVED) / run.lower()
    spec = STATES[run]
    sources = sorted({*spec["debtors"], *(spec.get("courts") or [])})
    con = duckdb.connect()
    _view(con, "d_party", lake, sources, "party")
    parts = [p for p in (_debt_part(lake, sources, "instrument", "instrument_uid", "recorded_on"),
                         _debt_part(lake, sources, "judgment", "judgment_uid", "entered_on"))
             if p]  # fmt: skip
    if parts:
        con.execute(DEBT_SQL.format(parts=" UNION ALL ".join(parts)).replace("g_debt", "d_debt"))
    else:
        con.execute("CREATE TEMP TABLE d_debt (uid VARCHAR, debt_date DATE)")
    m = (derived / "matches.parquet").as_posix()
    s = (derived / "debtor_summary.parquet").as_posix()
    debtors = con.execute(f"""
        SELECT s.debtor_party_id, any_value(s.debtor_name), max(d.debt_date)
        FROM read_parquet('{s}') s
        JOIN d_party p ON p.party_id = s.debtor_party_id
        LEFT JOIN read_parquet('{m}') mm ON mm.debtor_party_id = s.debtor_party_id
        LEFT JOIN d_debt d ON d.uid = mm.instrument_uid
        WHERE coalesce(p.party_kind, 'person') <> 'org'
        GROUP BY 1
    """).fetchall()  # noqa: S608 - derived paths only
    files = _glob(lake, list(COVERAGE[run]), "death_record")
    deaths: list[dict[str, Any]] = []
    if files:
        cur = con.execute(
            "SELECT case_number, record_kind, raw_name, name_norm, alternate_names, "  # noqa: S608
            "death_date, listed_on, source_id FROM read_parquet("
            f"{files}, union_by_name=true) WHERE superseded_at IS NULL"
        )
        cols = [c[0] for c in cur.description]
        deaths = [dict(zip(cols, r, strict=True)) for r in cur.fetchall()]
    rows = flags([(str(p), str(n or ""), d) for p, n, d in debtors], deaths)
    con.execute(f"CREATE TEMP TABLE {TABLE} ({COLUMNS})")
    if rows:
        con.executemany(f"INSERT INTO {TABLE} VALUES ({', '.join('?' * 10)})", rows)  # noqa: S608
    derived.mkdir(parents=True, exist_ok=True)
    con.execute(f"COPY {TABLE} TO '{(derived / (TABLE + '.parquet')).as_posix()}' "
                "(FORMAT PARQUET, COMPRESSION ZSTD)")  # fmt: skip
    result = {
        "death_records": len(deaths),
        "debtors_checked": len(debtors),
        "debtors_flagged": len({r[0] for r in rows}),
        "flagged_three_or_more_words": len({r[0] for r in rows if r[2] >= 3}),
        "flagged_debt_after_death": len({r[0] for r in rows if r[9]}),
    }
    spath = derived / "summary.json"
    data = json.loads(spath.read_text()) if spath.exists() else {}
    data[TABLE] = result
    spath.write_text(json.dumps(data, indent=2, default=str))
    return result


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="equity.matching.deaths")
    ap.add_argument("--state", required=True, help="a run name, e.g. IL-COOK")
    args = ap.parse_args(argv)
    print(json.dumps(build(args.state), indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
