"""County, court, case number, rate, amounts and co-debtors of a court judgment, for the
buyer's intake sheet (equity.lead_export intake). Exact rules, no AI; read from the judgment's
stored rows only (judgment, court_case, judgment_obligor, party, address, judgment_event).

    county          the county whose court or clerk holds the judgment (court_case.jurisdiction,
                    else judgment.jurisdiction, a county FIPS code); a transcript's county is
                    the one it was filed in, not the issuing court's. Blank for a federal or
                    statewide source, which prints no county, and for a sale notice, whose
                    county is the property's
    court_name      the court, by its id in the data (COURTS, federal districts by their code);
                    for a transcript of judgment, the issuing court as the clerk prints it
                    (case type "Transcript of judgment: <court>"). A court id with no name here
                    stays blank and is named in the notes, never guessed
    case_number     the number as the court prints it. A county clerk's own transcript number is
                    said to be one in the notes: the issuing court's number is a different one
    rate_pct        the interest rate the court prints on the judgment, in percent; blank where
                    none is printed. A stored rate of 1 or more is not a fraction: blank, noted
    rate_basis      where the rate is printed: the judgment, or a sale notice; else blank. A state's
                    legal rate is never filled in: none is approved
    principal,      as the court prints them; a source that prints one total gives only the
    interest, costs total (Total judgment amount), so principal is filled only beside a printed
                    interest or costs figure
    debtor_address  each debtor's address as the judgment record prints it
    other_debtors   everyone else the record prints as owing the judgment, with a role or
                    liability where it prints one. The first name is the sheet's debtor
    guarantor       yes when the record prints one as guarantor; never no
    joint_several   yes when the record prints the liability as joint and several; never no
    payments        partial satisfactions of record: date and amount, "amount not stated"
    satisfied_on    the date of the court's own satisfaction event; left out, with a note, when
                    the court renews, revives or vacates the judgment on or after it
    vacated_on      the date of the court's own vacatur event

Two stored rows that disagree on one fact fill neither: the fact stays blank and the notes say
so. A recorded lien gets these only through the court judgment that names it
(judgment.lien_instrument_uid), and only when exactly one does.
"""

from __future__ import annotations

import re
from collections import defaultdict
from decimal import Decimal
from functools import cache
from pathlib import Path
from typing import Any

import duckdb

from equity.adapters.wells import STATE_NAMES
from equity.geo import counties

V = "VARCHAR"
FIELDS = ("county", "court_name", "case_number", "rate_pct", "rate_basis", "principal",
          "interest", "costs", "debtor_address", "other_debtors", "guarantor", "joint_several",
          "payments", "satisfied_on", "vacated_on")  # fmt: skip
RATE_BASIS = "printed by the court on the judgment"
NOTICE_BASIS = "printed on the sale notice"
_COLS = {
    "judgment": {"judgment_uid": V, "case_uid": V, "source_id": V, "jurisdiction": V,
                 "principal": "DECIMAL(14,2)", "interest": "DECIMAL(14,2)",
                 "costs": "DECIMAL(14,2)", "rate": "DECIMAL(9,6)", "lien_instrument_uid": V},
    "court_case": {"case_uid": V, "source_id": V, "court_id": V, "case_number_raw": V,
                   "case_number_norm": V, "case_type": V, "jurisdiction": V},
    "judgment_obligor": {"judgment_uid": V, "source_id": V, "party_id": V, "role": V,
                         "liability": V},
    "case_party": {"case_uid": V, "source_id": V, "party_id": V, "role": V},
    "party": {"party_id": V, "source_id": V, "raw_name": V, "address_id": V},
    "address": {"address_id": V, "line1": V, "city": V, "state": V, "zip5": V},
    "judgment_event": {"judgment_uid": V, "source_id": V, "event": V, "event_date": "DATE",
                       "amount": "DECIMAL(14,2)"},
}  # fmt: skip

# Court ids with a county in them, and the court they are. {place} is the id's county.
COURTS: tuple[tuple[re.Pattern[str], str], ...] = tuple(
    (re.compile(rx), name)
    for rx, name in (
        (r"ny\.(?P<place>\w+)\.supreme", "Supreme or County Court, {place} County"),
        (r"(?:pa|oh)\.(?P<place>\w+)\.ccp", "Court of Common Pleas, {place} County"),
        (r"tn\.(?P<place>\w+)\.circuit", "Circuit Court, {place} County"),
        (r"ga\.magistrate\.(?P<place>[a-z_]+)", "Magistrate Court, {place} County"),
        (r"ga\.superior\.(?P<place>[a-z_]+)", "Superior Court, {place} County"),
        (r"ga\.state\.(?P<place>[a-z_]+)", "State Court, {place} County"),
        (r"ga\.(?P<place>\w+)\.superior", "Superior Court, {place} County"),
        (r"ga\.(?P<place>\w+)\.state", "State Court, {place} County"),
        (r"wa\.superior\.(?P<fips>\d{5})", "Superior Court, {place}"),
    )
)
_TRANSCRIPT = re.compile(r"^Transcript of judgment(?::\s*(?P<court>.+))?$", re.IGNORECASE)
_FEDERAL = re.compile(r"(?:us\.)?(?P<st>[a-z]{2})(?P<side>[nsewmc]?)(?P<kind>[db])")
_SIDES = {"n": "Northern ", "s": "Southern ", "e": "Eastern ", "w": "Western ", "m": "Middle ",
          "c": "Central ", "": ""}  # fmt: skip


@cache
def _counties() -> dict[str, str]:
    return {c.fips5: c.name for c in counties()}


@cache
def _states() -> dict[str, str]:
    """Postal code -> the state's name as a court's name prints it."""
    small = {"Of": "of", "The": "the"}
    names = {v: " ".join(small.get(w, w) for w in k.title().split())
             for k, v in STATE_NAMES.items()}  # fmt: skip
    return {**names, "DC": "District of Columbia", "PR": "Puerto Rico"}


def court_name(court_id: str | None, case_type: str | None) -> str | None:
    """The court's name, or None when its id is not one this module can name."""
    m = _TRANSCRIPT.match((case_type or "").strip())
    if m:
        return m["court"].strip() if m["court"] else None
    cid = (court_id or "").strip().lower()
    for rx, name in COURTS:
        hit = rx.fullmatch(cid)
        if hit:
            got = hit.groupdict()
            place = _counties().get(got["fips"]) if "fips" in got else (
                got["place"].replace("_", " ").title())  # fmt: skip
            return name.format(place=place) if place else None
    fed = _FEDERAL.fullmatch(cid)
    state = _states().get(fed["st"].upper()) if fed else None
    if fed is None or state is None:
        return None
    court = "U.S. District Court" if fed["kind"] == "d" else "U.S. Bankruptcy Court"
    if state == "District of Columbia":
        return f"{court}, {state}"
    return f"{court}, {_SIDES[fed['side']]}District of {state}"


def _one(rows: list[dict[str, Any]], key: str, clash: list[str], label: str) -> Any:
    """The one value the rows state for `key`; None when none does or two disagree (named in
    `clash`)."""
    found = {r[key] for r in rows if r[key] is not None and r[key] != ""}
    if len(found) > 1:
        clash.append(label)
    return found.pop() if len(found) == 1 else None


def _percent(rate: Decimal) -> str:
    return f"{(Decimal(rate) * 100).normalize():f}"


def _money(v: Any) -> str:
    return f"${v:,.2f}"


def _address(r: dict[str, Any]) -> str:
    tail = " ".join(x for x in (r["state"], r["zip5"]) if x)
    return ", ".join(x for x in (r["line1"], r["city"], tail) if x)


def _query(con: duckdb.DuckDBPyConnection, sql: str) -> list[dict[str, Any]]:
    cur = con.execute(sql)
    names = [d[0] for d in cur.description]
    return [dict(zip(names, r, strict=True)) for r in cur.fetchall()]


def load(con: duckdb.DuckDBPyConnection, lake: Path, sources: list[str], claims: str = "claims",
         ) -> dict[tuple[str, str], dict[str, Any]]:  # fmt: skip
    """(source_id, claim_uid) -> FIELDS (each None when the record does not state it) and `notes`,
    for every claim in `claims` (claim_uid, source_id) that is a court judgment stored in `lake`,
    or a recorded lien exactly one stored judgment names. Tables it makes are prefixed ic_."""
    from equity.matching.resolve import _view

    if not sources:
        return {}
    for t, cols in _COLS.items():  # only the rows that stand: a corrected one is superseded
        con.execute(f"DROP VIEW IF EXISTS ic_{t}")
        con.execute(f"DROP VIEW IF EXISTS ic_all_{t}")
        _view(con, f"ic_all_{t}", lake, sorted(set(sources)), t, {**cols, "superseded_at": V})
        con.execute(f"CREATE TEMP VIEW ic_{t} AS SELECT * FROM ic_all_{t} "  # noqa: S608
                    "WHERE superseded_at IS NULL")  # fmt: skip
    # claim_uid here is <source_id>\x1f<uid>: the same uid in two sources is two claims.
    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE ic_of AS
        SELECT DISTINCT c.source_id || chr(31) || c.claim_uid AS claim_uid, j.judgment_uid,
               j.case_uid, j.source_id, false AS linked
        FROM {claims} c JOIN ic_judgment j
          ON j.source_id = c.source_id AND j.judgment_uid = c.claim_uid
        UNION
        SELECT DISTINCT c.source_id || chr(31) || c.claim_uid, j.judgment_uid, j.case_uid,
               j.source_id, true
        FROM {claims} c JOIN ic_judgment j
          ON j.source_id = c.source_id AND j.lien_instrument_uid = c.claim_uid
        WHERE j.judgment_uid <> c.claim_uid
        QUALIFY count(DISTINCT j.judgment_uid) OVER (PARTITION BY c.source_id, c.claim_uid) = 1
    """)  # noqa: S608
    money: defaultdict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in _query(con, "SELECT DISTINCT o.claim_uid, j.jurisdiction, j.principal, j.interest, "
                         "j.costs, j.rate FROM ic_of o JOIN ic_judgment j USING "
                         "(source_id, judgment_uid)"):  # fmt: skip
        money[r["claim_uid"]].append(r)
    case: defaultdict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in _query(con, "SELECT DISTINCT o.claim_uid, c.court_id, c.case_number_raw, "
                         "c.case_number_norm, c.case_type, c.jurisdiction FROM ic_of o "
                         "JOIN ic_court_case c ON c.source_id = o.source_id "
                         "AND c.case_uid = o.case_uid"):  # fmt: skip
        case[r["claim_uid"]].append(r)
    who: defaultdict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in _query(
        con,
        """
        WITH ob AS (
            SELECT DISTINCT o.claim_uid, source_id, b.party_id, b.role, b.liability
            FROM ic_of o JOIN ic_judgment_obligor b USING (source_id, judgment_uid)
        ), side AS (  -- a source that prints no obligors: the case's debtor parties
            SELECT DISTINCT o.claim_uid, o.source_id, cp.party_id, NULL AS role, NULL AS liability
            FROM ic_of o JOIN ic_case_party cp
              ON cp.source_id = o.source_id AND cp.case_uid = o.case_uid AND cp.role = 'debtor'
            WHERE o.claim_uid NOT IN (SELECT claim_uid FROM ob)
        )
        SELECT DISTINCT x.claim_uid, x.party_id, x.role, x.liability, p.raw_name,
               a.line1, a.city, a.state, a.zip5
        FROM (SELECT * FROM ob UNION ALL SELECT * FROM side) x
        JOIN ic_party p ON p.source_id = x.source_id AND p.party_id = x.party_id
        LEFT JOIN ic_address a ON a.address_id = p.address_id
        WHERE p.raw_name IS NOT NULL ORDER BY x.claim_uid, p.raw_name, x.party_id, a.line1
    """,
    ):
        who[r["claim_uid"]].append(r)
    events: defaultdict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in _query(con, "SELECT DISTINCT o.claim_uid, e.event, e.event_date, e.amount FROM "
                         "ic_of o JOIN ic_judgment_event e USING (source_id, "
                         "judgment_uid) ORDER BY ALL"):  # fmt: skip
        events[r["claim_uid"]].append(r)
    sql = "SELECT claim_uid, judgment_uid FROM ic_of WHERE linked"
    linked = {r["claim_uid"]: r["judgment_uid"] for r in _query(con, sql)}
    out = {}
    for k in money:
        src, _, uid = k.partition("\x1f")
        out[(src, uid)] = _facts(uid, money[k], case[k], who[k], events[k], linked.get(k))
    return out


def _facts(uid: str, money: list[dict[str, Any]], case: list[dict[str, Any]],
           who: list[dict[str, Any]], events: list[dict[str, Any]], linked: str | None,
           ) -> dict[str, Any]:  # fmt: skip
    out: dict[str, Any] = dict.fromkeys(FIELDS)
    notes: list[str] = [f"court facts from judgment {linked}"] if linked else []
    clash: list[str] = []
    notice = "writ:" in uid  # a sale notice: its jurisdiction is the property's county
    if not notice:
        fips = _one(case, "jurisdiction", clash, "county") or (
            _one(money, "jurisdiction", clash, "county") if not case else None)  # fmt: skip
        out["county"] = _counties().get(str(fips))
    cid, kind = _one(case, "court_id", clash, "court"), _one(case, "case_type", clash, "case type")
    out["court_name"] = court_name(cid, kind)
    if cid and out["court_name"] is None:
        notes.append(f"court id {cid}: name not printed")
    out["case_number"] = _one(case, "case_number_raw", clash, "case number") or (
        _one(case, "case_number_norm", clash, "case number"))  # fmt: skip
    if out["case_number"] and _TRANSCRIPT.match(kind or ""):
        notes.append("case number is the county clerk's transcript number, not the issuing "
                     "court's")  # fmt: skip
    rate = _one(money, "rate", clash, "interest rate")
    if rate is not None and 0 < rate < 1:
        out["rate_pct"], out["rate_basis"] = _percent(rate), NOTICE_BASIS if notice else RATE_BASIS
    elif rate is not None and rate >= 1:
        notes.append(f"stored interest rate {rate} is not a fraction: left out")
    out["interest"] = _one(money, "interest", clash, "interest")
    out["costs"] = _one(money, "costs", clash, "costs")
    if out["interest"] is not None or out["costs"] is not None:
        out["principal"] = _one(money, "principal", clash, "principal")
    _debtors(out, who)
    _events(out, notes, events)
    notes += (
        [f"the record gives two values for: {', '.join(dict.fromkeys(clash))}"] if clash else []
    )
    return {**out, "notes": notes}


def _debtors(out: dict[str, Any], who: list[dict[str, Any]]) -> None:
    people: dict[str, dict[str, Any]] = {}
    for r in who:
        p = people.setdefault(r["party_id"], {"name": r["raw_name"], "said": set(), "at": []})
        said = [str(r["role"])] if r["role"] not in (None, "principal") else []
        said += [str(r["liability"])] if r["liability"] not in (None, "unknown") else []
        p["said"] |= {x.replace("_", " ") for x in said}
        at = _address(r)
        if at and at not in p["at"]:
            p["at"].append(at)
        if r["role"] == "guarantor":
            out["guarantor"] = True
        if r["liability"] == "joint_and_several":
            out["joint_several"] = True
    # One party per printed name: the record may carry the same name twice on one judgment.
    names: dict[str, dict[str, Any]] = {}
    for p in people.values():
        q = names.setdefault(p["name"], {"said": set(), "at": []})
        q["said"] |= p["said"]
        q["at"] += [a for a in p["at"] if a not in q["at"]]
    several = len(names) > 1
    where = [f"{n}: {a}" if several else a for n, q in names.items() for a in q["at"]]
    out["debtor_address"] = "; ".join(where) or None
    out["obligors"] = [(n, ", ".join(sorted(q["said"]))) for n, q in names.items()]


def _events(out: dict[str, Any], notes: list[str], events: list[dict[str, Any]]) -> None:
    out["payments"] = "; ".join(
        f"{e['event_date'] or 'date not stated'} partial satisfaction, "
        + (_money(e["amount"]) if e["amount"] is not None else "amount not stated")
        for e in events if e["event"] == "partial_satisfaction") or None  # fmt: skip
    for event, field in (("satisfied", "satisfied_on"), ("vacated", "vacated_on")):
        found = [e for e in events if e["event"] == event]
        days = [e["event_date"] for e in found if e["event_date"]]
        out[field] = max(days) if days else None
        out[event] = True if found else None
    end = out["satisfied_on"]
    after = [e for e in events if e["event"] in ("renewed", "revived", "vacated")
             and (end is None or e["event_date"] is None or e["event_date"] >= end)]  # fmt: skip
    if out["satisfied"] and after:  # what stands now is not on the record in so many words
        said = ", ".join(f"{e['event']} {e['event_date'] or 'no date'}" for e in after)
        joined = "then" if end and all(e["event_date"] for e in after) else "and also"
        notes.append(f"the court shows it satisfied {end or 'with no date'}, {joined} {said}: "
                     "read the docket")  # fmt: skip
        out["satisfied"] = out["satisfied_on"] = None
    if out["vacated"]:
        notes.append(f"the court shows the judgment vacated on {out['vacated_on'] or 'no date'}")


def vacated_unpaid(con: duckdb.DuckDBPyConnection, lake: Path, sources: list[str],
                   ) -> set[tuple[str, str]]:  # fmt: skip
    """(source_id, judgment_uid) of every judgment the court vacated and never shows satisfied:
    it ended, but no one paid it."""
    from equity.matching.resolve import _view

    _view(con, "ic_ends", lake, sorted(set(sources)), "judgment_event",
          {**_COLS["judgment_event"], "superseded_at": V})  # fmt: skip
    sql = ("SELECT source_id, judgment_uid FROM ic_ends WHERE superseded_at IS NULL GROUP BY ALL "
           "HAVING bool_or(event = 'vacated') AND NOT bool_or(event = 'satisfied')")  # fmt: skip
    return {(src, uid) for src, uid in con.execute(sql).fetchall()}


def other_debtors(obligors: list[tuple[str, str]], debtor_names: str | None) -> str | None:
    """Everyone the record prints as owing the judgment but the first debtor of the sheet's own
    list (the same words in any order), each with its printed role or liability. When no printed
    name is that debtor's, all of them are given: none is dropped by guess. A judgment that prints
    one debtor has no other, however the name is spelled."""

    def words(s: str) -> list[str]:
        return sorted(re.sub(r"[^A-Z0-9 ]+", " ", s.upper()).split())

    first = next((x for x in (debtor_names or "").split("; ") if x), None)
    if len(obligors) < 2:
        return None
    left = [o for o in obligors if first is None or words(o[0]) != words(first)]
    return "; ".join(f"{n} ({said})" if said else n for n, said in left) or None
