"""Tyler Technologies Self-Service recorder search: one generic adapter, a config per county.
Offline: a fake site answers the disclaimer, search and result requests."""

from __future__ import annotations

import dataclasses
import http.cookiejar
import json
import ssl
from collections.abc import Mapping
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, urlsplit

import pytest
import yaml

from equity.adapters.base import Fetched, FetchRequest, NormalizedRow
from equity.adapters.record import pseudonym
from equity.adapters.registry import REGISTRY, by_source_id
from equity.adapters.tyler_selfservice import (
    CREDITOR_NAMES,
    MIN_INTERVAL_FLOOR_S,
    ROLES,
    UNSIDED,
    CaptchaRequired,
    CodeSpec,
    ConfigError,
    SearchRefused,
    SessionLost,
    SessionTransport,
    TylerClient,
    TylerSelfService,
    all_tyler_selfservice_adapters,
    book_page,
    check_challenge,
    detail_address,
    detail_date,
    heading_parties,
    load_config,
    parse_detail,
    parse_doc_type,
    parse_related,
    parse_rows,
    side_roles,
    tls_context,
    us_date,
)
from equity.config import CONFIG_DIR, source_params
from equity.gaps import INSTRUMENT_SOURCES
from equity.geo import state_fips
from equity.schema.enums import DOC_TYPES, REF_TYPES

AT = datetime(2026, 12, 11, 12, tzinfo=UTC)
FIXTURES = Path(__file__).parents[1] / "fixtures" / "adapters"
SID = "tx.mclennan.recorder_index"
COUNTIES = sorted(c.source_id for c in all_tyler_selfservice_adapters())


# --- a fake Self-Service site ------------------------------------------------------------


# Outside Texas, the counties whose creditor and debtor sides were read off live rows and their
# document pages (the config says how many).
SAMPLED_DIRECTIONS = frozenset({"ny.orleans.recorder_index", "ny.wayne.recorder_index"})


def _col(label: str, values: list[str], count: int | None = None) -> str:
    head = f"{label} ({count})" if count is not None else f"{label} "
    items = "".join(f'<li class="selfServiceSearchResultCollapsed"><b>{v}</b></li>' for v in values)
    return (
        '<div class="searchResultFourColumn"><ul class="selfServiceSearchResultColumn '
        f'five-line-block-with-text"><li>{head}</li>{items}</ul></div>'
    )


def _row(docid: str, heading: list[str], cols: str) -> str:
    h1 = "&nbsp;&#149;&nbsp;".join(heading)
    return (
        f'<li class="ss-search-row" data-href="/web/document/{docid}?search=DOCSEARCH402S1" '
        f'id="searchRow{docid}" data-documentid="{docid}"><div class="selfServiceSearchRowRight">'
        f"<h1>\n {h1} \n</h1>{cols}"
        f'<div class="selfServiceSearchFullResult ss-search-related" '
        f'id="x-relatedData-{docid}" data-function="showRelatedDocuments(\'{docid}\')"></div>'
        "</div></li>"
    )


ROWS = [
    _row("DOC1", ["2025000101", "ABSTRACT OF JUDGMENT"],
         _col("Recording Date", ["06/02/2025 09:00 AM"]) + _col("Grantor", ["TESTOWNER AA LLC"])
         + _col("Grantee", ["TESTOWNER BB", "TESTOWNER CC"], 2) + _col("Legal Description", [])),
    _row("DOC2", ["2025000102", "REL ABSTRACT JUDGMENT"],
         _col("Recording Date", ["06/02/2025 09:05 AM"]) + _col("Grantor", ["TESTOWNER AA LLC"])
         + _col("Grantee", ["TESTOWNER BB"])),
    _row("DOC3", ["2025000103", "FEDERAL TAX LIEN"],
         _col("Recording Date", ["06/02/2025 09:10 AM"]) + _col("Grantor", ["TESTOWNER DD"])
         + _col("Grantee", ["INTERNAL REVENUE SERVICE"])),
    _row("DOC4", ["2025000104", "DEED OF TRUST"],
         _col("Recording Date", ["06/02/2025 09:15 AM"])
         + _col("Grantor", [f"TESTOWNER E{i}" for i in range(5)], 7)
         + _col("Grantee", ["TESTOWNER BANK NA"])
         + _col("Legal Description", ["LOT 1 TEST SUBDIVISION", "NO LEGAL DESCRIPTION"], 2)),
    _row("DOC5", ["2025000105", "CERTIFIED COPY DIVORCE"],
         _col("Recording Date", ["06/02/2025 09:20 AM"]) + _col("Grantor", ["TESTOWNER FF"])),
    _row("DOC6", ["2025000106", "A TYPE NOBODY MAPPED"],
         _col("Recording Date", ["06/02/2025 09:25 AM"]) + _col("Grantor", ["TESTOWNER GG"])),
]  # fmt: skip
RESULTS = (
    "<div>Recording Date is between Jun 2, 2025 and Jun 2, 2025</div>"
    '<ul class="selfServiceSearchResultList">' + "".join(ROWS) + "</ul>"
    "<span>Showing page 1\n of 1\n for 6\n Total Results</span>"
    '<script>var x = \'<ul class="selfServiceSearchResultColumn five-line-block-with-text">'
    "</ul>';</script>"
)
RELATED = (
    '<h2>Related Documents(1) </h2><div class="searchResultFourColumn">'
    '<ul class="selfServiceSearchResultColumn "><li class="truncate">Document Number</li>'
    '<li class="selfServiceSearchResultExpanded truncate"><b>2017000999 &nbsp;</b></li></ul>'
    '</div><div class="searchResultFourColumn"><ul class="selfServiceSearchResultColumn">'
    '<li class="truncate">Document Type</li><li class="selfServiceSearchResultExpanded '
    'truncate"><b>ABSTRACT OF JUDGMENT &nbsp;</b></li></ul></div>'
    '<div class="searchResultFourColumn"><ul class="selfServiceSearchResultColumn">'
    '<li class="truncate">Recording Date</li><li class="selfServiceSearchResultExpanded '
    'truncate"><b>04/05/2017 &nbsp;</b></li></ul></div>'
)
DISCLAIMER = "<html><body>Disclaimer Content ... I Accept</body></html>"
FORM = (
    '<form><input name="field_RecDateID_DOT_StartDate"><input name="field_RecDateID_DOT_EndDate">'
)


class FakeSite(SessionTransport):
    def __init__(self, routes: Mapping[str, Any] | None = None) -> None:
        super().__init__()
        self.calls: list[tuple[str, str, Mapping[str, str], bytes | None]] = []
        self.routes: dict[str, Any] = {
            "/robots.txt": (404, "not found"),
            "/web/user/disclaimer GET": (200, DISCLAIMER),
            "/web/user/disclaimer POST": (200, "true"),
            "/web/search/DOCSEARCH402S1 GET": (200, FORM),
            "/web/searchPost/DOCSEARCH402S1 POST": (
                200, '{"validationMessages":{},"totalPages":1,"currentPage":1}'),
            "/web/searchResults/DOCSEARCH402S1 GET": (200, RESULTS),
            "/web/search/loadRelatedDocuments/DOCSEARCH402S1/DOC2 POST": (200, RELATED),
        }  # fmt: skip
        self.routes.update(routes or {})

    def _open(
        self, url: str, headers: Mapping[str, str], data: bytes | None, timeout: float
    ) -> tuple[int, bytes, str]:
        method = "GET" if data is None else "POST"
        path = urlsplit(url).path
        self.calls.append((method, url, dict(headers), data))
        answer = self.routes.get(f"{path} {method}", self.routes.get(path))
        if answer is None:
            raise AssertionError(f"unexpected {method} {url}")
        if isinstance(answer, list):  # answers in turn
            answer = answer.pop(0) if len(answer) > 1 else answer[0]
        status, body, *hdrs = answer
        self.last_headers = {k.lower(): v for k, v in (hdrs[0] if hdrs else {}).items()}
        return status, body.encode(), "text/html"

    def requests(self) -> list[str]:
        return [f"{m} {urlsplit(u).path}" for m, u, _, _ in self.calls if "robots" not in u]


def _adapter(site: FakeSite | None = None, sid: str = SID) -> tuple[TylerSelfService, FakeSite]:
    site = site or FakeSite()
    client = TylerClient(min_interval_s=0, retries=0, sleep=lambda _s: None, now=lambda: AT,
                         session=site)  # fmt: skip
    adapter = by_source_id(sid)(client=client)
    assert isinstance(adapter, TylerSelfService)
    return adapter, site


def _rows(adapter: TylerSelfService, content: bytes) -> list[NormalizedRow]:
    fetched = Fetched(adapter.source_id, "test", AT, 200, content, "application/json")
    return list(adapter.normalize(fetched))


def _of(rows: list[NormalizedRow], table: str) -> list[Mapping[str, Any]]:
    return [r.row for r in rows if r.table == table]


# --- configs -----------------------------------------------------------------------------


def test_every_county_is_registered_once_with_its_config() -> None:
    assert len(COUNTIES) == 66
    registered = [c.source_id for c in REGISTRY if issubclass(c, TylerSelfService)]
    assert sorted(registered) == COUNTIES
    for sid in COUNTIES:
        cfg = by_source_id(sid).config  # type: ignore[attr-defined]
        assert cfg.source_id == sid and cfg.state == sid[:2].upper() and len(cfg.fips) == 5
        assert cfg.fips.startswith(state_fips(cfg.state))


@pytest.mark.parametrize("sid", COUNTIES)
def test_config_maps_to_known_vocabularies(sid: str) -> None:
    cfg = by_source_id(sid).config  # type: ignore[attr-defined]
    raw = yaml.safe_load((CONFIG_DIR / "recorders" / f"{sid}.yaml").read_text())
    assert raw["first_day"] == date(2016, 12, 11)  # owner decision 2026-12-11
    assert cfg.codes, sid
    for spec in cfg.codes.values():
        assert spec.doc_type in DOC_TYPES, spec
        assert {spec.grantors, spec.grantees} <= ROLES, spec
        assert spec.ref is None or (spec.ref in REF_TYPES and spec.ref != "partial_release")
        assert spec.creditor_side is None or spec.creditor_side in CREDITOR_NAMES
    # Excluded types are not also mapped, and they are what data minimization says.
    assert not set(cfg.excluded) & set(cfg.codes)
    for desc in cfg.excluded.values():
        assert (
            any(
                w in desc.upper()
                for w in (
                    "DIVORCE",
                    "MARRIAGE",
                    "DEATH",
                    "BIRTH",
                    "ADOPTION",
                    "GUARDIAN",
                    "MEDICAL",
                    "MILITARY",
                    "DD214",
                    "VETERAN",
                    "DISCHARGE PAPERS",
                    "DISCLOSURE OF DISCHARGE",
                    "HEALTH DIRECTIVE",
                    # As in ok.canadian: child support (Oklahoma Human Services judgments), the
                    # report of physician, tort claims, bail and cash bonds; conservatorships,
                    # living wills and a bare "Discharge" (military: Rio Arriba NM, Potter TX).
                    "(DHS)",
                    "PHYSICIAN",
                    "TORT CLAIM",
                    "APPEARANCE BOND",
                    "CASH BOND",
                    "CASH BD",
                    "CONSERVATORSHIP",
                    "LIVING WILL",
                    # Medical-assistance liens, marital agreements and abbreviated guardianship
                    # and conservatorship types (Bonneville ID, Lavaca TX, Humboldt CA).
                    "MEDICAID",
                    "INDIGENT",
                    "NUPTIAL",
                    "GRDN",
                    "LTRS CONSERV",
                    # The counties built on claude/clever-pasteur-uotygw (2026-12-15).
                    "BIRTH",
                    "PROTECTION",
                    "CONSERVAT",
                    "HEALTH CARE",
                    "DISSOLUTION",
                    "SUPPORT",
                    # Calaveras CA abbreviations (support judgments, child-support lien, letters).
                    "SUP JDGT",
                    "CS LIEN",
                    "LETTERS CONSERV",
                    "LETTERS GUARD",
                    "CHILD",
                    "WELFARE",
                    # Liens and reports that name a patient's care (Cleveland OK).
                    "HOSPITAL",
                    "PHYSIC",  # the county spells it PHYSICAN
                    "AMBULANCE",
                    # A family record, as in Forsyth NC (Wayne NY).
                    "SEPARATION",
                )
            )
            or desc.upper() == "DISCHARGE"
        ), desc
    feds = [s for s in cfg.codes.values() if s.doc_type == "TAX_LIEN_FEDERAL"]
    assert all(s.creditor_side == "us_government" for s in feds)
    ajs = [s for s in cfg.codes.values() if s.doc_type == "ABSTRACT_OF_JUDGMENT"]
    if sid.startswith("tx."):
        # Abstracts of judgment: the creditor is the grantor in every Texas county sampled.
        assert ajs and all((s.grantors, s.grantees) == ("creditor", "debtor") for s in ajs)
        assert feds
    elif sid in SAMPLED_DIRECTIONS:
        assert not ajs
    else:
        # Elsewhere no direction was sampled: a creditor or debtor side is found only by a
        # government's name, and the counties' judgment liens are not settled here.
        assert all(s.creditor_side is not None for s in cfg.codes.values()
                   if "creditor" in (s.grantors, s.grantees))  # fmt: skip
        assert all((s.grantors, s.grantees) == ("other", "other") for s in ajs)
    t = cfg.terms
    assert t["url"] == cfg.base_url + "user/disclaimer" and t["cost_model"] == "free"
    assert "owner allowed search-form postbacks" in t["owner_decision"]
    assert str(t["checked_on"]) and str(t["robots_checked_on"])


@pytest.mark.parametrize("sid", COUNTIES)
def test_county_is_wired_into_sources_debt_kinds_and_gaps(sid: str) -> None:
    assert float(source_params(sid)["min_interval_s"]) >= MIN_INTERVAL_FLOOR_S
    kinds = yaml.safe_load((CONFIG_DIR / "debt_kinds.yaml").read_text())
    flat = json.dumps(kinds)
    assert f'"{sid}": "recorded_judgment_or_lien"' in flat
    assert sid.startswith(INSTRUMENT_SOURCES)


def test_config_rejects_unknown_values(tmp_path: Path) -> None:
    src = (CONFIG_DIR / "recorders" / f"{SID}.yaml").read_text()
    bad = tmp_path / f"{SID}.yaml"
    bad.write_text(src.replace("doc_type: ABSTRACT_OF_JUDGMENT", "doc_type: JUDGEMENT", 1))
    with pytest.raises(ConfigError, match="unknown value"):
        load_config(bad)
    bad.write_text(src.replace("ref: releases", "ref: partial_release", 1))
    with pytest.raises(ConfigError, match="unknown value"):
        load_config(bad)


def test_partitions_need_the_owner_first_day() -> None:
    a, _ = _adapter()
    a.cfg = dataclasses.replace(a.cfg, first_day=None)
    with pytest.raises(RuntimeError, match="first_day is not set"):
        list(a.partitions())
    a.cfg = dataclasses.replace(a.cfg, first_day=date(2026, 11, 25))
    # through 2026-11-27: index_lag_days (14) before AT
    assert list(a.partitions()) == [
        {"day": "2026-11-25"},
        {"day": "2026-11-26"},
        {"day": "2026-11-27"},
    ]


def test_default_client_refuses_a_fast_interval(monkeypatch: pytest.MonkeyPatch) -> None:
    from equity.adapters import tyler_selfservice as m

    monkeypatch.setattr(m, "source_params", lambda _sid: {"min_interval_s": 1.0})
    with pytest.raises(ConfigError, match="min_interval_s"):
        by_source_id(SID)()


# --- the disclaimer and search flow -------------------------------------------------------


def test_fetch_accepts_the_disclaimer_then_searches_one_day() -> None:
    a, site = _adapter()
    fetched = a.fetch(FetchRequest({"day": "2025-06-02"}))
    assert site.requests() == [
        "GET /web/user/disclaimer",
        "POST /web/user/disclaimer",
        "GET /web/search/DOCSEARCH402S1",
        "POST /web/searchPost/DOCSEARCH402S1",
        "GET /web/searchResults/DOCSEARCH402S1",
        # only the release asks for its related documents
        "POST /web/search/loadRelatedDocuments/DOCSEARCH402S1/DOC2",
    ]
    accept = site.calls[2]
    assert accept[3] == b"" and accept[2]["X-Requested-With"] == "XMLHttpRequest"
    post = next(c for c in site.calls if "searchPost" in c[1])
    assert dict(parse_qsl((post[3] or b"").decode())) == {
        "field_RecDateID_DOT_StartDate": "6/2/2025",
        "field_RecDateID_DOT_EndDate": "6/2/2025",
    }
    assert "application/json" in post[2]["Accept"]
    body = json.loads(fetched.content)
    assert body["total"] == 6 and body["listed"] == 6 and body["pages"] == 1
    # the divorce decree is dropped before anything is stored
    assert [r["number"] for r in body["rows"]] == [
        "2025000101", "2025000102", "2025000103", "2025000104", "2025000106"]  # fmt: skip
    assert "TESTOWNER FF" not in fetched.content.decode()
    # a second fetch reuses the session: no second disclaimer
    a.fetch(FetchRequest({"day": "2025-06-02"}))
    assert site.requests().count("POST /web/user/disclaimer") == 1


def test_an_expired_session_accepts_the_disclaimer_again() -> None:
    site = FakeSite({"/web/searchPost/DOCSEARCH402S1 POST": [
        (200, "<html>Disclaimer Content</html>"),
        (200, '{"validationMessages":{},"totalPages":0,"currentPage":1}'),
    ]})  # fmt: skip
    a, _ = _adapter(site)
    body = json.loads(a.fetch(FetchRequest({"day": "2025-06-02"})).content)
    assert body["rows"] == [] and body["pages"] == 0
    assert site.requests().count("POST /web/user/disclaimer") == 2


def test_a_lost_session_reads_the_day_again_once() -> None:
    related = "/web/search/loadRelatedDocuments/DOCSEARCH402S1/DOC2 POST"
    site = FakeSite({related: [(405, "Method Not Allowed"), (200, RELATED)]})
    site.jar.set_cookie(_cookie())
    a, _ = _adapter(site)
    body = json.loads(a.fetch(FetchRequest({"day": "2025-06-02"})).content)
    assert len(body["rows"]) == 5 and body["rows"][1]["related"]
    assert site.requests().count("POST /web/user/disclaimer") == 2
    assert site.requests().count("POST /web/searchPost/DOCSEARCH402S1") == 2
    assert not list(site.jar)  # the old session's cookies were dropped
    site = FakeSite({related: (405, "Method Not Allowed")})
    a, _ = _adapter(site)
    with pytest.raises(SessionLost, match="HTTP 405"):
        a.fetch(FetchRequest({"day": "2025-06-02"}))
    assert site.requests().count("POST /web/user/disclaimer") == 2


def _cookie() -> http.cookiejar.Cookie:
    return http.cookiejar.Cookie(
        0, "ASP.NET_SessionId", "old", None, False, "example.test", False, False, "/", True,
        False, None, False, None, None, {},
    )  # fmt: skip


def test_a_refused_disclaimer_raises() -> None:
    a, _ = _adapter(FakeSite({"/web/user/disclaimer POST": (200, "false")}))
    with pytest.raises(SearchRefused, match="disclaimer accept"):
        a.fetch(FetchRequest({"day": "2025-06-02"}))


def test_a_captcha_on_the_disclaimer_raises_before_anything_is_posted() -> None:
    page = (
        '<script src="https://www.google.com/recaptcha/api.js" async defer></script>'
        '<div class="g-recaptcha center" data-sitekey="test-key"></div>'
    )
    a, site = _adapter(FakeSite({"/web/user/disclaimer GET": (200, page)}))
    with pytest.raises(CaptchaRequired):
        a.fetch(FetchRequest({"day": "2025-06-02"}))
    assert site.requests() == ["GET /web/user/disclaimer"]


@pytest.mark.parametrize(
    "page",
    [
        '<div class="h-captcha" data-sitekey="k"></div>',
        '<script src="https://challenges.cloudflare.com/turnstile/v0/api.js"></script>',
        '<div class="cf-turnstile"></div>',
        "<title>Just a moment...</title><script src='/cdn-cgi/challenge-platform/x.js'></script>",
        '<body id="PAGE_CHECK_HUMAN" class="ui-mobile-viewport">',  # Tyler's "check human" page
    ],
)
def test_captcha_and_bot_challenges_are_detected(page: str) -> None:
    with pytest.raises(CaptchaRequired):
        check_challenge(page, "test")


def test_a_script_naming_the_recaptcha_class_is_not_a_captcha() -> None:
    # Tyler's 2026 template ships an accessibility helper that names .g-recaptcha.
    check_challenge("<script>$('.g-recaptcha').each(function() {});</script>", "test")


def test_a_captcha_on_the_result_page_raises() -> None:
    page = RESULTS + '<div class="g-recaptcha" data-sitekey="k"></div>'
    a, _ = _adapter(FakeSite({"/web/searchResults/DOCSEARCH402S1 GET": (200, page)}))
    with pytest.raises(CaptchaRequired):
        a.fetch(FetchRequest({"day": "2025-06-02"}))


def test_the_threshold_header_stops_the_fetch() -> None:
    site = FakeSite({"/web/searchResults/DOCSEARCH402S1 GET": (
        200, RESULTS, {"isThresholdReached": "true"})})  # fmt: skip
    a, _ = _adapter(site)
    with pytest.raises(SearchRefused, match="threshold"):
        a.fetch(FetchRequest({"day": "2025-06-02"}))


def test_a_validation_message_stops_the_fetch() -> None:
    reply = '{"validationMessages":{"x":"5 years is the maximum date range"},"totalPages":0}'
    a, _ = _adapter(FakeSite({"/web/searchPost/DOCSEARCH402S1 POST": (200, reply)}))
    with pytest.raises(SearchRefused, match="5 years"):
        a.fetch(FetchRequest({"day": "2025-06-02"}))


def test_results_for_another_day_stop_the_fetch() -> None:
    page = RESULTS.replace("Jun 2, 2025 and Jun 2, 2025", "Jun 3, 2025 and Jun 3, 2025")
    a, _ = _adapter(FakeSite({"/web/searchResults/DOCSEARCH402S1 GET": (200, page)}))
    with pytest.raises(SearchRefused, match="results are for"):
        a.fetch(FetchRequest({"day": "2025-06-02"}))


def test_a_form_without_the_date_field_stops_the_fetch() -> None:
    a, _ = _adapter(FakeSite({"/web/search/DOCSEARCH402S1 GET": (200, "<form></form>")}))
    with pytest.raises(SearchRefused, match="date field"):
        a.fetch(FetchRequest({"day": "2025-06-02"}))


def test_a_form_that_misses_its_date_field_once_is_read_again() -> None:
    a, _ = _adapter(FakeSite({"/web/search/DOCSEARCH402S1 GET": [
        (200, "<form></form>"), (200, FORM)]}))  # fmt: skip
    assert json.loads(a.fetch(FetchRequest({"day": "2025-06-02"})).content)["total"] == 6


def test_limit_keeps_n_rows_of_each_type() -> None:
    a, _ = _adapter()
    body = json.loads(a.fetch(FetchRequest({"day": "2025-06-02", "limit": "1"})).content)
    assert body["limited"] is True and len(body["rows"]) == 5


# --- the document page of a judgment or lien (detail_doc_types) ---------------------------


def _field(label: str, *values: str) -> str:
    body = (
        values[0]
        if len(values) == 1
        else (
            '<ul class="ui-unbulleted-list" >'
            + "".join(f"<li >{v} </li>" for v in values)
            + "</ul>"
        )
    )
    return f"<td ><div ><strong >{label}:</strong> </div> <div >{body} </div> </td>"  # fmt: skip


DETAIL = (
    _field("Creditor", "TESTOWNER BANK NA", "TESTOWNER BANK")
    + _field("Add1", "1 TEST ST", "2 TEST ST")
    + _field("Add3", "TESTTOWN OH 43213", "TESTTOWN OH 43213-1234")
    + _field("Debtor", "TESTOWNER AA")
    + _field("Add1", "3 TEST RD")
    + _field("Add2", "APT 2")
    + _field("Add3", "TESTVILLE NY 14513")
    + _field("Creditor Attorney", "TESTOWNER LAW")
    + _field("Add1", "4 TEST DR")
    + _field("Add3", "TESTTOWN NY 11797")
    + _field("Court Rendered", "SUPREME")
    + _field("Date Rendered", "Wed Jun 04 00:00:00 EDT 2025")
    + _field("Costs", "$320.00")
    + _field("Total", "$5,739.37")
)
WAYNE = "ny.wayne.recorder_index"


def _wayne(detail: str) -> list[NormalizedRow]:
    row = _row("DOC9", ["CV000001", "Judgements/Transcripts Filed"],
               _col("Recording Date", ["06/10/2025 09:00 AM"])
               + _col("Grantor", ["TESTOWNER BANK NA", "TESTOWNER BANK"])
               + _col("Grantee", ["TESTOWNER AA"]))  # fmt: skip
    form = "DOCSEARCH872S7"
    site = FakeSite({
        f"/web/search/{form} GET": (200, FORM),
        f"/web/searchPost/{form} POST": (200, '{"validationMessages":{},"totalPages":1}'),
        f"/web/searchResults/{form} GET": (
            200, row + "<span>Showing page 1 of 1 for 1 Total Results</span>"),
        "/web/document/DOC9 GET": (200, detail),
    })  # fmt: skip
    a, _ = _adapter(site, WAYNE)
    return _rows(a, a.fetch(FetchRequest({"day": "2025-06-10"})).content)


def test_a_judgment_page_gives_the_amount_the_date_and_the_addresses() -> None:
    rows = _wayne(DETAIL)
    (inst,) = _of(rows, "instrument")
    assert (inst["doc_type"], str(inst["principal_amount"]), inst["executed_on"]) == (
        "JUDGMENT_LIEN", "5739.37", date(2025, 6, 4))  # fmt: skip
    assert inst["amount_source"] == "index"
    adr = {r["address_id"]: r for r in _of(rows, "address")}
    parties = {r["party_id"]: r for r in _of(rows, "party")}
    got = {(parties[r["party_id"]]["raw_name"], r["role"],
            adr[parties[r["party_id"]]["address_id"]]["zip5"])
           for r in _of(rows, "instrument_party")}  # fmt: skip
    assert got == {("TESTOWNER BANK NA", "creditor", "43213"),
                   ("TESTOWNER BANK", "creditor", "43213"),
                   ("TESTOWNER AA", "debtor", "14513")}  # fmt: skip
    assert len(adr) == 3 and not _of(rows, "data_issue")


def test_a_short_address_list_is_given_to_nobody_and_a_zero_total_is_no_amount() -> None:
    page = parse_detail(DETAIL.replace("<li >2 TEST ST </li>", ""))
    assert [p["address"] for p in page["parties"]] == [
        [], [], ["3 TEST RD", "APT 2", "TESTVILLE NY 14513"]]  # fmt: skip
    rows = _wayne(DETAIL.replace("$5,739.37", "$0.00"))
    (inst,) = _of(rows, "instrument")
    assert inst["principal_amount"] is None and inst["amount_source"] is None
    assert [r["issue_code"] for r in _of(rows, "data_issue")] == ["lien_amount_missing"]


def _cells(**cells: str) -> str:
    return "<tr >" + "".join(
        f'<td ><span class="ui-block-a-uneven" >{k.replace("_", " ")}: </span> '
        f'<span class="ui-block-b-uneven" >{v} </span> </td>' for k, v in cells.items()
    ) + "</tr>"  # fmt: skip


def test_parties_listed_in_tables_are_read_with_their_side() -> None:
    page = parse_detail(
        _cells(Petitioner="TESTOWNER BANK", Address_1="1 TEST ST", City="TESTTOWN", State="NY",
               Zip="14411")
        + _cells(Respondent="TESTOWNER AA")
        + _cells(Plaintiff_Attorney="TESTOWNER LAW")
    )  # fmt: skip
    assert page["parties"] == [
        {"side": "Creditor", "name": "TESTOWNER BANK",
         "address": ["1 TEST ST", "TESTTOWN NY 14411"]},
        {"side": "Debtor", "name": "TESTOWNER AA", "address": []},
    ]  # fmt: skip


def _priced(sid: str, desc: str, label: str, amount: str) -> list[NormalizedRow]:
    row = {"docid": "DOC9", "number": "2025000900", "volref": "", "desc": desc,
           "stamp": "06/10/2025 09:00 AM", "cols": {}, "related": None,
           "detail": parse_detail(_field(label, amount), (label,))}  # fmt: skip
    body = {"day": "2025-06-10", "total": 1, "listed": 1, "limited": False, "rows": [row]}
    a, _ = _adapter(sid=sid)
    return _rows(a, json.dumps(body).encode())


def test_a_loan_is_principal_a_price_is_consideration_and_a_dollar_loan_is_neither() -> None:
    beaver = "pa.beaver.recorder_index"
    got = []
    for desc, amount in (("MORTGAGE", "$50,000.00"), ("DEED", "$197,054.00"), ("DEED", "$1.00"),
                         ("MORTGAGE", "$1.00"), ("MORTGAGE", "$0.00")):  # fmt: skip
        rows = _priced(beaver, desc, "Consideration", amount)
        (i,) = _of(rows, "instrument")
        codes = {r["issue_code"] for r in _of(rows, "data_issue")} - {"no_parties_indexed"}
        got.append((str(i["principal_amount"]), str(i["consideration"]), codes))
    assert got == [
        ("50000.00", "None", set()),
        ("None", "197054.00", set()),
        ("None", "1.00", set()),
        ("None", "None", {"lien_amount_nominal"}),
        ("None", "None", {"lien_amount_missing"}),
    ]


@pytest.mark.parametrize(("sid", "label", "desc"), [
    ("id.bonneville.recorder_index", "Amount", "DEED OF TRUST"),
    ("ks.reno.recorder_index", "Consideration", "MORTGAGE"),
    ("nm.rio_arriba.recorder_index", "Loan Amount", "Mortgage"),
    ("ny.orleans.recorder_index", "Mtg/Consid Amt", "MORTGAGE"),
    ("pa.cambria.recorder_index", "Consideration", "MORTGAGE"),
    ("pa.lackawanna.recorder_index", "Consideration", "MORTGAGE"),
    ("tx.mills.recorder_index", "Amount", "DEED OF TRUST"),
])  # fmt: skip
def test_each_county_reads_its_own_amount_label(sid: str, label: str, desc: str) -> None:
    (i,) = _of(_priced(sid, desc, label, "152000.00"), "instrument")
    assert str(i["principal_amount"]) == "152000.00"


def test_types_that_are_not_new_loans_do_not_load_as_loans() -> None:
    codes = load_config(CONFIG_DIR / "recorders" / "pa.lackawanna.recorder_index.yaml").by_desc
    assert codes["DEED OF TRUST"].doc_type == "DEED"
    codes = load_config(CONFIG_DIR / "recorders" / "ks.reno.recorder_index.yaml").by_desc
    assert codes["MORTGAGE ASSIGNMENT"].doc_type == "ASSIGNMENT"
    assert codes["SECOND MORTGAGE ASSIGNMENT"].doc_type == "ASSIGNMENT"


def test_detail_dates_and_addresses() -> None:
    assert detail_date("09/15/2026") == date(2026, 9, 15)
    assert detail_date("Wed Mar 04 00:00:00 EST 2026") == date(2026, 3, 4)
    assert detail_date("") is None and detail_date("Wed Foo 04 00:00:00 EST 2026") is None
    assert detail_address(["1 TEST ST", "NO CITY LINE"]) is None
    assert detail_address(["TESTVILLE NY 14513"]) is None


def test_a_served_chain_is_completed_but_must_still_reach_a_root(tmp_path: Path) -> None:
    ca = by_source_id(WAYNE).config.ca_intermediate  # type: ignore[attr-defined]
    ctx = tls_context(ca)
    assert ctx.verify_mode is ssl.CERT_REQUIRED and ctx.check_hostname
    assert not ctx.verify_flags & ssl.VERIFY_X509_PARTIAL_CHAIN
    src = (CONFIG_DIR / "recorders" / f"{WAYNE}.yaml").read_text()
    bad = tmp_path / f"{WAYNE}.yaml"
    bad.write_text(src.replace("rapidssl_tls_rsa_ca_g1.pem", "missing.pem"))
    with pytest.raises(ConfigError, match=r"missing\.pem"):
        load_config(bad)
    bad.write_text(src.replace("[JUDGMENT_LIEN,", "[JUDGEMENT,"))
    with pytest.raises(ConfigError, match="detail_doc_types"):
        load_config(bad)


# --- normalize ----------------------------------------------------------------------------


def test_normalize_roles_refs_and_issues() -> None:
    a, _ = _adapter()
    rows = _rows(a, a.fetch(FetchRequest({"day": "2025-06-02"})).content)
    inst = {r["instrument_number"]: r for r in _of(rows, "instrument")}
    assert set(inst) == {"2025000101", "2025000102", "2025000103", "2025000104", "2025000106"}
    aj = inst["2025000101"]
    assert aj["instrument_uid"] == f"{SID}:2025000101" and aj["doc_type"] == "ABSTRACT_OF_JUDGMENT"
    assert aj["recorded_on"] == date(2025, 6, 2) and aj["recorded_seq"] == 2025000101
    parties = {p["party_id"]: p["raw_name"] for p in _of(rows, "party")}
    roles = {(ip["instrument_uid"], parties[ip["party_id"]]): ip["role"]
             for ip in _of(rows, "instrument_party")}  # fmt: skip
    assert roles[(f"{SID}:2025000101", "TESTOWNER AA LLC")] == "creditor"
    assert roles[(f"{SID}:2025000101", "TESTOWNER BB")] == "debtor"
    # McLennan files federal tax liens debtor -> United States; the IRS on the grantee side
    # makes that side the creditor either way.
    assert roles[(f"{SID}:2025000103", "INTERNAL REVENUE SERVICE")] == "creditor"
    assert roles[(f"{SID}:2025000103", "TESTOWNER DD")] == "debtor"
    assert roles[(f"{SID}:2025000104", "TESTOWNER BANK NA")] == "lender"
    refs = [(r["from_uid"], r["to_uid"], r["ref_type"], r["scope_parcel_uid"], r["method"])
            for r in _of(rows, "instrument_ref")]  # fmt: skip
    assert refs == [
        (f"{SID}:2025000102", f"{SID}:2017000999", "releases", None, "index_xref")]  # fmt: skip
    dot = inst["2025000104"]
    assert dot["legal_desc_raw"] == "LOT 1 TEST SUBDIVISION"
    issues = {(i["issue_code"], i["detail"]["document"]) for i in _of(rows, "data_issue")}
    assert ("index_list_truncated", "2025000104") in issues  # 7 grantors, 5 listed
    assert ("unknown_doc_code", "2025000106") in issues
    assert inst["2025000106"]["doc_type"] == "OTHER"
    assert inst["2025000106"]["doc_type_raw"] == "A TYPE NOBODY MAPPED"
    assert _rows(a, a.fetch(FetchRequest({"day": "2025-06-02"})).content) == _rows(
        a, a.fetch(FetchRequest({"day": "2025-06-02"})).content
    )


def test_one_number_with_several_titles_is_one_instrument_typed_by_its_lien() -> None:
    a, _ = _adapter(sid="ca.lake.recorder_index")

    def row(number: str, docid: str, desc: str) -> dict[str, Any]:
        cols = {"Grantor": {"count": 1, "values": ["TESTOWNER A"]},
                "Grantee": {"count": 1, "values": ["TESTOWNER B BANK"]},
                "Recording Date": {"count": 1, "values": ["06/02/2025 04:24 PM"]}}  # fmt: skip
        return {"number": number, "docid": docid, "desc": desc, "stamp": None, "volref": None,
                "related": [], "cols": cols}  # fmt: skip

    rows = [row("2025000001", "D2", "ASSIGNMENT"), row("2025000001", "D1", "DEED OF TRUST"),
            row("2025000002", "D3", "ABSTRACT OF JUDGMENT"),
            row("2025000002", "D4", "ABSTRACT OF JUDGMENT CHILD SUPPORT"),
            row("2025000003", "D5", "REQUEST FOR NOTICE OF DEFAULT")]  # fmt: skip
    body = {"day": "2025-06-02", "limited": False, "listed": 5, "total": 5, "rows": rows}
    out = _rows(a, json.dumps(body).encode())
    inst = {i["instrument_number"]: i for i in _of(out, "instrument")}
    # the deed of trust types the document, listed second; the assignment of rents is reported
    assert set(inst) == {"2025000001", "2025000003"}  # a child support title drops the whole doc
    assert inst["2025000001"]["doc_type"] == "DEED_OF_TRUST"
    assert inst["2025000001"]["doc_type_raw"] == "DEED OF TRUST"
    (issue,) = [i for i in _of(out, "data_issue") if i["issue_code"] == "conflicting_doc_types"]
    assert issue["detail"]["doc_types"] == ["ASSIGNMENT", "DEED OF TRUST"]
    roles = {p["role"] for p in _of(out, "instrument_party")
             if p["instrument_uid"] == inst["2025000001"]["instrument_uid"]}  # fmt: skip
    assert roles == {"borrower", "lender"}


def test_a_release_without_a_linked_lien_is_reported() -> None:
    site = FakeSite({"/web/search/loadRelatedDocuments/DOCSEARCH402S1/DOC2 POST": (200, "")})
    a, _ = _adapter(site)
    rows = _rows(a, a.fetch(FetchRequest({"day": "2025-06-02"})).content)
    assert _of(rows, "instrument_ref") == []
    assert "ref_target_not_found" in {i["issue_code"] for i in _of(rows, "data_issue")}


def test_side_roles_follow_the_government_party() -> None:
    spec = CodeSpec("FTL", "FEDERAL TAX LIEN", "TAX_LIEN_FEDERAL", "creditor", "debtor", None,
                    "us_government")  # fmt: skip
    assert side_roles(spec, ["INTERNAL REVENUE SERVICE"], ["TESTOWNER A"]) == ("creditor", "debtor")
    assert side_roles(spec, ["TESTOWNER A"], ["UNITED STATES"]) == ("debtor", "creditor")
    assert side_roles(spec, ["TESTOWNER A"], ["TESTOWNER B"]) == ("creditor", "debtor")
    state = dataclasses.replace(spec, creditor_side="texas_state", grantors="debtor",
                                grantees="creditor")  # fmt: skip
    assert side_roles(state, ["COMPTROLLER OF PUBLIC ACCOUNTS"], ["TESTOWNER A"]) == (
        "creditor", "debtor")  # fmt: skip
    ag = dataclasses.replace(spec, creditor_side="attorney_general")
    assert side_roles(ag, ["TESTOWNER A"], ["TESTOWNER B", "OFFICE OF THE ATTORNEY GENERAL"]) == (
        "debtor", "creditor")  # fmt: skip


def test_a_category_after_the_row_type_is_dropped_only_when_needed() -> None:
    cfg = by_source_id("tx.andrews.recorder_index").config  # type: ignore[attr-defined]
    assert cfg.key("Deed (Land Record)") == "DEED" and "DEED" in cfg.by_desc
    assert cfg.key("ABSTRACT JUDGMENT (Land Record)") == "ABSTRACT JUDGMENT"
    assert cfg.key("NOT A TYPE (Land Record)") == "NOT A TYPE (LAND RECORD)"
    # A configured type that itself ends in a parenthetical is matched whole.
    burnet = by_source_id("tx.burnet.recorder_index").config  # type: ignore[attr-defined]
    full = next(d for d in burnet.by_desc if d.endswith(")"))
    assert burnet.key(full) == full


def test_a_number_listed_under_several_titles_is_one_instrument_named_by_its_lien() -> None:
    def row(desc: str, docid: str) -> dict[str, Any]:
        cols = {"Recording Date": {"count": 1, "values": ["06/02/2025 09:00 AM"]},
                "Grantor": {"count": 1, "values": ["TESTOWNER AA"]},
                "Grantee": {"count": 1, "values": ["TESTOWNER BANK NA"]}}  # fmt: skip
        return {"docid": docid, "number": "2025000301", "volref": None, "desc": desc,
                "stamp": None, "cols": cols}  # fmt: skip

    data = {"day": "2025-06-02", "limited": True, "listed": 3, "total": 3, "search_id": "X",
            "pages": 1, "rows": [row("ASSIGNMENT", "D1"), row("DEED OF TRUST", "D2"),
                                 row("RELEASE", "D3")]}  # fmt: skip
    a, _ = _adapter()
    rows = _rows(a, json.dumps(data).encode())
    (inst,) = _of(rows, "instrument")
    assert (inst["instrument_number"], inst["doc_type"]) == ("2025000301", "DEED_OF_TRUST")
    (issue,) = [i for i in _of(rows, "data_issue") if i["issue_code"] == "conflicting_doc_types"]
    assert issue["detail"]["doc_types"] == ["ASSIGNMENT", "DEED OF TRUST", "RELEASE"]


def test_heading_and_book_page_shapes() -> None:
    rows = parse_rows(
        _row("D1", ["25-2234", "B: OPR V: 1095 P: 518", "DEED"], _col("Grantor", ["X"]))
        + _row("D2", ["26-1216", "V: 426 P: 442", "WARRANTY DEED"], "")
        + _row("D3", ["00000182331", "B: OPR", "AFFIDAVIT"], _col("Document Date", ["05/28/2025"]))
        + _row("D4", ["2026098470", "DEED", "12/01/2026 08:07 AM"], _col("Book/Page", []))
        # Spelled-out labels (Palo Pinto) and empty ones (Lamar) are the volume, not the type.
        + _row("D5", ["2501", "Book: OR Volume: 2596 Page: 116", "DEED"], "")
        + _row("D6", ["2502", "Vol: P:", "WARRANTY DEED (Public Record)"], "")
        # The stamp right after the number (Ada, Yuma) and a book type alone (Montrose).
        + _row("D7", ["2025-13596", "06/02/2025 04:49 PM", "SPECIAL WARRANTY DEED"], "")
        + _row("D8", ["981557", "BT: REAL ESTATE", "QUIT CLAIM DEED"], "")
        # Michigan's liber after the type (Wexford).
        + _row("D9", ["2025-4410", "DIS MTG", "L: 699 P: 1775"], "")
        # Every page as its own group in one book and volume (Lavaca): the first is the volume.
        + _row("D10", ["267384", "B: ORB V: 1043 P: 23 B: ORB V: 1043 P: 24", "WARRANTY DEED"], "")
        # Groups in different volumes are not one instrument's pages: left in the heading.
        + _row("D11", ["267385", "B: ORB V: 1043 P: 23 B: ORB V: 1044 P: 1", "DEED"], "")
        # The number alone in the heading and the type in a Description column (Humboldt).
        + _row("D12", ["2025-007038"], _col("Description", ["DEED"]))
        # Book type, book and page before the number (Cleveland OK).
        + _row("D13", ["BT: RB B: 6809 P: 1221", "R2025-14540", "WARRANTY DEED"], "")
    )
    assert [(r["number"], r["desc"], r["stamp"]) for r in rows] == [
        ("25-2234", "DEED", None),
        ("26-1216", "WARRANTY DEED", None),
        ("00000182331", "AFFIDAVIT", None),
        ("2026098470", "DEED", "12/01/2026 08:07 AM"),
        ("2501", "DEED", None),
        ("2502", "WARRANTY DEED (Public Record)", None),
        ("2025-13596", "SPECIAL WARRANTY DEED", "06/02/2025 04:49 PM"),
        ("981557", "QUIT CLAIM DEED", None),
        ("2025-4410", "DIS MTG", None),
        ("267384", "WARRANTY DEED", None),
        ("267385", "B: ORB V: 1043 P: 23 B: ORB V: 1044 P: 1 | DEED", None),
        ("2025-007038", "DEED", None),
        ("R2025-14540", "WARRANTY DEED", None),
    ]
    assert [book_page(r) for r in rows] == [
        ("OPR", "1095", "518"),
        (None, "426", "442"),
        (None, None, None),
        (None, None, None),
        ("OR", "2596", "116"),
        (None, None, None),
        (None, None, None),
        (None, None, None),
        (None, "699", "1775"),
        ("ORB", "1043", "23"),
        (None, None, None),
        (None, None, None),
        ("RB", "6809", "1221"),
    ]
    assert book_page({"volref": "V: 0 P: 0"}) == (None, None, None)
    assert us_date("12/01/2026 08:07 AM") == date(2026, 12, 1) and us_date("x") is None


def test_parse_related_documents() -> None:
    assert parse_related(RELATED) == [
        {
            "number": "2017000999",
            "desc": "ABSTRACT OF JUDGMENT",
            "recorded": "04/05/2017",
            "book_page": "",
        }
    ]
    assert parse_related("") == []


def test_scrub_fixture_refuses_rows_that_name_no_configured_type() -> None:
    """A heading laid out otherwise (names where the type goes) is never written as a fixture."""
    a, _ = _adapter()
    raw = json.loads(a.fetch(FetchRequest({"day": "2025-06-02"})).content)
    raw["rows"][0]["desc"] = "TESTOWNER A, TESTOWNER B | TESTOWNER C"
    county = by_source_id(SID)
    with pytest.raises(ValueError, match=r"row heading\(s\) name no configured type"):
        county.scrub_fixture(json.dumps(raw).encode())  # type: ignore[attr-defined]


def test_scrub_fixture_pseudonymizes_names_and_legal() -> None:
    a, _ = _adapter()
    raw = a.fetch(FetchRequest({"day": "2025-06-02"})).content
    data = json.loads(TylerSelfService.scrub_fixture(raw))
    for r in data["rows"]:
        for label, col in r["cols"].items():
            if label.startswith(("Grantor", "Grantee")):
                assert all(v.startswith("TESTOWNER ") for v in col["values"])
    dot = next(r for r in data["rows"] if r["number"] == "2025000104")
    assert dot["cols"]["Legal Description"]["values"] == [
        "LOT 1 TEST SUBDIVISION", "NO LEGAL DESCRIPTION"]  # fmt: skip


def test_scrub_fixture_replaces_parcel_numbers() -> None:
    raw = {"rows": [{"desc": "DEED", "cols": {"APN": {"count": 2, "values": ["12-345-67", "8"]}}}]}
    data = json.loads(TylerSelfService.scrub_fixture(json.dumps(raw).encode()))
    assert data["rows"][0]["cols"]["APN"]["values"] == ["000-000-00", "000-000-00"]


# --- parties in the heading (Garfield WA) -------------------------------------------------

GSID = "wa.garfield.recorder_index"
G_BETWEEN = "<div>Recording Date is between Jun 2, 2025 and Jun 2, 2025</div>"
G_BOOK = _col("BookPage", [])


def _g_row(docid: str, number: str, *groups: list[str]) -> str:
    return _row(docid, [number, *(" &nbsp; ".join(g) for g in groups)], G_BOOK)


G_ROWS = {
    # Two groups: grantors, then grantees.
    "G1": _g_row("G1", "2025000201", ["TESTOWNER AA"], ["TESTOWNER BANK NA", "TESTOWNER TR"]),
    # One group, which the Grantor name search lists.
    "G2": _g_row("G2", "2025000202", ["TESTOWNER CC", "TESTOWNER DD"]),
    # One group that neither name search lists.
    "G3": _g_row("G3", "2025000203", ["TESTOWNER EE"]),
    # No names at all.
    "G4": _g_row("G4", "2025000204"),
}
G_TYPES = {"G1": "DEED OF TRUST", "G2": "STATUTORY WARRANTY DEED", "G3": "APPLICATION",
           "G4": "POWER OF ATTORNEY"}  # fmt: skip


def _doc_page(doc_type: str) -> str:
    return (
        '<ul class="ui-listview"><li data-role="list-divider" data-theme="a" class="ui-li-'
        'divider ui-bar-a ui-first-child" role="heading" aria-level="1"> Document Type </li> '
        f'<li class="ui-li-static ui-body-inherit ui-last-child"> {doc_type} </li></ul>'
        '<div id="documentPresentation"><div></div></div>'
    )


def _garfield() -> FakeSite:
    form = (
        '<form><input name="field_rdate_DOT_StartDate"><input name="field_rdate_DOT_EndDate">'
        '<input name="field_GrantorID"><input name="field_GranteeID">'
    )
    one, none = (
        '{"validationMessages":{},"totalPages":1}',
        '{"validationMessages":{},"totalPages":0}',
    )
    refused = '{"validationMessages":{"field_GranteeID":"not a name"},"totalPages":0}'
    return FakeSite({
        "/web/search/DOCSEARCH558S1 GET": (200, form),
        # The day; G2 by Grantor (listed); G3 by Grantor (none), then by Grantee (refused).
        "/web/searchPost/DOCSEARCH558S1 POST": [(200, one), (200, one), (200, none),
                                                (200, refused)],
        "/web/searchResults/DOCSEARCH558S1 GET": [
            (200, G_BETWEEN + "".join(G_ROWS.values())
             + "<span>Showing page 1 of 1 for 4 Total Results</span>"),
            (200, G_BETWEEN + G_ROWS["G2"]),
        ],
        **{f"/web/document/{d} GET": (200, _doc_page(t)) for d, t in G_TYPES.items()},
    })  # fmt: skip


def test_heading_parties_keep_each_group_in_its_place() -> None:
    number, cols = heading_parties(" 20250180 &nbsp;&#149;&nbsp; TESTOWNER A &nbsp; TESTOWNER B "
                                   "&nbsp;&#149;&nbsp; TESTOWNER C &amp; D INC ")  # fmt: skip
    assert number == "20250180"
    assert cols == {"Grantor": {"count": 2, "values": ["TESTOWNER A", "TESTOWNER B"]},
                    "Grantee": {"count": 1, "values": ["TESTOWNER C & D INC"]}}  # fmt: skip
    # An empty first group stays the grantors: the grantees never move up.
    _, cols = heading_parties("7 &nbsp;&#149;&nbsp; &nbsp;&#149;&nbsp; TESTOWNER C")
    assert cols["Grantor"]["values"] == [] and cols["Grantee"]["values"] == ["TESTOWNER C"]
    # One group could be either side; none is no names.
    assert heading_parties("7 &nbsp;&#149;&nbsp; TESTOWNER A")[1] == {
        UNSIDED: {"count": 1, "values": ["TESTOWNER A"]}}  # fmt: skip
    assert heading_parties(" 20170105 ") == ("20170105", {})
    with pytest.raises(SearchRefused, match="3 name groups"):
        heading_parties("7 &#149; A &#149; B &#149; C")
    rows = parse_rows("".join(G_ROWS.values()), "parties_heading")
    assert [(r["number"], r["desc"], r["volref"], r["stamp"], sorted(r["cols"])) for r in rows] == [
        ("2025000201", None, None, None, ["BookPage", "Grantee", "Grantor"]),
        ("2025000202", None, None, None, ["BookPage", UNSIDED]),
        ("2025000203", None, None, None, ["BookPage", UNSIDED]),
        ("2025000204", None, None, None, ["BookPage"]),
    ]
    assert parse_doc_type(_doc_page("STATUTORY WARRANTY DEED")) == "STATUTORY WARRANTY DEED"
    assert parse_doc_type("<html></html>") is None


def test_parties_heading_reads_types_and_puts_a_lone_group_to_the_name_fields() -> None:
    a, site = _adapter(_garfield(), sid=GSID)
    assert a.cfg.row_layout == "parties_heading"
    content = a.fetch(FetchRequest({"day": "2025-06-02"})).content
    body = json.loads(content)
    assert site.requests() == [
        "GET /web/user/disclaimer", "POST /web/user/disclaimer",
        "GET /web/search/DOCSEARCH558S1",
        "POST /web/searchPost/DOCSEARCH558S1", "GET /web/searchResults/DOCSEARCH558S1",
        "GET /web/document/G1", "GET /web/document/G2", "GET /web/document/G3",
        "GET /web/document/G4",
        # G2: listed by its first name in the Grantor field.
        "POST /web/searchPost/DOCSEARCH558S1", "GET /web/searchResults/DOCSEARCH558S1",
        # G3: no Grantor result, and the Grantee search is refused.
        "POST /web/searchPost/DOCSEARCH558S1", "POST /web/searchPost/DOCSEARCH558S1",
    ]  # fmt: skip
    posted = [dict(parse_qsl((d or b"").decode())) for m, u, _, d in site.calls
              if m == "POST" and "searchPost" in u]  # fmt: skip
    assert posted[0] == {"field_rdate_DOT_StartDate": "6/2/2025",
                         "field_rdate_DOT_EndDate": "6/2/2025"}  # fmt: skip
    assert posted[1]["field_GrantorID"] == "TESTOWNER CC"
    assert posted[1]["field_rdate_DOT_StartDate"] == "6/2/2025"
    assert posted[3]["field_GranteeID"] == "TESTOWNER EE"
    by_number = {r["number"]: r for r in body["rows"]}
    assert {n: r["desc"] for n, r in by_number.items()} == {
        "2025000201": "DEED OF TRUST", "2025000202": "STATUTORY WARRANTY DEED",
        "2025000203": "APPLICATION", "2025000204": "POWER OF ATTORNEY"}  # fmt: skip
    assert by_number["2025000202"]["side_from"] == "field_GrantorID"
    assert sorted(by_number["2025000202"]["cols"]) == ["BookPage", "Grantor"]
    assert UNSIDED in by_number["2025000203"]["cols"]

    rows = _rows(a, content)
    parties = {p["party_id"]: p["raw_name"] for p in _of(rows, "party")}
    roles = {(ip["instrument_uid"].split(":")[1], parties[ip["party_id"]]): ip["role"]
             for ip in _of(rows, "instrument_party")}  # fmt: skip
    assert roles == {
        ("2025000201", "TESTOWNER AA"): "borrower",
        ("2025000201", "TESTOWNER BANK NA"): "lender",
        ("2025000201", "TESTOWNER TR"): "lender",
        ("2025000202", "TESTOWNER CC"): "grantor",
        ("2025000202", "TESTOWNER DD"): "grantor",
        ("2025000203", "TESTOWNER EE"): "other",
    }
    issues = {(i["issue_code"], i["detail"]["document"]) for i in _of(rows, "data_issue")}
    assert issues == {("party_side_unknown", "2025000203"), ("no_parties_indexed", "2025000204")}
    inst = {i["instrument_number"]: i for i in _of(rows, "instrument")}
    assert inst["2025000201"]["doc_type"] == "DEED_OF_TRUST"
    assert all(i["recorded_on"] == date(2025, 6, 2) for i in inst.values())


def test_parties_heading_needs_the_name_fields_on_the_form() -> None:
    site = _garfield()
    site.routes["/web/search/DOCSEARCH558S1 GET"] = (
        200,
        '<form><input name="field_rdate_DOT_StartDate"><input name="field_GrantorID">',
    )
    a, _ = _adapter(site, sid=GSID)
    with pytest.raises(SearchRefused, match="no field_GranteeID name field"):
        a.fetch(FetchRequest({"day": "2025-06-02"}))


def test_legal_heading_reads_the_number_column_and_keeps_the_legal() -> None:
    """Rio Arriba NM: "[legal •] type" headings over a Document Number column."""
    rows = parse_rows(
        _row("D1", ["Section: 8 Township: 21N Range: 8E", "Warranty Deed"],
             _col("Document Number", ["2025-02463"]) + _col("Grantor", ["TESTOWNER AA"]))
        + _row("D2", ["Easement"], _col("Document Number", ["2025-02461"]))
        + _row("D3", ["Lot 66 Unit: 6", "Subdivision TEST", "Release Of Lien"], ""),
        "legal_heading",
    )  # fmt: skip
    assert [(r["number"], r["desc"], r["volref"], r["stamp"]) for r in rows] == [
        ("2025-02463", "Warranty Deed", None, None),
        ("2025-02461", "Easement", None, None),
        (None, "Release Of Lien", None, None),
    ]
    assert rows[0]["cols"]["Legal Description"] == {
        "count": 1, "values": ["Section: 8 Township: 21N Range: 8E"]}  # fmt: skip
    assert "Legal Description" not in rows[1]["cols"]
    assert rows[2]["cols"]["Legal Description"]["values"] == ["Lot 66 Unit: 6", "Subdivision TEST"]
    # The default layout would read the legal as the number.
    assert parse_rows(_row("D1", ["Lot 1", "Deed"], ""))[0]["number"] == "Lot 1"
    assert parse_rows(_row("D0", [], ""), "legal_heading")[0]["desc"] is None


def test_config_rejects_an_unknown_row_layout(tmp_path: Path) -> None:
    src = (CONFIG_DIR / "recorders" / f"{GSID}.yaml").read_text()
    bad = tmp_path / f"{GSID}.yaml"
    bad.write_text(src.replace("row_layout: parties_heading", "row_layout: names_first", 1))
    with pytest.raises(ConfigError, match="row_layout"):
        load_config(bad)


def test_scrub_fixture_pseudonymizes_a_group_of_unknown_side() -> None:
    a, _ = _adapter(_garfield(), sid=GSID)
    raw = a.fetch(FetchRequest({"day": "2025-06-02"})).content
    data = json.loads(by_source_id(GSID).scrub_fixture(raw))  # type: ignore[attr-defined]
    lone = next(r for r in data["rows"] if r["number"] == "2025000203")
    assert lone["cols"][UNSIDED]["values"] == [pseudonym("name", "TESTOWNER EE")]


# --- recorded fixtures ---------------------------------------------------------------------


def _fixture(sid: str) -> bytes:
    (path,) = sorted((FIXTURES / sid).glob("*.json"))
    return path.read_bytes()


@pytest.mark.parametrize("sid", COUNTIES)
def test_recorded_fixture_is_pseudonymized_and_parses(sid: str) -> None:
    content = _fixture(sid)
    data = json.loads(content)
    assert data["day"] == "2025-06-02" and data["rows"]
    for r in data["rows"]:
        for label, col in r["cols"].items():
            if label.startswith(("Grantor", "Grantee", UNSIDED)):
                assert all(v.startswith("TESTOWNER ") for v in col["values"]), (sid, label)
            if label.startswith("Legal"):
                assert set(col["values"]) <= {"LOT 1 TEST SUBDIVISION"} | {
                    v for v in col["values"] if v.upper().startswith("NO LEGAL")}  # fmt: skip
    a, _ = _adapter(sid=sid)
    rows = _rows(a, content)
    inst = _of(rows, "instrument")
    # One instrument per number: a county can list a number once per type (Humboldt).
    assert len(inst) == len({r["number"] or r["docid"] for r in data["rows"]})
    assert all(i["instrument_uid"].startswith(sid + ":") for i in inst)
    assert all(i["recorded_on"] == date(2025, 6, 2) for i in inst)
    assert "unknown_doc_code" not in {i["issue_code"] for i in _of(rows, "data_issue")}


def test_a_number_listed_once_per_type_takes_its_main_type() -> None:
    # Humboldt lists a trust deed and its assignment of rents as two rows of one number.
    sid = "ca.humboldt.recorder_index"
    content = _fixture(sid)
    pair = [r["desc"] for r in json.loads(content)["rows"] if r["number"] == "2025-007031"]
    assert pair == ["ASGT RENTS", "TRUST DEED"]
    inst = _of(_rows(_adapter(sid=sid)[0], content), "instrument")
    one = [i for i in inst if i["instrument_number"] == "2025-007031"]
    assert [i["doc_type"] for i in one] == ["DEED_OF_TRUST"]


def test_recorded_fixtures_cover_dates_books_and_refs() -> None:
    dallam = _of(_rows(_adapter(sid="tx.dallam.recorder_index")[0],
                       _fixture("tx.dallam.recorder_index")), "instrument")  # fmt: skip
    # Dallam lists the instrument date, not the recording date
    assert all(i["recorded_on"] == date(2025, 6, 2) for i in dallam)
    assert any(i["executed_on"] and i["executed_on"] < date(2025, 6, 2) for i in dallam)
    colorado = _of(_rows(_adapter(sid="tx.colorado.recorder_index")[0],
                         _fixture("tx.colorado.recorder_index")), "instrument")  # fmt: skip
    assert any(i["book_type"] == "OPR" and i["book"] and i["page"] for i in colorado)
    mclennan = _rows(_adapter()[0], _fixture(SID))
    refs = _of(mclennan, "instrument_ref")
    assert refs and {r["ref_type"] for r in refs} <= {"releases", "modifies", "extends", "assigns"}
    aj = [i for i in _of(mclennan, "instrument") if i["doc_type"] == "ABSTRACT_OF_JUDGMENT"]
    assert aj
