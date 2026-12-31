"""Text and simple tables from machine-generated PDFs, with the standard library only (or,
for a source whose config sets pdf_engine: pdfminer, with pdfminer.six: see pdf_engine).

Enough of PDF for a report printed straight to PDF (a state agency's list): the page content
streams are decoded (ASCII85Decode, as Oracle Reports writes them) and inflated (FlateDecode),
text-showing operators (Tj, TJ, ', ") are placed with the text matrix (Tm, Td, TD, T*, TL)
and the current transformation matrix (q, Q, cm), text drawn inside a Form XObject (Do) is
read in place, and glyph codes are mapped through each font's ToUnicode CMap when it has one
(Latin-1 otherwise). Text is then grouped into lines by baseline and into columns by the x
positions of a header line. No OCR, no layout inference beyond that: a scanned or unusual PDF
yields nothing, and the caller treats it as an empty list.

Downloaded PDFs are untrusted: nothing is executed, streams are inflated with a size cap, and
only literal parsing is done.
"""

from __future__ import annotations

import base64
import io
import re
import zlib
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

MAX_STREAM = 50_000_000  # bytes after inflating one stream
OBJ = re.compile(rb"(?<![0-9])(\d+)\s+(\d+)\s+obj\b(.*?)\bendobj", re.S)
STREAM = re.compile(rb"^(.*?)stream\r?\n(.*)$", re.S)
REF = re.compile(rb"(\d+)\s+(\d+)\s+R\b")
TOKEN = re.compile(
    rb"\s*(?:(?P<str>\()|(?P<hex><[0-9A-Fa-f\s]*>)|(?P<arr>\[)|(?P<end>\])"
    rb"|(?P<dict><<)|(?P<dend>>>)|(?P<name>/[^\s/\[\]()<>{}%]*)"
    rb"|(?P<num>[+-]?(?:\d+\.?\d*|\.\d+))|(?P<op>[A-Za-z'\"*][A-Za-z0-9'\"*]*)|(?P<other>.))",
    re.S,
)


@dataclass(frozen=True)
class Text:
    x: float
    y: float
    text: str
    page: int
    # Where the run ends (x after its last glyph), when page_texts(advance=True) could
    # measure it from the font's /Widths; None otherwise.
    end: float | None = None


def _inflate(data: bytes) -> bytes:
    d = zlib.decompressobj()
    out = d.decompress(data, MAX_STREAM)
    if d.unconsumed_tail:
        raise ValueError("PDF stream too large")
    return out


def _objects(pdf: bytes) -> dict[int, bytes]:
    """Every 'n 0 obj ... endobj', including those packed in object streams (/ObjStm). An
    object defined more than once (a file saved with incremental updates: an edited page or
    a mark added in Acrobat is appended as a new revision) takes its last definition in file
    order, an object stream's members counting at the stream's own place."""
    found: list[tuple[int, int, int, bytes]] = []  # (file position, member index, number, body)
    for m in OBJ.finditer(pdf):
        found.append((m.start(), -1, int(m[1]), m[3]))
    for pos, _, _, body in list(found):
        if b"/ObjStm" not in body:
            continue
        dic, data = _split_stream(body)
        if data is None:
            continue
        first = re.search(rb"/First\s+(\d+)", dic)
        n = re.search(rb"/N\s+(\d+)", dic)
        if not (first and n):
            continue
        head = data[: int(first[1])].split()
        offs = [
            (int(head[i]), int(head[i + 1])) for i in range(0, min(len(head), 2 * int(n[1])) - 1, 2)
        ]
        for i, (num, off) in enumerate(offs):
            end = offs[i + 1][1] if i + 1 < len(offs) else len(data) - int(first[1])
            found.append((pos, i, num, data[int(first[1]) + off : int(first[1]) + end]))
    objs: dict[int, bytes] = {}
    for _, _, num, body in sorted(found, key=lambda t: (t[0], t[1])):
        objs[num] = body
    return objs


def _ascii85(raw: bytes) -> bytes:
    """ASCII85Decode: whitespace ignored, an optional '<~' and the '~>' end marker dropped."""
    s = re.sub(rb"\s+", b"", raw)
    s = s[2:] if s.startswith(b"<~") else s
    s = s[: s.find(b"~>")] if b"~>" in s else s
    if len(s) > 2 * MAX_STREAM:
        raise ValueError("PDF stream too large")
    return base64.a85decode(s)


def _split_stream(body: bytes) -> tuple[bytes, bytes | None]:
    """(dictionary text, inflated stream data or None)."""
    m = STREAM.match(body)
    if m is None:
        return body, None
    dic, raw = m[1], m[2]
    raw = raw[: raw.rfind(b"endstream")] if b"endstream" in raw else raw
    if b"/ASCII85Decode" in dic or b"/A85" in dic:  # applied before Flate (Oracle Reports)
        try:
            raw = _ascii85(raw)
        except ValueError:
            return dic, None
    if b"/FlateDecode" in dic:
        try:
            return dic, _inflate(raw)
        except (zlib.error, ValueError):
            return dic, None
    return dic, raw


def _ref(dic: bytes, key: bytes) -> int | None:
    m = re.search(re.escape(key) + rb"\s+(\d+)\s+\d+\s+R", dic)
    return int(m[1]) if m else None


def _cmap(data: bytes) -> dict[int, str]:
    """A ToUnicode CMap's bfchar and bfrange entries (code -> text)."""
    out: dict[int, str] = {}

    def uni(h: bytes) -> str:
        h = re.sub(rb"\s", b"", h)
        try:
            return bytes.fromhex(h.decode()).decode("utf-16-be", errors="replace")
        except ValueError:
            return ""

    for block in re.findall(rb"beginbfchar(.*?)endbfchar", data, re.S):
        for src, dst in re.findall(rb"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>", block):
            out[int(src, 16)] = uni(dst)
    for block in re.findall(rb"beginbfrange(.*?)endbfrange", data, re.S):
        for lo, hi, dst in re.findall(
            rb"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>", block
        ):
            start = int(dst, 16)
            for i, code in enumerate(range(int(lo, 16), min(int(hi, 16), int(lo, 16) + 65535) + 1)):
                out[code] = chr(start + i) if start + i < 0x110000 else ""
        # '<lo> <hi> [<dst> <dst> ...]': one destination per code in the range
        for lo, dsts in re.findall(rb"<([0-9A-Fa-f]+)>\s*<[0-9A-Fa-f]+>\s*\[([^\]]*)\]", block):
            for i, dst in enumerate(re.findall(rb"<([0-9A-Fa-f]*)>", dsts)):
                out[int(lo, 16) + i] = uni(dst)
    return out


def _literal(data: bytes, i: int) -> tuple[bytes, int]:
    """A (literal string) starting after the '(' at i: (bytes, index after ')')."""
    out, depth = bytearray(), 1
    esc = {ord("n"): 10, ord("r"): 13, ord("t"): 9, ord("b"): 8, ord("f"): 12}
    while i < len(data):
        c = data[i]
        if c == 0x5C and i + 1 < len(data):  # backslash
            nxt = data[i + 1]
            oct_ = re.match(rb"[0-7]{1,3}", data[i + 1 : i + 4])
            if oct_:
                out.append(int(oct_[0], 8) & 0xFF)
                i += 1 + len(oct_[0])
                continue
            if nxt in (10, 13):
                i += 2 + (nxt == 13 and data[i + 2 : i + 3] == b"\n")
                continue
            out.append(esc.get(nxt, nxt))
            i += 2
            continue
        if c == 0x28:
            depth += 1
        elif c == 0x29:
            depth -= 1
            if depth == 0:
                return bytes(out), i + 1
        out.append(c)
        i += 1
    return bytes(out), i


def _tokens(data: bytes) -> list[tuple[str, object]]:
    toks: list[tuple[str, object]] = []
    i = 0
    while i < len(data):
        m = TOKEN.match(data, i)
        if m is None or m.end() == i:
            break
        kind = m.lastgroup or "other"
        if kind == "str":
            s, i = _literal(data, m.end())
            toks.append(("str", s))
            continue
        i = m.end()
        if kind == "hex":
            h = re.sub(rb"\s", b"", m["hex"][1:-1])
            try:
                toks.append(("str", bytes.fromhex((h + b"0" * (len(h) % 2)).decode())))
            except ValueError:
                toks.append(("str", b""))
        elif kind == "num":
            toks.append(("num", float(m["num"])))
        elif kind in ("arr", "end", "name", "op", "dict", "dend"):
            toks.append((kind, m[kind].decode("latin-1")))
    return toks


def _decode(s: bytes, cmap: dict[int, str] | None, two_byte: bool) -> str:
    if two_byte:
        codes = [int.from_bytes(s[i : i + 2], "big") for i in range(0, len(s) - 1, 2)]
    else:
        codes = list(s)
    if cmap:
        return "".join(cmap.get(c, chr(c) if c < 256 else "") for c in codes)
    return bytes(c & 0xFF for c in codes).decode("latin-1")


def _widths(fobj: bytes, objs: dict[int, bytes]) -> dict[int, float] | None:
    """A simple font's glyph widths (code -> width in 1/1000 em), from /FirstChar and
    /Widths; None for a font without them (a composite Type0 font keeps its widths in /W)."""
    first = re.search(rb"/FirstChar\s+(\d+)", fobj)
    arr = re.search(rb"/Widths\s*(\[[^\]]*\]|\d+\s+\d+\s+R)", fobj)
    if first is None or arr is None:
        return None
    body = arr[1]
    if body.endswith(b"R"):
        body = objs.get(int(body.split()[0]), b"")
    nums = [float(n) for n in re.findall(rb"[+-]?(?:\d+\.?\d*|\.\d+)", body)]
    return {int(first[1]) + i: w for i, w in enumerate(nums)}


Matrix = tuple[float, float, float, float, float, float]
Fonts = dict[str, tuple[dict[int, str] | None, bool]]
Widths = dict[str, dict[int, float] | None]
IDENTITY: Matrix = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)
MAX_FORM_DEPTH = 4  # Form XObjects nested deeper than this are not read (no loops)


def _mul(m: Matrix, n: Matrix) -> Matrix:
    """m x n: the transformation m applied first, then n (PDF row-vector convention)."""
    a, b, c, d, e, f = m
    a2, b2, c2, d2, e2, f2 = n
    return (a * a2 + b * c2, a * b2 + b * d2, c * a2 + d * c2, c * b2 + d * d2,
            e * a2 + f * c2 + e2, e * b2 + f * d2 + f2)  # fmt: skip


def _sub_dict(res: bytes, key: bytes, objs: dict[int, bytes]) -> bytes:
    """The /Font or /XObject dictionary of a resources dictionary (inline or a reference)."""
    m = re.search(re.escape(key) + rb"\s*(<<.*?>>|\d+\s+\d+\s+R)", res, re.S)
    if m is None:
        return b""
    found = m[1]
    return objs.get(int(found.split()[0]), b"") if found.endswith(b"R") else found


def _fonts(res: bytes, objs: dict[int, bytes]) -> tuple[Fonts, Widths]:
    """Each font's (ToUnicode map, two-byte codes) and its glyph widths, by resource name."""
    fonts: Fonts = {}
    widths: Widths = {}
    for name, num, _ in re.findall(rb"/([^\s/<>]+)\s+(\d+)\s+(\d+)\s+R",
                                   _sub_dict(res, b"/Font", objs)):  # fmt: skip
        fobj = objs.get(int(num), b"")
        two = b"/Type0" in fobj or b"Identity-H" in fobj
        tref = _ref(fobj, b"/ToUnicode")
        cmap = None
        if tref is not None and tref in objs:
            _, data = _split_stream(objs[tref])
            cmap = _cmap(data) if data else None
        fonts[name.decode("latin-1")] = (cmap, two)
        widths[name.decode("latin-1")] = None if two else _widths(fobj, objs)
    return fonts, widths


@dataclass(frozen=True)
class _Resources:
    """A content stream's fonts (with their glyph widths) and its Form XObjects (by name), for
    the Do operator: a page can draw its table inside a form (a pasted spreadsheet printed
    from a word processor)."""

    fonts: Fonts
    widths: Widths
    forms: dict[str, int]
    objs: dict[int, bytes]

    @classmethod
    def of(cls, res: bytes, objs: dict[int, bytes]) -> _Resources:
        forms = {name.decode("latin-1"): int(num) for name, num, _ in re.findall(
            rb"/([^\s/<>]+)\s+(\d+)\s+(\d+)\s+R", _sub_dict(res, b"/XObject", objs))}  # fmt: skip
        fonts, widths = _fonts(res, objs)
        return cls(fonts, widths, forms, objs)

    def form(self, name: str) -> tuple[bytes, _Resources, Matrix] | None:
        """(content, resources, /Matrix) of the named Form XObject; None for an image."""
        body = self.objs.get(self.forms.get(name, -1), b"")
        dic, data = _split_stream(body)
        if data is None or not re.search(rb"/Subtype\s*/Form", dic):
            return None
        rref = _ref(dic, b"/Resources")
        res = self.objs.get(rref, b"") if rref is not None else dic
        mm = re.search(rb"/Matrix\s*\[([^\]]*)\]", dic)
        nums = [float(v) for v in re.findall(rb"[+-]?(?:\d+\.?\d*|\.\d+)", mm[1])] if mm else []
        matrix: Matrix = tuple(nums) if len(nums) == 6 else IDENTITY  # type: ignore[assignment]
        return data, _Resources.of(res, self.objs), matrix


ENGINES = ("builtin", "pdfminer")
_ENGINE: ContextVar[str] = ContextVar("pdf_engine", default="builtin")
_PAGES: ContextVar[tuple[int, ...] | None] = ContextVar("pdf_pages", default=None)
_DROP_STRUCK: ContextVar[bool] = ContextVar("pdf_drop_struck", default=False)


@contextmanager
def pdf_engine(
    name: str, pages: Sequence[int] | None = None, drop_struck: bool = False
) -> Iterator[None]:
    """Read PDFs with `name` inside the block: 'builtin' (this module's reader, the default)
    or 'pdfminer' (pdfminer.six, for fonts and encodings the built-in reader cannot decode).
    A source picks one with the `pdf_engine` config key; every function here follows it.
    `pages` (pdfminer only, counted from 1) reads just those pages, for a list inside a meeting
    packet of hundreds of pages. `drop_struck` (pdfminer only) leaves out text the file draws a
    line through: a debt list's paid accounts, which a text reader cannot tell from the rest."""
    if name not in ENGINES:
        raise ValueError(f"pdf_engine must be one of {ENGINES}, not {name!r}")
    if pages is not None and (name != "pdfminer" or not pages or min(pages) < 1):
        raise ValueError(f"pages needs pdf_engine pdfminer and numbers from 1, not {pages!r}")
    if drop_struck and name != "pdfminer":
        raise ValueError("drop_struck needs pdf_engine pdfminer")
    token = _ENGINE.set(name)
    struck = _DROP_STRUCK.set(drop_struck)
    chosen = _PAGES.set(None if pages is None else tuple(sorted({n - 1 for n in pages})))
    try:
        yield
    finally:
        _DROP_STRUCK.reset(struck)
        _PAGES.reset(chosen)
        _ENGINE.reset(token)


@lru_cache(maxsize=1)  # a table reader asks for the same file's runs two or three times
def _pdfminer_texts(
    pdf: bytes, gap: float = 1.0, only: tuple[int, ...] | None = None, space: float = 0.25,
    drop_struck: bool = False,
) -> tuple[Text, ...]:  # fmt: skip
    """Text runs read with pdfminer.six (no layout analysis): glyphs in drawing order, one
    run while each glyph sits on the same baseline and starts within `gap` x the font size
    of the previous glyph's end; a space is put in a run where the step is over `space` x
    the size and the file drew no space glyph. A run's x and y are its first glyph's origin
    (the text position, as the built-in reader gives) and its end is the last glyph's right
    edge. only: the pages to read, counted from 0 (all when None). drop_struck: leave out the
    runs with a line drawn through them (_struck)."""
    from pdfminer.high_level import extract_pages
    from pdfminer.layout import LTChar, LTContainer, LTCurve, LTItem

    out: list[Text] = []

    def glyphs(item: LTItem) -> Iterator[LTChar]:
        if isinstance(item, LTChar):
            yield item
        elif isinstance(item, LTContainer):
            for child in item:
                yield from glyphs(child)

    for n, page in enumerate(extract_pages(io.BytesIO(pdf), page_numbers=only, laparams=None)):
        page_no = n if only is None else only[n]
        rules = [i.bbox for i in page if isinstance(i, LTCurve)] if drop_struck else []
        run: list[LTChar] = []
        for ch in glyphs(page):
            if run:
                last = run[-1]
                same_line = abs(ch.matrix[5] - last.matrix[5]) <= 0.5
                step = ch.matrix[4] - last.x1
                if not same_line or step > gap * max(last.size, 1.0) or step < -1.0:
                    if not _struck(run, rules):
                        out.append(_glyph_run(run, page_no, space))
                    run = []
            run.append(ch)
        if run and not _struck(run, rules):
            out.append(_glyph_run(run, page_no, space))
    return tuple(out)


def _struck(run: list[Any], rules: Sequence[tuple[float, float, float, float]]) -> bool:
    """Whether one of the page's thin level lines (x0, y0, x1, y1) crosses the middle of this run
    of glyphs over most of its length. An underline is lower, and a table's rule is higher."""
    x0, x1 = float(run[0].matrix[4]), float(run[-1].x1)
    base, size = float(run[0].matrix[5]), float(run[0].size)
    return any(
        b[3] - b[1] <= 0.2 * size
        and 0.1 * size <= (b[1] + b[3]) / 2 - base <= 0.5 * size
        and min(b[2], x1) - max(b[0], x0) >= 0.6 * (x1 - x0) > 0
        for b in rules
    )


def _glyph_run(run: list[Any], page: int, space: float) -> Text:
    """One run of pdfminer glyphs as a Text (see _pdfminer_texts)."""
    parts: list[str] = []
    for prev, ch in zip([None, *run[:-1]], run, strict=True):
        if (prev is not None and ch.get_text() != " " and prev.get_text() != " "
                and ch.matrix[4] - prev.x1 > space * max(prev.size, 1.0)):  # fmt: skip
            parts.append(" ")
        parts.append(ch.get_text())
    return Text(float(run[0].matrix[4]), float(run[0].matrix[5]), "".join(parts), page,
                float(run[-1].x1))  # fmt: skip


def _page_order(objs: dict[int, bytes]) -> list[int]:
    """The page objects in reading order: as the page tree lists them. A web-optimized
    ("linearized") file gives its first page the highest object numbers, so object order would
    read it last. Object order still stands in for a file whose tree does not list every page."""
    pages = [n for n, b in sorted(objs.items()) if re.search(rb"/Type\s*/Page(?![a-z])", b)]
    root = next((_ref(b, b"/Pages") for b in objs.values()
                 if re.search(rb"/Type\s*/Catalog\b", b)), None)  # fmt: skip
    order: list[int] = []
    seen: set[int] = set()
    stack = [root] if root is not None else []
    while stack:
        n = stack.pop()
        if n in seen or n not in objs:
            continue
        seen.add(n)
        kids = re.search(rb"/Kids\s*\[([^\]]*)\]", objs[n])
        if kids:
            stack += [int(r[0]) for r in reversed(REF.findall(kids[1]))]
        else:
            order.append(n)
    return order if sorted(order) == pages else pages


def page_texts(pdf: bytes, advance: bool = False, gap: float = 1.0) -> list[Text]:
    """Every text run on every page, with its starting position in user space.

    advance=True also measures each run with its font's glyph widths (size, character and
    word spacing, TJ adjustments): the run's `end` is set and the text position moves past
    it, as a viewer does, so a second run shown without a new position starts where the
    first ended. Off by default: callers that read columns by x keep the start positions
    they were written against. Under pdf_engine('pdfminer') the runs come from pdfminer.six
    and always carry their end; there a step over `gap` x the font size starts a new run."""
    if _ENGINE.get() == "pdfminer":
        return list(_pdfminer_texts(pdf, gap, _PAGES.get(), drop_struck=_DROP_STRUCK.get()))
    objs = _objects(pdf)
    out: list[Text] = []
    pages = _page_order(objs)
    for page_no, n in enumerate(pages):
        body = objs[n]
        res = body
        rref = _ref(body, b"/Resources")
        if rref is not None and rref in objs:
            res = objs[rref]
        contents: list[int] = []
        cm = re.search(rb"/Contents\s*(\[[^\]]*\]|\d+\s+\d+\s+R)", body)
        if cm:
            contents = [int(r[0]) for r in REF.findall(cm[1])]
            # The one object named can itself be the array of streams.
            if len(contents) == 1 and objs.get(contents[0], b"").lstrip().startswith(b"["):
                contents = [int(r[0]) for r in REF.findall(objs[contents[0]])]
        data = b"\n".join(_split_stream(objs.get(c, b""))[1] or b"" for c in contents)
        out += _run(_tokens(data), _Resources.of(res, objs), page_no, advance=advance)
    return out


def _run(toks: list[tuple[str, object]], res: _Resources, page: int, ctm: Matrix = IDENTITY,
         depth: int = 0, advance: bool = False) -> list[Text]:  # fmt: skip
    """Text runs of one content stream. Positions are the text matrix's origin mapped through
    the current transformation matrix (q, Q, cm) into user space; a Form XObject drawn with Do
    is read in place, through its /Matrix. With advance, runs are measured (see page_texts)."""
    out: list[Text] = []
    glyphs: dict[int, float] | None = None
    size = char_sp = word_sp = 0.0
    stack: list[object] = []
    tm = lm = IDENTITY
    saved: list[Matrix] = []
    leading = 0.0
    font: tuple[dict[int, str] | None, bool] = (None, False)
    arr: list[object] | None = None

    def move(tx: float, ty: float) -> None:
        nonlocal tm, lm
        a, b, c, d, e, f = lm
        lm = (a, b, c, d, e + tx * a + ty * c, f + tx * b + ty * d)
        tm = lm

    def advance_of(parts: list[object]) -> float | None:
        """Horizontal advance of a run in text space (None: the font has no widths)."""
        if glyphs is None:
            return None
        total = 0.0
        for p in parts:
            if isinstance(p, float):
                total -= p / 1000 * size
            elif isinstance(p, bytes):
                for code in p:
                    total += glyphs.get(code, 0.0) / 1000 * size + char_sp
                    total += word_sp if code == 32 else 0.0
        return total

    def user(x: float, y: float) -> tuple[float, float]:
        """A text-space point mapped through the current transformation matrix."""
        a, b, c, d, e, f = ctm
        return a * x + c * y + e, b * x + d * y + f

    def show(parts: list[object]) -> None:
        nonlocal tm
        text = "".join(_decode(p, *font) for p in parts if isinstance(p, bytes))
        adv = advance_of(parts) if advance else None
        end = None if adv is None else round(user(tm[4] + adv * tm[0], tm[5] + adv * tm[1])[0], 2)
        if text.strip():
            x, y = user(tm[4], tm[5])
            out.append(Text(round(x, 2), round(y, 2), text, page, end))
        if adv is not None:
            a, b, c, d, e, f = tm
            tm = (a, b, c, d, e + adv * a, f + adv * b)

    for kind, val in toks:
        if arr is not None:
            if kind == "end":
                stack.append(arr)
                arr = None
            elif kind in ("str", "num"):
                arr.append(val)
            continue
        if kind == "arr":
            arr = []
            continue
        if kind != "op":
            stack.append(val)
            continue
        op = str(val)
        nums = [v for v in stack if isinstance(v, float)]
        if op == "q":
            saved.append(ctm)
        elif op == "Q":
            ctm = saved.pop() if saved else ctm
        elif op == "cm" and len(nums) >= 6:
            ctm = _mul(tuple(nums[-6:]), ctm)  # type: ignore[arg-type]
        elif op == "Do" and stack and isinstance(stack[-1], str) and depth < MAX_FORM_DEPTH:
            form = res.form(str(stack[-1]).lstrip("/"))
            if form is not None:
                data, sub, matrix = form
                out += _run(_tokens(data), sub, page, _mul(matrix, ctm), depth + 1, advance)
        elif op == "BT":
            tm = lm = IDENTITY
        elif op == "Tm" and len(nums) >= 6:
            tm = lm = tuple(nums[-6:])  # type: ignore[assignment]
        elif op in ("Td", "TD") and len(nums) >= 2:
            if op == "TD":
                leading = -nums[-1]
            move(nums[-2], nums[-1])
        elif op == "TL" and nums:
            leading = nums[-1]
        elif op == "T*":
            move(0, -leading)
        elif op == "Tf" and len(stack) >= 2 and isinstance(stack[-2], str):
            font = res.fonts.get(str(stack[-2]).lstrip("/"), (None, False))
            glyphs = res.widths.get(str(stack[-2]).lstrip("/"))
            size = nums[-1] if nums else size
        elif op == "Tc" and nums:
            char_sp = nums[-1]
        elif op == "Tw" and nums:
            word_sp = nums[-1]
        elif op == "Tj" and stack and isinstance(stack[-1], bytes):
            show([stack[-1]])
        elif op == "TJ" and stack and isinstance(stack[-1], list):
            show(stack[-1])
        elif op in ("'", '"') and stack and isinstance(stack[-1], bytes):
            move(0, -leading)
            show([stack[-1]])
        stack = []
    return out


def pdf_table(pdf: bytes, header: str, tolerance: float = 2.0) -> list[list[str]]:
    """Rows of cell text for a table whose header line starts with the text `header`: the
    header row first, then each later line (same page order, top to bottom) split into the
    header's columns by x position. Lines on later pages are read with the same columns; a
    line repeating the header is dropped."""
    texts = page_texts(pdf)
    lines: dict[tuple[int, float], list[Text]] = {}
    for t in texts:
        key = next((k for k in lines if k[0] == t.page and abs(k[1] - t.y) <= tolerance), None)
        lines.setdefault(key or (t.page, t.y), []).append(t)
    ordered = [
        sorted(v, key=lambda t: t.x)
        for _, v in sorted(lines.items(), key=lambda kv: (kv[0][0], -kv[0][1]))
    ]
    head_at = next(
        (i for i, ln in enumerate(ordered) if ln[0].text.strip().startswith(header)), None
    )
    if head_at is None:
        return []
    head = ordered[head_at]
    starts = [t.x for t in head]
    names = [t.text.strip() for t in head]
    rows = [names]
    for ln in ordered[head_at + 1 :]:
        if [t.text.strip() for t in ln] == names:
            continue
        cells = [""] * len(starts)
        for t in ln:
            col = max((i for i, s in enumerate(starts) if s <= t.x + tolerance), default=0)
            cells[col] = (cells[col] + " " + t.text.strip()).strip()
        rows.append(cells)
    return rows


def flow_text(pdf: bytes, tolerance: float = 2.0, gap: float = 1.0, slack: float = 0.0) -> str:
    """A word-processor PDF's text as lines, with words rebuilt. Word processors split words
    into runs (for kerning) and position each run on its own, so runs on one baseline are
    joined with no separator unless the next one starts more than `gap` points past where
    the previous one ends, allowing `slack` (a fraction of the previous run's width) for
    the measuring error that grows along a run (Word lays runs out with its own metrics, so
    some documents drift by a few percent: PBSO's notices need gap 0.3, slack 0.035). No
    space goes before a run that starts with , . ; : ) or -; a run whose previous run's end
    is unknown gets a space. Lines are joined by newlines, top to bottom, page by page."""
    lines: list[list[Text]] = []
    for t in sorted(page_texts(pdf, advance=True), key=lambda t: (t.page, -t.y, t.x)):
        if lines and lines[-1][0].page == t.page and abs(lines[-1][0].y - t.y) <= tolerance:
            lines[-1].append(t)
        else:
            lines.append([t])
    out: list[str] = []
    for line in lines:
        parts: list[str] = []
        prev: Text | None = None
        for t in sorted(line, key=lambda t: t.x):
            if (
                prev is not None
                and not t.text.startswith((",", ".", ";", ":", ")", "-"))
                and (prev.end is None or t.x - prev.end > gap + slack * (prev.end - prev.x))
            ):
                parts.append(" ")
            parts.append(t.text)
            prev = t
        out.append(" ".join("".join(parts).split()))
    return "\n".join(x for x in out if x)


def pdf_text(pdf: bytes) -> str:
    """All text runs of the PDF in page order, top to bottom, joined by spaces."""
    texts = sorted(page_texts(pdf), key=lambda t: (t.page, -t.y, t.x))
    return " ".join(" ".join(t.text for t in texts).split())
