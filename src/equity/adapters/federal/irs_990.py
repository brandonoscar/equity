"""Officers, directors, trustees and key employees named on Form 990 series e-filed returns
(IRS Tax Exempt Organization Search bulk XML), linked to the filing organization.

Each return is one XML document in a zip batch. Kept from each return:

- the filer: EIN, name, address (ReturnHeader/Filer), return type, tax period, tax year;
- the people (one list per form):
  990: Part VII Section A (Form990PartVIISectionAGrp): name, title, average hours, the
       position boxes (individual trustee or director, institutional trustee, officer, key
       employee, highest compensated employee, former) and reportable compensation;
  990-EZ: Part IV (OfficerDirectorTrusteeEmplGrp): name, title, hours, compensation;
  990-PF: Part VIII line 1 (OfficerDirTrstKeyEmplGrp): name, address, title, hours,
       compensation;
  and the officer who signed the return (BusinessOfficerGrp).
  990-T and other return types name no officers and are skipped.

What is emitted, from existing tables only:

- business: the filer, sos_id "EIN:<9 digits>" (the EO BMF source uses the same key), valid
  from the start of the tax period.
- business_role + party per person: role 'officer' (officer box; or, on a 990-EZ/PF, a title
  naming an office), 'director' (trustee or director box, or a director/trustee title), else
  'other' (key employee, highest compensated employee); a former officer is 'other' with
  "(former)" after the title. Valid from the start to the end of the tax period. Titles stay
  in business_role.title; hours and compensation stay in the source record.
- address: the filer's address, and each 990-PF person's address.

Partitions: one per year and zip batch, as linked from the Form 990 Series Downloads page
(e.g. year=2026 batch=01A); a batch of more than 100,000 returns is cut into slices of its
members (split_partition), all read from one download. A batch (70 MB to 2 GB) is streamed to
data/work/ and read member by member, then deleted; only the kept fields are held.
Six batches (2020 CT1, 2025 05A, 05B and 11B, 2026 05A and 05B on 2026-12-27) are packed with
deflate64, which zipfile cannot read (equity.adapters.deflate64). With `limit`, the batch is
read over HTTP Range instead (the central directory and the first members that are
990/990-EZ/990-PF returns), so a fixture costs a few hundred kilobytes.

Source: https://www.irs.gov/charities-non-profits/form-990-series-downloads (U.S. government
data; returns of exempt organizations are public under IRC 6104; free, no login).
apps.irs.gov answers /robots.txt with a redirect to a 404 page (no rules); www.irs.gov's
robots.txt does not cover the downloads page.
"""

from __future__ import annotations

import json
import re
import tempfile
import xml.etree.ElementTree as ET
import zipfile
from collections.abc import Iterator, Mapping
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any, ClassVar

from equity.adapters.base import Adapter, Fetched, FetchRequest, HealthReport, NormalizedRow
from equity.adapters.deflate64 import read_member
from equity.adapters.federal.bulk_files import (
    BulkClient,
    Holder,
    RangeFile,
    address,
    emit_business,
    jurisdiction,
    remote_zip,
    scrub_json,
    text,
    zip_members,
    zip_size,
)
from equity.adapters.rows import RecordContext, canonical_json

PAGE = "https://www.irs.gov/charities-non-profits/form-990-series-downloads"
BASE = "https://apps.irs.gov/pub/epostcard/990/xml"
BATCH = re.compile(r"/990/xml/(\d{4})/(\d{4})_TEOS_XML_([0-9A-Z]+)\.zip$", re.I)
CHECKED_ON = "2026-11-25"
SLICE = 100_000  # members a partition reads
PIECE = 32 << 20  # bytes one request asks for when a download that was cut short is finished
FORMS = {"990": "IRS990", "990EZ": "IRS990EZ", "990PF": "IRS990PF"}
PEOPLE = {"IRS990": "Form990PartVIISectionAGrp", "IRS990EZ": "OfficerDirectorTrusteeEmplGrp",
          "IRS990PF": "OfficerDirTrstKeyEmplGrp"}  # fmt: skip
FLAGS = ("IndividualTrusteeOrDirectorInd", "InstitutionalTrusteeInd", "OfficerInd",
         "KeyEmployeeInd", "HighestCompensatedEmployeeInd",
         "FormerOfcrDirectorTrusteeInd")  # fmt: skip
HOURS = ("AverageHoursPerWeekRt", "AverageHoursPerWeekRltdOrgRt", "AverageHrsPerWkDevotedToPosRt")
COMP = ("ReportableCompFromOrgAmt", "ReportableCompFromRltdOrgAmt", "OtherCompensationAmt",
        "CompensationAmt", "EmployeeBenefitProgramAmt", "ExpenseAccountOtherAllwncAmt")  # fmt: skip
OFFICE = re.compile(r"\b(PRES|PRESIDENT|CEO|CFO|COO|CHIEF|TREAS|TREASURER|SECRETARY|SEC|"
                    r"CHAIR|CHAIRMAN|CHAIRPERSON|CHAIRWOMAN|VICE|VP|OFFICER|EXECUTIVE|EXEC|"
                    r"MANAGER|CONTROLLER|COMPTROLLER)\b", re.I)  # fmt: skip
BOARD = re.compile(r"\b(DIRECTOR|DIR|TRUSTEE|BOARD|MEMBER|GOVERNOR)\b", re.I)


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _child(el: ET.Element | None, *path: str) -> ET.Element | None:
    for name in path:
        if el is None:
            return None
        el = next((c for c in el if _local(c.tag) == name), None)
    return el


def _val(el: ET.Element | None, *path: str) -> str | None:
    found = _child(el, *path)
    return None if found is None else text("".join(found.itertext()))


def _name(el: ET.Element) -> tuple[str | None, str | None]:
    """(person name, business name) of a person group or a filer."""
    person = _val(el, "PersonNm")
    biz = _child(el, "BusinessName")
    org = None
    if biz is not None:
        org = text(" ".join(p for p in (_val(biz, "BusinessNameLine1Txt"),
                                        _val(biz, "BusinessNameLine2Txt")) if p))  # fmt: skip
    return person, org


def _address(el: ET.Element | None) -> dict[str, Any]:
    us = _child(el, "USAddress")
    if us is not None:
        street = " ".join(p for p in (_val(us, "AddressLine1Txt"), _val(us, "AddressLine2Txt"))
                          if p)  # fmt: skip
        return {"street_address": street or None, "city": _val(us, "CityNm"),
                "state": _val(us, "StateAbbreviationCd"), "zip": _val(us, "ZIPCd")}  # fmt: skip
    fa = _child(el, "ForeignAddress")
    if fa is not None:
        street = " ".join(p for p in (_val(fa, "AddressLine1Txt"), _val(fa, "AddressLine2Txt"))
                          if p)  # fmt: skip
        return {"street_address": street or None, "city": _val(fa, "CityNm"),
                "state": _val(fa, "ProvinceOrStateNm"), "country": _val(fa, "CountryCd"),
                "zip": _val(fa, "ForeignPostalCd")}  # fmt: skip
    return {}


def parse_return(xml: bytes, object_id: str) -> dict[str, Any] | None:
    """The kept fields of one e-filed return, or None for a return that names no officers."""
    root = ET.fromstring(xml)  # noqa: S314 - IRS e-file XML (no DTD); repo-configured gov host
    hdr = _child(root, "ReturnHeader")
    rtype = _val(hdr, "ReturnTypeCd")
    form = FORMS.get(rtype or "")
    filer = _child(hdr, "Filer")
    data = _child(root, "ReturnData")
    if form is None or filer is None or data is None:
        return None
    person, org = _name(filer)
    out: dict[str, Any] = {
        "object_id": object_id, "return_type": rtype, "ein": _val(filer, "EIN"),
        "name": org or person, "tax_year": _val(hdr, "TaxYr"),
        "tax_period_begin": _val(hdr, "TaxPeriodBeginDt"),
        "tax_period_end": _val(hdr, "TaxPeriodEndDt"), **_address(filer),
    }  # fmt: skip
    signer = _child(hdr, "BusinessOfficerGrp")
    if signer is not None and _val(signer, "PersonNm"):
        out["signing_officer"] = {"person_name": _val(signer, "PersonNm"),
                                  "title": _val(signer, "PersonTitleTxt")}  # fmt: skip
    people = []
    body = _child(data, form)
    for grp in body.iter() if body is not None else ():
        if _local(grp.tag) != PEOPLE[form]:
            continue
        pname, bname = _name(grp)
        if not (pname or bname):
            continue
        p: dict[str, Any] = {"person_name": pname, "business_name": bname,
                             "title": _val(grp, "TitleTxt")}  # fmt: skip
        flags = [f for f in FLAGS if _val(grp, f)]
        if flags:
            p["positions"] = flags
        for k in (*HOURS, *COMP):
            if (v := _val(grp, k)) is not None:
                p[k] = v
        if addr := _address(grp):
            p.update(addr)
        people.append(p)
    out["people"] = people
    return out


def role_of(person: Mapping[str, Any]) -> list[tuple[str, str | None]]:
    """(role, title) pairs for one listed person."""
    title = text(person.get("title"))
    flags = set(person.get("positions") or ())
    if flags:
        roles = []
        if "OfficerInd" in flags:
            roles.append("officer")
        if flags & {"IndividualTrusteeOrDirectorInd", "InstitutionalTrusteeInd"}:
            roles.append("director")
        if roles:
            return [(r, title) for r in roles]
        if "FormerOfcrDirectorTrusteeInd" in flags:
            return [("other", f"{title} (former)" if title else "former officer/director")]
        return [("other", title or ("key employee" if "KeyEmployeeInd" in flags
                                    else "highest compensated employee"))]  # fmt: skip
    if title and OFFICE.search(title):
        return [("officer", title)]
    if title and BOARD.search(title):
        return [("director", title)]
    return [("other", title)]


def _day(value: Any) -> date | None:
    s = text(value) or ""
    try:
        return date.fromisoformat(s[:10])
    except ValueError:
        return None


def iter_returns(
    zf: zipfile.ZipFile, limit: int | None = None, members: slice | None = None
) -> Iterator[dict[str, Any]]:
    """Kept returns of a batch, member by member, in the zip's order; `members` reads a slice."""
    n = 0
    for info in zf.infolist() if members is None else zf.infolist()[members]:
        if info.is_dir() or not info.filename.lower().endswith(".xml"):
            continue
        if limit is not None and n >= limit:
            return
        object_id = Path(info.filename).name.removesuffix(".xml").removesuffix("_public")
        try:
            kept = parse_return(read_member(zf, info), object_id)
        except ET.ParseError:
            continue
        if kept is not None:
            n += 1
            yield kept


class IRS990Officers(Adapter):
    source_id: ClassVar[str] = "us.irs.990_officers"
    adapter_version: ClassVar[str] = "1"
    access_method: ClassVar[str] = "bulk"
    pii_fields: ClassVar[tuple[str, ...]] = ("person_name", "street_address")
    cache_dir: ClassVar[Path] = Path("data") / "work" / "us_irs_990_officers"

    def __init__(self, client: BulkClient | None = None) -> None:
        self.client = client or BulkClient(min_interval_s=1.0, timeout_s=3600.0)
        self._folder: tempfile.TemporaryDirectory[str] | None = None
        self._batch: tuple[str, Path, datetime] | None = None  # url, file, when fetched

    def source_row(self) -> Mapping[str, Any]:
        return {
            "source_id": self.source_id,
            "kind": "sos",  # nearest kind: a registry of organizations and their officers
            "jurisdiction": "US",
            "access_method": "bulk",
            "base_url": PAGE,
            "terms_url": PAGE,
            "terms_summary": (
                "IRS Form 990 series e-file XML (Tax Exempt Organization Search bulk data), "
                "zip batches by year; returns are public under IRC 6104; free, no login. "
                "apps.irs.gov has no robots.txt rules."
            ),
            "terms_checked_on": CHECKED_ON,
            "robots_checked_on": CHECKED_ON,
            "cost_model": "free",
        }

    def batches(self) -> list[tuple[str, str]]:
        resp = self.client.get(PAGE)
        if resp.status != 200:
            raise RuntimeError(f"HTTP {resp.status} from {PAGE}")
        page = resp.content.decode("utf-8", errors="replace")
        found = set()
        for href in re.findall(r"""href\s*=\s*["']([^"']+)["']""", page):
            m = BATCH.search(href)
            if m and m.group(1) == m.group(2):
                found.add((m.group(1), m.group(3).upper()))
        return sorted(found)

    def partitions(self) -> Iterator[dict[str, str]]:
        for year, batch in self.batches():
            yield from self.split_partition({"year": year, "batch": batch})

    def split_partition(self, params: Mapping[str, str]) -> list[dict[str, str]]:
        """A batch of more than SLICE members in slices of the zip's member list, so that one
        partition fits in memory (65,723 returns took 2.6 GB; the 2021 batch holds 589,904).
        Their number comes from the zip's last bytes (one small request)."""
        base = {"year": params["year"], "batch": params["batch"]}
        url = self.batch_url(base["year"], base["batch"])
        resp = self.client.get_suffix(url, RangeFile.TAIL)
        # A batch that does not answer stays whole: its own part fails, and the others load.
        count = zip_members(resp.content) if resp.status == 206 else 0
        if count <= SLICE:
            return [base]
        cuts = [{**base, "from": str(at), "to": str(at + SLICE)} for at in range(0, count, SLICE)]
        del cuts[-1]["to"]  # members added to a batch that is issued again are read
        return cuts

    @staticmethod
    def batch_url(year: str, batch: str) -> str:
        if not re.fullmatch(r"\d{4}", year) or not re.fullmatch(r"[0-9A-Z]{2,4}", batch):
            raise ValueError(f"bad batch {year}/{batch}")
        return f"{BASE}/{year}/{year}_TEOS_XML_{batch}.zip"

    def fetch(self, request: FetchRequest) -> Fetched:
        """params: year, batch (e.g. 2026, 01A); from, to (a slice of a big batch's members);
        limit (fixtures: the first `limit` returns that name officers, read over HTTP Range)."""
        p = request.params
        year, batch = p["year"], p["batch"].upper()
        url = self.batch_url(year, batch)
        at = self.client.now()
        if "limit" in p:
            with remote_zip(self.client, url) as zf:
                filings = list(iter_returns(zf, int(p["limit"])))
        else:
            members = slice(int(p.get("from", 0)), int(p["to"]) if "to" in p else None)
            path, at = self._batch_file(url)
            with zipfile.ZipFile(path) as zf:
                filings = list(iter_returns(zf, members=members))
            if "to" not in p:  # a batch read whole, or its last slice
                self._drop_batch()
        body = {"year": year, "batch": batch, "url": url, "filings": filings}
        if "from" in p:
            url = f"{url}#members={p['from']}-{p.get('to', '')}"
        return Fetched(self.source_id, url, at, 200, canonical_json(body), "application/json")

    def _batch_file(self, url: str) -> tuple[Path, datetime]:
        """The batch's zip on disk and when it was fetched. It is kept while its slices are read,
        one batch at a time."""
        if self._batch is not None and self._batch[0] == url:
            return self._batch[1], self._batch[2]
        self._drop_batch()
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self._folder = tempfile.TemporaryDirectory(dir=self.cache_dir)
        dest = Path(self._folder.name) / Path(url).name
        try:
            resp = self.client.download(url, dest)
            if resp.status != 200:
                raise RuntimeError(f"{url}: HTTP {resp.status} ({resp.content_type})")
            if not zipfile.is_zipfile(dest):
                self._finish_download(url, dest, resp.content_type)
        except BaseException:
            self._drop_batch()
            raise
        self._batch = (url, dest, resp.retrieved_at)
        return dest, resp.retrieved_at

    def _finish_download(self, url: str, dest: Path, content_type: str) -> None:
        """Read the rest of a zip whose download was cut short: a connection the server closes
        part way ends the body without an error (2025 05B, 2026-12-28: HTTP 200, no zip end
        record; the file on the server is whole). The size comes from the zip's last bytes."""
        have = dest.stat().st_size
        with dest.open("rb") as fh:
            if fh.read(4) != b"PK\x03\x04":
                raise RuntimeError(f"{url}: the answer is not a zip ({content_type})")
            at = max(have - RangeFile.TAIL, 0)
            fh.seek(at)
            last = fh.read()
        tail = self.client.get_suffix(url, RangeFile.TAIL)
        if tail.status != 206:
            raise RuntimeError(f"{url}: HTTP {tail.status} to a Range request")
        size = zip_size(tail.content)
        if have >= size:
            raise RuntimeError(f"{url}: {have} bytes read of a zip of {size}, and no zip")
        # The bytes we end with are asked again: a batch issued anew since then differs.
        with dest.open("r+b") as fh:
            fh.seek(at)
            while at < size:
                end = min(at + PIECE, size)
                piece = self.client.get_range(url, at, end - 1)
                if piece.status != 206 or len(piece.content) != end - at:
                    raise RuntimeError(
                        f"{url}: HTTP {piece.status}, bytes {at}-{end - 1} not whole"
                    )
                if last and not piece.content.startswith(last):
                    raise RuntimeError(f"{url}: the file changed during the download")
                last = b""
                fh.write(piece.content)
                at = end
        if not zipfile.is_zipfile(dest):
            raise RuntimeError(f"{url}: no zip after its last byte ({size})")

    def _drop_batch(self) -> None:
        if self._folder is not None:
            self._folder.cleanup()
        self._folder = self._batch = None

    @classmethod
    def scrub_fixture(cls, content: bytes) -> bytes:
        return scrub_json(content, ("person_name",), ("street_address",))

    def normalize(self, fetched: Fetched) -> Iterator[NormalizedRow]:
        data = json.loads(fetched.content)
        observed = fetched.retrieved_at.astimezone(UTC).date()
        seen: set[str] = set()
        for f in sorted(data.get("filings") or [], key=canonical_json):
            ein = "".join(ch for ch in str(f.get("ein") or "") if ch.isdigit())
            key = text(f.get("object_id"))
            name = text(f.get("name"))
            if len(ein) != 9 or key is None or name is None or key in seen:
                continue
            seen.add(key)
            ctx = RecordContext(fetched, jurisdiction(text(f.get("state"))), key, "form_990", f)
            yield ctx.source_record()
            begin, end = _day(f.get("tax_period_begin")), _day(f.get("tax_period_end"))
            valid_from = next((d for d in (begin, end) if d is not None and d <= observed),
                              observed)  # fmt: skip
            end = end if end is not None and end <= observed else None
            holders: list[Holder] = []
            people = list(f.get("people") or [])
            if f.get("signing_officer"):
                people.append(f["signing_officer"])
            for person in people:
                who = text(person.get("person_name")) or text(person.get("business_name"))
                if who is None:
                    continue
                addr = address(person.get("street_address"), person.get("city"),
                               person.get("state"), person.get("zip"))  # fmt: skip
                for role, title in role_of(person):
                    holders.append(Holder(role, title, who, addr,
                                          person=bool(text(person.get("person_name"))),
                                          valid_to=end))  # fmt: skip
            principal = address(f.get("street_address"), f.get("city"), f.get("state"),
                                f.get("zip"))  # fmt: skip
            yield from emit_business(
                ctx, source_id=self.source_id, sos_id=f"EIN:{ein}", name=name,
                valid_from=valid_from, principal=principal, holders=holders,
            )  # fmt: skip

    def health(self) -> HealthReport:
        try:
            found = self.batches()
        except (RuntimeError, OSError) as exc:
            return HealthReport(self.source_id, False, datetime.now(UTC), repr(exc))
        latest = found[-1] if found else None
        return HealthReport(self.source_id, bool(found), datetime.now(UTC),
                            f"{len(found)} batches; latest {latest}")  # fmt: skip
