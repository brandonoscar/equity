"""Vermont Superior Court, Probate Division: upcoming estate hearings from the court calendars.

vtcourts.gov publishes one calendar page per court unit (`court-calendars/<code>_cal.htm`,
UTF-16 HTML, regenerated overnight, "As of <date time>"), listed on
https://www.vtcourts.gov/court-calendars. The 14 probate units are the pages whose code ends
in `p` (anp Addison ... wrp Windsor). Each page lists the hearings set for the next few
weeks, grouped by day and judge: date, time and courtroom; the case caption, docket number
and proceeding; and the parties with their roles and attorneys.

Only decedents' estates are kept (caption 'Estate of: <name>'). Guardianships, name changes,
adoptions and confidential cases are dropped at fetch time and never stored.

Each estate (one per unit and docket number in a fetch) becomes, under one source record:
  court_case    case_uid 'vt.<county>.probate:<DOCKET>', case_type 'Estate'
  party         the decedent (from the caption) and each named party; no addresses are
                printed, so a decedent's name is a lead to check, never a match
  case_party    the calendar's roles mapped to the closed case_party vocabulary (V0005):
                  decedent (caption)                                -> 'debtor' (the estate
                    is what the creditors claim against)
                  Administrator, Executor (Co-, Special, Successor, Proposed,
                    Petitioner/...), Trustee                         -> 'trustee' (fiduciary)
                  Creditor                                          -> 'creditor'
                  Petitioner, Beneficiary, relatives, guardians, Resident Agent,
                    Other                                           -> 'other'
                Counsel, interpreters and limited appearances are not parties and are
                dropped; attorneys stay in the raw record only.
  docket_entry  one per hearing on the calendar: 'Hearing set: <proceeding>, <time>,
                <courtroom>' dated the hearing day (a future date when fetched)

The calendar is a rolling forward window, so the source is snapshotted daily
(config/refresh.yaml) and the lake keeps every estate seen.
"""

from __future__ import annotations

import html
import json
import re
from collections.abc import Iterator, Mapping
from datetime import UTC, date, datetime
from typing import Any, ClassVar

from equity.adapters.base import Adapter, Fetched, FetchRequest, HealthReport, NormalizedRow
from equity.adapters.http import PoliteClient
from equity.adapters.rows import RecordContext, canonical_json
from equity.matching.orgs import classify, clean
from equity.schema.ids import stable_id

BASE = "https://www.vtcourts.gov/courts/court-calendars/"
INDEX = "https://www.vtcourts.gov/court-calendars"
STATE_FIPS = "50"
# Probate unit page code -> (county, county FIPS).
UNITS: dict[str, tuple[str, str]] = {
    "anp": ("Addison", "50001"),
    "bnp": ("Bennington", "50003"),
    "cap": ("Caledonia", "50005"),
    "cnp": ("Chittenden", "50007"),
    "exp": ("Essex", "50009"),
    "fnp": ("Franklin", "50011"),
    "gip": ("Grand Isle", "50013"),
    "lep": ("Lamoille", "50015"),
    "oep": ("Orange", "50017"),
    "osp": ("Orleans", "50019"),
    "rdp": ("Rutland", "50021"),
    "wnp": ("Washington", "50023"),
    "wmp": ("Windham", "50025"),
    "wrp": ("Windsor", "50027"),
}
_ESTATE = re.compile(r"^Estate of:\s*(?P<name>.+)$", re.IGNORECASE)
_JUDGE = re.compile(r"Cases Heard by\s*(?P<judge>[^<]*)</b>", re.IGNORECASE)
_ROW = re.compile(r"<tr>(?P<row>.*?)</tr>", re.IGNORECASE | re.DOTALL)
_CELL = re.compile(r"<td[^>]*>(.*?)</td>", re.IGNORECASE | re.DOTALL)
_BR = re.compile(r"<br\s*/?>", re.IGNORECASE)
_AS_OF = re.compile(r"As of\s+(\d{1,2}/\d{1,2}/\d{4}[^<]*)")
_PARTY = re.compile(r"^(?P<role>.+?)\s+-\s+(?P<name>.+?)(?:\s*\(\s*(?P<atty>[^()]*?)\s*\))?$")
_FIDUCIARY = re.compile(r"ADMINISTRAT|EXECUT|TRUSTEE|FIDUCIARY|PERSONAL REPRESENTATIVE")
_NOT_PARTY = re.compile(r"COUNSEL|ATTORNEY|INTERPRETER|LIMITED APPEARANCE|GUARDIAN AD LITEM")


def _lines(cell: str) -> list[str]:
    """A cell's <br>-separated lines, tags dropped, entities and non-breaking spaces read,
    runs of spaces kept as two (the docket line separates its parts that way)."""
    out = []
    for part in _BR.split(cell):
        s = html.unescape(re.sub(r"<[^>]+>", " ", part)).replace("\xa0", " ")
        s = re.sub(r" {2,}", "  ", s.strip())
        if s:
            out.append(s)
    return out


def case_role(raw: str) -> str | None:
    """The case_party role for a calendar role ('Co-Executor' -> 'trustee'); None: not a
    party (counsel, interpreter)."""
    r = " ".join(raw.upper().split())
    if _NOT_PARTY.search(r):
        return None
    if r == "CREDITOR":
        return "creditor"
    if _FIDUCIARY.search(r):
        return "trustee"
    return "other"


def parse_calendar(page: str) -> dict[str, Any]:
    """{court, as_of, hearings: [...]} of one calendar page; estate hearings only."""
    title = re.search(r"<title>(.*?)</title>", page, re.IGNORECASE | re.DOTALL)
    as_of = _AS_OF.search(page)
    hearings: list[dict[str, Any]] = []
    judge = ""
    events = sorted([(m.start(), "judge", m) for m in _JUDGE.finditer(page)]
                    + [(m.start(), "row", m) for m in _ROW.finditer(page)],
                    key=lambda e: e[0])  # fmt: skip
    for _, what, m in events:
        if what == "judge":
            judge = " ".join(m["judge"].split())
            continue
        cells = _CELL.findall(m["row"])
        if len(cells) != 3:
            continue
        when, caption, people = (_lines(c) for c in cells)
        est = _ESTATE.match(caption[0]) if caption else None
        if est is None or len(when) < 1 or len(caption) < 2:
            continue
        docket, _, division = caption[1].partition("  ")
        parties = []
        for line in people:
            p = _PARTY.match(" ".join(line.split()))
            if p is None:
                continue
            parties.append({"role": p["role"].strip(), "name": p["name"].strip(),
                            "attorney": (p["atty"] or "").strip()})  # fmt: skip
        hearings.append({
            "hearing_date": when[0], "hearing_time": when[1] if len(when) > 1 else "",
            "place": " ".join(when[2:]), "judge": judge,
            "decedent": " ".join(est["name"].split()), "docket": docket.strip(),
            "division": division.strip(), "proceeding": " ".join(caption[2:]),
            "parties": parties,
        })  # fmt: skip
    return {
        "court": " ".join(html.unescape(title[1]).split()).removesuffix(" Calendar")
        if title
        else "",
        "as_of": " ".join(as_of[1].split()) if as_of else "",
        "hearings": hearings,
    }


def _date(text: str) -> date | None:
    m = re.match(r"(\d{1,2})/(\d{1,2})/(\d{4})", text.strip())
    if m is None:
        return None
    try:
        return date(int(m[3]), int(m[1]), int(m[2]))
    except ValueError:
        return None


def docket_norm(raw: str) -> str:
    return re.sub(r"\s+", "", raw.upper())


class VermontProbateCalendars(Adapter):
    source_id: ClassVar[str] = "vt.courts.probate_calendars"
    adapter_version: ClassVar[str] = "1"
    access_method: ClassVar[str] = "html"
    pii_fields: ClassVar[tuple[str, ...]] = ("decedent", "name", "attorney", "judge")

    def __init__(self, client: PoliteClient | None = None) -> None:
        self.client = client or PoliteClient(min_interval_s=2.0, timeout_s=120.0)

    def source_row(self) -> Mapping[str, Any]:
        return {
            "source_id": self.source_id,
            "kind": "court",
            "jurisdiction": STATE_FIPS,
            "access_method": self.access_method,
            "base_url": INDEX,
            "terms_url": "https://www.vtcourts.gov/about-vermont-judiciary/terms-use",
            "terms_summary": (
                "Vermont Judiciary public court calendars (one page per probate unit), free, "
                "no login, CAPTCHA or fee. The website policies page (terms-use) states no "
                "license, reuse or automated-access terms; it says accuracy cannot be "
                "guaranteed and schedules change. robots.txt (Drupal defaults) disallows "
                "only admin, search, user and oembed paths; the calendar pages carry a "
                "'noindex' meta tag (search engines), which does not restrict fetching. "
                "Estate hearings only; decedent names carry no address (a lead, not a match)."
            ),
            "terms_checked_on": "2026-12-09",
            "robots_checked_on": "2026-12-09",
            "cost_model": "free",
        }

    def partitions(self) -> Iterator[dict[str, str]]:
        for unit in UNITS:
            yield {"unit": unit}

    def fetch(self, request: FetchRequest) -> Fetched:
        """params: unit (a probate page code, e.g. 'cnp'); limit (fixtures: first hearings)."""
        unit = request.params.get("unit", "cnp")
        if unit not in UNITS:
            raise ValueError(f"{self.source_id}: unknown probate unit {unit!r}")
        url = f"{BASE}{unit}_cal.htm"
        resp = self.client.get(url)
        if resp.status != 200:
            raise RuntimeError(f"{self.source_id}: HTTP {resp.status} from {url}")
        raw = resp.content
        text = raw.decode("utf-16") if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else raw.decode(
            "utf-8", errors="replace")  # fmt: skip
        body = parse_calendar(text)
        if "limit" in request.params:
            body["hearings"] = body["hearings"][: int(request.params["limit"])]
        content = canonical_json({"url": url, "unit": unit, **body})
        return Fetched(self.source_id, url, resp.retrieved_at, 200, content, "application/json")

    def normalize(self, fetched: Fetched) -> Iterator[NormalizedRow]:
        data = json.loads(fetched.content)
        unit = str(data.get("unit", ""))
        if unit not in UNITS:
            return
        county, fips = UNITS[unit]
        court_id = f"vt.{county.lower().replace(' ', '_')}.probate"
        by_docket: dict[str, list[dict[str, Any]]] = {}
        for h in data.get("hearings") or []:
            norm = docket_norm(str(h.get("docket") or ""))
            if norm and str(h.get("decedent") or "").strip():
                by_docket.setdefault(norm, []).append(h)
        for norm in sorted(by_docket):
            hearings = sorted(by_docket[norm], key=canonical_json)
            yield from self._estate(fetched, court_id, fips, str(data.get("court") or ""),
                                    norm, hearings)  # fmt: skip

    def _estate(self, fetched: Fetched, court_id: str, fips: str, court: str, norm: str,
                hearings: list[dict[str, Any]]) -> Iterator[NormalizedRow]:  # fmt: skip
        uid = f"{court_id}:{norm}"
        ctx = RecordContext(fetched, fips, uid, "probate_hearing", hearings)
        yield ctx.source_record()
        yield ctx.fact(
            "court_case", case_uid=uid, court_id=court_id,
            case_number_raw=str(hearings[0]["docket"]), case_number_norm=norm,
            case_type="Estate", nature_of_suit=court or None, filed_on=None, closed_on=None,
            status="hearing scheduled",
        )  # fmt: skip
        named: list[tuple[str, str]] = []
        for h in hearings:
            named.append(("debtor", str(h["decedent"])))
            for p in h.get("parties") or []:
                role = case_role(str(p.get("role") or ""))
                if role is not None:
                    named.append((role, str(p.get("name") or "")))
        seen: set[tuple[str, str]] = set()
        for role, name in named:
            k = (role, clean(name))
            if not k[1] or k in seen:
                continue
            seen.add(k)
            nc = classify(name)
            party_id = stable_id(fetched.source_id, uid, role, k[1])
            yield ctx.fact(
                "party", party_id=party_id, raw_name=name, party_kind=nc.party_kind,
                org_form=nc.org_form, org_name_norm=nc.org_name_norm, address_id=None,
            )  # fmt: skip
            yield ctx.fact("case_party", case_uid=uid, party_id=party_id, role=role)
        entries: set[tuple[date, str]] = set()
        for h in hearings:
            on = _date(str(h.get("hearing_date") or ""))
            if on is None:
                continue
            bits = [str(h.get(k) or "").strip() for k in ("proceeding", "hearing_time", "place")]
            entries.add((on, "Hearing set: " + ", ".join(b for b in bits if b)))
        for on, text in sorted(entries):
            yield ctx.fact("docket_entry", case_uid=uid, entry_no=None, entry_date=on, text=text)

    def health(self) -> HealthReport:
        now = datetime.now(UTC)
        try:
            f = self.fetch(FetchRequest({"unit": "cnp"}))
        except (RuntimeError, OSError, ValueError) as exc:
            return HealthReport(self.source_id, False, now, repr(exc))
        data = json.loads(f.content)
        n = len(data["hearings"])
        ok = bool(data.get("as_of"))
        return HealthReport(self.source_id, ok, now, f"{n} estate hearings (Chittenden)",
                            ("as_of", "court", "hearings", "unit", "url"), n)  # fmt: skip
