"""Deal pipeline: a judgment lead's way from search hit to collection, one private file per
deal, the stages and their checks in config/deal_stages.yaml.

    uv run python -m equity.deals new <judgment_ref> [--id ID]   # a deal prefilled from the index
    uv run python -m equity.deals set <id> <fact> <value> --source S [--note N]
    uv run python -m equity.deals decide <id> <key> <value> --by NAME   # owner decisions
    uv run python -m equity.deals deadline <id> <key> <YYYY-MM-DD> --source S
    uv run python -m equity.deals check <id>       # the current stage's checks
    uv run python -m equity.deals advance <id>     # moves on only when every check passes
    uv run python -m equity.deals board            # every deal by stage
    uv run python -m equity.deals next [--days N]  # deadlines and open actions
    uv run python -m equity.deals show <id>        # the deal file as a dossier
    uv run python -m equity.deals pacer [--out F]  # what to pull from PACER, soonest first
    uv run python -m equity.deals drop <id> --reason R --by NAME   # off the board, kept on file
    uv run python -m equity.deals lien <id> <key> --kind K --amount A --source S [--released]
                                     [--junior] [--basis payoff] [--recorded-on D] [--note N]
    uv run python -m equity.deals liens <id> --from-index [--our-lien UID]  # the parcel's stack
    uv run python -m equity.deals equity <id>      # net equity, computed, with what's missing
    uv run python -m equity.deals packet <id|all> [--out-dir D]   # one page for the go/no-go
    uv run python -m equity.deals reopen <id> --by NAME            # back on the board

A deal file (data/private/deals/<id>.yaml, git-ignored: it names debtors) holds facts, each
with its value, source and date; owner decisions, each with who made it; deadlines; and a log.
Nothing here decides anything: a check compares a recorded fact with the stage's rule and
answers pass, fail or blocked (the fact, decision or setting it needs is missing). Facts from
the index are recorded with source index:<ref>; a fact needs a source to be recorded at all.
"""

from __future__ import annotations

import argparse
import re
import sys
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import yaml

from equity.config import CONFIG_DIR, _load

DEALS = Path("data") / "private" / "deals"
DEFAULT_DB = Path("data") / "search_index.duckdb"
LICENSED = ("licensed", "not_required")
_ID = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")


def workflow(config_dir: Path | None = None) -> dict[str, Any]:
    return _load("deal_stages.yaml", config_dir)


def gate_rules(config_dir: Path | None = None) -> dict[str, Any]:
    return _load("action_gate.yaml", config_dir)


def _today() -> date:
    return datetime.now(UTC).date()


def _now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def stage_ids(wf: dict[str, Any]) -> list[str]:
    return [str(s["id"]) for s in wf["stages"]]


def stage(wf: dict[str, Any], sid: str) -> dict[str, Any]:
    for s in wf["stages"]:
        if s["id"] == sid:
            return dict(s)
    raise KeyError(f"no stage {sid} in deal_stages.yaml")


# ---- deal files -------------------------------------------------------------------------


def path_of(deal_id: str, root: Path = DEALS) -> Path:
    if not _ID.match(deal_id):
        raise ValueError(f"deal id {deal_id!r}: lowercase letters, digits and hyphens only")
    return root / f"{deal_id}.yaml"


def load(deal_id: str, root: Path = DEALS) -> dict[str, Any]:
    p = path_of(deal_id, root)
    if not p.exists():
        raise FileNotFoundError(f"no deal {deal_id} in {root}")
    return dict(yaml.safe_load(p.read_text()) or {})


def save(deal: dict[str, Any], root: Path = DEALS) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    p = path_of(str(deal["id"]), root)
    p.write_text(yaml.safe_dump(deal, sort_keys=False, allow_unicode=True))
    return p


def all_deals(root: Path = DEALS) -> list[dict[str, Any]]:
    if not root.exists():
        return []
    return [dict(yaml.safe_load(p.read_text()) or {}) for p in sorted(root.glob("*.yaml"))]


def _log(deal: dict[str, Any], event: str) -> None:
    deal.setdefault("log", []).append({"at": _now(), "event": event})


def is_open(deal: dict[str, Any]) -> bool:
    """Neither closed nor dropped: the deal is worked, watched and on the deadline list."""
    return deal.get("stage") != "closed" and not deal.get("dropped")


def drop(deal: dict[str, Any], reason: str, by: str) -> None:
    """Take a deal off the board without deleting it: its facts, sources and log stay, and
    reopen() puts it back at the same stage. Dropping is a decision, so it needs who made it."""
    if not reason or not reason.strip():
        raise ValueError("a drop needs --reason")
    if not by or not by.strip():
        raise ValueError("a drop needs --by (who decided)")
    if deal.get("dropped"):
        raise ValueError(f"deal {deal['id']} is already dropped")
    deal["dropped"] = {"reason": reason, "by": by, "at": _now(), "stage": deal.get("stage")}
    _log(deal, f"dropped at stage {deal.get('stage')} by {by}: {reason}")


def reopen(deal: dict[str, Any], by: str) -> None:
    if not by or not by.strip():
        raise ValueError("a reopen needs --by (who decided)")
    was = deal.pop("dropped", None)
    if not was:
        raise ValueError(f"deal {deal['id']} is not dropped")
    _log(deal, f"reopened at stage {deal.get('stage')} by {by} (dropped for: {was['reason']})")


def slug(text: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    s = re.sub(r"-(llc|inc|corp|co|ltd|et-al|l-l-c)\b", "", s).strip("-")
    return s[:48] or "deal"


def new_deal(deal_id: str, judgment_ref: str, row: dict[str, Any] | None,
             wf: dict[str, Any]) -> dict[str, Any]:  # fmt: skip
    """A deal at the first stage; `row` (the index's judgment row, with its collect grade and
    statute dates) prefills facts and deadlines, each sourced index:<judgment_ref>."""
    deal: dict[str, Any] = {
        "id": deal_id, "judgment_ref": judgment_ref, "stage": stage_ids(wf)[0],
        "created": _now(), "facts": {}, "decisions": {}, "deadlines": {}, "log": [],
    }  # fmt: skip
    src = f"index:{judgment_ref}"
    if row:
        deal.update({k: row.get(k) for k in ("state", "debtor_name", "debtor_ref",
                                             "parcel_uid", "court_id", "case_number")})  # fmt: skip
        for fact, key in (("fjc_amount", "amount"), ("parcel_value", "parcel_value"),
                          ("value_basis", "value_basis"), ("value_tax_year", "value_tax_year"),
                          ("collect_grade", "collect_grade"), ("identity_grade", "grade"),
                          ("identity_rule", "grade_rule"), ("judgment_date", "recorded_on"),
                          ("homestead", "homestead")):  # fmt: skip
            if row.get(key) is not None:
                set_fact(deal, fact, row[key], src)
        for key in ("enforce_until", "lien_until"):
            if row.get(key):
                deal["deadlines"][key] = {"date": str(row[key]), "source": f"{src} (add_clock)"}
    _log(deal, f"created at stage {deal['stage']}")
    return deal


def _plain(value: Any) -> Any:
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, Decimal):  # DECIMAL columns from duckdb
        return int(value) if value == value.to_integral_value() else float(value)
    if hasattr(value, "item"):  # numpy scalars
        return value.item()
    return value


def set_fact(deal: dict[str, Any], key: str, value: Any, source: str,
             note: str | None = None) -> None:  # fmt: skip
    if not source or not str(source).strip():
        raise ValueError(f"fact {key}: a source is required (ref, URL or document)")
    old = deal.setdefault("facts", {}).get(key)
    deal["facts"][key] = {"value": _plain(value), "source": source, "at": _now()}
    if note:
        deal["facts"][key]["note"] = note
    _log(deal, f"fact {key} = {_plain(value)!r}" + (f" (was {old['value']!r})" if old else ""))


def decide(deal: dict[str, Any], key: str, value: Any, by: str) -> None:
    if not by or not by.strip():
        raise ValueError("a decision needs --by (who decided)")
    deal.setdefault("decisions", {})[key] = {"value": _plain(value), "by": by, "at": _now()}
    _log(deal, f"decision {key} = {_plain(value)!r} by {by}")


def set_deadline(deal: dict[str, Any], key: str, when: date, source: str) -> None:
    if not source:
        raise ValueError(f"deadline {key}: a source is required")
    deal.setdefault("deadlines", {})[key] = {"date": when.isoformat(), "source": source}
    _log(deal, f"deadline {key} = {when.isoformat()}")


def parse_value(text: str) -> Any:
    """A CLI value as YAML (true, 12.5, null, 2026-01-01 stay typed), dates as ISO strings."""
    return _plain(yaml.safe_load(text))


# ---- liens and net equity ---------------------------------------------------------------

LIEN_BASES = ("original", "payoff")
# Recorded against a parcel but not a money lien: noted in the log, never netted.
NOT_LIENS = ("LIS_PENDENS", "COURT_ORDER")


def set_lien(deal: dict[str, Any], key: str, *, kind: str, amount: float | None, source: str,
             basis: str = "original", recorded_on: str | None = None, open_: bool = True,
             senior: bool = True, note: str | None = None) -> None:  # fmt: skip
    """Records one lien on the parcel: its amount (the recorded face amount, `original`, or a
    payoff statement, `payoff`; None when the record has no amount), whether it is still open
    and whether it is senior to our judgment. A lien needs a source, like a fact."""
    if not source or not str(source).strip():
        raise ValueError(f"lien {key}: a source is required (instrument ref, title search)")
    if basis not in LIEN_BASES:
        raise ValueError(f"lien {key}: basis must be one of {LIEN_BASES}")
    entry: dict[str, Any] = {
        "kind": kind, "amount": _plain(amount), "basis": basis,
        "recorded_on": _plain(recorded_on), "open": open_, "senior": senior,
        "source": source, "at": _now(),
    }  # fmt: skip
    if note:
        entry["note"] = note
    had = key in (deal.get("liens") or {})
    deal.setdefault("liens", {})[key] = entry
    _log(deal, f"lien {key} {'updated' if had else 'added'}: {kind} {entry['amount']!r} "
               f"({basis}), {'open' if open_ else 'released'}, "
               f"{'senior' if senior else 'junior'}")  # fmt: skip


def liens_from_stack(deal: dict[str, Any], stack: dict[str, Any],
                     our_lien: str | None = None) -> list[str]:  # fmt: skip
    """Records the encumbrances the index holds on the deal's parcel (equity.forensic
    priority_stack), each sourced index:<source_id>:<instrument_uid>. With `our_lien` (our
    judgment's instrument on the parcel) seniority comes from the stack's position; without it
    every open encumbrance counts as senior, since our judgment is not recorded ahead of any of
    them. A lien already recorded from another source (a payoff, a title search) is kept.
    Returns the keys recorded."""
    pos = stack.get("position") or {}
    if our_lien and "senior" not in pos:
        raise ValueError(f"{our_lien}: {pos.get('error') or 'not in the stack'}")
    senior_uids = set(pos.get("senior") or [])
    done = []
    for d in stack.get("encumbrances") or []:
        uid = str(d["instrument_uid"])
        if uid == our_lien:
            continue
        if str(d["doc_type"]) in NOT_LIENS:
            _log(deal, f"not a lien, not netted: {d['doc_type'].lower()} {d['source_id']}:{uid}")
            continue
        old = (deal.get("liens") or {}).get(uid)
        if old and not str(old.get("source", "")).startswith("index:"):
            _log(deal, f"lien {uid} kept: recorded from {old['source']}")
            continue
        senior = uid in senior_uids if our_lien else True
        note = None if our_lien else "counted as senior: our judgment is not recorded on the parcel"
        set_lien(deal, uid, kind=str(d["doc_type"]).lower(), amount=d.get("amount"),
                 source=f"index:{d['source_id']}:{uid}", recorded_on=d.get("recorded_on"),
                 open_=not d.get("released"), senior=senior, note=note)  # fmt: skip
        done.append(uid)
    return done


def net_equity(deal: dict[str, Any]) -> dict[str, Any]:
    """Net equity behind our judgment, from the deal's own records only: parcel value, minus
    every open lien senior to ours, minus the homestead protection. `status` is `computed`, or
    `blocked` with what is missing; nothing missing is taken as zero. `known_net` is the value
    less the liens known so far, for display only, never for a check."""
    facts = deal.get("facts") or {}

    def fact(key: str) -> Any:
        f = facts.get(key)
        return f["value"] if f else None

    missing: list[str] = []
    value = fact("parcel_value")
    if value is None:
        missing.append("fact parcel_value not recorded")
    if fact("lien_search_complete") is not True:
        missing.append("lien search not done: record lien_search_complete true with its "
                       "source (title search, county land records)")  # fmt: skip
    homestead, protection = fact("homestead"), fact("homestead_protection")
    if protection is None:
        if homestead is True:
            missing.append("homestead: record homestead_protection (the dollar amount, "
                           "sourced to the state's exemption statute)")  # fmt: skip
        elif homestead is None:
            missing.append("homestead not recorded: record homestead false, or "
                           "homestead_protection with its statute")  # fmt: skip
    senior = {k: v for k, v in (deal.get("liens") or {}).items()
              if v.get("open", True) and v.get("senior", True)}  # fmt: skip
    unknown = sorted(k for k, v in senior.items() if v.get("amount") is None)
    if unknown:
        missing.append(f"open senior liens with no amount: {', '.join(unknown)}")
    known = sum(float(v["amount"]) for v in senior.values() if v.get("amount") is not None)
    prot = float(protection) if protection is not None else 0.0
    known_net = None if value is None else round(float(value) - known - prot, 2)
    return {
        "status": "blocked" if missing else "computed",
        "net_equity": None if missing else known_net,
        "known_net": known_net,
        "parcel_value": value,
        "value_basis": fact("value_basis"),
        "value_tax_year": fact("value_tax_year"),
        "senior_liens": {
            k: {f: v.get(f) for f in ("kind", "amount", "basis", "source")}
            for k, v in sorted(senior.items())
        },
        "senior_total_known": round(known, 2),
        "homestead_protection": prot,
        "homestead_known": protection is not None or homestead is False,
        "excluded": sorted(k for k in (deal.get("liens") or {}) if k not in senior),
        "missing": missing,
        "note": "original amounts are the recorded face amounts, not payoffs: an amortizing "
        "loan owes less, a credit line or a judgment with interest may owe more",
    }


def render_equity(deal: dict[str, Any]) -> str:
    e = net_equity(deal)
    basis = " ".join(str(x) for x in (e["value_basis"], e["value_tax_year"]) if x)
    head = _money(e["net_equity"]) if e["status"] == "computed" else "BLOCKED"
    lines = [
        f"Net equity for {deal['id']}: {head}",
        f"  parcel value     {_money(e['parcel_value'])} ({basis or 'basis not recorded'})",
    ]
    for k, v in e["senior_liens"].items():
        lines.append(
            f"  - {v['kind']:<16} {_money(v['amount'])} ({v['basis']}) {k} - {v['source']}"
        )
    lines.append(
        f"  - homestead       {_money(e['homestead_protection'])}"
        if e["homestead_known"]
        else "  - homestead       ? (not recorded)"
    )
    if e["known_net"] is not None:
        lines.append(f"  = {_money(e['known_net'])}" + ("" if e["status"] == "computed"
                     else " from what is known so far (not usable for a check)"))  # fmt: skip
    if e["excluded"]:
        lines.append(f"  not counted (released or junior to ours): {', '.join(e['excluded'])}")
    lines += [f"  missing: {m}" for m in e["missing"]]
    if e["senior_liens"]:
        lines.append(f"  note: {e['note']}")
    return "\n".join(lines)


def _money(x: Any) -> str:
    return "?" if x is None else f"${float(x):,.2f}"


# ---- checks -----------------------------------------------------------------------------


def _bound(spec: Any, wf: dict[str, Any]) -> tuple[Any, str | None]:
    """A check's bound: a number, or setting.NAME (None + the reason when the setting is null)."""
    if isinstance(spec, str) and spec.startswith("setting."):
        name = spec.split(".", 1)[1]
        val = (wf.get("settings") or {}).get(name)
        return (None, f"setting {name} not set (owner decision)") if val is None else (val, None)
    return spec, None


def _compare(label: str, got: Any, c: dict[str, Any], wf: dict[str, Any]) -> tuple[str, str]:
    if got is None:
        return "blocked", f"{label} not recorded"
    if c.get("present"):
        return "pass", f"{label} = {got!r}"
    if "eq" in c:
        ok = got == c["eq"]
        return ("pass" if ok else "fail"), f"{label} = {got!r} (needs {c['eq']!r})"
    if "in" in c:
        ok = got in c["in"]
        return ("pass" if ok else "fail"), f"{label} = {got!r} (needs one of {c['in']})"
    if "gte" in c:
        bound, why = _bound(c["gte"], wf)
        if why:
            return "blocked", why
        try:
            ok = float(got) >= float(bound)
        except (TypeError, ValueError):
            return "fail", f"{label} = {got!r} is not a number"
        return ("pass" if ok else "fail"), f"{label} = {got!r} (needs >= {bound})"
    raise ValueError(f"check {c}: no operator (present, eq, in, gte)")


def run_check(deal: dict[str, Any], c: dict[str, Any], wf: dict[str, Any],
              gate: dict[str, Any], today: date | None = None) -> dict[str, str]:  # fmt: skip
    today = today or _today()
    if "fact" in c:
        f = (deal.get("facts") or {}).get(c["fact"])
        status, why = _compare(f"fact {c['fact']}", f["value"] if f else None, c, wf)
        name = f"fact:{c['fact']}"
    elif "decision" in c:
        d = (deal.get("decisions") or {}).get(c["decision"])
        status, why = _compare(f"decision {c['decision']}", d["value"] if d else None, c, wf)
        name = f"decision:{c['decision']}"
    elif c.get("licensing"):
        st = str(deal.get("state") or "").upper()
        lic = (gate.get("licensing") or {}).get(st)
        name = "licensing"
        if lic is None:
            status, why = (
                "blocked",
                f"licensing for {st or '?'} not decided (config/action_gate.yaml)",
            )
        else:
            status = "pass" if lic in LICENSED else "fail"
            why = f"licensing for {st}: {lic}"
    elif c.get("identifiers"):
        need = gate.get("min_identifiers")
        f = (deal.get("facts") or {}).get("identifiers")
        name = "identifiers"
        if need is None:
            status, why = "blocked", "min_identifiers not set (config/action_gate.yaml)"
        else:
            status, why = _compare("fact identifiers", f["value"] if f else None,
                                   {"gte": need}, wf)  # fmt: skip
    elif "net_equity" in c:
        e = net_equity(deal)
        name = "net_equity"
        if e["status"] != "computed":
            status, why = "blocked", "net equity: " + "; ".join(e["missing"])
        else:
            status, why = _compare("net equity (computed)", e["net_equity"], c, wf)
    elif "days_left" in c:
        key = c["days_left"]
        dl = (deal.get("deadlines") or {}).get(key)
        name = f"days_left:{key}"
        if not dl:
            status, why = "blocked", f"deadline {key} not recorded"
        else:
            left = (date.fromisoformat(str(dl["date"])) - today).days
            status, why = _compare(f"days left to {key}", left, {"gte": c["gte"]}, wf)
    else:
        raise ValueError(f"check {c}: unknown form")
    return {"check": name, "status": status, "why": why}


def checks(deal: dict[str, Any], wf: dict[str, Any], gate: dict[str, Any],
           today: date | None = None) -> list[dict[str, str]]:  # fmt: skip
    return [
        run_check(deal, c, wf, gate, today) for c in stage(wf, deal["stage"]).get("checks") or []
    ]


def advance(deal: dict[str, Any], wf: dict[str, Any], gate: dict[str, Any],
            today: date | None = None) -> tuple[bool, list[dict[str, str]]]:  # fmt: skip
    """Moves the deal to the next stage when every check of its stage passes."""
    res = checks(deal, wf, gate, today)
    ids = stage_ids(wf)
    i = ids.index(deal["stage"])
    if deal.get("dropped"):
        why = f"deal is dropped: {deal['dropped'].get('reason')} (reopen it first)"
        return False, [*res, {"check": "dropped", "status": "blocked", "why": why}]
    if any(r["status"] != "pass" for r in res) or i == len(ids) - 1:
        return False, res
    deal["stage"] = ids[i + 1]
    _log(deal, f"advanced {ids[i]} -> {ids[i + 1]}")
    return True, res


def due(deals: list[dict[str, Any]], within_days: int,
        today: date | None = None) -> list[dict[str, Any]]:  # fmt: skip
    """Deadlines within the window (and any already past), soonest first."""
    today = today or _today()
    out = []
    for d in deals:
        if not is_open(d):
            continue
        for key, dl in (d.get("deadlines") or {}).items():
            left = (date.fromisoformat(str(dl["date"])) - today).days
            if left <= within_days:
                out.append(
                    {"deal": d["id"], "deadline": key, "date": dl["date"], "days_left": left}
                )
    return sorted(out, key=lambda x: x["days_left"])


_CASE = re.compile(r":us\.([a-z]+):(\d+):(\d{2})(\d{5}):")


def case_label(deal: dict[str, Any]) -> tuple[str, str | None]:
    """The docket number as courts write it (office:yy-cv-nnnnn) and the court's CM/ECF host,
    from an FJC judgment ref; the stored case number when the ref has another form."""
    m = _CASE.search(str(deal.get("judgment_ref") or ""))
    if not m:
        return str(deal.get("case_number") or "?"), None
    court, office, yy, num = m.groups()
    return f"{office}:{yy}-cv-{num}", f"https://ecf.{court}.uscourts.gov"


def pacer_list(deals: list[dict[str, Any]], wf: dict[str, Any], gate: dict[str, Any],
               today: date | None = None) -> dict[str, Any]:  # fmt: skip
    """For each open deal, the court records (docket report, judgment) that would close the
    facts still open in the PACER stages (config pacer.stages), with the worst-case fee at
    the per-document cap; deals a failed fact has put off (pacer.skip_when_failed) are listed
    apart. Soonest deadline first. Reads deal files only: it fetches nothing."""
    today = today or _today()
    cfg = wf.get("pacer") or {}
    read_from, kill = cfg.get("read_from") or {}, set(cfg.get("skip_when_failed") or [])
    cap = float((cfg.get("fees") or {}).get("cap_per_document") or 0)
    hosts = list(cfg.get("court_record_hosts") or [])
    pulls, skipped = [], []
    for d in deals:
        if not is_open(d):
            continue
        open_facts: dict[str, str] = {}
        dead = None
        for sid in cfg.get("stages") or []:
            for c in stage(wf, sid).get("checks") or []:
                fact = c.get("fact")
                if fact not in read_from:
                    continue
                r = run_check(d, c, wf, gate, today)
                if r["status"] == "fail" and fact in kill:
                    dead = r["why"]
                elif r["status"] != "pass":
                    open_facts[fact] = r["why"]
        if dead:
            skipped.append({"deal": d["id"], "why": dead})
            continue
        if not open_facts:
            continue
        docs = sorted({read_from[f] for f in open_facts})
        dls = sorted(((str(v["date"]), k) for k, v in (d.get("deadlines") or {}).items()))
        case, ecf = case_label(d)
        free = {k: f["source"] for k, f in (d.get("facts") or {}).items()
                if _host_in(str(f.get("source", "")), hosts)}  # fmt: skip
        pulls.append({"deal": d["id"], "state": d.get("state"), "court": d.get("court_id"),
                      "case": case, "ecf": ecf, "deadlines": dls, "docs": docs,
                      "open_facts": open_facts, "max_fee": round(cap * len(docs), 2),
                      "free_copies": sorted(set(free.values()))})  # fmt: skip
    pulls.sort(key=lambda x: (x["deadlines"][0][0] if x["deadlines"] else "9999", x["deal"]))
    dockets = sum("docket report" in p["docs"] for p in pulls)
    return {"pulls": pulls, "skipped": skipped, "fees": cfg.get("fees") or {},
            "max_total": round(sum(p["max_fee"] for p in pulls), 2),
            "max_dockets": round(cap * dockets, 2)}  # fmt: skip


def _host_in(url: str, hosts: list[str]) -> bool:
    m = re.match(r"https?://([^/]+)", url)
    if m is None:
        return False
    host = m.group(1)
    return any(host == h or host.endswith("." + h) for h in hosts)


def render_pacer(plan: dict[str, Any], today: date | None = None) -> str:
    fees = plan["fees"]
    lines = [
        f"# PACER pull list ({(today or _today()).isoformat()}, DRAFT workflow)",
        "",
        f"Worst case: ${plan['max_total']:.2f} for {sum(len(p['docs']) for p in plan['pulls'])}"
        f" documents at the ${float(fees.get('cap_per_document') or 0):.2f} per-document cap"
        f" (${float(fees.get('per_page') or 0):.2f} a page). PACER bills only when a quarter's"
        f" charges pass ${float(fees.get('billed_over_per_quarter') or 0):.2f}.",
        f"Docket reports first: at most ${plan['max_dockets']:.2f}. Each one lists the document"
        " numbers, so a judgment is then bought by number, or skipped when a free copy exists.",
        "Open each case by its number, never by party name: name searches have no fee cap.",
        "Record what each document shows on the deal: equity.deals set <id> <fact> <value>"
        " --source '<court> <case> ECF <n>'.",
    ]
    for i, p in enumerate(plan["pulls"], 1):
        lines += ["", f"## {i}. {p['deal']} ({p['state']}): {p['court']} {p['case']}"]
        if p["ecf"]:
            lines.append(f"- CM/ECF: {p['ecf']}")
        for when, key in p["deadlines"]:
            lines.append(f"- deadline {when}: {key}")
        lines.append(f"- buy: {', '.join(p['docs'])} (at most ${p['max_fee']:.2f})")
        for fact, why in p["open_facts"].items():
            lines.append(f"- answers {fact}: {why}")
        for url in p["free_copies"]:
            lines.append(f"- free copy already held: {url}")
    if plan["skipped"]:
        lines += ["", "## Not worth a pull"]
        lines += [f"- {s['deal']}: {s['why']}" for s in plan["skipped"]]
    return "\n".join(lines)


def watch_entries(root: Path = DEALS) -> list[dict[str, Any]]:
    """Watchlist entries for every open deal: the debtor record and the parcel (equity.watch)."""
    out: list[dict[str, Any]] = []
    for d in all_deals(root):
        if not is_open(d):
            continue
        if d.get("debtor_ref"):
            out.append({"ref": d["debtor_ref"], "deal": d["id"]})
        if d.get("parcel_uid"):
            out.append({"parcel": d["parcel_uid"], "deal": d["id"]})
    return out


# ---- index lookup -----------------------------------------------------------------------


def index_row(con: Any, judgment_ref: str, parcel_uid: str | None = None) -> dict[str, Any] | None:
    """The judgment row (court_judgments, then judgments_ranked) with its statute dates and
    collect grade, or None. A judgment matched to several parcels has one row per parcel:
    take `parcel_uid` when given, else the parcel with the highest value."""
    from equity.search import _has, add_clock, add_collect_grade

    where, args = "judgment_ref = ?", [judgment_ref]
    if parcel_uid:
        where, args = where + " AND parcel_uid = ?", [*args, parcel_uid]
    for table in ("court_judgments", "judgments_ranked"):
        if not _has(con, table):
            continue
        cur = con.cursor().execute(
            f"SELECT * FROM {table} WHERE {where} "  # noqa: S608
            "ORDER BY parcel_value DESC NULLS LAST, parcel_uid LIMIT 1",
            args,
        )
        got = cur.fetchone()
        if got:
            row = dict(zip([d[0] for d in cur.description], got, strict=True))
            add_clock([row])
            add_collect_grade(con, [row])
            return row
    return None


# ---- output -----------------------------------------------------------------------------


def render_board(deals: list[dict[str, Any]], wf: dict[str, Any]) -> str:
    draft = "" if wf.get("status") == "approved" else " (DRAFT workflow)"
    gone = [d for d in deals if d.get("dropped")]
    lines = [
        f"Deals{draft}: {len(deals) - len(gone)}" + (f" (+{len(gone)} dropped)" if gone else "")
    ]
    for sid in stage_ids(wf):
        here = [d for d in deals if d.get("stage") == sid and not d.get("dropped")]
        if not here:
            continue
        lines.append(f"\n{sid} - {stage(wf, sid)['title']} ({len(here)})")
        for d in here:
            f = d.get("facts") or {}
            amt = (f.get("amount_confirmed") or f.get("fjc_amount") or {}).get("value")
            kind = (f.get("amount_source_kind") or {}).get("value")
            tag = (
                "confirmed"
                if f.get("amount_confirmed") and kind == "court_document"
                else "unconfirmed"
            )
            amt_s = f"${float(amt):,.0f} {tag}" if amt is not None else "amount ?"
            lines.append(f"  {d['id']:<36} {d.get('state') or '?':<3} {amt_s}")
    if gone:
        lines.append(f"\ndropped ({len(gone)})")
        for d in gone:
            x = d["dropped"]
            lines.append(
                f"  {d['id']:<36} at {x.get('stage')}, by {x.get('by')}: {x.get('reason')}"
            )
    return "\n".join(lines)


USE_NOTE = (
    "For recovering a judgment the business holds or may buy. Not a consumer report: never "
    "for credit, insurance, employment or housing decisions (FCRA). The records are evidence, "
    "not a legal conclusion."
)


def render_packet(deal: dict[str, Any], wf: dict[str, Any], gate: dict[str, Any],
                  today: date | None = None) -> str:  # fmt: skip
    """One page for Brandon's go/no-go: the judgment, every check up to the decide stage
    (pass, fail or blocked, whatever stage the deal is at), net equity, deadlines, the DRAFT
    rubric score if one is recorded, the decisions, and every fact with its source. It
    reads the deal file only and decides nothing."""
    today = today or _today()
    facts = deal.get("facts") or {}

    def val(key: str) -> Any:
        return (facts.get(key) or {}).get("value")

    draft = "" if wf.get("status") == "approved" else " (DRAFT workflow)"
    case, host = case_label(deal)
    kind = val("amount_source_kind")
    if val("amount_confirmed") is not None:
        tag = "confirmed" if kind == "court_document" else f"from {kind or 'unknown source'}"
        amount = f"{_money(val('amount_confirmed'))} ({tag}: {facts['amount_confirmed']['source']})"
    elif val("fjc_amount") is not None:
        amount = f"{_money(val('fjc_amount'))} (FJC index figure, unconfirmed)"
    else:
        amount = "not recorded"
    lines = [
        f"# Decide packet: {deal['id']}{draft}",
        "",
        f"_{USE_NOTE}_",
        "",
        f"Prepared {today.isoformat()} from data/private/deals/{deal['id']}.yaml. "
        f"Stage now: **{deal['stage']}**"
        + (f". **DROPPED**: {deal['dropped'].get('reason')}" if deal.get("dropped") else ""),
        "",
        "## The judgment",
        f"- judgment {deal.get('judgment_ref')}",
        f"- case {case}" + (f" ({host})" if host else ""),
        f"- debtor {deal.get('debtor_name')} [{deal.get('debtor_ref')}], {deal.get('state')}",
        f"- entered {val('judgment_date') or '?'}; amount {amount}",
        f"- parcel {deal.get('parcel_uid')}",
    ]
    ids = stage_ids(wf)
    upto = ids[: ids.index("decide") + 1] if "decide" in ids else ids
    open_n = 0
    lines += ["", "## Checks through the decision", "", "| stage | check | status | why |",
              "|---|---|---|---|"]  # fmt: skip
    for sid in upto:
        for c in stage(wf, sid).get("checks") or []:
            r = run_check(deal, c, wf, gate, today)
            open_n += r["status"] != "pass"
            why = r["why"].replace("|", "/")
            lines.append(f"| {sid} | {r['check']} | {r['status'].upper()} | {why} |")
    lines.append(f"\n{open_n} check(s) not passed." if open_n else "\nEvery check passes.")
    lines += ["", "## Net equity", "", "```", render_equity(deal), "```"]
    lines += ["", "## Deadlines"]
    dls = sorted((deal.get("deadlines") or {}).items(), key=lambda kv: str(kv[1]["date"]))
    lines += [
        f"- {k}: {v['date']} ({(date.fromisoformat(str(v['date'])) - today).days} days) "
        f"- {v['source']}"
        for k, v in dls
    ] or ["- none recorded"]
    lines += ["", "## Score (DRAFT)"]
    if facts.get("rubric_score"):
        f = facts["rubric_score"]
        lines.append(f"- {f['value']!r} - {f['source']} (DRAFT until the rubric is approved)")
    else:
        lines.append("- not scored: fact sheet, then the score-rubric skill; record it with "
                     "`deals set <id> rubric_score <tier> --source <ledger entry>`")  # fmt: skip
    lines += ["", "## Decisions (Brandon)"]
    dec = deal.get("decisions") or {}
    for key in ("go", "offer_price"):
        d = dec.get(key)
        lines.append(f"- {key}: {d['value']!r} by {d['by']} {d['at']}" if d else f"- {key}: open")
    lines += [f"- {k}: {v['value']!r} by {v['by']}" for k, v in dec.items()
              if k not in ("go", "offer_price")]  # fmt: skip
    lines += ["", "## Evidence"]
    for k, f in sorted(facts.items()):
        note = f" ({f['note']})" if f.get("note") else ""
        lines.append(f"- {k}: {f['value']!r} - {f['source']}{note}")
    lines += ["", "## Recent log"]
    lines += [f"- {e['at']} {e['event']}" for e in (deal.get("log") or [])[-10:]]
    return "\n".join(lines) + "\n"


def render_checks(deal: dict[str, Any], res: list[dict[str, str]], wf: dict[str, Any]) -> str:
    st = stage(wf, deal["stage"])
    lines = [f"{deal['id']}: stage {st['id']} - {st['title']} (owner {st.get('owner')})"]
    lines += [f"  [{r['status']:<7}] {r['check']}: {r['why']}" for r in res] or ["  (no checks)"]
    lines.append("  actions:")
    lines += [f"    - {a}" for a in st.get("actions") or []]
    return "\n".join(lines)


def render_show(deal: dict[str, Any]) -> str:
    lines = [f"# Deal {deal['id']} (stage {deal['stage']})", "",
             f"judgment {deal.get('judgment_ref')}", f"debtor {deal.get('debtor_name')} "
             f"[{deal.get('debtor_ref')}], parcel {deal.get('parcel_uid')}, state "
             f"{deal.get('state')}", ""]  # fmt: skip
    if deal.get("dropped"):
        x = deal["dropped"]
        lines += [f"DROPPED {x.get('at')} by {x.get('by')}: {x.get('reason')}", ""]
    lines.append("## Facts")
    for k, f in (deal.get("facts") or {}).items():
        lines.append(
            f"- {k}: {f['value']!r} - {f['source']}" + (f" ({f['note']})" if f.get("note") else "")
        )
    if deal.get("liens"):
        lines += ["", "## Liens"]
        lines += [
            f"- {k}: {v['kind']} {_money(v.get('amount'))} ({v.get('basis')}), "
            f"{'open' if v.get('open', True) else 'released'}, "
            f"{'senior' if v.get('senior', True) else 'junior'} - {v['source']}"
            for k, v in deal["liens"].items()
        ]
    lines += ["", "## Net equity", render_equity(deal)]
    lines += ["", "## Decisions"]
    lines += [
        f"- {k}: {v['value']!r} by {v['by']} {v['at']}"
        for k, v in (deal.get("decisions") or {}).items()
    ] or ["- none"]
    lines += ["", "## Deadlines"]
    lines += [
        f"- {k}: {v['date']} - {v['source']}" for k, v in (deal.get("deadlines") or {}).items()
    ] or ["- none"]
    lines += ["", "## Log"] + [f"- {e['at']} {e['event']}" for e in deal.get("log") or []]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:  # pragma: no cover - CLI
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--root", type=Path, default=DEALS)
    ap.add_argument("--config-dir", type=Path, default=CONFIG_DIR)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("new")
    p.add_argument("judgment_ref")
    p.add_argument("--id")
    p.add_argument("--parcel", help="parcel_uid, when the judgment matches several parcels")
    p.add_argument("--db", type=Path, default=DEFAULT_DB)
    p = sub.add_parser("set")
    p.add_argument("id"), p.add_argument("fact"), p.add_argument("value")
    p.add_argument("--source", required=True)
    p.add_argument("--note")
    p = sub.add_parser("decide")
    p.add_argument("id"), p.add_argument("key"), p.add_argument("value")
    p.add_argument("--by", required=True)
    p = sub.add_parser("deadline")
    p.add_argument("id"), p.add_argument("key"), p.add_argument("date", type=date.fromisoformat)
    p.add_argument("--source", required=True)
    for name in ("check", "advance", "show"):
        sub.add_parser(name).add_argument("id")
    sub.add_parser("board")
    p = sub.add_parser("next")
    p.add_argument("--days", type=int, default=180)
    p = sub.add_parser("drop")
    p.add_argument("id")
    p.add_argument("--reason", required=True)
    p.add_argument("--by", required=True)
    p = sub.add_parser("reopen")
    p.add_argument("id")
    p.add_argument("--by", required=True)
    p = sub.add_parser("lien")
    p.add_argument("id"), p.add_argument("key")
    p.add_argument("--kind", required=True, help="mortgage, deed_of_trust, tax_lien, judgment...")
    p.add_argument("--amount", type=float, help="omit when the record has no amount")
    p.add_argument("--basis", choices=LIEN_BASES, default="original")
    p.add_argument("--recorded-on", type=date.fromisoformat)
    p.add_argument("--released", action="store_true", help="a release or payoff is recorded")
    p.add_argument("--junior", action="store_true", help="recorded after ours, not senior")
    p.add_argument("--source", required=True)
    p.add_argument("--note")
    p = sub.add_parser("liens")
    p.add_argument("id")
    p.add_argument(
        "--from-index",
        action="store_true",
        help="record the encumbrances the index holds on the deal's parcel",
    )
    p.add_argument("--our-lien", help="our judgment's instrument_uid on the parcel, if recorded")
    p.add_argument("--db", type=Path, default=DEFAULT_DB)
    sub.add_parser("equity").add_argument("id")
    p = sub.add_parser("packet")
    p.add_argument("id", help="a deal id, or all (every open deal)")
    p.add_argument("--out-dir", type=Path, help="write <id>.md here (keep it under data/private)")
    p = sub.add_parser("pacer")
    p.add_argument("--out", type=Path, help="also write the list here (keep it under data/private)")
    a = ap.parse_args(argv)
    wf, gate = workflow(a.config_dir), gate_rules(a.config_dir)

    if a.cmd == "new":
        from equity.search_index import connect

        con = connect(a.db, read_only=True)
        try:
            row = index_row(con, a.judgment_ref, a.parcel)
        finally:
            con.close()
        if row is None:
            print(f"no judgment {a.judgment_ref} in the index", file=sys.stderr)
            return 1
        deal_id = a.id or slug(str(row.get("debtor_name") or "deal"))
        if path_of(deal_id, a.root).exists():
            print(f"deal {deal_id} exists; pass --id", file=sys.stderr)
            return 1
        print(f"created {save(new_deal(deal_id, a.judgment_ref, row, wf), a.root)}")
        return 0
    if a.cmd == "packet":
        todo = (
            [d for d in all_deals(a.root) if is_open(d)] if a.id == "all" else [load(a.id, a.root)]
        )
        for d in todo:
            text = render_packet(d, wf, gate)
            if a.out_dir:
                a.out_dir.mkdir(parents=True, exist_ok=True)
                (a.out_dir / f"{d['id']}.md").write_text(text)
                print(f"wrote {a.out_dir / (d['id'] + '.md')}")
            else:
                print(text)
        return 0
    if a.cmd == "board":
        print(render_board(all_deals(a.root), wf))
        return 0
    if a.cmd == "pacer":
        text = render_pacer(pacer_list(all_deals(a.root), wf, gate))
        print(text)
        if a.out:
            a.out.parent.mkdir(parents=True, exist_ok=True)
            a.out.write_text(text + "\n")
        return 0
    if a.cmd == "next":
        deals = all_deals(a.root)
        for x in due(deals, a.days):
            print(f"{x['days_left']:>6} days  {x['date']}  {x['deal']}: {x['deadline']}")
        for d in deals:
            if is_open(d):
                open_ = [r for r in checks(d, wf, gate) if r["status"] != "pass"]
                print(
                    f"\n{d['id']} [{d['stage']}]: "
                    + ("; ".join(r["why"] for r in open_) or "ready to advance")
                )
        return 0
    deal = load(a.id, a.root)
    if a.cmd == "show":
        print(render_show(deal))
        return 0
    if a.cmd == "check":
        print(render_checks(deal, checks(deal, wf, gate), wf))
        return 0
    if a.cmd == "advance":
        moved, res = advance(deal, wf, gate)
        if not moved:
            print(render_checks(deal, res, wf))
            print("not advanced: every check must pass", file=sys.stderr)
            return 1
        save(deal, a.root)
        print(f"{deal['id']} -> {deal['stage']}")
        return 0
    if a.cmd == "equity":
        print(render_equity(deal))
        return 0
    if a.cmd == "liens":
        if a.from_index:
            if not deal.get("parcel_uid"):
                print(f"deal {a.id} has no parcel_uid", file=sys.stderr)
                return 1
            from equity.forensic import priority_stack
            from equity.search_index import connect

            con = connect(a.db, read_only=True)
            try:
                stack = priority_stack(con, str(deal["parcel_uid"]), a.our_lien)
            finally:
                con.close()
            got = liens_from_stack(deal, stack, a.our_lien)
            _log(deal, f"liens from the index stack on {deal['parcel_uid']}: {len(got)}")
            save(deal, a.root)
            print(f"recorded {len(got)} lien(s) from the index on {deal['parcel_uid']}")
        print(render_equity(deal))
        return 0
    if a.cmd == "lien":
        set_lien(deal, a.key, kind=a.kind, amount=a.amount, source=a.source, basis=a.basis,
                 recorded_on=a.recorded_on, open_=not a.released, senior=not a.junior,
                 note=a.note)  # fmt: skip
    elif a.cmd == "set":
        set_fact(deal, a.fact, parse_value(a.value), a.source, a.note)
    elif a.cmd == "decide":
        decide(deal, a.key, parse_value(a.value), a.by)
    elif a.cmd == "deadline":
        set_deadline(deal, a.key, a.date, a.source)
    elif a.cmd == "drop":
        drop(deal, a.reason, a.by)
    elif a.cmd == "reopen":
        reopen(deal, a.by)
    save(deal, a.root)
    print(f"saved {a.id}")
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
