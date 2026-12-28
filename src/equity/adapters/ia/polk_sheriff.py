"""Polk County (IA) Sheriff: every writ the sheriff received (Sheriff Sale Viewer).

sheriffsaleviewer.polkcountyiowa.gov shows one detail page per writ the Polk County
Sheriff's Office received, 2019 on, at /Home/Detail/<id> (ids are sequential): sheriff
number, approximate judgment, court case number, plaintiff, defendant, attorney and phone,
and for sheriff sales the sale date, property address, redemption period and a status
history (scheduled, delayed, sold, canceled; sale price and buyer). Most writs are
executions on small-claims and law judgments (SCSC, LACV, LACL cases); sheriff sales
(foreclosures, EQCE, and execution sales) are a few thousand. The site's list (POST
/Home/PropertyListJson, a DataTables form with an antiforgery cookie and token) shows only
sales. No login, no CAPTCHA, no terms posted; robots.txt is absent (404).

The host's firewall (Akamai) answers 403 to a User-Agent containing "bot" (so also
"robots.txt"): the client sends "equity-records/0.1 (public records research)", which still
names this project (as config/liens/ca.ftb.*.yaml does), and robots.txt is still read.

Fetching. Lake partitions are id ranges of PART_IDS ids, newest first, up to the highest id
the site serves when the plan is made (found by probing detail pages), so a GitHub Actions
build stops and resumes part by part. A daily poll ({"poll": <time>}, config/refresh.yaml,
append mode) reads the list (open sales, and sales held in the last SOLD_DAYS days) and
re-reads those writs' pages, plus the newest TAIL_IDS ids and any past them. A missing id
redirects to the search page and is recorded under "missing". Pages are reduced to their two
tables (label -> value, and the status rows) at fetch time: lossless for the data, a tenth of
the bytes.

Normalizing. One writ (sheriff number) is one source record:
  court_case   Iowa District Court for Polk County, case number as shown (SCSC736458);
               case_type from its letters (SCSC small claims, LACV/LACL law, EQCE equity...),
               status the newest status-history entry (sales only).
  case_party   the plaintiff (whole), each defendant (split_parties) and the attorney (role
               'other'). For a writ on a money judgment (every case type but equity; criminal
               cases are fines and restitution owed to the State) the plaintiff is the
               creditor and each defendant a debtor; in an equity case (foreclosure: the
               defendants include junior lienholders and "parties in possession") they stay
               plaintiff / defendant. A sale's property address is given to the defendant
               only when the writ names one defendant.
  judgment     one per writ: principal = the approximate judgment shown (the sheriff's
               figure, with interest and costs to the writ). The page shows no judgment or
               writ date, only the sheriff number's year (26038168 -> 2026): entered_on is
               the latest date the judgment can have, the end of that year, or the first
               status date or the retrieval date when earlier. judgment_type 'money', or
               'other' in an equity case.
  judgment_event  'execution_issued', dated the same way, amount the approximate judgment.
  judgment_obligor  each debtor of a money judgment's writ (role principal, liability
               unknown: the page prints neither a capacity nor a share); an equity case names
               no debtor, so no obligor. Release of one defendant: not printed.
Sale price, buyer and redemption period stay in the raw record (forced_sale and claim_holder
are not written).
"""

from __future__ import annotations

import http.cookiejar
import json
import re
import urllib.error
import urllib.request
from collections.abc import Iterator, Mapping
from datetime import UTC, date, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any, ClassVar

from equity.adapters.base import Adapter, Fetched, FetchRequest, HealthReport, NormalizedRow
from equity.adapters.html_table import tables
from equity.adapters.http import PoliteClient, decode_body
from equity.adapters.obligors import obligor_rows
from equity.adapters.rows import RecordContext, canonical_json
from equity.adapters.state_parcels import normalized_address, parse_line_city_zip
from equity.matching.orgs import classify, clean
from equity.schema.ids import stable_id

BASE = "https://sheriffsaleviewer.polkcountyiowa.gov"
DETAIL = BASE + "/Home/Detail/"
LIST = BASE + "/Home/PropertyListJson"
COUNTY = "19153"  # Polk County, Iowa
COURT_ID = "ia.polk.district"
USER_AGENT = "equity-records/0.1 (public records research)"
CHECKED_ON = "2026-12-01"
PART_IDS = 500  # ids per lake partition (~15 minutes at the client's spacing)
TAIL_IDS = 1_200  # newest ids a daily poll re-reads (about nine days of writs)
MISS_RUN = 40  # consecutive missing ids that end a scan past the plan's top
SOLD_DAYS = 45  # a poll re-reads sales held this many days back (final status, buyer)
LIST_PAGE = 500
PROBE_START = 250_000  # where the top-id probe starts (2026-12-01: ids reach ~260,000)
MARKER = "Sales Listing Detail"
# Detail labels whose values name people or street lines: pseudonymized in fixtures.
PII_FIELDS: tuple[str, ...] = ("Plaintiff", "Defendant", "Address", "Attorney", "Buyer",
                               "plaintiff", "defendant", "propertyAddress")  # fmt: skip
CASE_TYPES = {
    "SC": "Small claims", "LA": "Law (civil)", "EQ": "Equity (civil)", "CV": "Civil",
    "DR": "Domestic relations", "CR": "Criminal", "SP": "Special", "FC": "Felony",
    "AG": "Aggravated misdemeanor", "SR": "Serious misdemeanor", "PR": "Probate",
}  # fmt: skip
_CASE = re.compile(r"^([A-Z]{2,5})(\d+)$")
_SPLIT = re.compile(r"\s*;\s*|\s+(?:AND|&)\s+(?=[A-Z])|\s*\n\s*", re.IGNORECASE)
_ALIAS = re.compile(r"\s+(?:A/?K/?A|F/?K/?A|D/?B/?A)\b.*$", re.IGNORECASE)
# Not a party: catch-all names in foreclosure captions.
_NOT_PARTY = re.compile(
    r"^(?:ALL\s+)?(?:PARTIES|PERSONS|OCCUPANTS|TENANTS|UNKNOWN|ET\s+AL|OTHERS)\b"
    r"|\bIN\s+POSSESSION\b|^SPOUSE\s+OF\b|\bIF\s+ANY\b",
    re.IGNORECASE,
)


# -- parsing helpers -----------------------------------------------------------------------
def us_date(value: str | None) -> date | None:
    """'3/19/2019' -> date; blank or malformed -> None."""
    parts = (value or "").strip().split("/")
    if len(parts) != 3 or not all(p.isdigit() for p in parts):
        return None
    try:
        return date(int(parts[2]), int(parts[0]), int(parts[1]))
    except ValueError:
        return None


def money(value: str | None) -> Decimal | None:
    """'$2,277.50' -> Decimal('2277.50'); blank, malformed or negative -> None."""
    text = (value or "").strip().replace(",", "").replace("$", "")
    if not text:
        return None
    try:
        amount = Decimal(text).quantize(Decimal("0.01"))
    except InvalidOperation:
        return None
    return amount if amount.is_finite() and amount >= 0 else None


def sheriff_year(number: str | None) -> int | None:
    """Sheriff numbers start with the two-digit year: '26038168' -> 2026."""
    text = (number or "").strip()
    if len(text) < 7 or not text.isdigit():
        return None
    return 2000 + int(text[:2])


def case_parts(raw: str | None) -> tuple[str, str] | None:
    """'SCSC736458' -> ('SCSC', 'SCSC736458'), 'sta 1067259' -> ('STA', 'STA1067259');
    not a case number -> None."""
    text = re.sub(r"\s+", "", (raw or "").upper())
    m = _CASE.match(text)
    if m is None:
        return None
    return m.group(1), text


def split_parties(raw: str | None) -> list[str]:
    """A caption's defendants: split at ';', ' AND ', ' & ' and line breaks, unless the
    whole name is one organization ('BLITT AND GAINES PC'); a piece that is no organization
    is split at commas too when every part has two words or more ('ANN DOE, BOB DOE', not
    'DOE, ANN'). Catch-alls ('PARTIES IN POSSESSION', 'SPOUSE OF ..., IF ANY') are dropped,
    an alias after 'AKA' / 'FKA' and a trailing 'et al.' trimmed."""
    text = (raw or "").strip()
    if not text:
        return []
    pieces = [text] if classify(text.replace("\n", " ")).party_kind == "org" else None
    if pieces is None or ";" in text or "\n" in text:
        pieces = _SPLIT.split(text)
    names: list[str] = []
    for piece in pieces:
        parts = [p.strip() for p in piece.split(",")]
        if (
            classify(piece).party_kind != "org"
            and len(parts) > 1
            and all(len(p.split()) >= 2 for p in parts)
        ):
            names.extend(parts)
        else:
            names.append(piece)
    out: list[str] = []
    for piece in names:
        name = _ALIAS.sub("", " ".join(piece.split())).strip(" ,.")
        name = re.sub(r",?\s+ET\s+AL\.?$", "", name, flags=re.IGNORECASE).strip(" ,")
        if name and not _NOT_PARTY.search(name) and name.upper() not in (n.upper() for n in out):
            out.append(name)
    return out


def street_address(raw: str | None) -> dict[str, Any] | None:
    """'1544 E Park Ave, Des Moines, IA 50320' / '..., Pleasant Hill, IA, USA' /
    '831 JERLYNN AVE DES MOINES, IA 50313' -> an address row; no street -> None."""
    text = re.sub(r"[,\s]+USA$", "", (raw or "").strip(), flags=re.IGNORECASE)
    if not text:
        return None
    parts = [p.strip() for p in text.split(",") if p.strip()]
    zip5: str | None = None
    city: str | None = None
    m = re.match(r"^(?:IA|IOWA)\b\s*(\d{5})?", parts[-1], re.IGNORECASE) if parts else None
    if m is not None:
        zip5 = m.group(1)
        parts = parts[:-1]
    if not parts:
        return None
    if len(parts) >= 2:
        street, city = ", ".join(parts[:-1]), parts[-1]
    elif zip5 is not None:  # 'street city' with no comma: the street ends at its suffix
        street, city, _ = parse_line_city_zip(f"{parts[0]} {zip5}")
    else:
        street, city = parts[0], None
    if not re.match(r"^\d", street):
        return None
    return normalized_address(" ".join(street.split()), city, "IA", zip5)


def parse_detail(html: str) -> dict[str, Any] | None:
    """A detail page -> {"fields": {label: value}, "history": [{Status, Date, ...}]};
    the search page (where a missing id redirects) -> None."""
    if MARKER not in html:
        return None
    found = tables(html)
    if not found:
        return None
    fields = {r.cells[0]: r.cells[1] for r in found[0][1]
              if len(r.cells) == 2 and r.cells[0] and r.cells[1]}  # fmt: skip
    if "Sheriff Number" not in fields:
        return None
    history: list[dict[str, str]] = []
    if len(found) > 1 and found[1][1]:
        head, *rows = found[1][1]
        for r in rows:
            entry = {k: v for k, v in zip(head.cells, r.cells, strict=False) if v}
            if entry:
                history.append(entry)
    return {"fields": fields, "history": history}


class CookieSession:
    """urllib with a cookie jar: the list form checks an antiforgery cookie with its token.
    Plugged into PoliteClient as its transports, so robots.txt, spacing and retries hold."""

    def __init__(self) -> None:
        self.jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar))

    def get(self, url: str, headers: Mapping[str, str], timeout: float) -> tuple[int, bytes, str]:
        return self._open(url, headers, None, timeout)

    def post(
        self, url: str, headers: Mapping[str, str], body: bytes, timeout: float
    ) -> tuple[int, bytes, str]:
        hdrs = {"Content-Type": "application/x-www-form-urlencoded", **headers}
        return self._open(url, hdrs, body, timeout)

    def _open(
        self, url: str, headers: Mapping[str, str], data: bytes | None, timeout: float
    ) -> tuple[int, bytes, str]:  # pragma: no cover - network
        req = urllib.request.Request(  # noqa: S310 - https only
            url, data=data, headers={**headers, "Accept-Encoding": "gzip"}
        )
        try:
            with self.opener.open(req, timeout=timeout) as resp:
                body = decode_body(resp.read(), resp.headers.get("Content-Encoding"))
                return int(resp.status), body, str(resp.headers.get("Content-Type", ""))
        except urllib.error.HTTPError as err:
            body = decode_body(err.read(), err.headers.get("Content-Encoding"))
            return int(err.code), body, str(err.headers.get("Content-Type", ""))


def polite_client() -> PoliteClient:
    session = CookieSession()
    return PoliteClient(min_interval_s=1.5, timeout_s=60.0, retries=4, backoff_s=10.0,
                        user_agent=USER_AGENT, transport=session.get,
                        post_transport=session.post)  # fmt: skip


class PolkSheriffWrits(Adapter):
    source_id: ClassVar[str] = "ia.polk.sheriff_writs"
    adapter_version: ClassVar[str] = "2"  # 2: judgment_obligor for each debtor
    access_method: ClassVar[str] = "html"
    pii_fields: ClassVar[tuple[str, ...]] = PII_FIELDS
    # Daily polls (config/refresh.yaml, append mode) re-read writs already stored: the lake
    # drops rows that did not change (equity.lake.drop_known).
    append_polls: ClassVar[bool] = True

    def __init__(self, client: PoliteClient | None = None) -> None:
        self.client = client or polite_client()

    def source_row(self) -> Mapping[str, Any]:
        return {
            "source_id": self.source_id,
            "kind": "court",
            "jurisdiction": COUNTY,
            "access_method": "html",
            "base_url": BASE + "/",
            "terms_url": BASE + "/",
            "terms_summary": (
                "Polk County (IA) Sheriff's Office Sheriff Sale Viewer: one public page per "
                "writ received (2019 on), free, no login, no CAPTCHA. No terms of use posted; "
                "the page says it is general summary information without warranty. "
                "robots.txt absent (404). The firewall refuses User-Agents containing 'bot', "
                "so the client names the project without 'robots.txt'."
            ),
            "terms_checked_on": CHECKED_ON,
            "robots_checked_on": CHECKED_ON,
            "cost_model": "free",
        }

    # -- fetching -----------------------------------------------------------------------
    def _page(self, pid: int) -> dict[str, Any] | None:
        resp = self.client.get(f"{DETAIL}{pid}")
        if resp.status == 404:
            return None
        if resp.status != 200:
            raise RuntimeError(f"HTTP {resp.status} from {resp.url}")
        return parse_detail(resp.content.decode("utf-8", errors="replace"))

    def exists(self, pid: int) -> bool:
        return self._page(pid) is not None

    def top_id(self, start: int = PROBE_START) -> int:
        """The highest id served: steps up by doubling from `start` while a page answers
        (any of three neighbours, to step over a deleted id), then halves the gap."""

        def alive(pid: int) -> bool:
            return any(self.exists(pid + k) for k in range(3))

        lo = start
        if not alive(lo):
            raise RuntimeError(f"no writ at id {lo}: the probe start is past the site's top")
        step = 256
        while alive(lo + step):
            lo, step = lo + step, step * 2
        hi = lo + step  # dead
        while hi - lo > 1:
            mid = (lo + hi) // 2
            lo, hi = (mid, hi) if alive(mid) else (lo, mid)
        return lo + max((k for k in range(3) if self.exists(lo + k)), default=0)

    def partitions(self) -> Iterator[dict[str, str]]:
        """Id ranges of PART_IDS, newest first, from the top id served now down to 1; the
        newest range is open-ended ('scan': ids past it until MISS_RUN in a row are
        missing)."""
        top = self.top_id()
        hi = (top // PART_IDS + 1) * PART_IDS
        first = True
        while hi > 0:
            lo = max(1, hi - PART_IDS + 1)
            part = {"from": str(lo), "to": str(hi)}
            if first:
                part["scan"] = "1"
                first = False
            yield part
            hi = lo - 1

    def _scan(self, lo: int, hi: int, past: bool) -> tuple[list[dict[str, Any]], list[int]]:
        records: list[dict[str, Any]] = []
        missing: list[int] = []
        pid, run = lo, 0
        while pid <= hi or (past and run < MISS_RUN):
            page = self._page(pid)
            if page is None:
                missing.append(pid)
                run += 1
            else:
                records.append({"id": pid, **page})
                run = 0
            pid += 1
        return records, missing

    def _token(self) -> str:
        resp = self.client.get(BASE + "/")
        m = re.search(r'name="__RequestVerificationToken"[^>]*value="([^"]+)"',
                      resp.content.decode("utf-8", errors="replace"))  # fmt: skip
        if resp.status != 200 or m is None:
            raise RuntimeError(f"no antiforgery token on the search page (HTTP {resp.status})")
        return m.group(1)

    def list_sales(self, open_status: bool, sold_from: date | None = None) -> list[dict[str, Any]]:
        """The list form's rows (sales only): open, or sold/canceled since `sold_from`."""
        token = self._token()
        rows: list[dict[str, Any]] = []
        start = 0
        while True:
            fields = {"draw": "1", "start": str(start), "length": str(LIST_PAGE),
                      "IsOpenStatus": "true" if open_status else "false",
                      "SheriffNumber": "", "Address": "", "Plaintiff": "", "Defendant": "",
                      "SaleStartDate": sold_from.isoformat() if sold_from else "",
                      "SaleEndDate": "", "__RequestVerificationToken": token}  # fmt: skip
            resp = self.client.post_form(LIST, fields)
            if resp.status != 200:
                raise RuntimeError(f"HTTP {resp.status} from the sale list")
            data = json.loads(resp.content)
            page = data.get("data") or []
            rows.extend(page)
            start += LIST_PAGE
            if not page or start >= int(data.get("recordsFiltered") or 0):
                return rows

    def fetch(self, request: FetchRequest) -> Fetched:
        """params: from, to (ids; scan=1 also reads past `to` until MISS_RUN ids in a row
        are missing), or poll (a daily poll: the sale lists and the newest TAIL_IDS ids)."""
        p = request.params
        at = self.client.now()
        if "poll" in p:
            day = at.astimezone(UTC).date()
            listed = self.list_sales(True) + self.list_sales(False, day - timedelta(SOLD_DAYS))
            ids = sorted({int(r["propertyId"]) for r in listed if str(r.get("propertyId"))
                          .isdigit()})  # fmt: skip
            top = self.top_id(max([PROBE_START, *ids]) if ids else PROBE_START)
            lo = max(1, top - TAIL_IDS + 1)
            records, missing = self._scan(lo, top, past=True)
            seen = {r["id"] for r in records} | set(missing)
            for pid in ids:
                if pid not in seen:
                    page = self._page(pid)
                    if page is not None:
                        records.append({"id": pid, **page})
            body = {"poll": p["poll"], "list": sorted(listed, key=canonical_json),
                    "from": lo, "records": records, "missing": missing}  # fmt: skip
            return Fetched(self.source_id, f"{BASE}/?poll={p['poll']}", at, 200,
                           canonical_json(body), "application/json")  # fmt: skip
        lo, hi = int(p["from"]), int(p["to"])
        if not 1 <= lo <= hi or hi - lo >= 10 * PART_IDS:
            raise ValueError(f"id range {lo}..{hi}: 1 <= from <= to, at most {10 * PART_IDS}")
        records, missing = self._scan(lo, hi, past=p.get("scan") == "1")
        body = {"from": lo, "to": hi, "records": records, "missing": missing}
        return Fetched(self.source_id, f"{DETAIL}?from={lo}&to={hi}", at, 200,
                       canonical_json(body), "application/json")  # fmt: skip

    @classmethod
    def scrub_fixture(cls, content: bytes) -> bytes:
        """Pseudonyms for every name and street line; each defendant of a caption is
        replaced on its own, so the split still has several names to find."""
        from equity.adapters.record import pseudonym  # the recorder imports the registry

        data = json.loads(content)
        for rec in data.get("records", []):
            f = rec["fields"]
            for key in ("Plaintiff", "Attorney"):
                if f.get(key):
                    f[key] = pseudonym(key, f[key])
            if f.get("Defendant"):
                names = split_parties(f["Defendant"]) or [f["Defendant"]]
                f["Defendant"] = "; ".join(pseudonym("Defendant", n) for n in names)
            if f.get("Address"):
                f["Address"] = pseudonym("ADDRESS", f["Address"])
            if f.get("Attorney Phone"):
                f["Attorney Phone"] = "515-555-0100"
            for h in rec.get("history", []):
                if h.get("Buyer"):
                    h["Buyer"] = pseudonym("Buyer", h["Buyer"])
        for row in data.get("list", []):
            for key in ("plaintiff", "defendant"):
                if row.get(key):
                    row[key] = pseudonym(key, row[key])
            if row.get("propertyAddress"):
                row["propertyAddress"] = pseudonym("ADDRESS", row["propertyAddress"])
        return canonical_json(data)

    def health(self) -> HealthReport:
        """Live: a known writ's page parses (id 200000, sheriff number 25023482)."""
        try:
            page = self._page(200_000)
        except (RuntimeError, OSError) as exc:
            return HealthReport(self.source_id, False, self.client.now(), repr(exc))
        if page is None:
            return HealthReport(self.source_id, False, self.client.now(), "id 200000 missing")
        return HealthReport(self.source_id, True, self.client.now(),
                            f"sheriff no. {page['fields'].get('Sheriff Number')}",
                            tuple(sorted(page["fields"])))  # fmt: skip

    # -- normalizing --------------------------------------------------------------------
    def normalize(self, fetched: Fetched) -> Iterator[NormalizedRow]:
        data = json.loads(fetched.content)
        today = fetched.retrieved_at.astimezone(UTC).date()
        by_number: dict[str, dict[str, Any]] = {}
        for rec in data.get("records", []):
            number = " ".join(str(rec["fields"].get("Sheriff Number", "")).split())
            if number:
                by_number[number] = rec
        for number in sorted(by_number):
            yield from self._writ(fetched, number, by_number[number], today)

    def _writ(
        self, fetched: Fetched, number: str, rec: dict[str, Any], today: date
    ) -> Iterator[NormalizedRow]:
        f: dict[str, str] = rec["fields"]
        case = case_parts(f.get("Court Case Number"))
        year = sheriff_year(number)
        if case is None or year is None:
            return
        letters, case_no = case
        uid = f"{COURT_ID}:{case_no}"
        ctx = RecordContext(fetched, COUNTY, number, "sheriff_writ", rec)
        yield ctx.source_record()
        history = rec.get("history") or []
        # by date alone: two entries on one date keep the page's order (dicts do not compare)
        dated = sorted(((d, h) for h in history if (d := us_date(h.get("Date"))) is not None),
                       key=lambda e: e[0])  # fmt: skip
        status = dated[-1][1].get("Status") if dated else None
        yield ctx.fact(
            "court_case", case_uid=uid, court_id=COURT_ID, case_number_raw=f["Court Case Number"],
            case_number_norm=case_no, case_type=CASE_TYPES.get(letters[:2], letters),
            nature_of_suit=letters, filed_on=None, closed_on=None, status=status,
        )  # fmt: skip
        equity_case = letters.startswith("EQ")
        roles = ("plaintiff", "defendant") if equity_case else ("creditor", "debtor")
        defendants = split_parties(f.get("Defendant"))
        addr = street_address(f.get("Address")) if len(defendants) == 1 else None
        parties: list[tuple[str, str, dict[str, Any] | None]] = [
            *(
                (roles[0], n, None)
                for n in [" ".join(f.get("Plaintiff", "").split()).strip(" ,")]
                if n
            ),
            *((roles[1], n, addr) for n in defendants),
            *(("other", n, None) for n in [" ".join(f.get("Attorney", "").split())] if n),
        ]
        seen: set[tuple[str, str]] = set()
        debtors: list[str] = []
        for role, name, a in parties:
            key = (role, clean(name))
            if not key[1] or key in seen:
                continue
            seen.add(key)
            if role == "debtor":
                debtors.append(stable_id(self.source_id, uid, role, key[1]))
            if a is not None:
                yield NormalizedRow("address", a)
            nc = classify(name)
            party_id = stable_id(self.source_id, uid, role, clean(name))
            yield ctx.fact(
                "party", party_id=party_id, raw_name=name, party_kind=nc.party_kind,
                org_form=nc.org_form, org_name_norm=nc.org_name_norm,
                address_id=None if a is None else a["address_id"],
            )  # fmt: skip
            yield ctx.fact("case_party", case_uid=uid, party_id=party_id, role=role)
        amount = money(f.get("Approximate Judgment"))
        bound = min(date(year, 12, 31), today, *(d for d, _ in dated[:1]))
        judgment_uid = f"{uid}:writ:{number}"
        yield ctx.fact(
            "judgment", judgment_uid=judgment_uid, case_uid=uid, entered_on=bound,
            principal=amount, interest=None, costs=None, rate=None,
            judgment_type="other" if equity_case else "money", lien_instrument_uid=None,
        )  # fmt: skip
        yield from obligor_rows(ctx, judgment_uid, debtors)
        yield ctx.fact("judgment_event", judgment_uid=judgment_uid, event="execution_issued",
                       event_date=bound, amount=amount)  # fmt: skip
