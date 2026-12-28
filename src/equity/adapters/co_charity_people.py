"""co.sos.charity_people: who runs or acts for each organization in Colorado's charity register
(Department of State, "Persons Associated with Charitable Organizations, Paid Solicitors, and
Professional Fundraising Consultants in Colorado", data.colorado.gov mr4v-jz8u, Public Domain).

The list prints everyone named in every filing, so a person who serves ten years is printed ten
times (3,487,726 rows for 29,839 organizations on 2026-12-27). Stored: one role per person, role
and organization. The organization is the business row of co.sos.charities (the same register's
filings, 37wu-kn3g): roles point at its sos_id, "CO-CHAR:" + entity id, and no business is
written here.

  role        registered_agent (person type REGAGNT); for the others the printed title read as
              for Form 990 officers (equity.adapters.federal.irs_990.role_of): an office is
              'officer', a seat on the board 'director', anything else 'other'. The board's
              chair (BODCHR) without such a title is 'director', the keeper of the records
              (CUSTODIAN) 'other'.
  title       as printed in the last filing that names the person in that role.
  valid_from  the day the register approved the first filing that names the person in that role.
  valid_to    the day it approved the organization's first later filing that lists people and
              not this one; empty while the last such filing still names them. Someone who left
              and came back has one role over the whole time. Filing dates come from the
              register of filings, joined by document id.
  address     as printed in the last filing that has one (about half the rows).

Not read at all: the phone column. A row whose filing has no date in the register gives a role
from the day of reading.
"""

from __future__ import annotations

import json
import re
from collections import defaultdict
from collections.abc import Iterator, Mapping
from datetime import UTC, date, datetime
from typing import Any, ClassVar

from equity.adapters.base import Adapter, Fetched, FetchRequest, HealthReport, NormalizedRow
from equity.adapters.federal.irs_990 import role_of
from equity.adapters.http import PoliteClient
from equity.adapters.rows import RecordContext, canonical_json
from equity.adapters.socrata import SocrataQuery, fetch_all, quote
from equity.adapters.state_parcels import normalized_address
from equity.matching.orgs import classify, clean
from equity.schema.ids import stable_id

PORTAL = "https://data.colorado.gov"
PEOPLE = "mr4v-jz8u"
FILINGS = "37wu-kn3g"
ORG_PREFIX = "CO-CHAR:"  # config/licenses/co.sos.charities.yaml id_prefix
PLAN_KEYS = 1_500  # organizations a partition reads: about 175,000 rows
WHO = ("businessname", "firstname", "middlename", "lastname")
ADDRESS = ("principaladdress", "principalcity", "principalstate", "principalzipcode")
COLUMNS = ("entityid", "entitytype", "documentid", "title", "persontype", *WHO, *ADDRESS)


def _text(value: Any) -> str | None:
    return " ".join(str(value).split()) or None if value is not None else None


def _day(value: Any) -> date | None:
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def role_for(row: Mapping[str, Any]) -> str:
    kind = _text(row.get("persontype"))
    if kind == "REGAGNT":
        return "registered_agent"
    ((role, _),) = role_of({"title": row.get("title")})
    return "director" if role == "other" and kind == "BODCHR" else role


def name_of(row: Mapping[str, Any]) -> str | None:
    return _text(row.get("businessname")) or _text(" ".join(str(row.get(c) or "") for c in WHO[1:]))


class ColoradoCharityPeople(Adapter):
    source_id: ClassVar[str] = "co.sos.charity_people"
    access_method: ClassVar[str] = "api"
    adapter_version: ClassVar[str] = "1"
    pii_fields: ClassVar[tuple[str, ...]] = (*WHO, "principaladdress")

    def __init__(self, client: PoliteClient | None = None) -> None:
        self.client = client or PoliteClient(min_interval_s=1.0, timeout_s=300.0)

    def source_row(self) -> Mapping[str, Any]:
        return {
            "source_id": self.source_id,
            "kind": "sos",
            "jurisdiction": "08",
            "access_method": self.access_method,
            "base_url": f"{PORTAL}/resource/{PEOPLE}.json",
            "terms_url": f"{PORTAL}/d/{PEOPLE}",
            "terms_summary": "Public Domain (dataset license field).",
            "terms_checked_on": "2026-12-27",
            "robots_checked_on": "2026-12-27",
            "cost_model": "free",
        }

    @classmethod
    def change_targets(cls) -> tuple[tuple[str, str], ...] | None:
        return tuple(("socrata", f"{PORTAL}/api/views/{d}.json") for d in (PEOPLE, FILINGS))

    def _query(self, dataset: str, where: str, select: tuple[str, ...],
               order: tuple[str, ...] = ("entityid", ":id")) -> SocrataQuery:  # fmt: skip
        return SocrataQuery(PORTAL, dataset, where, order, select=select)

    def partitions(self) -> Iterator[dict[str, str]]:
        """Ranges of the organization id, PLAN_KEYS organizations each."""
        q = self._query(PEOPLE, "entityid IS NOT NULL", ("distinct entityid as k",), ("entityid",))
        rows, _ = fetch_all(self.client, q)
        keys = sorted(str(r["k"]) for r in rows)
        firsts = keys[::PLAN_KEYS]
        for lo, hi in zip(firsts, [*firsts[1:], ""], strict=True):
            yield {"lo": lo, "hi": hi}

    def fetch(self, request: FetchRequest) -> Fetched:
        """params: lo, hi (organization ids; empty hi = open end); limit (fixtures: about that
        many rows, of whole organizations)."""
        p = request.params
        where = f"entityid >= {quote(p['lo'])}"
        if p.get("hi"):
            where += f" AND entityid < {quote(p['hi'])}"
        limit = int(p["limit"]) if "limit" in p else None
        q = self._query(PEOPLE, where, COLUMNS)
        if limit:
            q = SocrataQuery(PORTAL, PEOPLE, where, q.order_by, limit, COLUMNS)
        rows, resp = fetch_all(self.client, q, max_pages=1 if limit else 10_000,
                               sample=limit is not None)  # fmt: skip
        if limit and len({r["entityid"] for r in rows}) > 1:  # the last one may be cut
            rows = [r for r in rows if r["entityid"] != rows[-1]["entityid"]]
        if limit and rows:
            where = f"entityid >= {quote(p['lo'])} AND entityid <= {quote(rows[-1]['entityid'])}"
        dates, _ = fetch_all(self.client, self._query(
            FILINGS, where, ("entityid", "documentid", "registrationapproveddate")))  # fmt: skip
        body = {"where": where, "rows": rows, "filings": dates}
        return Fetched(self.source_id, f"{q.url}?$where={where}", resp[-1].retrieved_at, 200,
                       canonical_json(body), "application/json")  # fmt: skip

    def normalize(self, fetched: Fetched) -> Iterator[NormalizedRow]:
        data = json.loads(fetched.content)
        observed = fetched.retrieved_at.astimezone(UTC).date()
        approved: dict[str, date] = {}
        for f in data["filings"]:
            day, doc = _day(f.get("registrationapproveddate")), _text(f.get("documentid"))
            if doc and day and day <= observed:
                approved[doc] = max(day, approved.get(doc, day))
        by_org: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for row in data["rows"]:
            by_org[str(row["entityid"])].append(row)
        for org in sorted(by_org):
            yield from self._organization(fetched, observed, org, by_org[org], approved)

    def _organization(self, fetched: Fetched, observed: date, org: str,
                      rows: list[dict[str, Any]], approved: Mapping[str, date],
                      ) -> Iterator[NormalizedRow]:  # fmt: skip
        listed: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
        lists: set[tuple[date, str]] = set()  # every dated filing of theirs that lists people
        for row in rows:
            who, doc = name_of(row), str(row.get("documentid") or "")
            if who is None or not any(ch.isalpha() for ch in who):
                continue
            listed[role_for(row), clean(who)].append(row)
            if doc in approved:
                lists.add((approved[doc], doc))

        def when(row: Mapping[str, Any]) -> tuple[date, str, bytes]:
            doc = str(row.get("documentid") or "")
            return approved.get(doc, date.min), doc, canonical_json(row)

        for (role, key), named in sorted(listed.items()):
            named.sort(key=when)
            last = named[-1]
            docs = sorted({str(r.get("documentid") or "") for r in named})
            days = [approved[d] for d in docs if d in approved]
            start = min(days, default=observed)
            later = [day for day, d in lists if days and day > max(days)]
            shown = next((r for r in reversed(named) if _text(r.get("principaladdress"))), None)
            printed = {**last, **{c: shown.get(c) for c in ADDRESS if shown and shown.get(c)}}
            printed.pop("documentid", None)
            record_key = f"{org}|{role}|{key}"
            ctx = RecordContext(fetched, "08", record_key, "co_charity_person",
                                {**printed, "documentids": docs})  # fmt: skip
            yield ctx.source_record()
            address_id = None
            if shown is not None:
                street, city, state, zipcode = (_text(shown.get(c)) for c in ADDRESS)
                zip5 = re.match(r"\d{5}", zipcode or "")
                addr = normalized_address(street, city, state, zip5[0] if zip5 else None)
                if addr is not None:
                    yield NormalizedRow("address", addr)
                    address_id = addr["address_id"]
            who = str(name_of(last))
            kind = classify(who)
            person = _text(last.get("businessname")) is None and kind.party_kind != "org"
            party_id = stable_id(self.source_id, org, role, key)
            yield ctx.fact(
                "party", party_id=party_id, raw_name=who, party_kind=kind.party_kind,
                org_form=kind.org_form, org_name_norm=kind.org_name_norm, address_id=address_id,
                first_name=_text(last.get("firstname")) if person else None,
                middle=_text(last.get("middlename")) if person else None,
                last_name=_text(last.get("lastname")) if person else None, suffix=None,
            )  # fmt: skip
            yield ctx.fact(
                "business_role", sos_id=ORG_PREFIX + org, party_id=party_id, role=role,
                title=_text(last.get("title")), valid_from=start,
                valid_to=min(later, default=None),
            )  # fmt: skip

    def health(self) -> HealthReport:
        now = datetime.now(UTC)
        q = SocrataQuery(PORTAL, PEOPLE, "entityid IS NOT NULL", (":id",), 1, COLUMNS)
        try:
            rows, _ = fetch_all(self.client, q, max_pages=1, sample=True)
        except (RuntimeError, OSError) as exc:
            return HealthReport(self.source_id, False, now, str(exc))
        return HealthReport(self.source_id, bool(rows), now, "ok" if rows else "no rows")
