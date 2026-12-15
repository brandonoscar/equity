"""Private deal ledger: what was paid for, spent on and collected from each claim. Append-only,
exact decimal arithmetic, no AI, no pricing: what to bid stays the buyer's call.

    uv run python -m equity.deal_ledger add --claim <claim_uid> --kind paid --amount 4500 \
        [--on 2026-12-20] [--category purchase] [--note "assignment signed"]
    uv run python -m equity.deal_ledger add --claim <claim_uid> --kind void --of <entry id> \
        --note "typed the wrong amount"
    uv run python -m equity.deal_ledger list [--claim <claim_uid>]
    uv run python -m equity.deal_ledger summary [--claim <claim_uid>] [--run NY]

The ledger is data/derived/deal_ledger.jsonl (git-ignored, like the contact log: claims name
people). One JSON line per entry, never edited or removed by this tool:

  id         the first 12 hex digits of the SHA-256 of the entry's other fields
  at         UTC time the entry was written
  claim_uid  the claim (a claim id of a match run, as the intake sheet's Record ID gives it)
  kind       paid       the price paid for the claim
             spent      a cost of working it (filing, service, title, attorney, travel ...)
             collected  money received on it (payment, garnishment, sale proceeds ...)
             void       cancels an earlier entry, named by its id (`of`); a correction is a void
                        and then a new entry
  amount     dollars, positive, at most two decimals, kept as text (none on a void)
  on         the date the money moved (default: the day it was written)
  category   optional label, e.g. filing or attorney for a cost
  note       free text

`summary` adds up each claim's entries that are not voided: paid, spent, collected, and net
(collected less paid and spent). With --run, the claim's amount in that run (claims.parquet)
is the face, and paid and collected are also given in cents on the dollar of face; a claim
the run does not hold, or holds with no amount, gets none.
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

from equity.matching.resolve import DERIVED

LEDGER = DERIVED / "deal_ledger.jsonl"
KINDS = ("paid", "spent", "collected", "void")
CENT = Decimal("0.01")


def read(path: Path = LEDGER) -> list[dict[str, Any]]:
    """Every ledger entry, oldest first."""
    if not path.exists():
        return []
    return [json.loads(x) for x in path.read_text().splitlines() if x.strip()]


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
        now: dt.datetime | None = None) -> dict[str, Any]:  # fmt: skip
    """Append one entry (never rewrites earlier lines) and return it."""
    if not claim_uid:
        raise ValueError("an entry needs a claim")
    if kind not in KINDS:
        raise ValueError(f"kind is one of {', '.join(KINDS)}")
    at = now or dt.datetime.now(dt.UTC)
    row: dict[str, Any] = {"at": at.isoformat(timespec="seconds"), "claim_uid": claim_uid,
                           "kind": kind, "category": category, "note": note}  # fmt: skip
    if kind == "void":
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
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a") as f:
        f.write(json.dumps(row, sort_keys=True) + "\n")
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
        lambda: {k: Decimal(0) for k in KINDS if k != "void"})  # fmt: skip
    count: dict[str, int] = defaultdict(int)
    dates: dict[str, list[str]] = defaultdict(list)
    for e in entries:
        if e["kind"] == "void" or e["id"] in voided:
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
    ls = sub.add_parser("list", help="every entry, oldest first")
    ls.add_argument("--claim")
    sm = sub.add_parser("summary", help="paid, spent, collected and net per claim")
    sm.add_argument("--claim")
    sm.add_argument("--run", help="a match run whose claim amounts are the face, e.g. NY")
    sm.add_argument("--derived", type=Path, default=DERIVED)
    for p in (a, ls, sm):
        p.add_argument("--ledger", type=Path, default=LEDGER)
    args = ap.parse_args(argv)
    try:
        if args.cmd == "add":
            row = add(args.claim, args.kind, args.amount, on=args.on, of=args.of,
                      category=args.category, note=args.note, path=args.ledger)  # fmt: skip
            print(json.dumps(row))
            return 0
        entries = [e for e in read(args.ledger)
                   if args.claim is None or e["claim_uid"] == args.claim]  # fmt: skip
        if args.cmd == "list":
            rows = entries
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
