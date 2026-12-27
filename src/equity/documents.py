"""Make documents searchable, page by page, with no AI.

A PDF is read with equity.pdf_text (pdfminer), each page's text is run through
equity.privacy.strip_private(prose=True) BEFORE anything is stored, and the pages are kept in
Parquet under data/derived/documents/ (git-ignored, because the repository is public). A local
SQLite FTS5 index is built from the Parquet for fast phrase search. The PDF itself is never
stored: only its text, page by page.

The Parquet mirrors the document and document_page tables (schema migration V0064). One file per
document under meta/ and pages/, so a court paper can be removed later by deleting its pages file
while its meta row stays as a record that it was read.

CLI:
  add    --source S [--url U] [--case C | --instrument I] [--obtained download] FILE ...
  index                                       rebuild the FTS5 index from the Parquet pages
  find   "a phrase" [--limit N]               a short quote, the reference, and the page
  page   DOCUMENT_UID --page N [--around 1]   a page and its neighbours (kept under ~1000 tokens)
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import duckdb

from equity import pdf_text
from equity.privacy import FILTER_VERSION, strip_private

ROOT = Path("data/derived/documents")
OBTAINED = ("download", "bulk", "api", "manual")
# ~4 chars a token; a find hit's quote and a page answer both stay well under 1,000 tokens.
_PAGE_CHARS = 3600


@dataclass(frozen=True)
class Document:
    document_uid: str
    source: str
    case_uid: str | None
    instrument_uid: str | None
    url: str | None
    file_sha256: str
    page_count: int
    obtained: str
    retrieved_at: datetime


def _uid(source: str, url: str, file_sha256: str) -> str:
    return hashlib.sha256(f"{source}\x00{url}\x00{file_sha256}".encode()).hexdigest()[:32]


def _con() -> duckdb.DuckDBPyConnection:
    con = duckdb.connect()
    con.execute("SET TimeZone = 'UTC'")
    return con


def add_pdf(
    data: bytes,
    *,
    source: str,
    url: str | None = None,
    case_uid: str | None = None,
    instrument_uid: str | None = None,
    obtained: str = "download",
    retrieved_at: datetime | None = None,
    root: Path = ROOT,
) -> Document:
    """Read a PDF, scrub every page, and store the pages. Returns the document row."""
    if obtained not in OBTAINED:
        raise ValueError(f"obtained must be one of {OBTAINED}, got {obtained!r}")
    file_sha256 = hashlib.sha256(data).hexdigest()
    uid = _uid(source, url or "", file_sha256)
    when = retrieved_at or datetime.now(UTC)
    pages = pdf_text.read_pages(data)
    doc = Document(
        document_uid=uid,
        source=source,
        case_uid=case_uid,
        instrument_uid=instrument_uid,
        url=url,
        file_sha256=file_sha256,
        page_count=pdf_text.count_pages(data),
        obtained=obtained,
        retrieved_at=when,
    )
    (root / "meta").mkdir(parents=True, exist_ok=True)
    (root / "pages").mkdir(parents=True, exist_ok=True)
    con = _con()
    con.execute(
        "CREATE TABLE m (document_uid VARCHAR, source VARCHAR, case_uid VARCHAR, "
        "instrument_uid VARCHAR, url VARCHAR, file_sha256 VARCHAR, page_count INTEGER, "
        "obtained VARCHAR, retrieved_at TIMESTAMPTZ)"
    )
    con.execute(
        "INSERT INTO m VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [uid, source, case_uid, instrument_uid, url, file_sha256, doc.page_count, obtained, when],
    )
    con.execute("COPY m TO ? (FORMAT PARQUET)", [str(root / "meta" / f"{uid}.parquet")])
    con.execute(
        "CREATE TABLE p (row_id VARCHAR, document_uid VARCHAR, page_no INTEGER, text VARCHAR, "
        "method VARCHAR, filter_version VARCHAR)"
    )
    for pg in pages:
        clean = strip_private(pg.text, prose=True) if pg.text else ""
        con.execute(
            "INSERT INTO p VALUES (?, ?, ?, ?, ?, ?)",
            [f"{uid}:{pg.page_no}", uid, pg.page_no, clean, pg.method, FILTER_VERSION],
        )
    con.execute("COPY p TO ? (FORMAT PARQUET)", [str(root / "pages" / f"{uid}.parquet")])
    con.close()
    return doc


def build_index(root: Path = ROOT) -> int:
    """Rebuild the SQLite FTS5 index from the Parquet pages. Returns the page count indexed."""
    index = root / "index.sqlite"
    index.parent.mkdir(parents=True, exist_ok=True)
    if index.exists():
        index.unlink()
    db = sqlite3.connect(index)
    db.execute(
        "CREATE VIRTUAL TABLE page_fts USING fts5("
        "text, document_uid UNINDEXED, page_no UNINDEXED, tokenize='porter unicode61')"
    )
    db.execute(
        "CREATE TABLE doc (document_uid TEXT PRIMARY KEY, source TEXT, url TEXT, "
        "case_uid TEXT, instrument_uid TEXT)"
    )
    con = _con()
    pages = list((root / "pages").glob("*.parquet"))
    n = 0
    if pages:
        rows = con.execute(
            "SELECT text, document_uid, page_no FROM read_parquet(?) WHERE text <> ''",
            [[str(p) for p in pages]],
        ).fetchall()
        db.executemany("INSERT INTO page_fts (text, document_uid, page_no) VALUES (?, ?, ?)", rows)
        n = len(rows)
    metas = list((root / "meta").glob("*.parquet"))
    if metas:
        drows = con.execute(
            "SELECT document_uid, source, url, case_uid, instrument_uid FROM read_parquet(?)",
            [[str(p) for p in metas]],
        ).fetchall()
        db.executemany("INSERT OR REPLACE INTO doc VALUES (?, ?, ?, ?, ?)", drows)
    con.close()
    db.commit()
    db.close()
    return n


def _match(query: str) -> str:
    # A phrase query, so a known phrase lands on the page that holds it; quotes are the FTS5
    # phrase delimiter, so drop any the caller typed.
    return '"' + query.replace('"', " ").strip() + '"'


@dataclass(frozen=True)
class Hit:
    document_uid: str
    page_no: int
    quote: str
    source: str
    reference: str


def _reference(
    source: str, url: str | None, case_uid: str | None, instrument_uid: str | None, uid: str
) -> str:
    if case_uid:
        return f"case {case_uid}"
    if instrument_uid:
        return f"instrument {instrument_uid}"
    return url or f"{source}:{uid}"


def find(query: str, *, limit: int = 5, root: Path = ROOT) -> list[Hit]:
    index = root / "index.sqlite"
    if not index.exists():
        raise FileNotFoundError(f"no index at {index}; run 'documents index' first")
    db = sqlite3.connect(index)
    db.row_factory = sqlite3.Row
    hits: list[Hit] = []
    rows = db.execute(
        "SELECT document_uid, page_no, snippet(page_fts, 0, '[', ']', ' ... ', 14) AS quote "
        "FROM page_fts WHERE page_fts MATCH ? ORDER BY rank LIMIT ?",
        [_match(query), limit],
    ).fetchall()
    for r in rows:
        meta = db.execute(
            "SELECT source, url, case_uid, instrument_uid FROM doc WHERE document_uid = ?",
            [r["document_uid"]],
        ).fetchone()
        source = meta["source"] if meta else ""
        ref = _reference(
            source,
            meta["url"] if meta else None,
            meta["case_uid"] if meta else None,
            meta["instrument_uid"] if meta else None,
            r["document_uid"],
        )
        hits.append(Hit(r["document_uid"], r["page_no"], " ".join(r["quote"].split()), source, ref))
    db.close()
    return hits


def page(document_uid: str, page_no: int, *, around: int = 0, root: Path = ROOT) -> str:
    """The text of one page and `around` neighbours on each side, kept under ~1,000 tokens."""
    pf = root / "pages" / f"{document_uid}.parquet"
    if not pf.exists():
        raise FileNotFoundError(f"no pages for {document_uid}")
    con = _con()
    rows = con.execute(
        "SELECT page_no, text, method FROM read_parquet(?) "
        "WHERE page_no BETWEEN ? AND ? ORDER BY page_no",
        [str(pf), page_no - around, page_no + around],
    ).fetchall()
    con.close()
    budget = _PAGE_CHARS
    out: list[str] = []
    for pn, text, method in rows:
        body = text if method == pdf_text.PDFMINER else "[no text layer; page needs OCR]"
        if len(body) > budget:
            body = body[:budget].rstrip() + " ..."
        out.append(f"--- page {pn} ---\n{body}")
        budget -= len(body)
        if budget <= 0:
            break
    return "\n\n".join(out)


# --- Facts, each with the exact words it came from --------------------------------------------
# Deterministic extractors (no AI). Each returns the field's value and the verbatim span of the
# page it was read from, so a reader can check it. A field is only worth publishing once a
# hand-check of its quotes is right at least 95% of the time (see the PR).


@dataclass(frozen=True)
class Fact:
    field: str
    value: str
    page_no: int
    quote: str  # a verbatim slice of the page


def _line(text: str, start: int, end: int) -> str:
    a = text.rfind("\n", 0, start) + 1
    b = text.find("\n", end)
    return " ".join(text[a : (b if b != -1 else len(text))].split())


# A federal docket number (6:24-cv-00199) or a state 'Case No. 269900001'.
_CASE = re.compile(r"\b\d:\d{2}-[a-z]{2}-\d{4,5}\b|\bcase\s+no\.?\s*([0-9]{6,})\b", re.I)
_JAS = re.compile(r"jointly\s+and\s+severally", re.I)
# A rate only when the words make it interest: 'interest ... 7.5%', '7.5% per annum'.
_RATE = re.compile(
    r"(?:interest[^.\n]{0,40}?|rate\s+of\s+)(\d{1,2}(?:\.\d+)?)\s*(?:%|percent)"
    r"|(\d{1,2}(?:\.\d+)?)\s*(?:%|percent)\s+per\s+annum",
    re.I,
)
_AMOUNT = re.compile(
    r"(?:total\s+judgment|principal(?:\s+(?:sum|amount|balance))?|judgment"
    r"(?:\s+(?:amount|in\s+the\s+(?:amount|sum)\s+of))?|awarded)\D{0,24}?\$\s?([\d,]+(?:\.\d{2})?)",
    re.I,
)
_GUARANTOR = re.compile(r"\bguarant(?:or|ors|y|ied|ees?)\b", re.I)
_BOOK_PAGE = re.compile(
    r"\b(?:book|bk|vol(?:ume)?)\.?\s*(\d+)[,\s]+(?:page|pg|pp)\.?\s*(\d+)\b", re.I
)


def extract_facts(text: str, page_no: int) -> list[Fact]:
    """Every fact the extractors find on one page, each with the words it came from."""
    out: list[Fact] = []
    for m in _CASE.finditer(text):
        out.append(Fact("case_number", m.group(1) or m.group(0), page_no, _line(text, *m.span())))
    for m in _JAS.finditer(text):
        out.append(Fact("joint_and_several", "true", page_no, _line(text, *m.span())))
    for m in _RATE.finditer(text):
        out.append(
            Fact("interest_rate", (m.group(1) or m.group(2)) + "%", page_no, _line(text, *m.span()))
        )
    for m in _AMOUNT.finditer(text):
        out.append(Fact("amount", "$" + m.group(1), page_no, _line(text, *m.span())))
    for m in _GUARANTOR.finditer(text):
        out.append(Fact("guarantor", "mentioned", page_no, _line(text, *m.span())))
    for m in _BOOK_PAGE.finditer(text):
        out.append(
            Fact(
                "book_page", f"Book {m.group(1)} Page {m.group(2)}", page_no, _line(text, *m.span())
            )
        )
    return out


def facts(document_uid: str, *, root: Path = ROOT) -> list[Fact]:
    """All facts across a document's pages, each citing its page and exact words."""
    pf = root / "pages" / f"{document_uid}.parquet"
    if not pf.exists():
        raise FileNotFoundError(f"no pages for {document_uid}")
    con = _con()
    rows = con.execute(
        "SELECT page_no, text FROM read_parquet(?) WHERE text <> '' ORDER BY page_no", [str(pf)]
    ).fetchall()
    con.close()
    found: list[Fact] = []
    for page_no, text in rows:
        found.extend(extract_facts(text, page_no))
    return found


# --- Utah district-court judgment papers: prepared, not enabled -------------------------------
# The reader for these lives on branch claude/parcel-owner-layers-179800963718845
# (src/equity/adapters/ut_judgment_documents.py, source ut.courts.judgment_documents). It reads
# the daily zips of judgment PDFs the Utah courts post, but stores only case metadata, never the
# papers. Piece 16 would read those PDFs page by page with pdf_text, scrub them with
# privacy.strip_private(prose=True) and store the pages here -- but ONLY for civil cases, and ONLY
# once the owner says yes. Until then nothing Utah is stored: UTAH_TEXT_ENABLED stays False and
# store_utah_pages refuses.
#
# Civil-only mirrors the Utah reader's own rule: a Utah case number's third digit is 9 (debt
# collection) or 0 (other civil). Domestic, criminal, juvenile, probate, tax, eviction and sealed
# papers have another third digit (or are not posted at all) and are never stored.
UTAH_TEXT_ENABLED = False
UTAH_SOURCE = "ut.courts.judgment_documents"


def utah_case_is_civil(case_number: str) -> bool:
    """True for a Utah civil case number (third digit 0 or 9), as the Utah reader decides it."""
    digits = re.sub(r"\D", "", case_number)
    return len(digits) >= 3 and digits[2] in "09"


def store_utah_pages(
    data: bytes,
    *,
    case_number: str,
    url: str | None = None,
    retrieved_at: datetime | None = None,
    root: Path = ROOT,
) -> Document:
    """The one gate for Utah court text. Refused until the owner enables it, civil cases only.

    It stays closed (UTAH_TEXT_ENABLED is False) so no Utah court text is stored until the owner
    says yes; even then only civil cases pass."""
    if not UTAH_TEXT_ENABLED:
        raise PermissionError("Utah court text is not enabled; the owner has not said yes")
    if not utah_case_is_civil(case_number):
        raise ValueError(f"case {case_number} is not civil; Utah stores civil cases only")
    return add_pdf(
        data,
        source=UTAH_SOURCE,
        url=url,
        case_uid=case_number,
        obtained="download",
        retrieved_at=retrieved_at,
        root=root,
    )


def _add(args: argparse.Namespace) -> None:
    built: list[Document] = []
    for path in args.file:
        data = Path(path).read_bytes()
        doc = add_pdf(
            data,
            source=args.source,
            url=args.url,
            case_uid=args.case,
            instrument_uid=args.instrument,
            obtained=args.obtained,
        )
        built.append(doc)
        print(f"{doc.document_uid}  {doc.page_count:>4} pages  {path}")
    build_index()
    print(f"indexed; {len(built)} document(s)")


def _find(args: argparse.Namespace) -> None:
    hits = find(args.query, limit=args.limit)
    if not hits:
        print("no match")
        return
    for h in hits:
        print(
            json.dumps(
                {
                    "document_uid": h.document_uid,
                    "page": h.page_no,
                    "reference": h.reference,
                    "quote": h.quote,
                }
            )
        )


def _page(args: argparse.Namespace) -> None:
    print(page(args.document_uid, args.page, around=args.around))


def _facts(args: argparse.Namespace) -> None:
    for f in facts(args.document_uid):
        if args.field and f.field != args.field:
            continue
        print(json.dumps({"field": f.field, "value": f.value, "page": f.page_no, "quote": f.quote}))


def _index(_: argparse.Namespace) -> None:
    n = build_index()
    print(f"indexed {n} page(s)")


def main(argv: Sequence[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="equity.documents", description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)

    a = sub.add_parser("add", help="read PDFs, scrub, store pages, rebuild the index")
    a.add_argument("file", nargs="+")
    a.add_argument("--source", required=True)
    a.add_argument("--url", default=None)
    a.add_argument("--case", default=None)
    a.add_argument("--instrument", default=None)
    a.add_argument("--obtained", default="download", choices=OBTAINED)
    a.set_defaults(func=_add)

    i = sub.add_parser("index", help="rebuild the FTS5 index from the Parquet pages")
    i.set_defaults(func=_index)

    f = sub.add_parser("find", help="search page text; a quote, the reference and the page")
    f.add_argument("query")
    f.add_argument("--limit", type=int, default=5)
    f.set_defaults(func=_find)

    p = sub.add_parser("page", help="a page and its neighbours")
    p.add_argument("document_uid")
    p.add_argument("--page", type=int, required=True)
    p.add_argument("--around", type=int, default=0)
    p.set_defaults(func=_page)

    ff = sub.add_parser("facts", help="extracted facts, each with its page and exact words")
    ff.add_argument("document_uid")
    ff.add_argument("--field", default=None)
    ff.set_defaults(func=_facts)

    args = ap.parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main()
