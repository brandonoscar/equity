"""pdf_drop_struck: text with a line drawn through it is left out; other lines leave it alone."""

from __future__ import annotations

import pytest

from equity.adapters.pdf_table import page_texts, pdf_engine

LIST = b"""BT /F1 10 Tf 1 0 0 1 50 700 Tm (OPEN) Tj ET
BT /F1 10 Tf 1 0 0 1 50 680 Tm (PAID) Tj ET
BT /F1 10 Tf 1 0 0 1 50 660 Tm (UNDERLINED) Tj ET
BT /F1 10 Tf 1 0 0 1 50 640 Tm (BOXED) Tj ET
48 683 m 78 683 l S
48 658.5 m 120 658.5 l S
40 636 200 14 re S
"""


def _pdf(content: bytes) -> bytes:
    objs = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
        b"/Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length %d >>\nstream\n%s\nendstream" % (len(content), content),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out, at = b"%PDF-1.4\n", []
    for n, body in enumerate(objs, 1):
        at.append(len(out))
        out += b"%d 0 obj\n%s\nendobj\n" % (n, body)
    table = b"".join(b"%010d 00000 n \n" % x for x in at)
    end = b"trailer << /Size 6 /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF" % len(out)
    return out + b"xref\n0 6\n0000000000 65535 f \n" + table + end


def _read(drop: bool) -> list[str]:
    with pdf_engine("pdfminer", drop_struck=drop):
        return [t.text for t in page_texts(_pdf(LIST))]


def test_only_the_crossed_out_text_is_left_out() -> None:
    assert _read(drop=False) == ["OPEN", "PAID", "UNDERLINED", "BOXED"]
    assert _read(drop=True) == ["OPEN", "UNDERLINED", "BOXED"]


def test_the_builtin_reader_refuses_it() -> None:
    with (
        pytest.raises(ValueError, match="drop_struck needs"),
        pdf_engine("builtin", drop_struck=True),
    ):
        pass
