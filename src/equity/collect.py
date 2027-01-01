"""One judgment's collectability sheet: everything the index and the state rule tables hold
that bears on whether a judgment can still be collected from the debtor's property, in one
place, every fact with its ref or its config file. Deterministic and read-only; it states
dates, amounts, rules and what is unknown, never a conclusion ("collectable", "expired").

    uv run python -m equity.search --judgment <judgment_ref> [--json]

Sections:
  record     the judgment row (judgments_ranked): source, type, date, amount owed as the source
             states it, creditor and its type, identity grade and rule, name frequency
  clock      the confirmed state rule (config/sol.yaml: statute, who confirmed it) applied to
             the record's date: the last day to enforce, the last day of the lien, and days
             left to each from the as-of date; null where no rule is confirmed
  state_law  the draft, unapproved rule detail for the state (config/state_rules_proposed.yaml:
             value, cite, confidence; approved_by is null for every rule) and the proposed
             homestead exemption (config/exemptions_proposed.yaml, verified: false)
  property   each parcel the judgment row names: county, situs, land use, value with basis and
             tax year, the roll's homestead flag, owners with their names and owner type and
             whether each owner's name key equals the debtor's, tax delinquency listings, and
             the documents recorded against it (released or not)
  money      senior liens itemized, equity behind the lien, recoverable (smaller of the amount
             and that equity), each null where the county's mortgages are not loaded
  flags      bankruptcy, death, deeds after the debt, the action gate
  unknown    every input above that is null, named, so a reader sees what was not checked
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import UTC, date, datetime
from functools import cache
from pathlib import Path
from typing import Any

import duckdb

from equity.mortgage_search import JOINED_SHARE, SMALL_SHARE
from equity.search import _has, _rows, judgments_from, show_parcel
from equity.search_index import not_restricted, restricted_ref

# The draft rules shown per state, in this order (state_rules_proposed.yaml rule keys).
RULES = ("judgment_enforceable_years", "judgment_lien_years", "judgment_lien_method",
         "judgment_lien_creation", "judgment_renewal", "renewal_keeps_priority",
         "judgment_dormancy", "judgment_interest_basis", "judgment_assignment",
         "tolling_bankruptcy", "tolling_death", "tolling_debtor_absence",
         "homestead_exemption", "homestead_declaration_required",
         "tenancy_by_entirety_exists", "tbe_creditor_of_one_spouse")  # fmt: skip


@cache
def _config(name: str, config_dir: Path | None = None) -> dict[str, Any]:
    from equity.config import _load

    try:
        return _load(name, config_dir)
    except FileNotFoundError:
        return {}


def add_years(d: date, years: float) -> date:
    """d plus whole years (Feb 29 falls back to Feb 28); a fractional part adds days."""
    whole = int(years)
    try:
        out = d.replace(year=d.year + whole)
    except ValueError:
        out = d.replace(year=d.year + whole, day=28)
    return date.fromordinal(out.toordinal() + round((years - whole) * 365))


def clock(state: str, start: date | None, as_of: date,
          config_dir: Path | None = None) -> dict[str, Any]:  # fmt: skip
    """The confirmed rule (sol.yaml) for the state applied to start. A rule counts only with a
    statute and a confirmer, as the gate and the judgments table read it."""
    e = (_config("sol.yaml", config_dir).get("states") or {}).get(state) or {}
    confirmed = bool(e.get("statute") and e.get("confirmed_by"))
    out: dict[str, Any] = {
        "rule_file": "config/sol.yaml", "state": state, "starts_on": start,
        "starts_from": "the record's date as the source gives it (docketing or recording)",
        "confirmed": confirmed, "statute": e.get("statute"), "confirmed_by": e.get("confirmed_by"),
        "renewable": e.get("renewable"), "renewal_years": e.get("renewal_years"),
        "renewal_keeps_priority": e.get("renewal_keeps_priority"),
    }  # fmt: skip
    for key, years in (("enforce", e.get("judgment_enforceable_years")),
                       ("lien", e.get("lien_years"))):  # fmt: skip
        until = add_years(start, float(years)) if confirmed and years and start else None
        out[f"{key}_years"] = years if confirmed else None
        out[f"{key}_until"] = until
        out[f"{key}_days_left"] = (until - as_of).days if until else None
    return out


def renewal(state: str, start: date | None, as_of: date,
            config_dir: Path | None = None) -> dict[str, Any]:  # fmt: skip
    """The last day to renew a judgment and the days left, from the confirmed rule (sol.yaml).

    The deadline is the first expiry a renewal must beat: the lien's end if the state has a
    lien term, else the enforcement end. Every field is null with a ``status`` reason where the
    state's rule is not confirmed, not renewable, or missing a term: an unapproved state answers
    "unknown". States no legal conclusion; it reports the confirmed dates only.
    """
    c = clock(state, start, as_of, config_dir)
    deadline = c["lien_until"] or c["enforce_until"]
    out: dict[str, Any] = {
        "rule_file": "config/sol.yaml", "state": state, "starts_on": start,
        "confirmed": c["confirmed"], "renewable": c["renewable"],
        "renewal_years": c["renewal_years"], "renewal_keeps_priority": c["renewal_keeps_priority"],
        "statute": c["statute"], "confirmed_by": c["confirmed_by"],
        "renew_by": None, "renew_days_left": None, "status": None,
    }  # fmt: skip
    if not c["confirmed"]:
        out["status"] = "unknown: state rule not confirmed"
    elif c["renewable"] is None:
        out["status"] = "unknown: renewable not set"
    elif not c["renewable"]:
        out["status"] = "not renewable"
    elif deadline is None:
        out["status"] = "unknown: no enforcement or lien term confirmed"
    else:
        out["renew_by"] = deadline
        out["renew_days_left"] = (deadline - as_of).days
        out["status"] = "renew on or before renew_by"
    return out


def renewal_calendar(rows: Iterable[tuple[str, str, date | None]], as_of: date,
                     config_dir: Path | None = None) -> dict[str, Any]:  # fmt: skip
    """A renewal calendar over judgments.

    ``rows`` are ``(ref, state, start_date)``. Judgments whose confirmed rule gives a renewal
    deadline go in ``due`` (soonest first); every other judgment goes in ``unknown`` with its
    reason, so an unapproved or non-renewable state is never given a false deadline.
    """
    due: list[dict[str, Any]] = []
    unknown: list[dict[str, Any]] = []
    for ref, state, start in rows:
        entry = {"ref": ref, **renewal(state, start, as_of, config_dir)}
        (due if entry["renew_days_left"] is not None else unknown).append(entry)
    due.sort(key=lambda e: e["renew_days_left"])
    return {"as_of": as_of, "due": due, "unknown": unknown}


def state_law(state: str, config_dir: Path | None = None) -> dict[str, Any]:
    """Draft rule detail and the proposed homestead exemption for the state, as filed."""
    drafts = _config("state_rules_proposed.yaml", config_dir)
    rules = ((drafts.get("states") or {}).get(state) or {}).get("rules") or {}
    shown = {k: {f: rules[k].get(f) for f in ("value", "cite", "url", "confidence",
                                              "approved_by", "note")}
             for k in RULES if isinstance(rules.get(k), dict)}  # fmt: skip
    ex = (_config("exemptions_proposed.yaml", config_dir).get("states") or {}).get(state) or {}
    return {
        "rules_file": "config/state_rules_proposed.yaml",
        "rules_status": drafts.get("status") if rules else None,
        "rules": shown,
        "homestead_file": "config/exemptions_proposed.yaml",
        "homestead": {k: ex.get(k) for k in ("homestead_vs_judgment_creditor", "kind",
                                             "cap_usd", "declaration_required",
                                             "tenancy_by_entirety", "statute", "verified")}
        if ex else None,
    }  # fmt: skip


def _county(fips5: str, state: str) -> str | None:
    from equity.geo import county_by_fips

    try:
        return county_by_fips(state, fips5).name
    except (KeyError, ValueError):
        return None


def _land_building(r: dict[str, Any], year: int | None = None) -> dict[str, Any]:
    """The land and building values of a roll that prints no total (never added up), else {};
    with `year`, none of a later tax year."""
    if year is not None and (r.get("tax_year") or 0) > year:
        return {}
    if r.get("appraised_total") is not None or r.get("assessed_value") is not None:
        return {}
    part = next((v for v in r.get("value_parts") or [] if v["tax_year"] == r.get("tax_year")), None)
    return {} if part is None else {k: part[k] for k in ("appraised_land", "appraised_bldg")}


def _property(con: duckdb.DuckDBPyConnection, uid: str, debtor_key: str | None,
              state: str, year: int | None = None) -> dict[str, Any]:  # fmt: skip
    recs = show_parcel(con, uid)
    owners: dict[str, dict[str, Any]] = {}
    types: dict[str, str] = {}
    for r in recs:
        for t in r.get("owner_types") or []:
            types[t["ref"]] = t["owner_type"]
        for o in r["owners"]:
            owners.setdefault(o["ref"], o)
    names = sorted({str(o["raw_name"]) for o in owners.values() if o["raw_name"]})
    keys = dict(con.execute(
        "SELECT n, name_key(n) FROM unnest(?::VARCHAR[]) AS t(n)", [names]).fetchall()
    ) if names else {}  # fmt: skip
    docs = {(d["source_id"], d["instrument_uid"]): d for r in recs for d in r["documents"]}
    first = recs[0] if recs else {}
    return {
        "parcel_uid": uid,
        "county": _county(uid[:5], state) if uid[:5].isdigit() else None,
        "county_fips": uid[:5] if uid[:5].isdigit() else None,
        "situs": ", ".join(str(first.get(k)) for k in ("situs_line1", "situs_city",
                                                       "situs_zip") if first.get(k)) or None,
        "land_use": first.get("land_use_desc"),
        "values": [{k: r.get(k) for k in ("source_id", "tax_year", "appraised_total",
                                           "assessed_value", "homestead")} | _land_building(r, year)
                   for r in recs],
        "owners": [{"ref": o["ref"], "name": o["raw_name"], "observed_on": o["observed_on"],
                    "owner_type": types.get(o["ref"]),
                    "same_name_key_as_debtor": None if debtor_key is None or not o["raw_name"]
                    else keys.get(str(o["raw_name"])) == debtor_key}
                   for o in sorted(owners.values(), key=lambda o: o["ref"])],
        "tax_delinquency": [t for r in recs for t in r.get("tax_delinquency") or []],
        "documents": sorted(({k: d.get(k) for k in ("source_id", "instrument_uid", "doc_type",
                                                    "doc_type_raw", "recorded_on", "amount",
                                                    "released", "restricted")}
                             for d in docs.values()),
                            key=lambda d: (str(d["recorded_on"]), d["instrument_uid"])),
    }  # fmt: skip


def endings(con: duckdb.DuckDBPyConnection, src: str, uids: list[str],
            cut: date | None = None) -> dict[str, Any]:  # fmt: skip
    """How these judgments ended by the court's own events (judgment_events) on or before `cut`:
    satisfied_on or vacated_on once every one has ended, partial_satisfied_on while only some
    have or a part was paid, ended_undated ('satisfied' or 'vacated') when an ending has no
    date. A judgment renewed or revived on or after its ending has not surely ended: ending_note
    says what the record shows. Every value None when the index has no events for them."""
    out: dict[str, Any] = dict.fromkeys(("satisfied_on", "vacated_on", "partial_satisfied_on",
                                         "ended_undated", "ending_note"))  # fmt: skip
    if not uids or not _has(con, "judgment_events"):
        return out
    got = _rows(con, "SELECT DISTINCT judgment_uid, event, event_date FROM judgment_events "  # noqa: S608
                     f"WHERE source_id = ? AND judgment_uid IN ({', '.join('?' for _ in uids)}) "
                     "ORDER BY event_date, event", [src, *uids])  # fmt: skip
    got = [e for e in got if cut is None or e["event_date"] is None or e["event_date"] <= cut]
    over, part, notes = [], [], []
    for uid in uids:
        mine = [e for e in got if e["judgment_uid"] == uid]
        part += [e["event_date"] for e in mine
                 if e["event"] == "partial_satisfaction" and e["event_date"]]  # fmt: skip
        ends = [e for e in mine if e["event"] in ("satisfied", "vacated")]
        if not ends:
            continue
        end = max(ends, key=lambda e: e["event_date"] or date.min)
        again = [e for e in mine if e["event"] in ("renewed", "revived")
                 and (end["event_date"] is None or e["event_date"] is None
                      or e["event_date"] >= end["event_date"])]  # fmt: skip
        if again or (cut is not None and end["event_date"] is None):
            said = [f"{e['event']} {e['event_date'] or 'with no date'}" for e in [end, *again]]
            notes.append(f"the court shows it {' and '.join(said)}: read the docket")
        else:
            over.append(end)
    if notes:
        out["ending_note"] = "; ".join(dict.fromkeys(notes))
    elif len(over) == len(uids):
        word = "satisfied" if any(e["event"] == "satisfied" for e in over) else "vacated"
        if any(e["event_date"] is None for e in over):
            out["ended_undated"] = word
        else:
            out[f"{word}_on"] = max(e["event_date"] for e in over)
    else:
        out["partial_satisfied_on"] = min(
            [*part, *(e["event_date"] for e in over if e["event_date"])], default=None)  # fmt: skip
    return out


def own_judgments(con: duckdb.DuckDBPyConnection, src: str, case_uid: str,
                  debtor_ref: str | None) -> dict[str, Any] | None:  # fmt: skip
    """The judgments of a court file that name this debtor, when the file holds several that do
    not all name the same people (a state agency files dozens of employers' judgments in one);
    None when the file is one debt to one set of debtors. court_judgments keeps one row per file
    with one amount, so without this each debtor would read as owing it."""
    if debtor_ref is None or not (_has(con, "judgment_ids") and _has(con, "judgment_obligors")):
        return None
    got = _rows(con, """
        SELECT i.judgment_uid, min(i.entered_on) AS entered_on, max(i.principal) AS principal,
               count(DISTINCT i.principal) AS amounts,
               coalesce(list(DISTINCT b.party_id ORDER BY b.party_id)
                        FILTER (WHERE b.party_id IS NOT NULL), []) AS who
        FROM judgment_ids i LEFT JOIN judgment_obligors b
          ON b.source_id = i.source_id AND b.judgment_uid = i.judgment_uid
        WHERE i.source_id = ? AND i.case_uid = ? GROUP BY ALL ORDER BY i.judgment_uid""",
                [src, case_uid])  # fmt: skip
    if len({tuple(j["who"]) for j in got}) < 2:
        return None

    def total(js: list[dict[str, Any]]) -> float | None:
        """Their sum, an amount that repeats counted once: a court may list one debt twice."""
        known = js and all(j["amounts"] == 1 for j in js)
        return float(sum({j["principal"] for j in js})) if known else None

    mine = [j for j in got if debtor_ref.removeprefix(f"{src}:") in j["who"]]
    others = sorted({w for j in mine for w in j["who"]})
    days = [j["entered_on"] for j in mine]
    return {
        "judgments_in_file": len(got),
        "debtors_in_file": len({w for j in got for w in j["who"]}),
        "judgments_naming_nobody": sum(not j["who"] for j in got),
        "judgment_uids": [j["judgment_uid"] for j in mine],
        "debtor_refs": sorted({f"{src}:{w}" for w in others} | {debtor_ref}),
        "amount": total(mine),
        "amounts": sorted({float(j["principal"]) for j in mine if j["principal"] is not None},
                          reverse=True),
        # judgments left out of the amount because it repeats another's exactly
        "repeats": len(mine) - len({j["principal"] for j in mine})
        if all(j["amounts"] == 1 for j in mine) else 0,
        "entered_on": min(days) if days and None not in days else None,
        # a co-debtor on only some of them, with the amount of those (None: not stated)
        "on_part": {f"{src}:{w}": total([j for j in mine if w in j["who"]])
                    for w in others if any(w not in j["who"] for j in mine)},
    }  # fmt: skip


def _only_own(rows: list[dict[str, Any]], own: dict[str, Any], ended: dict[str, Any],
              cut: date | None) -> list[dict[str, Any]]:  # fmt: skip
    """The rows of the debtors this debtor's own judgments name, with those judgments' amount,
    date and ending in place of the file's. The file's list of debts ahead was cut at its first
    judgment's date: for a later judgment it may miss some, so it is not used (ahead_unknown)."""
    over: dict[str, Any] = {**ended, "amount": own["amount"], "recorded_on": own["entered_on"],
                            "satisfaction_text": None, "partial_satisfaction_text": None,
                            "age_days": None}  # fmt: skip
    file = rows[0]
    if not any(ended.values()) or ended["partial_satisfied_on"]:
        for k, word in (("satisfied_on", "satisfaction"), ("vacated_on", "vacatur"),
                        ("partial_satisfied_on", "partial satisfaction")):  # fmt: skip
            text = str(file.get("satisfaction_text" if k == "satisfied_on" else
                                "partial_satisfaction_text") or "")  # fmt: skip
            on = file.get(k)
            if on and (cut is None or on <= cut) and not text.startswith("judgment_event"):
                over["ending_note"] = (f"a {word} is on the docket of the court file, {on}; it is "
                                       "not known whose judgment it is for")  # fmt: skip
                break
    out = []
    for r in rows:
        if r["debtor_ref"] not in own["debtor_refs"]:
            continue
        r = {**r, **over}
        if own["entered_on"] is None or own["entered_on"] != file["recorded_on"]:
            r.update(NOT_AHEAD, ahead_unknown="the court file's list of debts ahead stops at its "
                     "first judgment, and this one is later or has no date")  # fmt: skip
        elif r.get("equity_behind_lien") is not None and own["amount"] is not None:
            r["recoverable"] = max(min(own["amount"], r["equity_behind_lien"]), 0.0)
        else:
            r["recoverable"] = None
        if r.get("obligors"):
            r["obligors"] = [o for o in r["obligors"] if o["ref"] in own["debtor_refs"]]
            r["obligor_count"] = len(r["obligors"])
        out.append(r)
    return out


# What a row says of the debts ahead when they cannot be told.
NOT_AHEAD: dict[str, Any] = {"senior_items": [], "senior_known": None, "senior_unknown": None,
                             "equity_behind_lien": None, "recoverable": None}  # fmt: skip


def _row_then(con: duckdb.DuckDBPyConnection, r: dict[str, Any], cut: date) -> dict[str, Any]:
    """A row on a past date: the parcel's value then, and no figure for the debts ahead when one
    open on that date was released since, or the value has changed (the rows hold today's)."""
    from equity.forensic import priority_stack

    then, now = (priority_stack(con, r["parcel_uid"], None, d) for d in (cut, None))
    closed = {d["instrument_uid"] for d in now["encumbrances"] if d["released"]}
    on = r.get("recorded_on")
    since = [d for d in then["encumbrances"] if not d["released"] and d["instrument_uid"] in closed
             and (on is None or d["recorded_on"] is None or d["recorded_on"] <= on)]  # fmt: skip
    if not since and then["value"] == r.get("parcel_value"):
        return r
    return {**r, **NOT_AHEAD, "parcel_value": then["value"], "value_basis": then["value_basis"],
            "value_tax_year": then["value_tax_year"], "ahead_unknown":
            "a debt open on that date was released since, or the value has changed"}  # fmt: skip


MANY = 100  # mortgages below which the earliest dates say nothing about when the records start
EARLIEST_SKIPPED = 4  # the earliest records passed over: a misdated few must not set the start

NUMBERS_DIFFER = ("the county's land records and its property roll number parcels differently, "
                  "so most of its deeds and mortgages do not reach a parcel here")  # fmt: skip
ROLL_NOT_LOADED = "the county's property roll is not loaded, so its parcel numbers can't be checked"


def land_reach(con: duckdb.DuckDBPyConnection, fips: str) -> dict[str, Any]:
    """Whether the county's recorded mortgages can be found from a parcel of its roll. `why`: the
    reason they can't, or None (a recorder can write 05-040-061-000-0000 for the roll's
    05-040-061: then finding no document on a parcel says nothing). `start`: the day the loaded
    mortgages start, None with too few to tell. `missed`: the share of the parcel numbers they
    name that is not on the roll, None with too few."""
    got = _rows(con, """
        WITH m AS (
            SELECT DISTINCT i.source_id, i.instrument_uid, i.recorded_on, x.parcel_uid
            FROM instrument_parcels x JOIN instruments i USING (source_id, instrument_uid)
            WHERE left(x.parcel_uid, 5) = $1 AND i.doc_type IN ('MORTGAGE', 'DEED_OF_TRUST')
        ), docs AS (
            SELECT DISTINCT source_id, instrument_uid, recorded_on FROM m
            WHERE recorded_on IS NOT NULL
        ), roll AS (
            SELECT DISTINCT parcel_uid FROM parcels WHERE left(parcel_uid, 5) = $1)
        SELECT l.source_id, count(*) AS lots, count(roll.parcel_uid) AS found,
               (SELECT count(*) FROM roll) AS roll, (SELECT count(*) FROM docs) AS docs,
               (SELECT recorded_on FROM docs ORDER BY recorded_on, source_id, instrument_uid LIMIT 1
                OFFSET (SELECT greatest($2, count(*) // 1000) FROM docs)) AS start
        FROM (SELECT DISTINCT source_id, parcel_uid FROM m) l LEFT JOIN roll USING (parcel_uid)
        GROUP BY l.source_id ORDER BY l.source_id""", [fips, EARLIEST_SKIPPED])  # fmt: skip
    if not got:
        return {"why": None, "start": None, "missed": None}
    lots, found = sum(r["lots"] for r in got), sum(r["found"] for r in got)
    apart = [r for r in got if r["found"] < JOINED_SHARE * r["lots"]
             and r["lots"] >= SMALL_SHARE * lots]  # fmt: skip
    why = ROLL_NOT_LOADED if not got[0]["roll"] else NUMBERS_DIFFER if apart else None
    many = got[0]["docs"] >= MANY
    return {"why": why, "start": got[0]["start"] if many else None,
            "missed": 1 - found / lots if lots >= MANY else None}  # fmt: skip


def _only_if_reached(con: duckdb.DuckDBPyConnection,
                     rows: list[dict[str, Any]]) -> list[dict[str, Any]]:  # fmt: skip
    """The rows, with nothing said of the debts ahead or the deeds out (land_why gives the
    reason) where the county's land records do not reach its parcels, or start only after the
    judgment (land_reach). A debt found all the same stays listed."""
    known: dict[str, dict[str, Any]] = {}
    out = []
    for r in rows:
        fips = str(r.get("parcel_uid") or "")[:5]
        if fips and r.get("mortgages_recorded"):
            if fips not in known:
                known[fips] = land_reach(con, fips)
            why, start, dated = known[fips]["why"], known[fips]["start"], r.get("recorded_on")
            if why is None and start and dated and start >= dated:
                why = (f"the county's loaded land records start {start}, after the judgment, so "
                       "nothing recorded before it would show")  # fmt: skip
            if why:
                r = _cant_tell(r, why)
        out.append(r)
    return out


def _cant_tell(r: dict[str, Any], why: str) -> dict[str, Any]:
    return {**r, "mortgages_recorded": False, "senior_known": None, "senior_unknown": None,
            "equity_behind_lien": None, "recoverable": None, "deeds_after_debt": None,
            "land_why": why}  # fmt: skip


def without_unjoined(con: duckdb.DuckDBPyConnection,
                     rows: list[dict[str, Any]]) -> list[dict[str, Any]]:  # fmt: skip
    """A list of judgments as _only_if_reached gives one, by the stored unjoined_recorders (a
    lookup, where land_reach counts a whole county)."""
    if not _has(con, "unjoined_recorders"):
        return rows
    bad = {r[0] for r in con.execute("SELECT fips FROM unjoined_recorders").fetchall()}
    return [_cant_tell(r, NUMBERS_DIFFER) if str(r.get("parcel_uid") or "")[:5] in bad else r
            for r in rows]  # fmt: skip


def _court_rows(con: duckdb.DuckDBPyConnection, rows: list[dict[str, Any]], case_uid: str,
                cut: date | None
                ) -> tuple[list[dict[str, Any]], dict[str, Any] | None]:  # fmt: skip
    """A court file's rows as of `cut`, for the first row's debtor (own_judgments), with the
    endings the court's events give; and own_judgments' answer."""
    src = str(rows[0]["source_id"])
    own = own_judgments(con, src, case_uid, rows[0].get("debtor_ref"))
    if own is not None:
        return _only_own(rows, own, endings(con, src, own["judgment_uids"], cut), cut), own
    uids = ([str(r["judgment_uid"]) for r in _rows(
        con, "SELECT DISTINCT judgment_uid FROM judgment_ids WHERE source_id = ? AND case_uid = ? "
             "ORDER BY 1", [src, case_uid])] if _has(con, "judgment_ids") else [])  # fmt: skip
    ended = endings(con, src, uids, cut)
    over = {k: v for k, v in ended.items() if v is not None}
    for k in ("satisfied_on", "vacated_on", "partial_satisfied_on"):  # the file's own reading
        on = rows[0].get(k)
        if on and (ended["ending_note"] or (cut is not None and on > cut)):
            over.setdefault(k, None)
    return [{**r, **over} for r in rows], None


def judgment_sheet(con: duckdb.DuckDBPyConnection, ref: str, as_of: date | None = None,
                   config_dir: Path | None = None, debtor_ref: str | None = None
                   ) -> dict[str, Any] | None:  # fmt: skip
    """The collectability sheet for one judgment_ref (judgments_ranked), or None when there
    is no such judgment (or it is a restricted kind). Raises LookupError without the table.
    A court file holding judgments against different people gives the sheet of one debtor's own
    (own_judgments): `debtor_ref`, else the first one listed; record["file"] says so."""
    src = judgments_from(con)
    rows = _rows(con, f"SELECT * FROM {src} WHERE judgment_ref = ?"  # noqa: S608
                      f"{not_restricted('source_id')} ORDER BY parcel_uid", [ref])  # fmt: skip
    if debtor_ref is not None:  # that debtor's rows first: the sheet reads its facts off them
        rows.sort(key=lambda r: r.get("debtor_ref") != debtor_ref)
        rows = rows if rows and rows[0].get("debtor_ref") == debtor_ref else []
    if not rows:
        return None
    past = as_of is not None and as_of < datetime.now(UTC).date()
    own = None
    if rows[0].get("doc_type") == "COURT_JUDGMENT":
        rows, own = _court_rows(con, rows, ref.split(":", 1)[-1], as_of if past else None)
    rows = _only_if_reached(con, rows)
    if past and as_of is not None:  # the rows hold today's debts and values
        rows = [_row_then(con, r, as_of) if r.get("parcel_uid") else r for r in rows]
    j = rows[0]
    cut, as_of = as_of, as_of or datetime.now(UTC).date()
    record = {k: j.get(k) for k in (
        "judgment_ref", "state", "source_id", "debt_kind", "doc_type", "doc_type_raw",
        "recorded_on", "age_days", "amount", "creditors", "creditor_type", "debtor_ref",
        "debtor_name", "name_key", "name_records_in_state", "grade", "grade_rule", "lead_id",
        "owner_refs")}  # fmt: skip
    record["amount_note"] = "the amount the source states as owed at its last extract"
    for k in (
        "court_id",
        "case_number",
        "case_type",
        "nature_of_suit",
        "case_status",
        "amount_basis",
        "satisfied_on",
        "satisfaction_text",
        "partial_satisfied_on",
        "partial_satisfaction_text",
        "vacated_on",
        "obligor_count",
        "obligors",
        "ended_undated",
        "ending_note",
    ):
        if k in j:
            record[k] = j[k]
    if own is not None:
        record["file"] = own
    if len({r.get("debtor_ref") for r in rows}) > 1:  # whose parcel each is, and how matched
        record["parcel_debtors"] = {
            r["parcel_uid"]: {k: r.get(k) for k in ("debtor_ref", "debtor_name", "grade",
                                                    "grade_rule")}
            for r in reversed(rows) if r.get("parcel_uid")}  # fmt: skip
    money = [{k: r.get(k) for k in ("parcel_uid", "parcel_value", "value_basis",
                                    "value_tax_year", "mortgages_recorded", "senior_items",
                                    "senior_known", "senior_unknown", "equity_behind_lien",
                                    "recoverable")} for r in rows]  # fmt: skip
    for m, r in zip(money, rows, strict=True):
        m.update({k: r[k] for k in ("ahead_unknown", "land_why") if r.get(k)})
    flags = {k: j.get(k) for k in (
        "homestead", "homestead_any", "owner_occupied_any", "deeds_after_debt", "last_deed_on",
        "matcher_bankruptcy", "same_name_bankruptcies", "deceased_flag", "owned_parcels",
        "gate_eligible", "gate_blocks")}  # fmt: skip
    if j.get("gate_eligible") is None:
        flags["gate_note"] = "the action gate has not been run for this row (no matcher gate)"
    sheet: dict[str, Any] = {
        "as_of": as_of,
        "record": record,
        "clock": clock(j["state"], j["recorded_on"], as_of, config_dir),
        "state_law": state_law(j["state"], config_dir),
        "property": [
            _property(con, r["parcel_uid"], j.get("name_key"), j["state"], as_of.year)
            for r in rows
            if r.get("parcel_uid")
        ],
        "money": money,
        "flags": flags,
    }
    sheet["unknown"] = unknowns(sheet)
    from equity.collect_grade import add_collect_grade
    from equity.search import add_clock

    graded = add_collect_grade(con, add_clock([dict(r) for r in rows], as_of), as_of=cut)
    best = min(graded, key=lambda r: "ABCDF".index(r["collect_grade"]))
    sheet["collect"] = {
        "grade": best["collect_grade"],
        "rubric": best["collect_rubric"],
        "parcel_uid": best.get("parcel_uid"),
        "checks": best["collect_checks"],
    }
    bk = next(c for c in best["collect_checks"] if c["check"] == "bankruptcy")
    if bk["status"] == "unknown" and not flags["same_name_bankruptcies"]:
        sheet["unknown"].append(bk["fact"])  # a count of 0 is not "none"
    return sheet


def why_no_sheet(con: duckdb.DuckDBPyConnection, ref: str) -> str:
    """Why judgment_sheet has nothing for a ref that is in the index, or "" for one that is
    not: the judgments table holds open judgments of debtors who may own a parcel."""
    from equity.search import OWING_ROLES, _doc_table, _has, _in, released_docs

    if restricted_ref(ref):  # a kind kept out of searches: not even that it is on file
        return ""
    src, _, uid = ref.partition(":")
    doc = con.execute("SELECT doc_type, doc_type_raw FROM instruments "
                      "WHERE source_id = ? AND instrument_uid = ?",
                      [src, uid]).fetchone()  # fmt: skip
    if doc is None:
        case = con.execute("SELECT status FROM cases WHERE source_id = ? AND case_uid = ?",
                           [src, uid]).fetchone()  # fmt: skip
        return "" if case is None else (
            f"{ref} is a court case (status {case[0] or 'not given'}) with no judgment matched "
            "to an owner of a parcel: `show` its parties for the case itself")  # fmt: skip
    if str(doc[0]) not in ("JUDGMENT_LIEN", "ABSTRACT_OF_JUDGMENT"):
        return f"{ref} is a {doc[0]}, not a judgment"
    if (src, uid) in released_docs(con, [uid]) or str(doc[1] or "").endswith("(satisfied)"):
        return f"{ref} was released: a recorded release or satisfaction points at it"
    table = _doc_table(con)
    sql = (f"SELECT source_id, party_id FROM {table} WHERE instrument_uid = ? "  # noqa: S608
           f"AND role IN {_in(OWING_ROLES)}")  # fmt: skip
    owing = {f"{src}:{p['party_id']}" for p in _rows(con, sql, [uid]) if p["source_id"] == src}
    leads = _rows(con, "SELECT lead_id, grade, grade_rule FROM leads "
                       "WHERE list_has_any(debtor_refs, ?::VARCHAR[]) ORDER BY lead_id",
                  [sorted(owing)]) if owing and _has(con, "leads") else []  # fmt: skip
    if leads:
        why = "; ".join(f"lead {x['lead_id']}: grade {x['grade']}, {x['grade_rule']}"
                        for x in leads)  # fmt: skip
        return (f"{ref} is an open judgment. A parcel is owned under its debtor's name, but the "
                f"match is too weak for a collection sheet ({why}): see `facts`")  # fmt: skip
    return (f"{ref} is an open judgment, and no parcel is owned under its debtor's name in the "
            "loaded records, so it has no collection sheet: `show` its parties for the "
            "record")  # fmt: skip


def unknowns(sheet: dict[str, Any]) -> list[str]:
    """The inputs the sheet could not fill, named so they are not read as 'none found'."""
    out = []
    c, law = sheet["clock"], sheet["state_law"]
    if not c["confirmed"]:
        out.append(f"no confirmed enforcement rule for {c['state']} (config/sol.yaml)")
    elif c["lien_until"] is None:
        out.append(f"lien length for {c['state']} not confirmed (config/sol.yaml lien_years)")
    if not law["rules"]:
        out.append(f"no drafted rule detail for {c['state']} (state_rules_proposed.yaml)")
    if law["homestead"] is None:
        out.append(f"no proposed homestead exemption for {c['state']}")
    elif not law["homestead"].get("verified"):
        out.append("homestead exemption is proposed research, not verified")
    for m in sheet["money"]:
        if m["equity_behind_lien"] is None:
            why = ("no parcel" if not m["parcel_uid"]
                   else m["land_why"] if m.get("land_why")
                   else "the county's mortgages are not loaded" if not m["mortgages_recorded"]
                   else "no value of the parcel" if m["parcel_value"] is None
                   else "an item ahead of it states no amount")  # fmt: skip
            out.append(f"equity behind the lien on {m['parcel_uid'] or 'no parcel'}: {why}")
        if m["parcel_uid"] and m["value_tax_year"] is None:
            out.append(f"tax year of the value of {m['parcel_uid']}")
    if not sheet["property"]:
        out.append("no parcel tied to this judgment")
    for p in sheet["property"]:
        if not p["owners"]:
            out.append(f"owners of {p['parcel_uid']}")
        elif not any(o["same_name_key_as_debtor"] for o in p["owners"]):
            out.append(
                f"no owner of {p['parcel_uid']} has the debtor's name key "
                "(the record names the parcel; ownership is not shown by name)"
            )
    f = sheet["flags"]
    if f.get("gate_eligible") is None:
        out.append("action gate (licensing, identifiers) not run")
    if f.get("matcher_bankruptcy") is None:
        out.append("bankruptcy check by the matcher not run (same-name count only)")
    if sheet["record"].get("amount") is None:
        out.append("amount of the judgment")
    if not sheet["record"].get("creditors"):
        out.append("creditor name")
    out.append("payment or vacatur after the source's last extract (re-pull before acting)")
    return out


def print_sheet(s: dict[str, Any]) -> None:  # pragma: no cover - CLI output
    def money(x: Any) -> str:
        return "unknown" if x is None else f"${x:,.0f}"

    r, c, law, f = s["record"], s["clock"], s["state_law"], s["flags"]
    print(f"{r['debtor_name']}  [{r['state']}]  {r['judgment_ref']}  (as of {s['as_of']})")
    print(f"  record   {r['doc_type_raw'] or r['doc_type']} {r['recorded_on']}, "
          f"{money(r['amount'])} owed per source; creditor "
          f"{', '.join(r['creditors'] or ['unknown'])} ({r['creditor_type']}); "
          f"grade {r['grade']} {r['grade_rule']}; {r['name_records_in_state']} records "
          f"with this name in {r['state']}")  # fmt: skip
    if c["confirmed"]:
        print(f"  clock    enforce until {c['enforce_until'] or '?'} "
              f"({c['enforce_days_left']} days); lien until {c['lien_until'] or '?'} "
              f"({c['lien_days_left'] if c['lien_days_left'] is not None else '?'} days); "
              f"renewable {c['renewable']}; {c['statute']}")  # fmt: skip
        print(f"           confirmed: {c['confirmed_by']}")
    else:
        print(f"  clock    no confirmed rule for {r['state']}")
    h = law["homestead"]
    if h:
        print(
            f"  homestd  {h['homestead_vs_judgment_creditor']} ({h['statute']}; "
            f"verified {h['verified']}); declaration required {h['declaration_required']}"
        )
    for k, v in law["rules"].items():
        if v["value"] is not None:
            print(f"  law      {k}: {v['value']} [{v['cite']}; {v['confidence']}; draft]")
    for p, m in zip(s["property"], [m for m in s["money"] if m["parcel_uid"]], strict=False):
        print(f"  parcel   {p['parcel_uid']} {p['county'] or ''}: {p['situs'] or '?'}; "
              f"{p['land_use'] or 'land use ?'}")  # fmt: skip
        print(f"           value {money(m['parcel_value'])} {m['value_basis'] or ''} "
              f"{m['value_tax_year'] or ''}; senior {money(m['senior_known'])} "
              f"({len(m['senior_items'] or [])} items); equity behind lien "
              f"{money(m['equity_behind_lien'])}; "
              f"recoverable {money(m['recoverable'])}")  # fmt: skip
        for o in p["owners"]:
            print(
                f"           owner {o['name']} ({o['owner_type'] or 'type ?'}) "
                f"same name as debtor: {o['same_name_key_as_debtor']}  {o['ref']}"
            )
        open_docs = [d for d in p["documents"] if not d["released"]]
        print(
            f"           {len(p['documents'])} documents on the parcel, {len(open_docs)} "
            f"not released; {len(p['tax_delinquency'])} tax delinquency listings"
        )
    print(f"  flags    homestead {f['homestead']}, owner-occupied {f['owner_occupied_any']}, "
          f"deeds after debt {f['deeds_after_debt']}, same-name bankruptcies "
          f"{f['same_name_bankruptcies']}, deceased {f['deceased_flag']}, gate "
          f"{f['gate_eligible']}")  # fmt: skip
    print("  unknown  " + "\n           ".join(s["unknown"]))
    col = s.get("collect")
    if col:
        draft = " DRAFT" if col["rubric"] != "approved" else ""
        print(f"  collect  grade {col['grade']}{draft} (config/collect_grade.yaml), "
              f"best parcel {col['parcel_uid'] or '-'}")  # fmt: skip
        for c in col["checks"]:
            print(f"           {c['status']:<8} {c['check']:<15} {c['fact']}")
