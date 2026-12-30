"""DOL Form 5500 and 5500-SF: the sponsor of every U.S. employee benefit plan that files, with
its EIN, name, trade name, mailing and location address, the plan administrator, the sponsor
name and EIN last reported (a rename or a successor) and who signed.

What is emitted, from existing tables only:

- business: one per sponsor EIN, sos_id "EIN:<9 digits>" (the key IRS EO BMF and Form 990 also
  use), named and addressed as on its newest filing in the files read; valid from the day its
  earliest filing in them was received.
- business_role + party, role 'other' with a title saying what the form says: 'doing business
  as', 'other sponsor name filed', 'last reported plan sponsor (EIN ...)', 'plan
  administrator', 'in care of', 'signed as plan administrator', 'signed as plan sponsor'.
- source_record: the kept columns (hashed). Phone numbers, plan names and money amounts are not
  kept; the form has no Social Security numbers.

Two rules keep these roles from being read as ownership:

- Outside firms sign for thousands of sponsors (one name signs over 50,000 of the 2024 forms).
  A signer, administrator or care-of name on filings of more than MAX_SPONSORS sponsors, in
  the files read, is left out: it says who files, not who is behind the company.
- A person here is an employee or officer of unknown standing, and the matcher links a person at
  a role holder's address to that company automatically (equity.matching.entities). So a person
  is written without an address; the sponsor's own row carries it.

Partitions: the two newest plan years with a full filing season (last year and the year
before), both forms, cut by the last two digits of the EIN, so one sponsor is always in one
partition. The four zips (about 330 MB) are downloaded once, split into 100 local shards in one
pass, and every partition reads its shard.

Source: https://www.dol.gov/agencies/ebsa/about-ebsa/our-activities/public-disclosure/foia/form-5500-datasets
(files on www.askebsa.dol.gov, rewritten monthly; free, no login; data.gov lists them as U.S.
government work). www.askebsa.dol.gov/robots.txt answers 403: no restrictions (RFC 9309).
"""

from __future__ import annotations

import csv
import json
import re
import shutil
import zipfile
from collections import defaultdict
from collections.abc import Iterable, Iterator, Mapping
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
from equity.adapters.http import RangeClient
from equity.adapters.rows import RecordContext, canonical_json
from equity.matching.orgs import classify, clean

PAGE = ("https://www.dol.gov/agencies/ebsa/about-ebsa/our-activities/public-disclosure/foia/"
        "form-5500-datasets")  # fmt: skip
BASE = "https://www.askebsa.dol.gov/FOIA%20Files"
CHECKED_ON = "2026-12-25"
MAX_SPONSORS = 5
MAX_AGE_S = 25 * 86400.0  # the files are rewritten monthly
FORMS = ("F_5500", "F_5500_SF")

# canonical field -> column, per form
_F5500 = {
    "ein": "SPONS_DFE_EIN", "name": "SPONSOR_DFE_NAME", "dba": "SPONS_DFE_DBA_NAME",
    "care_of": "SPONS_DFE_CARE_OF_NAME",
    "mail_1": "SPONS_DFE_MAIL_US_ADDRESS1", "mail_2": "SPONS_DFE_MAIL_US_ADDRESS2",
    "mail_city": "SPONS_DFE_MAIL_US_CITY", "mail_state": "SPONS_DFE_MAIL_US_STATE",
    "mail_zip": "SPONS_DFE_MAIL_US_ZIP",
    "loc_1": "SPONS_DFE_LOC_US_ADDRESS1", "loc_2": "SPONS_DFE_LOC_US_ADDRESS2",
    "loc_city": "SPONS_DFE_LOC_US_CITY", "loc_state": "SPONS_DFE_LOC_US_STATE",
    "loc_zip": "SPONS_DFE_LOC_US_ZIP", "business_code": "BUSINESS_CODE",
}  # fmt: skip
_SF = {
    "ein": "SF_SPONS_EIN", "name": "SF_SPONSOR_NAME", "dba": "SF_SPONSOR_DFE_DBA_NAME",
    "care_of": "SF_SPONS_CARE_OF_NAME",
    "mail_1": "SF_SPONS_US_ADDRESS1", "mail_2": "SF_SPONS_US_ADDRESS2",
    "mail_city": "SF_SPONS_US_CITY", "mail_state": "SF_SPONS_US_STATE",
    "mail_zip": "SF_SPONS_US_ZIP",
    "loc_1": "SF_SPONS_LOC_US_ADDRESS1", "loc_2": "SF_SPONS_LOC_US_ADDRESS2",
    "loc_city": "SF_SPONS_LOC_US_CITY", "loc_state": "SF_SPONS_LOC_US_STATE",
    "loc_zip": "SF_SPONS_LOC_US_ZIP", "business_code": "SF_BUSINESS_CODE",
}  # fmt: skip
_SHARED = {
    "admin_name": "ADMIN_NAME", "admin_care_of": "ADMIN_CARE_OF_NAME",
    "admin_1": "ADMIN_US_ADDRESS1", "admin_2": "ADMIN_US_ADDRESS2",
    "admin_city": "ADMIN_US_CITY", "admin_state": "ADMIN_US_STATE", "admin_zip": "ADMIN_US_ZIP",
    "last_name": "LAST_RPT_SPONS_NAME", "last_ein": "LAST_RPT_SPONS_EIN",
    "admin_signed": "ADMIN_SIGNED_NAME", "admin_signed_paper": "ADMIN_MANUAL_SIGNED_NAME",
    "spons_signed": "SPONS_SIGNED_NAME", "spons_signed_paper": "SPONS_MANUAL_SIGNED_NAME",
}  # fmt: skip
COLUMNS: dict[str, dict[str, str]] = {
    "F_5500": {**_F5500, **_SHARED, "ack": "ACK_ID", "received": "DATE_RECEIVED"},
    "F_5500_SF": {**_SF, **{k: f"SF_{v}" for k, v in _SHARED.items()}, "ack": "ACK_ID",
                  "received": "DATE_RECEIVED"},
}  # fmt: skip
REQUIRED = ("ein", "name", "mail_1", "mail_state", "mail_zip", "admin_signed", "ack", "received")
NAMES = ("name", "dba", "care_of", "admin_name", "admin_care_of", "last_name", "admin_signed",
         "admin_signed_paper", "spons_signed", "spons_signed_paper")  # fmt: skip
STREETS = ("mail_1", "mail_2", "loc_1", "loc_2", "admin_1", "admin_2")
# Names counted for MAX_SPONSORS: who files or signs, never the sponsor's own names.
PEOPLE = ("care_of", "admin_name", "admin_care_of", "admin_signed", "admin_signed_paper",
          "spons_signed", "spons_signed_paper")  # fmt: skip
SIGNERS = {"admin_signed": "signed as plan administrator",
           "admin_signed_paper": "signed as plan administrator",
           "spons_signed": "signed as plan sponsor",
           "spons_signed_paper": "signed as plan sponsor"}  # fmt: skip
# Words a signature line holds instead of a person's name ('PLAN SPONSOR', 'HR MANAGER').
_NOT_A_NAME = frozenset({"PLAN", "SPONSOR", "ADMINISTRATOR", "ADMIN", "TRUSTEE", "SIGNATURE",
                         "SIGNED", "FILE", "FILED", "ELECTRONIC", "MANAGER", "DIRECTOR",
                         "PRESIDENT", "OWNER", "EMPLOYER", "BENEFITS", "SERVICES"})  # fmt: skip


def digits(value: Any) -> str:
    return "".join(ch for ch in str(value or "") if ch.isdigit())


def names_a_person(name: str) -> bool:
    """A signature line that holds a person's name: two words or more, no digit, no title."""
    words = clean(name).split()
    return (len(words) >= 2 and not any(ch.isdigit() for ch in name)
            and not _NOT_A_NAME & set(words))  # fmt: skip


def file_url(form: str, year: str) -> str:
    return f"{BASE}/{year}/Latest/{form}_{year}_Latest.zip"


def read_form(form: str, lines: Iterable[str]) -> Iterator[dict[str, str]]:
    """The kept columns of one form's CSV, under their canonical names, non-empty only."""
    reader = csv.DictReader(lines)
    cols = COLUMNS[form]
    missing = [cols[k] for k in REQUIRED if cols[k] not in (reader.fieldnames or ())]
    if missing:
        raise RuntimeError(f"{form}: the file has no column {', '.join(missing)}")
    for row in reader:
        kept = {k: v for k, c in cols.items() if (v := text(row.get(c))) is not None}
        if kept:
            yield {"form": form, **kept}


def outside_names(rows: Iterable[Mapping[str, str]], most: int = MAX_SPONSORS) -> set[str]:
    """Cleaned signer / administrator / care-of names on filings of more than `most` EINs."""
    counts: dict[str, set[str]] = defaultdict(set)
    for r in rows:
        count_names(counts, r, most)
    return {n for n, eins in counts.items() if len(eins) > most}


def count_names(counts: dict[str, set[str]], row: Mapping[str, str], most: int) -> None:
    ein = digits(row.get("ein"))
    for k in PEOPLE:
        if (v := row.get(k)) and (key := clean(v)) and len(counts[key]) <= most:
            counts[key].add(ein)


def received(row: Mapping[str, Any]) -> date | None:
    try:
        return date.fromisoformat(str(row.get("received") or "")[:10])
    except ValueError:
        return None


class DOLForm5500(Adapter):
    source_id: ClassVar[str] = "us.dol.form5500"
    adapter_version: ClassVar[str] = "1"
    access_method: ClassVar[str] = "bulk"
    pii_fields: ClassVar[tuple[str, ...]] = (*NAMES, *STREETS)

    def __init__(self, client: bulk_zip.DownloadClient | None = None) -> None:
        self.client = client or bulk_zip.DownloadClient(min_interval_s=2.0, timeout_s=900.0)

    def source_row(self) -> Mapping[str, Any]:
        return {
            "source_id": self.source_id,
            "kind": "sos",  # nearest kind: a federal registry of employers
            "jurisdiction": "US",
            "access_method": self.access_method,
            "base_url": BASE,
            "terms_url": PAGE,
            "terms_summary": (
                "EBSA Form 5500 and 5500-SF datasets, one zip per form and year, rewritten "
                "monthly; U.S. government work, free, no login. robots.txt answers 403 (no "
                "restrictions). Phone numbers and plan money amounts are not kept."
            ),
            "terms_checked_on": CHECKED_ON,
            "robots_checked_on": CHECKED_ON,
            "cost_model": "free",
        }

    def years(self) -> list[str]:
        """Last year (its filings are due by mid-October of this one) and the year before."""
        this = self.client.now().year
        return [str(this - 1), str(this - 2)]

    def partitions(self) -> Iterator[dict[str, str]]:
        years = ",".join(self.years())
        for i in range(100):
            yield {"years": years, "ein": f"{i:02d}"}

    def _zips(self, years: list[str]) -> list[tuple[str, Path]]:
        return [(form, bulk_zip.locate_zip(self.client, self.source_id, file_url(form, y), {},
                                           MAX_AGE_S)[0])
                for y in years for form in FORMS]  # fmt: skip

    @staticmethod
    def _rows(form: str, path: Path) -> Iterator[dict[str, str]]:
        with zipfile.ZipFile(path) as zf:
            members = [n for n in zf.namelist() if n.lower().endswith(".csv")]
        if len(members) != 1:
            raise RuntimeError(f"{path.name}: expected one CSV, found {members}")
        yield from read_form(form, bulk_zip.member_lines(path, members[0]))

    def shards(self, years: list[str]) -> tuple[Path, datetime]:
        """The files split by the EIN's last two digits, built once per set of downloads."""
        zips = self._zips(years)
        newest = max(bulk_zip.file_time(p) for _, p in zips)
        stamp = "-".join(f"{int(p.stat().st_mtime):x}" for _, p in zips)
        out = bulk_zip.WORK_DIR / self.source_id / f"shards-{stamp}"
        if (out / "outside.json").exists():
            return out, newest
        part = out.with_name(out.name + ".part")
        shutil.rmtree(part, ignore_errors=True)
        part.mkdir(parents=True)
        counts: dict[str, set[str]] = defaultdict(set)
        files = [(part / f"{i:02d}.jsonl").open("w", encoding="utf-8") for i in range(100)]
        try:
            for form, path in zips:
                for r in self._rows(form, path):
                    ein = digits(r.get("ein"))
                    if len(ein) != 9 or not r.get("name"):
                        continue
                    count_names(counts, r, MAX_SPONSORS)
                    files[int(ein[-2:])].write(json.dumps(r, sort_keys=True) + "\n")
        finally:
            for f in files:
                f.close()
        outside = sorted(n for n, eins in counts.items() if len(eins) > MAX_SPONSORS)
        (part / "outside.json").write_text(json.dumps(outside), encoding="utf-8")
        shutil.rmtree(out, ignore_errors=True)
        part.rename(out)
        return out, newest

    def fetch(self, request: FetchRequest) -> Fetched:
        """params: years ('2025,2024'), ein (last two digits); limit (fixtures: the first rows
        of the first year's 5500-SF)."""
        p = request.params
        years = [y for y in p["years"].split(",") if re.fullmatch(r"20\d\d", y)]
        tail = p["ein"]
        if not years or not re.fullmatch(r"\d\d", tail):
            raise ValueError(f"bad years or ein: {dict(p)}")
        shard, at = self.shards(years)
        with (shard / f"{tail}.jsonl").open(encoding="utf-8") as f:
            rows = [json.loads(line) for line in f]
        if "limit" in p:
            rows = rows[: int(p["limit"])]
        outside = set(json.loads((shard / "outside.json").read_text(encoding="utf-8")))
        here = sorted({c for r in rows for k in PEOPLE
                       if r.get(k) and (c := clean(r[k])) in outside})  # fmt: skip
        body = {"years": years, "ein": tail, "rows": rows, "outside_names": here}
        urls = " ".join(file_url(form, y) for y in years for form in FORMS)
        return Fetched(self.source_id, f"{urls} ein=*{tail}", at, 200, canonical_json(body),
                       "application/json")  # fmt: skip

    @classmethod
    def scrub_fixture(cls, content: bytes) -> bytes:
        """Names and streets pseudonymized, EINs and filing ids replaced by made-up numbers (a
        public lookup key would undo the name pseudonyms)."""
        from equity.adapters.record import pseudonym
        from equity.schema.ids import stable_id

        raw = json.loads(content)
        data = json.loads(scrub_json(content, NAMES, STREETS))
        for r in data["rows"]:
            for k in ("ein", "last_ein"):
                if r.get(k):
                    r[k] = f"{int(stable_id('scrub', k[-3:], digits(r[k]))[:12], 16) % 10**9:09d}"
            r["ack"] = f"{int(stable_id('scrub', 'ack', r.get('ack') or '')[:12], 16) % 10**9:09d}"
        held = {clean(r[k]): clean(pseudonym(k, r[k])) for r in raw["rows"] for k in PEOPLE
                if r.get(k)}  # fmt: skip
        data["outside_names"] = sorted({held[n] for n in raw["outside_names"] if n in held})
        return canonical_json(data)

    def normalize(self, fetched: Fetched) -> Iterator[NormalizedRow]:
        data = json.loads(fetched.content)
        outside = set(data.get("outside_names") or ())
        observed = fetched.retrieved_at.astimezone(UTC).date()
        sponsors: dict[str, list[dict[str, str]]] = defaultdict(list)
        for r in data["rows"]:
            ein = digits(r.get("ein"))
            if len(ein) == 9 and ein.strip("0") and text(r.get("name")):
                sponsors[ein].append(r)
        for ein, filings in sorted(sponsors.items()):
            filings.sort(key=lambda r: (str(r.get("received") or ""), str(r.get("ack") or ""),
                                        canonical_json(r)), reverse=True)  # fmt: skip
            newest = filings[0]
            name = str(newest["name"])
            ctx = RecordContext(fetched, jurisdiction(newest.get("mail_state")), ein,
                                "plan_sponsor", filings)  # fmt: skip
            yield ctx.source_record()
            days = [d for r in filings if (d := received(r)) is not None and d <= observed]
            mailing = _place(newest, "mail")
            yield from emit_business(
                ctx, source_id=self.source_id, sos_id=f"EIN:{ein}", name=name,
                valid_from=min(days, default=observed),
                principal=_place(newest, "loc") or mailing, mailing=mailing,
                holders=holders_of(ein, name, filings, outside),
            )  # fmt: skip

    def health(self) -> HealthReport:
        """The newest year's zip answers: its last bytes hold a zip directory."""
        url = file_url("F_5500", self.years()[0])
        probe = RangeClient(transport=self.client.transport, sleep=self.client.sleep)
        try:
            resp = probe.get_tail(url, 1024)
        except (OSError, RuntimeError) as exc:  # RuntimeError: robots.txt AccessDenied
            return HealthReport(self.source_id, False, datetime.now(UTC), repr(exc))
        ok = resp.status in (200, 206) and b"PK\x05\x06" in resp.content
        return HealthReport(self.source_id, ok, datetime.now(UTC), f"HTTP {resp.status} {url}")


def _place(row: Mapping[str, Any], which: str) -> dict[str, Any] | None:
    street = " ".join(v for k in ("1", "2") if (v := text(row.get(f"{which}_{k}"))))
    return address(street, row.get(f"{which}_city"), row.get(f"{which}_state"),
                   row.get(f"{which}_zip"))  # fmt: skip


def holders_of(
    ein: str, name: str, filings: list[dict[str, str]], outside: set[str]
) -> list[Holder]:
    """Every other name on the sponsor's filings, newest first, each once per title."""
    out: list[Holder] = []
    seen = {clean(name)}

    def add(title: str, who: str | None, where: dict[str, Any] | None = None) -> None:
        if who is None or not (key := clean(who)) or key in seen:
            return
        seen.add(key)
        org = classify(who).party_kind == "org"
        out.append(Holder("other", title, who, where if org else None))

    for r in filings:
        add("doing business as", text(r.get("dba")))
        add("other sponsor name filed", text(r.get("name")))
        last = digits(r.get("last_ein"))
        title = "last reported plan sponsor"
        add(f"{title} (EIN {last})" if len(last) == 9 and last != ein else title,
            text(r.get("last_name")))  # fmt: skip
    for r in filings:
        for k, title in SIGNERS.items():
            if (who := text(r.get(k))) and clean(who) not in outside and names_a_person(who):
                add(title, who)
        if (who := text(r.get("admin_name"))) and clean(who) not in outside:
            add("plan administrator", who, _place(r, "admin"))
        for k in ("care_of", "admin_care_of"):
            if (who := text(r.get(k))) and clean(who) not in outside:
                add("in care of", who)
    return out
