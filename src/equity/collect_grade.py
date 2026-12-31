"""Collect grade A-F for judgment rows: a checklist of what must be true before a judgment can
be acted on, applied at query time to the stored facts (judgments_ranked, court_judgments).

Nothing here is stored: the grade is a search setting (config/collect_grade.yaml, owner-set,
DRAFT until approved), the facts are the rows'. Each check answers pass, fail or unknown and
names the fact it read; unknown means the fact is not collected yet, never that it is fine.

  identity        the matcher's grade: A pass; B or C unknown (and they cap the grade)
  money_judgment  a court judgment for money against the debtor: its debt kind is one of
                  money_judgment_kinds (not a tax lien, tax suit, administrative fine or code
                  lien) or, from a recorder index, its document is a recorded judgment
                  (recorded_judgment_doc_types); its source is not in non_money_sources; and
                  its case is not a foreclosure, eminent domain, quiet title, eviction or
                  other non-money case (by text, or by the source's nature-of-suit code)
  amount          the amount owed is in the source
  standing        not satisfied, vacated, dismissed or closed for bankruptcy (fail); a case
                  status showing a disposition (pass); recorded judgment liens pass
  enforce_window  the last day to enforce (config/sol.yaml) is not past
  lien_recorded   a recorded judgment lien names the debtor (judgments_ranked rows) and its
                  lien period has not ended; a court case alone is unknown
  holder          who holds the judgment now: the assignees of its latest assignment of
                  record (m_claim_assignment, equity.matching.holders); no assignment
                  loaded, or one naming no assignee: unknown (the creditor of record may
                  have sold it in a record not loaded, so it is never taken as the holder)
  senior_debt     equity behind the lien where the county's mortgages are loaded
  title           the debtor is the parcel's only owner of record (co-owners: unknown, since
                  tenancy by the entireties may protect the parcel)
  homestead       no homestead exemption on the parcel; in an unlimited-homestead state a
                  homestead parcel fails
  transfers       no deed out after the judgment where the county's deeds are loaded
  bankruptcy      no bankruptcy linked by the matcher (fail) or under the same name (unknown).
                  No case found passes only when every bankruptcy court of the state is loaded
                  and checked to within bankruptcy_max_age_days of today
                  (equity.bankruptcy_facts, bankruptcy_coverage) and the debtor's record holds
                  one plain name; else unknown, with the date the courts were checked to
  deceased        no death record matched
  licensing       the action gate (config/action_gate.yaml, equity.matching.gate) allows the
                  action. A fail only on something known that bars it (GATE_BARS: a licence
                  required and not held, a protected person), whatever else the gate says.
                  Any other reason the gate holds a row is a question not answered yet (a
                  licensing decision not made, a check not run) or is about one of the debtor's
                  debts, not surely this one: unknown, with each reason named

Grade: F when any counted check fails; otherwise the worse of the identity cap and the grade
the number of unknown checks allows (max_unknown).
"""

from __future__ import annotations

import re
from datetime import UTC, date, datetime
from functools import cache
from pathlib import Path
from typing import Any

import duckdb
import yaml

from equity import bankruptcy_facts
from equity.matching import holders
from equity.matching.names import debtor_name_variants

CONFIG = Path(__file__).resolve().parents[2] / "config" / "collect_grade.yaml"
ORDER = "ABCDF"
# The gate's blocks (equity.matching.gate BLOCKS) that are known facts barring any action on the
# debtor. The rest are unanswered questions, or facts of one of the debtor's debts or parcels
# (the index keeps the blocks per debtor), which this checklist's own checks read for the
# judgment itself.
GATE_BARS = frozenset({"licensing_required", "protected_person"})
# What a gate block that needs an answer is missing, in words; others are shown by name.
GATE_MISSING = {
    "licensing_unknown": "licensing not decided for the state (config/action_gate.yaml)",
}


@cache
def _load(path: Path) -> dict[str, Any]:
    return dict(yaml.safe_load(path.read_text()) or {})


# the recorder writes parcel numbers another way than the roll (collect.land_joined)
NUMBERS_DIFFER = ("the county's land records and its property roll number parcels differently, "
                  "so none of its deeds and mortgages reach a parcel here")  # fmt: skip


def rubric(path: Path | None = None) -> dict[str, Any]:
    return _load(path or CONFIG)


def _co_owners(con: duckdb.DuckDBPyConnection, rows: list[dict[str, Any]]) -> dict[str, int]:
    """Owners of record per parcel: parcel_uid -> number of owner parties."""
    from equity.search_index import by_key

    uids = {str(r["parcel_uid"]) for r in rows if r.get("parcel_uid")}
    if not uids:
        return {}
    got = con.execute(
        "SELECT parcel_uid, count(DISTINCT source_id || ':' || party_id) FROM owners "  # noqa: S608
        f"WHERE {by_key(con, 'owners', 'parcel_uid', uids)} GROUP BY parcel_uid"
    ).fetchall()
    return {str(u): int(n) for u, n in got}


def _assignments(con: duckdb.DuckDBPyConnection, rows: list[dict[str, Any]]
                 ) -> dict[tuple[str, str], list[dict[str, Any]]] | None:  # fmt: skip
    """Assignments of record by (state, claim key): a recorded lien's instrument_uid, or a
    court case's case_uid; None when the index has no m_claim_assignment (built before it
    was loaded, or from runs that predate it)."""
    have = con.execute("SELECT count(*) FROM duckdb_tables() "
                       "WHERE table_name = 'm_claim_assignment'").fetchone()  # fmt: skip
    recorded = _recorded_assignments(con, rows)
    if not (have and have[0]):
        return recorded or None
    keys = sorted({_claim_key(r)[1].removeprefix("case:") for r in rows
                   if r.get("judgment_ref")})  # fmt: skip
    if not keys:
        return {}
    marks = ", ".join("?" for _ in keys)
    cur = con.execute(
        "SELECT * FROM m_claim_assignment "  # noqa: S608
        f"WHERE uid IN ({marks}) OR case_uid IN ({marks})",
        keys + keys,
    )
    names = [d[0] for d in cur.description]
    out: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for got in cur.fetchall():
        a = dict(zip(names, got, strict=True))
        out.setdefault((str(a["state"]), str(a["uid"])), []).append(a)
        if a.get("case_uid"):
            out.setdefault((str(a["state"]), "case:" + str(a["case_uid"])), []).append(a)
    for k, found in recorded.items():  # holders.chain merges the same document read twice
        out.setdefault(k, []).extend(found)
    return out


def _recorded_assignments(con: duckdb.DuckDBPyConnection, rows: list[dict[str, Any]]
                          ) -> dict[tuple[str, str], list[dict[str, Any]]]:  # fmt: skip
    """The recorded assignments that cite each recorded judgment (instrument_refs), so a sale
    on record is seen for a state no match run has covered. Same shape as m_claim_assignment.
    Read step by step by literal ids: a join would scan the party tables."""
    from equity.search import _doc_table, _has, _in, _rows, names_by_party
    from equity.search_index import by_key

    at = {(str(r.get("source_id")), _claim_key(r)[1]): str(r.get("state") or "") for r in rows
          if r.get("judgment_ref") and r.get("doc_type") != "COURT_JUDGMENT"}  # fmt: skip
    if not at or not _has(con, "instrument_refs"):
        return {}
    sql = ("SELECT DISTINCT source_id, to_uid, from_uid FROM instrument_refs "  # noqa: S608
           "WHERE ref_type = 'assigns' AND from_uid IS NOT NULL "
           f"AND to_uid IN {_in(uid for _src, uid in at)}")  # fmt: skip
    refs = [r for r in _rows(con, sql, []) if (r["source_id"], r["to_uid"]) in at]
    if not refs:
        return {}
    docs = {str(r["from_uid"]) for r in refs}
    dated = {(r["source_id"], r["instrument_uid"]): r["recorded_on"] for r in _rows(con, f"""
        SELECT source_id, instrument_uid, recorded_on FROM instruments
        WHERE instrument_uid IN {_in(docs)}""", [])}  # noqa: S608  # fmt: skip
    table = _doc_table(con)
    parties = _rows(con, f"""
        SELECT source_id, instrument_uid, party_id, role FROM {table}
        WHERE role IN ('assignor', 'assignee')
          AND {by_key(con, table, "instrument_uid", docs)}""", [])  # noqa: S608  # fmt: skip
    who = names_by_party(con, {(r["source_id"], r["party_id"]) for r in parties})

    def named(src: str, doc: str, role: str) -> list[str]:
        return sorted({who[(p["source_id"], p["party_id"])] for p in parties
                       if (p["source_id"], p["instrument_uid"], p["role"]) == (src, doc, role)
                       and (p["source_id"], p["party_id"]) in who})  # fmt: skip

    out: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for r in refs:
        src, uid, doc = str(r["source_id"]), str(r["to_uid"]), str(r["from_uid"])
        out.setdefault((at[(src, uid)], uid), []).append({
            "state": at[(src, uid)], "uid": uid, "assigned_on": dated.get((src, doc)),
            "basis": "recorded", "origin": "instrument_ref", "from_uid": doc,
            "assignors": named(src, doc, "assignor"), "assignees": named(src, doc, "assignee"),
            "case_uid": None})  # fmt: skip
    return out


def _claim_key(r: dict[str, Any]) -> tuple[str, str]:
    """(state, claim key) of a judgment row: judgment_ref is <source_id>:<instrument_uid>,
    or <source_id>:<case_uid> for a court case (doc_type COURT_JUDGMENT)."""
    uid = str(r.get("judgment_ref") or "").split(":", 1)[-1]
    case = r.get("doc_type") == "COURT_JUDGMENT"
    return str(r.get("state") or ""), ("case:" if case else "") + uid


def _holder(assigned: list[dict[str, Any]] | None) -> dict[str, str]:
    if assigned is None:
        return _check("holder", "unknown", "assignments of judgment not collected")
    if not assigned:
        return _check("holder", "unknown", "no assignment of record loaded (the creditor of "
                      "record may have sold it in a record not loaded)")  # fmt: skip
    last = holders.describe(holders.chain(assigned)[-1])
    held = holders.holder_of_record(assigned)
    if not held:
        return _check("holder", "unknown", f"assigned, assignee not named: {last}")
    return _check("holder", "pass", f"holder of record {', '.join(held)}: {last}")


def _check(name: str, status: str, fact: str) -> dict[str, str]:
    return {"check": name, "status": status, "fact": fact}


def _gate(r: dict[str, Any]) -> dict[str, str]:
    """The action gate's answer: pass when it allows the action, fail on a known bar
    (GATE_BARS), else unknown with every reason it gives. An unanswered question never fails."""
    eligible, blocks = r.get("gate_eligible"), list(r.get("gate_blocks") or [])
    bars = [b for b in blocks if b in GATE_BARS]  # first: one record of the debtor may be clear
    if bars:
        return _check("licensing", "fail", f"the action gate bars it: {', '.join(bars)}")
    if eligible is None:
        return _check("licensing", "unknown", "licensing not set (config/action_gate.yaml)")
    if eligible:
        return _check("licensing", "pass", "gate allows")
    why = "; ".join(GATE_MISSING.get(b, b) for b in sorted(blocks, key=lambda b: (
        b not in GATE_MISSING, b)))  # fmt: skip
    return _check("licensing", "unknown", why or "the action gate holds it and gives no reason")


def _no_bankruptcy(r: dict[str, Any], cfg: dict[str, Any], today: date,
                   covered: dict[str, tuple[date | None, list[str]]] | None
                   ) -> dict[str, str]:  # fmt: skip
    """The check when no case has the debtor's name: a pass only when one would be here."""
    none = "no bankruptcy case found with this name"
    if debtor_name_variants(r.get("debtor_name")):
        return _check("bankruptcy", "unknown", f"{none}, but the record holds several names "
                      "or an alias: search each one")  # fmt: skip
    through, held_by = (covered or {}).get(str(r.get("state")), (None, []))
    if through is None:
        why = f"no history loaded for {', '.join(held_by)}" if held_by else "coverage not known"
        return _check("bankruptcy", "unknown", f"{none}, but the state's courts are not all "
                      f"checked ({why})")  # fmt: skip
    if (today - through).days > int(cfg.get("bankruptcy_max_age_days", 0)):
        return _check("bankruptcy", "unknown", f"{none}, but filings after {through} are not "
                      f"all loaded ({', '.join(held_by)})")  # fmt: skip
    return _check("bankruptcy", "pass", f"{none} in the state's courts, checked to {through}")


def checks(
    r: dict[str, Any],
    owners: int | None,
    cfg: dict[str, Any],
    assigned: list[dict[str, Any]] | None = None,
    covered: dict[str, tuple[date | None, list[str]]] | None = None,
    today: date | None = None,
) -> list[dict[str, str]]:
    """The checklist for one row (with its statute dates already added: search.add_clock).
    `assigned`: its assignments of record (m_claim_assignment rows), None when not loaded.
    `covered`: bankruptcy_facts.checked_through."""
    court = r.get("doc_type") == "COURT_JUDGMENT"  # a court_judgments row: a case, no recording
    status = str(r.get("case_status") or "")
    out = []
    g = r.get("grade")
    out.append(_check("identity", "pass" if g == "A" else "unknown" if g in ("B", "C")
                      else "fail", f"grade {g} {r.get('grade_rule')}"))  # fmt: skip
    dk, src = r.get("debt_kind"), r.get("source_id")
    doc = r.get("doc_type")
    if dk in cfg.get("recorded_kinds", []) and dk not in cfg["money_judgment_kinds"]:
        ok = doc in cfg.get("recorded_judgment_doc_types", [])
        why = f"{dk}: recorded {doc}" + ("" if ok else ", not a judgment")
        out.append(_check("money_judgment", "pass" if ok else "fail", why))
    elif dk is None:
        out.append(_check("money_judgment", "unknown",
                          f"{src}: no debt kind in config/debt_kinds.yaml"))  # fmt: skip
    elif dk not in cfg["money_judgment_kinds"]:
        out.append(_check("money_judgment", "fail", f"debt kind {dk}, not a court money judgment"))
    elif src in cfg["non_money_sources"]:
        out.append(_check("money_judgment", "fail", f"{src}: {cfg['non_money_sources'][src]}"))
    elif court:
        kind = " / ".join(str(r.get(k)) for k in ("nature_of_suit", "case_type") if r.get(k))
        bad = bool(kind) and any(re.search(cfg["non_money_suit"], str(r.get(k) or ""), re.I)
                                 for k in ("nature_of_suit", "case_type"))  # fmt: skip
        codes = cfg.get("non_money_suit_codes", {}).get(src, [])
        bad = bad or str(r.get("nature_of_suit") or "").strip() in codes
        out.append(_check("money_judgment", "fail" if bad else "pass" if kind else "unknown",
                          f"case {kind or 'type not given'}"))  # fmt: skip
    else:
        out.append(_check("money_judgment", "pass", f"{dk}: recorded {r.get('doc_type')}"))
    amt = r.get("amount")
    basis = r.get("amount_basis") or "source"
    out.append(_check("amount", "unknown", "amount not in the source") if amt is None else
               _check("amount", "pass", f"{amt:,.2f} ({basis})"))  # fmt: skip
    if r.get("ending_note"):  # an ending is on record that may not end this one
        out.append(_check("standing", "unknown", str(r["ending_note"])))
    elif r.get("satisfied_on"):
        out.append(_check("standing", "fail", f"satisfaction on {r['satisfied_on']}"))
    elif r.get("ended_undated"):
        out.append(_check("standing", "fail", f"the court shows it {r['ended_undated']}, with no "
                          "date"))  # fmt: skip
    elif r.get("vacated_on"):
        out.append(_check("standing", "fail", f"vacated on {r['vacated_on']}"))
    elif status and re.search(f"{cfg['dismissed_status']}|{cfg['bankruptcy_status']}",
                              status, re.I):  # fmt: skip
        out.append(_check("standing", "fail", f"case status {status}"))
    elif not court and "released" in (r.get("gate_blocks") or []):
        out.append(_check("standing", "unknown", f"recorded {r.get('doc_type')}: the match run "
                          "found a release of one of this debtor's debts; see which"))  # fmt: skip
    elif not court:
        out.append(_check("standing", "pass", f"recorded {r.get('doc_type')}, no release found"))
    elif status and re.search(cfg["disposed_status"], status, re.I):
        out.append(_check("standing", "pass", f"case status {status}"))
    else:
        out.append(_check("standing", "unknown", f"case status {status or 'not given'}"))
    left = r.get("enforce_days_left")
    out.append(_check("enforce_window", "unknown", "no confirmed rule for the state")
               if left is None else _check("enforce_window", "fail" if left < 0 else "pass",
                                           f"enforce until {r.get('enforce_until')}"))  # fmt: skip
    if court:
        why = "no recorded judgment lien linked (official records not collected)"
        out.append(_check("lien_recorded", "unknown", why))
    elif (r.get("lien_days_left") or 0) < 0:
        out.append(_check("lien_recorded", "fail", f"lien period ended {r.get('lien_until')}"))
    else:
        out.append(_check("lien_recorded", "pass", f"{r.get('doc_type')} {r.get('recorded_on')}"))
    out.append(_holder(assigned))
    eq = r.get("equity_behind_lien")
    why = "the county's mortgages are not loaded"
    if not r.get("parcel_uid"):
        why = "no parcel"
    elif r.get("numbers_differ"):
        why = NUMBERS_DIFFER
    elif r.get("mortgages_recorded") and r.get("parcel_value") is None:
        why = "the county gives no value for the parcel"
    elif eq is None and r.get("mortgages_recorded") and r.get("senior_unknown"):
        kinds = sorted({str(s.get("kind")) for s in r.get("senior_items") or []
                        if s.get("amount") is None})  # fmt: skip
        why = f"{r['senior_unknown']} items ahead with no amount ({', '.join(kinds)})"
    out.append(_check("senior_debt", "unknown", why)
               if eq is None else _check("senior_debt", "pass" if eq > 0 else "fail",
                                         f"equity behind the lien {eq:,.0f}"))  # fmt: skip
    if not r.get("parcel_uid"):
        out += [
            _check("title", "unknown", "no parcel"),
            _check("homestead", "unknown", "no parcel"),
        ]
    else:
        out.append(_check("title", "pass", "the debtor is the only owner of record")
                   if owners == 1 else _check("title", "unknown",
                   f"{owners} owners of record (tenancy by the entireties possible)"))  # fmt: skip
        hs = r.get("homestead")
        if hs is True:
            out.append(_check("homestead",
                              "fail" if r.get("state") in cfg["unlimited_homestead_states"]
                              else "unknown", "homestead exemption on the parcel"))  # fmt: skip
        elif hs is False:
            out.append(_check("homestead", "pass", "no homestead exemption on the roll"))
        else:
            out.append(_check("homestead", "unknown", "homestead not on the roll"))
    deeds = r.get("deeds_after_debt")
    if deeds:
        out.append(_check("transfers", "fail", f"{deeds} deeds after the debt"))
    elif deeds == 0 and r.get("mortgages_recorded"):  # the county's deeds are loaded
        out.append(_check("transfers", "pass", "no deed after the debt"))
    else:
        out.append(_check("transfers", "unknown", NUMBERS_DIFFER if r.get("numbers_differ")
                          else "the county's deeds are not loaded"))  # fmt: skip
    bk = r.get("same_name_bankruptcies")
    if r.get("matcher_bankruptcy"):
        out.append(_check("bankruptcy", "fail", "bankruptcy linked by the matcher"))
    elif bk:
        out.append(_check("bankruptcy", "unknown", f"{bk} bankruptcy records with this name"))
    elif bk == 0:
        out.append(_no_bankruptcy(r, cfg, today or datetime.now(UTC).date(), covered))
    else:
        out.append(_check("bankruptcy", "unknown", "bankruptcy not checked"))
    dec = r.get("deceased_flag")
    out.append(_check("deceased", "unknown" if dec or dec is None else "pass",
                      "death record matched" if dec else
                      "no death record matched" if dec is False else "not checked"))  # fmt: skip
    out.append(_gate(r))
    return out


def grade(cl: list[dict[str, str]], identity: str | None, cfg: dict[str, Any]) -> str:
    counted = [c for c in cl if c["check"] in cfg["checks"]]
    if any(c["status"] == "fail" for c in counted):
        return "F"
    unknown = sum(c["status"] == "unknown" for c in counted)
    by_unknown = next((g for g in "ABC" if unknown <= cfg["max_unknown"][g]), "D")
    cap = str(cfg["identity_cap"].get(identity or "", "D"))
    return max(by_unknown, cap, key=ORDER.index)


def add_collect_grade(con: duckdb.DuckDBPyConnection, rows: list[dict[str, Any]],
                      path: Path | None = None, as_of: date | None = None
                      ) -> list[dict[str, Any]]:  # fmt: skip
    """Adds collect_grade, collect_checks and collect_missing (the unknown checks) to each
    row, and collect_rubric (draft or approved). With as_of, only the assignments dated on or
    before it name a holder."""
    cfg = rubric(path)
    owners = _co_owners(con, rows)
    assigned = _assignments(con, rows)
    if as_of is not None and assigned is not None:
        assigned = {k: [a for a in found if a["assigned_on"] and a["assigned_on"] <= as_of]
                    for k, found in assigned.items()}  # fmt: skip
    covered = bankruptcy_facts.checked_through(con)
    for r in rows:
        cl = checks(
            r,
            owners.get(str(r.get("parcel_uid"))),
            cfg,
            None if assigned is None else assigned.get(_claim_key(r), []),
            covered,
        )
        r["collect_checks"] = cl
        r["collect_grade"] = grade(cl, r.get("grade"), cfg)
        r["collect_missing"] = [c["check"] for c in cl if c["status"] == "unknown"]
        r["collect_rubric"] = cfg.get("status", "draft")
    return rows
