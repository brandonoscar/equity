"""Railroad Commission of Texas, Organization Report (Form P-5): every company or person that
operates oil, gas or pipeline facilities in Texas, with its officers, partners, owners and
resident agent, each with a mailing address (Tex. Nat. Res. Code 91.142 requires the filing).

What is emitted, from existing tables only:

- business: one per P-5 number, sos_id "RRC-P5:<6 digits>", name, mailing and location
  address, status (active, inactive, delinquent...), valid from the day the RRC set the
  organization up.
- business_role + party: each officer record, title as printed, role read from the title
  (ROLES), at the officer's mailing address. A resident agent is a registered_agent. A filing
  agent (who prepares the form) is 'other' and carries no address, so a consultant is not
  matched to the operator's property.
- source_record: the kept columns. The file's driver-licence columns are blank in every row
  of the public file and are never read; phone numbers are not kept.

The file (ORF850, monthly) is fixed-width text, record types 'A ' (organization) and 'K '
(officer); positions are from the RRC's manual (ORA001, October 2014). Partitions: P-5 number
modulo PARTS, from one download.

The RRC publishes it as a public file link on its MFT server: the page lists the files and a
form button downloads one, which is what fetch() posts (no login, no CAPTCHA;
mft.rrc.texas.gov/robots.txt answers 404).
"""

from __future__ import annotations

import gzip
import html
import json
import re
from collections.abc import Iterator, Mapping
from datetime import UTC, date, datetime
from typing import Any, ClassVar

from equity.adapters.base import Adapter, Fetched, FetchRequest, HealthReport, NormalizedRow
from equity.adapters.federal.bulk_files import Holder, address, emit_business, scrub_json, text
from equity.adapters.http import PoliteClient, Response
from equity.adapters.licenses import names_someone, parse_date
from equity.adapters.rows import RecordContext, canonical_json
from equity.adapters.tyler_selfservice import SessionTransport
from equity.matching.orgs import classify

PAGE = "https://www.rrc.texas.gov/resource-center/research/data-sets-available-for-download/"
LINK = "https://mft.rrc.texas.gov/link/04652169-eed6-4396-9019-2e270e790f6c"
POST = "https://mft.rrc.texas.gov/webclient/godrive/PublicGoDrive.xhtml"
FILE = "orf850.txt.gz"
CHECKED_ON = "2026-12-25"
PARTS = 8

# field -> (first position, length), 1-based as in the manual.
ORG = {
    "number": (3, 6), "name": (9, 32), "status": (42, 1), "addr_1": (71, 31),
    "addr_2": (102, 31), "city": (133, 13), "state": (146, 2), "zip": (148, 5),
    "loc_1": (157, 31), "loc_2": (188, 31), "loc_city": (219, 13), "loc_state": (232, 2),
    "loc_zip": (234, 5), "built": (243, 8), "inactive": (251, 8), "last_filed": (295, 8),
}  # fmt: skip
OFFICER = {
    "number": (3, 6), "name": (41, 32), "title": (73, 32), "addr_1": (105, 31),
    "addr_2": (136, 31), "city": (167, 13), "state": (180, 2), "zip": (182, 5),
}  # fmt: skip
NAMES = ("name",)
STREETS = ("addr_1", "addr_2", "loc_1", "loc_2")
# Codes the manual documents; any other code is kept as printed.
STATUS = {"A": "active", "I": "inactive", "D": "delinquent", "S": "see remarks"}
_ROLES = (  # first match wins; anything else that names a post is an officer
    (re.compile(r"\bRESIDENT AGENT\b|\bREGISTERED AGENT\b"), "registered_agent"),
    (re.compile(r"\bAGENT\b|\bATTORNEY\b|\bCONSULTANT\b"), "other"),
    (re.compile(r"\bMANAGER\b|\bMANAGING\b"), "manager"),
    (re.compile(r"\bMEMBER\b"), "member"),
    (re.compile(r"\bOWNER\b|\bPARTNER\b|\bVENTURER\b|\bTRUSTEE\b|\bPROPRIETOR\b"), "other"),
    (re.compile(r"\bDIRECTOR\b"), "director"),
)


def role_of(title: str | None) -> str:
    if title is None:
        return "other"
    t = title.upper()
    if re.search(r"\bPRESIDENT\b|\bSECRETARY\b|\bTREASURER\b|\bC[EFO]O\b|\bOFFICER\b", t):
        return "officer"
    return next((role for rx, role in _ROLES if rx.search(t)), "other")


def cut(line: str, layout: Mapping[str, tuple[int, int]]) -> dict[str, str]:
    out: dict[str, str] = {}
    for k, (at, n) in layout.items():
        if (v := text(line[at - 1 : at - 1 + n])) and v.strip("0 "):
            out[k] = v
    return out


def parse_file(body: bytes, part: int, parts: int = PARTS) -> list[dict[str, Any]]:
    """The organizations whose number falls in `part`, each with its officer records."""
    orgs: dict[str, dict[str, Any]] = {}
    for raw in body.split(b"\n"):
        kind = raw[:2]
        if kind not in (b"A ", b"K ") or not raw[2:8].isdigit() or int(raw[2:8]) % parts != part:
            continue
        line = raw.decode("latin-1").rstrip("\r")
        if kind == b"A ":
            orgs[line[2:8]] = {**cut(line, ORG), "number": line[2:8], "officers": []}
        elif line[2:8] in orgs:
            officer = cut(line, OFFICER)
            officer.pop("number", None)
            if officer.get("name"):
                orgs[line[2:8]]["officers"].append(officer)
    return [orgs[k] for k in sorted(orgs)]


def form_fields(page: str) -> dict[str, str]:
    """The fields the page posts when FILE's link is clicked."""
    button = next((m[1] for m in re.finditer(
        r'<a id="(fileTable:\d+:[\w-]+)"[^>]*>\s*([^<\s][^<]*?)\s*<', page)
        if html.unescape(m[2]) == FILE), None)  # fmt: skip
    form = re.search(r'<form id="fileList".*?</form>', page, re.S)
    state = re.search(r'name="javax\.faces\.ViewState"[^>]*\bvalue="([^"]+)"',
                      form[0] if form else "")  # fmt: skip
    if button is None or state is None:
        raise RuntimeError(f"{LINK}: the page no longer lists {FILE}")
    return {button: button, "fileTable_selection": "", "fileList_SUBMIT": "1",
            "javax.faces.ViewState": html.unescape(state[1])}  # fmt: skip


class TXRRCOrganizations(Adapter):
    source_id: ClassVar[str] = "tx.rrc.p5_organizations"
    adapter_version: ClassVar[str] = "1"
    access_method: ClassVar[str] = "bulk"
    pii_fields: ClassVar[tuple[str, ...]] = (*NAMES, *STREETS)

    def __init__(self, client: PoliteClient | None = None) -> None:
        if client is None:
            session = SessionTransport()
            client = PoliteClient(min_interval_s=2.0, timeout_s=600.0, transport=session.get,
                                  post_transport=session.post)  # fmt: skip
        self.client = client
        self._file: tuple[Response, bytes] | None = None

    def source_row(self) -> Mapping[str, Any]:
        return {
            "source_id": self.source_id,
            "kind": "sos",  # nearest kind: a registry of names
            "jurisdiction": "48",
            "access_method": self.access_method,
            "base_url": LINK,
            "terms_url": PAGE,
            "terms_summary": (
                "Railroad Commission of Texas public data set 'P5 Organization', monthly, "
                "free, no login; Texas public information, no use restriction stated on the "
                "data set page. Phone numbers are not kept."
            ),
            "terms_checked_on": CHECKED_ON,
            "robots_checked_on": CHECKED_ON,
            "cost_model": "free",
        }

    def partitions(self) -> Iterator[dict[str, str]]:
        for part in range(PARTS):
            yield {"part": str(part)}

    def _page(self) -> dict[str, str]:
        resp = self.client.get(LINK)
        if resp.status != 200:
            raise RuntimeError(f"{LINK}: HTTP {resp.status}")
        return form_fields(resp.content.decode("utf-8", errors="replace"))

    def _download(self) -> tuple[Response, bytes]:
        if self._file is None:
            resp = self.client.post_form(POST, self._page())
            if resp.status != 200 or resp.content[:2] != b"\x1f\x8b":
                raise RuntimeError(f"{LINK}: HTTP {resp.status} ({resp.content_type}), not {FILE}")
            self._file = (resp, gzip.decompress(resp.content))
        return self._file

    def fetch(self, request: FetchRequest) -> Fetched:
        """params: part (P-5 number modulo PARTS); limit (fixtures: the first organizations)."""
        p = request.params
        part = int(p["part"])
        if part not in range(PARTS):
            raise ValueError(f"bad part {part}")
        resp, body = self._download()
        orgs = parse_file(body, part)
        if not orgs:
            raise RuntimeError(f"{FILE}: no organization in part {part}: the layout changed")
        if "limit" in p:
            orgs = orgs[: int(p["limit"])]
        return Fetched(self.source_id, f"{LINK} {FILE} part={part}/{PARTS}", resp.retrieved_at,
                       200, canonical_json({"part": part, "orgs": orgs}),
                       "application/json")  # fmt: skip

    @classmethod
    def scrub_fixture(cls, content: bytes) -> bytes:
        from equity.schema.ids import stable_id

        data = json.loads(scrub_json(content, NAMES, STREETS))
        for o in data["orgs"]:
            o["number"] = f"{int(stable_id('scrub', 'p5', o['number'])[:12], 16) % 10**6:06d}"
        return canonical_json(data)

    def normalize(self, fetched: Fetched) -> Iterator[NormalizedRow]:
        data = json.loads(fetched.content)
        observed = fetched.retrieved_at.astimezone(UTC).date()
        for o in data["orgs"]:
            name = text(o.get("name"))
            if name is None:
                continue
            ctx = RecordContext(fetched, "48", o["number"], "p5_organization", o)
            yield ctx.source_record()
            days = [d for k in ("built", "last_filed")
                    if (d := _day(o.get(k))) is not None and d <= observed]  # fmt: skip
            code = o.get("status")
            ended = _day(o.get("inactive")) if code == "I" else None
            yield from emit_business(
                ctx, source_id=self.source_id, sos_id=f"RRC-P5:{o['number']}", name=name,
                valid_from=days[0] if days else observed,
                status=STATUS.get(code, code) if code else None,
                status_date=ended if ended is not None and ended <= observed else None,
                principal=_place(o, "loc_1", "loc_2", "loc_city", "loc_state", "loc_zip"),
                mailing=_place(o, "addr_1", "addr_2", "city", "state", "zip"),
                holders=[h for r in o["officers"] if (h := _holder(r)) is not None],
            )  # fmt: skip

    def health(self) -> HealthReport:
        try:
            self._page()
        except (RuntimeError, OSError) as exc:
            return HealthReport(self.source_id, False, datetime.now(UTC), repr(exc))
        return HealthReport(self.source_id, True, datetime.now(UTC), f"{FILE} is listed")


def _day(value: Any) -> date | None:
    d = parse_date(value)
    return d if d is not None and d.year >= 1900 else None


def _place(r: Mapping[str, Any], *keys: str) -> dict[str, Any] | None:
    one, two, city, state, zip_code = keys
    street = " ".join(v for k in (one, two) if (v := r.get(k)))
    return address(street, r.get(city), r.get(state), r.get(zip_code))


def _holder(r: Mapping[str, Any]) -> Holder | None:
    """An officer record. Names print 'LAST, FIRST MIDDLE' for people."""
    who = text(r.get("name"))
    if who is None or not names_someone(who):
        return None
    title = text(r.get("title"))
    role = role_of(title)
    agent = role == "other" and title is not None and "AGENT" in title.upper()
    where = None if agent else _place(r, "addr_1", "addr_2", "city", "state", "zip")
    parts: dict[str, str | None] = {}
    last, comma, rest = who.partition(",")
    if comma and rest.split() and last.strip() and classify(who).party_kind != "org":
        given = rest.split()
        parts = {"first_name": given[0], "middle": " ".join(given[1:]) or None,
                 "last_name": last.strip()}  # fmt: skip
    return Holder(role, title, who, where, person=bool(parts), parts=parts)
