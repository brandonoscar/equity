"""equity.documents: pages are scrubbed before they are stored, searched by phrase, and a page
(with its neighbours) is returned small. All names and numbers here are made up."""

from __future__ import annotations

from pathlib import Path

import pytest

from equity import documents as D
from equity.privacy import FILTER_VERSION

from ._mkpdf import build_pdf


def _store(tmp_path: Path) -> tuple[D.Document, D.Document]:
    d1 = build_pdf(
        [
            "IN THE DISTRICT COURT of the county, first page.",
            "The parties are jointly and severally liable. SSN 000-00-0000 is on file.",
            None,  # a scan: no text layer
        ]
    )
    d2 = build_pdf(
        [
            "Promissory note bearing interest at 7.5 percent per annum.",
            "The guarantor TESTOWNER ANN is bound. Birthdate: 1/2/1970 of record.",
        ]
    )
    doc1 = D.add_pdf(
        d1,
        source="us.govinfo.opinions",
        url="https://x.test/a.pdf",
        case_uid="UT-CV-1",
        root=tmp_path,
    )
    doc2 = D.add_pdf(d2, source="us.govinfo.opinions", url="https://x.test/b.pdf", root=tmp_path)
    D.build_index(root=tmp_path)
    return doc1, doc2


def test_find_lands_on_the_right_page_with_a_reference(tmp_path: Path) -> None:
    doc1, _ = _store(tmp_path)
    hits = D.find("jointly and severally liable", root=tmp_path)
    assert hits and hits[0].document_uid == doc1.document_uid
    assert hits[0].page_no == 2
    assert hits[0].reference == "case UT-CV-1"
    assert "jointly and severally" in hits[0].quote


def test_stored_pages_have_no_leak(tmp_path: Path) -> None:
    doc1, doc2 = _store(tmp_path)
    p = D.page(doc1.document_uid, 2, around=1, root=tmp_path)
    assert "000-00-0000" not in p
    assert "jointly and severally" in p  # the surrounding text is kept
    assert "[no text layer; page needs OCR]" in D.page(doc1.document_uid, 3, root=tmp_path)
    assert "1/2/1970" not in D.page(doc2.document_uid, 2, root=tmp_path)


def test_page_stays_small(tmp_path: Path) -> None:
    big = build_pdf([" ".join(f"word{i}" for i in range(5000))])
    doc = D.add_pdf(big, source="us.govinfo.opinions", root=tmp_path)
    out = D.page(doc.document_uid, 1, root=tmp_path)
    assert len(out) < 4000  # ~1,000 tokens
    assert out.rstrip().endswith("...")


def test_filter_version_is_stored(tmp_path: Path) -> None:
    import duckdb

    doc1, _ = _store(tmp_path)
    con = duckdb.connect()
    versions = con.execute(
        "SELECT DISTINCT filter_version FROM read_parquet(?)",
        [str(tmp_path / "pages" / f"{doc1.document_uid}.parquet")],
    ).fetchall()
    con.close()
    assert versions == [(FILTER_VERSION,)]


def test_extracted_facts_quote_the_page_verbatim() -> None:
    text = (
        "IN THE THIRD JUDICIAL DISTRICT COURT, STATE OF UTAH\n"
        "EXAMPLE CREDIT LLC, Plaintiff, vs. Case No. 269900001\n"
        "The defendants are jointly and severally liable on the note.\n"
        "The note bears interest at the rate of 7.5% per annum.\n"
        "Principal balance $12,345.67 and Total Judgment $14,000.00.\n"
        "TESTOWNER signed as guarantor of the debt.\n"
        "Recorded at Book 1234, Page 56 of the county records.\n"
    )
    facts = D.extract_facts(text, 3)
    got = {f.field for f in facts}
    assert {
        "case_number",
        "joint_and_several",
        "interest_rate",
        "amount",
        "guarantor",
        "book_page",
    } <= got
    for f in facts:
        assert f.page_no == 3
        assert f.quote in " ".join(text.split()) or f.quote in text  # the words are from the page
    by = {f.field: f for f in facts}
    assert by["case_number"].value == "269900001"
    assert by["interest_rate"].value == "7.5%"
    assert by["book_page"].value == "Book 1234 Page 56"
    assert any(f.field == "amount" and f.value == "$14,000.00" for f in facts)


def test_facts_find_nothing_in_plain_text() -> None:
    assert D.extract_facts("A paragraph about the weather and nothing else.", 1) == []


def test_facts_from_a_stored_document(tmp_path: Path) -> None:
    pdf = build_pdf(
        [
            "Header here. Case No. 269900001 is the matter.",
            "The parties are jointly and severally liable for the whole sum.",
        ]
    )
    doc = D.add_pdf(pdf, source="us.govinfo.USCOURTS", root=tmp_path)
    fs = D.facts(doc.document_uid, root=tmp_path)
    assert {f.field for f in fs} == {"case_number", "joint_and_several"}
    assert any(f.page_no == 2 and f.field == "joint_and_several" for f in fs)


def test_utah_is_civil_only() -> None:
    assert D.utah_case_is_civil("269900001")  # third digit 9: debt collection
    assert D.utah_case_is_civil("26-00-12345")  # third digit 0: other civil, punctuation ignored
    assert not D.utah_case_is_civil("261700001")  # third digit 1: not civil
    assert not D.utah_case_is_civil("264500001")  # third digit 4: domestic
    assert not D.utah_case_is_civil("26")  # too short to tell


def test_utah_text_is_gated_off(tmp_path: Path) -> None:
    assert D.UTAH_TEXT_ENABLED is False
    data = build_pdf(["A Utah judgment paper"])
    with pytest.raises(PermissionError):
        D.store_utah_pages(data, case_number="269900001", root=tmp_path)
    assert not (tmp_path / "pages").exists()  # nothing was stored


def test_fifty_known_phrases_each_land_on_their_page(tmp_path: Path) -> None:
    # One unique phrase per page across a 50-page document; each must be found on its own page.
    phrases = [f"the distinctive marker phrase alpha{i} bravo{i} for this page" for i in range(50)]
    doc = D.add_pdf(build_pdf(list(phrases)), source="us.govinfo.opinions", root=tmp_path)
    D.build_index(root=tmp_path)
    for i, phrase in enumerate(phrases, start=1):
        hits = D.find(phrase, root=tmp_path)
        assert hits, f"no hit for page {i}"
        assert hits[0].document_uid == doc.document_uid
        assert hits[0].page_no == i, f"phrase for page {i} landed on page {hits[0].page_no}"
