"""Pennsylvania prothonotaries on the PSI case viewer: judgments by the day their case opened.

A county's public viewer (config/courts_state/pa.<county>.civil_judgments.yaml, platform psi)
answers without a login, key or CAPTCHA:

    GET  <base>search/case?...&DateCommencedFrom=<day>&DateCommencedTo=<day>&Grid=true&Count=1000
         every case opened that day: its id, number, opened date, case type and whether a
         judgment is entered on it (a day with one case answers with that case's own page)
    POST <base>detail/Case/<id>/data   {}
         one case: its detail table, and tables of plaintiffs, defendants (name, address),
         docket entries and judgments (plaintiff, defendant, date, amount, satisfied date, and
         in Cumberland the docket type)

The adapter reads the day's list, then one POST per case that has a judgment and a kept type.
The POST needs the session cookie of an earlier page, so each day opens its own session.

Judgment rows. The viewer prints one row per plaintiff and defendant pair, so a judgment for two
plaintiffs against three defendants is six rows of one amount. Rows of one case with the same
entry date and amount are read as one judgment, owed by every defendant named. A row whose docket
type is a writ of execution repeats the judgment for the writ: it becomes an execution_issued
event on the judgment entered before it for that pair, not a second judgment. A row that repeats
a pair and amount already entered on an earlier day (Bradford prints no docket type) is not a
second judgment either: data_issue 'judgment_row_repeated'. An amount of $0.00 (an ejectment, or
an amount not keyed) is no amount.

A judgment is satisfied when every one of its rows has a satisfied date (the latest of them); when
only some do, data_issue 'judgment_satisfied_for_some'.

Partitions: one per day the cases opened, first_day through index_lag_days ago. A judgment entered
later on an older case appears in the older day's partition when that partition is fetched again.

Left out (config): domestic relations, protection orders, mental health and juvenile matters (repo
policy), criminal cost and fine judgments (TODO(Brandon), as in.hamilton), and filings that are
not a judgment (stipulations against liens, mechanics lien claims, lis pendens). Sealed cases are
skipped. Not stored: docket text, remarks, counsel and the document list.

Rows per kept case: court_case (court pa.<county>.ccp), party with its address and case_party
(plaintiffs, defendants, each judgment's debtors and creditors), and per judgment: judgment,
judgment_detail, judgment_obligor, claim_holder, judgment_lien_filing (42 Pa.C.S. 4303(a): a
judgment of the Court of Common Pleas is a lien on the debtor's real property in the county once
entered and indexed) and judgment_event.
"""

from __future__ import annotations

import html
import json
import re
import urllib.parse
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any, ClassVar

import yaml

from equity.adapters.base import Adapter, Fetched, FetchRequest, HealthReport, NormalizedRow
from equity.adapters.countysuite import (
    COURT_LEVELS,
    ENTRY_METHODS,
    FILING_KINDS,
    JUDGMENT_TYPES,
    Category,
    key,
    text,
)
from equity.adapters.fl.citrus_civil import CookieTransport
from equity.adapters.http import PoliteClient, Response
from equity.adapters.recorder_platform import ChallengeError, challenge_marker
from equity.adapters.rows import RecordContext, canonical_json
from equity.adapters.state_parcels import normalized_address
from equity.config import CONFIG_DIR, source_params
from equity.matching.orgs import classify, clean
from equity.schema.ids import stable_id

PLATFORM = "psi"
COURTS_DIR = CONFIG_DIR / "courts_state"
PAGE_SIZE = 1000  # the page's own "Print All" link asks for this many
# A search matching more cases than this says so in place of its count and lists only this many.
_CAPPED = re.compile(r"more than 1000 \(please specify additional criteria\)")
# A capped day's other cases are asked for by case number, outward from the listed ones, until
# this many numbers in a row are not cases of the day.
MISSES = 25
# Seconds waited before each new try at case data that came without its detail (Bradford's
# server answers so for a few minutes now and then; the same case reads whole later).
DETAIL_WAITS_S = (0.0, 60.0, 240.0)
_NUMBER = re.compile(r"(\d{4})-(\d{5})$")
WRIT = "WRIT OF EXECUTION"
HEADERS = {"Content-Type": "application/json;charset=utf-8", "Accept": "application/json"}


@dataclass(frozen=True)
class PsiConfig:
    path: Path
    source_id: str
    county: str
    fips: str
    base_url: str
    first_day: date
    index_lag_days: int
    health_day: date
    case_types: tuple[tuple[str, Category], ...]
    excluded_words: tuple[str, ...]
    terms: Mapping[str, Any]

    def category(self, case_type: str) -> Category | None:
        """The first configured prefix the case type starts with; None when none does."""
        k = key(case_type)
        return next((c for prefix, c in self.case_types if k.startswith(prefix)), None)

    def excluded(self, case_type: str) -> bool:
        k = key(case_type)
        return any(w in k for w in self.excluded_words)


def load_config(path: Path) -> PsiConfig:
    d = yaml.safe_load(path.read_text(encoding="utf-8"))
    if d.get("platform") != PLATFORM:
        raise ValueError(f"{path}: platform is not {PLATFORM}")
    types: list[tuple[str, Category]] = []
    for name, spec in d["case_types"].items():
        c = Category(**(spec or {}))
        if c.court_level not in COURT_LEVELS or c.entry_method not in ENTRY_METHODS:
            raise ValueError(f"{path}: {name!r}: unknown court_level or entry_method")
        if c.filing_kind not in FILING_KINDS or c.judgment_type not in JUDGMENT_TYPES:
            raise ValueError(f"{path}: {name!r}: unknown filing_kind or judgment_type")
        types.append((key(name), c))
    fips = str(d["fips"])
    if not re.fullmatch(r"42\d{3}", fips):
        raise ValueError(f"{path}: fips is a Pennsylvania county code")
    return PsiConfig(
        path=path, source_id=str(d["source_id"]), county=str(d["county"]), fips=fips,
        base_url=str(d["base_url"]), first_day=date.fromisoformat(str(d["first_day"])),
        index_lag_days=int(d["index_lag_days"]),
        health_day=date.fromisoformat(str(d["health_day"])), case_types=tuple(types),
        excluded_words=tuple(key(x) for x in d["excluded_words"]), terms=d["terms"],
    )  # fmt: skip


def config_paths(directory: Path = COURTS_DIR) -> list[Path]:
    rx = re.compile(rf"^platform:\s*{PLATFORM}\s*$", re.MULTILINE)
    return sorted(p for p in directory.glob("*.yaml") if rx.search(p.read_text(encoding="utf-8")))


# -- reading the pages --------------------------------------------------------------------
_ROW = re.compile(r"<tr\b[^>]*>(.*?)</tr>", re.DOTALL | re.IGNORECASE)
_TH = re.compile(r"<th\b[^>]*>(.*?)</th>", re.DOTALL | re.IGNORECASE)
_TD = re.compile(r"<td\b[^>]*>(.*?)</td>", re.DOTALL | re.IGNORECASE)
_BR = re.compile(r"<br\s*/?>", re.IGNORECASE)
_TAG = re.compile(r"<[^>]+>")
_CASE_LINK = re.compile(r"detail/Case/(\d+)", re.IGNORECASE)
_SELECT = re.compile(r"select\('Judgment',\s*(\d+)\)")
_TOTAL = re.compile(r"([\d,]+)\s+Results?\b")
_PAGE_ID = re.compile(r'"name":"Case","id":"(\d+)"')
_DATE = re.compile(r"^(\d{1,2}/\d{1,2}/\d{4})\b")
_LAST_LINE = re.compile(r"^(?P<city>[^,]*),\s*(?P<st>[A-Z]{2})\b\s*(?P<zip>\d{5})?")


def plain(fragment: str) -> str:
    return " ".join(html.unescape(_TAG.sub(" ", fragment)).split())


def us_date(v: Any) -> date | None:
    """'6/3/2025 2:00:27 AM' -> date(2025, 6, 3); anything else -> None."""
    m = _DATE.match(text(v))
    if m is None:
        return None
    try:
        month, day, year = map(int, m.group(1).split("/"))
        return date(year, month, day)
    except ValueError:
        return None


def dollars(v: Any) -> Decimal | None:
    """'$8,748.75' -> 8748.75; blank and $0.00 -> None."""
    m = re.fullmatch(r"\$?([\d,]+(?:\.\d{1,2})?)", text(v))
    amount = Decimal(m.group(1).replace(",", "")).quantize(Decimal("0.01")) if m else None
    return amount or None


def detail_fields(fragment: str) -> dict[str, str]:
    """The case detail table: label -> value."""
    out: dict[str, str] = {}
    for row in _ROW.findall(fragment):
        head, cell = _TH.search(row), _TD.search(row)
        if head and cell:
            out.setdefault(plain(head.group(1)), plain(cell.group(1)))
    return out


def table(fragment: str) -> list[dict[str, str]]:
    """A 'relates' table as rows of header -> cell HTML; '' holds the row's select link."""
    heads = [plain(h) for h in _TH.findall(fragment)]
    rows = []
    for row in _ROW.findall(fragment):
        cells = _TD.findall(row)
        if not cells:
            continue
        if len(cells) != len(heads):
            raise ValueError(f"table row has {len(cells)} cells under {len(heads)} headers")
        out: dict[str, str] = {}
        for h, c in zip(heads, cells, strict=True):
            out.setdefault(h, c)
        rows.append(out)
    return rows


def read_listing(page: str) -> tuple[int | None, list[dict[str, str]]]:
    """(cases the search counts, the cases on this page) of a search answer; no count when the
    search matches more than the site lists."""
    single = _PAGE_ID.search(page)
    if single is not None:
        d = detail_fields(page)
        if not d.get("Case Number"):
            raise ValueError("a case page without a case number")
        return 1, [{"id": single.group(1), "number": d["Case Number"],
                    "opened": d.get("Commencement Date", ""), "type": d.get("Case Type", ""),
                    "judgment": d.get("Judgment Indicator", "")}]  # fmt: skip
    if "No results found for the specified criteria" in page:
        return 0, []
    total = _TOTAL.search(page)
    if total is None and _CAPPED.search(page) is None:
        raise ValueError("not a search answer: no result count")
    grid = page[page.find("gridViewResults") :]
    heads = [plain(h) for h in _TH.findall(grid)]
    at = {h: i for i, h in enumerate(heads)}
    cases = []
    for row in _ROW.findall(grid):
        link, cells = _CASE_LINK.search(row), _TD.findall(row)
        if link is None or len(cells) != len(heads):
            continue
        cases.append({
            "id": link.group(1), "number": plain(cells[at["Case Number"]]),
            "opened": plain(cells[at["Commenced"]]), "type": plain(cells[at["Case Type"]]),
            "judgment": plain(cells[at["Judgment"]]),
        })  # fmt: skip
    return int(total.group(1).replace(",", "")) if total else None, cases


def address_lines(cell: str) -> list[str]:
    return [line for part in _BR.split(cell) if (line := plain(part))]


def read_case(data: Mapping[str, Any]) -> dict[str, Any]:
    """The kept fields of a case's data answer."""
    d = detail_fields(str(data["Detail"]))
    out: dict[str, Any] = {"sealed": d.get("Sealed", ""), "plaintiffs": [], "defendants": [],
                           "judgments": []}  # fmt: skip
    for fragment in data["Relates"]:
        m = re.search(r'id="table_(\w+)"', fragment)
        name = m.group(1).lower() if m else ""
        if name in ("plaintiffs", "defendants"):
            out[name] = [{"name": plain(r["Name"]), "address": address_lines(r["Address"])}
                         for r in table(fragment)]  # fmt: skip
        elif name == "judgments":
            for r in table(fragment):
                sel = _SELECT.search(r[""])
                out["judgments"].append({
                    "id": sel.group(1) if sel else "", "plaintiff": plain(r["Plaintiff"]),
                    "defendant": plain(r["Defendant"]), "date": plain(r["Date"]),
                    "amount": plain(r["Amount"]), "satisfied": plain(r["Satisfied Date"]),
                    "docket_type": plain(r.get("Docket Type", "")),
                })  # fmt: skip
    return out


def address(lines: Sequence[str]) -> dict[str, Any] | None:
    """['12 ELM ST', 'CARLISLE, PA 17013 United States'] as an address row; None when the last
    line is not 'City, ST ZIP'."""
    m = _LAST_LINE.match(lines[-1]) if lines else None
    if m is None or not m.group("city").strip():
        return None
    return normalized_address(" ".join(lines[:-1]) or None, m.group("city"), m.group("st"),
                              m.group("zip"))  # fmt: skip


# -- judgments ----------------------------------------------------------------------------
@dataclass
class Judgment:
    """One judgment: the rows of one case with one entry date and amount."""

    entered: date
    amount: Decimal | None
    rows: list[Mapping[str, Any]]

    @property
    def uid(self) -> str:
        return min((str(r["id"]) for r in self.rows), key=lambda i: (len(i), i))

    def pairs(self) -> set[tuple[str, str]]:
        return {pair(r) for r in self.rows}


def pair(r: Mapping[str, Any]) -> tuple[str, str]:
    return clean(str(r["plaintiff"])), clean(str(r["defendant"]))


def group_judgments(
    rows: Sequence[Mapping[str, Any]],
) -> tuple[list[Judgment], list[tuple[Judgment | None, Mapping[str, Any], date]], list[
    Mapping[str, Any]], list[Mapping[str, Any]]]:  # fmt: skip
    """(judgments, writ rows with the judgment each repeats, repeated rows, undated rows)."""
    judgments: list[Judgment] = []
    repeated: list[Mapping[str, Any]] = []
    undated: list[Mapping[str, Any]] = []
    writs: list[tuple[date, Mapping[str, Any]]] = []
    dated: list[tuple[date, Mapping[str, Any]]] = []
    for r in rows:
        on = us_date(r["date"])
        if on is None or not r["id"]:
            undated.append(r)
        elif WRIT in key(r["docket_type"]):
            writs.append((on, r))
        else:
            dated.append((on, r))
    for on, r in sorted(dated, key=lambda x: (x[0], int(x[1]["id"]))):
        amount = dollars(r["amount"])
        same = [j for j in judgments if j.amount == amount]
        if amount is not None and any(j.entered < on and pair(r) in j.pairs() for j in same):
            repeated.append(r)
            continue
        today = next((j for j in same if j.entered == on), None)
        if today is None:
            judgments.append(Judgment(on, amount, [r]))
        else:
            today.rows.append(r)
    issued: list[tuple[Judgment | None, Mapping[str, Any], date]] = []
    for on, r in sorted(writs, key=lambda x: (x[0], int(x[1]["id"]))):
        # The latest judgment for this pair entered by then, of the writ's own amount if one is.
        mine = [j for j in judgments if j.entered <= on and pair(r) in j.pairs()]
        exact = [j for j in mine if j.amount == dollars(r["amount"])]
        found = exact or mine
        issued.append((found[-1] if found else None, r, on))
    return judgments, issued, repeated, undated


class PsiProthonotary(Adapter):
    """Base class; adapter_for() makes one subclass per county config."""

    source_id: ClassVar[str] = "psi.base"
    adapter_version: ClassVar[str] = "1"
    access_method: ClassVar[str] = "html"
    pii_fields: ClassVar[tuple[str, ...]] = ("name", "plaintiff", "defendant", "address")
    config: ClassVar[PsiConfig]

    def __init__(self, client: PoliteClient | None = None) -> None:
        params = source_params(self.source_id)
        self._transport: CookieTransport | None = None
        if client is None:
            self._transport = CookieTransport()
            # Cumberland's server drops a connection now and then: retried, spaced further apart.
            client = PoliteClient(
                min_interval_s=float(params["min_interval_s"]), timeout_s=120.0, retries=4,
                backoff_s=10.0, transport=self._transport.get,
                post_transport=self._transport.post,
            )  # fmt: skip
        self.client = client

    def source_row(self) -> Mapping[str, Any]:
        t = self.config.terms
        return {
            "source_id": self.source_id, "kind": "court", "jurisdiction": self.config.fips,
            "access_method": self.access_method, "base_url": self.config.base_url,
            "terms_url": t["url"], "terms_summary": str(t["summary"]),
            "terms_checked_on": t["checked_on"], "robots_checked_on": t["robots_checked_on"],
            "cost_model": t["cost_model"],
        }  # fmt: skip

    # -- fetching -------------------------------------------------------------------------
    def partitions(self) -> Iterator[dict[str, str]]:
        """One partition per day cases opened, first_day through index_lag_days ago."""
        last = self.client.now().astimezone(UTC).date() - timedelta(days=self.config.index_lag_days)
        day = self.config.first_day
        while day <= last:
            yield {"day": day.isoformat()}
            day += timedelta(days=1)

    def search_url(self, day: date, skip: int = 0, number: str = "") -> str:
        stamp = f"{day.month}/{day.day}/{day.year}"
        query = {"Q": "", "IncludeSoundsLike": "false", "fromAdv": "1", "CaseType": "",
                 "DateCommencedFrom": stamp, "DateCommencedTo": stamp,
                 "IncludeInitialFilings": "true", "IncludeInitialEFilings": "true",
                 "Grid": "true", "Count": str(PAGE_SIZE)}  # fmt: skip
        if skip:
            query["Skip"] = str(skip)
        if number:
            query["CaseNumber"] = number
        return f"{self.config.base_url}search/case?" + urllib.parse.urlencode(query, safe="/")

    def _body(self, resp: Response, what: str) -> str:
        page = resp.content.decode("utf-8", errors="replace")
        marker = challenge_marker(page)
        if marker is not None:
            raise ChallengeError(f"{self.source_id}: {marker} on {what}")
        if resp.status != 200:
            raise RuntimeError(f"{self.source_id}: HTTP {resp.status} on {what}")
        return page

    def search(self, day: date) -> list[dict[str, str]]:
        """Every case opened on `day`; opens the session its case reads need."""
        cases: dict[str, dict[str, str]] = {}
        while True:
            page = self._body(self.client.get(self.search_url(day, len(cases))), f"search {day}")
            total, got = read_listing(page)
            before = len(cases)
            cases.update((c["id"], c) for c in got)
            if total is None:
                for c in self._unlisted(day, [c["number"] for c in got]):
                    cases[c["id"]] = c
                break
            if len(cases) >= total:
                break
            if len(cases) == before:
                raise RuntimeError(f"{self.source_id}: {day} lists {before} of {total} cases")
        wrong = {c["opened"] for c in cases.values() if us_date(c["opened"]) != day}
        if wrong:
            raise RuntimeError(f"{self.source_id}: search {day} answered cases of {sorted(wrong)}")
        return sorted(cases.values(), key=lambda c: int(c["id"]))

    def _unlisted(self, day: date, listed: Sequence[str]) -> Iterator[dict[str, str]]:
        """The cases of a day the site lists only in part: every case number of the year between
        the listed ones, then below and above them until MISSES in a row are not the day's."""
        parts = [_NUMBER.match(n) for n in listed]
        if not parts or any(m is None or m.group(1) != str(day.year) for m in parts):
            raise RuntimeError(f"{self.source_id}: {day} is cut off and its numbers are not known")
        have = {int(m.group(2)) for m in parts if m}

        def ask(n: int) -> list[dict[str, str]]:
            number = f"{day.year}-{n:05d}"
            url = self.search_url(day, number=number)
            _, got = read_listing(self._body(self.client.get(url), f"search {day} {number}"))
            return [c for c in got if c["number"] == number]

        low, high = min(have), max(have)
        for n in range(low, high + 1):
            if n not in have:
                yield from ask(n)
        for numbers in (range(low - 1, 0, -1), range(high + 1, 100_000)):
            misses = 0
            for n in numbers:
                got = ask(n)
                yield from got
                misses = 0 if got else misses + 1
                if misses == MISSES:
                    break

    def case_data(self, case_id: str) -> dict[str, Any]:
        """One case's kept fields. The answer is an error, or has no case detail, when the
        session has lapsed or the server is unwell: the case's own page renews the session, then
        the data is asked for again (DETAIL_WAITS_S)."""
        url = f"{self.config.base_url}detail/Case/{int(case_id)}"
        resp = self.client.post_bytes(f"{url}/data", b"{}", HEADERS)
        for wait in DETAIL_WAITS_S:
            if resp.status == 200 and b'"Detail"' in resp.content:
                break
            if wait:
                self.client.sleep(wait)
            self._body(self.client.get(url), f"case {case_id}")
            resp = self.client.post_bytes(f"{url}/data", b"{}", HEADERS)
        data = json.loads(self._body(resp, f"case {case_id} data"))
        if "Detail" not in data:
            raise RuntimeError(
                f"{self.source_id}: no detail in case {case_id}'s data, only {sorted(data)}"
            )
        return read_case(data)

    def fetch(self, request: FetchRequest) -> Fetched:
        """params: day (cases opened that day); limit (fixtures: the first N kept cases)."""
        day = date.fromisoformat(request.params["day"])
        limit = int(request.params["limit"]) if request.params.get("limit") else None
        if self._transport is not None:
            self._transport.jar.clear()
        listed = self.search(day)
        wanted = [c for c in listed if key(c["judgment"]) == "YES"
                  and not self.config.excluded(c["type"])]  # fmt: skip
        sealed = 0
        kept: list[dict[str, Any]] = []
        for c in wanted[:limit]:
            data = self.case_data(c["id"])
            if key(data.pop("sealed")) == "YES":
                sealed += 1
                continue
            kept.append({**c, **data})
        url = self.search_url(day) + (f"&limit={limit}" if limit is not None else "")
        body = {"day": day.isoformat(), "listed": len(listed), "sealed": sealed, "cases": kept}
        return Fetched(self.source_id, url, self.client.now(), 200, canonical_json(body),
                       "application/json")  # fmt: skip

    @classmethod
    def scrub_fixture(cls, content: bytes) -> bytes:
        from equity.adapters.record import pseudonym

        data = json.loads(content)
        for c in data["cases"]:
            for p in c["plaintiffs"] + c["defendants"]:
                p["name"] = pseudonym("name", p["name"])
                p["address"] = [pseudonym("address", x) for x in p["address"][:-1]] + [
                    x if _LAST_LINE.match(x) else pseudonym("address", x) for x in p["address"][-1:]
                ]
            for j in c["judgments"]:
                j["plaintiff"] = pseudonym("name", j["plaintiff"])
                j["defendant"] = pseudonym("name", j["defendant"])
        return canonical_json(data)

    def health(self) -> HealthReport:
        try:
            cases = self.search(self.config.health_day)
        except (RuntimeError, OSError, ValueError) as exc:
            return HealthReport(self.source_id, False, self.client.now(), repr(exc))
        shape = tuple(sorted(cases[0])) if cases else ()
        detail = f"{len(cases)} cases opened {self.config.health_day}"
        return HealthReport(self.source_id, bool(cases), self.client.now(), detail, shape)

    # -- normalizing ----------------------------------------------------------------------
    def normalize(self, fetched: Fetched) -> Iterator[NormalizedRow]:
        for c in json.loads(fetched.content)["cases"]:
            if text(c["number"]):
                yield from self._case(fetched, c)

    def _case(self, fetched: Fetched, c: Mapping[str, Any]) -> Iterator[NormalizedRow]:
        cfg = self.config
        number = text(c["number"])
        uid = f"pa.{cfg.county.lower()}:{number}"
        ctx = RecordContext(fetched, cfg.fips, number, "psi_case", c)
        yield ctx.source_record()
        yield ctx.fact(
            "court_case", case_uid=uid, court_id=f"pa.{cfg.county.lower()}.ccp",
            case_number_raw=number, case_number_norm=number, case_type=text(c["type"]) or None,
            nature_of_suit=None, filed_on=us_date(c["opened"]), closed_on=None, status=None,
        )  # fmt: skip
        cat = cfg.category(c["type"])
        if cat is None:
            yield ctx.fact("data_issue", issue_code="case_category_unmapped",
                           target_table="court_case",
                           detail={"case_uid": uid, "category": text(c["type"])})  # fmt: skip
            cat = Category()

        judgments, writs, repeated, undated = group_judgments(c["judgments"])
        addresses: dict[str, dict[str, Any]] = {}
        parties: dict[tuple[str, str], str] = {}
        for role, side in (("plaintiff", "plaintiffs"), ("defendant", "defendants")):
            for p in c[side]:
                if ck := clean(p["name"]):
                    parties.setdefault((role, ck), p["name"])
                    if (addr := address(p["address"])) is not None:
                        addresses.setdefault(ck, addr)
        for j in judgments:
            for r in j.rows:
                for role, side in (("creditor", "plaintiff"), ("debtor", "defendant")):
                    if ck := clean(r[side]):
                        parties.setdefault((role, ck), r[side])
        for (role, ck), name in sorted(parties.items()):
            adr = addresses.get(ck)
            if adr is not None:
                yield NormalizedRow("address", adr)
            nc = classify(name)
            party_id = stable_id(self.source_id, uid, role, ck)
            yield ctx.fact(
                "party", party_id=party_id, raw_name=name, party_kind=nc.party_kind,
                org_form=nc.org_form, org_name_norm=nc.org_name_norm,
                address_id=adr["address_id"] if adr else None,
            )  # fmt: skip
            yield ctx.fact("case_party", case_uid=uid, party_id=party_id, role=role)

        for j in judgments:
            yield from self._judgment(ctx, uid, cat, j)
        events = {(f"{uid}:J{j.uid}", on, dollars(r["amount"]))
                  for j, r, on in writs if j is not None}  # fmt: skip
        for jid, on, amount in sorted(events, key=lambda e: (e[0], e[1], e[2] or 0)):
            yield ctx.fact("judgment_event", judgment_uid=jid, event="execution_issued",
                           event_date=on, amount=amount)  # fmt: skip
        for code, ids in (
            ("writ_without_judgment", [r["id"] for j, r, _ in writs if j is None]),
            ("judgment_row_repeated", [r["id"] for r in repeated]),
            ("judgment_date_missing", [r["id"] for r in undated]),
        ):
            if ids:
                yield ctx.fact("data_issue", issue_code=code, target_table="judgment",
                               detail={"case_uid": uid, "rows": sorted(ids)})  # fmt: skip

    def _judgment(self, ctx: RecordContext, uid: str, cat: Category,
                  j: Judgment) -> Iterator[NormalizedRow]:  # fmt: skip
        cfg = self.config
        jid = f"{uid}:J{j.uid}"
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
        for ck in sorted({clean(r["defendant"]) for r in j.rows} - {""}):
            yield ctx.fact("judgment_obligor", judgment_uid=jid,
                           party_id=stable_id(self.source_id, uid, "debtor", ck),
                           role="principal", liability="unknown", liable_amount=None)  # fmt: skip
        for ck in sorted({clean(r["plaintiff"]) for r in j.rows} - {""}):
            yield ctx.fact(
                "claim_holder", claim_uid=jid, claim_kind="judgment",
                holder_party_id=stable_id(self.source_id, uid, "creditor", ck),
                holder_type="original_creditor", held_from=j.entered, via="original",
                via_uid=None, attorney_party_id=None,
            )  # fmt: skip
        yield ctx.fact(
            "judgment_lien_filing", judgment_uid=jid, county_fips=cfg.fips, venue="court",
            filing_kind=cat.filing_kind, filed_on=j.entered, instrument_uid=None,
            index_reference=f"{cfg.county} County Prothonotary {uid.split(':', 1)[1]}",
        )  # fmt: skip
        satisfied = [us_date(r["satisfied"]) for r in j.rows]
        dates = [d for d in satisfied if d is not None]
        if dates and len(dates) == len(satisfied):
            yield ctx.fact("judgment_event", judgment_uid=jid, event="satisfied",
                           event_date=max(dates), amount=None)  # fmt: skip
        elif dates:
            yield ctx.fact("data_issue", issue_code="judgment_satisfied_for_some",
                           target_table="judgment_event",
                           detail={"judgment_uid": jid, "rows": len(satisfied),
                                   "satisfied": len(dates)})  # fmt: skip


def adapter_for(cfg: PsiConfig) -> type[PsiProthonotary]:
    return type(
        "Psi_" + cfg.source_id.replace(".", "_"),
        (PsiProthonotary,),
        {"config": cfg, "source_id": cfg.source_id, "__module__": __name__},
    )


def all_psi_adapters(directory: Path = COURTS_DIR) -> list[type[PsiProthonotary]]:
    return [adapter_for(load_config(p)) for p in config_paths(directory)]
