"""The Tyler Self-Service config scaffolder: lexicon, rules, refusals and the draft it writes.
Offline: the site is a fake fetch serving canned pages."""

from __future__ import annotations

import json
from collections.abc import Mapping
from datetime import date
from pathlib import Path

import pytest
import yaml

from equity.adapters import tyler_scaffold as ts
from equity.adapters.tyler_selfservice import CaptchaRequired, load_config
from equity.schema.enums import DOC_TYPES

BASE = "https://testcountytx-web.tylerhost.net/web/"
DISCLAIMER = (
    "<html><head><title>Self-Service</title></head><body><script>var x = 1;</script>"
    "<div>Disclaimer Content The Test County Clerk's office provides this web site as a public"
    " service. By using this service, in any form, the user agrees to indemnify and hold"
    " harmless the County.</div><a>I Accept</a></body></html>"
)
MENU = (
    '<a class="ss-action" href="/web/action/ACTIONGROUP1S1" > Official Public Record search'
    " Search for Public Records.</a>"
    '<a class="ss-action" href="/web/action/ACTIONGROUP2S1" > Marriage Search and Applications'
    "</a>"
)
GROUP = '<a href="/web/search/DOCSEARCH9S1">Small</a><a href="/web/search/DOCSEARCH144S1">All</a>'


def form(sid: str) -> str:
    return (
        f'<h1>Test County Clerk</h1><input name="field_RecordingDateID_DOT_StartDate">'
        f"<script>var url = '/web/search/documentTypes/{sid}';</script>"
    )


TYPES = {
    "DOCSEARCH144S1": [
        {"name": "AJ", "value": "ABSTRACT OF JUDGMENT"},
        {"name": "DT", "value": "DEED OF TRUST"},
        {"name": "FTL", "value": "FEDERAL TAX LIEN"},
        {"name": "DC", "value": "DEATH CERTIFICATE"},
        {"name": "ZZ", "value": "SOMETHING NEW"},
    ],
    "DOCSEARCH9S1": [{"name": "AJ", "value": "ABSTRACT OF JUDGMENT"}],
}


class FakeSite:
    def __init__(self, pages: Mapping[str, tuple[int, str]]) -> None:
        self.pages = dict(pages)
        self.calls: list[tuple[str, bool]] = []

    def __call__(self, url: str, body: bytes | None, headers: Mapping[str, str]) -> tuple[int, str]:
        self.calls.append((url, body is not None))
        return self.pages.get(url, (404, "not found"))


def site(**over: tuple[int, str]) -> FakeSite:
    pages: dict[str, tuple[int, str]] = {
        "https://testcountytx-web.tylerhost.net/robots.txt": (404, ""),
        BASE + "user/disclaimer": (200, DISCLAIMER),
        BASE + "homeActions": (200, MENU),
        "https://testcountytx-web.tylerhost.net/web/action/ACTIONGROUP1S1": (200, GROUP),
    }
    for sid, types in TYPES.items():
        pages[BASE + "search/" + sid] = (200, form(sid))
        url = BASE + f"search/documentTypes/{sid}?searchText=&maxValues=1000"
        pages[url] = (200, json.dumps(types))
    pages.update(over)
    fake = FakeSite(pages)
    # The disclaimer accept is a POST to the same URL: answer it with JSON true.
    original = fake.__call__

    def call(url: str, body: bytes | None, headers: Mapping[str, str]) -> tuple[int, str]:
        if url == BASE + "user/disclaimer" and body is not None:
            fake.calls.append((url, True))
            return 200, "true"
        return original(url, body, headers)

    fake.__call__ = call  # type: ignore[method-assign]
    return fake


def run(fake: FakeSite) -> ts.Discovery:
    return ts.discover(BASE + "user/disclaimer", lambda u, b, h: fake.__call__(u, b, h))


# --- lexicon and mapping -------------------------------------------------------------


def _cfg(*codes: tuple[str, str, str, str, str, str | None, str | None]) -> dict[str, object]:
    return {
        "codes": {
            c: {"desc": d, "doc_type": t, "grantors": g, "grantees": e, "ref": r,
                "creditor_side": s}
            for c, d, t, g, e, r, s in codes
        },
        "exclude_codes": {"DC": "DEATH CERTIFICATE"},
    }  # fmt: skip


def test_lexicon_copies_one_mapping_and_neutralizes_disagreement() -> None:
    lex = ts.build_lexicon(
        [
            _cfg(("A", "DEED", "DEED", "grantor", "grantee", None, None),
                 ("M", "MECHANICS LIEN", "MECHANICS_LIEN", "debtor", "creditor", None, None),
                 ("F", "FEDERAL TAX LIEN", "TAX_LIEN_FEDERAL", "creditor", "debtor", None,
                  "us_government")),
            _cfg(("B", "Deed", "DEED", "grantor", "grantee", None, None),
                 ("M", "MECHANICS LIEN", "MECHANICS_LIEN", "other", "other", None, None),
                 ("F", "FEDERAL TAX LIEN", "TAX_LIEN_FEDERAL", "debtor", "creditor", None,
                  "us_government")),
            _cfg(("F", "FEDERAL TAX LIEN", "TAX_LIEN_FEDERAL", "creditor", "debtor", None,
                  "us_government")),
        ]
    )  # fmt: skip
    assert lex.mapped["DEED"] == ts.Spec("DEED", "grantor", "grantee")
    # Roles differ but the creditor is found by name: the most common mapping is kept.
    assert lex.mapped["FEDERAL TAX LIEN"] == ts.Spec(
        "TAX_LIEN_FEDERAL", "creditor", "debtor", None, "us_government"
    )
    assert lex.conflicting["MECHANICS LIEN"] == ts.Spec("MECHANICS_LIEN")
    assert lex.excluded == frozenset({"DEATH CERTIFICATE"})
    m = ts.map_type("M", "Mechanics  Lien", "TX", lex)
    assert (m.spec, m.how) == (ts.Spec("MECHANICS_LIEN"), "lexicon_conflict")


EMPTY = ts.Lexicon({}, {}, frozenset())


@pytest.mark.parametrize(
    ("desc", "doc_type", "ref"),
    [
        ("RELEASE OF DEED OF TRUST", "RELEASE", "releases"),
        ("CERTIFICATE OF RELEASE", "RELEASE", "releases"),
        ("REL OF JUDGEMENT", "RELEASE", "releases"),
        ("PARTIAL RELEASE OF FEDERAL TAX LIEN", "PARTIAL_RELEASE", None),
        ("PARTIAL RELEASE OF DEED OF TRUST", "PARTIAL_RELEASE", None),
        ("ASGMT JUDGEMENT", "ASSIGNMENT", "assigns"),
        ("ASSIGNMENT OF DEED OF TRUST", "ASSIGNMENT", "assigns"),
        ("MODIFICATION OF A REAL ESTATE NOTE AND LIEN", "MODIFICATION", "modifies"),
        ("AMENDMENT TO DEED OF TRUST", "MODIFICATION", "modifies"),
        ("DEED TRUST/FS/LIEN", "DEED_OF_TRUST", None),
        ("STATE OF TEXAS ABSTRACT OF JUDGMENT", "ABSTRACT_OF_JUDGMENT", None),
        ("NOTICE OF FEDERAL TAX LIEN", "TAX_LIEN_FEDERAL", None),
        ("SUB TRUSTEE DEED", "DEED", None),
        ("WARRANTY DEED W/VL", "DEED", None),
        ("APPOINTMENT OF SUBSTITUTE TRUSTEE", "SUBSTITUTE_TRUSTEE", "substitutes_trustee"),
        ("JUDGMENT, CERTIFIED COPY", "COURT_ORDER", None),
        # V0057 types, before AFFIDAVIT and DEED take them.
        ("TRANSFER ON DEATH DEED", "TRANSFER_ON_DEATH_DEED", None),
        ("BOND TO INDEMNIFY", "LIEN_RELEASE_BOND", None),
        ("AFFIDAVIT OF HOMESTEAD", "HOMESTEAD_DECLARATION", None),
        ("HOMESTEAD AFFIDAVIT/DECLARATION/DESIGNATION", "HOMESTEAD_DECLARATION", None),
        ("AFFIDAVIT OF AFFIXATION", "AFFIDAVIT_OF_AFFIXATION", None),
        ("DECLARATION OF RESTRICTIVE COVENANTS", "RESTRICTIVE_COVENANT", None),
        ("DEED RESTRICTIONS", "RESTRICTIVE_COVENANT", None),
        # ... and not what only acts on one or mentions one.
        ("REVOCATION OF TRANSFER ON DEATH DEED", "OTHER", None),
        ("NON-HOMESTEAD AFFIDAVIT", "OTHER", None),
        ("AFFIDAVIT OF NON-HOMESTEAD", "AFFIDAVIT", None),
        ("WAIVER OF RESTRICTIVE COVENANTS", "OTHER", None),
        ("CANCELLATION OF RESTRICTIONS", "OTHER", None),
        ("AMENDED RESTRICTIONS", "OTHER", None),
        ("AMENDED NOTICE OF DEFAULT", "NOTICE_OF_DEFAULT", None),
        ("NOTICE TRUSTEES SALE-RERECORD", "NOTICE_OF_SALE", None),
        ("REQUEST FOR NOTICE OF DEFAULT", "OTHER", None),
        ("CANCELLATION NOTICE OF DEFAULT", "OTHER", None),
        # Precision: a release or assignment of something that is not a security stays OTHER.
        ("RELEASE OF OPTION", "OTHER", None),
        ("RELEASE OF EASEMENT/RIGHT OF WAY", "OTHER", None),
        ("ASSIGNMENT OF ROYALTY INTEREST", "OTHER", None),
        ("ASSIGNMENT AND BILL OF SALE", "OTHER", None),
        ("EASEMENT RELEASE", "OTHER", None),
        ("CEMETERY DEED", "OTHER", None),
        ("NOTICE OF ERROR IN FILING FEDERAL TAX LIEN", "OTHER", None),
    ],
)
def test_rules_map_named_instruments_only(desc: str, doc_type: str, ref: str | None) -> None:
    m = ts.map_type("X", desc, "TX", EMPTY)
    assert m.spec is not None and m.spec.doc_type == doc_type and m.spec.ref == ref, m
    assert m.spec.doc_type in DOC_TYPES


@pytest.mark.parametrize(
    "desc",
    [
        "DEATH CERTIFICATE",
        "BIRTH CERTIFICATE, CERTIFIED COPY",
        "DD 214",
        "MEDICAL LIEN",
        "CERT. OF DEATH",
        "VERIFICATION OF A DEATH RECORD",
        "DEATH",
        "VETERANS",
        "REQUEST FOR DISCLOSURE OF DISCHARGE PAPERS",
        "HEALTH DIRECTIVE",
    ],
)
def test_vital_family_medical_and_military_records_are_excluded(desc: str) -> None:
    m = ts.map_type("X", desc, "TX", EMPTY)
    assert (m.spec, m.how) == (None, "excluded")


def test_death_alone_is_not_a_vital_record() -> None:
    """A transfer on death deed and an affidavit of death and heirship are land records."""
    tod = ts.map_type("TOD", "TRANSFER ON DEATH DEED", "TX", EMPTY)
    heirs = ts.map_type("AFDTD", "AFFIDAVIT OF DEATH AND HEIRSHIP", "TX", EMPTY)
    assert tod.spec is not None and heirs.spec == ts.Spec("AFFIDAVIT")
    assert ts.map_type("DC", "CERTIFICATE OF DEATH", "TX", EMPTY).how == "excluded"


def test_texas_only_mappings_are_neutralized_elsewhere() -> None:
    aj = ts.map_type("AJ", "ABSTRACT OF JUDGMENT", "ID", EMPTY)
    assert aj.spec == ts.Spec("ABSTRACT_OF_JUDGMENT") and aj.how == "rule_neutral"
    stl = ts.map_type("S", "STATE TAX LIEN", "WA", EMPTY)
    assert stl.spec == ts.Spec("TAX_LIEN_STATE") and stl.spec.creditor_side is None
    fed = ts.map_type("F", "FEDERAL TAX LIEN", "WA", EMPTY)
    assert fed.spec is not None and fed.spec.creditor_side == "us_government"
    assert ts.map_type("AJ", "ABSTRACT OF JUDGMENT", "TX", EMPTY).spec == ts.Spec(
        "ABSTRACT_OF_JUDGMENT", "creditor", "debtor"
    )


def test_reviewed_configs_build_a_lexicon() -> None:
    lex = ts.load_lexicon()
    assert lex.mapped["ABSTRACT OF JUDGMENT"].doc_type == "ABSTRACT_OF_JUDGMENT"
    assert all(s.doc_type in DOC_TYPES for s in lex.mapped.values())
    # Texas only: a draft elsewhere, its roles neutralized, would turn the Texas mapping of the
    # same description into a conflict.
    assert lex.mapped["ABSTRACT OF JUDGMENT"] == ts.Spec(
        "ABSTRACT_OF_JUDGMENT", "creditor", "debtor"
    )


@pytest.mark.parametrize(
    ("desc", "doc_type", "roles"),
    [
        ("TRUST DEED", "DEED_OF_TRUST", ("borrower", "lender")),
        ("DEED OF TRUST/SECURITY AGREEMENT/ASSIGNMENT OF RENTS & LEASES", "DEED_OF_TRUST",
         ("borrower", "lender")),
        ("MORTGAGE, REAL ESTATE", "MORTGAGE", ("borrower", "lender")),
        ("FULL RECONVEYANCE", "RELEASE", ("lender", "borrower")),
        ("SUBSTITUTION TRUSTEE/FULL RECONVEYANCE", "RELEASE", ("lender", "borrower")),
        ("MORTGAGE DISCHARGE", "RELEASE", ("lender", "borrower")),
        ("SUBSTITUTION TRUSTEE/PARTIAL RECONVEYANCE", "PARTIAL_RELEASE", ("lender", "borrower")),
        ("DEED OF TR PART. REL.", "PARTIAL_RELEASE", ("lender", "borrower")),
        ("ASSIGNMENT OF TRUST DEED AND NOTE", "ASSIGNMENT", ("assignor", "assignee")),
        ("APPOINTMENT TRUSTEE", "SUBSTITUTE_TRUSTEE", ("lender", "trustee")),
        ("MODIFY DEED OF TRUST", "MODIFICATION", ("borrower", "lender")),
        ("STATUTORY WARRANTY DEED", "DEED", ("grantor", "grantee")),
        ("STATUTORY WARRANTY FULFILLMENT DEED", "DEED", ("grantor", "grantee")),
        ("DEED, QUIT-CLAIM", "DEED", ("grantor", "grantee")),
        ("TREASURER'S DEED", "DEED", ("grantor", "grantee")),
        ("BENEFICIARY DEED", "TRANSFER_ON_DEATH_DEED", ("grantor", "grantee")),
        ("REAL ESTATE CONTRACT", "LAND_CONTRACT", ("grantor", "grantee")),
        ("IRS FEDERAL TAX LIEN", "TAX_LIEN_FEDERAL", ("creditor", "debtor")),
        ("WITHDRAWAL OF IRS LIEN", "RELEASE", ("creditor", "debtor")),
        # Directions sampled only in Texas, or none at all: neutral.
        ("SATISFACTION OF JUDGEMENT", "RELEASE", ("other", "other")),
        ("JUDGMENT, PARTIAL RELEASE OF", "PARTIAL_RELEASE", ("other", "other")),
        ("TRANSCRIPT OF JUDGMENT", "ABSTRACT_OF_JUDGMENT", ("other", "other")),
        ("LIEN, STATE TAX", "TAX_LIEN_STATE", ("other", "other")),
        ("SUPPORT ENFORCEMENT LIEN", "STATUTORY_LIEN", ("other", "other")),
        ("RELEASE EMPLOYMENT SECURITY LIEN", "RELEASE", ("other", "other")),
        ("WRIT OF EXECUTION", "EXECUTION", ("other", "other")),
        ("SHERIFF'S LEVY", "EXECUTION", ("other", "other")),
        ("NOTICE LIS PENDENS", "LIS_PENDENS", ("other", "other")),
        ("NTC. OF TRUSTEE'S SALE", "NOTICE_OF_SALE", ("other", "other")),
        # Michigan's short names.
        ("DIS MTG", "RELEASE", ("lender", "borrower")),
        ("MTG MOD AGR", "MODIFICATION", ("borrower", "lender")),
        ("WARRANTY D", "DEED", ("grantor", "grantee")),
        ("MEM LAND CO", "LAND_CONTRACT", ("grantor", "grantee")),
        ("JUDGE LIEN", "JUDGMENT_LIEN", ("other", "other")),
        ("MINERAL D", "OTHER", ("other", "other")),
        # Corrections, requests, revocations, groups and medical liens stay OTHER.
        ("CORRECTION FULL RECONVEYANCE", "OTHER", ("other", "other")),
        ("REQUEST FOR PARTIAL RECONVEYANCE", "OTHER", ("other", "other")),
        ("BENEFICIARY DEED REVOCATION", "OTHER", ("other", "other")),
        ("RECONVEYANCES, RELEASES & SATISFACTIONS", "OTHER", ("other", "other")),
        ("DEED OF TRUST, RE-RECORDED", "OTHER", ("other", "other")),
        ("REVOCATION OF FEDERAL TAX LIEN", "OTHER", ("other", "other")),
        ("AHCCCS LIEN", "OTHER", ("other", "other")),
        ("MINERAL DEED", "OTHER", ("other", "other")),
    ],
)  # fmt: skip
def test_rules_map_the_western_names(desc: str, doc_type: str, roles: tuple[str, str]) -> None:
    m = ts.map_type("X", desc, "WA", EMPTY)
    assert m.spec is not None, m
    assert (m.spec.doc_type, (m.spec.grantors, m.spec.grantees)) == (doc_type, roles), m


def test_outside_texas_a_direction_is_kept_only_where_a_name_or_the_text_shows_it() -> None:
    # A judgment release: creditor/debtor in Texas, neutral elsewhere.
    assert ts.map_type("R", "RELEASE OF JUDGMENT", "TX", EMPTY).spec == ts.Spec(
        "RELEASE", "creditor", "debtor", "releases"
    )
    rj = ts.map_type("R", "RELEASE OF JUDGMENT", "ID", EMPTY)
    assert rj.spec == ts.Spec("RELEASE", "other", "other", "releases") and rj.how == "rule_neutral"
    # A release that does not name a mortgage or deed of trust: neutral, so it never closes the
    # owner's mortgage by name; one that names it keeps lender/borrower.
    lex = ts.build_lexicon([_cfg(("RL", "RELEASE OF LIEN", "RELEASE", "lender", "borrower",
                                  "releases", None))])  # fmt: skip
    assert ts.map_type("RL", "RELEASE OF LIEN", "TX", lex).spec == ts.Spec(
        "RELEASE", "lender", "borrower", "releases"
    )
    rl = ts.map_type("RL", "RELEASE OF LIEN", "MI", lex)
    assert rl.spec == ts.Spec("RELEASE", "other", "other", "releases")
    assert rl.how == "lexicon_neutral"
    rm = ts.map_type("RM", "RELEASE OF MORTGAGE", "MI", EMPTY).spec
    assert rm is not None and (rm.grantors, rm.grantees) == ("lender", "borrower")
    # A government found by name keeps its direction anywhere.
    fed = ts.map_type("F", "FEDERAL TAX LIEN REL.", "AZ", EMPTY).spec
    assert fed == ts.Spec("RELEASE", "creditor", "debtor", "releases", "us_government")


# --- discovery -----------------------------------------------------------------------


def test_discover_reads_the_site_and_picks_the_broadest_search() -> None:
    fake = site()
    found = run(fake)
    assert found.robots_status == 404 and found.disclaimer.startswith("The Test County Clerk")
    assert "I Accept" not in found.disclaimer and "var x" not in found.disclaimer
    assert [f.search_id for f in found.forms] == ["DOCSEARCH9S1", "DOCSEARCH144S1"]
    assert found.choose(None).search_id == "DOCSEARCH144S1"
    assert found.choose("DOCSEARCH9S1").search_id == "DOCSEARCH9S1"
    # The marriage group is never opened; the disclaimer is accepted before the menu.
    urls = [u for u, _ in fake.calls]
    assert not any("ACTIONGROUP2S1" in u for u in urls)
    assert urls.index(BASE + "user/disclaimer") < urls.index(BASE + "homeActions")


@pytest.mark.parametrize(
    ("over", "message"),
    [
        ({"https://testcountytx-web.tylerhost.net/robots.txt": (200, "User-agent: ClaudeBot\n")},
         "names Claude"),
        ({"https://testcountytx-web.tylerhost.net/robots.txt": (200, "User-agent: *\nDisallow: /")},
         "disallows"),
        ({BASE + "user/disclaimer": (200, DISCLAIMER.replace("public service.",
          "public service. Automated access and scraping are prohibited."))}, "disclaimer names"),
        ({BASE + "user/disclaimer": (503, "down")}, "HTTP 503"),
    ],
)  # fmt: skip
def test_discover_refuses_robots_terms_and_errors(
    over: dict[str, tuple[int, str]], message: str
) -> None:
    with pytest.raises(ts.Refused, match=message):
        run(site(**over))


def test_a_captcha_on_the_disclaimer_is_never_attempted() -> None:
    page = DISCLAIMER.replace("<body>", '<body><div class="g-recaptcha" data-sitekey="k"></div>')
    fake = site(**{BASE + "user/disclaimer": (200, page)})
    with pytest.raises(CaptchaRequired):
        run(fake)
    assert not any(post for _, post in fake.calls)


def test_a_search_linked_from_the_menu_itself_is_read() -> None:
    # Lancaster PA: no groups, the one search linked straight from the menu; a marriage search
    # linked the same way is left out by its heading.
    menu = ('<a href="/web/search/DOCSEARCH144S1">Search</a>'
            '<a href="/web/search/DOCSEARCH7S1">Marriage Licenses</a>')  # fmt: skip
    marriage = form("DOCSEARCH7S1").replace("<h1>", "<h1>Marriage License ")
    fake = site(
        **{BASE + "homeActions": (200, menu), BASE + "search/DOCSEARCH7S1": (200, marriage)}
    )
    found = run(fake)
    assert [f.search_id for f in found.forms] == ["DOCSEARCH144S1"]
    assert found.choose(None).search_id == "DOCSEARCH144S1"


def test_a_site_without_a_records_search_is_refused() -> None:
    found = run(site(**{BASE + "homeActions": (200, "")}))
    with pytest.raises(ts.Refused, match="no records search"):
        found.choose(None)


# --- the draft -----------------------------------------------------------------------


def _draft(state: str = "TX", terms_read: bool = True) -> str:
    found = run(site())
    chosen = found.choose(None)
    mapped = ts.map_types(chosen.types, state, ts.load_lexicon())
    return ts.render(
        found, chosen, mapped, state=state, county="Test", fips="48999",
        checked_on=date(2026, 12, 15), terms_read=terms_read,
    )  # fmt: skip


def test_the_draft_loads_as_an_adapter_config(tmp_path: Path) -> None:
    text = _draft()
    path = tmp_path / "tx.test.recorder_index.yaml"
    path.write_text(text)
    cfg = load_config(path)
    assert cfg.base_url == BASE and cfg.search_id == "DOCSEARCH144S1"
    assert cfg.date_field == "RecordingDateID" and cfg.first_day == date(2016, 12, 11)
    assert cfg.codes["AJ"].doc_type == "ABSTRACT_OF_JUDGMENT"
    assert cfg.codes["FTL"].creditor_side == "us_government"
    assert cfg.codes["ZZ"].doc_type == "OTHER"
    assert cfg.excluded == {"DC": "DEATH CERTIFICATE"}
    raw = yaml.safe_load(text)
    assert "read in full 2026-12-15" in raw["terms"]["summary"]
    assert "robots.txt is 404" in raw["terms"]["summary"]
    assert "owner allowed search-form postbacks" in raw["terms"]["owner_decision"]
    assert "TODO(Brandon): confirm every mapping" in text


def test_a_heading_with_a_colon_still_drafts_valid_yaml() -> None:
    # Calaveras CA's search heading carries the office's phone ("... Phone: (209)...").
    heading = "Test County Clerk-Recorder Phone: (000)000-0000 Fax: (000)000-0001 "
    page = form("DOCSEARCH144S1").replace("<h1>", "<h1>" + heading)
    found = run(site(**{BASE + "search/DOCSEARCH144S1": (200, page)}))
    chosen = found.choose(None)
    mapped = ts.map_types(chosen.types, "CA", ts.load_lexicon())
    text = ts.render(
        found, chosen, mapped, state="CA", county="Test", fips="06999",
        checked_on=date(2026, 12, 23), terms_read=True,
    )  # fmt: skip
    assert "Phone: (000)000-0000" in yaml.safe_load(text)["name"]


def test_an_unread_disclaimer_is_marked_and_other_states_get_a_todo() -> None:
    assert "NOT READ" in yaml.safe_load(_draft(terms_read=False))["terms"]["summary"]
    text = _draft(state="ID")
    assert "#  - ID: which recorded documents are judgment liens" in text
    assert "creditor_side: texas_state" not in text


def test_slug_and_base() -> None:
    assert ts.slug("Palo Pinto County") == "palo_pinto" and ts.slug("Ector") == "ector"
    assert ts.base_of("https://x-web.tylerhost.net/bonnevilleweb/search/X") == (
        "https://x-web.tylerhost.net/bonnevilleweb/"
    )
    with pytest.raises(ts.Refused):
        ts.base_of("http://x/web/")


def test_write_needs_the_disclaimer_read(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(ts, "session_fetch", lambda: site().__call__)
    monkeypatch.setattr(ts, "RECORDERS_DIR", tmp_path)
    argv = ["--state", "TX", "--county", "Test", "--fips", "48999", "--url", BASE, "--write"]
    assert ts.main(argv) == 2 and "needs --read-terms" in capsys.readouterr().err
    assert ts.main([*argv, "--read-terms"]) == 0
    assert (tmp_path / "tx.test.recorder_index.yaml").exists()
    assert ts.main([*argv, "--read-terms"]) == 2  # never overwrites
    assert ts.main(argv[:-1]) == 0 and "platform: tyler_selfservice" in capsys.readouterr().out


def test_an_html_answer_for_the_type_list_is_asked_once_more() -> None:
    fake = site()
    url = BASE + "search/documentTypes/DOCSEARCH144S1?searchText=&maxValues=1000"
    answers = iter([(200, "<html>not json</html>"), (200, json.dumps(TYPES["DOCSEARCH144S1"]))])
    inner = fake.__call__

    def flaky(u: str, b: bytes | None, h: Mapping[str, str]) -> tuple[int, str]:
        return next(answers) if u == url else inner(u, b, h)

    found = ts.discover(BASE, flaky)
    assert len(found.choose(None).types) == len(TYPES["DOCSEARCH144S1"])
    never = ts.discover(BASE, lambda u, b, h: (200, "[]") if u == url else inner(u, b, h))
    assert never.choose(None).search_id == "DOCSEARCH9S1"
