"""Docket facts for intake rows that a statistics file names (fix: build from dockets).

An FJC Integrated Database row is a lead to pull a docket for, not a judgment (Trey's review
of the first intake sheet). `equity.docket_pull` writes what CourtListener holds of each such
docket to <folder>/dockets/<court>_<office>_<core>.json; this reads those files and, for a row
whose docket holds an entry whose text says it is a judgment, fills the row from the docket:

    docket_url, case_filed_on   the docket's CourtListener page and filing date
    documents_pulled            which entries CourtListener holds (it rarely holds all)
    debtor_names                the docket's defendants, when its parties are held (the IDB
                                cuts names at about 30 characters); the IDB names go to notes
    amount, amount_source       the dollar amounts the judgment entries' text states, each with
                                where it was read; amount is filled only when exactly one
                                distinct amount is stated (none is chosen from several)
    satisfaction(_date)         "satisfied" when an entry whose text says the judgment was
                                satisfied is dated on or after the latest judgment entry
                                (`paid`); an earlier one (of an earlier judgment), a partial
                                one or a motion for one is a note and a flag. None held stays
                                blank, never "unsatisfied"
    assignments                 entries whose text says assignment or substitution
    holder_of_record            the filer of the latest entry stating the judgment was assigned
                                or its creditor substituted, when a docket party filed it and
                                the docket types that party as a holder (`holder`); blank
                                otherwise, never the original creditor
    attorney_names             the plaintiff's attorneys of record, when the parties are held
    execution_status,           writ, garnishment, registration and post-judgment discovery
    last_enforcement_on         entries, and the latest one's date
    last_docket_entry_on        CourtListener's date of the docket's last filing
    lead_flags                  docket_pulled; docket_bankruptcy_entry when an entry says so;
                                counterclaim when a party counter- or cross-claims (the
                                judgment may be for the defendant)

A row whose docket was pulled but holds no judgment entry keeps the statistics_only reason,
with a note and the flag docket_no_judgment (docket_none_held when CourtListener holds no
entries or no such docket). Every pulled docket's full party names are screened again (the
IDB cuts them), and a docket whose entries say a class action was settled is screened out as
class_settlement; one satisfied on or after its latest judgment entry is screened out as
satisfied_after_judgment. Rows still statistics_only go to the docket queue, ranked by the buy
box, for `equity.docket_pull pull --intake <queue>` to work through at the account's pace.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from equity import docket_pull

DOCKETS = docket_pull.OUT


def load_facts(folder: Path = DOCKETS) -> dict[str, dict[str, Any]]:
    """Docket facts by target key (court_office_core), as equity.docket_pull wrote them."""
    out: dict[str, dict[str, Any]] = {}
    for path in sorted((folder / "dockets").glob("*.json")):
        facts = json.loads(path.read_text(encoding="utf-8"))
        out[path.stem] = facts
    return out


def facts_for(
    row: Mapping[str, Any], dockets: Mapping[str, dict[str, Any]]
) -> dict[str, Any] | None:
    t = docket_pull.parse_ref(str(row.get("claim_uid") or ""))
    return dockets.get(t.key) if t is not None else None


def federal_state(row: Mapping[str, Any]) -> str | None:
    """A federal district court id starts with its state's postal code (flmd -> FL)."""
    t = docket_pull.parse_ref(str(row.get("claim_uid") or ""))
    return t.court[:2].upper() if t is not None else None


def _events(facts: Mapping[str, Any], *kinds: str) -> list[dict[str, Any]]:
    return [e for e in facts.get("events") or [] if e["kind"] in kinds]


def _cite(e: Mapping[str, Any]) -> str:
    return f"#{e['entry'] or '?'} {e['date']}"


def has_judgment(facts: Mapping[str, Any] | None) -> bool:
    return bool(facts and facts.get("status") == "found" and _events(facts, "judgment"))


def _norm(text: str) -> str:
    """Upper case, every run of characters other than letters and digits one space."""
    return " ".join(re.sub(r"[^A-Z0-9]+", " ", text.upper()).split())


def filers(entry: Mapping[str, Any], parties: list[Mapping[str, Any]],
           extra_types: tuple[str, ...] = ()) -> list[Mapping[str, Any]]:  # fmt: skip
    """The docket parties whose name follows "by" in the entry's text (CM/ECF's filer), with
    one of the party's own types or `extra_types` allowed between them. A name contained in
    another matched name is dropped (the longer one is the filer)."""
    text = _norm(str(entry.get("text") or ""))
    found = []
    for p in parties:
        name = _norm(str(p.get("name") or ""))
        if not name:
            continue
        roles = {_norm(x) for x in (*(p.get("types") or []), *extra_types)} - {""}
        alt = "|".join(re.escape(r) for r in sorted(roles, key=len, reverse=True))
        role = f"(?:THE )?(?:(?:{alt}) )?" if alt else "(?:THE )?"
        if re.search(rf"(?<![A-Z0-9])BY {role}{re.escape(name)}(?![A-Z0-9])", text):
            found.append((name, p))
    names = [n for n, _ in found]
    return [p for n, p in found if not any(n != m and n in m for m in names)]


def holder(
    facts: Mapping[str, Any], cfg: docket_pull.Config | None = None
) -> tuple[list[str], dict[str, Any] | None, list[str]]:
    """(holder names, the entry that names them, their docket types) from a pulled docket:
    the filer of the latest entry whose text states an assignment of the judgment or a
    substitution of the judgment creditor, among the entries a docket party filed
    (config/courtlistener.yaml `holder`). The filer is the holder only when the docket gives
    it one of the holder filer types; otherwise (the original creditor filing that it sold
    the judgment) the names are empty, never the creditor."""
    cfg = cfg or docket_pull.load()
    parties = list(facts.get("parties") or [])
    filed = []
    for e in _events(facts, "assignment"):
        text = str(e.get("text") or "")
        if not cfg.holder_statement.search(text) or cfg.holder_not.search(text):
            continue
        by = filers(e, parties, cfg.holder_types)
        if by:
            filed.append((str(e.get("date") or ""), int(e.get("entry") or 0), e, by))
    if not filed:
        return [], None, []
    _, _, entry, by = max(filed, key=lambda x: (x[0], x[1]))
    allowed = {_norm(t) for t in cfg.holder_types}
    held = [p for p in by if any(_norm(t) in allowed for t in p.get("types") or [])]
    types = sorted({t for p in held for t in p.get("types") or [] if _norm(t) in allowed})
    return [str(p["name"]) for p in held], entry, types


def _role(facts: Mapping[str, Any], role: str) -> list[str]:
    """Parties whose own role is `role` ("Defendant", not "Counter Defendant")."""
    return [
        str(p["name"])
        for p in facts.get("parties") or []
        if p.get("name") and any(t.strip().lower() == role for t in p.get("types") or [])
    ]


def defendants(facts: Mapping[str, Any]) -> list[str]:
    return _role(facts, "defendant")


def plaintiffs(facts: Mapping[str, Any]) -> list[str]:
    return _role(facts, "plaintiff")


def counterclaim(facts: Mapping[str, Any]) -> bool:
    """A party is a counter or cross claimant: a judgment may be for the defendant."""
    return any(
        re.match(r"(counter|cross)[ -]?claimant", t.strip(), re.I)
        for p in facts.get("parties") or []
        for t in p.get("types") or []
    )


def sides(facts: Mapping[str, Any]) -> tuple[list[str], list[str]]:
    """(defendants, plaintiffs) by the docket's full names: its parties where held, else the
    two sides of its case name ("A v. B"); empty where neither is held."""
    debtors, creditors = defendants(facts), plaintiffs(facts)
    name = str(facts.get("case_name_full") or facts.get("case_name") or "")
    left, sep, right = name.partition(" v. ")
    if sep:
        debtors = debtors or [right.strip()]
        creditors = creditors or [left.strip()]
    return debtors, creditors


def class_settlement(facts: Mapping[str, Any] | None) -> list[dict[str, Any]]:
    """Entries whose text says a class action was settled (docket_pull kind class_settlement)."""
    return _events(facts, "class_settlement") if facts else []


def paid(facts: Mapping[str, Any] | None) -> list[dict[str, Any]]:
    """Satisfaction entries dated on or after the docket's latest judgment entry: the judgment
    the row is for was satisfied. None when no judgment entry is dated."""
    if not facts:
        return []
    dates = [str(e["date"]) for e in _events(facts, "judgment") if e.get("date")]
    if not dates:
        return []
    last = max(dates)
    return [e for e in _events(facts, "satisfaction") if e.get("date") and str(e["date"]) >= last]


def unpaid_satisfactions(facts: Mapping[str, Any] | None) -> list[dict[str, Any]]:
    """Entries that speak of satisfaction without showing this judgment paid: a satisfaction
    before the latest judgment entry (or undated), a partial one, a motion for one."""
    if not facts:
        return []
    done = {id(e) for e in paid(facts)}
    return [
        e
        for e in _events(facts, "satisfaction", "partial_satisfaction", "satisfaction_motion")
        if id(e) not in done
    ]


def merge(row: dict[str, Any], facts: Mapping[str, Any]) -> None:
    """Fill a statistics-file row from its docket's facts (see the module docstring)."""
    notes: list[str] = [f"docket {facts.get('docket_number')} ({facts.get('url')})"]
    row["docket_url"] = facts.get("url")
    row["case_filed_on"] = facts.get("date_filed")
    held = facts.get("entries_held") or 0
    row["documents_pulled"] = (
        f"CourtListener docket: {held} entries held ({facts.get('entry_numbers_held') or 'none'})"
    )
    row["last_docket_entry_on"] = facts.get("date_last_filing")
    names = defendants(facts)
    if names:
        notes.append(f"FJC names {row.get('debtor_names')}")
        row["debtor_names"] = "; ".join(names)
    stated = facts.get("amounts_stated") or []
    distinct = {a["amount"].replace(" ", "") for a in stated}
    if stated:
        where = "; ".join(f"{a['amount']} ({a['where']})" for a in stated)
        row["amount_source"] = f"docket judgment text states: {where}"
    else:
        row["amount_source"] = "docket: no amount in the judgment entries held; read the judgment"
    if len(distinct) == 1:
        row["amount"] = float(distinct.pop().lstrip("$").replace(",", ""))
    judgments = _events(facts, "judgment")
    notes.append("judgment entries " + "; ".join(_cite(e) for e in judgments))
    sat = paid(facts)
    if sat:
        row["satisfaction"] = "satisfied"
        row["satisfaction_date"] = sat[-1]["date"]
    other = unpaid_satisfactions(facts)
    if other:
        notes.append("satisfaction entries that do not show this judgment paid " + "; ".join(
            f"{e['kind']} {_cite(e)}" for e in other))  # fmt: skip
    moved = _events(facts, "assignment")
    if moved:
        text = "; ".join(f"{_cite(e)} {e['text'][:120]} (docket entry)" for e in moved)
        row["assignments"] = "; ".join(x for x in (row.get("assignments"), text) if x)
    held, by_entry, types = holder(facts)
    if held and not row.get("holder_of_record"):
        row["holder_of_record"] = "; ".join(held)
        notes.append(
            f"holder of record: filer of docket entry {_cite(by_entry or {})}, a docket party "
            f"typed {', '.join(types)}"
        )
    lawyers = [
        a["name"]
        for p in facts.get("parties") or []
        if any(t.strip().lower() == "plaintiff" for t in p.get("types") or [])
        for a in p.get("attorneys") or []
        if a.get("name")
    ]
    if lawyers and not row.get("attorney_names"):
        row["attorney_names"] = "; ".join(dict.fromkeys(lawyers))
    active = _events(facts, "execution", "registration", "post_judgment_discovery")
    if active:
        row["execution_status"] = "; ".join(f"{e['kind']} {_cite(e)}" for e in active)
        row["last_enforcement_on"] = max(str(e["date"]) for e in active if e.get("date"))
    flags = ["docket_pulled"]
    if _events(facts, "bankruptcy"):
        flags.append("docket_bankruptcy_entry")
    if counterclaim(facts):
        flags.append("counterclaim")  # check which side the judgment is for
    row["lead_flags"] = "; ".join(
        sorted({*str(row.get("lead_flags") or "").split("; "), *flags} - {""})
    )
    row["notes"] = "; ".join(x for x in (str(row.get("notes") or ""), *notes) if x)
