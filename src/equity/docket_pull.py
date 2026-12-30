"""Federal docket facts from CourtListener's REST API, for judgments a statistics file names.

The FJC Integrated Database gives a docket's court, office and number but no award, no
satisfaction and no holder (docs: intake screens, `needs_docket`). This pulls, for each such
docket, what CourtListener holds of it: the docket, its parties and attorneys, and its entries,
then lists the entries whose text says they are a judgment, a satisfaction, an assignment, a
writ or garnishment, a registration in another court, post-judgment discovery or a bankruptcy
(config/courtlistener.yaml). Amounts are quoted from judgment entries and documents with where
each was read; none is chosen or inferred. CourtListener holds only the entries that reached it
(RECAP uploads, court RSS feeds), so "none held" never means "none filed".

    uv run python -m equity.docket_pull pull --ref <FJC record id> [--ref ...]
    uv run python -m equity.docket_pull pull --intake <intake.csv>     # rows from the IDB
    uv run python -m equity.docket_pull status                         # requests counted

Every response is cached (data/derived/courtlistener/cache/), so a second run costs no
requests; --refresh re-reads the dockets named. Requests are paced under the account's limits
(a minute, an hour, a day) and counted in data/private/courtlistener_requests.jsonl, which
every run on the machine shares. When the hour's or the day's budget is spent the run
stops, writes what it has and says when to run again (or waits, with --wait). The token
comes from COURTLISTENER_TOKEN; when unset a placeholder goes out, which the cloud session's
proxy replaces with the saved token.

Output, per docket: dockets/<court>_<core>.json; for the run: docket_facts.csv.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from functools import cache
from pathlib import Path
from typing import Any

import yaml

from equity import intake_screen
from equity.lake_sync import Transport, urllib_transport

CONFIG = Path("config/courtlistener.yaml")
OUT = Path("data/derived/courtlistener")
LEDGER = Path("data/private/courtlistener_requests.jsonl")
SITE = "https://www.courtlistener.com"
# An FJC record id: <source>:us.<court>:<office>:<docket core>:<filed>#<judgment date>
_REF = re.compile(r"^(?P<source>[^:]+):us\.(?P<court>[a-z0-9]+):(?P<office>\w+):(?P<core>\d{7}):")


class BudgetSpent(RuntimeError):
    """The account's request budget is used up until `resume_at` (epoch seconds)."""

    def __init__(self, resume_at: float, why: str) -> None:
        super().__init__(why)
        self.resume_at = resume_at


@dataclass(frozen=True)
class Kind:
    kind: str
    pattern: re.Pattern[str]
    entry_only: bool = False  # match the entry's own description, not its documents' titles


@dataclass(frozen=True)
class Config:
    api: str
    per_minute: int
    per_hour: int
    per_day: int
    kinds: tuple[Kind, ...]
    amount: re.Pattern[str]
    holder_statement: re.Pattern[str]
    holder_not: re.Pattern[str]
    holder_types: tuple[str, ...]


@cache
def load(path: Path = CONFIG) -> Config:
    d = yaml.safe_load(path.read_text(encoding="utf-8"))
    return Config(
        api=d["api"].rstrip("/"),
        per_minute=int(d["limits"]["per_minute"]),
        per_hour=int(d["limits"]["per_hour"]),
        per_day=int(d["limits"]["per_day"]),
        kinds=tuple(
            Kind(k["kind"], re.compile(k["pattern"], re.I), bool(k.get("entry_only")))
            for k in d["entry_kinds"]
        ),
        amount=re.compile(d["amount_pattern"]),
        holder_statement=re.compile(d["holder"]["statement"], re.I),
        holder_not=re.compile(d["holder"]["not_statement"], re.I),
        holder_types=tuple(str(x) for x in d["holder"]["filer_types"]),
    )


@dataclass(frozen=True)
class Target:
    ref: str
    court: str
    office: str
    core: str

    @property
    def key(self) -> str:
        return f"{self.court}_{self.office}_{self.core}"


def parse_ref(ref: str) -> Target | None:
    m = _REF.match(ref.strip())
    if m is None:
        return None
    return Target(ref.strip(), m["court"], m["office"], m["core"])


def targets_from_intake(path: Path, sources: Iterable[str] | None = None) -> list[Target]:
    """Rows of an intake sheet whose record comes from a statistics file (the IDB)."""
    keep = tuple(sources or intake_screen.load().statistics_sources)
    with path.open(encoding="utf-8", newline="") as fh:
        refs = [r.get("Record ID", "") for r in csv.DictReader(fh)]
    out = [t for r in refs if r.startswith(keep) and (t := parse_ref(r)) is not None]
    return list({t.key: t for t in out}.values())


# --------------------------------------------------------------------------------------------
# Pacing


@dataclass
class Budget:
    """Rolling windows: a minute (always waited out), an hour (stop, or --wait) and a day (stop)."""

    per_minute: int
    per_hour: int
    per_day: int
    ledger: Path = LEDGER
    now: Callable[[], float] = time.time
    sleep: Callable[[float], None] = time.sleep
    wait: bool = False

    def _recent(self) -> list[float]:
        if not self.ledger.exists():
            return []
        cut = self.now() - 86400
        out = []
        for line in self.ledger.read_text(encoding="utf-8").splitlines():
            if line.strip() and (ts := float(json.loads(line)["ts"])) > cut:
                out.append(ts)
        return sorted(out)

    def take(self, url: str) -> None:
        """Wait for a free slot (or raise BudgetSpent), then record one request."""
        while True:
            recent = self._recent()
            now = self.now()
            for span, cap, name in ((86400, self.per_day, "day"), (3600, self.per_hour, "hour")):
                inside = [t for t in recent if t > now - span]
                if len(inside) >= cap:
                    resume = inside[len(inside) - cap] + span
                    if not self.wait or name == "day":  # --wait never sleeps out a whole day
                        raise BudgetSpent(resume, f"{len(inside)} requests in the last {name}")
                    self.sleep(max(1.0, resume - now))
                    break
            else:
                minute = [t for t in recent if t > now - 60]
                if len(minute) < self.per_minute:
                    break
                self.sleep(max(1.0, minute[len(minute) - self.per_minute] + 60 - now))
        self.ledger.parent.mkdir(parents=True, exist_ok=True)
        with self.ledger.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps({"ts": self.now(), "url": url}) + "\n")

    def used(self) -> dict[str, int]:
        recent = self._recent()
        now = self.now()
        return {
            "last_minute": sum(t > now - 60 for t in recent),
            "last_hour": sum(t > now - 3600 for t in recent),
            "last_day": len(recent),
        }


# --------------------------------------------------------------------------------------------
# Client


@dataclass
class Client:
    budget: Budget
    api: str = "https://www.courtlistener.com/api/rest/v4"
    cache_dir: Path = OUT / "cache"
    transport: Transport = urllib_transport
    token: str | None = None
    refresh: frozenset[str] = frozenset()  # cache keys of dockets to re-read
    live: int = 0  # requests made by this client
    log: Callable[[str], None] = field(default=print)

    def _path(self, url: str) -> Path:
        return self.cache_dir / f"{hashlib.sha256(url.encode()).hexdigest()[:32]}.json"

    def get(self, url: str, fresh: bool = False) -> dict[str, Any]:
        path = self._path(url)
        if path.exists() and not fresh:
            body: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))["body"]
            return body
        self.budget.take(url)
        self.live += 1
        token = self.token or os.environ.get("COURTLISTENER_TOKEN") or "proxy-injected"
        headers = {"Authorization": f"Token {token}", "Accept": "application/json"}
        try:
            raw = self.transport("GET", url, None, headers)
        except urllib.error.HTTPError as exc:
            if exc.code == 429:
                after = exc.headers.get("Retry-After") if exc.headers else None
                wait = float(after) if after and after.isdigit() else 3600.0
                raise BudgetSpent(time.time() + wait, "CourtListener answered 429") from exc
            raise
        body = json.loads(raw)
        path.parent.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(UTC).isoformat(timespec="seconds")
        path.write_text(json.dumps({"url": url, "fetched_at": stamp, "body": body}), "utf-8")
        return body

    def pages(self, url: str, fresh: bool = False) -> Iterator[dict[str, Any]]:
        next_url: str | None = url
        while next_url:
            page = self.get(next_url, fresh)
            yield from page.get("results") or []
            next_url = page.get("next")

    def url(self, endpoint: str, **params: str) -> str:
        return f"{self.api}/{endpoint}/?{urllib.parse.urlencode(params)}"


# --------------------------------------------------------------------------------------------
# Facts


def _texts(entry: Mapping[str, Any]) -> list[str]:
    docs = entry.get("recap_documents") or []
    out = [str(entry.get("description") or "")]
    out += [str(d.get("description") or "") for d in docs]
    return [t.strip() for t in out if t and t.strip()]


def kind_of(texts: Iterable[str], cfg: Config, own: str | None = None) -> str | None:
    """The first kind whose pattern matches; `own` is the entry's own description, the only
    text an entry_only kind reads (texts alone: all of them)."""
    texts = list(texts)
    for k in cfg.kinds:
        read = [own.strip()] if k.entry_only and own is not None else texts
        if any(k.pattern.search(t) for t in read):
            return k.kind
    return None


def amounts(entry: Mapping[str, Any], cfg: Config) -> list[dict[str, str]]:
    """Every dollar amount in a judgment entry's text and its documents' text, with where."""
    out = []
    n = entry.get("entry_number")
    for m in cfg.amount.finditer(str(entry.get("description") or "")):
        out.append({"amount": m.group(0), "where": f"entry {n} text"})
    for d in entry.get("recap_documents") or []:
        for m in cfg.amount.finditer(str(d.get("plain_text") or "")):
            where = f"entry {n} document {d.get('document_number')}"
            if d.get("attachment_number"):
                where += f" attachment {d['attachment_number']}"
            out.append({"amount": m.group(0), "where": f"{where} text"})
    return out


def _docket_match(rows: list[dict[str, Any]], t: Target) -> list[dict[str, Any]]:
    """Civil dockets of the target's office (CourtListener may hold criminal ones too)."""
    out = []
    for r in rows:
        number = str(r.get("docket_number") or "")
        office = str(r.get("federal_dn_office_code") or number.split(":", 1)[0])
        if "-cv-" in number.lower() and office == t.office:
            out.append(r)
    return out


def _attorneys(
    parties: list[dict[str, Any]], attorneys: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    by_url = {str(a.get("resource_uri")): a for a in attorneys}
    out = []
    for p in parties:
        types = [str(pt.get("name") or "") for pt in p.get("party_types") or []]
        reps = []
        for a in p.get("attorneys") or []:
            found = by_url.get(str(a.get("attorney")))
            if found is not None:
                reps.append({"name": found.get("name"), "contact": found.get("contact_raw")})
        out.append({"name": p.get("name"), "types": types, "attorneys": reps})
    return out


def pull_one(client: Client, t: Target, cfg: Config) -> dict[str, Any]:
    fresh = t.key in client.refresh
    out: dict[str, Any] = {"ref": t.ref, "court": t.court, "office": t.office, "core": t.core}
    url = client.url("dockets", court=t.court, docket_number_core=t.core)
    found = _docket_match(list(client.pages(url, fresh)), t)
    if len(found) != 1:
        out["status"] = "not_found" if not found else "ambiguous"
        out["candidates"] = [
            {"id": r.get("id"), "docket_number": r.get("docket_number")} for r in found
        ]
        return out
    d = found[0]
    did = str(d["id"])
    out.update(
        status="found",
        cl_docket_id=d["id"],
        url=SITE + str(d.get("absolute_url") or ""),
        docket_number=d.get("docket_number"),
        case_name=d.get("case_name"),
        case_name_full=d.get("case_name_full"),
        nature_of_suit=d.get("nature_of_suit"),
        date_filed=d.get("date_filed"),
        date_terminated=d.get("date_terminated"),
        date_last_filing=d.get("date_last_filing"),
    )
    parties = list(client.pages(client.url("parties", docket=did), fresh))
    lawyers = list(client.pages(client.url("attorneys", docket=did), fresh)) if parties else []
    out["parties"] = _attorneys(parties, lawyers)
    entries = list(
        client.pages(client.url("docket-entries", docket=did, order_by="entry_number"), fresh)
    )
    out.update(read_entries(entries, cfg))
    return out


def read_entries(entries: list[dict[str, Any]], cfg: Config) -> dict[str, Any]:
    """What the entries say: how many are held, those of a kind, and judgment amounts."""
    numbers = sorted(int(e["entry_number"]) for e in entries if e.get("entry_number") is not None)
    out: dict[str, Any] = {"entries_held": len(entries)}
    out["entry_numbers_held"] = f"{numbers[0]}-{numbers[-1]}" if numbers else None
    events, stated = [], []
    for e in entries:
        texts = _texts(e)
        kind = kind_of(texts, cfg, own=str(e.get("description") or ""))
        if kind is None:
            continue
        docs = e.get("recap_documents") or []
        events.append(
            {
                "kind": kind,
                "entry": e.get("entry_number"),
                "date": e.get("date_filed"),
                "text": " | ".join(texts)[:500],
                "document_available": any(bool(x.get("is_available")) for x in docs),
            }
        )
        if kind == "judgment":
            stated += amounts(e, cfg)
    out["events"] = events
    out["amounts_stated"] = stated
    return out


def recent_entries(
    client: Client, docket_id: str, since: str, cfg: Config, max_pages: int = 6
) -> tuple[list[dict[str, Any]], bool]:
    """A known docket's entries, newest first, one request a page, back to its judgment: stops at
    a page that ends before `since` once a judgment entry was seen. Also: were all read?"""
    url: str | None = client.url(
        "docket-entries", docket=docket_id, order_by="-recap_sequence_number"
    )
    entries: list[dict[str, Any]] = []
    seen = False
    for _ in range(max_pages):
        page = client.get(str(url))
        rows = page.get("results") or []
        entries += rows
        seen = seen or any(
            kind_of(_texts(e), cfg, own=str(e.get("description") or "")) == "judgment" for e in rows
        )
        url = page.get("next")
        dates = [str(e["date_filed"]) for e in rows if e.get("date_filed")]
        if not url or (seen and dates and min(dates) < since):
            break
    return entries, url is None


SUMMARY = (
    "ref",
    "status",
    "court",
    "docket_number",
    "case_name",
    "url",
    "date_filed",
    "date_terminated",
    "date_last_filing",
    "entries_held",
    "entry_numbers_held",
    "judgment_entries",
    "amounts_stated",
    "satisfaction",
    "assignment",
    "execution",
    "registration",
    "post_judgment_discovery",
    "bankruptcy",
    "plaintiff_attorneys",
)


def summary_row(f: Mapping[str, Any]) -> dict[str, str]:
    row = {k: "" if f.get(k) is None else str(f.get(k)) for k in SUMMARY}
    if f.get("status") != "found":
        return row
    events = f.get("events") or []

    def listed(kind: str) -> str:
        hits = [f"#{e['entry'] or '?'} {e['date']}" for e in events if e["kind"] == kind]
        return "; ".join(hits) or "none held"

    row["judgment_entries"] = listed("judgment")
    for kind in (
        "satisfaction",
        "assignment",
        "execution",
        "registration",
        "post_judgment_discovery",
        "bankruptcy",
    ):
        row[kind] = listed(kind)
    row["amounts_stated"] = "; ".join(
        f"{a['amount']} ({a['where']})" for a in f.get("amounts_stated") or []
    )
    lawyers = [
        f"{a['name']}"
        for p in f.get("parties") or []
        if any(t.strip().lower() == "plaintiff" for t in p["types"])
        for a in p["attorneys"]
    ]
    row["plaintiff_attorneys"] = "; ".join(dict.fromkeys(lawyers))
    return row


def pull(
    client: Client,
    targets: list[Target],
    out: Path = OUT,
    cfg: Config | None = None,
    log: Callable[[str], None] = print,
) -> dict[str, Any]:
    """Pull each target, write its JSON and the run's CSV. Stops cleanly when the budget is out."""
    cfg = cfg or load()
    (out / "dockets").mkdir(parents=True, exist_ok=True)
    done: list[dict[str, Any]] = []
    left: list[str] = []
    resume_at: float | None = None
    for i, t in enumerate(targets):
        try:
            facts = pull_one(client, t, cfg)
        except BudgetSpent as exc:
            left = [x.ref for x in targets[i:]]
            resume_at = exc.resume_at
            log(f"stopped: {exc}; {len(left)} dockets left")
            break
        (out / "dockets" / f"{t.key}.json").write_text(json.dumps(facts, indent=2), "utf-8")
        done.append(facts)
        log(f"{t.court} {t.office}:{t.core}: {facts['status']}")
    with (out / "docket_facts.csv").open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=SUMMARY)
        w.writeheader()
        w.writerows(summary_row(f) for f in done)
    report: dict[str, Any] = {
        "pulled": len(done),
        "found": sum(f["status"] == "found" for f in done),
        "requests": client.live,
        "left": left,
    }
    if resume_at is not None:
        report["resume_at"] = datetime.fromtimestamp(resume_at, UTC).isoformat(timespec="minutes")
    return report


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="equity.docket_pull", description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("pull", help="pull dockets for FJC record ids")
    p.add_argument("--ref", action="append", default=[], help="an FJC record id (repeatable)")
    p.add_argument("--intake", type=Path, help="an intake CSV: its rows from the IDB")
    p.add_argument("--out", type=Path, default=OUT)
    p.add_argument("--refresh", action="store_true", help="re-read the named dockets")
    p.add_argument(
        "--wait",
        action="store_true",
        help="wait out the hourly limit instead of stopping (the daily one always stops)",
    )
    sub.add_parser("status", help="requests counted in the last minute and hour")
    args = ap.parse_args(argv)
    cfg = load()
    budget = Budget(cfg.per_minute, cfg.per_hour, cfg.per_day, wait=getattr(args, "wait", False))
    if args.cmd == "status":
        limits = {"per_minute": cfg.per_minute, "per_hour": cfg.per_hour, "per_day": cfg.per_day}
        print(json.dumps({**budget.used(), **limits}))
        return 0
    targets = [t for r in args.ref if (t := parse_ref(r)) is not None]
    bad = [r for r in args.ref if parse_ref(r) is None]
    if bad:
        print(f"not an FJC record id: {bad}", file=sys.stderr)
        return 2
    if args.intake:
        targets += targets_from_intake(args.intake)
    targets = list({t.key: t for t in targets}.values())
    if not targets:
        print("nothing to pull", file=sys.stderr)
        return 2
    keys = frozenset(t.key for t in targets) if args.refresh else frozenset()
    client = Client(budget, api=cfg.api, cache_dir=args.out / "cache", refresh=keys)
    print(json.dumps(pull(client, targets, args.out, cfg), indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
