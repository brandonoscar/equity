"""Maui County every owner of every parcel and CPR unit, from the certified roll's tables.

hi.maui.parcels (config/counties/15009.yaml) reads the certified parcel layer: one owner per
TMK. The same County of Maui service publishes the Real Property Tax tables behind it:
  RPFOWNER (table 11)  one row per owner of each TMK and CPR unit: Owner, OwnerType
  RPFMAIL  (table 10)  the tax-bill mailing names and addresses: MailName, MailAddr,
                       MailCity, MailState, MailZip, MailCountry (MailAddr2 repeats the
                       city/state/ZIP line and is not read)
Both are keyed by TMKfull: the 9-digit TMK (county digit 2, zone, section, plat, parcel) and a
4-digit CPR unit. Unit 0000 is the lot itself, '15009-<TMK>', the key hi.maui.parcels and
hi.statewide.parcels use. A CPR unit gets its own parcel_uid '15009-<TMK>-<unit>' and a
parcel_link (condo_unit_of) to its lot, as hi.honolulu.owners and hi.kauai.cpr_units key them.

An owner's mailing address is the RPFMAIL row of the same TMKfull whose MailName is the owner's
name (cleaned) and that carries an address; failing that, the TMKfull's only address when all
its addressed rows agree; otherwise none. Names on RPFMAIL that are not owners make no party.

A new certified service is published each year (2018-2026 items exist): repoint BASE together
with hi.maui.parcels when the 2027 one appears. Partitions are the zone and section digits.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterator, Mapping
from datetime import UTC, datetime
from typing import Any, ClassVar

from equity.adapters.arcgis import ArcGISQuery, fetch_all, get_json
from equity.adapters.base import Adapter, Fetched, FetchRequest, HealthReport, NormalizedRow
from equity.adapters.http import PoliteClient
from equity.adapters.rows import RecordContext, canonical_json
from equity.adapters.state_parcels import normalized_address
from equity.matching.orgs import classify, clean
from equity.schema.ids import stable_id

BASE = (
    "https://services3.arcgis.com/fsrDo0QMPlK9CkZD/arcgis/rest/services/"
    "Maui_County_Certified_Parcels_2026/FeatureServer"
)
OWNERS = f"{BASE}/11"
MAIL = f"{BASE}/10"
COUNTY = "15009"
OWNER_FIELDS = ("OBJECTID", "TMKfull", "Owner", "OwnerType")
MAIL_FIELDS = ("OBJECTID", "TMKfull", "MailName", "MailAddr", "MailCity", "MailState",
               "MailZip", "MailCountry")  # fmt: skip
_TMKFULL = re.compile(r"^2\d{12}$")
_PREFIX = re.compile(r"^2\d{2}$")
_ZIP = re.compile(r"^\s*(\d{5})")
_NULL = {"", "NULL", "NONE"}


def _text(v: Any) -> str | None:
    s = " ".join(str(v).split()) if v is not None else ""
    return None if s.upper() in _NULL else s


def parcel_uid(tmk_full: str) -> str:
    """'2390100010000' -> '15009-239010001'; a CPR unit keeps its 4 digits after a dash."""
    lot = f"{COUNTY}-{tmk_full[:9]}"
    return lot if tmk_full[9:] == "0000" else f"{lot}-{tmk_full[9:]}"


def mailing(a: Mapping[str, Any]) -> dict[str, Any] | None:
    """A RPFMAIL row's address. Foreign rows (MailCountry set) have only the street line."""
    m = _ZIP.match(str(a.get("MailZip") or ""))
    return normalized_address(_text(a.get("MailAddr")), _text(a.get("MailCity")),
                              _text(a.get("MailState")), m.group(1) if m else None)  # fmt: skip


def owner_address(name: str, mail_rows: list[Mapping[str, Any]]) -> dict[str, Any] | None:
    """The address of the mail row named for this owner, else the TMK's one agreed address."""
    addressed = [(a, addr) for a in mail_rows if (addr := mailing(a)) is not None]
    for a, addr in addressed:
        if clean(_text(a.get("MailName")) or "") == clean(name):
            return addr
    distinct = {addr["address_id"]: addr for _, addr in addressed}
    return next(iter(distinct.values())) if len(distinct) == 1 else None


class MauiOwners(Adapter):
    source_id: ClassVar[str] = "hi.maui.owners"
    adapter_version: ClassVar[str] = "1"
    access_method: ClassVar[str] = "arcgis"
    pii_fields: ClassVar[tuple[str, ...]] = ("Owner", "MailName", "MailAddr")
    page_size: ClassVar[int] = 2000

    def __init__(self, client: PoliteClient | None = None) -> None:
        self.client = client or PoliteClient(min_interval_s=1.0, timeout_s=300.0)

    def source_row(self) -> Mapping[str, Any]:
        return {
            "source_id": self.source_id,
            "kind": "assessor",
            "jurisdiction": COUNTY,
            "access_method": "arcgis",
            "base_url": BASE,
            "terms_url": "https://www.arcgis.com/home/item.html?id=15179781b53c460aba32ba92f4fd4d39",
            "terms_summary": (
                "County of Maui GIS (ArcGIS Online user MauiCountyGIS) public hosted feature "
                "service 'Maui County Certified Parcels 2026' ('Annual certified parcels for "
                "2026. Related tables are included.'; accessInformation 'Maui County Real "
                "Property Tax Division of the Department of Finance, 2026'), tables RPFOWNER "
                "(81,786 rows) and RPFMAIL (141,149 rows) on 2026-12-02; free, no login, token "
                "or fee; item modified 2026-04-10. licenseInfo (read 2026-12-02): 'Provided for "
                "general use. Data should not be used in place of a professional survey. No "
                "warrantees implied or given.' No resale, redistribution, commercial-use or "
                "mailing-list clause. services3.arcgis.com/robots.txt answers HTTP 403 (RFC "
                "9309: no rules). | values: none (owners, owner type and mailing addresses only)."
            ),
            "terms_checked_on": "2026-12-02",
            "robots_checked_on": "2026-12-02",
            "cost_model": "free",
        }

    def partitions(self) -> Iterator[dict[str, str]]:
        for i in range(10, 100):  # zone 1-9, section 0-9
            yield {"prefix": f"2{i:02d}"}

    def fetch(self, request: FetchRequest) -> Fetched:
        prefix = request.params["prefix"]
        if not _PREFIX.match(prefix):
            raise ValueError(f"bad TMK prefix {prefix!r}")
        limit = request.params.get("limit")
        where = f"TMKfull LIKE '{prefix}%'"
        size = int(limit) if limit else self.page_size
        owners, resp = fetch_all(self.client, ArcGISQuery(OWNERS, where, OWNER_FIELDS,
                                 ("OBJECTID",), size), max_pages=1 if limit else 10_000,
                                 sample=limit is not None)  # fmt: skip
        if limit:  # a fixture keeps the mailing rows of the parcels its owners hold
            ids = sorted({str(f["attributes"]["TMKfull"]) for f in owners})
            where = "TMKfull IN (" + ",".join(f"'{t}'" for t in ids if _TMKFULL.match(t)) + ")"
        mail, _ = fetch_all(self.client, ArcGISQuery(MAIL, where, MAIL_FIELDS, ("OBJECTID",),
                            self.page_size))  # fmt: skip
        body = canonical_json({"owners": [f["attributes"] for f in owners],
                               "mail": [f["attributes"] for f in mail]})  # fmt: skip
        return Fetched(self.source_id, f"{BASE}?prefix={prefix}", resp[-1].retrieved_at, 200,
                       body, "application/json")  # fmt: skip

    @classmethod
    def scrub_fixture(cls, content: bytes) -> bytes:
        """Owner and MailName share one pseudonym per name, so the fixture still pairs an
        owner with the mailing row named for them; streets become 'NNN TEST ST'."""
        from equity.adapters.record import pseudonym  # imports the registry: only when recording

        data = json.loads(content)
        for kind, field in (("owners", "Owner"), ("mail", "MailName")):
            for a in data.get(kind) or []:
                if _text(a.get(field)):
                    a[field] = pseudonym("name", clean(a[field]))
        for a in data.get("mail") or []:
            if _text(a.get("MailAddr")):
                a["MailAddr"] = pseudonym("MailAddress", a["MailAddr"])
        return canonical_json(data)

    def normalize(self, fetched: Fetched) -> Iterator[NormalizedRow]:
        data = json.loads(fetched.content)
        observed = fetched.retrieved_at.astimezone(UTC).date()
        by_tmk: dict[str, dict[str, list[Mapping[str, Any]]]] = {}
        for kind in ("owners", "mail"):
            for a in data.get(kind) or []:
                tmk = str(a.get("TMKfull") or "").strip()
                if _TMKFULL.match(tmk):
                    by_tmk.setdefault(tmk, {"owners": [], "mail": []})[kind].append(a)
        for tmk in sorted(by_tmk):
            rows = by_tmk[tmk]
            if not rows["owners"]:
                continue  # a mailing row alone names no owner
            uid = parcel_uid(tmk)
            ctx = RecordContext(fetched, COUNTY, tmk, "parcel", rows)
            yield ctx.source_record()
            yield ctx.fact("parcel", parcel_uid=uid, parid_raw=tmk, situs_address_id=None,
                           land_use_code=None, land_use_desc=None, zoning=None)  # fmt: skip
            if uid != parcel_uid(tmk[:9] + "0000"):
                yield ctx.fact("parcel_link", from_parcel_uid=uid,
                               to_parcel_uid=parcel_uid(tmk[:9] + "0000"),
                               link_type="condo_unit_of", detail=f"CPR {tmk[9:]}")  # fmt: skip
            mail = sorted(rows["mail"], key=lambda a: int(a.get("OBJECTID") or 0))
            seen: set[str] = set()
            seq = 0
            for a in sorted(rows["owners"], key=lambda a: int(a.get("OBJECTID") or 0)):
                name = _text(a.get("Owner"))
                if not name or clean(name) in seen:
                    continue
                seen.add(clean(name))
                seq += 1
                addr = owner_address(name, mail)
                if addr is not None:
                    yield NormalizedRow("address", addr)
                nc = classify(name)
                party_id = stable_id(self.source_id, tmk, "owner", str(seq), clean(name))
                yield ctx.fact("party", party_id=party_id, raw_name=name,
                               party_kind=nc.party_kind, org_form=nc.org_form,
                               org_name_norm=nc.org_name_norm,
                               address_id=addr["address_id"] if addr else None)  # fmt: skip
                yield ctx.fact("owner_snapshot", parcel_uid=uid, owner_seq=seq,
                               party_id=party_id, deed_book=None, deed_page=None,
                               owner_type=_text(a.get("OwnerType")),
                               observed_on=observed)  # fmt: skip

    def health(self) -> HealthReport:
        body = get_json(self.client, OWNERS + "/query",
                        {"where": "1=1", "returnCountOnly": "true", "f": "json"})  # fmt: skip
        n = int(body.get("count") or 0)
        return HealthReport(self.source_id, n > 70_000, datetime.now(UTC), f"{n} owner rows")
