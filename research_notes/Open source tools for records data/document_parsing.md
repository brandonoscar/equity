# Open-source document parsing tools for the equity public-records pipeline

Scope: PDF text and tables, scanned PDFs (OCR), HTML, XLSX/XLS, DBF, fixed-width. Checked 2026-12-02.
Release dates, licenses and dependency lists below come from the PyPI JSON API (`https://pypi.org/pypi/<name>/json`), pulled 2026-12-02, unless another source is named. The GitHub REST API refused this session (403), so star counts and last-commit dates come from GitHub pages fetched directly, where available, and are otherwise listed as gaps.

Project context (read from the repo):
- `src/equity/adapters/pdf_table.py`: a stdlib-only PDF reader. It decodes ASCII85/Flate content streams, places Tj/TJ text with Tm/Td/cm, reads Form XObjects and ToUnicode CMaps, groups text into lines by baseline and into columns by header x positions, and does no OCR. It exposes `page_texts`, `pdf_table(pdf, header)`, `flow_text`, and `pdf_text`. — [repo file](/home/user/equity/src/equity/adapters/pdf_table.py)
- `src/equity/adapters/pdf_lists.py`: cuts name-list lines at configured x positions (`cuts`), drops header lines, and joins `wrap` continuation lines. It is built on `pdf_table.page_texts`. — [repo file](/home/user/equity/src/equity/adapters/pdf_lists.py)
- `src/equity/adapters/html_table.py`: "Minimal, deterministic HTML table extraction (stdlib html.parser, no third-party parser)". `liens.py` has its own `_TableParser`/`_BlockParser` (HTMLParser) plus `html_blocks` for `<p>`/`<br>` lists. — [repo files](/home/user/equity/src/equity/adapters/liens.py)
- `src/equity/adapters/dbf.py`: a minimal dBASE III reader (C/N/F/D/L fields, deleted records skipped, values returned as strings). — [repo file](/home/user/equity/src/equity/adapters/dbf.py)
- `src/equity/adapters/liens.py`: config-driven sources. `api: xlsx` uses `xlsx_table()`, a stdlib zip+ElementTree reader that refuses DTDs. `api: pdf` uses `pdf_table`, `pdf_columns`, `pdf_fields` (regex over document text) and `pdf_blocks` (labelled blocks: `start` regex, `min_x`, `run_sep`/`line_sep`). `api: html` uses `html_tables`/`html_blocks`. Fixed-width files are sliced by hand in per-source adapters such as `tx/dallas_trw.py`, `tx/tarrant_taxroll.py`, `tx/travis_cad.py` and `tn/hamilton_delinquent.py`. — [repo](/home/user/equity/src/equity/adapters/liens.py)
- The CI "no-AI guard" (`ci/check_no_ai.py` + `ci/blocklist.toml`) fails the build when `uv.lock` contains packages such as `torch`, `transformers`, `onnx`, `onnxruntime*`, `huggingface-hub`, `scikit-learn`, `spacy`, `openai` or `anthropic`, or when code imports them. — [repo blocklist](/home/user/equity/ci/blocklist.toml)

## PDF text and table extraction (pdfplumber, pdfminer.six, pypdf, PyMuPDF, camelot, tabula-py, poppler, Tika, others)

### Takeaway
Two libraries fit equity best. **pdfminer.six** (MIT, pure Python) is the minimal drop-in for the hand-written object and stream layer. It resolves incremental updates newest-first, which fixes the "oldest object version" bug by construction. **pdfplumber** (MIT, built on pdfminer.six) adds character, line and rect geometry, crop/bbox regions for multi-column pages, and lines, text or explicit table strategies, all rules-based and deterministic. Camelot (MIT) is the strongest rules-based option for ruled ("lattice") tables but pulls in OpenCV, pandas and numpy. Avoid PyMuPDF: it is AGPL, and since 2.0 its default install includes an ML layout model (onnxruntime), which the no-AI guard blocks. Poppler's pdftotext is GPL, so call it as an external binary only. Tabula and Tika need a Java runtime.

### Cited Findings
**pdfminer.six**
- Latest release 20260107 (2026-01-07); MIT; Python >=3.10; pure-Python wheel. Its only dependencies are `charset-normalizer` and `cryptography` (cryptography is for encrypted PDFs). First release 2014; 37 versions. — [PyPI pdfminer.six](https://pypi.org/project/pdfminer.six/)
- Incremental updates: `PDFDocument.__init__` starts at the last `startxref` (`find_xref`) and calls `read_xref_from`, which appends that xref and then follows `XRefStm` and `/Prev` recursively, so `self.xrefs` holds the newest section first. `getobj()` walks `self.xrefs` in that order and stops at the first hit, so the newest revision of each object wins. Read from `pdfminer/pdfdocument.py` in the 20260107 wheel. — [pdfminer.six source](https://github.com/pdfminer/pdfminer.six/blob/master/pdfminer/pdfdocument.py)
- The spec-correct approach is to read the last startxref and follow `/Prev`, and newer object definitions override older ones. — [PDFBOX-1016](https://issues.apache.org/jira/browse/PDFBOX-1016); [qpdf docs on xref streams](https://qpdf.readthedocs.io/en/11.1/object-streams.html); [IDR Solutions: multiple trailers](https://blog.idrsolutions.com/multiple-trailers-in-a-pdf-file/)

**pdfplumber**
- Latest 0.11.11 (2026-11-21); MIT; 77 versions since 2015. Dependencies: `pdfminer.six==20260107` (exact pin), `Pillow>=13`, `pypdfium2>=5.15.2`. — [PyPI pdfplumber](https://pypi.org/project/pdfplumber/)
- It exposes every char, line, rect, curve and image with coordinates. `extract_text` (layout-aware), `extract_words`, `dedupe_chars`, and `crop`/`within_bbox`/`outside_bbox` limit work to a region. Table strategies are `lines`, `lines_strict`, `text` (borders inferred from word alignment) and `explicit` (caller-supplied lines), with `snap_tolerance`, `join_tolerance`, `intersection_tolerance` and `edge_min_length`. Visual debugging uses `to_image()` and `debug_tablefinder`. It "works best on machine-generated, rather than scanned, PDFs" and has no OCR. Cached layout data "can require a lot of memory", and `Page.close()` flushes it. About 10.9k GitHub stars. — [pdfplumber GitHub](https://github.com/jsvine/pdfplumber)
- Its table detection "borrows heavily from Anssi Nurminen's master's thesis" and is inspired by Tabula. Its own README says PyMuPDF is "substantially faster than pdfminer.six (and thus also pdfplumber)" but AGPL. — [PyPI pdfplumber description](https://pypi.org/project/pdfplumber/)
- A 2026 practitioner test found default pdfplumber settings missed rows and tuned settings matched all of them: "best accuracy but requires effort to tune". This is an informal source. — [dev.to: Tabula vs Camelot vs pdfplumber in 2026](https://dev.to/martin_pdfexcel/tabula-vs-camelot-vs-pdfplumber-in-2026-which-python-library-actually-wins-22kn)

**pypdf**
- Latest 7.2.0 (2026-11-26); BSD-3-Clause; pure Python; only dependency `typing_extensions`; 132 versions since 2014. — [PyPI pypdf](https://pypi.org/project/pypdf/)
- Incremental updates: the xref reader reads from the end of the file backwards and keeps the first (newest) entry per object number ("Since we read the file backwards, assume any existing key is already set correctly"). It also avoids caching object-stream copies that a later update has overridden ("caching those stale versions would shadow the newer xref entry"). Read from `pypdf/_reader.py` in the 7.2.0 wheel. — [pypdf source](https://github.com/py-pdf/pypdf/blob/main/pypdf/_reader.py)
- pypdf's text extraction has no table detection. It is a low-level reader, splitter and merger. Use it as a container/xref layer, not a table tool (inference from its API; see Inferences).

**PyMuPDF (fitz)**
- Latest 2.2 (2026-11-25). License on PyPI: "Dual Licensed - GNU AFFERO GPL 3.0 or Artifex Commercial License". Since 2.x its `requires_dist` includes `onnxruntime`, `numpy`, `networkx`, `pymupdf-layout==2.2` and `pymupdf4llm==2.2`. — [PyPI pymupdf](https://pypi.org/project/pymupdf/)
- In PyMuPDF 2.0 (2026-10-19), PyMuPDF Layout and PyMuPDF4LLM became part of the default install, and "layout analysis is enabled by default". 2.1 (2026-11-02) fixed eager layout initialization on import, which had added CPU and thread overhead. 2.2 (2026-11-26) added `Page.search_for_fuzzy()` and `find_tables` fixes. MuPDF is now 1.28.x. — [PyMuPDF changelog](https://pymupdf.readthedocs.io/en/latest/changes.html)
- Artifex dual-licenses under AGPLv3. Deploying the open-source edition "as part of a server-based application or service" requires disclosing the application's full source to its users, or buying a commercial license. — [Artifex licensing](https://artifex.com/licensing)

**camelot-py**
- Latest 2.2.0 (2026-11-21); MIT; Python >=3.11. Dependencies: `numpy`, `pandas>=2.2.2`, `opencv-python-headless`, `pypdfium2`, `pillow`, `openpyxl`, `tabulate`, `click`, `playa-pdf>=0.8.1`. Its default image backend is pdfium (a wheel), so there are "no system dependencies"; Ghostscript is optional. The built-in parsers need a text-based PDF. — [PyPI camelot-py](https://pypi.org/project/camelot-py/)
- Flavors are lattice (ruled), stream (whitespace), and network and hybrid (added in 1.0 to narrow the gap on borderless tables). There is an optional `ml` flavor that uses a Table Transformer model. Its PDF parsing moved from pdfminer.six to playa-pdf. On ICDAR-2013 (67 mostly ruled PDFs), lattice scored highest on F1, TEDS and row/column structure among Tabula, pdfplumber, PyMuPDF, gmft, unstructured and tablers. Tabula's stream auto-detection is "generally stronger" than Camelot stream. These are maintainer-written results. — [Camelot comparison page](https://camelot-py.readthedocs.io/en/latest/user/comparison.html)
- Independent academic benchmark (academic PDFs, not government lists): table-extraction F1 was Adobe Extract 0.47, Camelot 0.30, Tabula 0.28, GROBID 0.23. Camelot and Tabula sometimes treated two-column text and captions as table content. — [arXiv 2303.09957](https://arxiv.org/pdf/2303.09957)
- A 2024 comparative study covers pdfplumber, PyMuPDF and others across document categories. — [arXiv 2410.09871](https://arxiv.org/pdf/2410.09871)

**playa-pdf**
- Latest 1.1.0 (2026-03-09); MIT; dependency: `mypy-extensions` only. "Parallel and LazY Analyzer for PDFs". It is a pure-Python, parallelizable reader derived from pdfminer.six and claims to be faster (benchmarks linked). Camelot now uses it. — [PyPI playa-pdf](https://pypi.org/project/playa-pdf/)

**tabula-py / tabula-java**
- tabula-py 2.11.0 (2026-11-09); MIT; a wrapper for tabula-java that requires Java 8+, with an optional `jpype` extra for speed. Dependencies: pandas, numpy, distro. — [PyPI tabula-py](https://pypi.org/project/tabula-py/)

**Poppler pdftotext**
- poppler-26.11.0 was released 2026-11-05. — [poppler.freedesktop.org](https://poppler.freedesktop.org/)
- License: GPL. A Poppler COPYING mirror says "GPL v2.0 or later", and most source files carry "GPL v2 or later" headers, but upstream bug 103547 ("License is unclear") was never resolved. The xpdf-derived code is "GPL version 2 or 3", not "or later". Poppler is GPL, not LGPL, so linking it into an application makes that application GPL. — [Poppler COPYING mirror](https://gitlab.freedesktop.org/chpe/poppler/blob/master/COPYING); [bug 103547](https://lists.freedesktop.org/archives/poppler-bugs/2017-November/016787.html); [xpdf Debian copyright](https://metadata.ftp-master.debian.org/changelogs/main/x/xpdf/stable_copyright); [Wikipedia: Poppler](https://en.wikipedia.org/wiki/Poppler_(software))
- The Python binding `pdftotext` 4.0.0 (2026-06-26) is MIT, but it links poppler-cpp (it builds against `poppler-cpp-devel`). — [PyPI pdftotext](https://pypi.org/project/pdftotext/)

**Apache Tika**
- Apache-2.0. Latest line 4.2.0; 3.x (3.3.3) still gets fixes. Since 3.3.2, tika-server needs `enableUnsecureFeatures=true` for the /pipes, /async and /status endpoints. — [tika.apache.org](https://tika.apache.org); [Tika 3.3.2 CHANGES](https://apache.cs.utah.edu/tika/3.3.2/CHANGES-3.3.2.txt)
- The tika-python client 3.4.0 (2026-11-09) is Apache-2.0. It needs Java 11+ and starts a Tika REST server in the background. — [PyPI tika](https://pypi.org/project/tika/)

**pypdfium2**
- Latest 5.15.2 (2026-11-09); license "BSD-3-Clause, Apache-2.0, dependency licenses"; ships native PDFium binary wheels for every platform; no Python dependencies. It is the renderer used by pdfplumber, camelot, img2table and others. — [PyPI pypdfium2](https://pypi.org/project/pypdfium2/)

**pikepdf**
- Latest 10.18.3 (2026-11-26); MPL-2.0; a qpdf-based native wheel; depends on Pillow, lxml and packaging. — [PyPI pikepdf](https://pypi.org/project/pikepdf/)

**OpenDataLoader PDF**
- 2.5.24 (2026-11-23); Apache-2.0. It is "A Python wrapper for the opendataloader-pdf Java CLI" and needs JDK 11+. It claims "rule-based deterministic extraction (no GPU)", XY-Cut++ reading order and bounding boxes, plus an optional "hybrid AI mode". Its self-reported benchmark gives 0.907 overall in hybrid mode and 0.015 s/page in local mode. These are vendor claims: the PyPI description is marketing-heavy and includes an embedded "AI-AGENT-SUMMARY" block. — [PyPI opendataloader-pdf](https://pypi.org/project/opendataloader-pdf/)

**License traps on PyPI**
- borb 3.0.9 is AGPL-3.0-or-later. magic-pdf (MinerU's older package) is AGPL-3.0 and pins PyMuPDF. MinerU 4.x uses "LicenseRef-MinerU-Open-Source-License". doclayout-yolo is AGPL-3.0. html-table-parser-python3 is AGPL-3.0-or-later. — [PyPI borb](https://pypi.org/project/borb/); [PyPI magic-pdf](https://pypi.org/project/magic-pdf/); [PyPI mineru](https://pypi.org/project/mineru/); [PyPI doclayout-yolo](https://pypi.org/project/doclayout-yolo/); [PyPI html-table-parser-python3](https://pypi.org/project/html-table-parser-python3/)
- Stale options: pdfquery (last release 2016) and pypdf_table_extraction (2025-04, pins old pdfminer). Camelot's comparison page dropped pdftables and pdf-table-extract as unmaintained. — [PyPI pdfquery](https://pypi.org/project/pdfquery/); [Camelot comparison](https://camelot-py.readthedocs.io/en/latest/user/comparison.html)

### Inferences
- **Incremental-update bug.** Replacing `pdf_table._objects()` (the hand-written object scanner) with pdfminer.six's `PDFParser`/`PDFDocument`, or pypdf's reader, fixes the oldest-version bug structurally: both resolve objects through the xref chain newest-first. pdfminer.six is the closer fit. It is pure Python with two small dependencies, and it already handles Tm/Td/TJ, ToUnicode, CID fonts, Form XObjects and object streams, which `pdf_table.py` re-implements partially. A smaller alternative: keep the hand-written text layer and borrow pypdf only for object resolution. pypdf is pure Python with one dependency.
- **Where pdfplumber plugs in.** It could back `pdf_table.page_texts()`, giving the same `Text(x, y, page, str)` runs from `page.extract_words()` or `page.chars`. Then `pdf_table()`, `pdf_lists.pdf_rows()` (fixed `cuts`), `liens.pdf_block_rows()` (labelled blocks with `min_x`) and `pdf_field_rows()` keep their config contract unchanged. For multi-column tax-sale and delinquency PDFs, `page.crop(bbox)` per column, or `within_bbox` with column x-ranges from config, gives a deterministic, rules-based column split that `pdf_blocks.min_x` only approximates. pdfplumber's `explicit` vertical strategy is the library version of `pdf_columns.cuts`.
- **Ruled vs unruled tables.** For ruled (lattice) tables, Camelot lattice is the strongest rules-based tool, but it adds numpy, pandas, opencv-headless and pdfium, all native wheels, which conflicts with the minimal-dependency stance. pdfplumber's `lines` strategy covers most ruled government tables with a lighter footprint. Unruled (stream) report printouts, which are most county lists, are already handled by x-position cutting. pdfplumber `text`/`explicit` is the direct upgrade there. Neither Camelot nor Tabula reliably separates multi-column flowing text (arXiv 2303.09957).
- **Determinism.** pdfminer.six, pdfplumber, pypdf, camelot (non-ml flavors), tabula and pdftotext are rules-based. Given the same library version and input they should be deterministic, but none of their docs makes an explicit determinism guarantee, so pin versions and add golden-file tests. pdfplumber pins pdfminer.six exactly, which helps reproducibility.
- **PyMuPDF.** Exclude it on two counts: AGPL-3.0 network/distribution terms, and from 2.0 its default dependency set includes onnxruntime, which `ci/blocklist.toml` lists as `onnxruntime*`, so the no-AI guard would fail. Free Law Project's x-ray pins PyMuPDF==1.24.14 and so inherits AGPL (see the legal tools section).
- **Java tools.** Tika and Tabula add a JRE to the runtime. OpenDataLoader's rules-based mode is interesting for reading order, but it also needs a JDK and its benchmark is self-reported.

### Gaps
- No independent, current benchmark covers government or legal-notice PDFs (multi-column, labelled blocks). The published benchmarks use scientific papers (ICDAR-2013, arXiv). The project's own fixture PDFs would be the real test.
- Exact speed and memory figures on large PDFs for pdfminer.six versus pypdf versus pdfplumber versus playa were not found. playa links benchmarks at github.com/dhdaines/benchmarks, which was not fetched.
- GitHub stars and last-commit dates for pdfminer.six, pypdf, camelot and tabula were not retrieved (GitHub API refused). PyPI release cadence is used as the activity proxy: all had releases in Nov 2026 except pdfminer.six (Jan 2026) and playa (Mar 2026).
- Whether pdfplumber 0.11.11 uses pypdfium2 only for `to_image()` rendering was not confirmed from source.
- Poppler's exact SPDX license is unsettled (GPL-2.0-or-later per file headers versus GPL-2.0-only OR GPL-3.0-only for xpdf-derived code).

## OCR for scanned documents (Tesseract/pytesseract/OCRmyPDF, docTR, PaddleOCR, EasyOCR, Surya)

### Takeaway
Every serious open-source OCR engine is neural. Tesseract 4+ recognizes text with an LSTM network, and its non-neural "legacy" engine survives only as `--oem 0`, with legacy-capable models in the `tessdata` repo but not `tessdata_fast`. Of all the options, Tesseract via OCRmyPDF or pytesseract is the only one that adds no Python ML packages: it calls an external binary, so it passes the no-AI package guard. Bringing OCR in at all is still an owner decision under a "no ML" rule. docTR, EasyOCR, PaddleOCR, RapidOCR and Surya all depend on torch, onnx, paddle or LLM clients and would fail the guard. Surya's model weights also carry a commercial-use restriction.

### Cited Findings
**Tesseract (engine)**
- Apache-2.0. Tesseract 4.0 added an LSTM-based neural-network recognizer. `--oem 1` selects LSTM and `--oem 0` selects the legacy engine. Legacy models ship only in `tessdata` traineddata, not in the LSTM-only `tessdata_fast` models. — [tessdoc (5.x manual mirror)](https://github.com/kkpan11/tessdoc); [Tesseract README](https://github.com/tesseract-ocr/tesseract/blob/main/README.md); [Wikipedia: Tesseract](https://www.wikipedia.org/wiki/Tesseract_OCR)
- The latest release is 5.5.5 (26 Nov; the page did not show the year, and 2026 is inferred from context). It makes the LSTM faster with more SIMD for ARM64 and x86_64 and adds LSTM-based bold/italic estimation (`-c lstm_font_attributes=1`). 5.5.4 (28 Oct) hardened LSTM model loading. 5.5.3 (24 Jul) fixed a crash in disabled-legacy builds. — [Tesseract releases](https://github.com/tesseract-ocr/tesseract/releases)

**Python wrappers**
- pytesseract 0.3.13 (2024-08-16, no release since); Apache-2.0; calls the `tesseract` binary; dependencies are Pillow and packaging. — [PyPI pytesseract](https://pypi.org/project/pytesseract/)
- tesserocr 2.13.0 (2026-11-12); MIT; links libtesseract directly through native wheels. — [PyPI tesserocr](https://pypi.org/project/tesserocr/)

**OCRmyPDF**
- 17.14.2 (2026-11-16); MPL-2.0 (some non-core code MIT; docs CC-BY-SA-4.0). It adds a searchable text layer to scanned PDFs, outputs PDF/A, keeps original image resolution, can deskew and clean pages, and runs on multiple cores. Tesseract is the default engine. Plugins add AppleOCR, EasyOCR (PyTorch) and PaddleOCR. System dependencies are Ghostscript and Tesseract. — [OCRmyPDF GitHub](https://github.com/ocrmypdf/OCRmyPDF)
- Python dependencies include pikepdf, pdfminer.six>=20260107, pypdfium2, pydantic, rich, fpdf2, img2pdf and uharfbuzz. — [PyPI ocrmypdf](https://pypi.org/project/ocrmypdf/)
- Ghostscript licensing is handled by Artifex, which dual-licenses most of its products under AGPLv3. — [Ghostscript licensing](https://www.ghostscript.com/licensing/index.html); [Artifex licensing](https://artifex.com/licensing)

**docTR**
- python-doctr 1.2.0 (2026-11-24); Apache-2.0. Dependencies include `torch`, `torchvision`, `onnx`, `huggingface-hub`, `opencv-python`, `shapely`, `langdetect` and `rapidfuzz`. — [PyPI python-doctr](https://pypi.org/project/python-doctr/)

**PaddleOCR**
- 3.7.0 (2026-06-11); Apache-2.0. It depends on `paddlex[ocr-core]`, which brings in the PaddlePaddle deep-learning framework. — [PyPI paddleocr](https://pypi.org/project/paddleocr/)

**EasyOCR**
- 1.7.2 (2024-09-24, no release since); Apache-2.0. Dependencies include `torch`, `torchvision`, `opencv-python-headless` and `scikit-image`. — [PyPI easyocr](https://pypi.org/project/easyocr/)

**RapidOCR**
- rapidocr 3.10.0 (2026-10-08); Apache-2.0. These are PaddleOCR models run through an inference backend; the older `rapidocr-onnxruntime` package depends on `onnxruntime`. — [PyPI rapidocr](https://pypi.org/project/rapidocr/); [PyPI rapidocr-onnxruntime](https://pypi.org/project/rapidocr-onnxruntime/)

**Surya**
- surya-ocr 0.24.0 (2026-11-13). The code is Apache-2.0. The model weights use a "modified AI Pubs Open Rail-M" license, "free for research, personal use, and startups under $5M funding/revenue"; broader commercial use requires a license from Datalab. It is a single 689M-parameter vision-language model (Qwen3-VL lineage) that does layout, OCR and tables, served via vLLM (GPU) or llama.cpp/mlx (CPU or Apple). — [Surya GitHub](https://github.com/datalab-to/surya)
- The client's dependencies include `openai`, `huggingface-hub`, `pydantic` and `httpx`. — [PyPI surya-ocr](https://pypi.org/project/surya-ocr/)

**img2table**
- 2.0.0 (2026-05-10); MIT. It detects tables in images and PDFs with OpenCV image processing (classical computer vision, not a learned model) and uses Tesseract (or other OCR) for cell text. Dependencies: numpy, pypdfium2, opencv-contrib-python, beautifulsoup4, xlsxwriter. — [PyPI img2table](https://pypi.org/project/img2table/)

**Free Law Project doctor**
- doctor OCRs PDFs with tesseract, rendered with ghostscript, in slices of `DOCTOR_OCR_PAGES_PER_SLICE` (default 25) pages to limit memory. Its RECAP PDF path combines pdfplumber with OCR. — [freelawproject/doctor](https://github.com/freelawproject/doctor)

### Inferences
- **Fit with equity.** Tesseract via OCRmyPDF is the only OCR path that adds no blocklisted Python package: tesseract and ghostscript are system binaries, and the OCRmyPDF dependencies listed on PyPI are not on `ci/blocklist.toml`. It plugs in before `pdf_table`. A scanned recorder PDF goes through `ocrmypdf --skip-text` (the flag name is from memory, not confirmed here) to get a text layer, and the existing `pdf_fields`/`pdf_blocks` regex configs then run unchanged on that text. This replaces the current behavior where "a scan with no text layer gives no row".
- **The ML question.** Tesseract's recognizer is an LSTM neural network. The legacy engine (`--oem 0` with `tessdata` models) is the only non-neural option, and it is generally less accurate (accuracy claim from general knowledge; no benchmark was fetched). Whether an LSTM OCR binary violates the "no ML models in the runtime" rule is an owner decision; flag it explicitly.
- **License traps.** Ghostscript under AGPL matters only if the pipeline is offered as a network service or distributed. Internal batch use of an unmodified CLI is generally outside AGPL's network clause, but that is a legal interpretation; confirm with counsel. Surya's weights restrict commercial use above $5M funding or revenue.
- **Determinism.** Tesseract with a pinned binary version and traineddata should produce stable output. Pin the tesseract version, the traineddata file hash and `OMP_THREAD_LIMIT=1`, and store OCR output (the text-layer PDF) in the lake so re-runs re-read the stored text rather than re-OCRing.

### Gaps
- No primary-source accuracy benchmark for Tesseract versus docTR, PaddleOCR or Surya on typed legal or recorder documents was fetched. Accuracy comparisons are therefore not cited.
- Tesseract's determinism under multithreading (OpenMP) is not documented in the sources fetched.
- Ghostscript's exact SPDX identifier (expected AGPL-3.0-or-later) was not confirmed on a fetched page.
- OCRmyPDF's `--skip-text`/`--redo-ocr` behavior and reproducibility options were not confirmed (the README did not cover them).

## HTML tables and pages (lxml, selectolax, BeautifulSoup, html5lib, pandas.read_html)

### Takeaway
The stdlib `html.parser` approach in `html_table.py` and `liens.py` is adequate for well-formed county tables. The most useful upgrade is **lxml** (BSD-3-Clause, native wheels, no Python dependencies): it gives XPath, a tolerant HTML parser and `lxml.html` table traversal. **selectolax** (MIT, Lexbor engine) is the fastest option. BeautifulSoup and html5lib are slower conveniences, and html5lib has had no release since 2020. pandas.read_html would add pandas and numpy for little gain.

### Cited Findings
- **lxml** 6.2.1 (2026-11-29); BSD-3-Clause; no Python dependencies; native wheels; maintained since 2007 (131 versions). — [PyPI lxml](https://pypi.org/project/lxml/)
- **selectolax** 1.0.2 (2026-10-22); MIT (Lexbor engine Apache-2.0); "A fast HTML5 parser with CSS selectors, written in Cython, using the Lexbor engine". Its README benchmark (754 top-domain pages: title, links, scripts, meta): BeautifulSoup html.parser 61.02 s, lxml/BS(lxml) 9.09 s, html5_parser 16.10 s, selectolax (Lexbor) 2.39 s. It has no table helpers. — [selectolax GitHub](https://github.com/rushter/selectolax); [PyPI selectolax](https://pypi.org/project/selectolax/)
- **beautifulsoup4** 4.15.0 (2026-06-07); MIT; dependencies: soupsieve, typing-extensions. — [PyPI beautifulsoup4](https://pypi.org/project/beautifulsoup4/)
- **html5lib** 1.1 (2020-06-22, no release since); MIT; dependencies: six, webencodings. — [PyPI html5lib](https://pypi.org/project/html5lib/)
- **pandas** 3.1.2 (2026-11-30); BSD-3-Clause; depends on numpy>=2. read_html needs lxml, or bs4 plus html5lib, as a parser. — [PyPI pandas](https://pypi.org/project/pandas/)
- **html-text** 0.7.1 (2025-10-06); MIT; extracts visible text from HTML using lxml and lxml-html-clean. — [PyPI html-text](https://pypi.org/project/html-text/)
- Free Law Project's doctor cleans HTML with `lxml.html.clean`, and juriscraper (BSD-2-Clause, 4.0.6, 2026-11-26) depends on lxml>=6.1, html5lib, cssselect and nh3. — [doctor](https://github.com/freelawproject/doctor); [PyPI juriscraper](https://pypi.org/project/juriscraper/)
- License trap: `html-table-parser-python3` is AGPL-3.0-or-later. — [PyPI](https://pypi.org/project/html-table-parser-python3/)

### Inferences
- **Where lxml would plug in.** It would replace the HTMLParser subclasses in `html_table.py` (`_TableParser`), `liens._TableParser` and `liens._BlockParser`. XPath (`//table[n]//tr`, `td/@colspan`) handles colspan/rowspan expansion, nested tables and `<br>`-split cells. Each of these needs bespoke state in a hand-written HTMLParser; this is inferred from the parser design, and the specific bug cases were not verified in the repo. Using lxml.html also requires `resolve_entities=False`/`no_network=True` to keep the existing "untrusted input" posture.
- **Speed.** selectolax only matters at crawl scale. The README numbers suggest about 4x faster than lxml. For county pages, parse time is negligible next to HTTP time, so speed is not a reason to switch.
- **Determinism and ML.** All of these are deterministic parsers with no ML.

### Gaps
- No table-specific (colspan/rowspan) benchmark across these parsers was found.
- The repo's HTML fixtures were not checked for the actual failure modes the current parser hits (malformed markup, rowspan).

## Spreadsheets (openpyxl, python-calamine, xlrd, pyexcel) and DBF (dbfread) and fixed-width

### Takeaway
For clerk XLSX and legacy XLS exports, **python-calamine** (MIT, Rust native wheel, zero Python dependencies) is the best single addition. It reads xlsx, xlsb, xls and ods, and pandas 2.2+ has built-in calamine support. **openpyxl** (MIT, pure Python) is the conservative choice for XLSX only: its read-only mode keeps memory near constant, but it has had no release since 2024-06. **xlrd** 2.x reads only legacy `.xls`. For DBF, **dbfread** (MIT, pure Python, stdlib only, streaming, FPT/DBT memo files) covers more than `dbf.py` but has had no release since 2016. Fixed-width files need no library: the existing stdlib slicing is the right tool.

### Cited Findings
- **python-calamine** 0.10.0 (2026-11-27); MIT; Python >=3.11; no Python dependencies; native wheels for every platform. A "Python binding for Rust's library for reading excel and odf file - calamine": it reads xls, xlsx, xlsb and ods, and "Pandas 2.2 and above have built-in support of python-calamine". — [PyPI python-calamine](https://pypi.org/project/python-calamine/); [GitHub python-calamine](https://github.com/dimastbk/python-calamine)
- **fastexcel** 0.21.0 (2026-08-19); MIT; Rust (calamine + Apache Arrow); zero-copy to Polars through the Arrow PyCapsule interface. — [PyPI fastexcel](https://pypi.org/project/fastexcel/)
- **openpyxl** 3.1.5 (2024-06-28); MIT; dependency: et-xmlfile; source on foss.heptapod.net. — [PyPI openpyxl](https://pypi.org/project/openpyxl/)
- openpyxl read-only mode opens very large XLSX at "(near) constant memory consumption". Caveats: the workbook must be closed explicitly; cells are `ReadOnlyCell`; and it relies on the file's reported dimensions, which "some applications" get wrong (use `calculate_dimension()`/`reset_dimensions()`). — [openpyxl optimized modes](https://openpyxl.readthedocs.io/en/stable/optimized.html)
- **xlrd** 2.0.2 (2025-06-14); BSD license (classifier); no dependencies; "extract data from Microsoft Excel (tm) .xls spreadsheet files", "the historical .xls format" only. — [PyPI xlrd](https://pypi.org/project/xlrd/)
- **pyexcel** 0.7.6 (2026-06-29); "New BSD"; a wrapper over plugins (pyexcel-io, lml). pyexcel-xls 0.7.1 depends on xlrd and xlwt. — [PyPI pyexcel](https://pypi.org/project/pyexcel/); [PyPI pyexcel-xls](https://pypi.org/project/pyexcel-xls/)
- **dbfread** 2.0.7 (2016-11-25, no release since; 15 versions); MIT; pure Python, stdlib only. It supports 18 field types plus custom `FieldParser` subclasses and reads FPT and DBT memo files. It streams records from disk by default (low memory); `load=True` loads them all. It is "only widely tested with Visual FoxPro". The repo has 547 commits, 28 open issues and 13 open PRs, and no GitHub releases. — [PyPI dbfread](https://pypi.org/project/dbfread/); [dbfread GitHub](https://github.com/olemb/dbfread)
- **dbf** (Ethan Furman) 0.99.11 (2025-09-02); BSD; "reading/writing dBase, FoxPro, and Visual FoxPro .dbf files (including memos)"; dependency: aenum. — [PyPI dbf](https://pypi.org/project/dbf/)
- **simpledbf** 0.2.6 (2015) is unmaintained. — [PyPI simpledbf](https://pypi.org/project/simpledbf/)

### Inferences
- **Where python-calamine plugs in.** It would replace `liens.xlsx_table()` (which keeps the `xlsx_rows`/`header_row` contract) and add `.xls` and `.xlsb` support that the stdlib reader lacks. Two limits of the current reader appear in the code at `/home/user/equity/src/equity/adapters/liens.py` lines 396-423, inferred from reading it and not tested:
  - It opens `xl/worksheets/sheet{n+1}.xml` by index rather than resolving `workbook.xml` sheet order through `_rels`, so a reordered or renamed workbook can return the wrong sheet.
  - It ignores cell styles and number formats, so dates arrive as Excel serials. That is why the `excel_dates` config exists.
  calamine returns typed values (its typing of dates was not confirmed in the fetched README). The cost is one native Rust wheel versus zero dependencies today.
- **openpyxl.** It is pure Python and handles styles and dates, but its release cadence has stalled since 2024-06, and it does not read `.xls`.
- **DBF.** dbfread is a candidate replacement for `adapters/dbf.py` when memo fields, Visual FoxPro types or `0x03`/`0x30` variants appear. It is unreleased since 2016 but stdlib-only and MIT, so vendoring or pinning it is low-risk. The current minimal reader is fine for shapefile `.dbf` attribute tables.
- **Fixed-width files.** No library beats the current per-layout slicing for determinism (`tx/dallas_trw.py`, `tx/tarrant_taxroll.py`, `tx/travis_cad.py`, `tn/hamilton_delinquent.py`). A shared, config-driven `{name: [start, end]}` slicer in `person_lists.py` and `liens.py` would remove duplicated code without a dependency. pandas.read_fwf exists but adds pandas.
- **Determinism and ML.** All of these spreadsheet and DBF readers are deterministic and non-ML.

### Gaps
- No benchmark comparing calamine, openpyxl and fastexcel on speed and memory was fetched. The fastexcel repo has memory benchmarks under `python/tests/benchmarks/`, which were not read.
- How python-calamine types date cells (datetime versus float) and handles merged cells was not documented on the fetched page.
- pandas.read_fwf and DuckDB fixed-width reading were not researched in this session.
- dbfread's handling of the code-page (language driver) byte was not stated on the fetched page.

## Legal notices, government documents and court PDFs (Free Law Project tools and similar)

### Takeaway
Free Law Project's tools are BSD-2-Clause and rules-based. **eyecite** extracts legal citations from text (useful for case and docket references in notices). **doctor** is a Docker microservice wrapping pdftotext, pdfplumber, tesseract and ghostscript; it is a reference design rather than a library to import. **x-ray** finds bad redactions but pins PyMuPDF 1.24.14, so it inherits AGPL. No open-source tool specific to county tax-sale lists or newspaper legal notices was found. The existing config-driven regex approach (`pdf_blocks`, `pdf_fields`) is the state of the art for that niche.

### Cited Findings
- **doctor**: Free Law Project's Django/gunicorn microservice for text extraction, OCR, conversion, thumbnails and metadata. It uses `pdftotext` for general PDFs; RECAP PDFs use pdfplumber, OCR, or both. OCR is tesseract with ghostscript rendering, in 25-page slices. Other inputs use antiword (DOC), docx2txt, `lxml.html.clean` (HTML) and wpd2html. `/utils/check-redactions/pdf/` wraps x-ray. It is BSD-2-Clause and ships as the Docker image `freelawproject/doctor` on port 5050. The repo has 622 commits and 140 stars. (Note: the PyPI package named "doctor" is an unrelated project by upsight.) — [freelawproject/doctor](https://github.com/freelawproject/doctor); [PyPI doctor (unrelated)](https://pypi.org/project/doctor/)
- **eyecite** 2.7.8 (2026-07-01); BSD-2-Clause. "Tool for extracting legal citations from text strings". Dependencies: courts-db, reporters-db, regex, pyahocorasick, lxml, fast-diff-match-patch. It is rules-based (reporter databases plus regex), with an optional faster tokenizer. — [PyPI eyecite](https://pypi.org/project/eyecite/)
- **x-ray** 0.4.0 (2026-10-14); BSD-2-Clause; "A library and microservice to find bad redactions in PDFs". Its dependencies pin `PyMuPDF==1.24.14` (AGPL-3.0). — [PyPI x-ray](https://pypi.org/project/x-ray/)
- **juriscraper** 4.0.6 (2026-11-26); BSD-2-Clause; 665 versions; court-website scrapers built on lxml, html5lib and dateparser. — [PyPI juriscraper](https://pypi.org/project/juriscraper/)

### Inferences
- **eyecite.** It could add case-number and citation extraction to `pdf_fields` and `pdf_blocks` for sheriff-sale and court notices. Its dependencies (regex, pyahocorasick, lxml) are not on the blocklist, but it is aimed at reporter citations ("123 F.3d 456"), not county docket numbers, so its value here is modest.
- **doctor's architecture.** It shows a pattern equity could copy: pdftotext/pdfplumber first, OCR only when the text layer is empty, slice OCR to bound memory.
- **x-ray.** It is of low relevance to ingestion, and AGPL through PyMuPDF.

### Gaps
- No open-source parser dedicated to newspaper legal notices (e.g. publicnoticeads-style feeds) or county tax-sale lists was found. This was searched only indirectly; a targeted search might find state-press-association scrapers.
- doctor's last-commit date and release cadence were not visible on the fetched page.

## ML/AI-based parsers ("ML, would need an owner decision")

### Takeaway
Docling (MIT), Marker (Apache-2.0 code), Unstructured (Apache-2.0), MinerU, olmOCR, gmft and Camelot's `ml` flavor all rely on neural layout, table or OCR models, and some call LLMs. Every one pulls a package that `ci/blocklist.toml` forbids (torch, transformers, onnxruntime, spacy, openai, anthropic, scikit-learn, huggingface-hub). They would need an explicit owner decision and a blocklist change, and their outputs are model-version-dependent.

### Cited Findings
- **Docling** 2.155.0 (2026-11-30); MIT code; started by IBM Research Zurich; hosted by the LF AI & Data Foundation; about 71.3k stars. It supports VLMs such as GraniteDocling and says to check "the model licenses found in the original packages". — [Docling GitHub](https://github.com/docling-project/docling); [PyPI docling](https://pypi.org/project/docling/)
- Its standard PDF pipeline downloads a layout model, uses TableFormer (FAST, or ACCURATE by default), and offers EasyOCR, RapidOCR, Tesseract or SuryaOCR. A `native` pipeline uses docling-parse alone, "with no layout, OCR, or table models". It uses 4 CPU threads by default. — [Docling advanced options](https://docling-project.github.io/docling/usage/advanced_options/)
- **Marker** (marker-pdf 2.2.1, 2026-11-27); Apache-2.0 code. It depends on `anthropic`, `openai`, `google-genai`, `onnxruntime`, `scikit-learn` and `surya-ocr` (weights restricted, see the OCR section). — [PyPI marker-pdf](https://pypi.org/project/marker-pdf/)
- **Unstructured** 0.27.39 (2026-12-02); Apache-2.0. Base dependencies include `spacy`, `numba`, `langdetect` and `unstructured-client`. — [PyPI unstructured](https://pypi.org/project/unstructured/)
- **MinerU** 4.3.0 (2026-12-01) uses `LicenseRef-MinerU-Open-Source-License` (not OSI-standard). Its dependencies include torch, onnxruntime, openai, tokenizers and a llama-cpp build. — [PyPI mineru](https://pypi.org/project/mineru/)
- **olmOCR** 0.4.27 (2026-03-12); Apache-2.0; AllenAI's VLM-based PDF OCR. — [PyPI olmocr](https://pypi.org/project/olmocr/)
- **gmft** 0.4.4 (2026-07-24); MIT; table extraction with Table Transformer via `transformers` and `torch`. — [PyPI gmft](https://pypi.org/project/gmft/)
- **pymupdf4llm / pymupdf-layout** 2.2 are installed by default with PyMuPDF 2.x, which carries an onnxruntime dependency (an ML layout model). — [PyPI pymupdf](https://pypi.org/project/pymupdf/); [PyMuPDF changelog](https://pymupdf.readthedocs.io/en/latest/changes.html)
- **Camelot `ml` flavor**: optional Table Transformer model. — [Camelot comparison](https://camelot-py.readthedocs.io/en/latest/user/comparison.html)

### Inferences
- **Docling** is the strongest ML option for multi-column tax-sale PDFs and scanned recorder documents: MIT, foundation-governed, CPU-capable. Its `native` pipeline (docling-parse, no models) and its declarative HTML and XLSX backends might be usable without ML, but whether `docling-slim` without extras avoids torch and onnx was not confirmed. If the owner allows ML, a reasonable boundary is an offline, pinned-model OCR/layout step whose text output is stored in the lake, so downstream matching stays deterministic and replayable.
- **Marker and Surya** are the weakest fit: LLM SDK dependencies and commercial-restricted weights.

### Gaps
- No source states whether Docling's or Marker's outputs are bit-for-bit reproducible across runs or hardware.
- Docling's layout-model name and license (expected "Heron", from IBM) were not confirmed on a fetched page.
