"""USPTO trademark owners and patent assignments, from the USPTO daily bulk XML files.

- us.uspto.trademark_owners: Trademark Full Text XML, daily applications (ODP product
  TRTDXFAP, files apcYYMMDD.zip). Each <case-file> is one application or registration
  (serial number, filing date, status, mark text) with its owners (<case-file-owner>: party
  type, legal entity type, name, address, dba/aka, composed-of statement).
- us.uspto.patent_assignments: Patent Assignment XML, daily (ODP product PASDL, files
  adYYYYMMDD.zip). Each <patent-assignment> is one recorded conveyance (reel/frame, recorded
  date, conveyance text) with its assignors (name, execution date), assignees (name,
  address) and the patents and applications it covers.

What is emitted, from existing tables only:

Trademarks (source record = serial number): an owner that is an organization becomes a
business, sos_id "USPTO-TM:<serial>:<party type>-<entry>", with its address; an individual
owner (legal entity type 01) is a party (person) with its address, and when the record gives a
dba/aka name that name becomes the business with the individual as role 'other' ("trademark
owner (individual)"). Mark text, status, party type and entity codes stay in the source record.

Patent assignments (source record = reel/frame): each organization assignee becomes a
business, sos_id "USPTO-PA:<reel>-<frame>:<n>", with its address. When the conveyance is an
assignment of the assignor's interest (inventors to their employer, one company to another)
each assignor is tied to every organization assignee by business_role 'other', title "patent
assignor"; for other conveyances (security interests, releases, mergers, name changes) the
assignors are parties of the record but get no role, since the assignee is not their
company. Assignors carry no address in the data; "LAST, FIRST" names are split into parts.

- us.uspto.trademark_assignments: Trademark Assignment XML, daily (ODP product TRTDXFAG, files
  asbYYMMDD.zip, Trademark Assignments DTD v0.4). Each <assignment-entry> is one recorded
  conveyance of a mark (reel/frame, date recorded, conveyance text) with its assignors (name,
  execution date, legal entity), assignees (name, address, legal entity) and the marks it
  covers (serial and registration numbers, mark text).

Trademark assignments (source record = reel/frame, "TA:<reel>-<frame>"): handled like patent
assignments. Each organization assignee becomes a business, sos_id "USPTO-TA:<reel>-<frame>:<n>",
with its address; an individual assignee is a party with its address. When the conveyance
passes the entire interest ("ASSIGNS THE ENTIRE INTEREST", "ASSIGNMENT OF ...", "NUNC PRO
TUNC ASSIGNMENT") each assignor is tied to every organization assignee by business_role
'other', title "trademark assignor"; security interests, releases, name changes and mergers
leave the assignors as parties of the record without a role.

Access (checked 2026-12-09). bulkdata.uspto.gov no longer resolves (retired 2025-04-11). The
Open Data Portal answers https://data.uspto.gov/ui/datasets/products/files/<PRODUCT>/<file>
with JSON {"Location": <signed https://data.uspto.gov/files/... URL>} (the link form the
uspto.gov research-dataset pages publish); GET the signed URL for the zip. No key, no login.
A file that does not exist (a weekend, a day not yet published) comes back as the portal's
12 KB HTML page with HTTP 200, so every response's Content-Type is checked: the /ui/ answer
must be JSON, the file a zip (application/zip or application/octet-stream). A missing day
gives an empty part; an HTML answer to the /ui/ call itself (the route moved or the WAF
refused the client) stops the build with a clear error. The listing API (api.uspto.gov)
needs a key, so the plan names the files by date: one partition per day over the last
`backfill_days` days (config/sources.yaml), and an append-mode poll (config/refresh.yaml)
re-reads the last `poll_days` days. Downloads are sequential, `min_interval_s` apart, cached
in data/work/<source_id>/. Files saved by hand in data/manual/<source_id>/ (or path=<file>)
are still read first, e.g. a day the portal will not serve. The multi-GB annual backfiles on
the same products are not planned.

Owner decision (2026-12-09): use the /ui/ file route despite the USPTO website terms note
quoted in each source_row (the route is the portal's front-end path, not the documented keyed
API); fetches stay polite: one file at a time, minutes of load per day at most.

Layouts: the Trademark Case Files Dataset variable tables, the Patent Assignment Dataset
schema and the Trademark Assignments DTD, all on www.uspto.gov.
"""

from __future__ import annotations

import json
import re
import xml.etree.ElementTree as ET
import zipfile
from collections.abc import Callable, Iterator, Mapping
from contextlib import ExitStack
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import IO, Any, ClassVar

from equity.adapters.base import Adapter, Fetched, FetchRequest, HealthReport, NormalizedRow
from equity.adapters.federal.bulk_files import (
    Holder,
    address,
    emit_business,
    holder_party,
    jurisdiction,
    scrub_json,
    text,
)
from equity.adapters.federal.bulk_zip import DownloadClient, is_zip
from equity.adapters.rows import RecordContext, canonical_json
from equity.config import source_params
from equity.matching.orgs import classify

CHECKED_ON = "2026-12-09"
MANUAL_DIR = Path("data") / "manual"
WORK_DIR = Path("data") / "work"
ODP = "https://data.uspto.gov/bulkdata/datasets"  # the product pages (provenance, people)
ODP_FILES = "https://data.uspto.gov/ui/datasets/products/files"  # -> JSON {"Location": ...}
SIGNED_PREFIX = "https://data.uspto.gov/files/"
FILE_TYPES = frozenset({"application/zip", "application/octet-stream",
                        "application/x-zip-compressed"})  # fmt: skip
TERMS_URL = "https://www.uspto.gov/terms-use-uspto-websites"
TERMS_QUOTE = (
    'USPTO website terms (www.uspto.gov/terms-use-uspto-websites): "Any activity or '
    "operation, whether generated automatically or manually, that results in or has the "
    "potential to result in denial or decrease of service for other customers may be denied "
    'access..." and "USPTO\'s online databases are not designed or intended to be a source '
    "for bulk downloads of USPTO data when accessed through the website's interfaces.\" The "
    "data.gov catalog entry for the ODP bulk datasets lists license CC0 1.0."
)
OWNER_DECISION = (
    "Owner approved the data.uspto.gov /ui/ file route on 2026-12-09 despite that note: one "
    "published daily bulk file at a time, sequential, min_interval_s apart (config/sources.yaml)."
)
INDIVIDUAL = "01"  # legal-entity-type-code of a natural person
ASSIGNOR_INTEREST = re.compile(r"ASSIGNMENT OF (THE )?ASSIGNOR", re.I)
# Trademark conveyances that pass the whole mark (the assignor's business goes with it).
TM_ENTIRE_INTEREST = re.compile(
    r"ASSIGNS THE ENTIRE INTEREST|ENTIRE INTEREST AND THE GOODWILL|^ASSIGNMENT\b|"
    r"NUNC PRO TUNC ASSIGNMENT", re.I)  # fmt: skip


class RouteRefused(RuntimeError):
    """The /ui/ file route answered with something other than its JSON link."""


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _kids(el: ET.Element, name: str) -> list[ET.Element]:
    return [c for c in el if _local(c.tag) == name]


def _val(el: ET.Element | None, *path: str) -> str | None:
    for name in path:
        if el is None:
            return None
        el = next((c for c in el if _local(c.tag) == name), None)
    return None if el is None else text("".join(el.itertext()))


def _date(el: ET.Element | None, name: str) -> str | None:
    """A date element given either as text (<date-recorded>20260427</...>) or as a nested
    <date> child (<recorded-date><date>20260427</date></...>)."""
    return _val(el, name, "date") or _val(el, name)


def _day(value: Any) -> date | None:
    s = re.sub(r"\D", "", text(value) or "")
    if len(s) != 8 or s == "00000000":
        return None
    try:
        return date(int(s[:4]), int(s[4:6]), int(s[6:]))
    except ValueError:
        return None


def iter_elements(stream: IO[bytes], tag: str) -> Iterator[ET.Element]:
    """Each complete <tag> element of an XML stream; cleared once the caller moves on."""
    for _, el in ET.iterparse(stream, events=("end",)):  # noqa: S314 - USPTO bulk XML
        if _local(el.tag) == tag:
            yield el
            el.clear()


def xml_streams(source: Path, stack: ExitStack) -> Iterator[IO[bytes]]:
    """The XML members of a zip (or the file itself), opened in turn."""
    if zipfile.is_zipfile(source):
        zf = stack.enter_context(zipfile.ZipFile(source))
        for info in zf.infolist():
            if info.filename.lower().endswith(".xml"):
                yield stack.enter_context(zf.open(info))
    else:
        yield stack.enter_context(source.open("rb"))


# --- trademark case files --------------------------------------------------------------------

TM_OWNER = {"entry-number": "entry_number", "party-type": "party_type",
            "legal-entity-type-code": "legal_entity_type", "entity-statement": "entity_statement",
            "party-name": "owner_name", "address-1": "owner_address_1",
            "address-2": "owner_address_2", "city": "city", "state": "state",
            "country": "country", "postcode": "postcode", "dba-aka-text": "dba_aka",
            "composed-of-statement": "composed_of"}  # fmt: skip


def trademark_case(el: ET.Element) -> dict[str, Any] | None:
    serial = _val(el, "serial-number")
    if serial is None:
        return None
    owners = []
    for group in _kids(el, "case-file-owners"):
        for o in _kids(group, "case-file-owner"):
            row = {k: _val(o, tag) for tag, k in TM_OWNER.items()}
            row["nationality_state"] = _val(o, "nationality", "state")
            row["nationality_country"] = _val(o, "nationality", "country")
            if row["owner_name"]:
                owners.append({k: v for k, v in row.items() if v is not None})
    return {
        "serial_number": serial, "registration_number": _val(el, "registration-number"),
        "transaction_date": _val(el, "transaction-date"),
        "filing_date": _val(el, "case-file-header", "filing-date"),
        "status_code": _val(el, "case-file-header", "status-code"),
        "status_date": _val(el, "case-file-header", "status-date"),
        "mark": _val(el, "case-file-header", "mark-identification"), "owners": owners,
    }  # fmt: skip


def trademark_cases(source: Path, limit: int | None = None) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    with ExitStack() as stack:
        for stream in xml_streams(source, stack):
            for el in iter_elements(stream, "case-file"):
                case = trademark_case(el)
                if case is not None and case["owners"]:
                    out.append(case)
                    if limit is not None and len(out) >= limit:
                        return out
    return out


# --- patent assignments ----------------------------------------------------------------------


def patent_assignment(el: ET.Element) -> dict[str, Any] | None:
    rec = next(iter(_kids(el, "assignment-record")), None)
    reel, frame = _val(rec, "reel-no"), _val(rec, "frame-no")
    if rec is None or reel is None or frame is None:
        return None
    assignors = []
    for group in _kids(el, "patent-assignors"):
        for a in _kids(group, "patent-assignor"):
            if (name := _val(a, "name")) is not None:
                assignors.append(
                    {
                        "name": name,
                        "execution_date": _val(a, "execution-date", "date"),
                        "date_acknowledged": _val(a, "date-acknowledged", "date"),
                    }
                )
    assignees = []
    for group in _kids(el, "patent-assignees"):
        for a in _kids(group, "patent-assignee"):
            if (name := _val(a, "name")) is not None:
                assignees.append({"name": name, "address_1": _val(a, "address-1"),
                                  "address_2": _val(a, "address-2"), "city": _val(a, "city"),
                                  "state": _val(a, "state"),
                                  "country": _val(a, "country-name") or _val(a, "country"),
                                  "postcode": _val(a, "postcode")})  # fmt: skip
    props = []
    for group in _kids(el, "patent-properties"):
        for p in _kids(group, "patent-property"):
            docs = [{"country": _val(d, "country"), "doc_number": _val(d, "doc-number"),
                     "kind": _val(d, "kind"), "date": _val(d, "date")}
                    for d in _kids(p, "document-id")]  # fmt: skip
            props.append({"documents": docs, "title": _val(p, "invention-title")})
    return {
        "reel_no": reel, "frame_no": frame, "recorded_date": _val(rec, "recorded-date", "date"),
        "last_update_date": _val(rec, "last-update-date", "date"),
        "purge_indicator": _val(rec, "purge-indicator"), "page_count": _val(rec, "page-count"),
        "conveyance_text": _val(rec, "conveyance-text"), "assignors": assignors,
        "assignees": assignees, "properties": props,
    }  # fmt: skip


def patent_assignments(source: Path, limit: int | None = None) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    with ExitStack() as stack:
        for stream in xml_streams(source, stack):
            for el in iter_elements(stream, "patent-assignment"):
                rec = patent_assignment(el)
                if rec is not None:
                    out.append(rec)
                    if limit is not None and len(out) >= limit:
                        return out
    return out


# --- trademark assignments -------------------------------------------------------------------

TA_PARTY = {"person-or-organization-name": "name", "address-1": "address_1",
            "address-2": "address_2", "city": "city", "state": "state",
            "country-name": "country", "postcode": "postcode",
            "legal-entity-text": "legal_entity", "nationality": "nationality",
            "composed-of": "composed_of"}  # fmt: skip


def _ta_party(el: ET.Element) -> dict[str, Any] | None:
    row = {k: _val(el, tag) for tag, k in TA_PARTY.items()}
    row["name"] = row["name"] or _val(el, "name")
    row["execution_date"] = _date(el, "execution-date")
    if row["name"] is None:
        return None
    return {k: v for k, v in row.items() if v is not None}


def trademark_assignment(el: ET.Element) -> dict[str, Any] | None:
    rec = next(iter(_kids(el, "assignment")), None)
    reel, frame = _val(rec, "reel-no"), _val(rec, "frame-no")
    if rec is None or reel is None or frame is None:
        return None
    side: dict[str, list[dict[str, Any]]] = {"assignors": [], "assignees": []}
    for group, one in (("assignors", "assignor"), ("assignees", "assignee")):
        for g in _kids(el, group):
            side[group] += [r for a in _kids(g, one) if (r := _ta_party(a)) is not None]
    props = []
    for g in _kids(el, "properties"):
        for pe in _kids(g, "property"):
            prop = {"serial_no": _val(pe, "serial-no"),
                    "registration_no": _val(pe, "registration-no"),
                    "intl_reg_no": _val(pe, "intl-reg-no"),
                    "mark": _val(pe, "trademark-law-treaty-property", "tlt-mark-name")
                    or _val(pe, "tlt-mark-name")}  # fmt: skip
            props.append({k: v for k, v in prop.items() if v is not None})
    return {
        "reel_no": reel, "frame_no": frame, "date_recorded": _date(rec, "date-recorded"),
        "last_update_date": _date(rec, "last-update-date"),
        "purge_indicator": _val(rec, "purge-indicator"), "page_count": _val(rec, "page-count"),
        "conveyance_text": _val(rec, "conveyance-text"), **side, "properties": props,
    }  # fmt: skip


def trademark_assignments(source: Path, limit: int | None = None) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    with ExitStack() as stack:
        for stream in xml_streams(source, stack):
            for el in iter_elements(stream, "assignment-entry"):
                rec = trademark_assignment(el)
                if rec is not None:
                    out.append(rec)
                    if limit is not None and len(out) >= limit:
                        return out
    return out


def split_last_first(name: str) -> dict[str, str | None]:
    """'DOE, JOHN Q.' -> parts; {} for anything else (an organization, one word)."""
    if name.count(",") != 1 or classify(name).party_kind == "org":
        return {}
    last, rest = (text(p) for p in name.split(","))
    given = (rest or "").split()
    if not last or not given:
        return {}
    return {"first_name": given[0], "middle": " ".join(given[1:]) or None, "last_name": last,
            "suffix": None}  # fmt: skip


# --- the Open Data Portal file route ---------------------------------------------------------


def _ctype(value: str) -> str:
    return value.split(";", 1)[0].strip().lower()


def odp_download(client: DownloadClient, product: str, name: str, dest: Path) -> bool:
    """Fetch one daily file through the /ui/ route into `dest`. True when the zip arrived,
    False when the portal says the file does not exist (its HTML page in place of the zip).
    RouteRefused when the /ui/ call itself does not answer with its JSON link."""
    ui = f"{ODP_FILES}/{product}/{name}"
    resp = client.get(ui)
    if resp.status != 200 or _ctype(resp.content_type) != "application/json":
        raise RouteRefused(
            f"{ui}: HTTP {resp.status} ({resp.content_type or 'no type'}, {len(resp.content)} "
            "bytes), not the JSON file link: the route moved or the portal refused this "
            f"client. Save the file by hand into {MANUAL_DIR}/<source_id>/ or pass path=<file>."
        )
    try:
        location = str(json.loads(resp.content)["Location"])
    except (ValueError, KeyError, TypeError) as exc:
        raise RouteRefused(f"{ui}: JSON without a Location link") from exc
    if not location.startswith(SIGNED_PREFIX):
        raise RouteRefused(f"{ui}: unexpected file link {location[:60]!r}")
    got = client.download(location, dest)
    if got.status == 200 and _ctype(got.content_type) in FILE_TYPES and is_zip(dest):
        return True
    dest.unlink(missing_ok=True)
    if got.status in (200, 403, 404) and _ctype(got.content_type) in ("text/html", ""):
        return False  # the portal's HTML page: no such file
    raise RuntimeError(f"{ui}: HTTP {got.status} ({got.content_type}) for the signed file link")


# --- the adapters ----------------------------------------------------------------------------


class _USPTODaily(Adapter):
    adapter_version: ClassVar[str] = "2"
    access_method: ClassVar[str] = "bulk"
    # Polls (config/refresh.yaml, append mode) re-read the last poll_days files: the lake
    # drops rows already stored (equity.lake.drop_known).
    append_polls: ClassVar[bool] = True
    product: ClassVar[str]
    file_re: ClassVar[re.Pattern[str]]
    name_format: ClassVar[str]  # strftime pattern of a day's file name
    summary: ClassVar[str]

    def __init__(
        self, client: DownloadClient | None = None, today: Callable[[], date] | None = None
    ) -> None:
        cfg = source_params(self.source_id)
        self.backfill_days = int(cfg["backfill_days"])
        self.poll_days = int(cfg["poll_days"])
        self.client = client or DownloadClient(min_interval_s=float(cfg["min_interval_s"]),
                                               timeout_s=600.0)  # fmt: skip
        self.today = today or (lambda: datetime.now(UTC).date())

    def source_row(self) -> Mapping[str, Any]:
        return {
            "source_id": self.source_id,
            "kind": "sos",  # nearest kind: a registry of names, owners and addresses
            "jurisdiction": "US",
            "access_method": "bulk",
            "base_url": f"{ODP}/{self.product}",
            "terms_url": TERMS_URL,
            "terms_summary": f"{self.summary} {TERMS_QUOTE} {OWNER_DECISION}",
            "terms_checked_on": CHECKED_ON,
            # data.uspto.gov/robots.txt answers with the portal's HTML page: no rules.
            "robots_checked_on": CHECKED_ON,
            "cost_model": "free",
        }

    @classmethod
    def drop_dir(cls) -> Path:
        return MANUAL_DIR / cls.source_id

    @classmethod
    def file_for(cls, day: date) -> str:
        return day.strftime(cls.name_format)

    def files(self) -> dict[str, Path]:
        """Files saved by hand in the drop folder."""
        drop = self.drop_dir()
        found = [f for f in drop.iterdir() if self.file_re.fullmatch(f.name)] if drop.is_dir() \
            else []  # fmt: skip
        return {f.name: f for f in sorted(found)}

    @staticmethod
    def days(end: date, n: int) -> list[date]:
        """The n days before `end` (the newest file is the previous day's), oldest first."""
        return [end - timedelta(days=k) for k in range(n, 0, -1)]

    def partitions(self) -> Iterator[dict[str, str]]:
        names = dict.fromkeys(self.file_for(d) for d in self.days(self.today(), self.backfill_days))
        names.update(dict.fromkeys(self.files()))
        for name in sorted(names):
            yield {"file": name}

    def obtain(self, name: str) -> tuple[Path | None, datetime | None]:
        """(the zip, when it was saved): the drop folder first, then the download cache, else
        a download. (None, None) when the portal has no such file."""
        path = self.files().get(name)
        if path is None:
            path = WORK_DIR / self.source_id / name
            if not is_zip(path) and not odp_download(self.client, self.product, name, path):
                return None, None
        return path, datetime.fromtimestamp(int(path.stat().st_mtime), UTC)

    def read(self, source: Path, limit: int | None) -> list[dict[str, Any]]:
        raise NotImplementedError

    def fetch(self, request: FetchRequest) -> Fetched:
        """params: file (a daily file name), path (a local file), or poll (an ISO time: the
        poll_days files before it); limit (fixtures)."""
        p = request.params
        limit = int(p["limit"]) if "limit" in p else None
        if p.get("path"):
            names = [Path(p["path"]).name]
            label = f"file={names[0]}"
        elif "poll" in p:
            day = datetime.fromisoformat(p["poll"]).astimezone(UTC).date()
            names, label = [self.file_for(d) for d in self.days(day, self.poll_days)], \
                f"poll={p['poll']}"  # fmt: skip
        else:
            names, label = [p["file"]], f"file={p['file']}"
            if not self.file_re.fullmatch(p["file"]):
                raise ValueError(f"{p['file']!r} is not a {self.product} daily file name")
        records: list[dict[str, Any]] = []
        got: list[str] = []
        missing: list[str] = []
        times: list[datetime] = []
        for name in names:
            path: Path | None
            at: datetime | None
            if p.get("path"):
                local = Path(p["path"])
                path, at = local, datetime.fromtimestamp(int(local.stat().st_mtime), UTC)
            else:
                path, at = self.obtain(name)
            if path is None or at is None:
                missing.append(name)
                continue
            got.append(name)
            times.append(at)
            records += self.read(path, None if limit is None else limit - len(records))
            if limit is not None and len(records) >= limit:
                break
        url = f"{ODP}/{self.product}#{label}"
        at = max(times) if times else datetime.now(UTC).replace(microsecond=0)
        body = {"files": got, "missing": missing, "url": url, "records": records}
        return Fetched(self.source_id, url, at, 200 if got else 404, canonical_json(body),
                       "application/json")  # fmt: skip

    def health(self) -> HealthReport:
        """The newest daily file the portal serves among the last 7 days (a small zip,
        fetched once and cached)."""
        try:
            for day in reversed(self.days(self.today(), 7)):
                path, _ = self.obtain(self.file_for(day))
                if path is not None:
                    n = len(self.read(path, None))
                    return HealthReport(self.source_id, True, datetime.now(UTC),
                                        f"{path.name}: {n} records", rows=n)  # fmt: skip
        except (RuntimeError, OSError) as exc:
            return HealthReport(self.source_id, False, datetime.now(UTC), str(exc))
        return HealthReport(self.source_id, False, datetime.now(UTC),
                            f"no {self.product} file in the last 7 days")  # fmt: skip

    def records(self, fetched: Fetched) -> list[dict[str, Any]]:
        return sorted(json.loads(fetched.content).get("records") or [], key=canonical_json)


class USPTOTrademarkOwners(_USPTODaily):
    source_id: ClassVar[str] = "us.uspto.trademark_owners"
    product: ClassVar[str] = "TRTDXFAP"
    file_re: ClassVar[re.Pattern[str]] = re.compile(r"apc\d{6}(-\d+)?\.(zip|xml)", re.I)
    name_format: ClassVar[str] = "apc%y%m%d.zip"
    pii_fields: ClassVar[tuple[str, ...]] = ("owner_name", "owner_address_1", "owner_address_2",
                                             "dba_aka", "composed_of")  # fmt: skip
    summary: ClassVar[str] = (
        "USPTO Trademark Full Text XML, daily applications (ODP TRTDXFAP, apcYYMMDD.zip); "
        "U.S. government data, free, no key or login through the /ui/ file route."
    )

    def read(self, source: Path, limit: int | None) -> list[dict[str, Any]]:
        return trademark_cases(source, limit)

    @classmethod
    def scrub_fixture(cls, content: bytes) -> bytes:
        return scrub_json(content, ("owner_name", "dba_aka", "composed_of"),
                          ("owner_address_1", "owner_address_2"))  # fmt: skip

    def normalize(self, fetched: Fetched) -> Iterator[NormalizedRow]:
        observed = fetched.retrieved_at.astimezone(UTC).date()
        seen: set[str] = set()
        for case in self.records(fetched):
            serial = text(case.get("serial_number"))
            owners = case.get("owners") or []
            if serial is None or serial in seen or not owners:
                continue
            seen.add(serial)
            st = next((text(o.get("state")) for o in owners if text(o.get("state"))), None)
            ctx = RecordContext(fetched, jurisdiction(st), serial, "trademark_case", case)
            yield ctx.source_record()
            filed = _day(case.get("filing_date"))
            valid_from = filed if filed is not None and filed <= observed else observed
            for o in sorted(owners, key=canonical_json):
                name = text(o.get("owner_name"))
                if name is None:
                    continue
                addr = address(" ".join(p for p in (text(o.get("owner_address_1")),
                                                    text(o.get("owner_address_2"))) if p),
                               o.get("city"), o.get("state"), o.get("postcode"))  # fmt: skip
                ptype = text(o.get("party_type")) or "00"
                entry = text(o.get("entry_number")) or "00"
                sos_id = f"USPTO-TM:{serial}:{ptype}-{entry}"
                individual = text(o.get("legal_entity_type")) == INDIVIDUAL
                if not individual:
                    yield from emit_business(ctx, source_id=self.source_id, sos_id=sos_id,
                                             name=name, valid_from=valid_from,
                                             principal=addr)  # fmt: skip
                    continue
                me = Holder("other", "trademark owner (individual)", name, addr, person=True)
                dba = text(o.get("dba_aka"))
                if dba:
                    dba_name = re.sub(r"^(DBA|D/B/A|AKA|A/K/A|TA|T/A)\b\.?\s*", "", dba,
                                      flags=re.I) or dba  # fmt: skip
                    yield from emit_business(ctx, source_id=self.source_id, sos_id=sos_id,
                                             name=dba_name, valid_from=valid_from,
                                             principal=addr, holders=[me])  # fmt: skip
                    continue
                if addr is not None:
                    yield NormalizedRow("address", addr)
                yield holder_party(ctx, self.source_id, f"{serial}:{ptype}-{entry}", me)[1]


class USPTOPatentAssignments(_USPTODaily):
    source_id: ClassVar[str] = "us.uspto.patent_assignments"
    product: ClassVar[str] = "PASDL"
    file_re: ClassVar[re.Pattern[str]] = re.compile(r"ad\d{8}(-\d+)?\.(zip|xml)", re.I)
    name_format: ClassVar[str] = "ad%Y%m%d.zip"
    pii_fields: ClassVar[tuple[str, ...]] = ("name", "address_1", "address_2")
    summary: ClassVar[str] = (
        "USPTO Patent Assignment XML, daily (ODP PASDL, adYYYYMMDD.zip); U.S. government "
        "data, free, no key or login through the /ui/ file route."
    )

    def read(self, source: Path, limit: int | None) -> list[dict[str, Any]]:
        return patent_assignments(source, limit)

    @classmethod
    def scrub_fixture(cls, content: bytes) -> bytes:
        return scrub_json(content, ("name",), ("address_1", "address_2"))

    def normalize(self, fetched: Fetched) -> Iterator[NormalizedRow]:
        observed = fetched.retrieved_at.astimezone(UTC).date()
        seen: set[str] = set()
        for rec in self.records(fetched):
            reel, frame = text(rec.get("reel_no")), text(rec.get("frame_no"))
            if reel is None or frame is None:
                continue
            key = f"{reel.zfill(6)}-{frame.zfill(4)}"
            if key in seen or (text(rec.get("purge_indicator")) or "N").upper() == "Y":
                continue
            seen.add(key)
            assignees = rec.get("assignees") or []
            st = next((text(a.get("state")) for a in assignees if text(a.get("state"))), None)
            ctx = RecordContext(fetched, jurisdiction(st), key, "patent_assignment", rec)
            yield ctx.source_record()
            recorded = _day(rec.get("recorded_date"))
            valid_from = recorded if recorded is not None and recorded <= observed else observed
            conveyance = text(rec.get("conveyance_text")) or ""
            tie = bool(ASSIGNOR_INTEREST.search(conveyance))
            assignors = []
            for a in rec.get("assignors") or []:
                if (name := text(a.get("name"))) is not None:
                    parts = split_last_first(name)
                    assignors.append(Holder("other", "patent assignor", name, None,
                                            person=bool(parts), parts=parts))  # fmt: skip
            orgs = 0
            for n, a in enumerate(assignees, 1):
                name = text(a.get("name"))
                if name is None:
                    continue
                addr = address(" ".join(p for p in (text(a.get("address_1")),
                                                    text(a.get("address_2"))) if p),
                               a.get("city"), a.get("state"), a.get("postcode"))  # fmt: skip
                if classify(name).party_kind == "org":
                    orgs += 1
                    yield from emit_business(ctx, source_id=self.source_id,
                                             sos_id=f"USPTO-PA:{key}:{n}", name=name,
                                             valid_from=valid_from, principal=addr,
                                             holders=assignors if tie else ())  # fmt: skip
                    continue
                parts = split_last_first(name)
                h = Holder("other", "patent assignee", name, addr, person=bool(parts),
                           parts=parts)  # fmt: skip
                if addr is not None:
                    yield NormalizedRow("address", addr)
                yield holder_party(ctx, self.source_id, key, h)[1]
            if not (tie and orgs):
                for h in assignors:
                    yield holder_party(ctx, self.source_id, key, h)[1]


class USPTOTrademarkAssignments(_USPTODaily):
    source_id: ClassVar[str] = "us.uspto.trademark_assignments"
    product: ClassVar[str] = "TRTDXFAG"
    file_re: ClassVar[re.Pattern[str]] = re.compile(r"asb\d{6}(-\d+)?\.(zip|xml)", re.I)
    name_format: ClassVar[str] = "asb%y%m%d.zip"
    pii_fields: ClassVar[tuple[str, ...]] = ("name", "address_1", "address_2", "composed_of")
    summary: ClassVar[str] = (
        "USPTO Trademark Assignment XML, daily (ODP TRTDXFAG, asbYYMMDD.zip, Trademark "
        "Assignments DTD v0.4); U.S. government data, free, no key or login through the /ui/ "
        "file route."
    )

    def read(self, source: Path, limit: int | None) -> list[dict[str, Any]]:
        return trademark_assignments(source, limit)

    @classmethod
    def scrub_fixture(cls, content: bytes) -> bytes:
        return scrub_json(content, ("name", "composed_of"), ("address_1", "address_2"))

    def normalize(self, fetched: Fetched) -> Iterator[NormalizedRow]:
        observed = fetched.retrieved_at.astimezone(UTC).date()
        seen: set[str] = set()
        for rec in self.records(fetched):
            reel, frame = text(rec.get("reel_no")), text(rec.get("frame_no"))
            if reel is None or frame is None:
                continue
            key = f"TA:{reel.zfill(6)}-{frame.zfill(4)}"
            if key in seen or (text(rec.get("purge_indicator")) or "N").upper() == "Y":
                continue
            seen.add(key)
            assignees = rec.get("assignees") or []
            st = next((text(a.get("state")) for a in assignees if text(a.get("state"))), None)
            ctx = RecordContext(fetched, jurisdiction(st), key, "trademark_assignment", rec)
            yield ctx.source_record()
            recorded = _day(rec.get("date_recorded"))
            valid_from = recorded if recorded is not None and recorded <= observed else observed
            tie = bool(TM_ENTIRE_INTEREST.search(text(rec.get("conveyance_text")) or ""))
            assignors = []
            for a in rec.get("assignors") or []:
                if (name := text(a.get("name"))) is not None:
                    person = (text(a.get("legal_entity")) or "").upper() == "INDIVIDUAL"
                    parts = split_last_first(name) if person else {}
                    assignors.append(Holder("other", "trademark assignor", name, None,
                                            person=person, parts=parts))  # fmt: skip
            orgs = 0
            for n, a in enumerate(assignees, 1):
                name = text(a.get("name"))
                if name is None:
                    continue
                addr = address(" ".join(p for p in (text(a.get("address_1")),
                                                    text(a.get("address_2"))) if p),
                               a.get("city"), a.get("state"), a.get("postcode"))  # fmt: skip
                person = (text(a.get("legal_entity")) or "").upper() == "INDIVIDUAL"
                # legal-entity-text names the form (CORPORATION, LIMITED LIABILITY COMPANY...);
                # without it, the name decides.
                if not person and (text(a.get("legal_entity"))
                                   or classify(name).party_kind == "org"):  # fmt: skip
                    orgs += 1
                    yield from emit_business(ctx, source_id=self.source_id,
                                             sos_id=f"USPTO-TA:{key[3:]}:{n}", name=name,
                                             valid_from=valid_from, principal=addr,
                                             holders=assignors if tie else ())  # fmt: skip
                    continue
                h = Holder("other", "trademark assignee", name, addr, person=person,
                           parts=split_last_first(name) if person else {})  # fmt: skip
                if addr is not None:
                    yield NormalizedRow("address", addr)
                yield holder_party(ctx, self.source_id, key, h)[1]
            if not (tie and orgs):
                for h in assignors:
                    yield holder_party(ctx, self.source_id, key, h)[1]
