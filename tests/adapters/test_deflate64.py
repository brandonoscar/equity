"""Deflate64 (src/equity/adapters/deflate64.py) on streams written here bit by bit: Python has
no encoder for it."""

from __future__ import annotations

import io
import random
import struct
import zipfile
import zlib

import pytest

from equity.adapters import deflate64 as d64


class Bits:
    """A deflate64 stream with the fixed Huffman codes."""

    def __init__(self) -> None:
        self.bits: list[int] = []

    def number(self, value: int, n: int) -> None:
        self.bits += [value >> i & 1 for i in range(n)]

    def code(self, value: int, n: int) -> None:  # Huffman codes go high bit first
        self.bits += [value >> i & 1 for i in reversed(range(n))]

    def symbol(self, s: int) -> None:
        if s < 144:
            self.code(0x30 + s, 8)
        elif s < 256:
            self.code(0x190 + s - 144, 9)
        elif s < 280:
            self.code(s - 256, 7)
        else:
            self.code(0xC0 + s - 280, 8)

    def text(self, data: bytes) -> None:
        for b in data:
            self.symbol(b)

    def copy(self, length: int, distance_code: int, extra: int, extra_bits: int) -> None:
        self.symbol(285)  # deflate64: 3 + 16 extra bits
        self.number(length - 3, 16)
        self.code(distance_code, 5)
        self.number(extra, extra_bits)

    def done(self) -> bytes:
        self.symbol(256)
        padded = self.bits + [0] * (-len(self.bits) % 8)
        return bytes(sum(b << i for i, b in enumerate(padded[at : at + 8]))
                     for at in range(0, len(padded), 8))  # fmt: skip


def _stream(filler: int = 40_000) -> tuple[bytes, bytes]:
    """("abcd" repeated `filler` times over, then a copy from `far` back), and its bytes."""
    w = Bits()
    w.number(1, 1)
    w.number(1, 2)
    w.text(b"start:abcd")
    w.copy(filler, 3, 0, 0)  # distance 4, a length no deflate code can hold
    w.copy(10, 30, 7000, 14)  # distance 32769 + 7000: past deflate's 32 KB window
    out = b"start:abcd" + (b"abcd" * (filler // 4 + 1))[:filler]
    at = len(out) - 39_769
    return w.done(), out + out[at : at + 10]


def test_long_copies_and_far_distances() -> None:
    raw, want = _stream()
    assert d64.inflate64(raw) == want
    assert zlib.decompressobj(-15).decompress(_plain(b"x" * 9)) == b"x" * 9


def _plain(data: bytes, level: int = 9) -> bytes:
    c = zlib.compressobj(level, zlib.DEFLATED, -15)
    return c.compress(data) + c.flush()


def test_streams_with_no_deflate64_code_read_as_zlib_does() -> None:
    rng = random.Random(7)  # noqa: S311 - test data
    words = [bytes(rng.choices(b"abcdefghij <>/", k=rng.randint(2, 9))) for _ in range(300)]
    data = b"".join(rng.choices(words, k=8000))
    assert d64.inflate64(_plain(data)) == data  # Huffman tables of its own
    assert d64.inflate64(_plain(data, level=0)) == data  # stored blocks
    assert d64.inflate64(_plain(b"")) == b""


@pytest.mark.parametrize("cut", [1, 2, 6])
def test_a_damaged_stream_is_refused(cut: int) -> None:
    raw, _ = _stream()
    with pytest.raises(zlib.error):
        d64.inflate64(raw[:-cut] + b"\xff" * cut + b"\xff" * 40)
    with pytest.raises(zlib.error):
        d64.inflate64(b"\x07" * 9)  # block type 3
    with pytest.raises(zlib.error):
        d64.inflate64(raw[:5])


def zip_of(members: dict[str, tuple[bytes, bytes]]) -> bytes:
    """A zip of method-9 members: {name: (stream, bytes)}. zipfile writes stored members of the
    stream; the method, size and CRC of both headers are then set to deflate64's."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for name, (raw, _) in members.items():
            zf.writestr(name, raw)
        infos = zf.infolist()
    out = bytearray(buf.getvalue())
    at = out.index(b"PK\x01\x02")
    for info in infos:
        raw, data = members[info.filename]
        sizes = struct.pack("<III", zlib.crc32(data), len(raw), len(data))
        struct.pack_into("<H", out, info.header_offset + 8, 9)
        out[info.header_offset + 14 : info.header_offset + 26] = sizes
        struct.pack_into("<H", out, at + 10, 9)
        out[at + 16 : at + 28] = sizes
        at += 46 + len(info.filename)
    return bytes(out)


def test_members_are_read_and_checked() -> None:
    raw, data = _stream()
    small = b"<x>small</x>"
    packed = zip_of({"far.xml": (raw, data), "small.xml": (_plain(small), small)})
    with zipfile.ZipFile(io.BytesIO(packed)) as zf:
        with pytest.raises(NotImplementedError):
            zf.read("far.xml")  # what stopped the nonprofit officers
        assert [d64.read_member(zf, i) for i in zf.infolist()] == [data, small]
    wrong = zip_of({"far.xml": (raw, data[:-1] + b"?")})
    with zipfile.ZipFile(io.BytesIO(wrong)) as zf, pytest.raises(zipfile.BadZipFile, match="CRC"):
        d64.read_member(zf, zf.infolist()[0])


def test_other_methods_go_to_zipfile() -> None:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("a.xml", b"<a/>" * 50)
    with zipfile.ZipFile(buf) as zf:
        assert d64.read_member(zf, zf.infolist()[0]) == b"<a/>" * 50
