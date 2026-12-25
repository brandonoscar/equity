"""Pennsylvania prothonotaries on C-Track's public portal: judgments by the day they were entered.

A county's C-Track portal (Thomson Reuters; config/courts_state/pa.<county>.civil_judgments.yaml,
platform ctrack_judgments) reads its judgment index from a JSON API that answers without a login,
key or CAPTCHA:

    GET <api>courts/cms/judgments?judgmentDateFrom=..&judgmentDateTo=..&size=500&page=N
        every judgment index entry of those days: type, status, amount, creditors, debtors, case
    GET <api>courts/cms/cases?caseHeader.filedDateFrom=..&caseHeader.filedDateTo=..
        the cases filed on those days, with the county's classification and a closed flag
    GET <api>courts/<court>/cms/cases/<case>[/judgments | /parties | /docketentries]
        one case, all its index entries, its parties with addresses, its docket

What an entry is depends on its type (config `types`):
    judgment        a judgment or lien for an amount; entries of one case with one date and
                    amount are one judgment, owed by every debtor named
    assigned, execution_issued, revived
                    a step on the case's latest earlier judgment against one of the same debtors:
                    a judgment_event, never a second debt. An assignment names the new holder
    amended         a new amount for a lien already indexed: data_issue 'judgment_amount_amended'
    ignore          no judgment (waivers of lien, writs of scire facias, lis pendens, awards and
                    verdicts before judgment is entered on them)
A type the config does not name is a data_issue 'judgment_type_unmapped'.

A judgment of the same amount against the same debtor as an earlier one on the case is the
earlier one entered again: data_issue 'judgment_row_repeated'. One of another amount stays a
judgment of its own, with a data_issue 'case_has_earlier_judgment' (a municipal claim and the
default judgment on it, or an order reassessing damages): TODO(Brandon), whether to count both.
Entries carried over from the county's earlier system have the status 'Migrated', which does not
say whether they are paid.

Requests per kept case: the index gives no addresses and no end dates, so each case gets one more
request. An open case: its parties, for their addresses. A case that is closed, or whose
judgment's status is an end (config `end_statuses`), its docket instead, for the date of the
satisfaction, release or vacating (docket types and dates are kept, never descriptions). Of open
cases carried over, 22 of 22 sampled on 2026-12-22 had no satisfaction on their docket, and of
closed ones 16 of 16 had one. A case filed before the week, or with a step entry, is also asked for
all its index entries.

Partitions: one per week (seven days from first_day), newest first, by the day the judgment was
entered. A satisfaction entered later shows when its week is fetched again.

Left out (config excluded_words): family and orphans' court (repo policy), criminal cost
judgments (TODO(Brandon), as in.hamilton). Parties the portal marks non-public are not stored.

Rows per kept case: court_case (court pa.<county>.ccp), party with its address and case_party,
and per judgment: judgment, judgment_detail, judgment_obligor, claim_holder, judgment_lien_filing
(42 Pa.C.S. 4303(a): a judgment of the Court of Common Pleas is a lien on the debtor's real
property in the county once entered and indexed) and judgment_event.
"""

from __future__ import annotations

import json
import re
import urllib.parse
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any, ClassVar
from zoneinfo import ZoneInfo

import yaml

from equity.adapters.base import Adapter, Fetched, FetchRequest, HealthReport, NormalizedRow
from equity.adapters.countysuite import (
    COURT_LEVELS,
    COURTS_DIR,
    ENTRY_METHODS,
    FILING_KINDS,
    JUDGMENT_TYPES,
    Category,
    config_paths,
    key,
    money,
    role_of,
    text,
)
from equity.adapters.http import PoliteClient
from equity.adapters.rows import RecordContext, canonical_json
from equity.adapters.state_parcels import normalized_address
from equity.config import source_params
from equity.matching.orgs import classify, clean
from equity.schema.ids import stable_id

PLATFORM = "ctrack_judgments"
ZONE = "America/New_York"  # looked up when used: Windows has no zone data at import
# 500 is the portal's most (1,000 answers HTTP 500), and a search counts at most SEARCH_CAP.
PAGE_SIZE = 500
SEARCH_CAP = 10_000
WEEK = timedelta(days=7)
STEPS = ("assigned", "execution_issued", "revived")
KINDS = ("judgment", *STEPS, "amended", "ignore")
ENDS = ("satisfied", "vacated", "partial_satisfaction")
# Docket entry type and subtype words that end a judgment. A garnishment dissolved or satisfied
# is the garnishment's end.
END_WORDS = (("SATISF", "satisfied"), ("RELEASE", "satisfied"), ("VACAT", "vacated"),
             ("STRIKE", "vacated"), ("STRICKEN", "vacated"))  # fmt: skip
NOT_END_WORDS = ("GARNISHMENT", "PARTIAL", "REVOKED")
_CITY_LINE = re.compile(r"^(?P<city>.+?),?\s+(?P<st>[A-Z]{2})\b\s*(?P<zip>\d{5})?")


@dataclass(frozen=True)
class CTrackConfig:
    path: Path
    source_id: str
    county: str
    fips: str
    api_url: str
    portal_url: str
    court_uuid: str
    first_day: date
    classes: tuple[tuple[str, Category], ...]
    types: Mapping[str, tuple[str, str | None]]  # type -> (kind, entry method)
    end_statuses: Mapping[str, str]
    excluded_words: tuple[str, ...]
    terms: Mapping[str, Any]

    def category(self, classification: str) -> Category | None:
        """The first configured prefix the case's classification starts with."""
        k = key(classification)
        return next((c for prefix, c in self.classes if k.startswith(prefix)), None)

    def excluded(self, classification: str) -> bool:
        k = key(classification)
        return any(w in k for w in self.excluded_words)

    def kind(self, entry: Mapping[str, Any]) -> str | None:
        found = self.types.get(key(entry["type"]))
        return found[0] if found else None


def load_config(path: Path) -> CTrackConfig:
    d = yaml.safe_load(path.read_text(encoding="utf-8"))
    if d.get("platform") != PLATFORM:
        raise ValueError(f"{path}: platform is not {PLATFORM}")
    classes: list[tuple[str, Category]] = []
    for name, spec in d["case_classes"].items():
        c = Category(**(spec or {}))
        if c.court_level not in COURT_LEVELS or c.entry_method not in ENTRY_METHODS:
            raise ValueError(f"{path}: {name!r}: unknown court_level or entry_method")
        if c.filing_kind not in FILING_KINDS or c.judgment_type not in JUDGMENT_TYPES:
            raise ValueError(f"{path}: {name!r}: unknown filing_kind or judgment_type")
        classes.append((key(name), c))
    types: dict[str, tuple[str, str | None]] = {}
    for kind, names in d["types"].items():
        if kind not in KINDS:
            raise ValueError(f"{path}: types are {KINDS}")
        for name, method in (names if isinstance(names, dict) else dict.fromkeys(names)).items():
            if method is not None and method not in ENTRY_METHODS:
                raise ValueError(f"{path}: {name!r}: unknown entry method")
            types[key(name)] = (kind, method)
    ends = {key(k): str(v) for k, v in d["end_statuses"].items()}
    if any(v not in ENDS for v in ends.values()):
        raise ValueError(f"{path}: end_statuses map to {ENDS}")
    fips = str(d["fips"])
    if not re.fullmatch(r"42\d{3}", fips):
        raise ValueError(f"{path}: fips is a Pennsylvania county code")
    return CTrackConfig(
        path=path, source_id=str(d["source_id"]), county=str(d["county"]), fips=fips,
        api_url=str(d["api_url"]), portal_url=str(d["portal_url"]),
        court_uuid=str(d["court_uuid"]), first_day=date.fromisoformat(str(d["first_day"])),
        classes=tuple(classes), types=types, end_statuses=ends,
        excluded_words=tuple(key(x) for x in d["excluded_words"]), terms=d["terms"],
    )  # fmt: skip


# -- fields -------------------------------------------------------------------------------
def index_day(v: Any) -> date:
    """A judgment's date is a local midnight written in UTC ('2024-04-01T04:00:00.000+00:00', some
    old summer dates an hour off): the day it prints is the day meant."""
    return date.fromisoformat(str(v)[:10])


def local_day(v: Any) -> date | None:
    """A filing's moment in UTC -> the day in Pennsylvania."""
    if not v:
        return None
    return datetime.fromisoformat(str(v)).astimezone(ZoneInfo(ZONE)).date()


def names(parties: Any) -> list[str]:
    """'LAST, FIRST' for people (the portal's sort name), an organization's name as it is."""
    out = [text(p["partyActorInstance"].get("sortName")) for p in parties or []]
    return sorted({n for n in out if clean(n)})


def read_entry(j: Mapping[str, Any]) -> dict[str, Any]:
    """The kept fields of one index entry."""
    amount = money(j.get("judgmentAmount")) or None
    return {"date": index_day(j["judgmentDate"]).isoformat(), "type": text(j.get("judgmentType")),
            "status": text(j.get("judgmentStatus")), "amount": str(amount) if amount else None,
            "creditors": names(j.get("forParties")),
            "debtors": names(j.get("againstParties"))}  # fmt: skip


def read_case(h: Mapping[str, Any]) -> dict[str, Any]:
    filed = local_day(h.get("filedDate"))
    return {"id": h["caseInstanceUUID"], "number": text(h["caseNumber"]),
            "class": text(h.get("caseClassification")), "closed": bool(h.get("closedFlag")),
            "filed": filed.isoformat() if filed else None}  # fmt: skip


def address(printed: str) -> dict[str, Any] | None:
    """'12 ELM ST\\nWASHINGTON PA 15301' as an address row; None when no line is 'City ST ZIP'."""
    lines = [text(x) for x in printed.splitlines() if text(x)]
    for i in range(len(lines) - 1, -1, -1):
        m = _CITY_LINE.match(lines[i])
        if m is not None:
            return normalized_address(" ".join(lines[:i]) or None, m.group("city"),
                                      m.group("st"), m.group("zip"))  # fmt: skip
    return None


def end_of(docket_entry: str) -> str | None:
    """What a docket entry's type and subtype do to the case's judgment, if they end it."""
    k = key(docket_entry)
    if any(w in k for w in NOT_END_WORDS):
        return None
    return next((event for word, event in END_WORDS if word in k), None)


# -- judgments ----------------------------------------------------------------------------
@dataclass(frozen=True)
class Judgment:
    """One judgment: a case's judgment entries of one date and amount."""

    entered: date
    amount: Decimal | None
    entries: tuple[Mapping[str, Any], ...]

    @property
    def uid(self) -> str:
        return f"J{self.entered.isoformat()}:{self.amount if self.amount is not None else 'none'}"

    @property
    def debtors(self) -> list[str]:
        return sorted({n for e in self.entries for n in e["debtors"]})

    @property
    def creditors(self) -> list[str]:
        return sorted({n for e in self.entries for n in e["creditors"]})

    def against(self, debtors: Sequence[str]) -> bool:
        return bool({clean(n) for n in self.debtors} & {clean(n) for n in debtors})


def group_judgments(entries: Sequence[Mapping[str, Any]]) -> list[Judgment]:
    """Judgment entries -> judgments, oldest first."""
    found: dict[tuple[str, str], list[Mapping[str, Any]]] = {}
    for e in entries:
        found.setdefault((e["date"], e["amount"] or ""), []).append(e)
    return [Judgment(date.fromisoformat(day), Decimal(amount) if amount else None, tuple(rows))
            for (day, amount), rows in sorted(found.items())]  # fmt: skip


def target_of(step: Mapping[str, Any], judgments: Sequence[Judgment]) -> Judgment | None:
    """The judgment a step is on: the latest entered by then against one of its debtors, of the
    step's own amount when there is one."""
    on = date.fromisoformat(step["date"])
    mine = [j for j in judgments if j.entered <= on and j.against(step["debtors"])]
    exact = [j for j in mine if step["amount"] and str(j.amount) == step["amount"]]
    found = exact or mine
    return found[-1] if found else None


class CTrackJudgments(Adapter):
    """Base class; adapter_for() makes one subclass per county config."""

    source_id: ClassVar[str] = "ctrack_judgments.base"
    adapter_version: ClassVar[str] = "1"
    access_method: ClassVar[str] = "api"
    pii_fields: ClassVar[tuple[str, ...]] = ("name", "address", "debtors", "creditors")
    config: ClassVar[CTrackConfig]

    def __init__(self, client: PoliteClient | None = None) -> None:
        params = source_params(self.source_id)
        self.client = client or PoliteClient(
            min_interval_s=float(params["min_interval_s"]), timeout_s=120.0, retries=4,
            backoff_s=10.0,
        )  # fmt: skip

    def source_row(self) -> Mapping[str, Any]:
        t = self.config.terms
        return {
            "source_id": self.source_id, "kind": "court", "jurisdiction": self.config.fips,
            "access_method": self.access_method, "base_url": self.config.portal_url,
            "terms_url": t["url"], "terms_summary": str(t["summary"]),
            "terms_checked_on": t["checked_on"], "robots_checked_on": t["robots_checked_on"],
            "cost_model": t["cost_model"],
        }  # fmt: skip

    # -- fetching -------------------------------------------------------------------------
    def partitions(self) -> Iterator[dict[str, str]]:
        """One partition per seven days from first_day, through today, newest first."""
        today = self.client.now().astimezone(ZoneInfo(ZONE)).date()
        weeks = (today - self.config.first_day) // WEEK
        for n in range(weeks, -1, -1):
            yield {"week": (self.config.first_day + n * WEEK).isoformat()}

    def _json(self, path: str) -> dict[str, Any]:
        resp = self.client.get(self.config.api_url + path)
        if resp.status != 200:
            raise RuntimeError(f"{self.source_id}: HTTP {resp.status} on {path}")
        data = json.loads(resp.content)
        if not isinstance(data, dict) or data.get("error") or "threadIdentifier" in data:
            raise RuntimeError(f"{self.source_id}: an error answer on {path}")
        return data

    def _all(self, path: str, query: Mapping[str, str] | None = None) -> list[dict[str, Any]]:
        """Every page of a list."""
        out: list[dict[str, Any]] = []
        page = 0
        while True:
            q = {**(query or {}), "size": str(PAGE_SIZE), "page": str(page)}
            data = self._json(f"{path}?{urllib.parse.urlencode(q)}")
            if "page" not in data:
                raise RuntimeError(f"{self.source_id}: {path} answered no page count")
            total = int(data["page"]["totalElements"])
            if total >= SEARCH_CAP:
                raise RuntimeError(f"{self.source_id}: {path} is at the {SEARCH_CAP} cap")
            out.extend((data.get("_embedded") or {}).get("results") or [])
            page += 1
            if page >= int(data["page"]["totalPages"]):
                break
        if len(out) != total:
            raise RuntimeError(f"{self.source_id}: {path} gave {len(out)} of {total} rows")
        return out

    def _between(self, path: str, field: str, first: date, last: date) -> list[dict[str, Any]]:
        return self._all(path, {f"{field}From": f"{first.isoformat()}T00:00:00.000Z",
                                f"{field}To": f"{last.isoformat()}T23:59:59.999Z"})  # fmt: skip

    def _case_url(self, case_id: str) -> str:
        return f"courts/{self.config.court_uuid}/cms/cases/{case_id}"

    def entries(self, first: date, last: date) -> list[dict[str, Any]]:
        return self._between("courts/cms/judgments", "judgmentDate", first, last)

    def fetch(self, request: FetchRequest) -> Fetched:
        """params: week (its first day); limit (fixtures: the first N kept cases)."""
        cfg = self.config
        first = date.fromisoformat(request.params["week"])
        limit = int(request.params["limit"]) if request.params.get("limit") else None
        last = first + WEEK - timedelta(days=1)
        index = self.entries(first, last)
        # Most entries are liens that open a case of their own the same week.
        listed = {
            c["caseHeader"]["caseInstanceUUID"]: read_case(c["caseHeader"])
            for c in self._between("courts/cms/cases", "caseHeader.filedDate", first, last)
        }
        by_case: dict[tuple[str, str], list[dict[str, Any]]] = {}
        for j in index:
            entry = read_entry(j)
            if cfg.kind(entry) != "ignore":
                h = j["caseHeader"]
                by_case.setdefault((h["caseNumber"], h["caseInstanceUUID"]), []).append(entry)
        kept: list[dict[str, Any]] = []
        excluded = 0
        for (_, case_id), rows in sorted(by_case.items()):
            if limit is not None and len(kept) >= limit:
                break
            case = listed.get(case_id) or read_case(
                self._json(self._case_url(case_id))["caseHeader"]
            )
            if cfg.excluded(case["class"]):
                excluded += 1
                continue
            kept.append(self._details(case, rows, first))
        url = f"{cfg.portal_url}?week={first.isoformat()}"
        if limit is not None:
            url += f"&limit={limit}"
        body = {"week": first.isoformat(), "listed": len(index), "excluded_cases": excluded,
                "cases": kept}  # fmt: skip
        return Fetched(self.source_id, url, self.client.now(), 200, canonical_json(body),
                       "application/json")  # fmt: skip

    def _details(self, case: dict[str, Any], rows: list[dict[str, Any]],
                 first: date) -> dict[str, Any]:  # fmt: skip
        """The case with its week's entries, and what else its judgments need."""
        cfg, base = self.config, self._case_url(case["id"])
        out: dict[str, Any] = {**case, "entries": rows, "history": [], "parties": [], "docket": []}
        steps = any(cfg.kind(r) in STEPS for r in rows)
        if steps or not case["filed"] or case["filed"] < first.isoformat():
            out["history"] = [
                e for j in self._all(f"{base}/judgments")
                if cfg.kind(e := read_entry(j)) == "judgment"
            ]  # fmt: skip
        if case["closed"] or any(key(r["status"]) in cfg.end_statuses for r in rows):
            for d in self._all(f"{base}/docketentries"):
                what = f"{text(d.get('docketEntryType'))} | {text(d.get('docketEntrySubType'))}"
                on = local_day(d.get("filedDate"))
                if end_of(what) and on is not None:
                    out["docket"].append({"entry": what, "date": on.isoformat()})
        elif any(cfg.kind(r) == "judgment" for r in rows):
            for p in self._all(f"{base}/parties"):
                h = p["partyHeader"]
                name = text((h.get("partyActorInstance") or {}).get("sortName"))
                if name and not p.get("nonPublicFlag"):
                    out["parties"].append({
                        "name": name, "role": text(h.get("partySubType")),
                        "address": str((p.get("address") or {}).get("formattedAddress") or ""),
                    })  # fmt: skip
        return out

    @classmethod
    def scrub_fixture(cls, content: bytes) -> bytes:
        from equity.adapters.record import pseudonym

        data = json.loads(content)
        for c in data["cases"]:
            c["id"] = f"case-{c['number']}"
            for p in c["parties"]:
                p["name"] = pseudonym("name", p["name"])
                p["address"] = pseudonym("address", p["address"]) if p["address"] else ""
            for e in c["entries"] + c["history"]:
                for side in ("creditors", "debtors"):
                    e[side] = sorted(pseudonym("name", n) for n in e[side])
        return canonical_json(data)

    def health(self) -> HealthReport:
        last = self.client.now().astimezone(ZoneInfo(ZONE)).date()
        try:
            rows = self.entries(last - WEEK, last)
        except (RuntimeError, OSError, ValueError) as exc:
            return HealthReport(self.source_id, False, self.client.now(), repr(exc))
        shape = tuple(sorted(rows[0])) if rows else ()
        return HealthReport(self.source_id, bool(rows), self.client.now(),
                            f"{len(rows)} index entries in the last week", shape)  # fmt: skip

    # -- normalizing ----------------------------------------------------------------------
    def normalize(self, fetched: Fetched) -> Iterator[NormalizedRow]:
        for c in json.loads(fetched.content)["cases"]:
            yield from self._case(fetched, c)

    def _case(self, fetched: Fetched, c: Mapping[str, Any]) -> Iterator[NormalizedRow]:
        cfg = self.config
        number = c["number"]
        uid = f"pa.{cfg.county.lower()}:{number}"
        ctx = RecordContext(fetched, cfg.fips, number, "ctrack_case", c)

        def issue(code: str, table: str, **detail: Any) -> NormalizedRow:
            return ctx.fact("data_issue", issue_code=code, target_table=table,
                            detail={"case_uid": uid, **detail})  # fmt: skip

        yield ctx.source_record()
        yield ctx.fact(
            "court_case", case_uid=uid, court_id=f"pa.{cfg.county.lower()}.ccp",
            case_number_raw=number, case_number_norm=number, case_type=c["class"] or None,
            nature_of_suit=None, filed_on=date.fromisoformat(c["filed"]) if c["filed"] else None,
            closed_on=None, status="closed" if c["closed"] else "open",
        )  # fmt: skip
        cat = cfg.category(c["class"])
        if cat is None:
            yield issue("case_category_unmapped", "court_case", category=c["class"])
            cat = Category()

        kinds: dict[str, list[Mapping[str, Any]]] = {}
        for e in c["entries"]:
            kind = cfg.kind(e)
            if kind is None:
                yield issue("judgment_type_unmapped", "judgment", type=e["type"], date=e["date"])
            else:
                kinds.setdefault(kind, []).append(e)
        for e in kinds.get("amended", []):
            yield issue("judgment_amount_amended", "judgment", date=e["date"], amount=e["amount"])
        mine = group_judgments(kinds.get("judgment", []))
        everything = group_judgments(c["history"]) or mine
        new: list[Judgment] = []
        for j in mine:
            earlier = [x for x in everything if x.entered < j.entered and x.against(j.debtors)]
            if j.amount is not None and any(x.amount == j.amount for x in earlier):
                yield issue("judgment_row_repeated", "judgment", judgment=j.uid)
                continue
            if any(x.amount is not None for x in earlier) and j.amount is not None:
                yield issue("case_has_earlier_judgment", "judgment", judgment=j.uid,
                            earlier=[x.uid for x in earlier])  # fmt: skip
            new.append(j)
        steps = [(k, e, target_of(e, everything)) for k in STEPS for e in kinds.get(k, [])]
        on_ours = [(k, e, t) for k, e, t in steps if t is not None and t.entered >= cfg.first_day]

        parties: dict[tuple[str, str], str] = {}
        addresses: dict[str, dict[str, Any]] = {}
        for p in c["parties"]:
            ck = clean(p["name"])
            if ck:
                parties.setdefault((role_of(p["role"]), ck), p["name"])
                if (adr := address(p["address"])) is not None:
                    addresses.setdefault(ck, adr)
        for j in new:
            parties.update({("debtor", clean(n)): n for n in j.debtors})
            parties.update({("creditor", clean(n)): n for n in j.creditors})
        for kind, e, _ in on_ours:
            if kind == "assigned":
                parties.update({("creditor", clean(n)): n for n in e["creditors"]})
        for (role, ck), name in sorted(parties.items()):
            yield from self._party(ctx, uid, role, name, addresses.get(ck))

        for j in new:
            yield from self._judgment(ctx, uid, cat, j)
            yield from self._end(ctx, uid, c, j)
        seen: set[tuple[str, str, str]] = set()
        for kind, e, target in steps:
            if target is None:
                yield issue("judgment_step_without_judgment", "judgment_event", step=e["type"],
                            date=e["date"])  # fmt: skip
            elif target.entered < cfg.first_day:
                yield issue("judgment_step_before_window", "judgment_event", step=e["type"],
                            date=e["date"], judgment=target.uid)  # fmt: skip
            elif (kind, e["date"], target.uid) not in seen:
                seen.add((kind, e["date"], target.uid))
                yield ctx.fact(
                    "judgment_event", judgment_uid=f"{uid}:{target.uid}", event=kind,
                    event_date=date.fromisoformat(e["date"]), amount=money(e["amount"]),
                )  # fmt: skip
        holders = {(f"{uid}:{t.uid}", e["date"], clean(n))
                   for k, e, t in on_ours if k == "assigned" and t is not None
                   for n in e["creditors"]}  # fmt: skip
        for jid, on, ck in sorted(holders):
            yield self._holder(ctx, uid, jid, ck, date.fromisoformat(on), "recorded_assignment",
                               "unknown")  # fmt: skip

    def _holder(self, ctx: RecordContext, uid: str, jid: str, ck: str, since: date, via: str,
                holder_type: str) -> NormalizedRow:  # fmt: skip
        return ctx.fact(
            "claim_holder", claim_uid=jid, claim_kind="judgment",
            holder_party_id=stable_id(self.source_id, uid, "creditor", ck),
            holder_type=holder_type, held_from=since, via=via, via_uid=None,
            attorney_party_id=None,
        )  # fmt: skip

    def _judgment(self, ctx: RecordContext, uid: str, cat: Category,
                  j: Judgment) -> Iterator[NormalizedRow]:  # fmt: skip
        cfg = self.config
        jid = f"{uid}:{j.uid}"
        methods = [m for e in j.entries if (m := cfg.types[key(e["type"])][1])]
        if methods and cat.entry_method == "unknown":
            cat = replace(cat, entry_method=sorted(methods)[0])
        yield ctx.fact(
            "judgment", judgment_uid=jid, case_uid=uid, entered_on=j.entered, principal=j.amount,
            interest=None, costs=None, rate=None, judgment_type=cat.judgment_type,
            lien_instrument_uid=None,
        )  # fmt: skip
        yield ctx.fact(
            "judgment_detail", judgment_uid=jid, entry_method=cat.entry_method,
            court_level=cat.court_level, service_method=None, served_on=None,
            defendant_appeared=None, defendant_represented=None, vacate_motion_on=None,
            vacate_result=None, appeal_filed_on=None, appeal_result=None,
        )  # fmt: skip
        for ck in sorted({clean(n) for n in j.debtors}):
            yield ctx.fact("judgment_obligor", judgment_uid=jid,
                           party_id=stable_id(self.source_id, uid, "debtor", ck),
                           role="principal", liability="unknown", liable_amount=None)  # fmt: skip
        for ck in sorted({clean(n) for n in j.creditors}):
            yield self._holder(ctx, uid, jid, ck, j.entered, "original", "original_creditor")
        yield ctx.fact(
            "judgment_lien_filing", judgment_uid=jid, county_fips=cfg.fips, venue="court",
            filing_kind=cat.filing_kind, filed_on=j.entered, instrument_uid=None,
            index_reference=f"{cfg.county} County Prothonotary {uid.split(':', 1)[1]}",
        )  # fmt: skip

    def _end(self, ctx: RecordContext, uid: str, c: Mapping[str, Any],
             j: Judgment) -> Iterator[NormalizedRow]:  # fmt: skip
        """The judgment's end: what its status says, dated by the docket's latest such entry on or
        after its own day. Without an end status, a closed case's docket decides."""
        ends = {self.config.end_statuses.get(key(e["status"])) for e in j.entries}
        docket = [(date.fromisoformat(d["date"]), end_of(d["entry"])) for d in c["docket"]]
        docket = [(on, event) for on, event in docket if on >= j.entered]
        if len(ends) > 1:
            yield ctx.fact("data_issue", issue_code="judgment_ended_for_some",
                           target_table="judgment_event",
                           detail={"judgment_uid": f"{uid}:{j.uid}"})  # fmt: skip
            return
        event = next(iter(ends))
        if event is None:
            if not c["closed"]:
                return
            dated = docket
        else:
            # A partial satisfaction is dated by the satisfaction filed for it.
            word = "satisfied" if event == "partial_satisfaction" else event
            dated = [x for x in docket if x[1] == word]
        if not dated:
            yield ctx.fact("data_issue", issue_code="judgment_end_undated",
                           target_table="judgment_event",
                           detail={"judgment_uid": f"{uid}:{j.uid}",
                                   "status": sorted({e["status"] for e in j.entries})})  # fmt: skip
            return
        on, found = max(dated, key=lambda x: x[0])
        yield ctx.fact("judgment_event", judgment_uid=f"{uid}:{j.uid}", event=event or found,
                       event_date=on, amount=None)  # fmt: skip

    def _party(self, ctx: RecordContext, uid: str, role: str, name: str,
               adr: dict[str, Any] | None) -> Iterator[NormalizedRow]:  # fmt: skip
        if adr is not None:
            yield NormalizedRow("address", adr)
        nc = classify(name)
        party_id = stable_id(self.source_id, uid, role, clean(name))
        yield ctx.fact(
            "party", party_id=party_id, raw_name=name, party_kind=nc.party_kind,
            org_form=nc.org_form, org_name_norm=nc.org_name_norm,
            address_id=adr["address_id"] if adr else None,
        )  # fmt: skip
        yield ctx.fact("case_party", case_uid=uid, party_id=party_id, role=role)


def adapter_for(cfg: CTrackConfig) -> type[CTrackJudgments]:
    return type(
        "CTrack_" + cfg.source_id.replace(".", "_"),
        (CTrackJudgments,),
        {"config": cfg, "source_id": cfg.source_id, "__module__": __name__},
    )


def all_ctrack_judgment_adapters(directory: Path = COURTS_DIR) -> list[type[CTrackJudgments]]:
    return [adapter_for(load_config(p)) for p in config_paths(directory, PLATFORM)]
