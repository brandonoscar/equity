"""Match review: a person's decision on a debtor-owner pair, and the pair side by side.
Exact rules, no AI, no score.

    uv run python -m equity.match_review show --run OH --debtor <debtor_ref> --owner <owner_ref>
    uv run python -m equity.match_review decide --run OH --debtor <ref> --owner <ref> \\
        --level rejected --by <reviewer> --reason "the deed gives another middle name"
    uv run python -m equity.match_review undo --run OH --decision <decision_id> \\
        --by <reviewer> --reason "recorded on the wrong pair"
    uv run python -m equity.match_review history --run OH [--debtor <ref>] [--by <reviewer>]

Refs are the search index's source_id:party_id. `--owner` may be left out for a lot no source
names an owner for: give `--parcel` instead (the log's right side is then the parcel).

`decide` appends one row per pair to the run's match_decision_log.parquet
(data/derived/<run>/, git-ignored: it names people and reviewers), the same append-only log
the rules write (equity.matching.decisions), at a level from the match_decision vocabulary:

  confirmed  the person decided the two records are the same party
  likely     the person found the pair likely but not established
  possible   name only (the C grade): kept for review, never counted
  rejected   the person decided the records are different parties

A pair is a debtor party, its instrument, the owner side and a parcel, as on a rule's row.
Without --instrument and --parcel the decision covers every pair the run's rules hold for the
debtor and owner now; with both, that one pair (a pair no rule made, such as a C name-only
lead, is checked against the search index first: the instrument must name the debtor and the
owner must own the parcel). `--by` (who decided) and `--reason` (why) are required, and the
time is the clock's, in UTC. decided_by is never read from git or the environment.

`undo` withdraws the decision in force on its pair by appending a row that names it
(evidence 'undoes'); the decision before it on that pair, if any, is in force again. Nothing is
deleted or changed: every row stays in the log as written (`history` lists them).

`show` prints the debtor side and the owner side (name, name_key, address, ZIP, county), each
pair's instrument and parcel, the rule that matched and its evidence, the grade from the code
(equity.search.grade_pair) and the level that grade has by definition (A confirmed, B likely,
C possible: docs/definitions.md), the review queue's label, the person's decision in force and
the decision history. Beside each it shows how many party records in the index share the
name_key in the run's state, and in the parcel's county. Those counts are shown for review
only: they never lift or lower a grade or a level.

Recorded decisions are not applied to leads, totals or any other output: whether those honour
a person's 'rejected' or 'confirmed' is the project owner's decision.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any

import duckdb

from equity import search
from equity.matching import decisions
from equity.matching.resolve import DERIVED, IDB_COURTS
from equity.schema.enums import VOCABULARIES
from equity.search_index import DEFAULT_DB, connect, not_restricted, restricted_ref

LEVELS = VOCABULARIES[("match_decision", "level")]
# The level each identity grade has by the definitions in docs/definitions.md (Match level):
# shown beside the grade, never written by a rule.
LEVEL_OF_GRADE = {"A": "confirmed", "B": "likely", "C": "possible"}
FIPS = re.compile(r"^[0-9]{5}")
NOTE = ("Name counts are shown for review only: they never lift or lower a grade or a level. "
        "Recorded decisions are not applied to leads or totals (an owner decision).")  # fmt: skip

LOG_ROWS = """
SELECT decision_id, left_id, right_kind, right_id, level, evidence, decided_by, decided_at,
       reason, superseded_at, evidence->>'instrument_uid' AS instrument_uid,
       evidence->>'parcel_uid' AS parcel_uid, decided_by LIKE 'rule:%' AS by_rule,
       coalesce(evidence->>'action', 'decide') AS action, evidence->>'undoes' AS undoes,
       evidence->>'rule_id' AS rule_id,
       decision_id IN (SELECT decision_id FROM md_person_in_force) AS in_force
FROM md_log
WHERE left_kind = 'party' AND {where}
ORDER BY decided_at, decision_id
"""


def run_folder(run: str, derived: Path = DERIVED) -> Path:
    folder = derived / run.lower()
    if not folder.is_dir():
        raise FileNotFoundError(f"no run folder {folder} (run the match first)")
    return folder


def _party(ref: str) -> tuple[str, str]:
    src, sep, pid = ref.partition(":")
    if not sep or not src or not pid:
        raise ValueError(f"{ref!r} is not a source_id:party_id ref")
    if restricted_ref(ref):
        raise ValueError(f"{ref} is a restricted record: it is not reviewed here")
    return src, pid


def _right(owner_ref: str | None, parcel: str | None) -> tuple[str, str]:
    """The log's right side: the owner party, or the parcel when no owner is named."""
    if owner_ref:
        return "party", _party(owner_ref)[1]
    if parcel:
        return "parcel", parcel
    raise ValueError("name the owner (--owner) or, for a lot with no named owner, --parcel")


def _check_by(by: str) -> str:
    by = " ".join((by or "").split())
    if not by or by.lower().startswith("rule:") or len(by) > 80:
        raise ValueError("--by names the person deciding (not 'rule:...', at most 80 characters)")
    return by


def _open_log(folder: Path) -> duckdb.DuckDBPyConnection:
    con = duckdb.connect()
    con.execute("SET TimeZone = 'UTC'")
    decisions.read_log(con, folder)
    decisions.person_in_force(con, "md_log")
    return con


def _rows(con: duckdb.DuckDBPyConnection, where: str, params: dict[str, Any]
          ) -> list[dict[str, Any]]:  # fmt: skip
    cur = con.execute(LOG_ROWS.format(where=where), params)
    cols = [d[0] for d in cur.description]
    out = [dict(zip(cols, r, strict=True)) for r in cur.fetchall()]
    for r in out:
        r["evidence"] = json.loads(r["evidence"]) if r["evidence"] else {}
    return out


def _pair_rows(con: duckdb.DuckDBPyConnection, left: str, right: tuple[str, str],
               instrument: str | None = None, parcel: str | None = None
               ) -> list[dict[str, Any]]:  # fmt: skip
    """Every log row (rule and person) on this debtor and owner side, oldest first."""
    where = ("left_id = $left AND right_kind = $rk AND right_id = $rid "
             "AND ($inst IS NULL OR evidence->>'instrument_uid' = $inst) "
             "AND ($parcel IS NULL OR evidence->>'parcel_uid' = $parcel)")  # fmt: skip
    return _rows(con, where, {"left": left, "rk": right[0], "rid": right[1],
                              "inst": instrument, "parcel": parcel})  # fmt: skip


def _pair_key(left: str, right: tuple[str, str], instrument: str | None, parcel: str | None
              ) -> str:  # fmt: skip
    """decisions.PAIR_MACRO's md_pair, in Python."""
    return "|".join([left, right[0], right[1], instrument or "", parcel or ""])


def _when(con: duckdb.DuckDBPyConnection, pair: str, now: dt.datetime | None) -> dt.datetime:
    """The clock's time (UTC), moved a microsecond past the pair's latest person row when the
    clock is not later, so a pair's person rows are strictly ordered by decided_at."""
    at = (now or dt.datetime.now(dt.UTC)).astimezone(dt.UTC)
    row = con.execute("SELECT max(decided_at) FROM md_log WHERE decided_by NOT LIKE 'rule:%' "
                      "AND md_pair(left_id, right_kind, right_id, evidence) = ?",
                      [pair]).fetchone()  # fmt: skip
    last = row[0] if row else None
    if last is not None and at <= last:
        at = last.astimezone(dt.UTC) + dt.timedelta(microseconds=1)
    return at


def decision_id(left: str, right: tuple[str, str], level: str, by: str,
                instrument: str | None, parcel: str | None, at: dt.datetime, action: str,
                undoes: str | None = None) -> str:  # fmt: skip
    """The rule rows' digest (decisions.SQL: party, left, right, level, decided_by, instrument,
    parcel) with the time, the action and the withdrawn id after it, so a person deciding the
    same pair again (after an undo) gets a new id."""
    parts = ["party", left, right[0], right[1], level, by, instrument or "", parcel or "",
             at.isoformat(), action, undoes or ""]  # fmt: skip
    return hashlib.sha256("|".join(parts).encode()).hexdigest()[:32]


def _check_pair(idx: duckdb.DuckDBPyConnection, debtor_ref: str, owner_ref: str | None,
                instrument: str, parcel: str) -> None:  # fmt: skip
    """A pair no rule made is recorded only when the index shows the instrument names the
    debtor and the owner record owns the parcel (or, with no owner, the parcel exists)."""
    d_src, d_pid = _party(debtor_ref)
    named = idx.execute("SELECT count(*) FROM instrument_parties WHERE source_id = ? "
                        "AND party_id = ? AND instrument_uid = ?",
                        [d_src, d_pid, instrument]).fetchone()  # fmt: skip
    if not named or not named[0]:
        raise ValueError(f"instrument {instrument} does not name {debtor_ref} in the index")
    if owner_ref:
        o_src, o_pid = _party(owner_ref)
        sql, params = ("SELECT count(*) FROM owners WHERE source_id = ? AND party_id = ? "
                       "AND parcel_uid = ?", [o_src, o_pid, parcel])  # fmt: skip
    else:
        sql, params = "SELECT count(*) FROM parcels WHERE parcel_uid = ?", [parcel]
    found = idx.execute(sql, params).fetchone()
    if not found or not found[0]:
        whose = f"owned by {owner_ref}" if owner_ref else "in the index"
        raise ValueError(f"parcel {parcel} is not {whose}")


def _grade(idx: duckdb.DuckDBPyConnection | None, debtor_ref: str, owner_ref: str | None
           ) -> dict[str, Any] | None:  # fmt: skip
    if idx is None or not owner_ref:
        return None
    g = search.grade_pair(idx, debtor_ref, owner_ref)
    return {**g, "level_from_grade": LEVEL_OF_GRADE.get(str(g["grade"]))}


def decide(folder: Path, debtor_ref: str, owner_ref: str | None, level: str, by: str,
           reason: str, *, instrument: str | None = None, parcel: str | None = None,
           idx: duckdb.DuckDBPyConnection | None = None,
           now: dt.datetime | None = None) -> list[dict[str, Any]]:  # fmt: skip
    """Append a person's decision on each pair (see the module doc). Returns the rows."""
    if level not in LEVELS:
        raise ValueError(f"level must be one of {', '.join(LEVELS)}")
    by, reason = _check_by(by), " ".join((reason or "").split())
    if not reason:
        raise ValueError("--reason says why (free text)")
    left, right = _party(debtor_ref)[1], _right(owner_ref, parcel)
    con = _open_log(folder)
    rows = _pair_rows(con, left, right, instrument, parcel)
    rules_now = [r for r in rows if r["by_rule"] and r["superseded_at"] is None]
    if instrument and parcel:
        pairs = [(instrument, parcel)]
        if not any((r["instrument_uid"], r["parcel_uid"]) == (instrument, parcel)
                   for r in rules_now):  # fmt: skip
            if idx is None:
                raise ValueError("no rule decision on this pair: the search index is needed "
                                 "to check the instrument and parcel (--index)")  # fmt: skip
            _check_pair(idx, debtor_ref, owner_ref, instrument, parcel)
    else:
        pairs = sorted({(r["instrument_uid"], r["parcel_uid"]) for r in rules_now},
                       key=lambda p: (p[0] or "", p[1] or ""))  # fmt: skip
        if not pairs:
            raise ValueError("no rule decision in this run for that debtor and owner: name "
                             "the pair with --instrument and --parcel")  # fmt: skip
    grade = _grade(idx, debtor_ref, owner_ref)
    out = []
    for inst, lot in pairs:
        at = _when(con, _pair_key(left, right, inst, lot), now)
        seen = sorted(r["decision_id"] for r in rules_now
                      if (r["instrument_uid"], r["parcel_uid"]) == (inst, lot))  # fmt: skip
        evidence = {"action": "decide", "instrument_uid": inst, "parcel_uid": lot,
                    "debtor_ref": debtor_ref, "owner_ref": owner_ref,
                    "rule_decisions_seen": seen,
                    "grade": grade["grade"] if grade else None,
                    "grade_rule": grade["rule"] if grade else None}  # fmt: skip
        out.append({"decision_id": decision_id(left, right, level, by, inst, lot, at, "decide"),
                    "left_kind": "party", "left_id": left, "right_kind": right[0],
                    "right_id": right[1], "level": level,
                    "evidence": json.dumps(evidence, sort_keys=True), "decided_by": by,
                    "decided_at": at, "reason": reason, "superseded_at": None})  # fmt: skip
    con.close()
    decisions.append_rows(folder, out)
    return out


def undo(folder: Path, decision: str, by: str, reason: str,
         now: dt.datetime | None = None) -> dict[str, Any]:  # fmt: skip
    """Withdraw the person's decision in force `decision` by appending an undo row."""
    by, reason = _check_by(by), " ".join((reason or "").split())
    if not reason:
        raise ValueError("--reason says why (free text)")
    con = _open_log(folder)
    found = _rows(con, "decision_id = $id", {"id": decision})
    if not found:
        raise ValueError(f"no decision {decision} in the log")
    r = found[0]
    if r["by_rule"]:
        raise ValueError("a rule's decision is not undone: record a person's decision instead")
    if r["action"] == "undo":
        raise ValueError("an undo is not undone: record a new decision on the pair instead")
    if not r["in_force"]:
        raise ValueError(f"{decision} is not the decision in force on its pair (history lists "
                         "the pair's rows)")  # fmt: skip
    right = (str(r["right_kind"]), str(r["right_id"]))
    inst, lot = r["instrument_uid"], r["parcel_uid"]
    at = _when(con, _pair_key(r["left_id"], right, inst, lot), now)
    con.close()
    ev = r["evidence"]
    evidence = {"action": "undo", "undoes": decision, "instrument_uid": inst, "parcel_uid": lot,
                "debtor_ref": ev.get("debtor_ref"), "owner_ref": ev.get("owner_ref")}  # fmt: skip
    row = {"decision_id": decision_id(r["left_id"], right, r["level"], by, inst, lot, at, "undo",
                                      decision),
           "left_kind": "party", "left_id": r["left_id"], "right_kind": right[0],
           "right_id": right[1], "level": r["level"],
           "evidence": json.dumps(evidence, sort_keys=True), "decided_by": by,
           "decided_at": at, "reason": reason, "superseded_at": at}  # fmt: skip
    decisions.append_rows(folder, [row])
    return row


def history(folder: Path, debtor_ref: str | None = None, by: str | None = None
            ) -> list[dict[str, Any]]:  # fmt: skip
    """Every person row in the log (decisions and undos), oldest first, each with whether it
    is the decision in force on its pair."""
    con = _open_log(folder)
    where = ("decided_by NOT LIKE 'rule:%' AND ($left IS NULL OR left_id = $left) "
             "AND ($by IS NULL OR decided_by = $by)")  # fmt: skip
    left = _party(debtor_ref)[1] if debtor_ref else None
    rows = _rows(con, where, {"left": left, "by": by})
    con.close()
    return [_public(r) for r in rows]


def _public(r: dict[str, Any]) -> dict[str, Any]:
    keep = ("decision_id", "action", "level", "decided_by", "decided_at", "reason",
            "instrument_uid", "parcel_uid", "undoes", "in_force", "left_id", "right_kind",
            "right_id")  # fmt: skip
    return {k: r.get(k) for k in keep}


# ---- the side-by-side view ------------------------------------------------------------------


def name_counts(idx: duckdb.DuckDBPyConnection, name_key: str | None, state: str,
                counties: set[str]) -> dict[str, Any]:  # fmt: skip
    """How many party records in the index have this name_key in the state's sources, and
    per county FIPS: those whose record is from that county (its jurisdiction) or that own a
    parcel there. Restricted sources are not counted. A displayed count only."""
    if not name_key:
        return {"name_key": None, "state": state, "in_state": None, "in_county": {}}
    sql = ("SELECT DISTINCT n.source_id, n.party_id, n.jurisdiction FROM names n "  # noqa: S608
           "JOIN sources s USING (source_id) WHERE n.name_key = ? AND s.state = ?"
           + not_restricted("n.source_id"))  # fmt: skip
    recs = idx.execute(sql, [name_key, state]).fetchall()
    parties = {(str(s), str(p)) for s, p, _j in recs}
    where: dict[tuple[str, str], set[str]] = {(str(s), str(p)): set() for s, p, _j in recs}
    for s, p, j in recs:
        if j:
            where[(str(s), str(p))].add(str(j))
    if parties and counties:
        owned = idx.execute(
            "SELECT source_id, party_id, left(parcel_uid, 5) FROM owners "  # noqa: S608
            f"WHERE party_id IN {search._in(p for _s, p in parties)}").fetchall()  # fmt: skip
        for s, p, fips in owned:
            if (str(s), str(p)) in where:
                where[(str(s), str(p))].add(str(fips))
    return {
        "name_key": name_key,
        "state": state,
        "in_state": len(parties),
        "in_county": {c: sum(1 for w in where.values() if c in w) for c in sorted(counties)},
    }


def _side(idx: duckdb.DuckDBPyConnection, ref: str) -> dict[str, Any]:
    src, pid = _party(ref)
    cols = "source_id, party_id, raw_name, name_key, jurisdiction, address_id"
    rows = search._named(idx, [(src, pid)], cols)
    if not rows:
        return {"ref": ref, "found": False}
    r = rows[0]
    addr = search.addresses_by_id(idx, [r["address_id"]]).get(r["address_id"] or "", {})
    return {"ref": ref, "found": True, "raw_name": r["raw_name"], "name_key": r["name_key"],
            "jurisdiction": r["jurisdiction"], "address_id": r["address_id"],
            "line1": addr.get("line1"), "city": addr.get("city"), "addr_state": addr.get("state"),
            "zip5": addr.get("zip5")}  # fmt: skip


def _instruments(idx: duckdb.DuckDBPyConnection, uids: set[str]) -> dict[str, dict[str, Any]]:
    if not uids:
        return {}
    sql = ("SELECT source_id, instrument_uid, doc_type, recorded_on, amount "  # noqa: S608
           f"FROM instruments WHERE instrument_uid IN {search._in(uids)} "
           "ORDER BY source_id")  # fmt: skip
    out: dict[str, dict[str, Any]] = {}
    for r in search._rows(idx, sql, []):
        out.setdefault(str(r["instrument_uid"]), r)
    return out


def _parcels(idx: duckdb.DuckDBPyConnection, uids: set[str]) -> dict[str, dict[str, Any]]:
    if not uids:
        return {}
    sql = ("SELECT source_id, parcel_uid, situs_address_id FROM parcels "  # noqa: S608
           f"WHERE parcel_uid IN {search._in(uids)} ORDER BY source_id")  # fmt: skip
    rows: dict[str, dict[str, Any]] = {}
    for r in search._rows(idx, sql, []):
        rows.setdefault(str(r["parcel_uid"]), r)
    addr = search.addresses_by_id(idx, (r["situs_address_id"] for r in rows.values()))
    for r in rows.values():
        a = addr.get(r["situs_address_id"] or "", {})
        r.update({"situs_line1": a.get("line1"), "situs_city": a.get("city"),
                  "situs_zip": a.get("zip5")})  # fmt: skip
    return rows


def _queue(folder: Path, left: str, right: tuple[str, str]) -> dict[tuple[str, str], Any]:
    """The review queue's label for each of the pair's review-only matches (equity.matching
    .review), when the run wrote one."""
    path = folder / "review_queue.parquet"
    if not path.exists() or right[0] != "party":
        return {}
    con = duckdb.connect()
    rows = con.execute(
        "SELECT instrument_uid, parcel_uid, category, owners_with_name_in_zip "
        "FROM read_parquet(?) WHERE debtor_party_id = ? AND owner_party_id = ?",
        [path.as_posix(), left, right[1]]).fetchall()  # fmt: skip
    con.close()
    return {(str(i), str(p)): {"category": c, "owners_with_name_in_zip": n}
            for i, p, c, n in rows}  # fmt: skip


def review(folder: Path, run: str, debtor_ref: str, owner_ref: str | None, *,
           instrument: str | None = None, parcel: str | None = None,
           idx: duckdb.DuckDBPyConnection | None = None) -> dict[str, Any]:  # fmt: skip
    """The side-by-side view of one debtor-owner pair (see the module doc)."""
    left, right = _party(debtor_ref)[1], _right(owner_ref, parcel)
    con = _open_log(folder)
    rows = _pair_rows(con, left, right, instrument, parcel)
    con.close()
    keys = {(r["instrument_uid"], r["parcel_uid"]) for r in rows}
    if instrument and parcel:
        keys.add((instrument, parcel))
    pairs = sorted(keys, key=lambda p: (p[0] or "", p[1] or ""))
    counties = {str(p)[:5] for _i, p in pairs if p and FIPS.match(str(p))}
    view: dict[str, Any] = {"run": run.upper(), "debtor": {"ref": debtor_ref},
                            "owner": {"ref": owner_ref} if owner_ref else None,
                            "right": {"kind": right[0], "id": right[1]},
                            "grade": _grade(idx, debtor_ref, owner_ref),
                            "index": idx is not None, "note": NOTE}  # fmt: skip
    inst_rows: dict[str, dict[str, Any]] = {}
    lot_rows: dict[str, dict[str, Any]] = {}
    if idx is not None:
        view["debtor"] = _side(idx, debtor_ref)
        view["debtor"]["same_name"] = name_counts(idx, view["debtor"].get("name_key"),
                                                  run.upper(), counties)  # fmt: skip
        if owner_ref:
            view["owner"] = _side(idx, owner_ref)
            view["owner"]["same_name"] = name_counts(idx, view["owner"].get("name_key"),
                                                     run.upper(), counties)  # fmt: skip
        inst_rows = _instruments(idx, {i for i, _p in pairs if i})
        lot_rows = _parcels(idx, {p for _i, p in pairs if p})
    queue = _queue(folder, left, right)
    out = []
    for inst, lot in pairs:
        on = [r for r in rows if (r["instrument_uid"], r["parcel_uid"]) == (inst, lot)]
        county = str(lot)[:5] if lot and FIPS.match(str(lot)) else None
        same: dict[str, Any] = {"county": county}
        for side in ("debtor", "owner"):
            counts = (view.get(side) or {}).get("same_name")
            same[side] = counts["in_county"].get(county) if counts and county else None
        out.append({
            "instrument": inst_rows.get(inst or "", {"instrument_uid": inst}),
            "parcel": {**lot_rows.get(lot or "", {"parcel_uid": lot}), "county": county},
            "rule_decisions": [{k: r[k] for k in ("decision_id", "rule_id", "level",
                                                  "decided_by", "decided_at", "superseded_at",
                                                  "reason", "evidence")}
                               for r in on if r["by_rule"]],
            "review_queue": queue.get((str(inst), str(lot))),
            "person_decision": next((_public(r) for r in on if r["in_force"]), None),
            "same_name_in_county": same,
        })  # fmt: skip
    view["pairs"] = out
    view["history"] = [_public(r) for r in rows if not r["by_rule"]]
    return view


def _money(x: Any) -> str:
    return "" if x is None else f"${float(x):,.0f}"


def _county(s: dict[str, Any]) -> str | None:
    """The record's county; the federal civil file's is the plaintiff's unless the U.S. sued."""
    county = s.get("jurisdiction")
    if county and str(s.get("ref", "")).split(":", 1)[0] in IDB_COURTS:
        return f"{county} (plaintiff's, unless the U.S. sued)"
    return county


def _addr(s: dict[str, Any]) -> str:
    tail = " ".join(str(x) for x in (s.get("addr_state"), s.get("zip5")) if x)
    return ", ".join(str(x) for x in (s.get("line1"), s.get("city"), tail) if x)


def render(view: dict[str, Any]) -> str:
    """The view as text: debtor and owner in two columns, then each pair and the history."""
    d, o = view["debtor"], view.get("owner") or {}
    right = o.get("ref") or f"parcel {view['right']['id']}"
    lines = [f"Run {view['run']}: {d['ref']}  vs  {right}", ""]
    if not view["index"]:
        lines.append("(no search index: names and addresses not shown)")
    else:
        rows = [("", "DEBTOR", "OWNER"),
                ("name", d.get("raw_name"), o.get("raw_name")),
                ("name_key", d.get("name_key"), o.get("name_key")),
                ("address", _addr(d), _addr(o)),
                ("ZIP", d.get("zip5"), o.get("zip5")),
                ("record county", _county(d), _county(o)),
                (f"same name_key in {view['run']}",
                 (d.get("same_name") or {}).get("in_state"),
                 (o.get("same_name") or {}).get("in_state"))]  # fmt: skip
        for label, a, b in rows:
            lines.append(f"  {label:<22} {'' if a is None else str(a):<40} "
                         f"{'' if b is None else str(b)}".rstrip())  # fmt: skip
    g = view.get("grade")
    if g:
        level = g["level_from_grade"] or "-"
        lines += ["", f"Grade (code): {g['grade']} {g['rule']}  level by definition: {level}  "
                      f"{'; '.join(g['evidence'])}".rstrip()]  # fmt: skip
    lines += ["", "Pairs:" if view["pairs"] else "No decision in the log for this pair."]
    for p in view["pairs"]:
        i, lot = p["instrument"], p["parcel"]
        doc = " ".join(str(x) for x in (i.get("doc_type"), i.get("recorded_on"),
                                        _money(i.get("amount"))) if x)  # fmt: skip
        lines.append(f"  instrument {i.get('instrument_uid')} {doc}".rstrip())
        situs = ", ".join(str(x) for x in (lot.get("situs_line1"), lot.get("situs_city"),
                                           lot.get("situs_zip")) if x)  # fmt: skip
        lines.append(f"  parcel     {lot.get('parcel_uid')} {situs} (county {lot['county']})")
        for r in p["rule_decisions"]:
            gone = f" superseded {r['superseded_at']}" if r["superseded_at"] else ""
            ev = {k: v for k, v in r["evidence"].items() if v not in (None, [], "")}
            lines.append(f"    rule  {r['rule_id']} -> {r['level']} ({r['decided_by']}, "
                         f"{r['decided_at']}){gone}  evidence {json.dumps(ev, sort_keys=True)}"
                         + (f"  reason: {r['reason']}" if r["reason"] else ""))  # fmt: skip
        if p["review_queue"]:
            q = p["review_queue"]
            lines.append(f"    review queue: {q['category']}, owners with the name in the ZIP "
                         f"{q['owners_with_name_in_zip']}")  # fmt: skip
        s = p["same_name_in_county"]
        if s["county"] and view["index"]:
            lines.append(f"    same name_key in county {s['county']}: debtor {s['debtor']}, "
                         f"owner {s['owner'] if s['owner'] is not None else '-'}")  # fmt: skip
        pd = p["person_decision"]
        lines.append(f"    person decision in force: {pd['level']} by {pd['decided_by']} "
                     f"({pd['decided_at']}): {pd['reason']}  [{pd['decision_id']}]"
                     if pd else "    person decision in force: none")  # fmt: skip
    lines += ["", "History (person rows, oldest first):" if view["history"]
              else "History: no person decision on this pair."]  # fmt: skip
    for h in view["history"]:
        what = f"undo of {h['undoes']}" if h["action"] == "undo" else h["level"]
        lines.append(f"  {h['decided_at']}  {h['decided_by']}  {what}  "
                     f"{h['instrument_uid']} / {h['parcel_uid']}: {h['reason']}  "
                     f"[{h['decision_id']}]{'  IN FORCE' if h['in_force'] else ''}")  # fmt: skip
    lines += ["", view["note"]]
    return "\n".join(lines)


def _index(path: Path) -> duckdb.DuckDBPyConnection | None:
    return connect(path, read_only=True) if path.exists() else None


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="equity.match_review")
    sub = ap.add_subparsers(dest="cmd", required=True)

    def common(p: argparse.ArgumentParser, pair: bool = True) -> None:
        p.add_argument("--run", required=True, help="a match run, e.g. OH")
        p.add_argument("--derived", type=Path, default=DERIVED)
        p.add_argument("--index", type=Path, default=DEFAULT_DB, help="the search index")
        if pair:
            p.add_argument("--debtor", required=True, help="debtor ref source_id:party_id")
            p.add_argument("--owner", help="owner ref source_id:party_id")
            p.add_argument("--instrument", help="the debt's instrument_uid")
            p.add_argument("--parcel", help="the parcel_uid")

    sh = sub.add_parser("show", help="the pair side by side, with its decisions")
    common(sh)
    sh.add_argument("--json", action="store_true")
    de = sub.add_parser("decide", help="record a person's decision on the pair")
    common(de)
    de.add_argument("--level", required=True, choices=LEVELS)
    de.add_argument("--by", required=True, help="who decided (stored in the private log)")
    de.add_argument("--reason", required=True, help="why, in free text")
    un = sub.add_parser("undo", help="withdraw a person's decision in force")
    common(un, pair=False)
    un.add_argument("--decision", required=True, help="the decision_id to withdraw")
    un.add_argument("--by", required=True)
    un.add_argument("--reason", required=True)
    hi = sub.add_parser("history", help="every person row in the run's log")
    common(hi, pair=False)
    hi.add_argument("--debtor", help="only this debtor ref")
    hi.add_argument("--by", help="only this person's rows")
    args = ap.parse_args(argv)
    try:
        folder = run_folder(args.run, args.derived)
        if args.cmd == "history":
            for r in history(folder, args.debtor, args.by):
                print(json.dumps(r, default=str))
            return 0
        if args.cmd == "undo":
            row = undo(folder, args.decision, args.by, args.reason)
            print(json.dumps({**row, "evidence": json.loads(row["evidence"])}, default=str))
            return 0
        idx = _index(args.index)
        try:
            if args.cmd == "decide":
                rows = decide(folder, args.debtor, args.owner, args.level, args.by,
                              args.reason, instrument=args.instrument, parcel=args.parcel,
                              idx=idx)  # fmt: skip
                for row in rows:
                    print(json.dumps({**row, "evidence": json.loads(row["evidence"])},
                                     default=str))  # fmt: skip
                return 0
            view = review(folder, args.run, args.debtor, args.owner,
                          instrument=args.instrument, parcel=args.parcel, idx=idx)  # fmt: skip
        finally:
            if idx is not None:
                idx.close()
    except (FileNotFoundError, ValueError) as e:
        print(e, file=sys.stderr)
        return 1
    print(json.dumps(view, default=str, indent=1) if args.json else render(view))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
