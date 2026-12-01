"""Polk County (IA) parcels: owners, mailing address, situs and values from the Auditor.

The Auditor's public 'Polk_County_Parcels' FeatureServer keeps parcel attributes in
non-spatial tables keyed by ParcelNumber (the 12-digit GP number):
  5 Owners Mail    one row per owner (OwnerType Deed, Contract, Trustee, Life Estate) and a
                   'Mail To' row holding the tax mailing address and its addressee
  3 Situs Address  property address(es); IsPrimary marks the main one
  4 Value          one row per class / tax-district portion of the parcel
  2 Parcel         assessment Year and the last deed book/page
They are joined here, one parcel at a time; config/bulk/ia.polk.parcels.yaml carries the terms
and the field mapping that coverage and gaps read.

Owners are every non-'Mail To' name, deed holders first, then contract buyers, life tenants
and trustees, each once. An owner row has no address of its own (none on 2026-12-01), so each
owner's address is the parcel's 'Mail To' address. Deed book/page is the last deed's; a
contract buyer's is the last contract's. The 'Mail To' name (the tax-statement addressee,
which can be a lender or an agent) is not an owner and stays in the raw record only.

The county's firewall answers 403 to a User-Agent containing "bot" (so also "robots.txt"), as
for the sheriff's site on the same domain: the client sends the sheriff adapter's
"equity-records/0.1 (public records research)" and still reads robots.txt (404 here).

The build is cut by the parcel number's first four digits (township and range: Polk spans
townships 77-81, ranges 22-25), so each partition is at most about 95k owner rows.
"""

from __future__ import annotations

import json
from collections.abc import Iterator, Mapping, Sequence
from datetime import UTC
from decimal import Decimal, InvalidOperation
from typing import Any, ClassVar

from equity.adapters.arcgis import ArcGISQuery, fetch_all, get_json
from equity.adapters.base import Fetched, FetchRequest, HealthReport, NormalizedRow
from equity.adapters.http import PoliteClient
from equity.adapters.ia.polk_sheriff import USER_AGENT
from equity.adapters.rows import RecordContext, canonical_json
from equity.adapters.state_parcels import (
    _ZIP,
    _text,
    _valid_from,
    adapter_for,
    load_config,
    normalized_address,
)
from equity.config import CONFIG_DIR
from equity.matching.orgs import classify, clean
from equity.schema.ids import stable_id

CONFIG = load_config(CONFIG_DIR / "bulk" / "ia.polk.parcels.yaml")
BASE = CONFIG.terms["url"]
OWNERS, SITUS, VALUES, PARCELS = (f"{BASE}/{n}" for n in (5, 3, 4, 2))
COUNTY = "19153"
OWNER_FIELDS = ("OBJECTID", "ParcelNumber", "OwnerType", "Name", "Line1", "Line2", "City",
                "State", "Zip", "AddressType")  # fmt: skip
SITUS_FIELDS = ("OBJECTID", "ParcelNumber", "IsPrimary", "StreetNumber", "HouseFraction",
                "PreDirection", "StreetName", "StreetType", "PostDirection", "UnitType", "Unit",
                "CityName", "StateName", "PostalCode")  # fmt: skip
VALUE_FIELDS = ("OBJECTID", "ParcelNumber", "ClassCode", "ClassDescription", "TaxDistrictCode",
                "FullLandValue", "FullBuildingValue", "FullDwellingValue", "FullTotalValue",
                "AssessedTotalValue")  # fmt: skip
PARCEL_FIELDS = ("OBJECTID", "ParcelNumber", "Year", "LastDeededBook", "LastDeededPage",
                 "LastContractBook", "LastContractPage")  # fmt: skip
SITUS_PARTS = ("StreetNumber", "HouseFraction", "PreDirection", "StreetName", "StreetType",
               "PostDirection", "UnitType", "Unit")  # fmt: skip
# Owner types in the order owners are numbered; 'Mail To' is the mailing addressee.
OWNER_TYPES = ("Deed", "Contract", "Life Estate", "Trustee")
MAIL_TO = "Mail To"
TABLES = (("owners", OWNERS, OWNER_FIELDS), ("situs", SITUS, SITUS_FIELDS),
          ("values", VALUES, VALUE_FIELDS), ("parcels", PARCELS, PARCEL_FIELDS))  # fmt: skip
_Base = adapter_for(CONFIG)


def township_ranges() -> list[str]:
    """Four-digit parcel-number prefixes: townships 77-81 by ranges 21-26 (a margin of one
    range on each side of Polk's 22-25; empty prefixes cost one empty page per table)."""
    return [f"{t}{r}" for t in range(77, 82) for r in range(21, 27)]


def parcel_number(raw: Any) -> str | None:
    s = str(raw or "").strip()
    return s if len(s) == 12 and s.isascii() and s.isdigit() else None


def _amount(v: Any) -> Decimal | None:
    try:
        d = Decimal(str(v))
    except (InvalidOperation, ValueError, TypeError):
        return None
    return d if d.is_finite() and d >= 0 else None


def situs_address(rows: Sequence[Mapping[str, Any]]) -> dict[str, Any] | None:
    """The primary situs row (lowest OBJECTID among IsPrimary 1, else the lowest overall)."""
    if not rows:
        return None
    a = min(rows, key=lambda r: (r.get("IsPrimary") != 1, int(r.get("OBJECTID") or 0)))
    line = " ".join(p for p in (_text(a.get(f)) for f in SITUS_PARTS) if p) or None
    m = _ZIP.match(str(a.get("PostalCode") or ""))
    return normalized_address(line, _text(a.get("CityName")), _text(a.get("StateName")) or "IA",
                              m.group(1) if m else None)  # fmt: skip


def mailing_address(row: Mapping[str, Any]) -> dict[str, Any] | None:
    line = " ".join(x for x in (_text(row.get("Line1")), _text(row.get("Line2"))) if x) or None
    m = _ZIP.match(str(row.get("Zip") or ""))
    return normalized_address(line, _text(row.get("City")), _text(row.get("State")),
                              m.group(1) if m else None)  # fmt: skip


def assessment(rows: Sequence[Mapping[str, Any]]) -> dict[str, Decimal | None] | None:
    """Values of a parcel (see the config's value_basis). None when no row has a value."""
    if not rows:
        return None
    if len(rows) == 1:
        v = rows[0]
        bldg, dwell = _amount(v.get("FullBuildingValue")), _amount(v.get("FullDwellingValue"))
        out = {
            "appraised_land": _amount(v.get("FullLandValue")),
            "appraised_bldg": bldg + dwell if bldg is not None and dwell is not None else None,
            "appraised_total": _amount(v.get("FullTotalValue")),
            "assessed_value": _amount(v.get("AssessedTotalValue")),
        }
    else:
        parts = [_amount(v.get("AssessedTotalValue")) for v in rows]
        total = sum((p for p in parts if p is not None), Decimal(0))
        out = {"appraised_land": None, "appraised_bldg": None, "appraised_total": None,
               "assessed_value": None if all(p is None for p in parts) else total}  # fmt: skip
    return out if any(x is not None and x > 0 for x in out.values()) else None


def _assessed(v: Mapping[str, Any]) -> Decimal:
    return _amount(v.get("AssessedTotalValue")) or Decimal(0)


class PolkCountyParcels(_Base):  # type: ignore[valid-type,misc]
    pii_fields: ClassVar[tuple[str, ...]] = ("Name", "Line1", "Line2", "StreetNumber",
                                             "StreetName", "Unit")  # fmt: skip

    def __init__(self, client: PoliteClient | None = None) -> None:
        polite = PoliteClient(min_interval_s=CONFIG.min_interval_s, timeout_s=300.0,
                              user_agent=USER_AGENT)  # fmt: skip
        super().__init__(client or polite)

    def source_row(self) -> Mapping[str, Any]:
        return {**super().source_row(), "kind": "assessor", "jurisdiction": COUNTY}

    def partitions(self, window: int = 0) -> Iterator[dict[str, str]]:
        for prefix in township_ranges():
            yield {"prefix": prefix}

    def fetch(self, request: FetchRequest) -> Fetched:
        """params: prefix (four digits); optional limit = one page of owner rows, with the
        other tables' rows for those parcels only (fixtures)."""
        prefix = request.params["prefix"]
        if not (len(prefix) == 4 and prefix.isascii() and prefix.isdigit()):
            raise ValueError(f"bad parcel-number prefix {prefix!r}")
        limit = request.params.get("limit")
        where = f"ParcelNumber LIKE '{prefix}%'"
        body: dict[str, Any] = {"prefix": prefix, "where": where}
        last = None
        for key, url, fields in TABLES:
            sample = key == "owners" and limit is not None
            size = int(limit) if sample and limit else CONFIG.page_size
            feats, resps = fetch_all(self.client, ArcGISQuery(url, where, fields, ("OBJECTID",),
                                     size), max_pages=1 if sample else 10_000,
                                     sample=sample)  # fmt: skip
            body[key] = [f["attributes"] for f in feats]
            last = last or resps[-1]
            if sample:
                got = (parcel_number(f.get("ParcelNumber")) for f in body["owners"])
                ids = sorted({p for p in got if p})
                where = "ParcelNumber IN (" + ",".join(f"'{p}'" for p in ids or ["0"]) + ")"
        assert last is not None
        return Fetched(self.source_id, f"{BASE}?prefix={prefix}", last.retrieved_at, 200,
                       canonical_json(body), "application/json")  # fmt: skip

    def health(self) -> HealthReport:
        counts = {}
        for key, url, _ in TABLES:
            body = get_json(self.client, url + "/query",
                            {"where": "1=1", "returnCountOnly": "true", "f": "json"})  # fmt: skip
            counts[key] = int(body.get("count") or 0)
        ok = counts["owners"] > 400_000 and counts["parcels"] > 200_000
        return HealthReport(self.source_id, ok, self.client.now(),
                            " ".join(f"{k}={v}" for k, v in counts.items()))  # fmt: skip

    def normalize(self, fetched: Fetched) -> Iterator[NormalizedRow]:
        data = json.loads(fetched.content)
        observed = fetched.retrieved_at.astimezone(UTC).date()
        by_parcel: dict[str, dict[str, list[Mapping[str, Any]]]] = {}
        for key, _, _ in TABLES:
            for a in data.get(key) or []:
                pid = parcel_number(a.get("ParcelNumber"))
                if pid is not None:
                    group = by_parcel.setdefault(pid, {k: [] for k, _, _ in TABLES})
                    group[key].append(a)
        for pid in sorted(by_parcel):
            rows = {k: sorted(v, key=lambda a: int(a.get("OBJECTID") or 0))
                    for k, v in by_parcel[pid].items()}  # fmt: skip
            uid = f"{COUNTY}-{pid}"
            ctx = RecordContext(fetched, COUNTY, pid, "parcel", rows)
            yield ctx.source_record()
            situs = situs_address(rows["situs"])
            if situs is not None:
                yield NormalizedRow("address", situs)
            main_value = max(rows["values"], default=None, key=_assessed)
            yield ctx.fact("parcel", parcel_uid=uid, parid_raw=pid,
                           situs_address_id=None if situs is None else situs["address_id"],
                           land_use_code=_text((main_value or {}).get("ClassCode")),
                           land_use_desc=_text((main_value or {}).get("ClassDescription")),
                           zoning=None)  # fmt: skip
            parcel = rows["parcels"][0] if rows["parcels"] else {}
            yield from self._owners(ctx, pid, rows["owners"], parcel, observed)
            values = assessment(rows["values"])
            year = parcel.get("Year")
            if values is not None and isinstance(year, int) and 1800 <= year <= 2200:
                yield ctx.fact("parcel_assessment", parcel_uid=uid, tax_year=year,
                               valid_from=_valid_from(year, CONFIG.assessment_valid_from),
                               homestead=None, **values)  # fmt: skip

    def _owners(self, ctx: RecordContext, pid: str, owners: Sequence[Mapping[str, Any]],
                parcel: Mapping[str, Any], observed: Any) -> Iterator[NormalizedRow]:  # fmt: skip
        # Owners arrive in OBJECTID order; the sort by type below is stable.
        mail_rows = [a for a in owners if a.get("OwnerType") == MAIL_TO]
        mail = mailing_address(mail_rows[0]) if mail_rows else None
        if mail is not None:
            yield NormalizedRow("address", mail)
        named = sorted((a for a in owners if a.get("OwnerType") in OWNER_TYPES),
                       key=lambda a: OWNER_TYPES.index(str(a["OwnerType"])))  # fmt: skip
        deed = _text(parcel.get("LastDeededBook")), _text(parcel.get("LastDeededPage"))
        contract = _text(parcel.get("LastContractBook")), _text(parcel.get("LastContractPage"))
        seen: set[str] = set()
        seq = 0
        for a in named:
            name = _text(a.get("Name"))
            if not name or not clean(name) or clean(name) in seen:
                continue
            seen.add(clean(name))
            seq += 1
            own = mailing_address(a) if _text(a.get("Line1")) else None
            if own is not None:
                yield NormalizedRow("address", own)
            addr = own or mail
            book, page = contract if a["OwnerType"] == "Contract" else deed
            nc = classify(name)
            party_id = stable_id(self.source_id, pid, "owner", str(seq), clean(name))
            yield ctx.fact("party", party_id=party_id, raw_name=name, party_kind=nc.party_kind,
                           org_form=nc.org_form, org_name_norm=nc.org_name_norm,
                           address_id=None if addr is None else addr["address_id"])  # fmt: skip
            yield ctx.fact("owner_snapshot", parcel_uid=f"{COUNTY}-{pid}", owner_seq=seq,
                           party_id=party_id, deed_book=book, deed_page=page,
                           owner_type=str(a["OwnerType"]), observed_on=observed)  # fmt: skip
