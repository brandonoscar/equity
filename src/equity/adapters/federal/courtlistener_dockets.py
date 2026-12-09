"""Full party names for federal civil money judgments, from CourtListener's docket bulk file.

The FJC Integrated Database (fjc_idb.py, fjc_idb_direct.py) names only the first plaintiff
and defendant, cut at about 30 characters ("STEINER BROTHER PROPERT"), which defeats a match
on a company's name. CourtListener's quarterly docket file (config/courts_federal/
us.courtlistener.dockets.yaml) has the case name of every docket it holds from PACER
("Steiner Brother Properties LLC"), the court, the docket number and its IDB-style core.

Kept: civil dockets whose court + office + docket core is the docket of a kept FJC money
judgment (`judgment_keys`), and whose record has an origin other than the IDB (an IDB-only
docket's name is built from the same cut names). Each becomes one court_case with the same
court_id and case_number_norm as the FJC record's, and a plaintiff and a defendant party from
the case name, split once at the first " v. " (deterministic; nothing else is inferred). No
judgment is emitted: equity.matching.resolve joins these defendants to the FJC judgment of the
same docket (DOCKET_NAME_SOURCES).

The 5 GB bz2 snapshot is read in byte ranges and decompressed as it arrives (`stream_lines`);
one pass writes the kept rows, split by docket year, to a small local extract, as the IDB
adapter does, and each partition reads its year from there.
"""

from __future__ import annotations

import bz2
import csv
import io
import json
import re
import shutil
from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass
from datetime import date, datetime
from functools import cache
from pathlib import Path
from typing import IO, Any, ClassVar

from equity.adapters.base import Adapter, Fetched, FetchRequest, HealthReport, NormalizedRow
from equity.adapters.federal.fjc_idb import (
    FJCCivilJudgments,
    iso_date,
    kept,
    list_bucket,
    strip_et_al,
)
from equity.adapters.federal.fjc_idb import load_config as load_idb_config
from equity.adapters.http import RangeClient
from equity.adapters.rows import RecordContext, canonical_json
from equity.config import CONFIG_DIR
from equity.matching.orgs import classify, clean
from equity.schema.ids import stable_id

CONFIG = "courts_federal/us.courtlistener.dockets.yaml"
SNAPSHOT = re.compile(r"/dockets-(\d{4})-(\d{2})-(\d{2})\.csv\.bz2$")
# District-court docket numbers: office:yy-type-number, optionally judges' initials after.
_DOCKET = re.compile(r"^(\d+):(\d{2})-([A-Za-z]+)-(\d+)")
_VS = re.compile(r"\s+vs?\.?\s+", re.IGNORECASE)
_NOS = re.compile(r"^(\d{3})\b")
_PIECE = 1 << 20  # compressed bytes handed to the decompressor at a time


@dataclass(frozen=True)
class DocketsConfig:
    source_id: str
    bucket: str
    prefix: str
    first_year: int
    case_types: frozenset[str]
    idb_source_bit: int
    chunk_bytes: int
    terms: Mapping[str, Any]


@cache
def load_config() -> DocketsConfig:
    import yaml

    d = yaml.safe_load((CONFIG_DIR / CONFIG).read_text(encoding="utf-8"))
    return DocketsConfig(
        source_id=d["source_id"],
        bucket=d["bucket"],
        prefix=d["prefix"],
        first_year=int(d["first_year"]),
        case_types=frozenset(str(c).lower() for c in d["case_types"]),
        idb_source_bit=int(d["idb_source_bit"]),
        chunk_bytes=int(d["chunk_bytes"]),
        terms=dict(d["terms"]),
    )


def snapshot_date(key: str) -> date:
    m = SNAPSHOT.search("/" + key)
    if m is None:
        raise ValueError(f"not a dockets snapshot key: {key!r}")
    return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))


def parse_docket(row: Mapping[str, str]) -> tuple[str, str, str, str] | None:
    """(office, two-digit year, case type, docket core) of a district-court docket number.

    '5:94-cv-00102' -> ('5', '94', 'cv', '9400102'). The core is CourtListener's
    docket_number_core when given (it is the IDB's DOCKET), else yy + the number padded to 5."""
    m = _DOCKET.match((row.get("docket_number") or "").strip())
    if m is None:
        return None
    office, yy, ctype, number = m.groups()
    core = (row.get("docket_number_core") or "").strip() or f"{yy}{number[-5:].zfill(5)}"
    return office, yy, ctype.lower(), core


def docket_key(row: Mapping[str, str]) -> str | None:
    """us.<court>:<office>:<core>: the FJC records' court_id + case_number_norm."""
    parsed = parse_docket(row)
    court = (row.get("court_id") or "").strip().lower()
    if parsed is None or not court:
        return None
    return f"us.{court}:{parsed[0]}:{parsed[3]}"


def docket_year(yy: str, snapshot: date) -> int:
    """Two-digit docket year -> four digits: after the snapshot's year it is 19xx."""
    n = int(yy)
    return 2000 + n if n <= snapshot.year % 100 else 1900 + n


def has_own_names(row: Mapping[str, str], cfg: DocketsConfig) -> bool:
    """The record has an origin other than the IDB (PACER/RECAP, a scraper, ...)."""
    text = (row.get("source") or "").strip()
    return text.isdigit() and int(text) & ~cfg.idb_source_bit != 0


def split_caption(caption: str) -> tuple[str, str] | None:
    """'Acme Co. v. John Doe, et al.' -> ('Acme Co.', 'John Doe, et al.'): one split at the
    first ' v. ' (or ' vs. '); None for a caption with no such divider ('In re Doe')."""
    sides = _VS.split(" ".join(caption.split()), maxsplit=1)
    if len(sides) != 2 or not sides[0].strip(" ,") or not sides[1].strip(" ,"):
        return None
    return sides[0].strip(" ,"), sides[1].strip(" ,")


def nature_code(text: str | None) -> str | None:
    """'350 Motor vehicle personal injury' -> '350' (the IDB's code); other text as given."""
    t = " ".join((text or "").split())
    m = _NOS.match(t)
    return m.group(1) if m else (t or None)


def stream_lines(client: RangeClient, url: str, size: int, chunk: int) -> Iterator[str]:
    """Text lines (with their newline) of a bz2 file fetched in byte ranges, decompressed as
    they arrive. Handles files made of several bz2 streams (parallel compressors)."""
    dec = bz2.BZ2Decompressor()
    rest = b""
    for first in range(0, size, chunk):
        last = min(first + chunk, size) - 1
        resp = client.get_range(url, first, last)
        if resp.status not in (200, 206) or len(resp.content) != last - first + 1:
            raise ValueError(f"{url} bytes {first}-{last}: status {resp.status}, "
                             f"{len(resp.content)} bytes")  # fmt: skip
        for at in range(0, len(resp.content), _PIECE):  # small pieces: bounded memory
            data = resp.content[at : at + _PIECE]
            while data:
                if dec.eof:
                    dec = bz2.BZ2Decompressor()
                out = dec.decompress(data)
                data = dec.unused_data if dec.eof else b""
                if not out:
                    continue
                lines = (rest + out).split(b"\n")
                rest = lines.pop()
                for line in lines:
                    yield line.decode("utf-8", errors="replace") + "\n"
    if rest:
        yield rest.decode("utf-8", errors="replace")


def read_rows(lines: Iterable[str]) -> Iterator[dict[str, str] | None]:
    """Rows of a CourtListener bulk CSV as dicts; None for a row with the wrong field count."""
    csv.field_size_limit(1 << 30)
    reader = csv.reader(lines, escapechar="\\", doublequote=False)
    header = next(reader)
    for rec in reader:
        yield dict(zip(header, rec, strict=True)) if len(rec) == len(header) else None


def idb_judgment_keys(client: RangeClient) -> tuple[str, frozenset[str]]:
    """Docket keys of the kept money judgments in the latest IDB snapshot on the bucket."""
    idb = FJCCivilJudgments(client)
    key, size = idb.latest()
    resp = client.get(idb.config.bucket + key)
    if resp.status != 200 or len(resp.content) != size:
        raise ValueError(f"{key}: status {resp.status}, {len(resp.content)} of {size} bytes")
    cfg = load_idb_config()
    keys: set[str] = set()
    with bz2.open(io.BytesIO(resp.content), "rt", encoding="utf-8", errors="replace",
                  newline="") as fh:  # fmt: skip
        for row in read_rows(fh):
            if row is None or kept(row, cfg) is None:
                continue
            district = (row.get("district_id") or "").strip().lower()
            docket = (row.get("docket_number") or "").strip()
            if district and docket:
                keys.add(f"us.{district}:{(row.get('office') or '').strip() or '-'}:{docket}")
    return f"us.fjc.idb.civil_judgments:{Path(key).name}", frozenset(keys)


def direct_judgment_keys() -> tuple[str, frozenset[str]] | None:
    """Docket keys of the FJC's own cumulative file, when its manual copy is present."""
    from equity.adapters.federal.fjc_idb_direct import FJCDirectCivilJudgments

    direct = FJCDirectCivilJudgments()
    if not direct.manual_path.exists():
        return None
    stem, keys = direct.kept_keys()  # us.<court>:<office>:<docket>:<filed>
    return f"us.fjc.idb.direct.civil_judgments:{stem}", frozenset(k.rsplit(":", 1)[0] for k in keys)


class CourtListenerDockets(Adapter):
    source_id: ClassVar[str] = "us.courtlistener.dockets"
    adapter_version: ClassVar[str] = "1"
    access_method: ClassVar[str] = "bulk"
    pii_fields: ClassVar[tuple[str, ...]] = (
        "case_name", "case_name_short", "case_name_full", "slug",
    )  # fmt: skip
    cache_dir: ClassVar[Path] = Path("data") / "work" / "us_courtlistener_dockets"

    def __init__(
        self,
        client: RangeClient | None = None,
        judgment_keys: Callable[[], tuple[str, frozenset[str]]] | None = None,
    ) -> None:
        """judgment_keys: (name, docket keys) of the FJC money judgments whose dockets are kept
        (default: the latest IDB snapshot, plus the FJC's own file when present)."""
        self.config = load_config()
        self.client = client or RangeClient(min_interval_s=1.0, timeout_s=600.0)
        self.judgment_keys = judgment_keys or self._default_keys

    def _default_keys(self) -> tuple[str, frozenset[str]]:
        names, keys = idb_judgment_keys(self.client)
        direct = direct_judgment_keys()
        if direct is not None:
            names, keys = f"{names}+{direct[0]}", keys | direct[1]
        return names, keys

    def source_row(self) -> Mapping[str, Any]:
        t = self.config.terms
        return {
            "source_id": self.source_id,
            "kind": "court",
            "jurisdiction": "us",
            "access_method": "bulk",
            "base_url": self.config.bucket + self.config.prefix,
            "terms_url": t["url"],
            "terms_summary": t["summary"],
            "terms_checked_on": t["checked_on"],
            "robots_checked_on": t["robots_checked_on"],
            "cost_model": t["cost_model"],
        }

    # -- the bucket ---------------------------------------------------------------------
    def snapshots(self) -> list[tuple[str, int]]:
        """(key, size) of every dockets snapshot in the bucket, oldest first."""
        found: list[tuple[str, int]] = []
        token: str | None = None
        while True:
            params = {"list-type": "2", "prefix": self.config.prefix}
            if token:
                params["continuation-token"] = token
            resp = self.client.get(self.config.bucket, params)
            if resp.status != 200:
                raise ValueError(f"S3 listing: HTTP {resp.status}")
            xml = resp.content.decode("utf-8")
            found += [(k, s) for k, s in list_bucket(xml) if SNAPSHOT.search("/" + k)]
            nxt = re.search(r"<NextContinuationToken>([^<]+)</NextContinuationToken>", xml)
            if not nxt:
                return sorted(found, key=lambda ks: (snapshot_date(ks[0]), ks[0]))
            token = nxt.group(1)

    def latest(self) -> tuple[str, int]:
        snaps = [s for s in self.snapshots() if s[1] > 0]
        if not snaps:
            raise ValueError("no dockets snapshot in the bucket")
        return snaps[-1]

    def partitions(self) -> Iterator[dict[str, str]]:
        key, size = self.latest()
        for year in range(self.config.first_year, snapshot_date(key).year + 1):
            yield {"key": key, "size": str(size), "year": str(year)}

    # -- the local extract --------------------------------------------------------------
    def _extract_dir(self, key: str) -> Path:
        return self.cache_dir / Path(key).name.removesuffix(".csv.bz2")

    def extract(self, key: str, size: int) -> Path:
        """One streamed pass over the snapshot: kept dockets to <year>.jsonl files."""
        out = self._extract_dir(key)
        if (out / "_manifest.json").exists():
            return out
        cfg, snap = self.config, snapshot_date(key)
        keys_name, keys = self.judgment_keys()
        retrieved_at = self.client.now()
        tmp = out.with_name(out.name + ".part")
        shutil.rmtree(tmp, ignore_errors=True)
        tmp.mkdir(parents=True)
        files: dict[int, IO[str]] = {}
        matched: set[str] = set()
        counts = {"rows": 0, "bad_rows": 0, "case_type": 0, "joined": 0, "idb_only": 0,
                  "kept": 0}  # fmt: skip
        lines = stream_lines(self.client, cfg.bucket + key, size, cfg.chunk_bytes)
        try:
            for row in read_rows(lines):
                counts["rows"] += 1
                if row is None:
                    counts["bad_rows"] += 1
                    continue
                parsed = parse_docket(row)
                if parsed is None or parsed[2] not in cfg.case_types:
                    continue
                counts["case_type"] += 1
                dk = docket_key(row)
                if dk is None or dk not in keys:
                    continue
                counts["joined"] += 1
                if not has_own_names(row, cfg):
                    counts["idb_only"] += 1
                    continue
                matched.add(dk)
                year = max(docket_year(parsed[1], snap), cfg.first_year)
                if year not in files:
                    files[year] = (tmp / f"{year}.jsonl").open("w", encoding="utf-8")
                files[year].write(canonical_json(row).decode("utf-8") + "\n")
                counts["kept"] += 1
        finally:
            for f in files.values():
                f.close()
        manifest = {"key": key, "size": size, "retrieved_at": retrieved_at.isoformat(),
                    "judgment_keys": keys_name, "judgment_keys_total": len(keys),
                    "judgment_keys_matched": len(matched), **counts}  # fmt: skip
        (tmp / "_manifest.json").write_text(json.dumps(manifest, sort_keys=True))
        shutil.rmtree(out, ignore_errors=True)
        tmp.replace(out)
        return out

    # -- fetching -----------------------------------------------------------------------
    def fetch(self, request: FetchRequest) -> Fetched:
        """params: key and year (from partitions); size (else looked up); limit (fixtures)."""
        p = request.params
        key, year = p["key"], int(p["year"])
        size = int(p["size"]) if "size" in p else dict(self.snapshots())[key]
        out = self.extract(key, size)
        manifest = json.loads((out / "_manifest.json").read_text())
        path = out / f"{year}.jsonl"
        lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
        if "limit" in p:
            lines = lines[: int(p["limit"])]
        rows = [json.loads(line) for line in lines]
        if year >= snapshot_date(key).year and "limit" not in p:
            shutil.rmtree(out, ignore_errors=True)  # the last partition: free the disk
        body = canonical_json({"key": key, "year": year, "rows": rows,
                               "judgment_keys": manifest.get("judgment_keys")})  # fmt: skip
        url = f"{self.config.bucket}{key}#docket_year={year}"
        at = datetime.fromisoformat(manifest["retrieved_at"])
        return Fetched(self.source_id, url, at, 200, body, "application/json")

    def health(self) -> HealthReport:
        """Live: the bucket still lists a dockets snapshot."""
        try:
            key, size = self.latest()
        except (ValueError, OSError) as exc:
            return HealthReport(self.source_id, False, self.client.now(), repr(exc))
        return HealthReport(self.source_id, True, self.client.now(), f"{key} ({size} bytes)",
                            (Path(key).name,))  # fmt: skip

    # -- normalizing --------------------------------------------------------------------
    def normalize(self, fetched: Fetched) -> Iterator[NormalizedRow]:
        cfg = self.config
        rows: list[dict[str, str]] = json.loads(fetched.content)["rows"]
        for r in sorted(rows, key=lambda r: (len(r.get("id", "")), r.get("id", ""))):
            ident = (r.get("id") or "").strip()
            court = (r.get("court_id") or "").strip().lower()
            parsed = parse_docket(r)
            if not (ident and court) or parsed is None or parsed[2] not in cfg.case_types:
                continue
            if not has_own_names(r, cfg):
                continue
            office, _, _, core = parsed
            uid = f"courtlistener:{ident}"
            ctx = RecordContext(fetched, court, ident, "courtlistener_docket", r)
            yield ctx.source_record()
            filed = iso_date(r.get("date_filed"))
            closed = iso_date(r.get("date_terminated"))
            yield ctx.fact(
                "court_case", case_uid=uid, court_id=f"us.{court}",
                case_number_raw=(r.get("docket_number") or "").strip(),
                case_number_norm=f"{office}:{core}", case_type="civil",
                nature_of_suit=nature_code(r.get("nature_of_suit")), filed_on=filed,
                closed_on=closed if closed is not None and (filed is None or closed >= filed)
                else None, status=None,
            )  # fmt: skip
            sides = split_caption(r.get("case_name") or "") or split_caption(
                r.get("case_name_full") or ""
            )
            if sides is None:
                continue
            for role, raw in zip(("plaintiff", "defendant"), sides, strict=True):
                yield from self._party(ctx, uid, role, raw)

    def _party(self, ctx: RecordContext, uid: str, role: str, raw: str) -> Iterator[NormalizedRow]:
        name = strip_et_al(raw) or raw
        nc = classify(name)
        party_id = stable_id(self.source_id, uid, role, clean(name))
        yield ctx.fact(
            "party", party_id=party_id, raw_name=raw, party_kind=nc.party_kind,
            org_form=nc.org_form, org_name_norm=nc.org_name_norm, address_id=None,
        )  # fmt: skip
        yield ctx.fact("case_party", case_uid=uid, party_id=party_id, role=role)
