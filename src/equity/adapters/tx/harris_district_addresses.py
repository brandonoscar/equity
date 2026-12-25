"""Harris County (TX) District Clerk: party addresses of civil debt cases, from Parties JWEB.

The Public Datasets page offers "Civil Parties_<daily|weekly|monthly> JWEB <yyyymmdd>.txt":
fixed-width snapshots of the parties of about 30,000 civil cases, one row per party with the
address the clerk holds for it. No layout is published; LAYOUT was read from the files (the
evidence is in config/courts_state/tx.harris.district.civil_party_addresses.yaml).

Kept at fetch time: base-case rows of the debt case type codes of
tx.harris.district.civil_judgments, cases filed on or after the first_day of
tx.harris.district.civil_case_parties, party roles only. Rows per case: court_case (the
case_uid both sources use), and per party an address (when one is printed), party and
case_party. The files roll off the page (12 daily, 4 weekly), so the source is polled daily
in append mode: each poll reads the newest file and rows already stored are dropped.
"""

from __future__ import annotations

import io
import json
import re
from collections import defaultdict
from collections.abc import Iterable, Iterator, Mapping
from datetime import UTC, date, datetime
from functools import cache
from typing import Any, ClassVar

import yaml

from equity.adapters.base import Adapter, Fetched, FetchRequest, HealthReport, NormalizedRow
from equity.adapters.http import PoliteClient
from equity.adapters.rows import RecordContext, canonical_json
from equity.adapters.state_parcels import normalized_address
from equity.adapters.tx import harris_district, harris_district_parties
from equity.config import CONFIG_DIR
from equity.matching.orgs import classify, clean
from equity.schema.ids import stable_id

CONFIG = "courts_state/tx.harris.district.civil_party_addresses.yaml"
COUNTY = "48201"
FILE = re.compile(r"Civil Parties_(daily|weekly|monthly) JWEB (\d{8})\.txt")
WIDTH = 255
# Stored key -> (start, end) in a row, 0-based.
LAYOUT = {"case": (3, 12), "suffix": (12, 14), "name": (19, 69), "role": (124, 127),
          "added": (127, 133), "court": (133, 136), "type": (136, 144),
          "street_address": (158, 203), "city": (203, 238), "state": (238, 240),
          "zip": (240, 245)}  # fmt: skip


@cache
def party_roles() -> dict[str, str]:
    raw = yaml.safe_load((CONFIG_DIR / CONFIG).read_text(encoding="utf-8"))
    return {str(k): str(v) for k, v in raw["party_roles"].items()}


def mmddyy(value: str) -> date | None:
    try:
        return datetime.strptime(value, "%m%d%y").replace(tzinfo=UTC).date()
    except ValueError:
        return None


def read_rows(lines: Iterable[str], first_day: date) -> list[dict[str, str]]:
    """Kept rows, stored keys; 'filed' is the case's earliest party date."""
    types, roles = harris_district.load_config().case_types, party_roles()
    by_case: dict[str, list[dict[str, str]]] = defaultdict(list)
    for line in lines:
        line = line.rstrip("\r\n")
        if not line.strip() or line.startswith("*"):
            continue
        if len(line) != WIDTH:
            raise ValueError(f"not a Parties JWEB row ({len(line)} characters, not {WIDTH})")
        row = {k: " ".join(line[a:b].split()) for k, (a, b) in LAYOUT.items()}
        if not row.pop("suffix") and row["type"] in types and row["case"].isdigit():
            by_case[row["case"]].append(row)
    out = []
    for case, rows in by_case.items():
        days = [d for d in (mmddyy(r["added"]) for r in rows) if d is not None]
        if not days or min(days) < first_day or int(case[:4]) < first_day.year:
            continue
        for r in rows:
            if r["role"] in roles and r["name"]:
                del r["added"]
                out.append({**{k: v for k, v in r.items() if v}, "filed": min(days).isoformat()})
    return out


class HarrisDistrictCivilPartyAddresses(Adapter):
    source_id: ClassVar[str] = "tx.harris.district.civil_party_addresses"
    adapter_version: ClassVar[str] = "1"
    access_method: ClassVar[str] = "bulk"
    pii_fields: ClassVar[tuple[str, ...]] = ("name", "street_address", "city", "zip")
    append_polls: ClassVar[bool] = True  # each daily poll a new part; known rows dropped

    def __init__(self, client: PoliteClient | None = None) -> None:
        self.config = harris_district_parties.load_config()  # page, form, first_day
        self.client = client or PoliteClient(min_interval_s=5.0, timeout_s=600.0)

    def source_row(self) -> Mapping[str, Any]:
        t = yaml.safe_load((CONFIG_DIR / CONFIG).read_text(encoding="utf-8"))["terms"]
        return {
            "source_id": self.source_id, "kind": "court", "jurisdiction": COUNTY,
            "access_method": "bulk", "base_url": self.config.page_url, "terms_url": t["url"],
            "terms_summary": t["summary"], "terms_checked_on": t["checked_on"],
            "robots_checked_on": t["robots_checked_on"], "cost_model": t["cost_model"],
        }  # fmt: skip

    def _page(self) -> str:
        resp = self.client.get(self.config.page_url)
        if resp.status != 200:
            raise RuntimeError(f"HTTP {resp.status} from {self.config.page_url}")
        return resp.content.decode("utf-8", errors="replace")

    def files(self, page: str) -> list[str]:
        """Parties JWEB files on the page, oldest snapshot first."""
        names = [n for n in harris_district.listed_files(page, self.config.folder)
                 if FILE.fullmatch(n)]  # fmt: skip
        return sorted(names, key=lambda n: (n[-12:-4], n))  # the yyyymmdd before '.txt'

    def partitions(self) -> Iterator[dict[str, str]]:
        for name in self.files(self._page()):
            yield {"file": name}

    def fetch(self, request: FetchRequest) -> Fetched:
        """params: file (a Parties JWEB file on the page) or poll (equity.refresh: the newest
        file); limit (fixtures): first N kept cases."""
        cfg, page = self.config, self._page()
        listed = self.files(page)
        name = request.params.get("file") or (listed[-1] if listed else "")
        if name not in listed:
            raise ValueError(f"{name!r} is not a Parties JWEB file offered on the page")
        form = {**harris_district.hidden_fields(page), cfg.download_field: f"{cfg.folder}\\{name}",
                cfg.download_button: ""}  # fmt: skip
        resp = self.client.post_form(cfg.page_url, form)
        if resp.status != 200:
            raise RuntimeError(f"HTTP {resp.status} posting for {name}")
        text = io.StringIO(resp.content.decode("utf-8", errors="replace"), newline="")
        rows = read_rows(text, cfg.first_day)
        if request.params.get("limit"):
            keep = sorted({r["case"] for r in rows})[: int(request.params["limit"])]
            rows = [r for r in rows if r["case"] in set(keep)]
        body = canonical_json({"file": name, "rows": rows})
        url = f"{cfg.page_url}#{cfg.folder}/{name}"
        return Fetched(self.source_id, url, resp.retrieved_at, 200, body, "application/json")

    def health(self) -> HealthReport:
        """Live: the page still offers a Parties JWEB file."""
        try:
            names = self.files(self._page())
        except (RuntimeError, OSError) as exc:
            return HealthReport(self.source_id, False, self.client.now(), repr(exc))
        detail = names[-1] if names else "no Parties JWEB file"
        return HealthReport(self.source_id, bool(names), self.client.now(), detail,
                            tuple(names[-1:]))  # fmt: skip

    def normalize(self, fetched: Fetched) -> Iterator[NormalizedRow]:
        today, roles = fetched.retrieved_at.astimezone(UTC).date(), party_roles()
        types = harris_district.load_config().case_types
        by_case: dict[str, list[dict[str, str]]] = defaultdict(list)
        for r in json.loads(fetched.content)["rows"]:
            if r.get("case") and r.get("name") and r.get("role") in roles:
                by_case[r["case"]].append(r)
        for norm in sorted(by_case):
            group = sorted(by_case[norm], key=canonical_json)
            first, uid = group[0], harris_district.case_uid(norm)
            ctx = RecordContext(fetched, COUNTY, norm, "district_civil_party_addresses", group)
            yield ctx.source_record()
            filed = date.fromisoformat(first["filed"])
            court = harris_district.court_id(first.get("court", ""))
            yield ctx.fact(
                "court_case", case_uid=uid, court_id=court,
                case_number_raw=norm, case_number_norm=norm, case_type=types.get(first["type"]),
                nature_of_suit=None, filed_on=filed if filed <= today else None,
                closed_on=None, status=None,
            )  # fmt: skip
            seen: set[tuple[str, str, str | None]] = set()
            for r in group:
                role, name = roles[r["role"]], r["name"]
                zip5 = r.get("zip") if r.get("zip", "").isdigit() and r["zip"] != "00000" else None
                addr = normalized_address(r.get("street_address"), r.get("city"),
                                          r.get("state"), zip5)  # fmt: skip
                address_id = None if addr is None else str(addr["address_id"])
                key = (role, clean(name), address_id)
                if key in seen:
                    continue
                seen.add(key)
                if addr is not None:
                    yield NormalizedRow("address", addr)
                nc = classify(name)
                party_id = stable_id(self.source_id, uid, *map(str, key))
                yield ctx.fact(
                    "party", party_id=party_id, raw_name=name, party_kind=nc.party_kind,
                    org_form=nc.org_form, org_name_norm=nc.org_name_norm,
                    address_id=address_id,
                )  # fmt: skip
                yield ctx.fact("case_party", case_uid=uid, party_id=party_id, role=role)
