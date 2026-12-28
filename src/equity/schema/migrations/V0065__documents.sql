-- Documents we read page by page so their text can be searched (equity.documents, piece 16).
-- The PDF itself is never stored: only its text, page by page, already run through the privacy
-- filter (equity.privacy). Court papers can be removed by their court later, so a page can be
-- deleted and the document row kept as a record that it was read.
--
-- document: one row per PDF read.
--   document_uid   our id for the document (a hash of source + locator)
--   source         the system it came from (e.g. 'us.govinfo.opinions', 'ut.courts')
--   case_uid       the court case it belongs to, when known
--   instrument_uid the recorded instrument it is, when it is a recorded document
--   url            where it was obtained
--   file_sha256    the PDF's SHA-256, so the same file is read once
--   page_count     pages in the PDF
--   obtained       how it was obtained
--   retrieved_at   when it was read
CREATE TABLE document (
    document_uid   VARCHAR PRIMARY KEY CHECK (document_uid <> ''),
    source         VARCHAR NOT NULL CHECK (source <> ''),
    case_uid       VARCHAR CHECK (case_uid <> ''),
    instrument_uid VARCHAR CHECK (instrument_uid <> ''),
    url            VARCHAR CHECK (url <> ''),
    file_sha256    VARCHAR NOT NULL CHECK (length(file_sha256) = 64),
    page_count     INTEGER NOT NULL CHECK (page_count >= 0),
    obtained       VARCHAR NOT NULL CHECK (obtained IN ('download', 'bulk', 'api', 'manual')),
    retrieved_at   TIMESTAMPTZ NOT NULL
);

-- document_page: one row per page.
--   text           the page's text after the privacy filter; '' when the page had no text layer
--   method         how the text was read ('needs_ocr' when the page is a scan; no OCR is run)
--   filter_version the privacy-filter version the text was scrubbed with, so a later, stricter
--                  filter can re-scrub the pages it needs to
CREATE TABLE document_page (
    row_id         VARCHAR PRIMARY KEY,
    document_uid   VARCHAR NOT NULL CHECK (document_uid <> ''),
    page_no        INTEGER NOT NULL CHECK (page_no >= 1),
    text           VARCHAR NOT NULL,
    method         VARCHAR NOT NULL CHECK (method IN ('pypdf', 'pdfminer', 'needs_ocr')),
    filter_version VARCHAR NOT NULL CHECK (filter_version <> ''),
    UNIQUE (document_uid, page_no)
);
