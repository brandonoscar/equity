"""equity.pdf_text: pages are read with pdfminer; a page with no text layer is marked needs_ocr."""

from __future__ import annotations

from equity.pdf_text import NEEDS_OCR, PDFMINER, count_pages, read_pages

from ._mkpdf import build_pdf


def test_text_pages_and_a_scan() -> None:
    data = build_pdf(["First page text here", None, "Third page text here"])
    assert count_pages(data) == 3
    pages = read_pages(data)
    assert [(p.page_no, p.method) for p in pages] == [
        (1, PDFMINER),
        (2, NEEDS_OCR),
        (3, PDFMINER),
    ]
    assert "First page text" in pages[0].text
    assert pages[1].text == ""
    assert "Third page text" in pages[2].text


def test_a_document_with_no_text_layer_is_all_ocr() -> None:
    pages = read_pages(build_pdf([None, None]))
    assert [p.method for p in pages] == [NEEDS_OCR, NEEDS_OCR]
    assert all(p.text == "" for p in pages)


def test_garbage_is_not_fatal() -> None:
    assert read_pages(b"not a pdf at all") == []
    assert count_pages(b"not a pdf at all") == 0
