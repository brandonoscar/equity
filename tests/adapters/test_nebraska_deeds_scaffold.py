"""The Nebraska Deeds Online config scaffolder: name rules, exclusions and the draft it writes.
Offline."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import UTC, date, datetime
from urllib.parse import parse_qs

import pytest
import yaml

from equity.adapters import nebraska_deeds_online as ne
from equity.adapters import nebraska_deeds_scaffold as sc
from equity.adapters.http import PoliteClient
from equity.adapters.tyler_scaffold import Lexicon, Spec
from equity.schema.enums import DOC_TYPES

EMPTY = Lexicon({}, {}, frozenset())


@pytest.mark.parametrize(
    ("name", "doc_type", "grantors", "grantees", "side"),
    [
        ("DEED OF TRUST", "DEED_OF_TRUST", "borrower", "lender", None),
        ("NEBR TRUST DEED & SEC AGMT", "DEED_OF_TRUST", "borrower", "lender", None),
        ("ACK & TRUST DEED", "DEED_OF_TRUST", "borrower", "lender", None),
        ("DISCLAIMER & DOTRUST", "DEED_OF_TRUST", "borrower", "lender", None),
        ("DEED OF TRUST/DEATH CERT", "DEED_OF_TRUST", "borrower", "lender", None),
        ("SUBORDINATE MORTGAGE", "MORTGAGE", "borrower", "lender", None),
        ("DEED RECONVEYANCE", "RELEASE", "lender", "borrower", None),
        ("TRUSTEES DEED OF RECONVEYANCE", "RELEASE", "lender", "borrower", None),
        ("PART TR DEED OF REC", "PARTIAL_RELEASE", "lender", "borrower", None),
        ("RELEASE OF MORTGAGE", "RELEASE", "lender", "borrower", None),
        ("ASSIGNMENT OF DEED OF TRUST", "ASSIGNMENT", "assignor", "assignee", None),
        ("DEED OF TR MODIFICAT", "MODIFICATION", "borrower", "lender", None),
        ("FEDERAL TAX LIEN", "TAX_LIEN_FEDERAL", "other", "other", "us_government"),
        ("FED TAX LIEN NOTICE", "TAX_LIEN_FEDERAL", "other", "other", "us_government"),
        ("FEDERAL TAX RELEASE", "RELEASE", "other", "other", "us_government"),
        ("FED TAX PT DISCHARGE", "PARTIAL_RELEASE", "other", "other", "us_government"),
        ("FED TAX SUBORDINATIO", "SUBORDINATION", "other", "other", "us_government"),
        ("ST TAX LIEN-NOTICE", "TAX_LIEN_STATE", "other", "other", "nebraska_state"),
        ("STATE TAX LIEN TERM", "RELEASE", "other", "other", "nebraska_state"),
        ("STATE TERMINATION", "RELEASE", "other", "other", "nebraska_state"),
        ("CERT LIEN DEPT LABOR", "STATUTORY_LIEN", "other", "other", "nebraska_state"),
        ("CONST LIEN", "MECHANICS_LIEN", "other", "other", None),
        ("MECH LIEN PART REL", "PARTIAL_RELEASE", "other", "other", None),
        ("SATISFACT CONST LIEN", "RELEASE", "other", "other", None),
        ("ABSTRACT OF JUDGEMEN", "ABSTRACT_OF_JUDGMENT", "other", "other", None),
        ("TERM ABST OF JUDGEME", "RELEASE", "other", "other", None),
        ("CERTIFI COPY JUDGMT", "COURT_ORDER", "other", "other", None),
        ("NOTICE OF LIS PENDENS", "LIS_PENDENS", "other", "other", None),
        ("CANCEL NOT OF LIS PENDENS", "RELEASE", "other", "other", None),
        ("TRANSFER ON DEATH DEED", "TRANSFER_ON_DEATH_DEED", "grantor", "grantee", None),
        ("TREASURERS TAX DEED", "DEED", "grantor", "grantee", None),
        ("PERS REP DEED", "DEED", "grantor", "grantee", None),
        ("CORP JT WARRANTY DEED", "DEED", "grantor", "grantee", None),
        ("CONSERVATORS DEED", "DEED", "grantor", "grantee", None),
        ("GUARDIAN & CONSERVATOR DEED", "DEED", "grantor", "grantee", None),
        ("WARRANTY DEED & DEATH CERT", "DEED", "grantor", "grantee", None),
        ("- PRIOR - WARRANTY DEED", "DEED", "grantor", "grantee", None),
        ("MEMORANDUM OF LAND CONTRACT", "LAND_CONTRACT", "grantor", "grantee", None),
        # V0057 types (tyler_scaffold.V0057_RULES).
        ("REVOCABLE TRANSFER ON DEATH DE", "TRANSFER_ON_DEATH_DEED", "grantor", "grantee", None),
        ("CORRECTIVE TRANSFER ON DEATH", "TRANSFER_ON_DEATH_DEED", "grantor", "grantee", None),
        ("MECHANICS LIEN RELEASE BOND", "LIEN_RELEASE_BOND", "other", "other", None),
        ("HOMESTEAD DESIGNATE", "HOMESTEAD_DECLARATION", "other", "other", None),
        ("MOBILE HOME AFF OF AFFIXATION", "AFFIDAVIT_OF_AFFIXATION", "other", "other", None),
        ("PROTECTIVE COVENANTS", "RESTRICTIVE_COVENANT", "other", "other", None),
        ("DEED RESTRICTION", "RESTRICTIVE_COVENANT", "other", "other", None),
        # Names that do not say what they are stay OTHER.
        ("REV OF TRANSFER ON DEATH DEED", "OTHER", "other", "other", None),
        ("TERMINATION OF COVENANTS", "OTHER", "other", "other", None),
        ("RESTRICTIVE COVENANTS REVO", "OTHER", "other", "other", None),
        ("COVENANT NOT TO COMPETE", "OTHER", "other", "other", None),
        ("LIEN", "OTHER", "other", "other", None),
        ("REVOCATION FEDERAL TAX LIEN", "OTHER", "other", "other", None),
        ("STATE TAX LIEN CONT", "OTHER", "other", "other", None),
        ("AMENDED CONSTRUCTION LIEN", "OTHER", "other", "other", None),
        ("PART TRUSTEES DEED", "OTHER", "other", "other", None),
        ("REVOCATION OF DEATH TRANSFER", "OTHER", "other", "other", None),
        ("EASEMENT CONSERV", "OTHER", "other", "other", None),
        ("ADOPTION OF REST. COV.", "OTHER", "other", "other", None),
    ],
)
def test_names_map_to_what_they_say(
    name: str, doc_type: str, grantors: str, grantees: str, side: str | None
) -> None:
    m = sc.map_type("X", name, EMPTY)
    assert m.spec == Spec(doc_type, grantors, grantees, None, side), m
    assert doc_type in DOC_TYPES


@pytest.mark.parametrize(
    "name",
    ["DEATH CERTIFICATE", "DEATH CERTIFICATE DEED", "DEATH CERT. - TODD", "LETTERS OF CONSERV",
     "LETTERS OF GUARDIANSHIP", "DIVORCE DECREE", "CERTIFICATE OF MARRIAGE",
     "MILITARY DISCHARGES", "BIRTH CERTIFICATE", "AFFIDAVIT W/DEATH CERT"],
)  # fmt: skip
def test_vital_family_and_military_records_are_excluded(name: str) -> None:
    assert sc.map_type("X", name, EMPTY) == sc.Mapped("X", name, None, "excluded")


def test_texas_lexicon_entries_are_neutral_in_nebraska() -> None:
    lex = Lexicon(
        {"CHILD SUPPORT LIEN": Spec("STATUTORY_LIEN", "creditor", "debtor", None,
                                    "attorney_general"),
         "RELEASE": Spec("RELEASE", "lender", "borrower", "releases"),
         "MARRIAGE LICENSE": Spec("OTHER")},
        {}, frozenset({"BRAND REGISTRATION"}),
    )  # fmt: skip
    child = sc.map_type("CSL", "CHILD SUPPORT LIEN", lex)
    assert child == sc.Mapped("CSL", "CHILD SUPPORT LIEN", Spec("STATUTORY_LIEN"),
                              "lexicon_neutral")  # fmt: skip
    # The ref is dropped: this index never cites the instrument a release acts on.
    assert sc.map_type("R", "RELEASE", lex).spec == Spec("RELEASE", "lender", "borrower")
    # A name only the Tyler lexicon excludes is kept, as OTHER.
    assert sc.map_type("B", "BRAND REGISTRATION", lex) == sc.Mapped(
        "B", "BRAND REGISTRATION", Spec("OTHER"), "default"
    )
    assert [
        m.code
        for m in sc.map_types(
            [{"name": "B", "value": "DEED"}, {"name": "A", "value": "LIEN"}], EMPTY
        )
    ] == ["A", "B", "DC", "DEATH"]


def test_hidden_death_certificate_codes_are_excluded_in_every_draft() -> None:
    # The drop-down leaves DC and DEATH out in some counties; date searches return them.
    mapped = sc.map_types([{"name": "WD", "value": "WARRANTY DEED"}], EMPTY)
    hidden = [m for m in mapped if m.how == "hidden"]
    assert [(m.code, m.spec) for m in hidden] == [("DC", None), ("DEATH", None)]
    # A county that lists one keeps its own name for it and is not counted as hidden.
    listed = sc.map_types([{"name": "DC", "value": "DEATH CERTIFICATES"}], EMPTY)
    assert [(m.code, m.name, m.how) for m in listed] == [
        ("DC", "DEATH CERTIFICATES", "excluded"),
        ("DEATH", "DEATH CERTIFICATE", "hidden"),
    ]
    text = sc.render("Box Butte", 65, "31013", mapped, checked_on=date(2026, 12, 15),
                     robots_status=404)  # fmt: skip
    assert "type list (1 types)" in text and "hidden 2" in text
    assert '"DC": "DEATH CERTIFICATE"  # hidden: not in the type list' in text


def test_render_writes_a_config_the_adapter_loads() -> None:
    types = [
        {"name": "DOT", "value": "DEED OF TRUST"},
        {"name": "FTL", "value": "FED TAX LIEN"},
        {"name": "DC", "value": "DEATH CERTIFICATE"},
        {"name": "X", "value": "WIDGET"},
    ]
    text = sc.render("Box Butte", 65, "31013", sc.map_types(types, EMPTY),
                     checked_on=date(2026, 12, 15), robots_status=404)  # fmt: skip
    d = yaml.safe_load(text)
    assert d["source_id"] == "ne.box_butte.recorder_index" and d["platform"] == ne.PLATFORM
    assert d["first_day"] == date(2016, 12, 11) and d["county_id"] == 65
    assert d["exclude_codes"] == {"DC": "DEATH CERTIFICATE", "DEATH": "DEATH CERTIFICATE"}
    assert d["codes"]["FTL"]["creditor_side"] == "us_government"
    assert "TODO(Brandon): confirm every mapping" in text and "robots.txt is 404" in text
    cfg = ne.load_config(d)
    assert cfg.codes["DOT"].name == "DEED OF TRUST" and cfg.county_fips == "31013"
    assert "allows the search" in sc.render(
        "Box Butte", 65, "31013", [], checked_on=date(2026, 12, 15), robots_status=200
    )


def test_check_robots() -> None:
    sc.check_robots(404, "")
    sc.check_robots(200, "User-agent: *\nDisallow: /admin/\n")
    with pytest.raises(sc.Refused, match="names Claude"):
        sc.check_robots(200, "User-agent: ClaudeBot\nDisallow: /\n")
    with pytest.raises(sc.Refused, match=r"disallows search\.aspx"):
        sc.check_robots(200, "User-agent: *\nDisallow: /search.aspx\n")


def test_county_types_reads_the_type_drop_down() -> None:
    hidden = '<input type="hidden" name="__VIEWSTATE" id="__VIEWSTATE" value="s" />'
    form = f'<form name="form1" method="post" action="./search.aspx?county=8" id="form1">{hidden}'
    pages = {
        "btnAdvanced1": form + '<select name="cmbMonth1"></select><input name="chkTaxLien" />',
        "rdoInstrumentType": form + '<select name="cmbType1" id="cmbType1"><option value="">'
        '</option><option value="DOT">DEED OF TRUST</option></select>',
    }  # fmt: skip

    def get(url: str, headers: Mapping[str, str], timeout: float) -> tuple[int, bytes, str]:
        return (404, b"", "text/html") if url.endswith("robots.txt") else (200, form.encode(), "")

    def post(
        url: str, headers: Mapping[str, str], body: bytes, timeout: float
    ) -> tuple[int, bytes, str]:
        target = parse_qs(body.decode())["__EVENTTARGET"][0]
        return 200, pages[target].encode(), "text/html"

    at = datetime(2026, 12, 15, tzinfo=UTC)
    client = PoliteClient(min_interval_s=0, retries=0, transport=get, post_transport=post,
                          sleep=lambda _s: None, now=lambda: at)  # fmt: skip
    assert sc.county_types(client, "Hall", 8) == [{"name": "DOT", "value": "DEED OF TRUST"}]
