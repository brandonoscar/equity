"""EPA Facility Registry Service (FRS): the companies and people EPA's program systems name as
owner, operator, parent company, permittee or responsible party of a regulated site, with the
site's own name and street address.

What is emitted, from existing tables only:

- business: one per facility that has at least one such name, sos_id "FRS:<registry id>", the
  facility's primary name, its location as the principal address, valid from the day FRS
  created the record.
- business_role + party: each owner / operator name, role 'other', title = the affiliation as
  printed ('OWNER', 'OPERATOR', 'PARENT COMPANY'; several joined with '; '), at its mailing
  address when printed; valid_to when every program that lists the name has ended it.
  A person named only as permittee or responsible party carries no address: most are the
  permit holder's staff (one name covers over 100 Florida sites), and the matcher links a
  person at a role holder's address to that company automatically.
- source_record: the kept columns of the facility and its names.

Not kept: contacts who only answer for the site (regulatory, technical, emergency, public
contacts: employees, not owners), addressees of mail, phone numbers, e-mail addresses, DUNS
numbers and placeholder names ('NOT REQUIRED', 'SAME').

Partitions: each state's combined zip in PARTS parts by registry id. The zip is downloaded
once into the work cache and read as a stream.

Source: https://www.epa.gov/frs/epa-state-combined-csv-download-files (zips on
ordsext.epa.gov, rewritten about monthly; U.S. government work, free, no login. That host's
robots.txt redirects to a sign-in page, which holds no rule).
"""

from __future__ import annotations

import csv
import json
import re
from collections import defaultdict
from collections.abc import Iterator, Mapping
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any, ClassVar

from equity.adapters.base import Adapter, Fetched, FetchRequest, HealthReport, NormalizedRow
from equity.adapters.federal import bulk_zip
from equity.adapters.federal.bulk_files import (
    Holder,
    address,
    emit_business,
    jurisdiction,
    scrub_json,
    text,
)
from equity.adapters.licenses import names_someone, parse_date
from equity.adapters.rows import RecordContext, canonical_json
from equity.matching.orgs import classify, clean

PAGE = "https://www.epa.gov/frs/epa-state-combined-csv-download-files"
BASE = "https://ordsext.epa.gov/FLA/www3/state_files"
FILE = re.compile(r"/state_combined_([a-z]{2})\.zip$")
CHECKED_ON = "2026-12-25"
PARTS = 4
MAX_AGE_S = 25 * 86400.0
# Affiliations that say who owns, runs or answers for the site.
OWNERSHIP = frozenset({
    "OWNER", "OPERATOR", "OWNER/OPERATOR", "PARENT COMPANY", "PARENT COMPANY 1",
    "PARENT COMPANY 2", "PARENT OWNER", "PART PARENT OWNER", "JOINT PARENT COMPANY",
    "FORMER OWNER", "FORMER OPERATOR", "PERMITTEE", "PERMITEE", "RESPONSIBLE PARTY", "LESSEE",
    "TRANSMISSION OR DISTRIBUTION SYSTEM OWNER",
})  # fmt: skip
PLACEHOLDERS = frozenset({"NOT REQUIRED", "SAME", "SAME AS ABOVE", "NOT AVAILABLE", "NOT GIVEN",
                          "NOT PROVIDED", "NOT APPLICABLE", "OWNER", "OPERATOR", "VACANT",
                          "PRIVATE", "OWNERNAME", "OPERNAME", "NO NAME", "UNKNOWN OWNER",
                          "NON NOTIFIER", "NON NOTIFIED", "NONNOTIFIER"})  # fmt: skip
# A person under these alone is mostly the permit holder's employee, not an owner.
PERMIT_ONLY = frozenset({"PERMITTEE", "PERMITEE", "RESPONSIBLE PARTY"})
WHO = ("PGM_SYS_ACRNM", "PGM_SYS_ID", "AFFILIATION_TYPE", "START_DATE", "END_DATE",
       "MAILING_ADDRESS", "SUPPLEMENTAL_ADDRESS", "CITY_NAME", "STATE_CODE",
       "POSTAL_CODE")  # fmt: skip
SITE = ("REGISTRY_ID", "PRIMARY_NAME", "LOCATION_ADDRESS", "SUPPLEMENTAL_LOCATION", "CITY_NAME",
        "STATE_CODE", "POSTAL_CODE", "CREATE_DATE")  # fmt: skip


def names_an_owner(name: str) -> bool:
    return names_someone(name) and clean(name) not in PLACEHOLDERS


def member_rows(path: Path, member: str) -> Iterator[dict[str, str]]:
    yield from csv.DictReader(bulk_zip.member_lines(path, member))


def in_part(registry_id: str, part: int) -> bool:
    return registry_id.isdigit() and int(registry_id) % PARTS == part


class EPAFacilityOwners(Adapter):
    source_id: ClassVar[str] = "us.epa.frs.owners_operators"
    adapter_version: ClassVar[str] = "1"
    access_method: ClassVar[str] = "bulk"
    pii_fields: ClassVar[tuple[str, ...]] = ("NAME", "PRIMARY_NAME", "MAILING_ADDRESS",
                                             "SUPPLEMENTAL_ADDRESS", "LOCATION_ADDRESS",
                                             "SUPPLEMENTAL_LOCATION")  # fmt: skip

    def __init__(self, client: bulk_zip.DownloadClient | None = None) -> None:
        self.client = client or bulk_zip.DownloadClient(min_interval_s=2.0, timeout_s=900.0)

    def source_row(self) -> Mapping[str, Any]:
        return {
            "source_id": self.source_id,
            "kind": "sos",  # nearest kind: a federal registry of sites and their companies
            "jurisdiction": "US",
            "access_method": self.access_method,
            "base_url": PAGE,
            "terms_url": "https://www.epa.gov/web-policies-and-procedures/epa-disclaimers",
            "terms_summary": (
                "EPA Facility Registry Service state combined CSV files; U.S. government work, "
                "free, no login. EPA disclaims completeness and timeliness. Phone numbers, "
                "e-mail addresses, DUNS numbers and non-owner contacts are not kept."
            ),
            "terms_checked_on": CHECKED_ON,
            "robots_checked_on": CHECKED_ON,
            "cost_model": "free",
        }

    def states(self) -> list[str]:
        resp = self.client.get(PAGE)
        if resp.status != 200:
            raise RuntimeError(f"HTTP {resp.status} from {PAGE}")
        hrefs = re.findall(r'href\s*=\s*["\']([^"\']+)["\']',
                           resp.content.decode("utf-8", errors="replace"))  # fmt: skip
        return sorted({m.group(1) for h in hrefs if (m := FILE.search(h))})

    def partitions(self) -> Iterator[dict[str, str]]:
        states = self.states()
        if not states:
            raise RuntimeError(f"no state file linked from {PAGE}")
        for st in states:
            for part in range(PARTS):
                yield {"state": st, "part": str(part)}

    def fetch(self, request: FetchRequest) -> Fetched:
        """params: state ('la'), part (registry id modulo PARTS); limit (fixtures)."""
        p = request.params
        st, part = p["state"].lower(), int(p["part"])
        if not re.fullmatch(r"[a-z]{2}", st) or part not in range(PARTS):
            raise ValueError(f"bad state or part: {dict(p)}")
        url = f"{BASE}/state_combined_{st}.zip"
        path, _, _ = bulk_zip.locate_zip(self.client, self.source_id, url, {}, MAX_AGE_S)
        names: dict[str, list[dict[str, str]]] = defaultdict(list)
        for member, column in (("ORGANIZATION", "ORG_NAME"), ("CONTACT", "FULL_NAME")):
            for r in member_rows(path, f"{st.upper()}_{member}_FILE.CSV"):
                rid = r["REGISTRY_ID"]
                if not in_part(rid, part) or r["AFFILIATION_TYPE"].strip() not in OWNERSHIP:
                    continue
                who = text(r[column])
                if who is None or not names_an_owner(who):
                    continue
                kept = {k: v for k in WHO if (v := text(r.get(k))) is not None}
                names[rid].append({"NAME": who, **kept})
        sites: list[dict[str, Any]] = []
        for r in member_rows(path, f"{st.upper()}_FACILITY_FILE.CSV"):
            if (rid := r["REGISTRY_ID"]) in names:
                site = {k: v for k in SITE if (v := text(r.get(k))) is not None}
                sites.append({**site, "names": names.pop(rid)})
        sites.sort(key=lambda s: str(s["REGISTRY_ID"]))
        if "limit" in p:
            sites = sites[: int(p["limit"])]
        body = {"state": st, "part": part, "sites": sites}
        return Fetched(self.source_id, f"{url} part={part}/{PARTS}", bulk_zip.file_time(path), 200,
                       canonical_json(body), "application/json")  # fmt: skip

    @classmethod
    def scrub_fixture(cls, content: bytes) -> bytes:
        """Names and streets pseudonymized; registry and program ids (public lookup keys that
        would undo it) replaced by made-up ones."""
        from equity.schema.ids import stable_id

        data = json.loads(scrub_json(content, ("NAME", "PRIMARY_NAME"), cls.pii_fields[2:]))
        for s in data["sites"]:
            s["REGISTRY_ID"] = str(int(stable_id("scrub", "frs", s["REGISTRY_ID"])[:12], 16)
                                   % 10**12)  # fmt: skip
            for n in s["names"]:
                n["PGM_SYS_ID"] = stable_id("scrub", "pgm", n.get("PGM_SYS_ID") or "")[:12]
        return canonical_json(data)

    def normalize(self, fetched: Fetched) -> Iterator[NormalizedRow]:
        data = json.loads(fetched.content)
        observed = fetched.retrieved_at.astimezone(UTC).date()
        seen: set[str] = set()
        for s in data["sites"]:
            rid, name = str(s["REGISTRY_ID"]), text(s.get("PRIMARY_NAME"))
            if name is None or rid in seen:
                continue
            seen.add(rid)
            st = s.get("STATE_CODE") or str(data["state"]).upper()
            ctx = RecordContext(fetched, jurisdiction(st), rid, "regulated_facility", s)
            yield ctx.source_record()
            made = parse_date(s.get("CREATE_DATE"))
            yield from emit_business(
                ctx, source_id=self.source_id, sos_id=f"FRS:{rid}", name=name,
                valid_from=made if made is not None and made <= observed else observed,
                principal=address(s.get("LOCATION_ADDRESS"), s.get("CITY_NAME"), st,
                                  s.get("POSTAL_CODE")),
                holders=holders_of(s["names"]),
            )  # fmt: skip

    def health(self) -> HealthReport:
        try:
            states = self.states()
        except (RuntimeError, OSError) as exc:
            return HealthReport(self.source_id, False, datetime.now(UTC), repr(exc))
        return HealthReport(self.source_id, len(states) >= 50, datetime.now(UTC),
                            f"{len(states)} state files", rows=None)  # fmt: skip


def holders_of(names: list[dict[str, str]]) -> list[Holder]:
    """One holder per name: its affiliations joined, the address of its latest row that has
    one, and an end date only when every row naming it has ended."""
    by_name: dict[str, list[dict[str, str]]] = defaultdict(list)
    for n in names:
        by_name[clean(n["NAME"])].append(n)
    out: list[Holder] = []
    for _, rows in sorted(by_name.items()):
        rows.sort(key=lambda r: (parse_date(r.get("START_DATE")) or date.min,
                                 canonical_json(r)), reverse=True)  # fmt: skip
        ends = [parse_date(r.get("END_DATE")) for r in rows]
        known = [e for e in ends if e is not None]
        where = next((a for r in rows if (a := address(
            " ".join(v for k in ("MAILING_ADDRESS", "SUPPLEMENTAL_ADDRESS") if (v := r.get(k))),
            r.get("CITY_NAME"), r.get("STATE_CODE"), r.get("POSTAL_CODE")))
            is not None), None)  # fmt: skip
        kinds = {r["AFFILIATION_TYPE"] for r in rows}
        if kinds <= PERMIT_ONLY and classify(rows[0]["NAME"]).party_kind != "org":
            where = None
        out.append(Holder(
            "other", "; ".join(sorted(kinds)), rows[0]["NAME"],
            where, valid_to=max(known) if len(known) == len(ends) else None,
        ))  # fmt: skip
    return out
