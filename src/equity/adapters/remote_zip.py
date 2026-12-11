"""Read chosen members of a zip file on a web server with HTTP Range requests, without
downloading the whole archive (standard library only).

A zip keeps its central directory at the end: one suffix Range request (the last ~64 KB)
finds the end-of-central-directory record (and its Zip64 form), the directory lists every
member's offset, sizes, compression method and CRC-32, and one Range request per run of
adjacent wanted members fetches just their bytes. Members are inflated here (stored or
deflate only) and their CRC-32 checked against the directory, so a member read this way is
byte for byte the member the archive holds.
"""

from __future__ import annotations

import struct
import zlib
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from typing import Protocol

from equity.adapters.http import RangeClient, Response

EOCD_SIG = b"PK\x05\x06"
ZIP64_LOCATOR_SIG = b"PK\x06\x07"
ZIP64_EOCD_SIG = b"PK\x06\x06"
CENTRAL_SIG = b"PK\x01\x02"
LOCAL_SIG = b"PK\x03\x04"
TAIL_BYTES = 65_536 + 22 + 20 + 56  # largest comment + EOCD + Zip64 locator and record
MERGE_GAP = 1_048_576  # fetch two members in one request when less than this lies between
LOCAL_SLACK = 1_024  # a local header's extra field can be longer than the central one


class RemoteZipError(RuntimeError):
    pass


@dataclass(frozen=True)
class Member:
    name: str
    method: int
    crc32: int
    compressed_size: int
    size: int
    header_offset: int
    central_extra_len: int


def _check(resp: Response, what: str) -> bytes:
    if resp.status not in (200, 206):
        raise RemoteZipError(f"{what}: HTTP {resp.status} for {resp.url}")
    return resp.content


def parse_directory(tail: bytes, fetch_range: Callable[[int, int], bytes]) -> dict[str, Member]:
    """The members listed in a zip's central directory. `tail` is the archive's last bytes
    (or the whole archive); `fetch_range(first, last)` returns bytes [first, last] when the
    directory starts before the tail."""
    p = tail.rfind(EOCD_SIG)
    if p < 0 or p + 22 > len(tail):
        raise RemoteZipError("no end-of-central-directory record in the last bytes")
    entries, cd_size, cd_offset = struct.unpack_from("<HII", tail, p + 10)
    eocd_abs = cd_offset + cd_size
    if 0xFFFFFFFF in (cd_size, cd_offset) or entries == 0xFFFF:
        loc = p - 20
        if loc < 0 or tail[loc : loc + 4] != ZIP64_LOCATOR_SIG:
            raise RemoteZipError("Zip64 archive without a Zip64 locator in the last bytes")
        (z64_abs,) = struct.unpack_from("<Q", tail, loc + 8)
        rec = loc - 56
        if rec < 0 or tail[rec : rec + 4] != ZIP64_EOCD_SIG:
            raise RemoteZipError("Zip64 end-of-central-directory record not before its locator")
        entries, cd_size, cd_offset = struct.unpack_from("<QQQ", tail, rec + 32)
        tail_start = z64_abs - rec
    else:
        tail_start = eocd_abs - p
    if tail_start < 0:
        raise RemoteZipError("central directory offsets do not fit the archive's tail")
    if cd_offset >= tail_start:
        cd = tail[cd_offset - tail_start : cd_offset - tail_start + cd_size]
    else:
        cd = fetch_range(cd_offset, cd_offset + cd_size - 1)
    if len(cd) != cd_size:
        raise RemoteZipError(f"central directory: wanted {cd_size} bytes, got {len(cd)}")
    return _members(cd, entries)


def _members(cd: bytes, entries: int) -> dict[str, Member]:
    out: dict[str, Member] = {}
    at = 0
    for _ in range(entries):
        if cd[at : at + 4] != CENTRAL_SIG:
            raise RemoteZipError(f"bad central directory entry at {at}")
        (method, crc, csize, usize, nlen, xlen, clen) = struct.unpack_from(
            "<H4xIIIHHH", cd, at + 10
        )
        (lho,) = struct.unpack_from("<I", cd, at + 42)
        name = cd[at + 46 : at + 46 + nlen].decode("utf-8", errors="replace")
        extra = cd[at + 46 + nlen : at + 46 + nlen + xlen]
        usize, csize, lho = _zip64_sizes(extra, usize, csize, lho)
        out[name] = Member(name, method, crc, csize, usize, lho, xlen)
        at += 46 + nlen + xlen + clen
    return out


def _zip64_sizes(extra: bytes, usize: int, csize: int, lho: int) -> tuple[int, int, int]:
    """Replace 0xFFFFFFFF sizes/offset with the Zip64 extra field's 8-byte values."""
    i = 0
    while i + 4 <= len(extra):
        tag, size = struct.unpack_from("<HH", extra, i)
        if tag == 0x0001:
            vals = extra[i + 4 : i + 4 + size]
            j = 0
            out = []
            for v in (usize, csize, lho):
                if v == 0xFFFFFFFF and j + 8 <= len(vals):
                    out.append(struct.unpack_from("<Q", vals, j)[0])
                    j += 8
                else:
                    out.append(v)
            return out[0], out[1], out[2]
        i += 4 + size
    return usize, csize, lho


def inflate(member: Member, local: bytes) -> bytes:
    """A member's content from bytes that start at its local header."""
    if local[:4] != LOCAL_SIG:
        raise RemoteZipError(f"{member.name}: no local header at offset {member.header_offset}")
    nlen, xlen = struct.unpack_from("<HH", local, 26)
    start = 30 + nlen + xlen
    raw = local[start : start + member.compressed_size]
    if len(raw) != member.compressed_size:
        raise RemoteZipError(f"{member.name}: truncated member data")
    if member.method == 0:
        data = raw
    elif member.method == 8:
        data = zlib.decompressobj(-15).decompress(raw)
    else:
        raise RemoteZipError(f"{member.name}: compression method {member.method} not supported")
    if len(data) != member.size or zlib.crc32(data) != member.crc32:
        raise RemoteZipError(f"{member.name}: size or CRC-32 does not match the directory")
    return data


class Fetcher:
    """Byte ranges of one URL through a RangeClient (a 200 answer to a Range request is the
    whole file, and is sliced)."""

    def __init__(self, client: RangeClient, url: str) -> None:
        self.client, self.url = client, url
        self.requests = 0
        self.bytes = 0

    def __call__(self, first: int, last: int) -> bytes:
        resp = self.client.get_range(self.url, first, last)
        body = _check(resp, "range")
        self.requests += 1
        self.bytes += len(body)
        return body[first : last + 1] if resp.status == 200 else body

    def tail(self, n: int = TAIL_BYTES) -> bytes:
        body = _check(self.client.get_tail(self.url, n), "tail")
        self.requests += 1
        self.bytes += len(body)
        return body


class RangeSource(Protocol):
    """Byte ranges [first, last] of one archive, and its last bytes (Fetcher, or a test's
    bytes in memory)."""

    def __call__(self, first: int, last: int) -> bytes: ...

    def tail(self, n: int = ...) -> bytes: ...


def read_members(
    fetcher: RangeSource, wanted: Iterable[str]
) -> tuple[dict[str, Member], dict[str, bytes]]:
    """(the whole directory, {name: content} for the wanted names the archive has). Wanted
    names match case-insensitively on the file name, ignoring any folder in the archive."""
    directory = parse_directory(fetcher.tail(), fetcher)
    by_base = {n.rsplit("/", 1)[-1].upper(): m for n, m in directory.items()}
    chosen = sorted(
        (by_base[w.upper()] for w in wanted if w.upper() in by_base),
        key=lambda m: m.header_offset,
    )
    out: dict[str, bytes] = {}
    i = 0
    while i < len(chosen):
        run = [chosen[i]]
        while i + 1 < len(chosen) and chosen[i + 1].header_offset - _end(run[-1]) < MERGE_GAP:
            i += 1
            run.append(chosen[i])
        first, last = run[0].header_offset, _end(run[-1]) - 1
        block = fetcher(first, last)
        for m in run:
            local = block[m.header_offset - first :]
            nlen, xlen = struct.unpack_from("<HH", local, 26) if len(local) >= 30 else (0, 0)
            if 30 + nlen + xlen + m.compressed_size > len(local):  # a longer local extra
                local = fetcher(m.header_offset, m.header_offset + 30 + nlen + xlen
                                + m.compressed_size - 1)  # fmt: skip
            out[m.name.rsplit("/", 1)[-1]] = inflate(m, local)
        i += 1
    return directory, out


def _end(m: Member) -> int:
    """One past the member's last byte, allowing for a longer local extra field."""
    return m.header_offset + 30 + len(m.name.encode()) + m.central_extra_len + LOCAL_SLACK \
        + m.compressed_size  # fmt: skip


def member_table(
    directory: Mapping[str, Member], names: Iterable[str]
) -> dict[str, dict[str, int]]:
    """CRC-32 and sizes of the named members, as the archive's directory states them."""
    by_base = {n.rsplit("/", 1)[-1]: m for n, m in directory.items()}
    return {
        n: {"crc32": by_base[n].crc32, "compressed_size": by_base[n].compressed_size,
            "size": by_base[n].size}
        for n in sorted(names) if n in by_base
    }  # fmt: skip
