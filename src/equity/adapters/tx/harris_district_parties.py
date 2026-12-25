"""Harris County (TX) District Clerk: every party of civil debt cases, from Civil_Historical.

The Public Datasets page (config/courts_state/tx.harris.district.civil_case_parties.yaml) offers
one "<date> Civil_Historical.zip": a fixed-width text file with one row per party of every civil
case (case number, filing date, court, case type words, status, party role and name, attorney,
and the case's disposition text and date). Column positions come from the file's own dash line
under the header, so a widened column still reads.

Kept at fetch time: rows of the configured debt case types filed on or after first_day whose
role is a party to the claim; only case, filing, court, type, status, role, name and
disposition columns are stored (no attorney columns).

Rows per case: court_case (case_uid 'tx.harris.district:<number>', the one
tx.harris.district.civil_judgments uses, so the two sources meet on the case), party and
case_party for each party (role from the config), and the disposition as one docket_entry when
its date reads. No judgment rows: the disposition is the case's, not a party's, and the case's
judgment is a judgment row of tx.harris.district.civil_judgments.
"""

from __future__ import annotations

import io
import json
import re
import zipfile
from collections import defaultdict
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from datetime import UTC, date
from functools import cache
from typing import Any, ClassVar

import yaml

from equity.adapters.base import Adapter, Fetched, FetchRequest, HealthReport, NormalizedRow
from equity.adapters.http import PoliteClient
from equity.adapters.rows import RecordContext, canonical_json
from equity.adapters.tx.harris_district import (
    case_uid,
    court_id,
    hidden_fields,
    iso_date,
    listed_files,
)
from equity.config import CONFIG_DIR
from equity.matching.orgs import classify, clean
from equity.schema.ids import stable_id

CONFIG = "courts_state/tx.harris.district.civil_case_parties.yaml"
COUNTY = "48201"
ZIP_NAME = re.compile(r"(\d{4}-\d{2}-\d{2}) Civil_Historical\.zip")
# Stored key -> the file's column name.
COLUMNS = {"case": "CaseNbr", "filed": "FileDt", "court": "CurrentCourt", "type": "CaseType",
           "status": "CaseStatus", "role": "PartyRole", "name": "PartyName",
           "disposition": "Disposition", "disposed": "DispositionDt"}  # fmt: skip
_YMD = re.compile(r"(\d{4})(\d{2})(\d{2})")


@dataclass(frozen=True)
class PartiesConfig:
    source_id: str
    page_url: str
    download_field: str
    download_button: str
    folder: str
    first_day: date
    case_types: frozenset[str]
    party_roles: Mapping[str, str]
    terms: Mapping[str, Any]


def _key(value: str) -> str:
    return " ".join(value.split()).upper()


@cache
def load_config() -> PartiesConfig:
    raw = yaml.safe_load((CONFIG_DIR / CONFIG).read_text())
    return PartiesConfig(
        source_id=raw["source_id"], page_url=raw["page_url"],
        download_field=raw["download_field"], download_button=raw["download_button"],
        folder=raw["folder"], first_day=date.fromisoformat(str(raw["first_day"])),
        case_types=frozenset(_key(t) for t in raw["case_types"]),
        party_roles={_key(k): v for k, v in raw["party_roles"].items()}, terms=raw["terms"],
    )  # fmt: skip


def column_spans(header: str, dashes: str) -> dict[str, tuple[int, int]]:
    """Column name -> (start, end) from the header line and the dash line under it."""
    spans = {}
    header = header.lstrip("\ufeff").removeprefix("ï»¿")  # a UTF-8 BOM read as Latin-1
    for m in re.finditer(r"-+", dashes.rstrip("\r\n")):
        name = header[m.start() : m.end()].strip()
        if name:
            spans[name] = (m.start(), m.end())
    missing = set(COLUMNS.values()) - set(spans)
    if missing:
        raise ValueError(f"not a Civil_Historical file (missing {sorted(missing)})")
    return spans


def read_rows(lines: Iterator[str], cfg: PartiesConfig) -> Iterator[dict[str, str]]:
    """Kept rows (debt case types, filed on or after first_day, a party role), stored keys."""
    header, dashes = next(lines, ""), next(lines, "")
    spans = column_spans(header, dashes)
    for line in lines:
        row = {k: line[spans[c][0] : spans[c][1]].strip() for k, c in COLUMNS.items()}
        row = {k: ("" if v == "NULL" else v) for k, v in row.items()}
        filed = iso_date(row["filed"])
        if (row["case"] and _key(row["type"]) in cfg.case_types and filed is not None
                and filed >= cfg.first_day and _key(row["role"]) in cfg.party_roles):  # fmt: skip
            yield {k: v for k, v in row.items() if v}


def disposed_on(value: str | None) -> date | None:
    m = _YMD.fullmatch((value or "").strip())
    if not m:
        return None
    try:
        return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    except ValueError:
        return None


class HarrisDistrictCivilCaseParties(Adapter):
    source_id: ClassVar[str] = "tx.harris.district.civil_case_parties"
    adapter_version: ClassVar[str] = "1"
    access_method: ClassVar[str] = "bulk"
    pii_fields: ClassVar[tuple[str, ...]] = ("name",)

    def __init__(self, client: PoliteClient | None = None) -> None:
        self.config = load_config()
        self.client = client or PoliteClient(min_interval_s=5.0, timeout_s=1800.0)

    def source_row(self) -> Mapping[str, Any]:
        t = self.config.terms
        return {
            "source_id": self.source_id, "kind": "court", "jurisdiction": COUNTY,
            "access_method": "bulk", "base_url": self.config.page_url,
            "terms_url": t["url"], "terms_summary": t["summary"],
            "terms_checked_on": t["checked_on"], "robots_checked_on": t["robots_checked_on"],
            "cost_model": t["cost_model"],
        }  # fmt: skip

    def _page(self) -> str:
        resp = self.client.get(self.config.page_url)
        if resp.status != 200:
            raise RuntimeError(f"HTTP {resp.status} from {self.config.page_url}")
        return resp.content.decode("utf-8", errors="replace")

    def latest(self, page: str) -> str | None:
        """The newest Civil_Historical zip the page offers."""
        names = [n for n in listed_files(page, self.config.folder) if ZIP_NAME.fullmatch(n)]
        return max(names) if names else None

    def partitions(self) -> Iterator[dict[str, str]]:
        name = self.latest(self._page())
        if name is not None:
            yield {"file": name}

    def fetch(self, request: FetchRequest) -> Fetched:
        """params: file (a Civil_Historical zip on the page); limit (fixtures): first N cases."""
        name, cfg = request.params["file"], self.config
        if not ZIP_NAME.fullmatch(name):
            raise ValueError(f"not a Civil_Historical file name: {name!r}")
        page = self._page()
        if name not in listed_files(page, cfg.folder):
            raise ValueError(f"{name} is not offered on the datasets page")
        form = {**hidden_fields(page), cfg.download_field: f"{cfg.folder}\\{name}",
                cfg.download_button: ""}  # fmt: skip
        resp = self.client.post_form(cfg.page_url, form)
        if resp.status != 200:
            raise RuntimeError(f"HTTP {resp.status} posting for {name}")
        limit = int(request.params["limit"]) if request.params.get("limit") else None
        rows: list[dict[str, str]] = []
        cases: set[str] = set()
        with zipfile.ZipFile(io.BytesIO(resp.content)) as zf:
            member = max(zf.infolist(), key=lambda i: i.file_size)
            with zf.open(member) as fh:
                for row in read_rows(io.TextIOWrapper(fh, encoding="latin-1"), cfg):
                    if limit is not None and row["case"] not in cases and len(cases) >= limit:
                        break
                    cases.add(row["case"])
                    rows.append(row)
        body = canonical_json({"file": name, "rows": rows})
        url = f"{cfg.page_url}#{cfg.folder}/{name}"
        return Fetched(self.source_id, url, resp.retrieved_at, 200, body, "application/json")

    def health(self) -> HealthReport:
        """Live: the page still offers a Civil_Historical zip."""
        try:
            name = self.latest(self._page())
        except (RuntimeError, OSError) as exc:
            return HealthReport(self.source_id, False, self.client.now(), repr(exc))
        detail = name or "no Civil_Historical file"
        return HealthReport(self.source_id, name is not None, self.client.now(), detail,
                            (name,) if name else ())  # fmt: skip

    def normalize(self, fetched: Fetched) -> Iterator[NormalizedRow]:
        cfg = self.config
        today = fetched.retrieved_at.astimezone(UTC).date()
        by_case: dict[str, list[dict[str, str]]] = defaultdict(list)
        for r in json.loads(fetched.content)["rows"]:
            if r.get("case") and _key(r.get("role", "")) in cfg.party_roles:
                by_case[r["case"].strip().upper()].append(r)
        for norm in sorted(by_case):
            group = sorted(by_case[norm], key=canonical_json)
            first, uid = group[0], case_uid(norm)
            ctx = RecordContext(fetched, COUNTY, norm, "district_civil_case_parties", group)
            yield ctx.source_record()
            filed = iso_date(first.get("filed"))
            yield ctx.fact(
                "court_case", case_uid=uid, court_id=court_id(first.get("court", "")),
                case_number_raw=first["case"], case_number_norm=norm,
                case_type=first.get("type") or None, nature_of_suit=None,
                filed_on=filed if filed is not None and filed <= today else None,
                closed_on=None, status=first.get("status") or None,
            )  # fmt: skip
            done = disposed_on(first.get("disposition") and first.get("disposed"))
            if done is not None and done <= today:
                yield ctx.fact("docket_entry", case_uid=uid, entry_no=None, entry_date=done,
                               text=" ".join(first["disposition"].split()))  # fmt: skip
            seen: set[tuple[str, str]] = set()
            for r in group:
                name = " ".join(r.get("name", "").split())
                role = cfg.party_roles[_key(r["role"])]
                if not name or (role, clean(name)) in seen:
                    continue
                seen.add((role, clean(name)))
                nc = classify(name)
                party_id = stable_id(self.source_id, uid, role, clean(name))
                yield ctx.fact(
                    "party", party_id=party_id, raw_name=name, party_kind=nc.party_kind,
                    org_form=nc.org_form, org_name_norm=nc.org_name_norm, address_id=None,
                )  # fmt: skip
                yield ctx.fact("case_party", case_uid=uid, party_id=party_id, role=role)
