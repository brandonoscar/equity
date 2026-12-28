"""Deflate64 ("enhanced deflate", zip method 9), which Python's zipfile cannot read.

Windows writes this method for large zip files. It is deflate (RFC 1951) with three changes:
the window is 64 KB, length code 285 means 3 + 16 extra bits (not 258), and distance codes 30
and 31 exist (14 extra bits). Many small members use none of them, so zlib reads those; the
rest are read here. read_member checks the member's size and CRC-32 either way, so a wrong
byte never leaves this module.
"""

from __future__ import annotations

import struct
import zipfile
import zlib
from typing import IO

METHOD = 9
_ORDER = (16, 17, 18, 0, 8, 7, 9, 6, 10, 5, 11, 4, 12, 3, 13, 2, 14, 1, 15)
# (first length, extra bits) of codes 257 to 285; (first distance, extra bits) of codes 0 to 31.
_LENGTHS = [(3 + i, 0) for i in range(8)]
for _e in range(1, 6):
    _LENGTHS += [((4 + i << _e) + 3, _e) for i in range(4)]
_LENGTHS.append((3, 16))
_DISTANCES = [(1, 0), (2, 0)] + [
    ((2 + i << _e) + 1, _e) for _e in range(0, 15) for i in range(2)
]  # fmt: skip
Table = tuple[list[int], int]  # entry: symbol << 4 | code length, by the next `bits` bits


def _table(lengths: list[int]) -> Table:
    """A Huffman table read with the next `bits` bits at once; 0 marks a code not in use."""
    bits = max(lengths, default=0)
    if bits == 0:
        return [0], 0
    entries = [0] * (1 << bits)
    code = 0
    for n in range(1, bits + 1):
        for symbol, length in enumerate(lengths):
            if length != n:
                continue
            if code >> n:
                raise zlib.error("deflate64: over-subscribed code")
            first = int(f"{code:0{n}b}"[::-1], 2)
            entries[first :: 1 << n] = [symbol << 4 | n] * (1 << (bits - n))
            code += 1
        code <<= 1
    return entries, bits


_FIXED = (_table([8] * 144 + [9] * 112 + [7] * 24 + [8] * 8), _table([5] * 32))


def inflate64(data: bytes) -> bytes:
    """The bytes a raw deflate64 stream holds. Raises zlib.error on a damaged stream."""
    out = bytearray()
    pos = hold = have = 0  # next input byte; bits read and not used, and how many
    end = len(data) + 16  # a short read past the end is zeros; much past it is a cut stream

    def need(n: int) -> None:
        nonlocal pos, hold, have
        while have < n:
            hold |= int.from_bytes(data[pos : pos + 6], "little") << have
            pos += 6
            have += 48
            if pos > end:
                raise zlib.error("deflate64: stream cut short")

    def take(n: int) -> int:
        nonlocal hold, have
        need(n)
        value = hold & ((1 << n) - 1)
        hold >>= n
        have -= n
        return value

    def symbol(table: Table) -> int:
        entries, bits = table
        need(bits)
        entry = entries[hold & ((1 << bits) - 1)]
        if entry == 0:
            raise zlib.error("deflate64: code not in use")
        take(entry & 15)
        return entry >> 4

    def dynamic() -> tuple[Table, Table]:
        literals, distances, codes = take(5) + 257, take(5) + 1, take(4) + 4
        lengths = [0] * 19
        for i in _ORDER[:codes]:
            lengths[i] = take(3)
        table = _table(lengths)
        lengths = []
        while len(lengths) < literals + distances:
            s = symbol(table)
            if s < 16:
                lengths.append(s)
            elif s == 16:
                if not lengths:
                    raise zlib.error("deflate64: nothing to repeat")
                lengths += [lengths[-1]] * (3 + take(2))
            else:
                lengths += [0] * (3 + take(3) if s == 17 else 11 + take(7))
        if len(lengths) != literals + distances:
            raise zlib.error("deflate64: too many code lengths")
        return _table(lengths[:literals]), _table(lengths[literals:])

    last = 0
    while not last:
        last, kind = take(1), take(2)
        if kind == 0:
            take(have % 8)
            size, check = take(16), take(16)
            if size ^ check != 0xFFFF:
                raise zlib.error("deflate64: stored block length")
            while size and have:
                out.append(take(8))
                size -= 1
            if size and pos + size > len(data):
                raise zlib.error("deflate64: stream cut short")
            if size:
                out += data[pos : pos + size]
                pos += size
            continue
        if kind == 3:
            raise zlib.error("deflate64: unknown block type")
        (entries, bits), (far, far_bits) = _FIXED if kind == 1 else dynamic()
        mask, far_mask = (1 << bits) - 1, (1 << far_bits) - 1
        # The hot loop: symbol() and take() written out, 48 bits read at a time. One length and
        # distance pair takes at most 15 + 16 + 15 + 14 = 60 bits.
        while True:
            if have < 60:
                hold |= int.from_bytes(data[pos : pos + 6], "little") << have
                pos += 6
                have += 48
                if have < 60:
                    continue
                if pos > end:
                    raise zlib.error("deflate64: stream cut short")
            entry = entries[hold & mask]
            n = entry & 15
            hold >>= n
            have -= n
            s = entry >> 4
            if s < 256:
                if entry == 0:
                    raise zlib.error("deflate64: code not in use")
                out.append(s)
                continue
            if s == 256:
                break
            if s > 285:
                raise zlib.error("deflate64: unknown length code")
            length, extra = _LENGTHS[s - 257]
            length += hold & ((1 << extra) - 1)
            hold >>= extra
            have -= extra
            entry = far[hold & far_mask]
            if entry == 0:
                raise zlib.error("deflate64: code not in use")
            n = entry & 15
            distance, extra = _DISTANCES[entry >> 4]
            hold >>= n
            distance += hold & ((1 << extra) - 1)
            hold >>= extra
            have -= n + extra
            at = len(out) - distance
            if at < 0:
                raise zlib.error("deflate64: distance before the start")
            if distance >= length:
                out += out[at : at + length]
            else:
                out += (out[at:] * (length // distance + 1))[:length]
    if pos * 8 - have > len(data) * 8:  # it ended on the zeros put after a cut stream
        raise zlib.error("deflate64: stream cut short")
    return bytes(out)


def _checked(info: zipfile.ZipInfo, data: bytes) -> bool:
    return len(data) == info.file_size and zlib.crc32(data) == info.CRC


def read_member(zf: zipfile.ZipFile, info: zipfile.ZipInfo) -> bytes:
    """A member's bytes, whatever its method: zipfile's own reader, or deflate64 for method 9."""
    if info.compress_type != METHOD:
        return zf.read(info)
    if info.flag_bits & 0x1:
        raise RuntimeError(f"{info.filename}: encrypted")
    fh: IO[bytes] | None = zf.fp
    if fh is None:
        raise ValueError("the zip file is closed")
    fh.seek(info.header_offset)
    head = fh.read(30)
    if len(head) != 30 or head[:4] != b"PK\x03\x04":
        raise zipfile.BadZipFile(f"{info.filename}: no local header")
    name, extra = struct.unpack("<HH", head[26:30])
    fh.seek(info.header_offset + 30 + name + extra)
    raw = fh.read(info.compress_size)
    try:
        data = zlib.decompressobj(-15).decompress(raw)
        if _checked(info, data):
            return data
    except zlib.error:
        pass  # it uses a code that only deflate64 has
    try:
        data = inflate64(raw)
    except zlib.error as e:
        raise zipfile.BadZipFile(f"{info.filename}: {e}") from e
    if not _checked(info, data):
        raise zipfile.BadZipFile(f"{info.filename}: wrong size or CRC-32")
    return data
