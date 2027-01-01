"""Texas appraisal district (CAD) roll exports: shared reading, slicing and normalization.

Texas appraisal districts publish their whole appraisal roll as free bulk files (Tax Code
25.19 makes the roll public). Each county adapter (tx.dallas.cad_roll, tx.travis.cad_roll,
tx.harris.cad_roll) reads the members it needs out of its district's zip and writes them,
already parsed, into a small DuckDB cache (data/work/tx_cad/<source_id>.duckdb). Partitions
are fixed slices of the roll's accounts in key order: slice 0 rebuilds the cache, every slice
reads its share of the accounts, and the last slice deletes the cache (as tx.statewide.parcels
does with its county zips). Whole members are never held in memory: a district that answers
Range requests is read member by member through the zip's central directory, in chunks.

Each account becomes, in the shared form below (`roll row`):
  parcel             '<county fips5>-<CAD account>', the key tx.statewide.parcels (StratMap
                     PROP_ID) and the county's other sources use; state class as land use
  address            the situs and the owner's mailing address
  party, owner_snapshot  one per owner name
  parcel_assessment  the roll year's land, improvement, market and assessed values and the
                     homestead flag read from the district's own exemption codes
  instrument (DEED)  the deed of record the district lists (instrument number or volume and
                     page, deed date), with no parties and no price, linked to the parcel: the
                     form of tx.williamson.cad_last_transfer

Owners whose name and address the district withholds under Tax Code 25.025 (peace officers,
judges, victims of family violence and others who ask) are an unknown owner: the parcel, its
situs, values and deeds are kept, but no party, owner_snapshot or mailing address is emitted,
so a withheld account is a nameless lot, never a name that cannot match.
"""

from __future__ import annotations

import csv
import json
import re
import struct
import zlib
from abc import abstractmethod
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, ClassVar

import duckdb

from equity.adapters.base import Adapter, Fetched, FetchRequest, NormalizedRow
from equity.adapters.http import RangeClient
from equity.adapters.rows import RecordContext, canonical_json
from equity.adapters.state_parcels import normalized_address
from equity.matching.orgs import classify, clean
from equity.schema.ids import stable_id

CACHE_DIR = Path("data") / "work" / "tx_cad"
CHUNK = 32 << 20  # bytes per Range request when a member is streamed
PIECE = 4 << 20  # bytes inflated at a time: a padded fixed-width member grows 50 times or more

BATCH = 4_000  # accounts read from the cache at a time
TAIL = 1 << 20  # bytes read from a zip's end for its central directory
LISTED_TAIL = 1 << 16  # the same for a zip of a few members whose size is known

# -- zip members over HTTP Range ----------------------------------------------------------


@dataclass(frozen=True)
class Member:
    name: str
    method: int  # 0 stored, 8 deflate
    compressed: int
    size: int
    offset: int  # of the local file header
    crc: int


def central_directory(tail: bytes) -> list[Member]:
    """Members from the last bytes of a zip (zip64 aware). Offsets are absolute: the central
    directory ends where the zip64 end record (or the end record) begins."""
    eocd = tail.rfind(b"PK\x05\x06")
    if eocd == -1:
        raise ValueError("no end of central directory record in the zip's tail")
    count, cd_size, cd_off = struct.unpack("<HII", tail[eocd + 10 : eocd + 20])
    end = eocd
    z64 = tail.rfind(b"PK\x06\x06", 0, eocd)
    if z64 != -1 and (cd_off == 0xFFFFFFFF or cd_size == 0xFFFFFFFF or count == 0xFFFF):
        cd_size, cd_off = struct.unpack("<QQ", tail[z64 + 40 : z64 + 56])
        end = z64
    start = end - cd_size
    if start < 0:
        raise ValueError("central directory larger than the bytes read")
    cd, p, out = tail[start:end], 0, []
    while p + 46 <= len(cd) and cd[p : p + 4] == b"PK\x01\x02":
        method, = struct.unpack("<H", cd[p + 10 : p + 12])  # fmt: skip
        crc, csize, usize = struct.unpack("<III", cd[p + 16 : p + 28])
        nlen, elen, clen = struct.unpack("<HHH", cd[p + 28 : p + 34])
        off, = struct.unpack("<I", cd[p + 42 : p + 46])  # fmt: skip
        name = cd[p + 46 : p + 46 + nlen].decode("cp437")
        extra, q = cd[p + 46 + nlen : p + 46 + nlen + elen], 0
        while q + 4 <= len(extra):
            hid, hlen = struct.unpack("<HH", extra[q : q + 4])
            if hid == 1:  # zip64 extended information: only the fields that overflowed
                vals = list(struct.unpack(f"<{hlen // 8}Q", extra[q + 4 : q + 4 + hlen // 8 * 8]))
                if usize == 0xFFFFFFFF and vals:
                    usize = vals.pop(0)
                if csize == 0xFFFFFFFF and vals:
                    csize = vals.pop(0)
                if off == 0xFFFFFFFF and vals:
                    off = vals.pop(0)
            q += 4 + hlen
        out.append(Member(name, method, csize, usize, off, crc))
        p += 46 + nlen + elen + clen
    return out


def split_lines(chunks: Iterable[bytes]) -> Iterator[bytes]:
    """Lines (without line ends) from a stream of byte chunks."""
    rest = b""
    for chunk in chunks:
        buf = rest + chunk
        lines = buf.split(b"\n")
        rest = lines.pop()
        for line in lines:
            yield line.rstrip(b"\r")
    if rest.rstrip(b"\r"):
        yield rest.rstrip(b"\r")


def _inflated(inflate: zlib._Decompress, data: bytes) -> Iterator[bytes]:
    """`data` inflated in pieces of at most PIECE bytes. Output zlib still holds when the input
    runs out comes with the next call or the final flush."""
    while data:
        piece = inflate.decompress(data, PIECE)
        data = inflate.unconsumed_tail
        if piece:
            yield piece


def _ends_as_a_zip(tail: bytes) -> bool:
    """The end record, with its comment, closes the bytes: nothing was cut off or added."""
    eocd = tail.rfind(b"PK\x05\x06")
    if eocd == -1 or len(tail) < eocd + 22:
        return False
    return len(tail) == eocd + 22 + int(struct.unpack("<H", tail[eocd + 20 : eocd + 22])[0])


class RemoteZip:
    """A zip on a server that answers Range requests: its members listed from the central
    directory, each streamed in CHUNK-sized ranges and inflated in small pieces as it arrives.
    With `size`, the bytes the file was listed with, a file that has changed size is refused."""

    def __init__(self, client: RangeClient, url: str, chunk: int = CHUNK,
                 size: int | None = None) -> None:  # fmt: skip
        self.client, self.url, self.chunk, self.size = client, url, chunk, size
        self.repeated: set[str] = set()  # names that several folders of the zip have
        self._members: dict[str, Member] | None = None

    def _tail(self) -> bytes:
        if self.size is None:
            resp, n = self.client.get_tail(self.url, TAIL), None
        else:
            first = max(0, self.size - LISTED_TAIL)
            # One byte past the end: a file that grew gives it, and is one too long.
            resp, n = self.client.get_range(self.url, first, self.size), self.size - first
        shrank = n is not None and resp.status == 416  # the file ends before the tail begins
        if resp.status != 206 and not shrank:
            raise RuntimeError(f"{self.url}: HTTP {resp.status} for a Range request")
        if n is not None and not (len(resp.content) == n and _ends_as_a_zip(resp.content)):
            raise ValueError(f"{self.url}: not the file of {self.size} bytes that was listed")
        return resp.content

    def members(self) -> dict[str, Member]:
        if self._members is None:
            found: dict[str, Member] = {}
            for m in central_directory(self._tail()):
                name = m.name.rsplit("/", 1)[-1].lower()
                if name in found:
                    self.repeated.add(name)
                found[name] = m
            self._members = found
        return self._members

    def member(self, name: str) -> Member:
        found = self.members().get(name.lower())
        if found is None:
            raise RuntimeError(f"{self.url}: no member {name}")
        return found

    def chunks(self, name: str) -> Iterator[bytes]:
        m = self.member(name)
        head = self.client.get_range(self.url, m.offset, m.offset + 29).content
        if head[:4] != b"PK\x03\x04":
            raise RuntimeError(f"{self.url}: no local header for {name}")
        nlen, elen = struct.unpack("<HH", head[26:30])
        pos, end = m.offset + 30 + nlen + elen, m.offset + 30 + nlen + elen + m.compressed
        inflate = zlib.decompressobj(-15) if m.method == 8 else None
        crc = 0
        while pos < end:
            last = min(pos + self.chunk, end) - 1
            resp = self.client.get_range(self.url, pos, last)
            if resp.status != 206 or len(resp.content) != last - pos + 1:
                raise RuntimeError(f"{self.url}: HTTP {resp.status} for bytes {pos}-{last}")
            for data in _inflated(inflate, resp.content) if inflate else (resp.content,):
                crc = zlib.crc32(data, crc)
                yield data
            pos = last + 1
        if inflate:
            tail = inflate.flush()
            crc = zlib.crc32(tail, crc)
            yield tail
        if crc != m.crc:
            raise RuntimeError(f"{self.url}: {name} failed its CRC check")

    def lines(self, name: str) -> Iterator[bytes]:
        return split_lines(self.chunks(name))


# -- the cache ------------------------------------------------------------------------------


def _cell(v: str | None) -> str:
    return "" if v is None else " ".join(v.replace("\t", " ").split())


class Cache:
    """Parsed members as DuckDB tables, written through tab-separated files (all VARCHAR)."""

    def __init__(self, path: Path) -> None:
        self.path = path

    def exists(self) -> bool:
        return self.path.exists()

    def remove(self) -> None:
        for p in (self.path, Path(str(self.path) + ".wal")):
            p.unlink(missing_ok=True)

    def write(self, tables: Mapping[str, tuple[Sequence[str], Iterable[Sequence[str | None]]]],
              meta: Mapping[str, Any]) -> None:  # fmt: skip
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".part")
        tmp.unlink(missing_ok=True)
        con = duckdb.connect(str(tmp))
        try:
            for name, (cols, rows) in tables.items():
                tsv = self.path.with_suffix(f".{name}.tsv")
                with tsv.open("w", encoding="utf-8", newline="") as f:
                    for row in rows:
                        f.write("\t".join(_cell(v) for v in row) + "\n")
                types = ", ".join(f"'{c}': 'VARCHAR'" for c in cols)
                con.execute(
                    f"CREATE TABLE {name} AS SELECT * FROM read_csv(?, delim='\t', "  # noqa: S608
                    f"header=false, quote='', escape='', columns={{{types}}})",
                    [str(tsv)],
                )
                tsv.unlink()
            con.execute("CREATE TABLE meta (body VARCHAR)")
            con.execute("INSERT INTO meta VALUES (?)", [json.dumps(dict(meta), sort_keys=True)])
        finally:
            con.close()
        tmp.replace(self.path)

    def connect(self) -> duckdb.DuckDBPyConnection:
        return duckdb.connect(str(self.path), read_only=True)


def slice_keys(con: duckdb.DuckDBPyConnection, table: str, key: str, index: int,
               slices: int) -> list[str]:  # fmt: skip
    """The index-th of `slices` equal shares of the distinct keys, in key order."""
    keys = [str(r[0]) for r in con.execute(
        f"SELECT DISTINCT {key} FROM {table} ORDER BY 1").fetchall()]  # noqa: S608  # fmt: skip
    n = len(keys)
    return keys[n * index // slices : n * (index + 1) // slices]


def rows_by_key(con: duckdb.DuckDBPyConnection, table: str, key: str,
                keys: Sequence[str]) -> dict[str, list[dict[str, str]]]:  # fmt: skip
    """Every row of `table` whose key is in `keys`, grouped by key, in table order."""
    con.execute(
        "CREATE OR REPLACE TEMP TABLE want AS SELECT unnest(?::VARCHAR[]) AS k", [list(keys)]
    )
    cur = con.execute(f"SELECT t.* FROM {table} t SEMI JOIN want ON t.{key} = want.k")  # noqa: S608
    cols = [d[0] for d in cur.description or ()]
    out: dict[str, list[dict[str, str]]] = {}
    for rec in cur.fetchall():
        row = {c: ("" if v is None else str(v)) for c, v in zip(cols, rec, strict=True)}
        out.setdefault(row[key], []).append(row)
    return out


# -- small parsers --------------------------------------------------------------------------


def money(v: str | None) -> str | None:
    """A non-negative dollar amount as text ('000000004336640' -> '4336640'); None if absent."""
    s = (v or "").strip().replace(",", "").replace("$", "")
    if not s:
        return None
    try:
        d = Decimal(s)
    except InvalidOperation:
        return None
    if not d.is_finite() or d < 0:
        return None
    return str(int(d)) if d == d.to_integral_value() else str(d)


def mdy(v: str | None) -> str | None:
    """'MM/DD/YYYY' or 'MM-DD-YYYY' -> ISO date; None for anything else."""
    m = re.fullmatch(r"(\d{1,2})[/-](\d{1,2})[/-](\d{4})", (v or "").strip())
    if not m:
        return None
    try:
        d = date(int(m[3]), int(m[1]), int(m[2]))
    except ValueError:
        return None
    return d.isoformat() if d.year >= 1800 else None


def zip5(v: str | None) -> str | None:
    m = re.match(r"\s*(\d{5})", v or "")
    return m.group(1) if m else None


def join(*parts: str | None) -> str:
    return " ".join(p.strip() for p in parts if p and p.strip())


def district_key(account: str, day: str) -> str:
    """The instrument number of a transfer the district lists with no usable document number or
    volume and page: the district's parcel and date, worded so it is never taken for (or
    matched to) a clerk's number."""
    return f"CAD transfer {account} {day}"


# -- the adapter ----------------------------------------------------------------------------


class CadRollAdapter(Adapter):
    """One appraisal district's roll. Subclasses say where the export is (`build`, which
    returns the cache tables and the export's metadata) and how a slice's cached rows become
    roll rows (`roll_rows`); slicing, fetching and normalization are shared."""

    access_method: ClassVar[str] = "bulk"
    county: ClassVar[str]  # fips5
    label: ClassVar[str]  # 'Travis Central Appraisal District'
    slices: ClassVar[int]
    key_table: ClassVar[str]
    key_column: ClassVar[str]
    cache_dir: ClassVar[Path] = CACHE_DIR
    # Owner strings that name nobody (a district's stand-in for a withheld owner).
    placeholders: ClassVar[frozenset[str]] = frozenset()
    pii_fields: ClassVar[tuple[str, ...]] = ("name", "mail_address1", "mail_address2",
                                             "situs_address")  # fmt: skip

    def cache(self) -> Cache:
        return Cache(self.cache_dir / f"{self.source_id}.duckdb")

    def partitions(self) -> Iterator[dict[str, str]]:
        for i in range(self.slices):
            yield {"slice": str(i), "slices": str(self.slices)}

    @abstractmethod
    def build(self) -> tuple[dict[str, tuple[Sequence[str], Iterable[Sequence[str | None]]]],
                             dict[str, Any]]:  # fmt: skip
        """(tables, meta): the parsed members to cache, and {'export': url, 'file_date':
        ISO date or None, 'retrieved_at': ISO timestamp} for the export read."""

    @abstractmethod
    def roll_rows(self, con: duckdb.DuckDBPyConnection, keys: Sequence[str],
                  meta: Mapping[str, Any]) -> list[dict[str, Any]]:  # fmt: skip
        """Roll rows (see module docstring) for these account keys, in key order."""

    def fetch(self, request: FetchRequest) -> Fetched:
        p = request.params
        index, slices = int(p.get("slice", "0")), int(p.get("slices", str(self.slices)))
        cache = self.cache()
        if index == 0 or not cache.exists():
            tables, meta = self.build()
            cache.write(tables, meta)
        con = cache.connect()
        try:
            meta = json.loads(str(con.execute("SELECT body FROM meta").fetchall()[0][0]))
            keys = slice_keys(con, self.key_table, self.key_column, index, slices)
            if p.get("limit"):
                keys = keys[: int(p["limit"])]
            # Read in batches: a slice's raw rows are never all in memory at once.
            rows = [r for i in range(0, len(keys), BATCH)
                    for r in self.roll_rows(con, keys[i : i + BATCH], meta)]  # fmt: skip
        finally:
            con.close()
        if index == slices - 1 and not p.get("limit"):
            cache.remove()
        body = canonical_json({"export": meta["export"], "file_date": meta.get("file_date"),
                               "slice": [index, slices], "rows": rows})  # fmt: skip
        at = datetime.fromisoformat(str(meta["retrieved_at"]))
        return Fetched(self.source_id, f"{meta['export']}#slice={index}/{slices}", at, 200,
                       body, "application/json")  # fmt: skip

    # -- normalization ------------------------------------------------------------------
    def withheld(self, row: Mapping[str, Any]) -> bool:
        if row.get("withheld"):
            return True
        names = [str(o.get("name") or "").strip().upper() for o in row.get("owners") or []]
        return bool(names) and all(n in self.placeholders for n in names)

    def normalize(self, fetched: Fetched) -> Iterator[NormalizedRow]:
        data = json.loads(fetched.content)
        file_date = data.get("file_date")
        observed = date.fromisoformat(file_date) if file_date else \
            fetched.retrieved_at.astimezone(UTC).date()  # fmt: skip
        for r in data.get("rows") or []:
            account = str(r.get("account") or "").strip()
            if not account:
                continue
            uid = f"{self.county}-{account}"
            ctx = RecordContext(fetched, self.county, account, "parcel", r)
            yield ctx.source_record()
            situs = None
            if r.get("situs_address") or r.get("situs_zip"):
                situs = normalized_address(r.get("situs_address") or None,
                                           r.get("situs_city") or None, "TX",
                                           zip5(r.get("situs_zip")))  # fmt: skip
            if situs is not None:
                yield NormalizedRow("address", situs)
            yield ctx.fact("parcel", parcel_uid=uid, parid_raw=account,
                           situs_address_id=situs["address_id"] if situs else None,
                           land_use_code=r.get("state_class") or None, land_use_desc=None,
                           zoning=None)  # fmt: skip
            deeds = [d for d in r.get("deeds") or [] if d.get("date")
                     and (d.get("number") or (d.get("book") and d.get("page")))]  # fmt: skip
            if not self.withheld(r):
                yield from self._owners(ctx, r, uid, account, deeds, observed)
            year = r.get("tax_year")
            values = {k: (Decimal(str(r[f])) if r.get(f) is not None else None)
                      for k, f in (("appraised_land", "land"), ("appraised_bldg", "improvement"),
                                   ("appraised_total", "market"),
                                   ("assessed_value", "assessed"))}  # fmt: skip
            if year and (any(v is not None for v in values.values())
                         or r.get("homestead") is not None):  # fmt: skip
                y = int(year)
                yield ctx.fact("parcel_assessment", parcel_uid=uid, tax_year=y,
                               valid_from=date(y, 1, 1), homestead=r.get("homestead"),
                               **values)  # fmt: skip
            for d in deeds:
                ref = d.get("number") or f"{d['book']}/{d['page']}"
                iuid = stable_id(self.source_id, "deed", account, ref, d["date"])
                yield ctx.fact(
                    "instrument", instrument_uid=iuid, instrument_number=d.get("number") or None,
                    book_type="OR" if d.get("book") else None, book=d.get("book") or None,
                    page=d.get("page") or None,
                    doc_type_raw=f"{self.label} deed of record" + (
                        f" ({d['note']})" if d.get("note") else ""),
                    doc_type="DEED", recorded_on=date.fromisoformat(d["date"]), recorded_seq=None,
                    executed_on=None, consideration=None, principal_amount=None,
                    max_secured_amount=None, maturity_date=None, amount_source=None,
                    legal_desc_raw=None,
                )  # fmt: skip
                yield ctx.fact("instrument_parcel", instrument_uid=iuid, parcel_uid=uid,
                               method="index_parcel_id",
                               evidence={"account": account, "deed": ref})  # fmt: skip

    @staticmethod
    def _mailing(r: Mapping[str, Any]) -> dict[str, Any] | None:
        line = join(r.get("mail_address1"), r.get("mail_address2"))
        z = zip5(r.get("mail_zip"))
        if not (line or r.get("mail_city") or z):
            return None
        return normalized_address(line or None, r.get("mail_city") or None,
                                  r.get("mail_state") or None, z)  # fmt: skip

    def _owners(
        self,
        ctx: RecordContext,
        r: Mapping[str, Any],
        uid: str,
        account: str,
        deeds: Sequence[Mapping[str, Any]],
        observed: date,
    ) -> Iterator[NormalizedRow]:
        """Each owner's party (with the owner's own mailing address when the roll gives one,
        else the account's) and owner_snapshot."""
        shared = self._mailing(r)
        # The book and page of the latest deed with one: the owner's deed of record.
        book = page = None
        for d in sorted(deeds, key=lambda d: str(d["date"])):
            if d.get("book") and d.get("page"):
                book, page = d["book"], d["page"]
        seq, seen = 0, set()
        for o in r.get("owners") or []:
            name = " ".join(str(o.get("name") or "").split())
            if not name or name.upper() in self.placeholders:
                continue
            seq += 1
            addr = self._mailing(o) if "mail_address1" in o else shared
            if addr is not None and addr["address_id"] not in seen:
                seen.add(addr["address_id"])
                yield NormalizedRow("address", addr)
            nc = classify(name)
            pid = stable_id(self.source_id, account, "owner", str(seq), clean(name))
            yield ctx.fact("party", party_id=pid, raw_name=name, party_kind=nc.party_kind,
                           org_form=nc.org_form, org_name_norm=nc.org_name_norm,
                           address_id=addr["address_id"] if addr else None)  # fmt: skip
            yield ctx.fact("owner_snapshot", parcel_uid=uid, owner_seq=seq, party_id=pid,
                           deed_book=book, deed_page=page, owner_type=None,
                           observed_on=observed)  # fmt: skip


def csv_rows(lines: Iterable[bytes], encoding: str = "cp1252") -> Iterator[dict[str, str]]:
    """Rows of a comma-separated member with a header line, as dicts."""
    reader = csv.reader(line.decode(encoding, "replace") for line in lines)
    header = next(reader, None)
    if header is None:
        return
    cols = [h.strip() for h in header]
    for rec in reader:
        if rec:
            yield dict(zip(cols, (v.strip() for v in rec), strict=False))


def tsv_rows(
    lines: Iterable[bytes],
    encoding: str = "cp1252",
    skipped: dict[str, int] | None = None,
    name: str = "",
) -> Iterator[dict[str, str]]:
    """Rows of a tab-separated member with a header line (no quoting), as dicts. A line with
    a different number of fields than the header is misaligned and skipped (counted in
    `skipped` under `name`), never read into the wrong columns."""
    it = iter(lines)
    head = next(it, None)
    if head is None:
        return
    cols = [h.strip() for h in head.decode(encoding, "replace").split("\t")]
    for line in it:
        if not line.strip():
            continue
        vals = line.decode(encoding, "replace").split("\t")
        if len(vals) != len(cols):
            if skipped is not None:
                skipped[name] = skipped.get(name, 0) + 1
            continue
        yield dict(zip(cols, (v.strip() for v in vals), strict=True))


LineSource = Callable[[str], Iterator[bytes]]
