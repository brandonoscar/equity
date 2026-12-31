"""RecorderWorks recorder index (ca.san_mateo, ca.orange, ca.contra_costa, ca.modoc,
ca.siskiyou, ca.stanislaus): ASP.NET Ajax search. Offline."""

from __future__ import annotations

import dataclasses
import json
import re
from collections.abc import Mapping
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any, ClassVar
from urllib.parse import parse_qs

import duckdb
import pytest
import yaml

from equity.adapters import recorderworks
from equity.adapters.base import Fetched, FetchRequest
from equity.adapters.recorder_platform import ChallengeError
from equity.adapters.recorderworks import (
    AjaxClient,
    RecorderWorks,
    SessionExpired,
    load_config,
    parse_results,
    recorderworks_adapters,
)
from equity.adapters.registry import by_source_id
from equity.adapters.rows import canonical_json, fetch_id
from equity.config import CONFIG_DIR
from equity.quality.gates import provenance_violations
from equity.schema.clock import fixed_clock
from equity.schema.enums import DOC_TYPES
from equity.schema.ids import sha256_hex
from equity.schema.load import load_rows

SM = "ca.san_mateo.recorder_index"
OC = "ca.orange.recorder_index"
CC = "ca.contra_costa.recorder_index"
MO = "ca.modoc.recorder_index"
ST = "ca.stanislaus.recorder_index"
SK = "ca.siskiyou.recorder_index"
AT = datetime(2026, 12, 11, 12, tzinfo=UTC)
FIX = Path(__file__).parents[1] / "fixtures" / "adapters"
LANDING = "<html><body><div id='searchByDocType'>Document Type</div></body></html>"


def _row(
    docid: int,
    number: str,
    doc_type: str,
    grantors: list[str],
    grantees: list[str],
    recorded: str = "12/1/2026",
    extra_class: str = "",
) -> str:
    p = "".join
    x = f" {extra_class}" if extra_class else ""
    return (
        '<tr id="row0" class="searchResultRow"><td id="CheckBoxTD"><input type="checkbox" '
        f'class="docnumCheckBoxes" value="{docid}" /></td><td><table><tr>'
        '<td onclick="detailsContainer.showDetails(event, &#39;&amp;IsNewSearch=True&amp;'
        f'resultsCount=9&amp;docIdIndex=0&amp;docid={docid}&amp;ImgIsOBDocImage=False&#39;);">'
        f'<span id="EntityTitleDocNum_docNumber" class="enableHighlight">{number}</span>'
        '<input name="EntityTitleDocNum$docId" type="hidden" id="EntityTitleDocNum_docId" '
        f'class="EntityTitleDocId" value="{docid}" /></td></tr></table></td>'
        '<td id="docTypeGrtGrtee" colspan="4"><div class=\'docTypeGrtGrteeContainer\'>'
        f"<div class='GrtContainer{x}' style='padding-left: 25px;'>"
        + p(f"<p class='enableHighlight' >{g}</p>" for g in grantors)
        + f"</div><div class='GrteeContainer{x}' style='padding-left: 25px;'>"
        + p(f"<p class='enableHighlight'>{g}</p>" for g in grantees)
        + f"</div><div class='DocTypeContainer{x}'><p class='enableHighlight'>{doc_type}    </p>"
        f'</div></div></td><td id="recDate" class="enableHighlight">{recorded}</td>'
        '<td id="numOfPages">3</td></tr>'
    )


def _answer(total: int, rows: list[str]) -> str:
    return (
        'EndMessage:<div id="CtrlWidget"><td class="resultCaption"><span '
        f'id="SearchResultsTitle1_resultCount" style="font-weight: bold;">{total}</span>  '
        "Result(s)<span></span></td>" + "".join(rows) + "</div>"
    )


EMPTY = "ResultCount0:EndMessage:" + _answer(0, [])[len("EndMessage:") :]
TOO_LARGE = (
    "System may timeout due to the large range of documents. Please narrow down the "
    "search criteria and try again.ServerMessage"
)

# San Mateo codes -> the rows a search of that code returns on 2026-12-01.
ROWS = {
    "AJ": [
        _row(
            1,
            "2026-000101",
            "ABSTRACT OF JUDGEMENT (WITHOUT PROOF OF",
            ["DOE JANE"],
            ["TEST FINANCE LLC"],
        )
    ],
    "SX": [
        _row(2, "2026-000102", "NOTICE OF STATE TAX LIEN", ["ROE RICHARD"], ["TEST TAX AGENCY"])
    ],
    "JR": [
        _row(3, "2026-000103", "RELEASE FROM JUDGEMENT LIEN", ["TEST FINANCE LLC"], ["DOE JANE"])
    ],
    "DT": [
        _row(4, "2026-000104", "DEED OF TRUST", ["DOE JANE", "DOE JOHN"], ["TEST BANK NA"]),
        _row(5, "2026-000105", "AGREEMENT", ["TEST HOLDINGS LLC"], ["TEST BANK NA"]),
    ],
    "RE": [_row(6, "2026-000106", "RECONVEYANCE", ["ENTRY NOT REQUIRED"], ["DOE JANE"])],
    "DE": [_row(7, "2026-000107", "DEED", ["ROE RICHARD"], ["DOE JANE"])],
    "ND": [_row(8, "2026-000108", "REQUEST NOTICE", ["DOE JOHN"], ["TEST BANK NA"])],
}


CAPPED = "Your search results have exceeded 1 records. Only the top 1 records will be displayed."


class FakeSite:
    """A RecorderWorks site: landing page, options post, searches with paging."""

    def __init__(self, landing: str = LANDING, per_page: int = 100, too_large: int = 99,
                 cap: int = 999) -> None:  # fmt: skip
        self.cap = cap  # a search shows no more documents than this
        self.landing = landing
        self.per_page = per_page
        self.too_large = too_large  # a search of more codes than this is refused
        self.posts: list[dict[str, str]] = []
        self.headers: list[Mapping[str, str]] = []

    def get(self, url: str, headers: Mapping[str, str], timeout: float) -> tuple[int, bytes, str]:
        if url.endswith("/robots.txt"):
            return 404, b"", "text/html"
        return 200, self.landing.encode(), "text/html"

    def post(
        self, url: str, headers: Mapping[str, str], body: bytes, timeout: float
    ) -> tuple[int, bytes, str]:
        f = {k: v[0] for k, v in parse_qs(body.decode(), keep_blank_values=True).items()}
        self.posts.append(f)
        self.headers.append(headers)
        if f.get("setOptions") == "true":
            return 200, b"", "text/html"
        codes = [c for c in f["DocumentTypes"].split(",") if c]
        if len(codes) > self.too_large:
            return 200, TOO_LARGE.encode(), "text/html"
        rows = [r for c in codes for r in ROWS.get(c, [])]
        if not rows:
            return 200, EMPTY.encode(), "text/html"
        full, rows = rows, rows[: self.cap]
        note = f"CustomeMessage:{CAPPED}" if len(full) > self.cap else ""
        page = int(f.get("PageNum", "1"))
        chunk = rows[(page - 1) * self.per_page : page * self.per_page]
        return 200, (note + _answer(len(rows), chunk)).encode(), "text/html"


def _adapter(
    site: FakeSite | None = None, sid: str = SM, **cfg: Any
) -> tuple[RecorderWorks, FakeSite]:
    site = site or FakeSite()
    client = AjaxClient(
        min_interval_s=0,
        retries=0,
        transport=site.get,
        post_transport=site.post,
        sleep=lambda _s: None,
        now=lambda: AT,
    )
    cls = by_source_id(sid)
    a = cls(client=client)  # type: ignore[call-arg]
    assert isinstance(a, RecorderWorks)
    if cfg:
        a.config = dataclasses.replace(a.config, **cfg)  # type: ignore[misc]
    return a, site


def _norm(
    body: Mapping[str, Any], sid: str = SM, at: datetime = AT
) -> list[tuple[str, dict[str, Any]]]:
    f = Fetched(sid, "https://x.test/x", at, 200, canonical_json(body), "application/json")
    return [(r.table, dict(r.row)) for r in by_source_id(sid)().normalize(f)]


def _of(out: list[tuple[str, dict[str, Any]]], table: str) -> list[dict[str, Any]]:
    return [r for t, r in out if t == table]


@pytest.mark.parametrize(
    ("sid", "fips"), [(SM, "06081"), (OC, "06059"), (MO, "06049"), (ST, "06099"), (SK, "06093")]
)
def test_configs_and_registration(sid: str, fips: str) -> None:
    assert {c.source_id for c in recorderworks_adapters()} == {SM, OC, MO, SK, ST}
    cls = by_source_id(sid)
    assert issubclass(cls, RecorderWorks)
    cfg = cls.config  # type: ignore[attr-defined]
    assert cfg.county_fips == fips
    assert cfg.first_day == date(2016, 12, 11)  # owner decision 2026-12-11: 10 years
    assert cfg.min_interval_s >= 2 and cfg.rows_per_page == 100
    for code, spec in cfg.codes.items():
        assert spec.doc_type in DOC_TYPES, code
        assert spec.ref is None and spec.name, code  # the index cites nothing
    # Each search group maps alike, so a row showing an unlisted type takes the group's
    # mapping; only a group of neutral-role codes may mix doc types.
    for group in cfg.search_groups:
        maps = {cfg.codes[c].mapping for c in group}
        assert len(maps) == 1 or all(m[1:] == ("other", "other") for m in maps), group
    terms = cfg.terms
    assert terms["owner_decision"].startswith("2026-12-11")
    assert {"url", "summary", "checked_on", "robots_checked_on", "cost_model"} <= set(terms)


def _config(sid: str) -> Any:
    return load_config(yaml.safe_load((CONFIG_DIR / "recorders" / f"{sid}.yaml").read_text()))


def test_a_held_config_is_checked_but_not_registered() -> None:
    # Contra Costa is held out until the owner reads the county's terms (2026-12-17).
    raw = yaml.safe_load((CONFIG_DIR / "recorders" / f"{CC}.yaml").read_text())
    assert raw["enabled"] is False
    assert _config(CC).county_fips == "06013"
    assert CC not in {c.source_id for c in recorderworks_adapters()}
    assert not (FIX / CC).exists()


def test_county_mappings_and_exclusions() -> None:
    cc, mo, sk = (_config(s) for s in (CC, MO, SK))
    assert cc.codes["1"].mapping == ("ABSTRACT_OF_JUDGMENT", "debtor", "creditor")
    assert cc.codes["10"].mapping == ("STATUTORY_LIEN", "debtor", "creditor")
    assert cc.codes["12"].mapping == ("RELEASE", "lender", "borrower")
    assert mo.codes["12"].mapping == ("ABSTRACT_OF_JUDGMENT", "debtor", "creditor")
    assert sk.codes["1"].mapping == ("JUDGMENT_LIEN", "debtor", "creditor")
    # Siskiyou's reconveyances name the borrower as grantor and no grantee.
    assert sk.codes["19"].mapping == ("RELEASE", "borrower", "lender")
    # Substitutions list borrowers and lenders alike as grantors: neutral roles.
    for cfg, code in ((cc, "18"), (mo, "9"), (sk, "51")):
        assert cfg.codes[code].mapping == ("SUBSTITUTE_TRUSTEE", "other", "other")
    # "ASSIGNMENT OF RENTS" / "ASSIGN RENTS" shows on trust-deed rows: left unmapped so the
    # trust-deed search's mapping applies.
    assert "27" not in mo.codes and "42" not in sk.codes
    # child-support, vital, military and transfer-on-death codes are never searched
    for cfg, codes in (
        (cc, ("130", "131", "83", "23", "410", "415", "213")),
        (mo, ("137", "128", "41")),
        (sk, ("172", "183", "185", "186", "27", "29", "30", "12", "206")),
    ):
        assert not set(codes) & set(cfg.codes)
        assert cfg.exclude_parties is not None
        assert cfg.exclude_parties.search("COUNTY DEPARTMENT OF CHILD SUPPORT SERVICES")
        assert not cfg.exclude_parties.search("FRANCHISE TAX BOARD")


def test_config_is_checked() -> None:
    raw = yaml.safe_load((CONFIG_DIR / "recorders" / f"{SM}.yaml").read_text())
    # Codes may share a type name only when they map alike (AJ and AW both map as abstracts).
    same = {**raw["codes"]["AW"], "name": raw["codes"]["AJ"]["name"]}
    shared = load_config({**raw, "codes": {**raw["codes"], "AW": same}})
    assert shared.codes["AW"].name == shared.codes["AJ"].name
    dup = {**raw, "codes": {**raw["codes"], "AW": {**same, "doc_type": "DEED"}}}
    with pytest.raises(ValueError, match="own type name"):
        load_config(dup)
    unsearched = {**raw, "search_groups": raw["search_groups"][1:]}
    with pytest.raises(ValueError, match="unsearched"):
        load_config(unsearched)


def test_partitions_need_the_owner_first_day() -> None:
    a, _ = _adapter(first_day=None)
    with pytest.raises(RuntimeError, match="first_day is not set"):
        list(a.partitions())
    a, _ = _adapter(first_day=date(2026, 12, 1))
    assert [p["day"] for p in a.partitions()] == [
        "2026-12-01",
        "2026-12-02",
        "2026-12-03",
        "2026-12-04",
    ]


def test_parse_results() -> None:
    total, rows = parse_results(_answer(9, ROWS["DT"]))
    assert total == 9
    assert rows[0] == {
        "docid": "4",
        "number": "2026-000104",
        "recorded": "12/1/2026",
        "types": ["DEED OF TRUST"],
        "grantors": ["DOE JANE", "DOE JOHN"],
        "grantees": ["TEST BANK NA"],
    }
    assert parse_results(EMPTY) == (0, [])


def test_parse_results_reads_containers_with_extra_classes() -> None:
    # Contra Costa's rows add a class after the container's own (2026-12-17).
    row = _row(9, "2026-0137206", "LIEN", ["DOE JANE"], ["TEST TAX AGENCY"],
               extra_class="combinedResulItem")  # fmt: skip
    assert "GrtContainer combinedResulItem" in row
    _, rows = parse_results(_answer(1, [row]))
    assert rows[0]["types"] == ["LIEN"]
    assert rows[0]["grantors"] == ["DOE JANE"] and rows[0]["grantees"] == ["TEST TAX AGENCY"]


def test_rows_naming_an_excluded_party_are_dropped_unstored() -> None:
    support = _row(9, "2026-000109", "RELEASE FROM JUDGEMENT LIEN",
                   ["TEST COUNTY CHILD SUPPORT SERVICES"], ["DOE JANE"])  # fmt: skip
    rows = {**ROWS, "JR": [*ROWS["JR"], support]}

    class Site(FakeSite):
        def post(
            self, url: str, headers: Mapping[str, str], body: bytes, timeout: float
        ) -> tuple[int, bytes, str]:
            f = {k: v[0] for k, v in parse_qs(body.decode()).items()}
            if f.get("DocumentTypes") == "AQ,JR,FE,WX,RS,RL,MR,":
                self.posts.append(f)
                return 200, _answer(2, rows["JR"]).encode(), "text/html"
            return super().post(url, headers, body, timeout)

    a, _ = _adapter(Site(), exclude_parties=re.compile("(?:CHILD SUPPORT)", re.I))
    body = json.loads(a.fetch(FetchRequest({"day": "2026-12-01"})).content)
    assert "2026-000109" not in {r["number"] for r in body["rows"]}
    assert "CHILD SUPPORT" not in json.dumps(body)
    jr = next(s for s in body["searches"] if "JR" in s["codes"])
    assert jr["total"] == jr["rows"] == 2 and jr["excluded"] == 1
    # the dropped row is not a missing row
    assert "search_rows_missing" not in {i["issue_code"] for i in _of(_norm(body), "data_issue")}
    # without the setting every row is kept and no count is written
    a, _ = _adapter(Site())
    body = json.loads(a.fetch(FetchRequest({"day": "2026-12-01"})).content)
    assert "2026-000109" in {r["number"] for r in body["rows"]}
    assert all("excluded" not in s for s in body["searches"])


def test_captcha_on_the_landing_page_raises_before_any_search() -> None:
    for page in (
        '<div class="g-recaptcha" data-sitekey="k"></div>',
        '<script src="https://hcaptcha.com/1/api.js"></script>',
        "<input name='CaptchaCode' />",
    ):
        a, site = _adapter(FakeSite(landing=page))
        with pytest.raises(ChallengeError):
            a.fetch(FetchRequest({"day": "2026-12-01"}))
        assert site.posts == []


def test_captcha_in_a_search_answer_raises() -> None:
    class Walled(FakeSite):
        def post(
            self, url: str, headers: Mapping[str, str], body: bytes, timeout: float
        ) -> tuple[int, bytes, str]:
            status, page, ctype = super().post(url, headers, body, timeout)
            if b"setOptions" in body:
                return status, page, ctype
            return 200, b"<div class='captcha'>Please verify</div>", "text/html"

    a, _ = _adapter(Walled())
    with pytest.raises(ChallengeError, match="captcha"):
        a.fetch(FetchRequest({"day": "2026-12-01"}))


def test_fetch_sets_page_size_searches_each_group_and_pages() -> None:
    a, site = _adapter(FakeSite(per_page=1), rows_per_page=1)
    body = json.loads(a.fetch(FetchRequest({"day": "2026-12-01"})).content)
    assert site.posts[0]["setOptions"] == "true" and site.posts[0]["ItemPeerPage"] == "1"
    assert site.headers[1]["X-Requested-With"] == "XMLHttpRequest"
    first = site.posts[1]
    assert first["FromDate"] == first["ToDate"] == "12/01/2026"
    assert first["SearchMode"] == "3" and first["IsNewSearch"] == "true"
    assert first["DocumentTypes"] == "AJ,AW,JS,"
    assert first["DocumentNames"].startswith("ABSTRACT OF JUDGEMENT (WITHOUT PROOF OF,")
    assert any(p.get("PageNum") == "2" and p["DocumentTypes"] == "DT," for p in site.posts)
    assert [r["number"] for r in body["rows"]] == [
        f"2026-00010{i}" for i in (1, 2, 3, 4, 5, 6, 7, 8)
    ]
    dt = next(s for s in body["searches"] if s["codes"] == ["DT"])
    assert dt == {"codes": ["DT"], "status": "ok", "total": 2, "rows": 2, "pages": 2}
    assert body["rows"][3]["found_by"] == ["DT"]


class Expiring(FakeSite):
    """Drops the session the first `times` times it is asked for page `page` of `codes`."""

    def __init__(self, codes: str, page: str, times: int, message: str) -> None:
        super().__init__(per_page=1)
        self.key = (codes, page)
        self.times = times
        self.message = message

    def post(
        self, url: str, headers: Mapping[str, str], body: bytes, timeout: float
    ) -> tuple[int, bytes, str]:
        f = {k: v[0] for k, v in parse_qs(body.decode()).items()}
        if self.times and (f.get("DocumentTypes"), f.get("PageNum", "1")) == self.key:
            self.times -= 1
            self.posts.append(f)
            return 200, self.message.encode(), "text/html"
        return super().post(url, headers, body, timeout)


@pytest.mark.parametrize(
    "message",
    ["Sorry, your session has expired.EndMessage:", "refreshPage:true"],
)
def test_expired_session_is_reopened_and_the_search_read_again_once(message: str) -> None:
    # The DT search has two pages; the session drops on its second page.
    site = Expiring("DT,", "2", 1, message)
    a, _ = _adapter(site, rows_per_page=1)
    body = json.loads(a.fetch(FetchRequest({"day": "2026-12-01"})).content)
    assert [r["number"] for r in body["rows"]] == [
        f"2026-00010{i}" for i in (1, 2, 3, 4, 5, 6, 7, 8)
    ]
    assert sum(p.get("setOptions") == "true" for p in site.posts) == 2
    dt = [p for p in site.posts if p.get("DocumentTypes") == "DT,"]
    assert [p.get("PageNum", "1") for p in dt] == ["1", "2", "1", "2"]
    assert dt[2]["IsNewSearch"] == "true"
    # Dropped twice in a row: the second drop is raised, not retried again.
    a, _ = _adapter(Expiring("DT,", "2", 2, message), rows_per_page=1)
    with pytest.raises(SessionExpired):
        a.fetch(FetchRequest({"day": "2026-12-01"}))


def test_other_server_messages_are_not_retried() -> None:
    site = Expiring("AJ,AW,JS,", "1", 1, "Something else went wrong.EndMessage:")
    a, _ = _adapter(site)
    with pytest.raises(RuntimeError, match="Something else") as err:
        a.fetch(FetchRequest({"day": "2026-12-01"}))
    assert not isinstance(err.value, SessionExpired)
    assert sum(p.get("setOptions") == "true" for p in site.posts) == 1


def test_too_large_search_is_split_code_by_code() -> None:
    a, site = _adapter(FakeSite(too_large=1), search_groups=(("AJ", "SX"), ("MLL",)))
    body = json.loads(a.fetch(FetchRequest({"day": "2026-12-01"})).content)
    assert [s["status"] for s in body["searches"]] == ["split", "ok", "ok", "ok"]
    assert [r["number"] for r in body["rows"]] == ["2026-000101", "2026-000102"]
    searched = [p["DocumentTypes"] for p in site.posts if "DocumentTypes" in p]
    assert searched == ["AJ,SX,", "AJ,", "SX,", "MLL,"]
    a, _ = _adapter(FakeSite(too_large=0), search_groups=(("AJ",),))
    body = json.loads(a.fetch(FetchRequest({"day": "2026-12-01"})).content)
    assert body["searches"] == [{"codes": ["AJ"], "status": "too_large"}]
    assert [i["issue_code"] for i in _of(_norm(body), "data_issue")] == ["search_too_large"]


def test_a_capped_search_is_split_and_a_capped_code_is_kept_and_flagged() -> None:
    a, _ = _adapter(FakeSite(cap=1), search_groups=(("AJ", "SX"), ("MLL",)))
    body = json.loads(a.fetch(FetchRequest({"day": "2026-12-01"})).content)
    assert [s["status"] for s in body["searches"]] == ["split", "ok", "ok", "ok"]
    assert [r["number"] for r in body["rows"]] == ["2026-000101", "2026-000102"]
    a, _ = _adapter(FakeSite(cap=0), search_groups=(("AJ",),))
    body = json.loads(a.fetch(FetchRequest({"day": "2026-12-01"})).content)
    assert body["searches"][0]["status"] == "capped"
    assert [i["issue_code"] for i in _of(_norm(body), "data_issue")] == ["search_capped"]


class NumberSite(FakeSite):
    """Deeds of trust 1001..1250 on the day, others before and after; 1003 is also a lien."""

    def post(
        self, url: str, headers: Mapping[str, str], body: bytes, timeout: float
    ) -> tuple[int, bytes, str]:
        f = {k: v[0] for k, v in parse_qs(body.decode(), keep_blank_values=True).items()}
        if f.get("setOptions") == "true":
            return 200, b"", "text/html"
        self.posts.append(f)
        lien = _row(1003, "1003", "NOTICE OF STATE TAX LIEN", ["ROE RICHARD"], ["TEST TAX AGENCY"])
        if "DocumentTypes" in f:
            return 200, (_answer(1, [lien]) if "SX" in f["DocumentTypes"] else EMPTY).encode(), ""
        rows = []
        for n in range(int(f["FromDocNum"]), int(f["ToDocNum"]) + 1):
            if n == 1003:
                rows.append(lien)
            elif 900 <= n <= 1400:
                day = "11/30/2026" if n < 1001 else "12/01/2026" if n <= 1250 else "12/02/2026"
                kind = "DEED OF TRUST" if n % 2 else "BIRTH CERTIFICATE"
                rows.append(_row(n, str(n), kind, ["DOE JANE"], ["TEST BANK NA"], day))
        return 200, _answer(len(rows), rows).encode(), "text/html"


def test_the_commonest_codes_are_read_by_walking_the_days_numbers() -> None:
    cfg = {"search_groups": (("SX",), ("DT",)), "number_codes": frozenset({"DT"})}
    a, site = _adapter(NumberSite(), **cfg)
    body = json.loads(a.fetch(FetchRequest({"day": "2026-12-01"})).content)
    assert [p["DocumentTypes"] for p in site.posts if "DocumentTypes" in p] == ["SX,"]
    walk = body["searches"][-1]
    assert (walk["by"], walk["total"], walk["kept"]) == ("number", 250, 124)
    out = _of(_norm(body), "instrument")
    assert len(out) == 125 and {i["doc_type"] for i in out} == {"TAX_LIEN_STATE", "DEED_OF_TRUST"}
    assert "BIRTH" not in json.dumps(body)  # other documents are never stored
    assert not _of(_norm(body), "data_issue")
    # A closed day has no document to start from.
    a, _ = _adapter(FakeSite(), search_groups=(("MLL",),), number_codes=frozenset({"ST"}))
    assert json.loads(a.fetch(FetchRequest({"day": "2026-12-01"})).content)["rows"] == []


def test_a_code_the_search_cuts_is_read_by_number_where_the_county_walks_its_numbers() -> None:
    class CutSite(NumberSite):
        def post(
            self, url: str, headers: Mapping[str, str], body: bytes, timeout: float
        ) -> tuple[int, bytes, str]:
            got = super().post(url, headers, body, timeout)
            if b"DocumentTypes=" in body and b"1003" in got[1]:
                return 200, f"CustomeMessage:{CAPPED}".encode() + got[1], ""
            return got

    cfg = {"search_groups": (("SX",), ("DT",)), "number_codes": frozenset({"DT"})}
    a, _ = _adapter(CutSite(), **cfg)
    body = json.loads(a.fetch(FetchRequest({"day": "2026-12-01"})).content)
    assert [s["status"] for s in body["searches"]] == ["by_number", "ok"]
    assert body["searches"][-1]["codes"] == ["DT", "SX"]
    out = _norm(body)
    assert len(_of(out, "instrument")) == 125 and not _of(out, "data_issue")


def test_a_substitution_that_is_also_a_reconveyance_keeps_the_release() -> None:
    day, title = "12/01/2026", "SUBSTITUTION OF TRUSTEE"
    walked = [_row(n, str(n), title, ["TEST BANK NA"], ["TEST TRUSTEE CO"]) for n in (1005, 1006)]
    release = _row(1005, "1005", "RECONVEYANCE", [], ["DOE JANE"], day)
    lien = _row(1003, "1003", "NOTICE OF STATE TAX LIEN", ["ROE RICHARD"], ["TEST TAX AGENCY"])

    class TwoTitles(FakeSite):
        shown: ClassVar[list[str]] = [release, walked[1]]

        def post(
            self, url: str, headers: Mapping[str, str], body: bytes, timeout: float
        ) -> tuple[int, bytes, str]:
            f = {k: v[0] for k, v in parse_qs(body.decode()).items()}
            if "setOptions" in f:
                return 200, b"", "text/html"
            if "DocumentTypes" in f:
                got = [lien] if "SX" in f["DocumentTypes"] else self.shown
                return 200, _answer(len(got), got).encode(), "text/html"
            got = [lien, *walked] if int(f["FromDocNum"]) <= 1005 <= int(f["ToDocNum"]) else []
            return 200, (_answer(len(got), got) if got else EMPTY).encode(), "text/html"

    codes = dict(_adapter()[0].config.codes)
    name = next(c for c, spec in codes.items() if spec.doc_type == "RELEASE" and spec.name)
    codes = {**codes, name: dataclasses.replace(codes[name], name="RECONVEYANCE")}
    cfg = {"search_groups": (("SX",), ("ST",)), "number_codes": frozenset({"ST"}), "codes": codes}
    site = TwoTitles()
    a, _ = _adapter(site, **cfg)
    body = json.loads(a.fetch(FetchRequest({"day": "2026-12-01"})).content)
    out = _norm(body)
    kinds = {i["instrument_uid"].split(":")[1]: i["doc_type"] for i in _of(out, "instrument")}
    assert kinds == {"1003": "TAX_LIEN_STATE", "1005": "RELEASE", "1006": "SUBSTITUTE_TRUSTEE"}
    assert "DOE JANE" in {p["raw_name"] for p in _of(out, "party")}
    row = next(r for r in body["rows"] if r["number"] == "1005")
    assert row["also"]["types"] == [title] and row["also"]["grantors"] == ["TEST BANK NA"]
    scrubbed = json.loads(type(a).scrub_fixture(json.dumps(body).encode()))
    assert "TEST BANK" not in json.dumps(scrubbed)
    assert not _of(out, "data_issue")
    # a search that reaches only some of them: the day is marked
    site.shown = [release]
    a, _ = _adapter(site, **cfg)
    issues = _of(
        _norm(json.loads(a.fetch(FetchRequest({"day": "2026-12-01"})).content)), "data_issue"
    )
    assert [i["issue_code"] for i in issues] == ["search_capped"]


def test_a_day_of_bulk_recording_is_walked_to_its_end(monkeypatch: pytest.MonkeyPatch) -> None:
    """Orange recorded 22,837 documents on 2019-11-19 (231 blocks); the limit then was 200."""
    assert recorderworks.MAX_BLOCKS >= 2 * 231
    monkeypatch.setattr(recorderworks, "MAX_BLOCKS", 2)  # a day that never ends still stops
    cfg = {"search_groups": (("SX",), ("DT",)), "number_codes": frozenset({"DT"})}
    a, _ = _adapter(NumberSite(), **cfg)
    with pytest.raises(RuntimeError, match="does not end in 3 blocks"):
        a.fetch(FetchRequest({"day": "2026-12-01"}))


def test_normalize_roles_and_types() -> None:
    a, _ = _adapter()
    out = _norm(json.loads(a.fetch(FetchRequest({"day": "2026-12-01"})).content))
    inst = {r["instrument_uid"].split(":")[1]: r for r in _of(out, "instrument")}
    assert inst["2026-000101"]["doc_type"] == "ABSTRACT_OF_JUDGMENT"
    assert inst["2026-000101"]["recorded_on"] == date(2026, 12, 1)
    assert inst["2026-000101"]["recorded_seq"] == 2026000101
    assert inst["2026-000102"]["doc_type"] == "TAX_LIEN_STATE"
    assert inst["2026-000103"]["doc_type"] == "RELEASE"
    # "AGREEMENT" is not mapped, but the DT search found it: a deed of trust.
    assert inst["2026-000105"]["doc_type"] == "DEED_OF_TRUST"
    assert inst["2026-000105"]["doc_type_raw"] == "AGREEMENT"
    # an unlisted type from the mixed neutral group stays OTHER
    assert inst["2026-000108"]["doc_type"] == "OTHER"
    assert all(i["principal_amount"] is None and i["book"] is None for i in inst.values())
    parties = {p["party_id"]: p["raw_name"] for p in _of(out, "party")}
    roles = {
        (r["instrument_uid"].split(":")[1], parties[r["party_id"]], r["role"])
        for r in _of(out, "instrument_party")
    }
    assert {
        ("2026-000101", "DOE JANE", "debtor"),
        ("2026-000101", "TEST FINANCE LLC", "creditor"),
        ("2026-000102", "ROE RICHARD", "debtor"),
        ("2026-000103", "DOE JANE", "debtor"),
        ("2026-000103", "TEST FINANCE LLC", "creditor"),
        ("2026-000104", "DOE JOHN", "borrower"),
        ("2026-000104", "TEST BANK NA", "lender"),
        ("2026-000106", "DOE JANE", "borrower"),
        ("2026-000107", "DOE JANE", "grantee"),
        ("2026-000105", "TEST HOLDINGS LLC", "borrower"),
    } <= roles
    assert "ENTRY NOT REQUIRED" not in parties.values()
    assert _of(out, "instrument_ref") == []
    issues = sorted((i["issue_code"], i["detail"]["number"]) for i in _of(out, "data_issue"))
    assert issues == [("doc_type_from_search", "2026-000105"), ("unknown_doc_code", "2026-000108")]


def test_normalize_issues_and_duplicates() -> None:
    row = {
        "docid": "1",
        "number": "2026-000001",
        "recorded": "12/1/2026",
        "types": ["DEED"],
        "grantors": ["A B"],
        "grantees": ["C D"],
        "found_by": ["DE"],
    }
    body = {
        "day": "2026-12-01",
        "partial": False,
        "rows": [row, row, {**row, "number": "", "docid": "2"}],
        "searches": [{"codes": ["DE"], "status": "ok", "total": 5, "rows": 3, "pages": 1}],
    }
    out = _norm(body)
    assert len(_of(out, "instrument")) == 1
    codes = sorted(i["issue_code"] for i in _of(out, "data_issue"))
    assert codes == ["missing_doc_type_or_recorded_date", "search_rows_missing"]
    later = _norm(body, at=datetime(2026, 11, 30, tzinfo=UTC))
    assert _of(later, "instrument") == []


# Small counties give fewer documents a day (Siskiyou, Modoc: limit=2 per type).
@pytest.mark.parametrize(("sid", "min_docs"), [(SM, 20), (OC, 20), (SK, 15), (MO, 15)])
def test_fixture_is_pseudonymized_and_loads(
    sid: str, min_docs: int, empty_db: duckdb.DuckDBPyConnection
) -> None:
    clock = fixed_clock(datetime(2026, 12, 11, 13, tzinfo=UTC))
    paths = sorted((FIX / sid).glob("*.json"))
    assert paths
    cls = by_source_id(sid)
    load_rows(empty_db, "source", [dict(cls().source_row())], clock)
    for path in paths:
        data = json.loads(path.read_text())
        for r in data["rows"]:
            for name in r["grantors"] + r["grantees"]:
                assert name.startswith("TESTOWNER") or name == "ENTRY NOT REQUIRED", name
        content = path.read_bytes()
        fetched = Fetched(sid, path.as_uri(), AT, 200, content, "application/json")
        load_rows(
            empty_db,
            "fetch_log",
            [
                {
                    "fetch_id": fetch_id(fetched),
                    "source_id": sid,
                    "adapter": cls.__name__,
                    "adapter_version": cls.adapter_version,
                    "request": fetched.request,
                    "retrieved_at": AT,
                    "http_status": 200,
                    "content_sha256": sha256_hex(content),
                    "raw_path": str(path),
                    "bytes": len(content),
                }
            ],
            clock,
        )
        by_table: dict[str, list[dict[str, Any]]] = {}
        for item in cls().normalize(fetched):
            by_table.setdefault(item.table, []).append(dict(item.row))
        for table, rows in by_table.items():
            load_rows(empty_db, table, rows, clock)
    n = empty_db.execute("SELECT count(*), count(DISTINCT doc_type) FROM instrument").fetchone()
    assert n is not None and n[0] > min_docs and n[1] > 5
    debtors = empty_db.execute(
        "SELECT count(*) FROM instrument_party WHERE role = 'debtor'"
    ).fetchone()
    assert debtors is not None and debtors[0] > 0
    assert provenance_violations(empty_db) == []


class CutSite(FakeSite):
    """Documents 1001..1010 of the day. The lien search answers `lien`; 1005 is a lien too, and
    the walk shows it, as it shows 1003, under `title`."""

    lien: ClassVar[str] = EMPTY
    title: ClassVar[str] = "NOTICE OF STATE TAX LIEN"

    def post(
        self, url: str, headers: Mapping[str, str], body: bytes, timeout: float
    ) -> tuple[int, bytes, str]:
        f = {k: v[0] for k, v in parse_qs(body.decode()).items()}
        if "setOptions" in f:
            return 200, b"", "text/html"
        if "DocumentTypes" in f:
            return 200, (self.lien if f["DocumentTypes"] == "SX," else EMPTY).encode(), ""
        rows = [_row(n, str(n), self.title if n in (1003, 1005) else "DEED OF TRUST",
                     ["DOE JANE"], ["TEST BANK NA"])
                for n in range(int(f["FromDocNum"]), int(f["ToDocNum"]) + 1)
                if 1001 <= n <= 1010]  # fmt: skip
        return 200, (_answer(len(rows), rows) if rows else EMPTY).encode(), "text/html"


def _cut(title: str, lien: str) -> tuple[set[str], list[str]]:
    """(document numbers, search warnings) of a day whose lien search was cut."""
    site = type("Site", (CutSite,), {"title": title, "lien": lien})()
    cfg = {"search_groups": (("SX",), ("DT",)), "number_codes": frozenset({"DT"})}
    a, _ = _adapter(site, **cfg)
    body = json.loads(a.fetch(FetchRequest({"day": "2026-12-01"})).content)
    codes = [i["issue_code"] for i in _of(_norm(body), "data_issue")]
    return {r["number"] for r in body["rows"]}, [c for c in codes if c.startswith("search_")]


def test_a_cut_search_stays_cut_when_the_walk_cannot_tell_its_documents() -> None:
    def shown(title: str) -> str:
        row = _row(1003, "1003", title, ["DOE JANE"], ["TEST TAX AGENCY"])
        return f"CustomeMessage:{CAPPED}" + _answer(1, [row])

    own, other = "NOTICE OF STATE TAX LIEN", "AGREEMENT"
    numbers, warned = _cut(own, shown(own))
    assert "1005" in numbers and warned == []
    numbers, warned = _cut(other, shown(other))  # 1005 is passed by, as any such document
    assert "1005" not in numbers and warned == ["search_capped"]
    # Refused whole: nothing tells whether some have another title, nor where to start from.
    assert _cut(own, TOO_LARGE) == (set(), ["search_too_large"])


def test_a_second_title_the_county_file_does_not_list_leaves_the_substitution() -> None:
    title = "SUBSTITUTION OF TRUSTEE"

    class Unlisted(FakeSite):
        def post(
            self, url: str, headers: Mapping[str, str], body: bytes, timeout: float
        ) -> tuple[int, bytes, str]:
            f = {k: v[0] for k, v in parse_qs(body.decode()).items()}
            if "setOptions" in f:
                return 200, b"", "text/html"
            if "FromDocNum" in f and not int(f["FromDocNum"]) <= 1005 <= int(f["ToDocNum"]):
                return 200, EMPTY.encode(), "text/html"
            kind = "AGREEMENT" if "DocumentTypes" in f else title
            row = _row(1005, "1005", kind, ["DOE JANE"], ["TEST TRUSTEE CO"])
            return 200, _answer(1, [row]).encode(), "text/html"

    cfg = {"search_groups": (("ST",),), "number_codes": frozenset({"ST"})}
    a, _ = _adapter(Unlisted(), **cfg)
    out = _norm(json.loads(a.fetch(FetchRequest({"day": "2026-12-01"})).content))
    assert [i["doc_type"] for i in _of(out, "instrument")] == ["SUBSTITUTE_TRUSTEE"]
    assert not _of(out, "data_issue")
