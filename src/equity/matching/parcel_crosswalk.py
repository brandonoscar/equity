"""Parcel numbers that a debt list and an owner list print differently.

A debt that names its parcel (instrument_parcel) matches the owner of that parcel only when the
two parcel_uids are equal. Some lists print one county's numbers another way: Jefferson County
KY tax-sale bills carry 14 characters where the county roll carries 12 (two leading district
digits). Each rule in config/parcel_id_rules.yaml rewrites the parcel number of one county's
debt lists, step by step, so it can be joined to the roll. A rule is one entry in the file, and
taking the entry out takes the rule out.

The rewritten number is added beside the one the list printed (UNION), so a rule never hides a
match the printed number already makes. A rewritten number that two different printed numbers
of the rule's lists reach (see `printed_alike`: '1-23' and '12-3' both become '123') is dropped
in the matcher too, so neither debt lands on a parcel that may be the other one's.

Before a rule goes in, `check` must show:
  one-to-one  no two different printed numbers of the list become one roll number, and
  confirmed   the pairs it joins agree on the owner's name or address about as often as the
              pairs that join with no rule, and far more often than random pairs.

  python -m equity.matching.parcel_crosswalk rates --lake DIR --run KY
      every debt list's join rate by county, with an alarm where a list names parcels and
      (almost) none of them join (ALARM_RATE)
  python -m equity.matching.parcel_crosswalk check --lake DIR --source S --owners O \\
      --steps '[{"drop_left": 2}]'
      the one-to-one and confirmation counts for one candidate rule
  python -m equity.matching.parcel_crosswalk search --lake DIR --source S --owners O
      the plain rules (STEP_FAMILY) that join the most of the list's numbers, best first
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any

import duckdb
import yaml

RULES = Path(__file__).resolve().parents[3] / "config" / "parcel_id_rules.yaml"
# A list that names at least MIN_LOTS parcels of a county and joins fewer than ALARM_RATE of
# them to that county's roll is almost surely printing the numbers another way.
ALARM_RATE = 0.02
MIN_LOTS = 100
# A rule is confirmed when its joined pairs agree on name or address at least CONFIRM_SHARE as
# often as the pairs that join with no rule, and at least CONFIRM_OVER_RANDOM times as often as
# random pairs of the same lists.
CONFIRM_SHARE = 0.5
CONFIRM_OVER_RANDOM = 5.0
MIN_CONFIRM_PAIRS = 30

# The parties `check` compares with the parcel's owner. A recorder's documents name others
# (a mortgage's borrower, a deed's grantee): pass them with --roles.
DEBT_ROLES = ("debtor", "other", "owner")

Step = Mapping[str, Any]
STEP_KINDS = ("drop_left", "drop_right", "keep_alnum", "strip_zeros", "pad_left", "upper",
              "replace", "insert")  # fmt: skip


def _check_step(step: Step) -> None:
    if len(step) != 1 or next(iter(step)) not in STEP_KINDS:
        raise ValueError(f"a step is one of {STEP_KINDS}: {dict(step)}")
    kind, arg = next(iter(step.items()))
    if kind in ("drop_left", "drop_right", "pad_left") and not (isinstance(arg, int) and arg > 0):
        raise ValueError(f"{kind} takes a positive number: {arg!r}")
    if kind in ("keep_alnum", "strip_zeros", "upper") and arg is not True:
        raise ValueError(f"{kind} takes true: {arg!r}")
    if kind == "replace" and not (isinstance(arg, dict) and set(arg) == {"pattern", "with"}):
        raise ValueError(f"replace takes pattern and with: {arg!r}")
    if kind == "insert" and not (isinstance(arg, dict) and set(arg) == {"at", "text"}):
        raise ValueError(f"insert takes at and text: {arg!r}")


def rewrite(number: str, steps: Sequence[Step]) -> str:
    """The parcel number (the part after '<fips>-') after the steps, in Python."""
    for step in steps:
        _check_step(step)
        kind, arg = next(iter(step.items()))
        if kind == "drop_left":
            number = number[arg:]
        elif kind == "drop_right":
            number = number[:-arg] if arg < len(number) else ""
        elif kind == "keep_alnum":
            number = re.sub(r"[^0-9A-Za-z]", "", number)
        elif kind == "strip_zeros":
            number = number.lstrip("0")
        elif kind == "pad_left":
            number = number.rjust(arg, "0")
        elif kind == "upper":
            number = number.upper()
        elif kind == "replace":
            number = re.sub(arg["pattern"], arg["with"], number)
        elif kind == "insert":
            number = number[: arg["at"]] + arg["text"] + number[arg["at"] :]
    return number


def _lit(text: str) -> str:
    return "'" + text.replace("'", "''") + "'"


def _groups(number: str) -> list[str]:
    # Only ASCII letters and digits count: Python and DuckDB uppercase sharp s and dotless i
    # differently, so everything else is a separator before anything is uppercased.
    return [g.upper() for g in re.split(r"[^0-9A-Za-z]+", number) if g]


def printed_alike(a: str, b: str) -> bool:
    """Whether two printed numbers can be one parcel: the same letters and digits, and either
    one prints no separators or both put them in the same places ('25-0000-0077' and
    '2500000077' can; '1-23' and '12-3' are two parcels; '1--23' and '1-23' are one)."""
    ga, gb = _groups(a), _groups(b)
    if "".join(ga) != "".join(gb):
        return False
    return len(ga) == 1 or len(gb) == 1 or [len(g) for g in ga] == [len(g) for g in gb]


def _sql_alnum(col: str) -> str:
    return f"upper(regexp_replace({col}, '[^0-9A-Za-z]', '', 'g'))"


def _sql_layout(col: str) -> str:
    """The lengths of a printed number's groups ('1-23' -> '1,2'), NULL when it prints none."""
    groups = f"list_filter(string_split_regex({col}, '[^0-9A-Za-z]+'), lambda g: g <> '')"
    return (
        f"CASE WHEN len({groups}) > 1 THEN "
        f"array_to_string(list_transform({groups}, lambda g: length(g)::VARCHAR), ',') END"
    )


def _sql_ambiguous(key: str, alnum: str, layout: str) -> str:
    """Over rows grouped by key: true where two of them cannot be one printed number
    (printed_alike, in SQL: more than one alnum, or more than one non-NULL layout)."""
    w = f"OVER (PARTITION BY {key})"
    return (
        f"(min({alnum}) {w} <> max({alnum}) {w} "
        f"OR coalesce(min({layout}) {w} <> max({layout}) {w}, false))"
    )


def sql_rewrite(col: str, steps: Sequence[Step]) -> str:
    """The same steps as a DuckDB expression over col (the number without '<fips>-')."""
    expr = col
    for step in steps:
        _check_step(step)
        kind, arg = next(iter(step.items()))
        if kind == "drop_left":
            expr = f"substr({expr}, {int(arg) + 1})"
        elif kind == "drop_right":
            expr = f"left({expr}, greatest(length({expr}) - {int(arg)}, 0))"
        elif kind == "keep_alnum":
            expr = f"regexp_replace({expr}, '[^0-9A-Za-z]', '', 'g')"
        elif kind == "strip_zeros":
            expr = f"ltrim({expr}, '0')"
        elif kind == "pad_left":
            expr = f"lpad({expr}, greatest(length({expr}), {int(arg)})::INTEGER, '0')"
        elif kind == "upper":
            expr = f"upper({expr})"
        elif kind == "replace":
            pattern = arg["pattern"]
            with_ = re.sub(r"\\(\d)", r"\\\1", arg["with"])
            expr = f"regexp_replace({expr}, {_lit(pattern)}, {_lit(with_)}, 'g')"
        elif kind == "insert":
            at = int(arg["at"])
            expr = f"(left({expr}, {at}) || {_lit(arg['text'])} || substr({expr}, {at + 1}))"
    return expr


def load_rules(path: Path = RULES) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    rules = list((yaml.safe_load(path.read_text()) or {}).get("rules") or [])
    for rule in rules:
        fips, sources, steps = rule.get("county"), rule.get("sources"), rule.get("steps")
        if not (isinstance(fips, str) and re.fullmatch(r"\d{5}", fips)):
            raise ValueError(f"county is a 5-digit FIPS code: {rule}")
        if not (isinstance(sources, list) and sources and isinstance(steps, list) and steps):
            raise ValueError(f"a rule names its debt sources and its steps: {rule}")
        for step in steps:
            _check_step(step)
        if not isinstance(rule.get("index", False), bool):
            raise ValueError(f"index is true or false: {rule}")
    return rules


def d_lot_sql(rules: Iterable[Mapping[str, Any]] | None = None, *, roll: str = "o_parcel") -> str:
    """The matcher's d_lot view (resolve.connect): every parcel a debt names, today's number of a
    renumbered parcel, and each rule's rewritten number. d_lot_raw, d_inst, parcel_succ and the
    owners' roll (`roll`, with parcel_uid) must exist.

    A rewritten number is left out when the printed number is itself on the roll (the debt
    would land on two parcels), and when two printed numbers that printed_alike tells apart reach
    it under any of the county's rules (it may be either one's house)."""
    rules = load_rules() if rules is None else list(rules)
    parts = [
        "SELECT instrument_uid, parcel_uid FROM d_lot_raw",
        "SELECT l.instrument_uid, s.b FROM d_lot_raw l JOIN parcel_succ s ON s.a = l.parcel_uid",
    ]
    rows = []
    for rule in rules:
        fips = rule["county"]
        sources = ", ".join(_lit(s) for s in rule["sources"])
        number = f"substr(l.parcel_uid, {len(fips) + 2})"
        rows.append(
            f"SELECT l.instrument_uid, l.parcel_uid AS printed, {_lit(fips + '-')} || "  # noqa: S608
            f"{sql_rewrite(number, rule['steps'])} AS rw, {_sql_alnum(number)} AS a, "
            f"{_sql_layout(number)} AS g "
            f"FROM d_lot_raw l JOIN d_inst i ON i.instrument_uid = l.instrument_uid "
            f"WHERE starts_with(l.parcel_uid, {_lit(fips + '-')}) AND i.source_id IN ({sources})"
        )
    if rows:
        # One window over every rule's rows: rw carries the county, so two rules of one county
        # that reach one number see each other.
        parts.append(
            f"SELECT instrument_uid, rw FROM (SELECT instrument_uid, printed, rw, "  # noqa: S608
            f"{_sql_ambiguous('rw', 'a', 'g')} AS ambiguous FROM ({' UNION ALL '.join(rows)})) "
            f"WHERE NOT ambiguous "
            f"AND (rw = printed OR printed NOT IN (SELECT parcel_uid FROM {roll}))"
        )
    return "CREATE OR REPLACE TEMP VIEW d_lot AS " + " UNION ".join(parts)


INDEX_METHOD = "parcel_id_rule"  # ends instrument_parcels.method where a rule wrote the number


def apply_to_index(
    con: duckdb.DuckDBPyConnection, rules: Iterable[Mapping[str, Any]] | None = None
) -> int:
    """In the search index, put the roll's parcel number on the documents of each rule marked
    `index: true`, so a mortgage printed 05-040-061-000-0000 is found on parcel 05-040-061.
    Returns the rows changed; a second run changes none.

    The number is replaced, not added: a deed on two numbers would read as two parcels sold.
    It is left as printed when it is itself on the roll, when its rewrite is not, when two
    printed numbers that printed_alike tells apart reach that rewrite, and when the document
    already names that parcel. `method` says which rows a rule wrote, and those are not
    rewritten again; the lake is never touched. Indexing the source again brings the printed
    numbers back: do that after a rule is taken out, or when the roll renumbers its parcels."""
    rules = load_rules() if rules is None else list(rules)
    changed = 0
    for rule in rules:
        if not rule.get("index"):
            continue
        fips = rule["county"]
        sources = ", ".join(_lit(s) for s in rule["sources"])
        county = f"starts_with(parcel_uid, {_lit(fips + '-')})"
        number = f"substr(printed, {len(fips) + 2})"
        fresh = f"NOT ends_with(coalesce(method, ''), {_lit(INDEX_METHOD)})"
        con.execute(f"""
            CREATE OR REPLACE TEMP TABLE _renumber AS
            WITH lot AS (
                SELECT DISTINCT parcel_uid AS printed FROM instrument_parcels
                WHERE source_id IN ({sources}) AND {county} AND {fresh}
            ), rw AS (
                SELECT printed, {_lit(fips + "-")} || {sql_rewrite(number, rule["steps"])} AS rw,
                       {_sql_alnum(number)} AS a, {_sql_layout(number)} AS g
                FROM lot
                WHERE printed NOT IN (SELECT parcel_uid FROM parcels WHERE {county})
            )
            SELECT printed, rw FROM (
                SELECT printed, rw, {_sql_ambiguous("rw", "a", "g")} AS ambiguous FROM rw)
            WHERE NOT ambiguous AND rw <> printed
              AND rw IN (SELECT parcel_uid FROM parcels WHERE {county})""")  # noqa: S608 - repo config
        # one row per document and parcel, however many ways the document spells the number
        con.execute(f"""
            CREATE OR REPLACE TEMP TABLE _move AS
            SELECT x.source_id, x.instrument_uid, m.rw, min(m.printed) AS printed
            FROM instrument_parcels x JOIN _renumber m ON m.printed = x.parcel_uid
            WHERE x.source_id IN ({sources}) AND {fresh}
            GROUP BY ALL""")  # noqa: S608 - repo config
        row = con.execute(f"""
            UPDATE instrument_parcels AS x
            SET parcel_uid = m.rw, method = concat_ws(':', x.method, {_lit(INDEX_METHOD)})
            FROM _move m
            WHERE x.source_id = m.source_id AND x.instrument_uid = m.instrument_uid
              AND x.parcel_uid = m.printed
              AND NOT EXISTS (SELECT 1 FROM instrument_parcels y WHERE y.source_id = x.source_id
                              AND y.instrument_uid = x.instrument_uid
                              AND y.parcel_uid = m.rw)""").fetchone()  # noqa: S608 - repo config
        con.execute("DROP TABLE _renumber")
        con.execute("DROP TABLE _move")
        changed += int(row[0]) if row else 0
    return changed


# --- measuring on the lake --------------------------------------------------------------------


def _read(lake: Path, sources: Iterable[str], table: str) -> str | None:
    globs = [str(lake / s / table / "*.parquet") for s in sources
             if any((lake / s / table).glob("*.parquet"))]  # fmt: skip
    if not globs:
        return None
    files = ", ".join(_lit(g) for g in globs)
    return f"read_parquet([{files}], union_by_name=true)"


def join_rates(
    con: duckdb.DuckDBPyConnection,
    lake: Path,
    debt_sources: Iterable[str],
    owner_sources: Iterable[str],
    rules: Iterable[Mapping[str, Any]] = (),
) -> list[dict[str, Any]]:
    """Per debt list and county: distinct parcel numbers named, how many are on the county's
    roll as printed, and with the rules."""
    owners = _read(lake, owner_sources, "parcel")
    rows: list[dict[str, Any]] = []
    if owners is None:
        return rows
    con.execute(
        "CREATE OR REPLACE TEMP TABLE _roll AS "  # noqa: S608 - a lake path
        f"SELECT DISTINCT parcel_uid FROM {owners}"
    )
    rule_list = list(rules)
    for source in sorted(debt_sources):
        lots = _read(lake, [source], "instrument_parcel")
        if lots is None:
            continue
        mine = [r for r in rule_list if source in r["sources"]]
        rewritten = " ".join(
            f"WHEN starts_with(parcel_uid, {_lit(r['county'] + '-')}) THEN "
            f"{_lit(r['county'] + '-')} || {sql_rewrite('substr(parcel_uid, 7)', r['steps'])}"
            for r in mine
        )
        alt = f"CASE {rewritten} END" if mine else "NULL"
        for fips, named, joined, with_rules in con.execute(f"""
            SELECT split_part(l.parcel_uid, '-', 1), count(*),
                   count(*) FILTER (WHERE l.parcel_uid IN (SELECT parcel_uid FROM _roll)),
                   count(*) FILTER (WHERE l.parcel_uid IN (SELECT parcel_uid FROM _roll)
                                    OR l.alt IN (SELECT parcel_uid FROM _roll))
            FROM (SELECT DISTINCT parcel_uid, {alt} AS alt FROM {lots}) l
            GROUP BY 1 ORDER BY 1""").fetchall():  # noqa: S608 - lake paths and repo config
            rows.append(
                {
                    "source": source,
                    "county": fips,
                    "named": int(named),
                    "joined": int(joined),
                    "joined_with_rules": int(with_rules),
                }
            )
    return rows


def alarms(rows: Iterable[Mapping[str, Any]], roll_counties: set[str]) -> list[dict[str, Any]]:
    """Lists that name MIN_LOTS or more parcels of a county with a roll and join (almost) none."""
    return [dict(r) for r in rows
            if r["county"] in roll_counties and r["named"] >= MIN_LOTS
            and r["joined_with_rules"] < ALARM_RATE * r["named"]]  # fmt: skip


def check(
    con: duckdb.DuckDBPyConnection,
    lake: Path,
    source: str,
    owner_sources: Sequence[str],
    fips: str,
    steps: Sequence[Step],
    roles: Sequence[str] = DEBT_ROLES,
) -> dict[str, Any]:
    """Whether one rule is one-to-one and confirmed (see the module docstring)."""
    lots = _read(lake, [source], "instrument_parcel")
    owners = _read(lake, owner_sources, "parcel")
    if lots is None or owners is None:
        raise SystemExit("no instrument_parcel for the source, or no parcel for the owners")
    rw = sql_rewrite(f"substr(parcel_uid, {len(fips) + 2})", steps)
    con.execute(f"""CREATE OR REPLACE TEMP TABLE _roll AS
        SELECT DISTINCT parcel_uid, situs_address_id FROM {owners}
        WHERE starts_with(parcel_uid, {_lit(fips + "-")})""")  # noqa: S608 - lake paths, repo config
    con.execute(f"""CREATE OR REPLACE TEMP TABLE _lot AS
        SELECT DISTINCT instrument_uid, parcel_uid AS printed,
               {_lit(fips + "-")} || {rw} AS rewritten
        FROM {lots} WHERE starts_with(parcel_uid, {_lit(fips + "-")})""")  # noqa: S608 - lake paths, repo config
    printed = con.execute("SELECT count(DISTINCT printed) FROM _lot").fetchall()[0][0]
    as_printed = con.execute(
        "SELECT count(DISTINCT printed) FROM _lot WHERE printed IN (SELECT parcel_uid FROM _roll)"
    ).fetchall()[0][0]
    new = con.execute("""SELECT count(DISTINCT printed) FROM _lot
        WHERE printed NOT IN (SELECT parcel_uid FROM _roll)
          AND rewritten IN (SELECT parcel_uid FROM _roll)""").fetchall()[0][0]
    # One number printed two ways ('NNNNN-NNNN---NNN' and 'NNNNN-NNNNNNN') is not a collision;
    # two numbers that printed_alike tells apart ('1-23' and '12-3') on one roll number are.
    number = f"substr(printed, {len(fips) + 2})"
    many = con.execute(f"""SELECT count(DISTINCT rewritten) FROM (SELECT rewritten,
            {_sql_ambiguous("rewritten", _sql_alnum(number), _sql_layout(number))} AS ambiguous
        FROM _lot WHERE rewritten IN (SELECT parcel_uid FROM _roll)) WHERE ambiguous
        """).fetchall()[0][0]  # noqa: S608 - repo config
    # A printed number already on the roll whose rewrite is another roll number: one debt, two
    # parcels (the matcher leaves such a rewrite out, but the rule is not one-to-one).
    two_parcels = con.execute("""SELECT count(DISTINCT printed) FROM _lot
        WHERE printed IN (SELECT parcel_uid FROM _roll) AND rewritten <> printed
          AND rewritten IN (SELECT parcel_uid FROM _roll)""").fetchall()[0][0]
    out: dict[str, Any] = {
        "source": source,
        "county": fips,
        "steps": [dict(s) for s in steps],
        "printed_numbers": int(printed),
        "joined_as_printed": int(as_printed),
        "joined_by_rule": int(new),
        "roll_numbers_from_two_printed": int(many),
        "printed_on_two_roll_numbers": int(two_parcels),
        "one_to_one": many == 0 and two_parcels == 0,
    }
    out.update(_confirm(con, lake, source, owner_sources, roles))
    out["accepted"] = bool(out["one_to_one"] and out.get("confirmed"))
    return out


def _confirm(
    con: duckdb.DuckDBPyConnection,
    lake: Path,
    source: str,
    owner_sources: Sequence[str],
    roles: Sequence[str] = DEBT_ROLES,
) -> dict[str, Any]:
    """Share of joined pairs in which one of the document's parties (those in `roles`) shares a
    name with the parcel's owner, or a street address (house number and street, city and ZIP
    aside: lists fill those differently) with its situs: for pairs joined by the rule, pairs
    joined as printed (in this list, or in the county's other lists if none) and random pairs."""
    d_party = _read(lake, [source], "party")
    d_ip = _read(lake, [source], "instrument_party")
    d_addr = _read(lake, [source], "address")
    o_addr = _read(lake, owner_sources, "address")
    o_party = _read(lake, owner_sources, "party")
    o_snap = _read(lake, owner_sources, "owner_snapshot")
    if d_party is None or d_ip is None:
        return {"confirmed": False, "confirm_note": "the list stores no parties"}
    con.execute(f"""CREATE OR REPLACE TEMP TABLE _dk AS
        SELECT DISTINCT ip.instrument_uid,
               regexp_replace(upper(coalesce(p.raw_name, '')), '[^A-Z]', '', 'g') AS nk,
               {"nullif(split_part(a.norm_key, '|', 1), '')" if d_addr else "NULL"} AS ak
        FROM {d_ip} ip JOIN {d_party} p USING (party_id)
        {f"LEFT JOIN {d_addr} a USING (address_id)" if d_addr else ""}
        WHERE ip.role IN ({", ".join(_lit(r) for r in roles)})""")  # noqa: S608 - lake paths, repo config
    owner_names = ""
    if o_party and o_snap:
        owner_names = f"""UNION SELECT DISTINCT s.parcel_uid,
               regexp_replace(upper(coalesce(p.raw_name, '')), '[^A-Z]', '', 'g'), NULL
            FROM {o_snap} s JOIN {o_party} p USING (party_id)"""  # noqa: S608 - lake paths, repo config
    con.execute(f"""CREATE OR REPLACE TEMP TABLE _ok AS
        SELECT r.parcel_uid, NULL AS nk,
               {"nullif(split_part(a.norm_key, '|', 1), '')" if o_addr else "NULL"} AS ak
        FROM _roll r
        {f"LEFT JOIN {o_addr} a ON a.address_id = r.situs_address_id" if o_addr else ""}
        {owner_names}""")  # noqa: S608 - lake paths, repo config

    def agree(pairs: str) -> tuple[int, int]:
        res = con.execute(f"""WITH pairs AS ({pairs}),
            hit AS (SELECT DISTINCT pr.instrument_uid, pr.parcel_uid FROM pairs pr
                    JOIN _dk d ON d.instrument_uid = pr.instrument_uid
                    JOIN _ok o ON o.parcel_uid = pr.parcel_uid
                    WHERE (d.nk <> '' AND d.nk = o.nk) OR (d.ak IS NOT NULL AND d.ak = o.ak))
            SELECT (SELECT count(*) FROM pairs), (SELECT count(*) FROM hit)""")  # noqa: S608
        row = res.fetchall()[0]
        return int(row[0]), int(row[1])

    by_rule = agree("""SELECT DISTINCT instrument_uid, rewritten AS parcel_uid FROM _lot
        WHERE printed NOT IN (SELECT parcel_uid FROM _roll)
          AND rewritten IN (SELECT parcel_uid FROM _roll)""")
    printed = agree(
        "SELECT DISTINCT instrument_uid, printed AS parcel_uid FROM _lot "
        "WHERE printed IN (SELECT parcel_uid FROM _roll)"
    )
    rand = agree("""SELECT a.instrument_uid, b.parcel_uid FROM
        (SELECT instrument_uid, row_number() OVER (ORDER BY hash(instrument_uid)) AS n
         FROM (SELECT DISTINCT instrument_uid FROM _lot)) a
        JOIN (SELECT parcel_uid, row_number() OVER (ORDER BY hash(parcel_uid)) AS n
              FROM _roll) b USING (n)""")

    def share(pair: tuple[int, int]) -> float:
        return pair[1] / pair[0] if pair[0] else 0.0

    out: dict[str, Any] = {
        "pairs_by_rule": by_rule[0],
        "agree_by_rule": by_rule[1],
        "pairs_as_printed": printed[0],
        "agree_as_printed": printed[1],
        "pairs_random": rand[0],
        "agree_random": rand[1],
    }
    baseline = share(printed)
    confirmed = (
        by_rule[0] >= MIN_CONFIRM_PAIRS
        and share(by_rule) >= CONFIRM_SHARE * baseline
        and share(by_rule) >= CONFIRM_OVER_RANDOM * max(share(rand), 1 / max(rand[0], 1))
    )
    if not printed[0]:
        out["confirm_note"] = (
            "nothing joins as printed, so the rule's share is weighed against random pairs only"
        )
        confirmed = (
            by_rule[0] >= MIN_CONFIRM_PAIRS
            and share(by_rule) >= CONFIRM_OVER_RANDOM * max(share(rand), 1 / max(rand[0], 1))
            and share(by_rule) >= 0.05
        )
    out["confirmed"] = bool(confirmed)
    return out


# The plain rules `search` tries (each alone): numbers of one list printed with extra leading
# or trailing characters, separators, or without leading zeros.
STEP_FAMILY: list[list[dict[str, Any]]] = (
    [[{"drop_left": n}] for n in (1, 2, 3, 4)]
    + [[{"drop_right": n}] for n in (1, 2, 3, 4)]
    + [
        [{"keep_alnum": True}],
        [{"keep_alnum": True}, {"upper": True}],
        [{"strip_zeros": True}],
        [{"keep_alnum": True}, {"strip_zeros": True}],
    ]
    + [[{"pad_left": n}] for n in (8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18)]
)


def search(
    con: duckdb.DuckDBPyConnection, lake: Path, source: str, owner_sources: Sequence[str], fips: str
) -> list[dict[str, Any]]:
    lots = _read(lake, [source], "instrument_parcel")
    owners = _read(lake, owner_sources, "parcel")
    if lots is None or owners is None:
        return []
    con.execute(f"""CREATE OR REPLACE TEMP TABLE _roll_ids AS SELECT DISTINCT
        substr(parcel_uid, {len(fips) + 2}) AS n FROM {owners}
        WHERE starts_with(parcel_uid, {_lit(fips + "-")})""")  # noqa: S608 - lake paths, repo config
    con.execute(f"""CREATE OR REPLACE TEMP TABLE _lot_ids AS SELECT DISTINCT
        substr(parcel_uid, {len(fips) + 2}) AS n FROM {lots}
        WHERE starts_with(parcel_uid, {_lit(fips + "-")})""")  # noqa: S608 - lake paths, repo config
    found = []
    for steps in STEP_FAMILY:
        n = con.execute(
            "SELECT count(*) FROM _lot_ids "  # noqa: S608 - fixed steps
            "WHERE n NOT IN (SELECT n FROM _roll_ids) "
            f"AND {sql_rewrite('n', steps)} IN (SELECT n FROM _roll_ids)"
        ).fetchall()[0][0]
        if n:
            found.append({"steps": steps, "joined_by_rule": int(n)})
    return sorted(found, key=lambda f: -f["joined_by_rule"])


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m equity.matching.parcel_crosswalk",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("action", choices=["rates", "check", "search"])
    parser.add_argument("--lake", type=Path, required=True)
    parser.add_argument("--run", help="rates: the run whose debt and owner lists to measure")
    parser.add_argument("--source")
    parser.add_argument("--owners", nargs="*")
    parser.add_argument("--county", help="5-digit FIPS code")
    parser.add_argument("--steps", help="check: the rule's steps as JSON")
    parser.add_argument("--roles", nargs="*", default=list(DEBT_ROLES),
                        help="check: the document's parties to compare with the owner")  # fmt: skip
    args = parser.parse_args(argv)
    con = duckdb.connect()
    if args.action == "rates":
        from equity.matching.resolve import STATES, state_sources

        spec = STATES[args.run]
        owners = list(spec.get("owners") or [])
        debts = [s for s in state_sources(args.run) if s not in owners]
        rows = join_rates(con, args.lake, debts, owners, load_rules())
        roll = {
            r[0]
            for r in con.execute(
                "SELECT DISTINCT split_part(parcel_uid, '-', 1) FROM _roll"
            ).fetchall()
        }
        for r in rows:
            print(json.dumps(r))
        bad = alarms(rows, roll)
        for r in bad:
            print("ALARM", json.dumps(r))
        return 1 if bad else 0
    if not (args.source and args.owners and args.county):
        parser.error("check and search need --source, --owners and --county")
    if args.action == "search":
        for f in search(con, args.lake, args.source, args.owners, args.county):
            print(json.dumps(f))
        return 0
    print(
        json.dumps(
            check(
                con,
                args.lake,
                args.source,
                args.owners,
                args.county,
                json.loads(args.steps),
                args.roles,
            ),
            indent=1,
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
