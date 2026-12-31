"""LandmarkWeb recorder searches (one adapter, one config per county). Offline."""

from __future__ import annotations

import dataclasses
import json
import re
import shutil
import urllib.parse
from collections.abc import Mapping
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import pytest
import yaml

from equity.adapters import landmarkweb as m
from equity.adapters.base import Fetched, FetchRequest
from equity.adapters.landmarkweb import (
    AccessBlocked,
    LandmarkClient,
    LandmarkWebRecorder,
    book_key,
    cell_parts,
    config_paths,
    doc_key,
    header_columns,
    landmarkweb_adapters,
    load_config,
    parse_row,
    record_key,
    us_date,
    wall_reason,
)
from equity.adapters.registry import REGISTRY, by_source_id
from equity.adapters.rows import canonical_json
from equity.schema.enums import DOC_TYPES, REF_TYPES

AT = datetime(2026, 12, 11, 20, tzinfo=UTC)
FIXTURES = Path(__file__).parents[1] / "fixtures" / "adapters"
CONFIG_DIR = Path(__file__).parents[2] / "config"
ENABLED = ("de.sussex.recorder_index", "fl.indian_river.recorder_index",
           "fl.martin.recorder_index", "fl.okeechobee.recorder_index",
           "fl.wakulla.recorder_index", "fl.walton.recorder_index",
           "nh.merrimack.recorder_index",
           "nv.churchill.recorder_index", "nv.elko.recorder_index")  # fmt: skip
# Configs written but switched off, awaiting an owner decision (Larimer: its frequent-user
# agreement).
DISABLED = ("co.larimer.recorder_index",)
STATE_FIPS = {"co": "08", "de": "10", "fl": "12", "nh": "33", "nv": "32"}
SEP = "<div class='nameSeperator'></div>"
SUSSEX = "de.sussex.recorder_index"
BASE = "https://deeds.sussexcountyde.gov/LandmarkWeb"

# The columns of Sussex's grid, as its RecordDateSearch results shell names them.
COLUMNS = ["number", "eye", "list", "status", "placeholder", "directname", "reversename",
           "recorddate", "documenttype", "booktype", "book", "page", "instrumentnumber",
           "town", "documentlinks", "legal", "imagecount", "docid", "doclinks"]  # fmt: skip


def _shell(columns: list[str]) -> str:
    """A RecordDateSearch results shell: a hidden typo'd first header row, then the real one
    (the placeholder column has only its class, as in the live page)."""
    ths = "".join(
        f'<th class="headerrow hidden {c}column">&nbsp;</th>' if c == "placeholder"
        else f'<th column="{c}" class="headerrow {c}column printableColumn">{c.title()}</th>'
        for c in columns
    )  # fmt: skip
    return (
        '<div><table id="resultsTable" class="display"><thead>'
        '<tr><th colunmn="directname"></th></tr>'
        f"<tr>{ths}</tr></thead><tbody></tbody></table></div>"
    )


def _cells(row_no: int, doc_id: int, **values: str) -> dict[str, str]:
    """One DataTables row in Sussex's column order; values by column name."""
    raw = {"number": f"nobreak_  {row_no}", "eye": "<i id='eye' class=''></i>",
           "list": "unclickable_<a href='javascript:void(0);'></a>", "status": "V",
           "placeholder": "hidden_", "imagecount": "nobreak_1", "docid": f"hidden_{doc_id}",
           "doclinks": "hidden_", "town": "nobreak_", "documentlinks": "nobreak_",
           "legal": ""}  # fmt: skip
    raw.update(values)
    cells = {str(i): raw.get(c, "") for i, c in enumerate(COLUMNS)}
    cells["DT_RowId"] = f"doc_{doc_id}_{row_no}"
    cells["DT_RowClass"] = "result"
    return cells


GRID = [
    _cells(1, 9001, directname=f"TESTOWNER A{SEP}TESTOWNER B", reversename="TEST BANK NA",
           recorddate="nobreak_12/01/2026", documenttype="nobreak_MTG-M", booktype="M",
           book="23074", page="0266", instrumentnumber="nobreak_2026000046001",
           legal=f"134-18.00-279.00{SEP}LOT 1 TEST ACRES\r\n"),
    _cells(2, 9002, directname="TEST BANK NA", reversename="TESTOWNER A",
           recorddate="nobreak_12/01/2026", documenttype="nobreak_SATISFACTION-S",
           booktype="S", book="1272", page="0279", instrumentnumber="nobreak_2026000046002",
           documentlinks="nobreak_M 14187 / 90\r\n",
           legal=f"134-18.00-284.00{SEP}MTG 14187-90\r\n"),
    _cells(3, 9003, directname="TESTOWNER C", reversename="TESTOWNER D",
           recorddate="nobreak_12/01/2026", documenttype="nobreak_DEATH CERTIFICATE",
           booktype="I", book="1", page="1", instrumentnumber="nobreak_2026000046003"),
    _cells(4, 9004, directname="TESTOWNER E", reversename="TEST STATE OF DELAWARE",
           recorddate="nobreak_12/01/2026", documenttype="nobreak_DEEDS-D", booktype="D",
           book="6500", page="1", instrumentnumber="nobreak_2026000046004"),
]  # fmt: skip

HOME = (
    "<html><head><title>Landmark Web Official Records Search</title></head><body>"
    f"<script>var disclaimerUrl = '{BASE}/Search/SetDisclaimer';</script></body></html>"
)
SEARCH = (
    '<select id="numberOfRecords-RecordDate" name="numberOfRecords"><option value="2000" '
    'selected="selected">2000</option><option value="100">100</option></select>'
    '<div class="recaptchasection-Name"></div>'
)


class FakeServer:
    """Answers the LandmarkWeb endpoints in order; records every call."""

    def __init__(self, grid: list[dict[str, str]], search: str = SEARCH,
                 shells: list[str] | None = None, disclaimer: bytes = b"",
                 most: int = 10**6, more: int = 0) -> None:  # fmt: skip
        self.grid = grid
        self.most, self.more = most, more  # rows a page holds at most; documents never listed
        self.search = search
        self.shells = shells if shells is not None else [_shell(COLUMNS)]
        self.disclaimer = disclaimer
        self.calls: list[tuple[str, str, dict[str, str]]] = []

    def get(self, url: str, headers: Mapping[str, str], timeout: float) -> tuple[int, bytes, str]:
        path = urllib.parse.urlsplit(url).path
        self.calls.append(("GET", path, {}))
        if path.endswith("/robots.txt"):
            return 404, b"", "text/html"
        if path == "/LandmarkWeb/":
            return 200, HOME.encode(), "text/html"
        if path == "/LandmarkWeb/search/index":
            return 200, self.search.encode(), "text/html"
        return 404, b"", "text/html"

    def post(
        self, url: str, headers: Mapping[str, str], body: bytes, timeout: float
    ) -> tuple[int, bytes, str]:
        path = urllib.parse.urlsplit(url).path
        form = dict(urllib.parse.parse_qsl(body.decode(), keep_blank_values=True))
        self.calls.append(("POST", path, form))
        assert headers["X-Requested-With"] == "XMLHttpRequest"
        if path.endswith("/Search/SetDisclaimer"):
            return 200, self.disclaimer, "text/html"
        if path.endswith("/Search/RecordDateSearch"):
            shell = self.shells.pop(0) if len(self.shells) > 1 else self.shells[0]
            return 200, shell.encode(), "text/html"
        if path.endswith("/Search/GetSearchResults"):
            start, length = int(form["start"]), min(self.most, int(form["length"]))
            total = len(self.grid) + self.more
            page = {"draw": int(form["draw"]), "recordsTotal": total, "recordsFiltered": total,
                    "data": self.grid[start : start + length]}  # fmt: skip
            return 200, json.dumps(page).encode(), "application/json"
        return 404, b"", "text/html"


def _adapter(server: FakeServer, page_size: int = 2) -> LandmarkWebRecorder:
    client = LandmarkClient(min_interval_s=0, retries=0, transport=server.get,
                            post_transport=server.post, sleep=lambda _s: None,
                            now=lambda: AT)  # fmt: skip
    a = by_source_id(SUSSEX)(client=client)
    assert isinstance(a, LandmarkWebRecorder)
    a.config = dataclasses.replace(a.config, page_size=page_size)
    return a


def _norm(source_id: str, body: Mapping[str, Any]) -> list[tuple[str, dict[str, Any]]]:
    f = Fetched(source_id, "https://x.test/x", AT, 200, canonical_json(body), "")
    return [(r.table, dict(r.row)) for r in by_source_id(source_id)().normalize(f)]


def _of(out: list[tuple[str, dict[str, Any]]], table: str) -> list[dict[str, Any]]:
    return [r for t, r in out if t == table]


def _issues(out: list[tuple[str, dict[str, Any]]]) -> list[str]:
    return [r["issue_code"] for r in _of(out, "data_issue")]


# -- configs ---------------------------------------------------------------------------------


def test_every_county_config_is_valid_and_mapped_to_the_ontology() -> None:
    paths = config_paths()
    assert [p.stem for p in paths] == sorted(ENABLED + DISABLED)
    for path in paths:
        cfg = load_config(path)
        state = cfg.source_id.split(".")[0]
        assert cfg.county_fips.startswith(STATE_FIPS[state]), cfg.source_id
        assert cfg.enabled == (cfg.source_id in ENABLED)
        assert cfg.first_day == date(2016, 12, 11)  # owner decision 2026-12-11: 10 years
        assert cfg.min_interval_s >= 2
        # The largest "Show first N records" option each county offers.
        assert cfg.record_count in (2000, 5000) and cfg.page_size == 500
        assert cfg.base_url.startswith("https://") and not cfg.base_url.endswith("/")
        for spec in cfg.doc_types.values():
            assert spec.doc_type in DOC_TYPES
            assert spec.ref is None or spec.ref in REF_TYPES
        assert not cfg.exclude & set(cfg.doc_types)
        assert {"url", "summary", "checked_on", "robots_checked_on", "cost_model",
                "owner_decision"} <= set(cfg.terms)  # fmt: skip
        assert "disclaimer click-throughs" in cfg.terms["owner_decision"]
        # Vital records are never loaded.
        assert any("DEATH" in x for x in cfg.exclude), cfg.source_id


def test_per_county_mapping() -> None:
    sussex = load_config(CONFIG_DIR / "recorders/landmarkweb/de.sussex.recorder_index.yaml")
    assert sussex.spec("MTG-M") == m.DocSpec("MORTGAGE", "borrower", "lender")
    assert sussex.spec("satisfaction-s") == m.DocSpec("RELEASE", "creditor", "debtor", "releases")
    assert sussex.spec("FEDERAL TAX LIEN") == m.DocSpec("TAX_LIEN_FEDERAL", "debtor", "creditor")
    assert sussex.spec("FEDERAL  TAX RELEASE") == m.DocSpec("RELEASE", "creditor", "debtor")
    # the labels used until August 2018: these mortgages once loaded as OTHER, seen by no lien list
    assert sussex.spec("MORTGAGE") == sussex.spec("MTG-M")
    assert sussex.spec("SATISFACTION") == sussex.spec("SATISFACTION-S")
    assert sussex.spec("FEDERAL TAX RELEASE-M") == sussex.spec("FEDERAL TAX RELEASE")
    assert sussex.spec("TERMINATION-U").doc_type == "RELEASE"
    assert sussex.spec("SUBORDINATION-M").doc_type == "SUBORDINATION"
    assert sussex.excluded("Death Certificate")
    assert sussex.parcel_pattern is not None and sussex.parcel_pattern.match("134-18.00-279.00")
    assert not sussex.parcel_pattern.match("MTG 14187-90")

    ir = load_config(CONFIG_DIR / "recorders/landmarkweb/fl.indian_river.recorder_index.yaml")
    assert ir.spec("CERTIFIED COPY JUDGEMENT") == m.DocSpec("JUDGMENT_LIEN", "creditor", "debtor")
    assert ir.spec("LIEN (DOR)") == m.DocSpec("TAX_LIEN_STATE", "creditor", "debtor")
    assert ir.spec("FINANCING STATEMENT/UCC") == m.DocSpec("FIXTURE_FILING", "debtor", "creditor")
    assert ir.excluded("JUDGMENT (FAMILY)") and ir.excluded("Marriage License w/o Course")
    assert ir.parcel_pattern is not None and ir.parcel_pattern.match("30380000001017000001.0")

    martin = load_config(CONFIG_DIR / "recorders/landmarkweb/fl.martin.recorder_index.yaml")
    assert martin.spec("COURT JUDGMENT") == m.DocSpec("JUDGMENT_LIEN", "creditor", "debtor")
    assert martin.spec("SATISFACTION") == m.DocSpec("RELEASE", "creditor", "debtor", "releases")
    assert martin.excluded("JUDGMENT - CRIMINAL") and martin.parcel_pattern is None
    # No parcel id in Martin's grid: a partial release cannot state its scope, so no ref.
    assert martin.spec("PARTIAL RELEASE") == m.DocSpec("PARTIAL_RELEASE", "creditor", "debtor")

    wakulla = load_config(CONFIG_DIR / "recorders/landmarkweb/fl.wakulla.recorder_index.yaml")
    assert wakulla.spec("CIVIL JUDGMENT") == m.DocSpec("JUDGMENT_LIEN", "creditor", "debtor")
    assert wakulla.spec("FEDERAL TAX LIEN") == m.DocSpec("TAX_LIEN_FEDERAL", "other", "other")
    assert wakulla.excluded("ORDER-DOMESTIC") and wakulla.excluded("JUD")
    assert wakulla.spec("JUD1 W/PAYMENT") is None  # not seen: loads as OTHER

    okee = load_config(CONFIG_DIR / "recorders/landmarkweb/fl.okeechobee.recorder_index.yaml")
    assert okee.spec("CIVIL JUDGMENT") == m.DocSpec("JUDGMENT_LIEN", "creditor", "debtor")
    assert okee.spec("CERTIFIED COPY OF COURT JUDGMENT") == m.DocSpec(
        "JUDGMENT_LIEN", "creditor", "debtor")  # fmt: skip
    assert okee.spec("SATISFACTION") == m.DocSpec("RELEASE", "creditor", "debtor", "releases")
    assert okee.excluded("JUDGMENT") and okee.excluded("CRIMINAL JUDGMENT")
    # The clerk writes the parcel id with dashes, the DOR roll without.
    assert okee.parcel_id("1-15-37-35-0A00-00001-A000") == "11537350A0000001A000"
    assert okee.parcel_id("47 2026 CA 000123") is None
    assert okee.instrument_links and okee.exclude_legal is not None
    # Criminal, juvenile and family-law case numbers keep a row out; civil ones do not.
    for case in ("47 2026 CF 000123", "2026 000123 MM", "47 2026 DR 000123", "2026 CJ 12",
                 "26 123 CF", "47 2026 CT 000123A"):  # fmt: skip
        assert okee.excluded_row({"documenttype": "SATISFACTION", "legal": [case]}), case
    civil = ("47 2026 CA 000123", "2026 000123 SC", "2026 000123 CC", "47 2026 CP 000123",
             "1-15-37-35-0A00-00001-A000", "1234 NW 12TH CT",
             "1234 DR MARTIN LUTHER KING")  # fmt: skip
    for keep in civil:
        assert not okee.excluded_row({"documenttype": "SATISFACTION", "legal": [keep]}), keep

    merr = load_config(CONFIG_DIR / "recorders/landmarkweb/nh.merrimack.recorder_index.yaml")
    assert merr.spec("JUDGMENT") == m.DocSpec("JUDGMENT_LIEN", "debtor", "creditor")
    assert merr.spec("TAX LIEN") == m.DocSpec("TAX_LIEN_FEDERAL", "debtor", "creditor")
    assert merr.spec("DISCH") == m.DocSpec("RELEASE", "debtor", "creditor", "releases")
    assert merr.spec("NOTC OF DECISION") == m.DocSpec("OTHER", "other", "other")
    assert merr.legal_cite("3812-1045") == "OPR-3812-1045" and merr.legal_cite("LOT 12") is None
    assert merr.excluded("DEATH CTF") and merr.parcel_pattern is None

    churchill = load_config(CONFIG_DIR / "recorders/landmarkweb/nv.churchill.recorder_index.yaml")
    assert churchill.spec("JUDGMENT") == m.DocSpec("JUDGMENT_LIEN", "debtor", "creditor")
    assert churchill.spec("CERTIFICATE-TAX LIEN") == m.DocSpec(
        "TAX_LIEN_STATE", "creditor", "debtor")  # fmt: skip
    assert churchill.excluded("Amended Marriage Certificate") and churchill.excluded("DIVORCE")
    assert not churchill.instrument_links

    elko = load_config(CONFIG_DIR / "recorders/landmarkweb/nv.elko.recorder_index.yaml")
    assert elko.spec("JUDGMENT") == m.DocSpec("JUDGMENT_LIEN", "creditor", "debtor")
    assert elko.spec("SATISFACTN/JUDGMENT") == m.DocSpec("RELEASE", "creditor", "debtor",
                                                         "releases")  # fmt: skip
    assert elko.spec("FEDERAL TAX LIEN") == m.DocSpec("TAX_LIEN_FEDERAL", "debtor", "creditor")
    assert elko.excluded("MARRIAGE CERTIFICATE") and elko.excluded("ADOPTION")
    assert elko.link_target("845123") == "inst-845123"

    larimer = load_config(CONFIG_DIR / "recorders/landmarkweb/co.larimer.recorder_index.yaml")
    assert not larimer.enabled  # the owner decides on the frequent-user agreement
    assert larimer.spec("TRANSCRIPT OF JUDGMENT") == m.DocSpec("JUDGMENT_LIEN", "debtor",
                                                               "creditor")  # fmt: skip
    assert larimer.link_target("20260012345 RE 0 / 0") == "inst-20260012345"
    assert larimer.excluded("CHILD SUPPORT LIEN")


def _write_county(tmp_path: Path, sid: str = "zz.test.recorder_index", **over: Any) -> Path:
    d: dict[str, Any] = {
        "source_id": sid, "platform": "landmarkweb", "enabled": True, "county_fips": "99001",
        "base_url": "https://lw.test/LandmarkWeb", "first_day": None, "record_count": 2000,
        "doc_types": {"MTG": {"doc_type": "MORTGAGE", "direct": "borrower", "reverse": "lender"}},
        "exclude": ["DEATH CERTIFICATE"],
        "terms": {"url": "u", "summary": "s", "checked_on": "2026-12-11",
                  "robots_checked_on": "2026-12-11", "cost_model": "free"},
    }  # fmt: skip
    d.update(over)
    (tmp_path / "sources.yaml").write_text(
        yaml.safe_dump({sid: {"min_interval_s": 3.0}}), encoding="utf-8"
    )
    path = tmp_path / f"{d.pop('file', sid)}.yaml"
    path.write_text(yaml.safe_dump(d), encoding="utf-8")
    return path


@pytest.mark.parametrize(
    ("over", "message"),
    [
        ({"doc_types": {"X": {"doc_type": "MORTGAGES", "direct": "other", "reverse": "other"}}},
         "unknown doc_type"),
        ({"doc_types": {"X": {"doc_type": "MORTGAGE", "direct": "payer", "reverse": "other"}}},
         "unknown role"),
        ({"doc_types": {"X": {"doc_type": "RELEASE", "direct": "other", "reverse": "other",
                              "ref": "cancels"}}}, "unknown ref"),
        ({"exclude": ["mtg"]}, "excluded and mapped"),
        ({"platform": "tyler"}, "platform"),
        ({"county_fips": "9901"}, "county_fips"),
        ({"file": "other.name"}, "file name"),
        ({"doc_links": "reception"}, "doc_links"),
        ({"legal_ref": {"pattern": r"^(\d+)$", "book_type": "OPR"}}, "capture book and page"),
    ],
)  # fmt: skip
def test_load_config_rejects_what_it_cannot_trust(
    tmp_path: Path, over: dict[str, Any], message: str
) -> None:
    path = _write_county(tmp_path, **over)
    with pytest.raises(ValueError, match=message):
        load_config(path, tmp_path)


def test_load_config_needs_a_polite_interval(tmp_path: Path) -> None:
    path = _write_county(tmp_path)
    (tmp_path / "sources.yaml").write_text(
        yaml.safe_dump({"zz.test.recorder_index": {"min_interval_s": 1.0}}), encoding="utf-8"
    )
    with pytest.raises(ValueError, match="at least 2"):
        load_config(path, tmp_path)
    (tmp_path / "sources.yaml").write_text("{}", encoding="utf-8")
    with pytest.raises(KeyError):
        load_config(path, tmp_path)


def test_only_enabled_counties_are_registered(tmp_path: Path) -> None:
    registered = {c.source_id for c in REGISTRY if issubclass(c, LandmarkWebRecorder)}
    assert registered == set(ENABLED)
    for sid in ENABLED:
        cls = by_source_id(sid)
        assert cls.config_path.stem == sid and cls().config.source_id == sid
    # A config switched off (e.g. awaiting an owner decision) makes no adapter.
    src = CONFIG_DIR / "recorders/landmarkweb"
    shutil.copy(src / "fl.martin.recorder_index.yaml", tmp_path)
    off = yaml.safe_load((src / "de.sussex.recorder_index.yaml").read_text(encoding="utf-8"))
    off["enabled"] = False
    (tmp_path / "de.sussex.recorder_index.yaml").write_text(yaml.safe_dump(off), "utf-8")
    assert [c.source_id for c in landmarkweb_adapters(tmp_path)] == ["fl.martin.recorder_index"]


# -- parsing ---------------------------------------------------------------------------------


def test_helpers() -> None:
    assert us_date("12/01/2026") == date(2026, 12, 1)
    assert us_date("12/1/2026 8:34:50 AM") == date(2026, 12, 1)
    assert us_date("") is None and us_date("2/30/2026") is None and us_date("x/y/z") is None
    assert book_key("O", "3239", "2343") == "O-3239-2343"
    assert book_key("M", "014187", "0090") == "M-14187-90"
    assert book_key("", "12", "3") == "BK-12-3"
    assert book_key("OR", "", "3") is None and book_key("OR", "12A", "3") is None
    assert record_key({"booktype": "S", "book": "1272", "page": "0279"}) == "S-1272-279"
    assert record_key({"instrumentnumber": "2026000046866"}) == "inst-2026000046866"
    assert record_key({}) is None
    assert doc_key("  Lis   pendens ") == "LIS PENDENS"
    assert m._fake_like("134-18.00-279.00") != "134-18.00-279.00"
    assert len(m._fake_like("134-18.00-279.00")) == len("134-18.00-279.00")


def test_cell_parts_strip_display_prefixes_and_split_names() -> None:
    assert cell_parts("nobreak_12/01/2026") == ["12/01/2026"]
    assert cell_parts("hidden_legalfield_") == []
    assert cell_parts(None) == []
    assert cell_parts(f"TESTOWNER A{SEP}TEST &amp; CO LLC\r\n") == ["TESTOWNER A", "TEST & CO LLC"]


def test_header_columns_name_the_grid() -> None:
    assert header_columns(_shell(COLUMNS)) == COLUMNS
    # A th with neither a column attribute nor a <name>column class falls back to its text.
    assert header_columns('<th class="headerrow">Doc Type</th>') == ["doctype"]


def test_parse_row_keeps_the_index_fields() -> None:
    row = parse_row(COLUMNS, GRID[1])
    assert row == {
        "parties": [{"side": "direct", "name": "TEST BANK NA"},
                    {"side": "reverse", "name": "TESTOWNER A"}],
        "doc_id": "9002", "status": "V", "recorddate": "12/01/2026",
        "documenttype": "SATISFACTION-S", "booktype": "S", "book": "1272", "page": "0279",
        "instrumentnumber": "2026000046002", "documentlinks": ["M 14187 / 90"],
        "legal": ["134-18.00-284.00", "MTG 14187-90"],
    }  # fmt: skip
    two = parse_row(COLUMNS, _cells(9, 1, documentlinks="nobreak_O 1 / 2, O 3 / 4"))
    assert two["documentlinks"] == ["O 1 / 2", "O 3 / 4"]
    # Links past the first few hide behind a "+" button: the grid joins them with _PLUS_.
    more = parse_row(COLUMNS, _cells(9, 1, documentlinks="nobreak_2026001234,_PLUS_O 3 / 4"
                                                         "_PLUS_2025000001"))  # fmt: skip
    assert more["documentlinks"] == ["2026001234", "O 3 / 4", "2025000001"]


# -- CAPTCHAs and bot walls ------------------------------------------------------------------


@pytest.mark.parametrize(
    ("page", "reason"),
    [
        ("var ReCaptchaSiteKeyV3Active = 'True';", "reCAPTCHA v3 active"),
        ('<script src="https://www.google.com/recaptcha/api.js?render=6LcTESTKEY"></script>',
         "reCAPTCHA script"),
        ('<div class="recaptchasection-RecordDate" data-sitekey="6LdTESTKEYTESTKEYTESTKEYTEST">',
         "reCAPTCHA site key"),
        ('<div class="g-recaptcha"></div>', "reCAPTCHA widget"),
        ('<script src="https://js.hcaptcha.com/1/api.js"></script>', "hCaptcha"),
        ('<div class="cf-turnstile"></div>', "Turnstile"),
        ("<title>Just a moment...</title>", "Cloudflare challenge"),
        ("<title>Attention Required! | Cloudflare</title> Sorry, you have been blocked",
         "Cloudflare block"),
        ("<HTML><HEAD><TITLE>Access Denied</TITLE></HEAD>", "Akamai block"),
        ("The requested URL was rejected. Please consult with your administrator.", "F5 block"),
        ("Invalid Captcha", "server asked for a CAPTCHA"),
    ],
)  # fmt: skip
def test_walls_are_recognized(page: str, reason: str) -> None:
    assert wall_reason(page) == reason


@pytest.mark.parametrize(
    "page",
    [
        SEARCH,
        HOME,
        # Indian River: reCAPTCHA v3 switched off.
        "var ReCaptchaSiteKeyV3Active = '';",
        # Bay: sections it does not use carry a placeholder key.
        '<div data-sitekey="not in use.  text needed to satisfy jquery lib"></div>',
        # Douglas CO's landing page: Cloudflare's passive script, no challenge.
        '<script src="/cdn-cgi/challenge-platform/scripts/jsd/main.js"></script>',
        # Indian River's search page rewrites the server's message in a script.
        "if ($.trim(this.nodeValue) === 'Invalid Captcha') { this.nodeValue = '...'; }",
    ],
)
def test_ordinary_pages_are_not_walls(page: str) -> None:
    assert wall_reason(page) is None


def test_a_captcha_on_the_search_page_stops_before_any_search() -> None:
    server = FakeServer(GRID, search=SEARCH + "<script>ReCaptchaSiteKeyV3Active = 'True'</script>")
    a = _adapter(server)
    with pytest.raises(AccessBlocked, match="reCAPTCHA v3 active"):
        a.fetch(FetchRequest({"day": "2026-12-01"}))
    assert not any(p.endswith("RecordDateSearch") for _, p, _ in server.calls)


def test_a_blocked_disclaimer_stops_the_session() -> None:
    blocked = b"<title>Attention Required! | Cloudflare</title>"
    server = FakeServer(GRID, disclaimer=blocked)
    with pytest.raises(AccessBlocked, match="Cloudflare block"):
        _adapter(server).fetch(FetchRequest({"day": "2026-12-01"}))
    assert [p for _, p, _ in server.calls][-1].endswith("SetDisclaimer")


def test_a_captcha_answer_to_the_search_raises() -> None:
    server = FakeServer(GRID, shells=["Invalid Captcha"])
    with pytest.raises(AccessBlocked, match="server asked for a CAPTCHA"):
        _adapter(server).fetch(FetchRequest({"day": "2026-12-01"}))


# -- the session and a day's search ----------------------------------------------------------


def test_disclaimer_session_then_record_date_search_and_paging() -> None:
    server = FakeServer(GRID)
    a = _adapter(server, page_size=3)
    fetched = a.fetch(FetchRequest({"day": "2026-12-01"}))
    paths = [(verb, p.removeprefix("/LandmarkWeb")) for verb, p, _ in server.calls]
    assert paths == [
        ("GET", "/robots.txt"),
        ("GET", "/"),
        ("POST", "/Search/SetDisclaimer"),
        ("GET", "/search/index"),
        ("POST", "/Search/RecordDateSearch"),
        ("POST", "/Search/GetSearchResults"),
        ("POST", "/Search/GetSearchResults"),
    ]
    criteria = server.calls[4][2]
    assert criteria["beginDate"] == criteria["endDate"] == "12/01/2026"
    assert criteria["recordCount"] == "2000" and criteria["g-recaptcha-response"] == ""
    assert [(c[2]["start"], c[2]["length"]) for c in server.calls[5:]] == [("0", "3"), ("3", "3")]
    body = json.loads(fetched.content)
    assert body["records_total"] == 4 and body["capped"] is False
    assert body["columns"] == COLUMNS
    # The death certificate is dropped before anything is stored.
    assert [r["documenttype"] for r in body["rows"]] == ["MTG-M", "SATISFACTION-S", "DEEDS-D"]
    day = "beginDate=12/01/2026&endDate=12/01/2026"
    assert fetched.request == f"{BASE}/Search/RecordDateSearch?{day}"
    # The session is kept: the next day is one search plus its grid page.
    server.calls.clear()
    a.fetch(FetchRequest({"day": "2026-12-02"}))
    assert [p.rsplit("/", 1)[1] for _, p, _ in server.calls] == ["RecordDateSearch",
                                                                 "GetSearchResults",
                                                                 "GetSearchResults"]  # fmt: skip


def test_a_page_cut_short_by_the_site_is_read_on_from_where_it_stopped() -> None:
    server = FakeServer(GRID, most=2)
    a = _adapter(server, page_size=3)
    body = json.loads(a.fetch(FetchRequest({"day": "2026-12-01"})).content)
    assert body["read"] == body["records_total"] == 4
    starts = [c[2]["start"] for c in server.calls if c[1].endswith("GetSearchResults")]
    assert starts == ["0", "2"]


def test_fewer_rows_than_the_site_counted_is_a_data_issue() -> None:
    server = FakeServer(GRID, more=3)  # counts three documents it never lists
    body = json.loads(_adapter(server).fetch(FetchRequest({"day": "2026-12-01"})).content)
    assert (body["read"], body["records_total"]) == (4, 7)
    out = _norm(SUSSEX, body)
    assert _issues(out).count("day_rows_missing") == 1
    # A body stored before `read` was kept says nothing either way.
    del body["read"]
    assert "day_rows_missing" not in _issues(_norm(SUSSEX, body))


def _paged(pages: list[tuple[int, list[dict[str, str]]]]) -> dict[str, Any]:
    """The stored day of a site that answers these (recordsTotal, rows) pages in turn, and then
    empty ones."""
    server = FakeServer(GRID)
    a = _adapter(server)
    post = server.post

    def answer(url: str, headers: Mapping[str, str], body: bytes, timeout: float
               ) -> tuple[int, bytes, str]:  # fmt: skip
        if not url.endswith("/Search/GetSearchResults"):
            return post(url, headers, body, timeout)
        total, rows = pages.pop(0) if pages else (0, [])
        return 200, json.dumps({"recordsTotal": total, "data": rows}).encode(), "application/json"

    a.client.post_transport = answer
    body: dict[str, Any] = json.loads(a.fetch(FetchRequest({"day": "2026-12-01"})).content)
    return body


def _deed(row_no: int, doc_id: int, owner: str, **values: str) -> dict[str, str]:
    told = {"directname": owner, "reversename": "TEST BANK NA",
            "recorddate": "nobreak_12/01/2026", "documenttype": "nobreak_DEEDS-D",
            "booktype": "D", "book": "6500", "page": str(doc_id),
            "instrumentnumber": f"nobreak_{doc_id}", **values}  # fmt: skip
    return _cells(row_no, doc_id, **told)


@pytest.mark.parametrize("row_ids", [True, False])
def test_a_page_that_repeats_an_earlier_row_does_not_stand_in_for_the_one_it_hid(
    row_ids: bool,
) -> None:
    # The repeat has a row number of its own, and the clerk verified it in between.
    rows = [_deed(1, 9001, "TESTOWNER A"), _deed(2, 9002, "TESTOWNER B", status="I"),
            _deed(3, 9002, "TESTOWNER B"), _deed(4, 9004, "TESTOWNER D")]  # fmt: skip
    if not row_ids:
        for cells in rows:
            del cells["DT_RowId"]
    body = _paged([(4, rows[:2]), (4, rows[2:])])
    assert (body["read"], body["records_total"]) == (3, 4)
    assert "day_rows_missing" in _issues(_norm(SUSSEX, body))
    # A site that answers its first page for ever is left at once.
    body = _paged([(4, rows[:2])] * 9)
    assert body["read"] == 2 and "day_rows_missing" in _issues(_norm(SUSSEX, body))


def test_a_document_of_several_rows_is_one_with_all_its_names() -> None:
    rows = [_deed(1, 9001, "TESTOWNER A"),
            _deed(2, 9002, "TESTOWNER B", legal="134-18.00-279.00"),
            _deed(3, 9002, "TESTOWNER C", legal="134-18.00-284.00"),
            _deed(4, 9003, "TESTOWNER D")]  # fmt: skip
    for pages in ([(4, rows)], [(4, rows[:2]), (4, rows[2:])]):  # also over a page break
        body = _paged(pages)
        out = _norm(SUSSEX, body)
        assert "read" not in body and _issues(out) == []
        assert len(_of(out, "instrument")) == 3 and len(_of(out, "instrument_parcel")) == 2
        assert {r["raw_name"] for r in _of(out, "party")} == {
            "TESTOWNER A", "TESTOWNER B", "TESTOWNER C", "TESTOWNER D", "TEST BANK NA"}  # fmt: skip


def test_more_rows_than_the_site_counted_are_read_on_and_reported() -> None:
    body = _paged([(1, GRID[:2]), (1, GRID[2:])])
    assert (body["read"], body["records_total"]) == (4, 1)
    assert _issues(_norm(SUSSEX, body)).count("result_count_mismatch") == 1


def test_a_day_that_adds_up_is_stored_as_it_was_before_the_rows_were_counted() -> None:
    rows = [_deed(1, 9001, "TESTOWNER A"), _deed(2, 9002, "TESTOWNER B")]
    body = _paged([(2, rows)])
    assert set(body) == {"day", "columns", "records_total", "record_count", "capped", "rows"}
    assert _issues(_norm(SUSSEX, body)) == []


def test_a_day_stored_without_its_count_of_rows_says_it_cannot_tell() -> None:
    body = _paged([(4, GRID)])  # one of the four is a death certificate, never stored
    assert (body["read"], len(body["rows"])) == (4, 3)
    assert "rows_read_unknown" not in _issues(_norm(SUSSEX, body))
    del body["read"]
    out = _norm(SUSSEX, body)
    assert _issues(out).count("rows_read_unknown") == 1 and "day_rows_missing" not in _issues(out)


def test_two_documents_nothing_tells_apart_but_their_names_are_reported() -> None:
    row = _row("DEEDS-D", "1", "2", number="")
    other = {**row, "parties": [{"side": "direct", "name": "TESTOWNER Z"}]}
    out = _norm(SUSSEX, _day(row, other, {**row, "status": "I"}))
    assert _issues(out) == ["number_repeated"] and len(_of(out, "instrument")) == 1


def test_a_count_that_vanishes_on_a_later_page_does_not_hide_the_rest() -> None:
    body = _paged([(4, GRID[:2]), (0, [])])
    assert (body["read"], body["records_total"]) == (2, 4)
    assert "day_rows_missing" in _issues(_norm(SUSSEX, body))


def test_two_documents_of_one_book_and_page_are_reported() -> None:
    other = _cells(5, 9005, directname="TESTOWNER F", reversename="TESTOWNER G",
                   recorddate="nobreak_12/01/2026", documenttype="nobreak_DEEDS-D", booktype="D",
                   book="6500", page="1", instrumentnumber="nobreak_2026000046005")  # fmt: skip
    body = _paged([(3, [GRID[3], other, GRID[3]])])
    details = [r["detail"] for r in _of(_norm(SUSSEX, body), "data_issue")
               if r["issue_code"] == "number_repeated"]  # fmt: skip
    assert len(details) == 1 and details[0]["not_loaded"] == ["DEEDS-D"]  # the plain repeat is not


def test_fetch_leaves_out_rows_whose_legal_line_is_excluded() -> None:
    a = _adapter(FakeServer(GRID))
    a.config = dataclasses.replace(a.config, exclude_legal=re.compile(r"MTG \d+-\d+$"))
    body = json.loads(a.fetch(FetchRequest({"day": "2026-12-01"})).content)
    # The satisfaction's second legal line matches; the death certificate is an excluded type.
    assert [r["documenttype"] for r in body["rows"]] == ["MTG-M", "DEEDS-D"]


def test_limit_keeps_n_rows_per_doc_type() -> None:
    grid = [*GRID, _cells(5, 9005, documenttype="nobreak_MTG-M", recorddate="12/01/2026",
                          booktype="M", book="2", page="3")]  # fmt: skip
    body = json.loads(_adapter(FakeServer(grid)).fetch(
        FetchRequest({"day": "2026-12-01", "limit": "1"})).content)  # fmt: skip
    assert [r["documenttype"] for r in body["rows"]] == ["MTG-M", "SATISFACTION-S", "DEEDS-D"]


def test_a_lost_session_is_restarted_once() -> None:
    server = FakeServer(GRID, shells=["<div>Your session has expired</div>", _shell(COLUMNS)])
    body = json.loads(_adapter(server).fetch(FetchRequest({"day": "2026-12-01"})).content)
    assert len(body["rows"]) == 3
    assert sum(p.endswith("SetDisclaimer") for _, p, _ in server.calls) == 2
    server = FakeServer(GRID, shells=["<div>no results</div>"])
    with pytest.raises(RuntimeError, match="failed twice"):
        _adapter(server).fetch(FetchRequest({"day": "2026-12-01"}))


def test_the_record_count_must_still_be_offered() -> None:
    server = FakeServer(GRID, search=SEARCH.replace('"2000"', '"1000"'))
    with pytest.raises(RuntimeError, match="no longer offers record_count 2000"):
        _adapter(server).fetch(FetchRequest({"day": "2026-12-01"}))


def test_partitions_need_the_owner_first_day() -> None:
    a = _adapter(FakeServer(GRID))
    a.config = dataclasses.replace(a.config, first_day=None)
    with pytest.raises(RuntimeError, match="first_day is not set"):
        list(a.partitions())
    a.config = dataclasses.replace(a.config, first_day=date(2026, 11, 25))
    assert list(a.partitions()) == [  # through 2026-11-27: AT less INDEX_LAG_DAYS
        {"day": "2026-11-25"},
        {"day": "2026-11-26"},
        {"day": "2026-11-27"},
    ]


def test_health() -> None:
    assert _adapter(FakeServer(GRID)).health().ok
    server = FakeServer(GRID)
    server.get = lambda url, headers, timeout: (403, b"Attention Required! | Cloudflare", "")  # type: ignore[method-assign]
    report = _adapter(server).health()
    assert not report.ok and "Cloudflare block" in report.detail


# -- normalize -------------------------------------------------------------------------------


def _day(*rows: dict[str, Any], total: int | None = None) -> dict[str, Any]:
    return {"day": "2026-12-01", "columns": COLUMNS, "records_total": total or len(rows),
            "record_count": 2000, "capped": (total or 0) >= 2000, "rows": list(rows)}  # fmt: skip


def _row(doc_type: str, book: str, page: str, **extra: Any) -> dict[str, Any]:
    row = {"documenttype": doc_type, "booktype": extra.pop("booktype", "M"), "book": book,
           "page": page, "recorddate": "12/01/2026", "status": "V",
           "instrumentnumber": extra.pop("number", f"20260000{book}{page}"),
           "parties": [{"side": "direct", "name": "TESTOWNER A"},
                       {"side": "reverse", "name": "TEST BANK NA"}]}  # fmt: skip
    row.update(extra)
    return row


def test_normalize_roles_parcels_and_refs() -> None:
    out = _norm(SUSSEX, _day(
        _row("MTG-M", "23074", "0266", legal=["134-18.00-279.00", "LOT 1 TEST ACRES"]),
        _row("SATISFACTION-S", "1272", "0279", booktype="S", documentlinks=["M 14187 / 90"],
             legal=["134-18.00-284.00"]),
        _row("FEDERAL TAX LIEN", "6501", "1", legal=["123456789"]),
    ))  # fmt: skip
    inst = {r["instrument_uid"]: r for r in _of(out, "instrument")}
    mtg = inst[f"{SUSSEX}:M-23074-266"]
    assert mtg["doc_type"] == "MORTGAGE" and mtg["doc_type_raw"] == "MTG-M"
    assert mtg["recorded_on"] == date(2026, 12, 1) and mtg["book"] == "23074"
    assert mtg["legal_desc_raw"] == "LOT 1 TEST ACRES"
    assert mtg["recorded_seq"] == int("20260000230740266")
    assert inst[f"{SUSSEX}:S-1272-279"]["doc_type"] == "RELEASE"
    assert inst[f"{SUSSEX}:M-6501-1"]["doc_type"] == "TAX_LIEN_FEDERAL"
    roles = {(r["instrument_uid"].split(":")[1], r["role"]) for r in _of(out, "instrument_party")}
    assert roles == {("M-23074-266", "borrower"), ("M-23074-266", "lender"),
                     ("S-1272-279", "creditor"), ("S-1272-279", "debtor"),
                     ("M-6501-1", "debtor"), ("M-6501-1", "creditor")}  # fmt: skip
    links = {(r["instrument_uid"].split(":")[1], r["parcel_uid"])
             for r in _of(out, "instrument_parcel")}  # fmt: skip
    assert links == {("M-23074-266", "10005-134-18.00-279.00"),
                     ("S-1272-279", "10005-134-18.00-284.00")}  # fmt: skip
    (ref,) = _of(out, "instrument_ref")
    assert (ref["from_uid"], ref["to_uid"], ref["ref_type"], ref["scope_parcel_uid"],
            ref["method"]) == (f"{SUSSEX}:S-1272-279", f"{SUSSEX}:M-14187-90", "releases",
                               None, "index_xref")  # fmt: skip
    assert _issues(out) == []


def test_normalize_flags_what_it_cannot_trust() -> None:
    out = _norm(SUSSEX, _day(
        _row("NEW KIND OF THING", "1", "1"),
        _row("DEEDS-D", "2", "2", status="I"),
        _row("PARTIAL RELEASE OF FS", "3", "3", documentlinks=["U 1 / 2", "see file"],
             legal=["134-18.00-279.00", "134-18.00-284.00"]),
        _row("DEATH CERTIFICATE", "4", "4"),
        _row("DEEDS-D", "", "", number=""),
        _row("DEEDS-D", "5", "5", recorddate="12/31/2026"),
        _row("DEEDS-D", "2", "2"),  # the same document again
        total=2000,
    ))  # fmt: skip
    assert _issues(out) == [
        "day_capped",
        "unknown_doc_code",
        "unverified_index_row",
        "partial_release_scope_ambiguous",
        "unparsable_doc_link",
        "missing_book_page_and_number",
        "recorded_after_retrieval",
    ]
    inst = {r["instrument_uid"].split(":")[1]: r["doc_type"] for r in _of(out, "instrument")}
    assert inst == {"M-1-1": "OTHER", "M-2-2": "DEED", "M-3-3": "PARTIAL_RELEASE"}
    other = [r for r in _of(out, "instrument_party") if r["instrument_uid"].endswith("M-1-1")]
    assert {r["role"] for r in other} == {"other"}


def test_a_partial_release_on_one_parcel_is_scoped_to_it() -> None:
    out = _norm(SUSSEX, _day(_row("PARTIAL RELEASE OF FS", "3", "3", documentlinks=["U 1 / 2"],
                                  legal=["134-18.00-279.00"])))  # fmt: skip
    (ref,) = _of(out, "instrument_ref")
    assert ref["ref_type"] == "partial_release" and ref["to_uid"] == f"{SUSSEX}:U-1-2"
    assert ref["scope_parcel_uid"] == "10005-134-18.00-279.00"


def test_an_instrument_number_keys_a_document_without_book_and_page() -> None:
    out = _norm("fl.wakulla.recorder_index",
                _day(_row("CIVIL JUDGMENT", "", "", number="2026001234")))  # fmt: skip
    (inst,) = _of(out, "instrument")
    assert inst["instrument_uid"] == "fl.wakulla.recorder_index:inst-2026001234"
    assert inst["doc_type"] == "JUDGMENT_LIEN" and inst["book"] is None
    assert {r["role"] for r in _of(out, "instrument_party")} == {"creditor", "debtor"}


OKEE = "fl.okeechobee.recorder_index"


def test_instrument_doc_links_parcel_strip_and_excluded_case_numbers() -> None:
    out = _norm(OKEE, _day(
        _row("SATISFACTION", "", "", booktype="O", number="2026012345",
             documentlinks=["2025001234", "O 812 / 456", "O", "see file"],
             legal=["1-15-37-35-0A00-00001-A000"]),
        _row("CERTIFIED COPY OF COURT JUDGMENT", "", "", booktype="O", number="2026012346",
             legal=["47 2026 CF 000123"]),
        _row("CIVIL JUDGMENT", "", "", booktype="O", number="2026012347",
             legal=["2026 000123 SC"]),
    ))  # fmt: skip
    inst = {r["instrument_uid"].split(":")[1]: r for r in _of(out, "instrument")}
    # The criminal costs judgment never loads (exclude_legal).
    assert {k: r["doc_type"] for k, r in inst.items()} == {
        "inst-2026012345": "RELEASE", "inst-2026012347": "JUDGMENT_LIEN"}  # fmt: skip
    assert inst["inst-2026012347"]["legal_desc_raw"] == "2026 000123 SC"
    refs = [(r["to_uid"].split(":")[1], r["ref_type"]) for r in _of(out, "instrument_ref")]
    # A bare file number and a book / page both cite; a bare book type cites nothing.
    assert refs == [("inst-2025001234", "releases"), ("O-812-456", "releases")]
    assert _issues(out) == ["unparsable_doc_link"]
    (link,) = _of(out, "instrument_parcel")
    assert link["parcel_uid"] == "12093-11537350A0000001A000"  # dashes stripped, as the DOR roll
    # A county keyed by book and page reads a bare number as no link at all.
    sussex = load_config(CONFIG_DIR / "recorders/landmarkweb/de.sussex.recorder_index.yaml")
    assert sussex.link_target("2025001234") is None


def test_legal_ref_cites_the_discharged_book_and_page() -> None:
    sid = "nh.merrimack.recorder_index"
    owner = [{"side": "direct", "name": "TESTOWNER A"}]
    out = _norm(sid, _day(
        _row("DISCH", "3951", "2000", booktype="OPR", number="202600012345", parties=owner,
             legal=["3812-1045"]),
        _row("MORTGAGE", "3951", "2001", booktype="OPR", number="202600012346",
             legal=["3812-1045", "LOT 1 TEST ACRES"]),
        _row("DISCH", "3951", "2002", booktype="OPR", number="202600012347", parties=owner,
             legal=["3951-2000", "3812-1045"]),
    ))  # fmt: skip
    inst = {r["instrument_uid"].split(":")[1]: r for r in _of(out, "instrument")}
    assert inst["OPR-3951-2000"]["doc_type"] == "RELEASE"
    assert inst["OPR-3951-2000"]["legal_desc_raw"] is None
    # Only a doc type with a ref reads the line as a citation.
    assert inst["OPR-3951-2001"]["legal_desc_raw"] == "3812-1045; LOT 1 TEST ACRES"
    refs = [(r["from_uid"].split(":")[1], r["to_uid"].split(":")[1], r["ref_type"])
            for r in _of(out, "instrument_ref")]  # fmt: skip
    assert refs == [("OPR-3951-2000", "OPR-3812-1045", "releases"),
                    ("OPR-3951-2002", "OPR-3951-2000", "releases"),
                    ("OPR-3951-2002", "OPR-3812-1045", "releases")]  # fmt: skip
    roles = {(r["instrument_uid"].split(":")[1], r["role"]) for r in _of(out, "instrument_party")}
    assert ("OPR-3951-2000", "debtor") in roles
    assert _issues(out) == []


def test_a_second_index_row_of_the_same_document_loads_once() -> None:
    # Merrimack indexes a document under a second type with a lettered instrument number.
    sid = "nh.merrimack.recorder_index"
    out = _norm(sid, _day(
        _row("MORTGAGE", "3951", "2001", booktype="OPR", number="202600012346"),
        _row("--", "3951", "2001", booktype="OPR", number="202600012346A"),
    ))  # fmt: skip
    (inst,) = _of(out, "instrument")
    assert inst["doc_type"] == "MORTGAGE" and inst["instrument_number"] == "202600012346"


# -- recorded fixtures -----------------------------------------------------------------------


@pytest.mark.parametrize("source_id", ENABLED)
def test_recorded_fixture_is_scrubbed_and_normalizes(source_id: str) -> None:
    (path,) = sorted((FIXTURES / source_id).glob("*.json"))
    data = json.loads(path.read_text(encoding="utf-8"))
    cfg = by_source_id(source_id)().config
    assert data["rows"] and not data["capped"]
    for row in data["rows"]:
        assert all(p["name"].startswith("TESTOWNER") for p in row["parties"])
        for part in row.get("legal", []):
            parcel = cfg.parcel_pattern is not None and cfg.parcel_pattern.match(part)
            cite = cfg.legal_cite(part) is not None  # a book / page, as DocLinks are kept
            assert part == "Lot 1 - TEST SUBDIVISION" or parcel or cite
        for col in set(row) - m.FIXTURE_KEEP - {"parties", "legal"}:
            assert row[col] == "TEST", (source_id, col)
        assert not cfg.excluded_row(row)
    out = _norm(source_id, data)
    tables = {t for t, _ in out}
    assert {"instrument", "instrument_party", "party", "source_record"} <= tables
    # One instrument per document (a second index row of the same book / page loads once).
    assert len(_of(out, "instrument")) == len({record_key(r) for r in data["rows"]})
    assert "unknown_doc_code" not in _issues(out)  # every doc type in the fixture is mapped
    if cfg.parcel_pattern is not None:
        assert all(r["parcel_uid"].startswith(cfg.county_fips + "-")
                   for r in _of(out, "instrument_parcel"))  # fmt: skip
        assert _of(out, "instrument_parcel")


def test_fixture_refs_point_at_record_keys() -> None:
    for sid in ("de.sussex.recorder_index", "fl.martin.recorder_index", OKEE,
                "nh.merrimack.recorder_index", "nv.elko.recorder_index"):  # fmt: skip
        (path,) = sorted((FIXTURES / sid).glob("*.json"))
        out = _norm(sid, json.loads(path.read_text(encoding="utf-8")))
        refs = _of(out, "instrument_ref")
        assert refs, sid
        for r in refs:
            assert r["from_uid"].startswith(sid + ":") and r["to_uid"].startswith(sid + ":")
            assert r["ref_type"] in REF_TYPES


def test_recorded_fixtures_pass_the_adapter_contract(empty_db) -> None:  # type: ignore[no-untyped-def]
    from ..test_adapter_contract import check_contract

    for sid in ENABLED:
        check_contract(by_source_id(sid), sorted((FIXTURES / sid).glob("*.json")), empty_db)
