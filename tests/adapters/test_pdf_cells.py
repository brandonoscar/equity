"""pdfplumber reading (equity.adapters.pdf_cells, pdf_engine: pdfplumber): runs, glyph-exact
column cuts, ruled tables with wrapped cells, several pages, and the switched sources.

Every PDF here is synthetic: Helvetica text placed with Td (pdfminer.six knows its widths),
ruling lines drawn with re, and made-up names."""

from __future__ import annotations

import zlib
from typing import Any

import pytest
from pdfminer.fontmetrics import FONT_METRICS

from equity.adapters.pdf_cells import cell_lines, plumber_texts, ruled_lines
from equity.adapters.pdf_lists import pdf_rows
from equity.adapters.pdf_table import pdf_engine, pdf_table

Op = tuple[float, float, str] | tuple[float, float, float, float]
WIDTHS: dict[str, int] = FONT_METRICS["Helvetica"][1]  # glyph advances, 1/1000 em


def _esc(text: str) -> str:
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _doc(pages: list[list[Op]], size: float = 9.0, box: str = "0 0 792 612",
         kern: bool = False) -> bytes:  # fmt: skip
    """A PDF with one page per list: (x, y, text) is text at (x, y) in Helvetica; (x, y, w, h)
    is a rectangle stroked as ruling lines. kern: each line's texts are drawn as one TJ
    string array, later texts placed by negative kerning from the first (as a report writer
    that draws a whole line at once does), so the built-in reader sees one run."""
    objs: dict[int, bytes] = {1: b"<</Type/Catalog/Pages 2 0 R>>",
                              3: b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica"
                                 b"/Encoding/WinAnsiEncoding>>"}  # fmt: skip
    kids = []
    for i, ops in enumerate(pages):
        page_no, content_no = 4 + 2 * i, 5 + 2 * i
        kids.append(page_no)
        body = []
        texts = [o for o in ops if len(o) == 3]
        for x, y, w, h in (o for o in ops if len(o) == 4):
            body.append(f"{x} {y} {w} {h} re S")
        if kern:
            lines: dict[float, list[tuple[float, str]]] = {}
            for x, y, text in texts:
                lines.setdefault(float(y), []).append((float(x), str(text)))
            for y, row in lines.items():
                row.sort()
                parts: list[str] = []
                at = row[0][0]
                for x, text in row:
                    if parts:
                        parts.append(f"{-(x - at) * 1000 / size:.1f}")
                    parts.append(f"({_esc(text)})")
                    at = x + sum(WIDTHS.get(ch, 556) for ch in text) / 1000 * size
                body.append(f"BT /F1 {size} Tf {row[0][0]} {y} Td [{' '.join(parts)}] TJ ET")
        else:
            for x, y, text in texts:
                body.append(f"BT /F1 {size} Tf {x} {y} Td ({_esc(str(text))}) Tj ET")
        stream = zlib.compress("\n".join(body).encode("latin-1"))
        objs[content_no] = (b"<</Length %d/Filter/FlateDecode>>stream\n" % len(stream)
                            + stream + b"\nendstream")  # fmt: skip
        objs[page_no] = (f"<</Type/Page/Parent 2 0 R/MediaBox[{box}]"
                         f"/Resources<</Font<</F1 3 0 R>>>>/Contents {content_no} 0 R>>"
                         ).encode()  # fmt: skip
    objs[2] = (f"<</Type/Pages/Count {len(kids)}/Kids[{' '.join(f'{k} 0 R' for k in kids)}]>>"
               ).encode()  # fmt: skip
    out = bytearray(b"%PDF-1.4\n")
    offsets = {}
    for n in sorted(objs):
        offsets[n] = len(out)
        out += b"%d 0 obj\n" % n + objs[n] + b"\nendobj\n"
    xref = len(out)
    size_n = max(objs) + 1
    out += b"xref\n0 %d\n0000000000 65535 f \n" % size_n
    for n in range(1, size_n):
        out += b"%010d 00000 n \n" % offsets.get(n, 0)
    out += b"trailer <</Size %d/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF\n" % (size_n, xref)
    return bytes(out)


def test_runs_keep_blanks_split_at_gaps_and_use_page_coordinates() -> None:
    # A media box that does not start at 0,0: x stays where Td put it, as the built-in reader
    # gives it, so a source's configured cuts mean the same under either engine.
    pdf = _doc([[(40, 500, "Taxpayer Name"), (200, 500, "City"), (40, 488, "ACME  LLC")]],
               box="-12 -12 600 780")  # fmt: skip
    runs = plumber_texts(pdf)
    assert [(t.x, t.text, t.page) for t in runs] == [
        (40.0, "Taxpayer Name", 0), (200.0, "City", 0), (40.0, "ACME LLC", 0)]  # fmt: skip
    assert all(t.end is not None and t.end > t.x for t in runs)
    assert runs[0].y == runs[1].y > runs[2].y
    assert plumber_texts(b"not a pdf") == []
    assert cell_lines(b"not a pdf", [1.0]) == ruled_lines(b"%PDF-1.4 junk", 2) == []


def test_columns_drawn_as_one_string_come_apart() -> None:
    """A report writer drawing a whole line as one TJ: the built-in reader returns one run
    (every cell in the first column); pdfplumber splits it at the gaps."""
    ops: list[Op] = [(40, 500, "Taxpayer Name"), (220, 500, "Address"),
                     (400, 500, "Liability"), (40, 488, "ACME LLC"), (220, 488, "1 MAIN ST"),
                     (400, 488, "$1,000.00"), (40, 476, "BEE INC"), (220, 476, "2 OAK AVE"),
                     (400, 476, "$5.00")]  # fmt: skip
    pdf = _doc([ops], kern=True)
    glued = pdf_table(pdf, "Taxpayer Name")
    assert len(glued[0]) == 1  # one header cell: the built-in reader sees one run per line
    with pdf_engine("pdfplumber"):
        assert pdf_table(pdf, "Taxpayer Name") == [
            ["Taxpayer Name", "Address", "Liability"],
            ["ACME LLC", "1 MAIN ST", "$1,000.00"],
            ["BEE INC", "2 OAK AVE", "$5.00"]]  # fmt: skip


def test_cuts_split_glyph_by_glyph_where_runs_would_go_whole() -> None:
    """A bill printed hard against its parcel (a blank, then the digits, from x 90.1) starts
    left of the cut at x 92: by run start the whole string lands in the parcel column; by
    glyph centre the digits land in the bill column, where they are printed."""
    ops: list[Op] = [(40, 500, "PARCEL"), (102, 500, "BILL"), (200, 500, "OWNER"),
                     (40, 488, "0902501070"), (90.1, 488, " 2025000007098"),
                     (200, 488, "TESTOWNER A")]  # fmt: skip
    pdf = _doc([ops])
    names = ["parcel", "bill", "owner"]
    by_run = pdf_rows(pdf, names, [92, 190], "PARCEL")
    with pdf_engine("pdfplumber"):
        by_glyph = pdf_rows(pdf, names, [92, 190], "PARCEL")
    assert by_run == [{"parcel": "0902501070 2025000007098", "bill": "", "owner": "TESTOWNER A"}]
    assert by_glyph == [{"parcel": "0902501070", "bill": "2025000007098", "owner": "TESTOWNER A"}]


def test_cells_across_pages_with_repeated_headers_and_a_wrapped_name() -> None:
    head: list[Op] = [(40, 560, "LIST OF OWNERS"), (40, 540, "NAME"), (200, 540, "CITY")]
    p1: list[Op] = [*head, (40, 528, "ANN ROE"), (200, 528, "DOVER"),
                    (40, 516, "SMITH FAMILY TRUST OF"), (200, 516, "LEWES"),
                    (40, 504, "THE YEAR 2001")]  # fmt: skip
    p2: list[Op] = [(40, 540, "NAME"), (200, 540, "CITY"), (40, 528, "BOB LEE"),
                    (200, 528, "MILFORD")]  # fmt: skip
    pdf = _doc([p1, p2])
    lines = cell_lines(pdf, [190])
    assert [(p, cells) for p, _, cells in lines][:3] == [
        (0, ["LIST OF OWNERS", ""]), (0, ["NAME", "CITY"]), (0, ["ANN ROE", "DOVER"])]  # fmt: skip
    with pdf_engine("pdfplumber"):
        rows = pdf_rows(pdf, ["name", "city"], [190], "NAME", wrap="name")
    assert rows == [{"name": "ANN ROE", "city": "DOVER"},
                    {"name": "SMITH FAMILY TRUST OF THE YEAR 2001", "city": "LEWES"},
                    {"name": "BOB LEE", "city": "MILFORD"}]  # fmt: skip


def _ruled_page(top: float) -> list[Op]:
    """A 3-column table with ruling lines: a header row, a row whose owner cell wraps onto
    two lines, and a plain row; plus a 1-column title box above it."""
    rows = [(top, 20.0), (top - 20, 26.0), (top - 46, 20.0)]
    ops: list[Op] = [(36, top + 30, 300, 20), (40, top + 36, "EXCESS FUNDS LIST")]
    for y, h in rows:
        for x, w in ((36, 100), (136, 200), (336, 100)):
            ops.append((x, y - h, w, h))
    ops += [(40, top - 14, "Parcel"), (140, top - 14, "Owner"), (340, top - 14, "Excess"),
            (40, top - 32, "12-345"), (140, top - 30, "TESTOWNER JANE AND"),
            (140, top - 40, "TESTOWNER JOHN"), (340, top - 32, "$4,500.00"),
            (40, top - 60, "12-346"), (140, top - 60, "ACME LLC"),
            (340, top - 60, "$75.10")]  # fmt: skip
    return ops


def test_ruled_tables_read_drawn_rows_and_wrapped_cells() -> None:
    pdf = _doc([_ruled_page(500), _ruled_page(400)])
    names = ["parcel", "owner", "excess"]
    lines = ruled_lines(pdf, 3)
    assert [p for p, _, _ in lines] == [0, 0, 0, 1, 1, 1]  # the title box (1 column) is skipped
    with pdf_engine("pdfplumber"):
        rows = pdf_rows(pdf, names, [], "Parcel", ruled=True,
                        require={"excess": r"\.[0-9]{2}$"})  # fmt: skip
    want = [{"parcel": "12-345", "owner": "TESTOWNER JANE AND TESTOWNER JOHN",
             "excess": "$4,500.00"},
            {"parcel": "12-346", "owner": "ACME LLC", "excess": "$75.10"}]  # fmt: skip
    assert rows == want * 2
    # By text lines, the wrapped owner is two lines and the second, with no parcel, is lost.
    with pdf_engine("pdfplumber"):
        cut = pdf_rows(pdf, names, [136, 336], "Parcel")
    assert [r["owner"] for r in cut] == ["TESTOWNER JANE AND", "ACME LLC"] * 2
    with pytest.raises(ValueError, match="one more name"):
        pdf_rows(pdf, names, [], "Parcel")


# --- the switched sources, through their own configs ------------------------------------


def _rows_of(source_id: str, pdf: bytes) -> list[dict[str, Any]]:
    from equity.adapters.registry import by_source_id

    adapter: Any = by_source_id(source_id)()
    rows: list[dict[str, Any]] = adapter._file_rows(pdf)
    return rows


# The Delaware lists' layout (2nd quarter 2026): a title block, the header, then one line per
# taxpayer drawn as one string, a '$' far left of its amount.
DE_PERSONAL: list[Op] = [
    (353, 1180, "Personal Tax Delinquencies"), (352, 1158, "Balance as of 06/30/2026"),
    (52, 1146, "Taxpayer Name"), (239, 1146, "Address"), (355, 1146, "City"), (421, 1146, "ST"),
    (460, 1146, "Zip"), (530, 1146, "Taxpayer Liability"),
    (52, 1134, "TESTOWNER ONE"), (239, 1134, "1 TEST ST"), (355, 1134, "DOVER"),
    (421, 1134, "DE"), (460, 1134, "19901-0001"), (532, 1134, "$"), (575, 1134, "99,575.60"),
    (52, 1122, "TESTOWNER TWO"), (239, 1122, "PO BOX 2"), (355, 1122, "NEWARK"),
    (421, 1122, "MD"), (460, 1122, "21901-0002"), (532, 1122, "$"), (584, 1122, "1,553.75"),
]  # fmt: skip
DE_BUSINESS: list[Op] = [
    (356, 1180, "Business Tax Delinquencies"), (356, 1158, "Balance as of 06/30/2026"),
    (52, 1146, "Taxpayer Name"), (189, 1146, "Address"), (331, 1146, "Address 2"),
    (421, 1146, "City"), (497, 1146, "ST"), (562, 1146, "Zip"), (630, 1146, "Country"),
    (668, 1146, "Taxpayer Liability"),
    (52, 1134, "TESTOWNER A LLC"), (189, 1134, "30 TEST DR"), (331, 1134, "NULL"),
    (421, 1134, "NEWARK"), (497, 1134, "DE"), (562, 1134, "19711-0001"), (630, 1134, "US"),
    (698, 1134, "$31,998.26"),
    (52, 1122, "TESTOWNER B INC"), (189, 1122, "PO BOX 3"), (331, 1122, "STE 4"),
    (421, 1122, "MILTON"), (497, 1122, "DE"), (562, 1122, "19968-0003"), (630, 1122, "US"),
    (702, 1122, "$9,639.00"),
]  # fmt: skip


@pytest.mark.parametrize(
    ("source_id", "ops", "want"),
    [
        ("de.revenue.top_delinquent_personal", DE_PERSONAL,
         {"taxpayer_name": "TESTOWNER ONE", "address": "1 TEST ST", "city": "DOVER",
          "st": "DE", "zip": "19901-0001", "taxpayer_liability": "$ 99,575.60",
          "balance_as_of": "2026-06-30"}),
        ("de.revenue.top_delinquent_business", DE_BUSINESS,
         {"taxpayer_name": "TESTOWNER A LLC", "address": "30 TEST DR", "address_2": "NULL",
          "city": "NEWARK", "st": "DE", "zip": "19711-0001", "country": "US",
          "taxpayer_liability": "$31,998.26", "balance_as_of": "2026-06-30"}),
    ],
)  # fmt: skip
def test_delaware_lists_drawn_line_by_line_read_every_column(
    source_id: str, ops: list[Op], want: dict[str, str]
) -> None:
    pdf = _doc([ops], box="0 0 792 1224", kern=True)
    rows = _rows_of(source_id, pdf)
    assert len(rows) == 2
    assert {k: rows[0].get(k) for k in want} == want
    assert all(len([v for v in r.values() if v]) == len(want) for r in rows)
