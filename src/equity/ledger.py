"""Private purchase and recovery ledger (P33). Plain arithmetic over what the owner enters; no AI.

    uv run python -m equity.ledger add purchase --claim C1 --date 2026-01-15 --amount 5000 \
        --seller "SELLER" --rights judgment,assignment --debtor <party ref> --state OH \
        --ref <instrument_uid or case ref>
    uv run python -m equity.ledger add cost --claim C1 --date 2026-02-01 --amount 150 \
        --category filing
    uv run python -m equity.ledger add receipt --claim C1 --date 2026-06-01 --amount 2500 \
        --source garnishment
    uv run python -m equity.ledger add receipt --corrects ev-000003 --amount 2400
    uv run python -m equity.ledger add void --corrects ev-000002 --note "entered twice"
    uv run python -m equity.ledger add deal --claim C2 --date 2026-03-01 --status passed \
        --reason "debtor in bankruptcy"
    uv run python -m equity.ledger add due --claim C1 --due-on 2031-01-15 --action renewal \
        --proof <link to the docket or rule the owner relies on>
    uv run python -m equity.ledger list [--claim C1] [--kind receipt] [--all] [--csv out.csv]
    uv run python -m equity.ledger due [--until 2027-12-31] [--all]
    uv run python -m equity.ledger metrics [--as-of 2026-12-31]
    uv run python -m equity.ledger import-tape tape.csv --map config/private/tape_map.yaml \
        --tape seller_a_2026q4
    uv run python -m equity.ledger compare --tape seller_a_2026q4

The ledger is private business data (what was paid, to whom, what came back). It lives in
data/derived/ledger/ (git-ignored, like the contact log of equity.lead_export) and nowhere else:

  ledger.jsonl   one JSON line per event, append-only. Kinds: purchase, cost, receipt,
                 remittance, mark (the owner's own valuation, labelled owner_mark), deal
                 (seen / bid / passed / bought), thesis, decision, due (a maintenance date the
                 owner enters) and void. Each line carries an id (ev-000001 ...), the UTC time
                 it was recorded, the owner's claim key and, when one exists, the claim ref it
                 cites (judgment instrument_uid or case ref).
  tapes.jsonl    a buyer's or seller's loan tape, one line per row, kept apart from the ledger
                 for side-by-side comparison (`compare`).
  reports/       CSVs that `metrics`, `compare` and `list --csv` write.

Corrections never edit a line. A correcting event names the event it replaces (--corrects);
from then on only the newest event of the chain counts. Fields a correction leaves out are
copied from the event it corrects, so each line stands alone. `void` withdraws an event.

Metrics use the ledger's effective events only, never the lake, never an index or a model.
The hurdle rate is an owner setting (`hurdle_rate` in config/private/ledger.yaml); with no
setting, nothing is reported relative to a hurdle. Due dates are what the owner enters: this
module computes no legal deadline (those wait on approved state rules).
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import json
import math
import os
import sys
from collections import defaultdict
from collections.abc import Callable, Iterable, Sequence
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

import yaml

from equity.config import CONFIG_DIR
from equity.matching.resolve import DERIVED

LEDGER_DIR = DERIVED / "ledger"
EVENTS_FILE = "ledger.jsonl"
TAPES_FILE = "tapes.jsonl"
SETTINGS = CONFIG_DIR / "private" / "ledger.yaml"

CENT = Decimal("0.01")
RIGHTS = ("judgment", "lien", "assignment", "other")
DEAL_STATUSES = ("seen", "bid", "passed", "bought")
DUE_ACTIONS = ("renewal", "revival", "re-recording", "other")
MARK_BASIS = "owner_mark"
# kind -> (required fields, optional fields). Every kind may also carry ref and note.
KINDS: dict[str, tuple[tuple[str, ...], tuple[str, ...]]] = {
    "purchase": (
        ("date", "amount", "seller"),
        ("rights", "debtor", "state", "grade", "creditor_type"),
    ),
    "cost": (("date", "amount", "category"), ()),
    "receipt": (("date", "amount", "source"), ()),
    "remittance": (("date", "amount", "payee"), ()),
    "mark": (("date", "amount"), ()),
    "deal": (("date", "status"), ("reason", "amount", "seller")),
    "thesis": (("date", "text"), ()),
    "decision": (("date", "text"), ()),
    "due": (("due_on", "action"), ("proof", "done_on")),
    "task": (("responsible", "act"), ("due",)),
    "done": (("task", "proof"), ("date",)),
    "void": ((), ()),
}
COMMON = ("ref", "note")
MONEY_KINDS = ("purchase", "cost", "receipt", "remittance", "mark")
TAPE_FIELDS = ("claim", "claim_ref", "debtor", "state", "county", "seller", "face_amount",
               "balance", "price", "judgment_date", "last_payment_date",
               "last_payment_amount")  # fmt: skip
TAPE_AMOUNTS = ("face_amount", "balance", "price", "last_payment_amount")
TAPE_DATES = ("judgment_date", "last_payment_date")


# ---------------------------------------------------------------- parsing and storage


def parse_date(text: str) -> str:
    """An ISO date (YYYY-MM-DD), returned in the same form."""
    try:
        return dt.date.fromisoformat(text.strip()).isoformat()
    except ValueError as e:
        raise ValueError(f"not a date (YYYY-MM-DD): {text!r}") from e


def parse_amount(text: str) -> str:
    """A non-negative amount in dollars, to the cent ("$1,250.5" -> "1250.50")."""
    raw = text.strip().replace("$", "").replace(",", "")
    try:
        value = Decimal(raw)
    except InvalidOperation as e:
        raise ValueError(f"not an amount: {text!r}") from e
    if not value.is_finite() or value < 0:
        raise ValueError(f"an amount must be zero or more (the kind gives the sign): {text!r}")
    return str(value.quantize(CENT))


def _choice(options: Sequence[str]) -> Callable[[str], str]:
    def check(text: str) -> str:
        v = text.strip().lower()
        if v not in options:
            raise ValueError(f"{text!r} is not one of {', '.join(options)}")
        return v

    return check


def _rights(text: str) -> list[str]:
    got = [r.strip().lower() for r in text.split(",") if r.strip()]
    bad = [r for r in got if r not in RIGHTS]
    if bad or not got:
        raise ValueError(f"rights are a comma list of {', '.join(RIGHTS)}: {text!r}")
    return sorted(set(got), key=RIGHTS.index)


def _state(text: str) -> str:
    v = text.strip().upper()
    if len(v) != 2 or not v.isalpha():
        raise ValueError(f"a state is a 2-letter code: {text!r}")
    return v


def _text(text: str) -> str:
    return text.strip()


PARSERS: dict[str, Callable[[str], Any]] = {
    "date": parse_date, "due_on": parse_date, "done_on": parse_date, "due": parse_date,
    "amount": parse_amount, "rights": _rights, "state": _state,
    "status": _choice(DEAL_STATUSES), "action": _choice(DUE_ACTIONS),
}  # fmt: skip


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    """Every line of a JSONL file, oldest first ([] when the file does not exist)."""
    if not path.exists():
        return []
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]


def _append(path: Path, rows: Iterable[dict[str, Any]]) -> None:
    """Append lines; a new file is created owner-only (0600 on POSIX)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
    with os.fdopen(fd, "a", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row, sort_keys=True) + "\n")


def _now(now: dt.datetime | None) -> str:
    return (now or dt.datetime.now(dt.UTC)).isoformat(timespec="seconds")


def add_event(kind: str, fields: dict[str, Any], claim: str | None = None,
              corrects: str | None = None, ledger_dir: Path = LEDGER_DIR,
              now: dt.datetime | None = None) -> dict[str, Any]:  # fmt: skip
    """Validate and append one event; returns the line written.

    fields hold raw text (as typed) or already-parsed values; None means "not given". A
    correction copies every field it does not give from the event it corrects."""
    if kind not in KINDS:
        raise ValueError(f"unknown kind {kind!r} (one of {', '.join(KINDS)})")
    path = ledger_dir / EVENTS_FILE
    events = read_jsonl(path)
    required, optional = KINDS[kind]
    allowed = set(required) | set(optional) | set(COMMON)
    given = {k: v for k, v in fields.items() if v is not None and v != ""}
    unknown = sorted(set(given) - allowed)
    if unknown:
        raise ValueError(f"a {kind} event takes no {', '.join(unknown)}")
    row: dict[str, Any] = {}
    if corrects is not None:
        by_id = {e["id"]: e for e in events}
        old = by_id.get(corrects)
        if old is None:
            raise ValueError(f"no event {corrects} in the ledger")
        if old["kind"] == "void":
            raise ValueError(f"{corrects} is a void; enter the withdrawn event again instead")
        if any(e.get("corrects") == corrects for e in events):
            raise ValueError(f"{corrects} is already corrected; correct the newest event")
        if kind not in (old["kind"], "void"):
            raise ValueError(f"{corrects} is a {old['kind']}; a correction keeps the kind")
        if claim not in (None, "", old["claim"]):
            raise ValueError(f"{corrects} belongs to claim {old['claim']}")
        claim = old["claim"]
        if kind != "void":
            row.update({k: v for k, v in old.items() if k in allowed})
    if kind == "void" and corrects is None:
        raise ValueError("a void names the event it withdraws (--corrects)")
    if not claim:
        raise ValueError("an event needs a claim (the owner's key for the file)")
    for k, v in given.items():
        parse = PARSERS.get(k, _text)
        row[k] = parse(",".join(v) if isinstance(v, list | tuple) else str(v))
    missing = [k for k in required if k not in row]
    if missing:
        raise ValueError(f"a {kind} event needs {', '.join(missing)}")
    if kind == "mark":
        row["basis"] = MARK_BASIS
    row.update({"id": f"ev-{len(events) + 1:06d}", "recorded_at": _now(now), "kind": kind,
                "claim": claim.strip()})  # fmt: skip
    if corrects is not None:
        row["corrects"] = corrects
    _append(path, [row])
    return row


def effective(events: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """The events that count: not corrected by a later event, and not voids."""
    events = list(events)
    replaced = {e["corrects"] for e in events if e.get("corrects")}
    return [e for e in events if e["id"] not in replaced and e["kind"] != "void"]


def event_date(e: dict[str, Any]) -> str:
    return str(e.get("date") or e.get("due_on") or "")


def load_settings(path: Path = SETTINGS) -> dict[str, Any]:
    """Owner settings (config/private/ledger.yaml); {} when the file does not exist."""
    if not path.exists():
        return {}
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    if not isinstance(data, dict):
        raise ValueError(f"{path} must be a mapping")
    hurdle = data.get("hurdle_rate")
    if hurdle is not None and (isinstance(hurdle, bool) or not isinstance(hurdle, int | float)):
        raise ValueError(f"hurdle_rate in {path} must be a number (0.15 for 15%) or absent")
    return data


# ---------------------------------------------------------------- metrics

Flow = tuple[dt.date, Decimal]  # signed from the owner's side: money out < 0, money in > 0


def _npv(rate: float, flows: Sequence[Flow], t0: dt.date) -> float:
    total = 0.0
    log_base = math.log1p(rate)
    for on, amount in flows:
        years = (on - t0).days / 365.0
        total += float(amount) * math.exp(min(700.0, -years * log_base))
    return total


def xirr(flows: Sequence[Flow], tol: float = 1e-10) -> float | None:
    """The annual rate r with sum(amount / (1 + r) ** (days / 365)) = 0, by bisection.

    None when the flows have no money both out and in, or no rate between -99.9999% and
    1e9 crosses zero. Bisection on a fixed bracket: the same flows give the same rate."""
    if not any(a < 0 for _, a in flows) or not any(a > 0 for _, a in flows):
        return None
    t0 = min(on for on, _ in flows)
    lo, hi = -0.999999, 1.0
    f_lo = _npv(lo, flows, t0)
    f_hi = _npv(hi, flows, t0)
    while f_lo * f_hi > 0 and hi < 1e9:
        hi *= 10.0
        f_hi = _npv(hi, flows, t0)
    if f_lo == 0:
        return round(lo, 6)
    if f_lo * f_hi > 0:
        return None
    for _ in range(400):
        mid = (lo + hi) / 2.0
        f_mid = _npv(mid, flows, t0)
        if f_mid == 0 or hi - lo < tol:
            return round(mid, 6)
        if f_lo * f_mid < 0:
            hi = mid
        else:
            lo, f_lo = mid, f_mid
    return round((lo + hi) / 2.0, 6)


def _money(value: Decimal) -> str:
    return str(value.quantize(CENT))


def _ratio(num: Decimal, den: Decimal) -> float | None:
    return None if den == 0 else round(float(num / den), 4)


def _flows(events: Iterable[dict[str, Any]]) -> list[Flow]:
    out: list[Flow] = []
    for e in events:
        sign = {"purchase": -1, "cost": -1, "remittance": -1, "receipt": 1}.get(e["kind"])
        if sign is not None:
            out.append((dt.date.fromisoformat(e["date"]), sign * Decimal(e["amount"])))
    return sorted(out)


def _sum(events: Iterable[dict[str, Any]], kind: str) -> Decimal:
    return sum((Decimal(e["amount"]) for e in events if e["kind"] == kind), Decimal(0))


def summarize(events: Sequence[dict[str, Any]], as_of: dt.date,
              hurdle: float | None = None) -> dict[str, Any]:  # fmt: skip
    """Money metrics of a set of effective money events (one claim, a cohort or all)."""
    purchase = _sum(events, "purchase")
    costs = _sum(events, "cost")
    receipts = _sum(events, "receipt")
    remitted = _sum(events, "remittance")
    invested = purchase + costs
    net_cash = receipts - remitted
    flows = _flows(events)
    bought = sorted(e["date"] for e in events if e["kind"] == "purchase")
    cashed = sorted(e["date"] for e in events if e["kind"] == "receipt")
    year_ago = (as_of - dt.timedelta(days=365)).isoformat()
    trailing = sum(((1 if e["kind"] == "receipt" else -1) * Decimal(e["amount"])
                    for e in events if e["kind"] in ("receipt", "remittance")
                    and e["date"] > year_ago), Decimal(0))  # fmt: skip
    # The owner's mark: the latest by date per claim, summed over the claims here.
    latest: dict[str, dict[str, Any]] = {}
    for e in sorted((e for e in events if e["kind"] == "mark"),
                    key=lambda e: (e["date"], e["id"])):  # fmt: skip
        latest[e["claim"]] = e
    mark = sum((Decimal(e["amount"]) for e in latest.values()), Decimal(0)) if latest else None
    rate = xirr(flows)
    row: dict[str, Any] = {
        "purchased_on": bought[0] if bought else None,
        "purchase_price": _money(purchase), "costs": _money(costs), "invested": _money(invested),
        "receipts": _money(receipts), "remittances": _money(remitted), "net_cash": _money(net_cash),
        "profit": _money(net_cash - invested), "moic": _ratio(net_cash, invested), "xirr": rate,
        "first_cash_on": cashed[0] if cashed else None,
        "days_to_first_cash": ((dt.date.fromisoformat(cashed[0])
                                - dt.date.fromisoformat(bought[0])).days
                               if bought and cashed else None),
        "cash_on_cash_12m": _ratio(trailing, invested),
        "owner_mark": None if mark is None else _money(mark),
        "owner_mark_on": max(e["date"] for e in latest.values()) if latest else None,
        "moic_with_owner_mark": None if mark is None else _ratio(net_cash + mark, invested),
        "xirr_with_owner_mark": None if mark is None else xirr([*flows, (as_of, mark)]),
    }  # fmt: skip
    if hurdle is not None:
        row["hurdle_rate"] = hurdle
        row["xirr_minus_hurdle"] = None if rate is None else round(rate - hurdle, 6)
    return row


def _quarter(day: str | None) -> str:
    if not day:
        return "(no purchase)"
    d = dt.date.fromisoformat(day)
    return f"{d.year}Q{(d.month - 1) // 3 + 1}"


def metrics(events: Sequence[dict[str, Any]], as_of: dt.date,
            hurdle: float | None = None) -> dict[str, list[dict[str, Any]]]:  # fmt: skip
    """Claims, the whole book, concentration and cohorts from the ledger's events.

    Only effective money events dated on or before as_of count."""
    live = [e for e in effective(events)
            if e["kind"] in MONEY_KINDS and e["date"] <= as_of.isoformat()]  # fmt: skip
    by_claim: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for e in live:
        by_claim[e["claim"]].append(e)
    claims: list[dict[str, Any]] = []
    for claim in sorted(by_claim):
        evs = by_claim[claim]
        buys = sorted((e for e in evs if e["kind"] == "purchase"),
                      key=lambda e: (e["date"], e["id"]))  # fmt: skip
        last = buys[-1] if buys else {}
        refs = sorted({e["ref"] for e in evs if e.get("ref")})
        claims.append({"claim": claim, "refs": "; ".join(refs),
                       "debtor": last.get("debtor"), "state": last.get("state"),
                       "seller": last.get("seller"),
                       "rights": ",".join(last.get("rights") or []) or None,
                       **summarize(evs, as_of, hurdle)})  # fmt: skip
    book = [{"claim": "ALL", "claims": len(claims), **summarize(live, as_of, hurdle)}]
    total = sum((Decimal(c["invested"]) for c in claims), Decimal(0))
    concentration: list[dict[str, Any]] = []
    for dim in ("debtor", "state", "seller"):
        groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for c in claims:
            groups[c[dim] or "(not entered)"].append(c)
        rows: list[tuple[Decimal, str, dict[str, Any]]] = []
        for key, members in groups.items():
            cost = sum((Decimal(c["invested"]) for c in members), Decimal(0))
            share = _ratio(cost, total)
            row = {"by": dim, "value": key, "claims": len(members),
                   "invested": _money(cost), "share_of_invested": share}  # fmt: skip
            rows.append((cost, key, row))
        rows.sort(key=lambda t: (-t[0], t[1]))
        concentration.extend(r for _, _, r in rows)
    quarter = {c["claim"]: _quarter(c["purchased_on"]) for c in claims}
    cohort_events: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for e in live:
        cohort_events[quarter[e["claim"]]].append(e)
    cohorts = []
    for q in sorted(cohort_events):
        n = sum(1 for v in quarter.values() if v == q)
        s = summarize(cohort_events[q], as_of, hurdle)
        s.pop("purchased_on")
        cohorts.append({"cohort": q, "claims": n, **s})
    return {"claims": claims, "book": book, "concentration": concentration, "cohorts": cohorts}


# ---------------------------------------------------------------- the deal ledger, merged
#
# equity.deal_ledger (paid / spent / collected / task / done / void) writes into this ledger
# since piece 14: each of its entries is one line here with the entry itself, verbatim, under
# deal_entry (its 12-hex id, time, claim, kind, amount, date, category, note), plus the
# ledger fields that let metrics count it (paid is a purchase, spent a cost, collected a
# receipt). `merge-deal-ledger` copies an old data/derived/deal_ledger.jsonl in, once per
# entry, and checks that both ledgers' totals are the same. The old file is never changed.

DEAL_TO_LEDGER = {"paid": "purchase", "spent": "cost", "collected": "receipt",
                  "task": "task", "done": "done", "void": "void"}  # fmt: skip
LEDGER_TO_DEAL = {v: k for k, v in DEAL_TO_LEDGER.items()}
NOT_ENTERED = "not entered"


def _deal_id(e: dict[str, Any]) -> str:
    return str(e["deal_entry"]["id"]) if "deal_entry" in e else str(e["id"])


def deal_event(row: dict[str, Any], events: Sequence[dict[str, Any]]) -> dict[str, Any]:
    """The ledger line that stores one deal-ledger entry (events: the ledger so far)."""
    kind = DEAL_TO_LEDGER[row["kind"]]
    ledger_id = {_deal_id(e): e["id"] for e in events}
    ev: dict[str, Any] = {"id": f"ev-{len(events) + 1:06d}", "recorded_at": row["at"],
                          "kind": kind, "claim": row["claim_uid"], "deal_entry": row}  # fmt: skip
    if row.get("note"):
        ev["note"] = row["note"]
    if kind in ("purchase", "cost", "receipt"):
        ev |= {"date": row["on"], "amount": row["amount"]}
        if kind == "cost":
            ev["category"] = row.get("category") or NOT_ENTERED
        elif kind == "receipt":
            ev["source"] = row.get("category") or NOT_ENTERED
    elif kind == "task":
        ev |= {"responsible": row["responsible"], "act": row["act"]}
        if row.get("due"):
            ev["due"] = row["due"]
    elif kind == "done":
        ev |= {"task": ledger_id[row["of"]], "proof": row["proof"], "date": row["on"]}
    else:
        ev["corrects"] = ledger_id[row["of"]]
    return ev


def deal_entries(events: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    """The ledger as equity.deal_ledger reads it: each line it wrote, as written, and each
    line entered here of a kind it knows (purchase, cost, receipt, task, done, void), with the
    ledger id as its id. A correction entered here reads as a void of the event it replaces
    and then the new entry."""
    by_id = {e["id"]: e for e in events}
    out: list[dict[str, Any]] = []
    for e in events:
        if "deal_entry" in e:
            out.append(e["deal_entry"])
            continue
        kind = LEDGER_TO_DEAL.get(e["kind"])
        if kind is None:
            continue
        old = by_id.get(e.get("corrects") or "")
        if kind == "void" and (old is None or LEDGER_TO_DEAL.get(old["kind"]) is None):
            continue
        base = {"at": e["recorded_at"], "claim_uid": e["claim"], "note": e.get("note", ""),
                "category": e.get("category") or e.get("source") or ""}  # fmt: skip
        if old is not None and kind != "void" and LEDGER_TO_DEAL.get(old["kind"]):
            out.append({**base, "id": f"{e['id']}-replaces", "kind": "void",
                        "of": _deal_id(old)})  # fmt: skip
        row = {**base, "id": e["id"], "kind": kind}
        if kind in ("paid", "spent", "collected"):
            row |= {"amount": e["amount"], "on": e["date"]}
        elif kind == "task":
            row |= {"responsible": e["responsible"], "act": e["act"]}
            if e.get("due"):
                row["due"] = e["due"]
        elif kind == "done":
            task = by_id.get(e["task"])
            row |= {"of": _deal_id(task) if task else e["task"], "proof": e["proof"],
                    "on": e.get("date") or e["recorded_at"][:10]}  # fmt: skip
        else:
            assert old is not None
            row["of"] = _deal_id(old)
        out.append(row)
    return out


def merge_deal_ledger(src: Path, ledger_dir: Path = LEDGER_DIR) -> dict[str, Any]:
    """Copy every entry of an old deal ledger file into this ledger (each once: an entry
    already here is skipped), then check that the totals match: the deal ledger's summary of
    the old file against the same summary of the merged entries, and the ledger's purchase,
    cost and receipt sums of those entries against paid, spent and collected."""
    from equity.deal_ledger import summary

    old = read_jsonl(src)
    path = ledger_dir / EVENTS_FILE
    events = read_jsonl(path)
    have = {e["deal_entry"]["id"] for e in events if "deal_entry" in e}
    new: list[dict[str, Any]] = []
    for row in old:
        if row["id"] in have:
            continue
        ev = deal_event(row, events)
        events.append(ev)
        new.append(ev)
        have.add(row["id"])
    _append(path, new)
    ids = {r["id"] for r in old}
    merged = [d for d in deal_entries(events) if d["id"] in ids]
    before, after = summary(old), summary(merged)
    live = [e for e in effective(events) if "deal_entry" in e and e["deal_entry"]["id"] in ids]
    sums = {k: _money(_sum(live, DEAL_TO_LEDGER[k])) for k in ("paid", "spent", "collected")}
    want = {k: _money(sum((Decimal(r[k]) for r in before), Decimal(0)))
            for k in ("paid", "spent", "collected")}  # fmt: skip
    return {"old_entries": len(old), "copied": len(new), "already_here": len(old) - len(new),
            "totals_match": before == after and sums == want, "old_totals": want,
            "ledger_totals": sums}  # fmt: skip


def recovered_by(events: Sequence[dict[str, Any]], as_of: dt.date) -> list[dict[str, Any]]:
    """Claims, amount invested and amount recovered by the claim's identity grade and by the
    type of its original creditor, as the owner entered them on the purchase (the latest
    purchase of the claim; "not entered" otherwise). Counts and totals only."""
    live = [e for e in effective(events)
            if e["kind"] in MONEY_KINDS and e["date"] <= as_of.isoformat()]  # fmt: skip
    label: dict[str, dict[str, str]] = {}
    for e in sorted((e for e in live if e["kind"] == "purchase"),
                    key=lambda e: (e["date"], e["id"])):  # fmt: skip
        label[e["claim"]] = {"grade": e.get("grade") or NOT_ENTERED,
                             "creditor_type": e.get("creditor_type") or NOT_ENTERED}  # fmt: skip
    out: list[dict[str, Any]] = []
    for dim in ("grade", "creditor_type"):
        groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for e in live:
            groups[label.get(e["claim"], {}).get(dim, NOT_ENTERED)].append(e)
        for value in sorted(groups):
            evs = groups[value]
            out.append({"by": dim, "value": value,
                        "claims": len({e["claim"] for e in evs}),
                        "invested": _money(_sum(evs, "purchase") + _sum(evs, "cost")),
                        "recovered": _money(_sum(evs, "receipt")),
                        "remitted": _money(_sum(evs, "remittance"))})  # fmt: skip
    return out


# ---------------------------------------------------------------- calendar and lists


def due_items(events: Sequence[dict[str, Any]], until: dt.date | None = None,
              include_done: bool = False, today: dt.date | None = None,
              claim: str | None = None) -> list[dict[str, Any]]:  # fmt: skip
    """The maintenance dates the owner entered, soonest first (open ones unless include_done)."""
    day = today or dt.datetime.now(dt.UTC).date()
    out = []
    for e in effective(events):
        if e["kind"] != "due" or (claim and e["claim"] != claim):
            continue
        if e.get("done_on") and not include_done:
            continue
        if until is not None and e["due_on"] > until.isoformat():
            continue
        out.append({"due_on": e["due_on"],
                    "days_left": (dt.date.fromisoformat(e["due_on"]) - day).days,
                    "claim": e["claim"], "action": e["action"], "ref": e.get("ref"),
                    "proof": e.get("proof"), "done_on": e.get("done_on"),
                    "note": e.get("note"), "id": e["id"]})  # fmt: skip
    return sorted(out, key=lambda r: (r["due_on"], r["claim"], r["id"]))


def list_events(events: Sequence[dict[str, Any]], claim: str | None = None,
                kind: str | None = None,
                include_replaced: bool = False) -> list[dict[str, Any]]:  # fmt: skip
    """Events (effective ones unless include_replaced) by date, then id."""
    live = {e["id"] for e in effective(events)}
    rows = []
    for e in events:
        if (claim and e["claim"] != claim) or (kind and e["kind"] != kind):
            continue
        if e["id"] not in live and not include_replaced:
            continue
        rest = {k: v for k, v in e.items()
                if k not in ("id", "kind", "claim", "date", "due_on", "amount", "ref",
                             "recorded_at", "deal_entry")}  # fmt: skip
        detail = "; ".join(f"{k}={','.join(v) if isinstance(v, list) else v}"
                           for k, v in sorted(rest.items()))  # fmt: skip
        rows.append({"id": e["id"], "kind": e["kind"], "claim": e["claim"],
                     "date": event_date(e) or None, "amount": e.get("amount"),
                     "ref": e.get("ref"), "detail": detail or None,
                     "status": "counts" if e["id"] in live
                     else "void" if e["kind"] == "void" else "replaced"})  # fmt: skip
    # Voids carry no date of their own: they follow the dated events.
    return sorted(rows, key=lambda r: (r["date"] is None, r["date"] or "", r["id"]))


# ---------------------------------------------------------------- loan tapes


def load_mapping(path: Path) -> dict[str, Any]:
    """A tape column mapping: {columns: {ledger field: tape header}, date_format: optional}."""
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    cols = data.get("columns") if isinstance(data, dict) else None
    if not isinstance(cols, dict) or not cols:
        raise ValueError(f"{path} needs a `columns` mapping of ledger field -> tape header")
    unknown = sorted(set(cols) - set(TAPE_FIELDS))
    if unknown:
        raise ValueError(f"unknown tape fields {', '.join(unknown)} "
                         f"(known: {', '.join(TAPE_FIELDS)})")  # fmt: skip
    fmt = data.get("date_format")
    if fmt is not None and not isinstance(fmt, str):
        raise ValueError("date_format must be a strptime format such as %m/%d/%Y")
    return {"columns": {str(k): str(v) for k, v in cols.items()}, "date_format": fmt}


def _tape_date(text: str, fmt: str | None) -> str:
    if fmt is None:
        return parse_date(text)
    try:
        return dt.datetime.strptime(text.strip(), fmt).date().isoformat()  # noqa: DTZ007
    except ValueError as e:
        raise ValueError(f"not a date in {fmt}: {text!r}") from e


def import_tape(csv_path: Path, mapping: dict[str, Any], tape: str,
                ledger_dir: Path = LEDGER_DIR,
                now: dt.datetime | None = None) -> dict[str, Any]:  # fmt: skip
    """Append a tape's rows to tapes.jsonl under a new import id; returns a summary."""
    if not tape.strip():
        raise ValueError("a tape needs a label")
    raw = csv_path.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    path = ledger_dir / TAPES_FILE
    have = read_jsonl(path)
    if any(r["tape"] == tape and r["source_sha256"] == digest for r in have):
        raise ValueError(f"this file is already imported as tape {tape}")
    reader = csv.DictReader(raw.decode("utf-8-sig").splitlines())
    headers = reader.fieldnames or []
    cols: dict[str, str] = mapping["columns"]
    absent = sorted(h for h in cols.values() if h not in headers)
    if absent:
        raise ValueError(f"the tape has no column {', '.join(absent)}")
    import_id = f"tape-{len({r['import_id'] for r in have}) + 1:04d}"
    at = _now(now)
    rows = []
    for n, rec in enumerate(reader, start=1):
        fields: dict[str, Any] = {}
        for field, header in cols.items():
            value = (rec.get(header) or "").strip()
            if not value:
                fields[field] = None
                continue
            try:
                if field in TAPE_AMOUNTS:
                    fields[field] = parse_amount(value)
                elif field in TAPE_DATES:
                    fields[field] = _tape_date(value, mapping.get("date_format"))
                elif field == "state":
                    fields[field] = _state(value)
                else:
                    fields[field] = value
            except ValueError as e:
                raise ValueError(f"tape row {n}, column {header}: {e}") from e
        unmapped = {h: rec.get(h) for h in headers if h not in cols.values()}
        rows.append({"import_id": import_id, "tape": tape, "row": n, "imported_at": at,
                     "source_file": csv_path.name, "source_sha256": digest,
                     "fields": fields, "unmapped": unmapped})  # fmt: skip
    _append(path, rows)
    return {"import_id": import_id, "tape": tape, "rows": len(rows), "file": csv_path.name}


def compare_tape(tape: str, events: Sequence[dict[str, Any]], tapes: Sequence[dict[str, Any]],
                 as_of: dt.date) -> list[dict[str, Any]]:  # fmt: skip
    """The latest import of a tape, row by row, beside what the ledger holds on the claim.

    A row matches a ledger claim by its claim key, else by its claim_ref against the refs
    the claim's events cite. Unmatched rows are listed with match_on = none."""
    rows = [r for r in tapes if r["tape"] == tape]
    if not rows:
        raise ValueError(f"no tape {tape} imported")
    latest = max(r["import_id"] for r in rows)
    live = effective(events)
    claims = {e["claim"] for e in live}
    by_ref: dict[str, set[str]] = defaultdict(set)
    for e in live:
        if e.get("ref"):
            by_ref[e["ref"]].add(e["claim"])
    book = {c["claim"]: c for c in metrics(events, as_of)["claims"]}
    status: dict[str, str] = {}
    for e in sorted((e for e in live if e["kind"] == "deal"), key=lambda e: (e["date"], e["id"])):
        status[e["claim"]] = e["status"]
    out = []
    for r in (r for r in rows if r["import_id"] == latest):
        f = r["fields"]
        match, how = None, "none"
        if f.get("claim") in claims:
            match, how = f["claim"], "claim"
        elif f.get("claim_ref") and len(by_ref.get(f["claim_ref"], set())) == 1:
            match, how = next(iter(by_ref[f["claim_ref"]])), "ref"
        elif f.get("claim_ref") and by_ref.get(f["claim_ref"]):
            how = "ref_ambiguous"
        c = book.get(match or "", {})
        out.append({"tape": tape, "import_id": latest, "row": r["row"],
                    **{f"tape_{k}": f.get(k) for k in TAPE_FIELDS},
                    "ledger_claim": match, "match_on": how, "ledger_refs": c.get("refs"),
                    "ledger_purchase_price": c.get("purchase_price"),
                    "ledger_invested": c.get("invested"), "ledger_net_cash": c.get("net_cash"),
                    "ledger_owner_mark": c.get("owner_mark"),
                    "ledger_deal_status": status.get(match or "")})  # fmt: skip
    return out


# ---------------------------------------------------------------- output


def _cell(v: Any) -> str:
    return "" if v is None else str(v)


def table(rows: Sequence[dict[str, Any]]) -> str:
    """A plain fixed-width text table."""
    if not rows:
        return "(none)"
    cols = list(rows[0])
    width = {c: max(len(c), *(len(_cell(r.get(c))) for r in rows)) for c in cols}
    lines = ["  ".join(c.ljust(width[c]) for c in cols),
             "  ".join("-" * width[c] for c in cols)]  # fmt: skip
    lines += ["  ".join(_cell(r.get(c)).ljust(width[c]) for c in cols).rstrip() for r in rows]
    return "\n".join(lines)


def write_csv(rows: Sequence[dict[str, Any]], out: Path) -> Path:
    out.parent.mkdir(parents=True, exist_ok=True)
    cols: list[str] = []
    for r in rows:
        cols += [k for k in r if k not in cols]
    with out.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        w.writerows([{k: _cell(r.get(k)) for k in cols} for r in rows])
    return out


# ---------------------------------------------------------------- CLI

HELP = {
    "claim": "the owner's key for the file (any label, e.g. C-2026-001)",
    "ref": "the claim ref this cites: judgment instrument_uid or case ref",
    "date": "YYYY-MM-DD", "amount": "dollars, zero or more (the kind gives the sign)",
    "seller": "who sold the claim", "rights": f"comma list of {', '.join(RIGHTS)}",
    "debtor": "debtor ref or name (private)", "state": "2-letter state",
    "category": "cost category (filing, attorney, service, recording ...)",
    "source": "where the money came from (garnishment, levy, payoff, settlement ...)",
    "payee": "who was paid out of recoveries (counsel, seller share, co-investor ...)",
    "status": "/".join(DEAL_STATUSES), "reason": "free text", "text": "free text",
    "due_on": "YYYY-MM-DD, as the owner enters it", "action": "/".join(DUE_ACTIONS),
    "proof": "link or path to the proof the owner relies on", "done_on": "YYYY-MM-DD",
    "responsible": "who is responsible for the task", "act": "the act to be done",
    "due": "YYYY-MM-DD, by when, as written", "task": "id of the task this completes",
    "grade": "identity grade of the claim (A, B, C), as the owner enters it",
    "creditor_type": "type of the original creditor (bank, card issuer, medical, ...)",
    "note": "free text",
}  # fmt: skip


def _parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        prog="equity.ledger", description="Private purchase and recovery ledger."
    )
    ap.add_argument("--dir", type=Path, default=LEDGER_DIR, help="ledger folder (private)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    add = sub.add_parser("add", help="append one event")
    kinds = add.add_subparsers(dest="kind", required=True)
    for kind, (required, optional) in KINDS.items():
        k = kinds.add_parser(kind)
        k.add_argument("--claim", help=HELP["claim"])
        k.add_argument("--corrects", help="id of the event this replaces (ev-000123)")
        for name in (*required, *optional, *COMMON):
            k.add_argument(f"--{name.replace('_', '-')}", dest=name, help=HELP.get(name))
    ls = sub.add_parser("list", help="events, by date")
    ls.add_argument("--claim")
    ls.add_argument("--kind", choices=list(KINDS))
    ls.add_argument("--all", action="store_true", help="include replaced and void events")
    ls.add_argument("--csv", type=Path, help="also write the rows to this CSV")
    du = sub.add_parser("due", help="maintenance dates the owner entered, soonest first")
    du.add_argument("--until", help="only items due on or before YYYY-MM-DD")
    du.add_argument("--claim")
    du.add_argument("--all", action="store_true", help="include items marked done")
    me = sub.add_parser("metrics", help="MOIC, XIRR, time to cash, concentration, cohorts")
    me.add_argument("--as-of", help="YYYY-MM-DD (default today, UTC)")
    me.add_argument("--settings", type=Path, default=SETTINGS)
    me.add_argument("--out", type=Path, help="report folder (default <dir>/reports)")
    it = sub.add_parser("import-tape", help="a loan tape CSV into the private tape table")
    it.add_argument("csv", type=Path)
    it.add_argument("--map", type=Path, required=True, help="YAML column mapping")
    it.add_argument("--tape", required=True, help="a label for this tape")
    md = sub.add_parser("merge-deal-ledger", help="copy an old deal_ledger.jsonl in, once")
    md.add_argument("src", type=Path, nargs="?", default=DERIVED / "deal_ledger.jsonl")
    rb = sub.add_parser("recovered", help="claims, invested and recovered by grade and "
                        "creditor type")  # fmt: skip
    rb.add_argument("--as-of", help="YYYY-MM-DD (default today, UTC)")
    co = sub.add_parser("compare", help="a tape's rows beside the ledger's claims")
    co.add_argument("--tape", required=True)
    co.add_argument("--as-of", help="YYYY-MM-DD (default today, UTC)")
    co.add_argument("--out", type=Path, help="CSV path (default <dir>/reports/tape_<label>.csv)")
    return ap


def _as_of(text: str | None) -> dt.date:
    return dt.date.fromisoformat(parse_date(text)) if text else dt.datetime.now(dt.UTC).date()


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    folder: Path = args.dir
    try:
        if args.cmd == "add":
            required, optional = KINDS[args.kind]
            fields = {k: getattr(args, k) for k in (*required, *optional, *COMMON)}
            row = add_event(args.kind, fields, claim=args.claim, corrects=args.corrects,
                            ledger_dir=folder)  # fmt: skip
            print(json.dumps(row, sort_keys=True))
            return 0
        events = read_jsonl(folder / EVENTS_FILE)
        if args.cmd == "list":
            rows = list_events(events, claim=args.claim, kind=args.kind,
                               include_replaced=args.all)  # fmt: skip
            print(table(rows))
            if args.csv:
                print(f"wrote {write_csv(rows, args.csv).as_posix()}")
        elif args.cmd == "due":
            until = dt.date.fromisoformat(parse_date(args.until)) if args.until else None
            print(table(due_items(events, until=until, include_done=args.all, claim=args.claim)))
        elif args.cmd == "metrics":
            as_of = _as_of(args.as_of)
            hurdle = load_settings(args.settings).get("hurdle_rate")
            m = metrics(events, as_of, None if hurdle is None else float(hurdle))
            out = args.out or folder / "reports"
            for name in ("book", "claims", "concentration", "cohorts"):
                print(f"\n{name} (as of {as_of.isoformat()})\n{table(m[name])}")
                write_csv(m[name], out / f"{name}_{as_of.isoformat()}.csv")
            print(f"\nwrote {out.as_posix()}/*_{as_of.isoformat()}.csv")
        elif args.cmd == "merge-deal-ledger":
            got = merge_deal_ledger(args.src, folder)
            print(json.dumps(got, sort_keys=True))
            return 0 if got["totals_match"] else 1
        elif args.cmd == "recovered":
            print(table(recovered_by(events, _as_of(args.as_of))))
        elif args.cmd == "import-tape":
            print(json.dumps(import_tape(args.csv, load_mapping(args.map), args.tape, folder)))
        else:
            rows = compare_tape(args.tape, events, read_jsonl(folder / TAPES_FILE),
                                _as_of(args.as_of))  # fmt: skip
            out = args.out or folder / "reports" / f"tape_{args.tape}.csv"
            print(table(rows))
            print(f"wrote {write_csv(rows, out).as_posix()}")
    except (ValueError, FileNotFoundError) as e:
        print(e, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
