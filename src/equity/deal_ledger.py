"""Private deal ledger: what was paid for, spent on and collected from each claim. Append-only,
exact decimal arithmetic, no AI, no pricing: what to bid stays the buyer's call.

    uv run python -m equity.deal_ledger add --claim <claim_uid> --kind paid --amount 4500 \
        [--on 2026-12-20] [--category purchase] [--note "assignment signed"]
    uv run python -m equity.deal_ledger add --claim <claim_uid> --kind void --of <entry id> \
        --note "typed the wrong amount"
    uv run python -m equity.deal_ledger list [--claim <claim_uid>]
    uv run python -m equity.deal_ledger summary [--claim <claim_uid>] [--run NY]
    uv run python -m equity.deal_ledger add --claim <claim_uid> --kind task \
        --responsible "J. Doe" --act "record the abstract in county 39035" [--due 2027-01-15]
    uv run python -m equity.deal_ledger add --claim <claim_uid> --kind done --of <task id> \
        --proof "recorded as instrument 2027-000123" [--on 2027-01-10]
    uv run python -m equity.deal_ledger tasks [--claim <claim_uid>] [--open]

Since piece 14 there is one ledger: entries are written into equity.ledger's
data/derived/ledger/ledger.jsonl (git-ignored, like the contact log: claims name people), each
entry verbatim under the line's deal_entry, beside the ledger fields that let its metrics
count it (paid is a purchase, spent a cost, collected a receipt). An older
data/derived/deal_ledger.jsonl is copied in, once, and checked for equal totals with
`uv run python -m equity.ledger merge-deal-ledger`; it is never changed. Read here, the ledger
shows its entries of these kinds only, entered by either tool. Each entry, never edited or
removed by this tool:

  id         the first 12 hex digits of the SHA-256 of the entry's other fields
  at         UTC time the entry was written
  claim_uid  the claim (a claim id of a match run, as the intake sheet's Record ID gives it)
  kind       paid       the price paid for the claim
             spent      a cost of working it (filing, service, title, attorney, travel ...)
             collected  money received on it (payment, garnishment, sale proceeds ...)
             task       an act someone is responsible for on the claim (no amount): who
                        (`responsible`), what (`act`) and, optionally, by when (`due`)
             done       the proof that a task was completed, named by its id (`of`): the
                        evidence as written (`proof`: a recording or filing number, a receipt,
                        a return of service), required
             void       cancels an earlier entry, named by its id (`of`); a correction is a void
                        and then a new entry
  amount     dollars, positive, at most two decimals, kept as text (none on a void, task or
             done)
  on         the date the money moved, or the task was completed (default: the day it was
             written)
  category   optional label, e.g. filing or attorney for a cost
  note       free text

`summary` adds up each claim's entries that are not voided: paid, spent, collected, and net
(collected less paid and spent); tasks and their proof are not money and are not added.
`tasks` lists each task with its responsible person, act and due date, and its completion
(the `done` entry's date and proof) or none; --open keeps the tasks with no completion. No
reminder is sent and no deadline is computed: the due date is what was written.

With `summary --run`, the claim's amount in that run (claims.parquet) is the face, and paid
and collected are also given in cents on the dollar of face; a claim the run does not hold,
or holds with no amount, gets none.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import sys
from collections import defaultdict
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

import duckdb

from equity import ledger as one_ledger
from equity.matching.resolve import DERIVED

LEDGER = one_ledger.LEDGER_DIR / one_ledger.EVENTS_FILE  # the one ledger
OLD_LEDGER = DERIVED / "deal_ledger.jsonl"  # before piece 14; copied in by merge-deal-ledger
KINDS = ("paid", "spent", "collected", "task", "done", "void")
MONEY = ("paid", "spent", "collected")
CENT = Decimal("0.01")


def read(path: Path = LEDGER) -> list[dict[str, Any]]:
    """Every entry of the ledger as this tool reads it, oldest first
    (equity.ledger.deal_entries)."""
    return one_ledger.deal_entries(one_ledger.read_jsonl(path))


def _amount(text: str) -> str:
    try:
        value = Decimal(str(text).replace(",", "").lstrip("$"))
    except InvalidOperation:
        raise ValueError(f"not an amount: {text!r}") from None
    if not value.is_finite() or value <= 0 or value != value.quantize(CENT):
        raise ValueError(f"an amount is positive with at most two decimals: {text!r}")
    return str(value.quantize(CENT))


def add(claim_uid: str, kind: str, amount: str | None = None, *, on: str | None = None,
        of: str | None = None, category: str = "", note: str = "", path: Path = LEDGER,
        now: dt.datetime | None = None, responsible: str | None = None,
        act: str | None = None, due: str | None = None,
        proof: str | None = None) -> dict[str, Any]:  # fmt: skip
    """Append one entry (never rewrites earlier lines) and return it."""
    if not claim_uid:
        raise ValueError("an entry needs a claim")
    if kind not in KINDS:
        raise ValueError(f"kind is one of {', '.join(KINDS)}")
    if kind != "task" and (responsible or act or due):
        raise ValueError("only a task names a responsible person, an act and a due date")
    if kind != "done" and proof:
        raise ValueError("only a done entry carries proof")
    at = now or dt.datetime.now(dt.UTC)
    row: dict[str, Any] = {"at": at.isoformat(timespec="seconds"), "claim_uid": claim_uid,
                           "kind": kind, "category": category, "note": note}  # fmt: skip
    if kind in ("task", "done") and amount is not None:
        raise ValueError(f"a {kind} entry has no amount")
    if kind == "task":
        if of is not None:
            raise ValueError("a task names no other entry")
        if not (responsible or "").strip() or not (act or "").strip():
            raise ValueError("a task needs a responsible person and an act")
        row |= {"responsible": responsible.strip() if responsible else "",
                "act": act.strip() if act else ""}  # fmt: skip
        if due:
            row["due"] = dt.date.fromisoformat(due).isoformat()
    elif kind == "done":
        if not (proof or "").strip():
            raise ValueError("a done entry needs proof of completion")
        entries = {e["id"]: e for e in read(path)}
        target = entries.get(of or "")
        if target is None or target["kind"] != "task" or target["claim_uid"] != claim_uid:
            raise ValueError(f"no task {of!r} of this claim to complete")
        voided = {e.get("of") for e in entries.values() if e["kind"] == "void"}
        if of in voided:
            raise ValueError(f"task {of} is void")
        if any(e["kind"] == "done" and e.get("of") == of and e["id"] not in voided
               for e in entries.values()):  # fmt: skip
            raise ValueError(f"task {of} is already done")
        row |= {"of": of, "proof": proof.strip() if proof else ""}
        row["on"] = dt.date.fromisoformat(on).isoformat() if on else at.date().isoformat()
    elif kind == "void":
        if amount is not None:
            raise ValueError("a void has no amount: it cancels the entry it names")
        entries = {e["id"]: e for e in read(path)}
        target = entries.get(of or "")
        if target is None:
            raise ValueError(f"no entry {of!r} to void")
        if target["kind"] == "void" or target["claim_uid"] != claim_uid:
            raise ValueError(f"entry {of} is a void or another claim's entry")
        if any(e["kind"] == "void" and e.get("of") == of for e in entries.values()):
            raise ValueError(f"entry {of} is already void")
        row["of"] = of
    else:
        if of is not None:
            raise ValueError("only a void names another entry")
        if amount is None:
            raise ValueError(f"a {kind} entry needs an amount")
        row["amount"] = _amount(amount)
        row["on"] = dt.date.fromisoformat(on).isoformat() if on else at.date().isoformat()
    row["id"] = hashlib.sha256(json.dumps(row, sort_keys=True).encode()).hexdigest()[:12]
    events = one_ledger.read_jsonl(path)
    one_ledger._append(path, [one_ledger.deal_event(row, events)])
    return row


def _faces(run: str, derived: Path, claims: set[str]) -> dict[str, Decimal]:
    path = derived / run.lower() / "claims.parquet"
    if not path.exists():
        raise FileNotFoundError(f"no claims.parquet in {path.parent} (run the match first)")
    rows = duckdb.connect().execute(
        "SELECT claim_uid, CAST(amount AS VARCHAR) FROM read_parquet(?) "
        "WHERE amount IS NOT NULL AND list_contains(?, claim_uid)",
        [str(path), sorted(claims)]).fetchall()  # fmt: skip
    return {str(u): Decimal(a) for u, a in rows if Decimal(a) > 0}


def summary(entries: list[dict[str, Any]], faces: dict[str, Decimal] | None = None
            ) -> list[dict[str, Any]]:  # fmt: skip
    """Per claim, its entries that are not voided added up; with faces, cents on the dollar."""
    voided = {e["of"] for e in entries if e["kind"] == "void"}
    sums: dict[str, dict[str, Decimal]] = defaultdict(
        lambda: {k: Decimal(0) for k in MONEY})  # fmt: skip
    count: dict[str, int] = defaultdict(int)
    dates: dict[str, list[str]] = defaultdict(list)
    for e in entries:
        if e["kind"] not in MONEY or e["id"] in voided:
            continue
        sums[e["claim_uid"]][e["kind"]] += Decimal(e["amount"])
        count[e["claim_uid"]] += 1
        dates[e["claim_uid"]].append(e["on"])
    out = []
    for uid in sorted(sums):
        s = sums[uid]
        row: dict[str, Any] = {"claim_uid": uid, "entries": count[uid],
                               "first_on": min(dates[uid]), "last_on": max(dates[uid])}  # fmt: skip
        row |= {k: str(v.quantize(CENT)) for k, v in s.items()}
        row["net"] = str((s["collected"] - s["paid"] - s["spent"]).quantize(CENT))
        face = (faces or {}).get(uid)
        if face is not None:
            row["face"] = str(face.quantize(CENT))
            row["paid_cents"] = str((s["paid"] * 100 / face).quantize(CENT))
            row["collected_cents"] = str((s["collected"] * 100 / face).quantize(CENT))
        out.append(row)
    return out


def tasks(entries: list[dict[str, Any]], open_only: bool = False) -> list[dict[str, Any]]:
    """Each task that is not voided, oldest first, with its completion (the done entry that is
    not voided: its date, proof and id) or None; open_only keeps those with none."""
    voided = {e["of"] for e in entries if e["kind"] == "void"}
    done = {e["of"]: e for e in entries if e["kind"] == "done" and e["id"] not in voided}
    out = []
    for e in entries:
        if e["kind"] != "task" or e["id"] in voided:
            continue
        d = done.get(e["id"])
        if open_only and d is not None:
            continue
        out.append({"id": e["id"], "claim_uid": e["claim_uid"], "at": e["at"],
                    "responsible": e["responsible"], "act": e["act"], "due": e.get("due"),
                    "completed": None if d is None else {
                        "on": d["on"], "proof": d["proof"], "id": d["id"]}})  # fmt: skip
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="equity.deal_ledger")
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("add", help="append one entry")
    a.add_argument("--claim", required=True)
    a.add_argument("--kind", required=True, choices=KINDS)
    a.add_argument("--amount", help="dollars, e.g. 4500 or 4500.00")
    a.add_argument("--on", help="date the money moved (YYYY-MM-DD; default today)")
    a.add_argument("--of", help="with --kind void: the id of the entry it cancels")
    a.add_argument("--category", default="")
    a.add_argument("--note", default="")
    a.add_argument("--responsible", help="with --kind task: who is responsible")
    a.add_argument("--act", help="with --kind task: the act to be done")
    a.add_argument("--due", help="with --kind task: by when, as written (YYYY-MM-DD)")
    a.add_argument("--proof", help="with --kind done: the evidence of completion")
    ls = sub.add_parser("list", help="every entry, oldest first")
    ls.add_argument("--claim")
    sm = sub.add_parser("summary", help="paid, spent, collected and net per claim")
    sm.add_argument("--claim")
    sm.add_argument("--run", help="a match run whose claim amounts are the face, e.g. NY")
    sm.add_argument("--derived", type=Path, default=DERIVED)
    tk = sub.add_parser("tasks", help="tasks with who, what, by when and their proof")
    tk.add_argument("--claim")
    tk.add_argument("--open", action="store_true", help="only tasks with no completion")
    for p in (a, ls, sm, tk):
        p.add_argument("--ledger", type=Path, default=LEDGER)
    args = ap.parse_args(argv)
    try:
        if args.cmd == "add":
            row = add(args.claim, args.kind, args.amount, on=args.on, of=args.of,
                      category=args.category, note=args.note, path=args.ledger,
                      responsible=args.responsible, act=args.act, due=args.due,
                      proof=args.proof)  # fmt: skip
            print(json.dumps(row))
            return 0
        entries = [e for e in read(args.ledger)
                   if args.claim is None or e["claim_uid"] == args.claim]  # fmt: skip
        if args.cmd == "list":
            rows = entries
        elif args.cmd == "tasks":
            rows = tasks(entries, args.open)
        else:
            claims = {e["claim_uid"] for e in entries}
            faces = _faces(args.run, args.derived, claims) if args.run else None
            rows = summary(entries, faces)
    except (FileNotFoundError, ValueError) as e:
        print(e, file=sys.stderr)
        return 1
    for r in rows:
        print(json.dumps(r, sort_keys=True))
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
