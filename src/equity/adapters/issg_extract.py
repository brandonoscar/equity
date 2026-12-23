"""Ohio county auditors' full CAMA and tax extracts on the ISSG auditor platform: one free zip
per county (/api/Document/...zip, rebuilt nightly) of tables, XML files whose records are the
attributes of each element or (Ottawa) workbooks with the same tables and columns. One
config per county, config/issg/oh.<county>.yaml:

  county, county_fips, url     the county name, its 5-digit code and the zip's address
  parcel_id                    Parcel_Number_U (unpunctuated) or Parcel_Number (as printed):
                               the form the county's parcel source is keyed on
  tables                       which sources to build, each oh.<county>.<table>:
      manufactured_home_delinquent   the ManufacturedHome Delinquent List, one row per home
      special_assessments            the year's charge per parcel and assessment project, with
                                     the parcel's owner
  enabled                      false: held out for the owner, no source is built
  terms                        as in config/liens

Parcels, delinquent real property taxes and transfers from the same extracts are other sources.
The parcel table flags bankruptcies; those are not read. The zip is kept under data/work/issg
for CACHE_HOURS so the county's sources share one download.
"""

from __future__ import annotations

import re
import tempfile
import zipfile
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, ClassVar
from xml.etree import ElementTree

import yaml

from equity.adapters.base import Fetched, FetchRequest, HealthReport
from equity.adapters.federal.bulk_files import BulkClient
from equity.adapters.liens import LienAdapter, LienConfig
from equity.adapters.rows import canonical_json
from equity.config import CONFIG_DIR

ISSG_DIR = CONFIG_DIR / "issg"
CACHE_HOURS = 20
CACHE_DIR = Path("data") / "work" / "issg"
MIN_INTERVAL_S = 2.0
XLSX = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
TABLES = ("manufactured_home_delinquent", "special_assessments")
OWNER_ADDRESS = {"line1": "mail_line1", "city": "mail_city", "state": "mail_state",
                 "zip": "mail_zip"}  # fmt: skip
PII = ("owner_name", "mail_line1")


class IssgError(RuntimeError):
    pass


@dataclass(frozen=True)
class IssgConfig:
    county: str
    county_fips: str
    url: str
    parcel_id: str
    tables: tuple[str, ...]
    terms: Mapping[str, Any]
    enabled: bool = True

    @property
    def slug(self) -> str:
        return self.county.lower().replace(" ", "_")

    def source_id(self, table: str) -> str:
        return f"oh.{self.slug}.{table}"


def load_issg_config(path: Path) -> IssgConfig:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    cfg = IssgConfig(
        county=str(data["county"]),
        county_fips=str(data["county_fips"]),
        url=str(data["url"]),
        parcel_id=str(data["parcel_id"]),
        tables=tuple(data["tables"]),
        terms=data["terms"],
        enabled=data.get("enabled", True) is not False,
    )
    if cfg.parcel_id not in ("Parcel_Number", "Parcel_Number_U"):
        raise IssgError(f"{path.name}: parcel_id must be Parcel_Number or Parcel_Number_U")
    if set(cfg.tables) - set(TABLES) or not cfg.url.startswith("https://"):
        raise IssgError(f"{path.name}: unknown table, or url is not https")
    return cfg


def money(value: str | None) -> Decimal:
    try:
        return Decimal((value or "0").replace(",", "") or "0")
    except InvalidOperation:
        return Decimal(0)


def us_day(value: str | None) -> date | None:
    """'12/10/2026 12:00:00 AM' as a date; the 1/1/0001 placeholder and bad text as None."""
    m = re.match(r"\s*(\d{1,2})/(\d{1,2})/(\d{4})", value or "")
    if not m or int(m.group(3)) < 1800:
        return None
    try:
        return date(int(m.group(3)), int(m.group(1)), int(m.group(2)))
    except ValueError:
        return None


def _elements(zf: zipfile.ZipFile, name: str, tag: str | None) -> Iterator[ElementTree.Element]:
    """The root's children (or every element named tag) of an XML member, one at a time."""
    with zf.open(name) as f:
        if b"<!DOCTYPE" in f.read(2048):
            raise IssgError(f"{name}: the file declares a DTD; refused")
    with zf.open(name) as f:
        stack: list[ElementTree.Element] = []
        for event, el in ElementTree.iterparse(f, ("start", "end")):  # noqa: S314 - no DTD
            if event == "start":
                stack.append(el)
                continue
            stack.pop()
            if stack and (len(stack) == 1 if tag is None else el.tag == tag):
                yield el
                stack[-1].clear()


def _sheet_rows(book: zipfile.ZipFile) -> Iterator[dict[str, str]]:
    """The rows of every sheet of a workbook (Ottawa's extract is .xlsx; a table over the
    row limit goes on in the next sheet), each sheet's first row holding the column names."""
    shared = ["".join(t.text or "" for t in si.iter(f"{XLSX}t")).strip()
              for si in _elements(book, "xl/sharedStrings.xml", f"{XLSX}si")]  # fmt: skip
    sheets = [n for n in book.namelist() if re.fullmatch(r"xl/worksheets/sheet\d+\.xml", n)]
    for sheet in sorted(sheets, key=lambda n: int(re.sub(r"\D", "", n))):
        names: dict[str, str] = {}
        for row in _elements(book, sheet, f"{XLSX}row"):
            cells = {}
            for c in row:
                value = c.findtext(f"{XLSX}v") or ""
                column = re.sub(r"\d", "", c.get("r", ""))
                cells[column] = shared[int(value)] if c.get("t") == "s" else value
            if not names:
                names = {k: v.replace(" ", "_") for k, v in cells.items()}
            else:
                yield {name: cells.get(k, "") for k, name in names.items()}


class Extract:
    """The tables of one downloaded zip, read as a stream."""

    def __init__(self, path: Path, cfg: IssgConfig) -> None:
        self.path, self.cfg = path, cfg

    def rows(self, member: str) -> Iterator[Mapping[str, str]]:
        with zipfile.ZipFile(self.path) as zf:
            wanted = (f"{member}.xml", f"{member}.xlsx")
            names = [n for n in zf.namelist() if n.rsplit("/", 1)[-1] in wanted]
            if len(names) != 1:
                raise IssgError(f"{self.path.name}: {len(names)} members named {member}")
            if names[0].endswith(".xml"):
                for el in _elements(zf, names[0], None):
                    yield {k: v.strip() for k, v in el.attrib.items()}
                return
            with (
                tempfile.TemporaryDirectory(dir=self.path.parent) as tmp,
                zipfile.ZipFile(zf.extract(names[0], tmp)) as book,
            ):
                yield from _sheet_rows(book)

    def made_on(self) -> date:
        row = next(self.rows("County"))
        made = us_day(row.get("Date"))
        if made is None:
            raise IssgError(f"{self.path.name}: County.xml has no date")
        return made

    def owners(self) -> dict[str, dict[str, str]]:
        """Property_ID -> parcel number, owner and mailing address of each current parcel."""
        return {
            r["Property_ID"]: {
                "parcel": r[self.cfg.parcel_id],
                "owner_name": r.get("Deeded_Name") or r.get("Listed_Name") or "",
                "mail_line1": r.get("Owner_Contact_Address", ""),
                "mail_city": r.get("Owner_Contact_City", ""),
                "mail_state": r.get("Owner_Contact_State", ""),
                "mail_zip": r.get("Owner_Contact_ZipCode", ""),
            }
            for r in self.rows("Parcel")
            if r.get("Retired") != "YES"
        }

    # -- the tables ---------------------------------------------------------------------
    def manufactured_home_delinquent(self) -> Iterator[dict[str, str]]:
        """The list repeats a home once per taxing subdivision, with the same amount."""
        made = self.made_on()
        seen: dict[str, dict[str, str]] = {}
        for r in self.rows("ManufacturedHome Delinquent List"):
            if money(r.get("Amount")) > 0:
                seen[r["Property_ID"]] = {
                    "registration": r["Registration_Number"], "tax_year": r["Tax_Year"],
                    "owner_name": r["Owner_Name"], "amount": r["Amount"],
                    "listed_on": made.isoformat(),
                }  # fmt: skip
        yield from (seen[k] for k in sorted(seen))

    def special_assessments(self) -> Iterator[dict[str, str]]:
        charged: dict[tuple[str, str, str, str], Decimal] = {}
        for r in self.rows("Parcel Tax"):
            if r.get("Type") != "Special Assessments":
                continue
            key = (r["Property_ID"], r["Tax_Year"], r["Project_Number"], r["Project_Name"])
            gross = money(r.get("Gross1st")) + money(r.get("Gross2nd"))
            charged[key] = charged.get(key, Decimal(0)) + gross
        owners = self.owners()
        for (pid, year, number, name), amount in sorted(charged.items()):
            if amount > 0 and pid in owners:
                yield {**owners[pid], "tax_year": year, "levied_on": f"{year}-01-01",
                       "project_number": number, "project_name": name or number,
                       "amount": str(amount)}  # fmt: skip


def download(cfg: IssgConfig, client: BulkClient) -> tuple[Extract, datetime]:
    """The county's zip (the kept copy while it is fresh) and when it was retrieved."""
    path = CACHE_DIR / f"{cfg.slug}.zip"
    if path.exists():
        at = datetime.fromtimestamp(path.stat().st_mtime, tz=UTC)
        if datetime.now(UTC) - at < timedelta(hours=CACHE_HOURS):
            return Extract(path, cfg), at
    resp = client.download(cfg.url, path)
    if resp.status != 200:
        raise IssgError(f"HTTP {resp.status} from {cfg.url}")
    return Extract(path, cfg), resp.retrieved_at


class IssgTableAdapter(LienAdapter):
    """One table of a county's extract, as config/liens rows."""

    issg: ClassVar[IssgConfig]
    table: ClassVar[str]

    def __init__(self, client: BulkClient | None = None) -> None:
        self.bulk = client or BulkClient(min_interval_s=MIN_INTERVAL_S, timeout_s=1800.0)
        self.client = self.bulk

    def fetch(self, request: FetchRequest) -> Fetched:
        extract, at = download(self.issg, self.bulk)
        rows = list(getattr(extract, self.table)())
        if "limit" in request.params:
            rows = rows[-int(request.params["limit"]) :]
        body = canonical_json({"url": self.issg.url, "table": self.table, "rows": rows})
        return Fetched(self.source_id, f"{self.issg.url}#{self.table}", at, 200, body,
                       "application/json")  # fmt: skip

    def health(self) -> HealthReport:
        now = datetime.now(UTC)
        try:
            extract, _ = download(self.issg, self.bulk)
            row = next(iter(getattr(extract, self.table)()), None)
        except (IssgError, OSError, RuntimeError, KeyError, zipfile.BadZipFile) as exc:
            return HealthReport(self.source_id, False, now, repr(exc))
        return HealthReport(self.source_id, row is not None, now, "ok" if row else "no rows",
                            tuple(sorted(row)) if row else ())  # fmt: skip


def _lien_config(cfg: IssgConfig, table: str) -> LienConfig:
    owner = {"name": "owner_name", "address": OWNER_ADDRESS}
    treasurer = {"role": "creditor", "const": f"{cfg.county} County Treasurer",
                 "person_names": False}  # fmt: skip
    pin = {"kind": "pin", "field": "parcel", "county_fips": cfg.county_fips}
    data: dict[str, Any] = {
        "source_id": cfg.source_id(table), "state": "OH", "county_fips": cfg.county_fips,
        "api": "csv", "url": cfg.url, "terms": cfg.terms, "single_partition": True,
        "extra_pii": list(PII),
    }  # fmt: skip
    if table == "special_assessments":
        data |= {
            "date_field": "levied_on", "uid": ["parcel", "tax_year", "project_number"],
            "doc_type": "STATUTORY_LIEN", "doc_type_raw": {"field": "project_name"},
            "amount": "amount", "parcel": pin,
            "parties": [{"role": "debtor", **owner}, treasurer],
        }  # fmt: skip
    else:
        data |= {
            "date_field": "listed_on", "uid": ["registration", "tax_year"],
            "doc_type": "TAX_LIEN_STATE", "amount": "amount",
            "doc_type_raw": f"{cfg.county} County delinquent manufactured home tax",
            "parties": [{"role": "debtor", "name": "owner_name"}, treasurer],
        }  # fmt: skip
    return LienConfig(data)


def _table_adapter(cfg: IssgConfig, table: str) -> type[IssgTableAdapter]:
    lien = _lien_config(cfg, table)
    source_id = cfg.source_id(table)
    return type(
        "Issg_" + source_id.replace(".", "_"),
        (IssgTableAdapter,),
        {
            "issg": cfg,
            "table": table,
            "config": lien,
            "source_id": source_id,
            "access_method": "bulk",
            "pii_fields": PII,
            "__module__": __name__,
        },
    )


def all_issg_adapters(directory: Path = ISSG_DIR) -> list[type[IssgTableAdapter]]:
    configs = [load_issg_config(p) for p in sorted(directory.glob("*.yaml"))]
    return [_table_adapter(cfg, table) for cfg in configs if cfg.enabled for table in cfg.tables]
