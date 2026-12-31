"""WV statewide parcel attributes (WVGISTC `WV_Parcels` MapServer, table 11 `ParcelSummary`).

Source: WV GIS Technical Center, built annually from county assessor GIS + the State Tax
Department's IAS. Free (SB 588, 2017). Robots: no restrictions (checked 2026-11-15). One fetch
pulls a whole county, ordered by ID, so normalize() sees every row for a parcel together.

A row prints the property's address twice: as the assessor has it (Physical*, a house number on
about four rows in ten) and as the state's 911 address list has it (SAMS*). situs_row() says which
one is kept.
"""

from __future__ import annotations

import re
from collections.abc import Iterator, Mapping
from datetime import UTC, date
from typing import Any, ClassVar

from equity.adapters.arcgis_adapter import ArcGISCountyAdapter
from equity.adapters.base import Fetched, FetchRequest, NormalizedRow
from equity.adapters.rows import RecordContext
from equity.adapters.state_parcels import normalized_address
from equity.adapters.wv.parcel_ids import county_fips, normalize_parid, parcel_uid_from_clean
from equity.matching.orgs import classify, clean
from equity.schema.ids import stable_id

LAYER = (
    "https://services.wvgis.wvu.edu/arcgis/rest/services/Planning_Cadastre/WV_Parcels/MapServer/11"
)
FIELDS: tuple[str, ...] = (
    "ID", "CleanParcelID", "CountyCode", "ParcelID", "DistrictCode", "Map", "ParcelNumber",
    "Suffix", "Cards", "TaxYear", "TaxClass", "DeedBook", "DeedPage",
    "Owner1", "Owner2", "CareOf", "OwnerAddress1", "OwnerAddress2", "OwnerAddress3",
    "OwnerCity", "OwnerStateCode", "OwnerZipCode",
    "PhysicalNumber", "PhysicalDirection", "PhysicalStreet", "PhysicalSuffix", "PhysicalSuffix2",
    "PhysicalCity", "PhysicalZip", "SAMSAddress", "SAMSCity", "SAMSZip",
    "LandAppraisal", "BuildingAppraisal", "TotalAppraisal",
)  # fmt: skip
# Fields replaced with pseudonyms when recording fixtures for this public repo.
PII_FIELDS: tuple[str, ...] = (
    "Owner1", "Owner2", "CareOf", "OwnerAddress1", "OwnerAddress2", "OwnerAddress3",
    "PhysicalStreet", "SAMSAddress",
)  # fmt: skip
ASSESSOR_LINE = ("PhysicalNumber", "PhysicalDirection", "PhysicalStreet", "PhysicalSuffix",
                 "PhysicalSuffix2")  # fmt: skip
_ZIP = re.compile(r"^\s*(\d{5})")
_NUMBERED = re.compile(r"[1-9]\d*[A-Z]? (?!MILE\b)")  # '5 MILE RD' is a road, not a house
VALUE_FIELDS = ("LandAppraisal", "BuildingAppraisal", "TotalAppraisal")


def _text(value: Any) -> str | None:
    if value is None:
        return None
    s = str(value).strip()
    return s or None


def _money(value: Any) -> str | None:
    if value is None:
        return None
    return f"{float(value):.2f}"


def valid_from_for(tax_year: int, rule: str) -> date:
    if rule == "tax_year_jan1":
        return date(tax_year, 1, 1)
    if rule == "prior_july1":
        return date(tax_year - 1, 7, 1)
    raise ValueError(f"unknown assessment_valid_from rule {rule!r}")


def choose_row(rows: list[Mapping[str, Any]]) -> Mapping[str, Any]:
    """Pick one ParcelSummary row per CleanParcelID.

    Some parcels appear twice under two ParcelID spellings, one a zero-value stub with
    Cards = 0. Rule: prefer a row with Cards > 0, then the lowest ID.
    """
    return min(rows, key=lambda a: (0 if (a.get("Cards") or 0) > 0 else 1, int(a["ID"])))


def _zip5(value: Any) -> str | None:
    m = _ZIP.match(str(value or ""))
    return None if m is None or m.group(1) == "00000" else m.group(1)


def _is_city_line(line: str, city: str | None, state: str | None, zip5: str | None) -> bool:
    """Whether an owner address line only prints again the city, state and ZIP that have columns
    of their own ('MORGANTOWN WV 26505-1234')."""
    town, words = clean(city or "").split(), clean(line).split()
    if not town or words[: len(town)] != town:
        return False
    rest = words[len(town) :]
    if rest and rest[0] == clean(state or ""):
        rest = rest[1:]
    if rest and rest[0] == zip5:
        rest = rest[1:]
        if rest and re.fullmatch(r"\d{4}", rest[0]):
            rest = rest[1:]
    return not rest


def address_row(a: Mapping[str, Any]) -> dict[str, Any] | None:
    """The owner's mailing address. The last address line is the city line on most rows."""
    city, state = _text(a.get("OwnerCity")), _text(a.get("OwnerStateCode"))
    zip5 = _zip5(a.get("OwnerZipCode"))
    lines = [_text(a.get(k)) for k in ("OwnerAddress1", "OwnerAddress2", "OwnerAddress3")]
    street = " ".join(x for x in lines if x and not _is_city_line(x, city, state, zip5)) or None
    return normalized_address(street, city, state, zip5)


def situs_row(a: Mapping[str, Any]) -> dict[str, Any] | None:
    """The property's own address: the assessor's when it has a house number, else the 911
    address of the same row when that has one, else the road the assessor names. The city and ZIP
    the assessor left out come from the 911 address only when both name one house number."""
    parts = [_text(a.get(k)) for k in ASSESSOR_LINE]
    if parts[0] == "0":
        parts[0] = None
    line = clean(" ".join(p for p in parts if p))
    city, zip5 = _text(a.get("PhysicalCity")), _zip5(a.get("PhysicalZip"))
    sams = clean(_text(a.get("SAMSAddress")) or "")
    sams_city, sams_zip = _text(a.get("SAMSCity")), _zip5(a.get("SAMSZip"))
    if _NUMBERED.match(sams):
        if not _NUMBERED.match(line):
            line, city, zip5 = sams, sams_city, sams_zip
        elif line.split()[0] == sams.split()[0]:
            city, zip5 = city or sams_city, zip5 or sams_zip
    return normalized_address(line, city, "WV", zip5) if line else None


class WVStatewideParcels(ArcGISCountyAdapter):
    source_id: ClassVar[str] = "wv.statewide.parcels"
    adapter_version: ClassVar[str] = "2"  # 2: the property's own address
    layer_url: ClassVar[str] = LAYER
    fields: ClassVar[tuple[str, ...]] = FIELDS
    order_by: ClassVar[tuple[str, ...]] = ("ID",)
    pii_fields: ClassVar[tuple[str, ...]] = PII_FIELDS
    health_where: ClassVar[str] = "CountyCode=31"

    def source_row(self) -> Mapping[str, Any]:
        return {
            "source_id": self.source_id,
            "kind": "parcel_statewide",
            "jurisdiction": "54",
            "access_method": "arcgis",
            "base_url": LAYER,
            "terms_url": "https://data.wvgis.wvu.edu/",
            "terms_summary": (
                "Free download under SB 588 (2017); as-is disclaimer; no license text found; "
                "commercial reuse not yet confirmed in writing"
            ),
            "terms_checked_on": date(2026, 11, 15),
            "robots_checked_on": date(2026, 11, 15),
            "cost_model": "free",
        }

    def partitions(self) -> Iterator[dict[str, str]]:
        for n in range(1, 56):
            yield {"county_number": str(n)}

    def where(self, request: FetchRequest) -> str:
        """params: county_number (1-55)."""
        county = int(request.params["county_number"])
        county_fips(county)  # validates the range
        return f"CountyCode={county}"

    def normalize(self, fetched: Fetched) -> Iterator[NormalizedRow]:
        groups: dict[str, list[Mapping[str, Any]]] = {}
        for attrs in self.attributes(fetched):
            key = _text(attrs.get("CleanParcelID"))
            if key is not None:
                groups.setdefault(key, []).append(attrs)
        observed = fetched.retrieved_at.astimezone(UTC).date()
        rule = str(self.params["assessment_valid_from"])
        for clean_id in sorted(groups):
            a = choose_row(groups[clean_id])
            county = int(a["CountyCode"])
            ctx = RecordContext(fetched, county_fips(county), clean_id, "parcel_summary", dict(a))
            yield ctx.source_record()
            uid = parcel_uid_from_clean(clean_id)
            parid = _text(a.get("ParcelID"))
            situs = situs_row(a)
            if situs is not None:
                yield NormalizedRow("address", situs)
            yield ctx.fact(
                "parcel",
                parcel_uid=uid,
                district=None if a.get("DistrictCode") is None else f"{int(a['DistrictCode']):02d}",
                map=_text(a.get("Map")),
                parcel_no=_text(a.get("ParcelNumber")),
                subparcel=_text(a.get("Suffix")),
                parid_raw=normalize_parid(parid) if parid else clean_id[2:],
                situs_address_id=None if situs is None else situs["address_id"],
            )
            addr = address_row(a)
            if addr is not None:
                yield NormalizedRow("address", addr)
            owners = [n for n in (_text(a.get("Owner1")), _text(a.get("Owner2"))) if n]
            for seq, name in enumerate(owners, start=1):
                nc = classify(name)
                party_id = stable_id(self.source_id, clean_id, "owner", str(seq), clean(name))
                yield ctx.fact(
                    "party",
                    party_id=party_id,
                    raw_name=name,
                    party_kind=nc.party_kind,
                    org_form=nc.org_form,
                    org_name_norm=nc.org_name_norm,
                    address_id=None if addr is None else addr["address_id"],
                )
                yield ctx.fact(
                    "owner_snapshot",
                    parcel_uid=uid,
                    owner_seq=seq,
                    party_id=party_id,
                    deed_book=_text(a.get("DeedBook")),
                    deed_page=_text(a.get("DeedPage")),
                    observed_on=observed,
                )
            if a.get("TaxYear"):
                year = int(a["TaxYear"])
                money = {k: _money(a.get(k)) for k in VALUE_FIELDS}
                negative = {k: v for k, v in money.items() if v is not None and float(v) < 0}
                if negative:
                    # A negative appraisal is a source error: keep it out of the fact, on record.
                    yield ctx.fact(
                        "data_issue", issue_code="negative_amount",
                        target_table="parcel_assessment", detail=negative,
                    )  # fmt: skip
                    money = {k: (None if k in negative else v) for k, v in money.items()}
                yield ctx.fact(
                    "parcel_assessment",
                    parcel_uid=uid,
                    tax_year=year,
                    appraised_land=money["LandAppraisal"],
                    appraised_bldg=money["BuildingAppraisal"],
                    appraised_total=money["TotalAppraisal"],
                    tax_class=_text(a.get("TaxClass")),
                    valid_from=valid_from_for(year, rule),
                )
