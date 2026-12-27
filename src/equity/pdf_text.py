"""Read a PDF's text, page by page, with pdfminer.six.

No PyMuPDF (its licence and a bundled library break the project's rules), and no OCR: a page with
no text layer is a scan, and it is marked ``needs_ocr`` with empty text rather than guessed at.
The text here is raw; the caller runs it through equity.privacy before it is stored."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from io import BytesIO

from pdfminer.high_level import extract_pages
from pdfminer.layout import LAParams, LTTextContainer
from pdfminer.pdfpage import PDFPage

# How a page's text was obtained. 'needs_ocr' is a page with no text layer; no OCR is run on it.
PDFMINER = "pdfminer"
NEEDS_OCR = "needs_ocr"


@dataclass(frozen=True)
class Page:
    page_no: int  # 1-based, as a reader counts pages
    text: str  # '' when the page had no text layer
    method: str  # PDFMINER or NEEDS_OCR


def _layout_text(layout: Iterator[object]) -> str:
    parts = [el.get_text() for el in layout if isinstance(el, LTTextContainer)]
    return "".join(parts).strip()


def count_pages(data: bytes) -> int:
    """Pages in the PDF, read from its own page tree (not from how many we could extract).

    0 if the file cannot be parsed at all, matching read_pages."""
    n = 0
    try:
        for _ in PDFPage.get_pages(BytesIO(data)):
            n += 1
    except Exception:
        return n
    return n


def read_pages(data: bytes) -> list[Page]:
    """One Page per page of the PDF. A page we cannot read text from is marked NEEDS_OCR with ''.

    If pdfminer cannot parse the file at all, the pages read so far are returned (empty if none),
    so a single bad page never loses the whole document."""
    pages: list[Page] = []
    try:
        for i, layout in enumerate(extract_pages(BytesIO(data), laparams=LAParams()), start=1):
            try:
                text = _layout_text(iter(layout))
            except Exception:
                text = ""
            pages.append(
                Page(i, text, PDFMINER) if text else Page(i, "", NEEDS_OCR)
            )
    except Exception:
        return pages
    return pages
