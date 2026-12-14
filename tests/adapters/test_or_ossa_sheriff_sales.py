"""Oregon State Sheriffs' Association notices (oregonsheriffssales.org, WordPress REST): the
wp_listings parser, the case caption read into a creditor and debtors (cut_at as a list),
the county term mapped to its FIPS, and the hold while the owner rules on the site's 'All
Rights Reserved' footer: it refuses to plan, health makes no request, no refresh schedule,
no match run."""

from __future__ import annotations

import json
from datetime import UTC, date, datetime
from pathlib import Path

import duckdb
import pytest

from equity import refresh
from equity.adapters.base import Fetched, FetchRequest
from equity.adapters.liens import LienConfigError, lien_adapter_for, load_lien_config
from equity.adapters.registry import by_source_id
from equity.adapters.sale_listings import PARSERS, wp_listings
from equity.matching.resolve import STATES, debt_kinds

from ..test_adapter_contract import ADAPTER_FIXTURES, check_contract
from .test_sale_listings import _cfg, _client

SID = "or.ossa.sheriff_sales"
URL = "https://oregonsheriffssales.org/wp-json/wp/v2/property-listing?per_page=100"
CONFIG = Path(__file__).parents[2] / "config" / "liens" / f"{SID}.yaml"
POSTS = [
    {"id": 11001, "date": "2026-12-10T09:15:00", "modified": "2026-12-10T09:15:00",
     "slug": "testowner-bank-v-testowner", "status": "publish", "type": "property-listing",
     "link": "https://oregonsheriffssales.org/property-listing/testowner-bank-v-testowner/",
     "title": {"rendered": "TESTOWNER BANK NA, Plaintiff, vs. TESTOWNER ANN ROE; TESTOWNER ZED "
                           "LLC, an Oregon limited liability company; OCCUPANTS OF THE PROPERTY, "
                           "Defendants."},
     "county": [12], "property_types": [3],
     "class_list": ["post-11001", "property-listing", "type-property-listing", "status-publish",
                    "hentry", "county-hood-river",
                    "property_types-28-day-real-property-notice-sheriffs-sale"]},
    {"id": 11002, "date": "2026-11-30T14:02:11", "modified": "2026-12-01T08:00:00",
     "slug": "testowner-cu-v-testowner", "status": "publish", "type": "property-listing",
     "link": "https://oregonsheriffssales.org/property-listing/testowner-cu-v-testowner/",
     "title": {"rendered": "TESTOWNER CREDIT UNION, Plaintiff, v. TESTOWNER BOB ROE, "
                           "Defendant."},
     "county": [20], "property_types": [4],
     "class_list": {"0": "post-11002", "1": "property-listing", "7": "county-multnomah",
                    "8": "property_types-sheriffs-sale-personal-property"}},
    {"id": 11003, "date": "2026-11-20T10:00:00", "modified": "2026-11-20T10:00:00",
     "slug": "testowner-trust", "link": "https://oregonsheriffssales.org/property-listing/x/",
     "title": {"rendered": "<em>TESTOWNER O&#8217;ROE TRUST</em>, Plaintiff, vs. TESTOWNER CAL "
                           "ROE, TESTOWNER DEE ROE, Defendants."},
     "county": [30], "property_types": [3],
     "class_list": ["post-11003", "county-washington",
                    "property_types-28-day-real-property-notice-sheriffs-sale"]},
]  # fmt: skip


def test_wp_listings_reads_posts_titles_and_taxonomy_terms() -> None:
    assert PARSERS["wp_listings"] is wp_listings
    rows = wp_listings(json.dumps(POSTS).encode())
    assert [(r["id"], r["posted"], r["modified"], r["county"], r["property_types"])
            for r in rows] == [
        ("11001", "2026-12-10", "2026-12-10", "Hood River",
         "28 Day Real Property Notice Sheriffs Sale"),
        ("11002", "2026-11-30", "2026-12-01", "Multnomah", "Sheriffs Sale Personal Property"),
        ("11003", "2026-11-20", "2026-11-20", "Washington",
         "28 Day Real Property Notice Sheriffs Sale"),
    ]  # fmt: skip
    # only taxonomies the post lists term ids for: not 'status-publish', 'type-...', 'post-...'
    assert not {"status", "type", "post", "hentry"} & set(rows[0])
    assert rows[2]["title"] == "TESTOWNER O\u2019ROE TRUST, Plaintiff, vs. TESTOWNER CAL ROE, " \
        "TESTOWNER DEE ROE, Defendants."  # fmt: skip
    assert rows[0]["slug"] == "testowner-bank-v-testowner" and rows[0]["link"].startswith("https")
    assert wp_listings(b'{"code": "rest_post_invalid_page_number"}') == []


def test_captions_become_a_creditor_and_debtors_in_the_posts_county() -> None:
    a = by_source_id(SID)(client=_client({URL: json.dumps(POSTS).encode()}))
    fetched = a.fetch(FetchRequest({"site": "all"}))  # fetching is not held: tests, fixtures
    out = list(a.normalize(fetched))
    inst = {r.row["instrument_number"]: r.row for r in out if r.table == "instrument"}
    assert {k: (v["recorded_on"], v["jurisdiction"], v["doc_type"], v["doc_type_raw"])
            for k, v in inst.items()} == {
        "11001": (date(2026, 12, 10), "41027", "EXECUTION",
                  "28 Day Real Property Notice Sheriffs Sale"),
        "11002": (date(2026, 11, 30), "41051", "EXECUTION", "Sheriffs Sale Personal Property"),
        "11003": (date(2026, 11, 20), "41067", "EXECUTION",
                  "28 Day Real Property Notice Sheriffs Sale"),
    }  # fmt: skip
    names = {r.row["party_id"]: r.row["raw_name"] for r in out if r.table == "party"}
    by_inst: dict[str, list[tuple[str, str]]] = {}
    uid_to_num = {v["instrument_uid"]: k for k, v in inst.items()}
    for r in out:
        if r.table == "instrument_party":
            by_inst.setdefault(uid_to_num[r.row["instrument_uid"]], []).append(
                (r.row["role"], names[r.row["party_id"]])
            )
    assert sorted(by_inst["11001"]) == [("creditor", "TESTOWNER BANK NA"),
                                        ("debtor", "TESTOWNER ANN ROE"),
                                        ("debtor", "TESTOWNER ZED LLC")]  # fmt: skip
    assert sorted(by_inst["11002"]) == [("creditor", "TESTOWNER CREDIT UNION"),
                                        ("debtor", "TESTOWNER BOB ROE")]  # fmt: skip
    # defendants separated by commas only stay one name: no guessing where a name ends
    assert sorted(by_inst["11003"]) == [
        ("creditor", "TESTOWNER O\u2019ROE TRUST"),
        ("debtor", "TESTOWNER CAL ROE, TESTOWNER DEE ROE"),
    ]


def test_held_until_the_owner_rules_on_the_terms() -> None:
    raw = CONFIG.read_text()
    assert "terms_approved: null" in raw and "TODO(Brandon)" in raw
    assert "All Rights Reserved" in raw
    seen: list[str] = []
    a = by_source_id(SID)(client=_client({URL: b"[]"}, seen))
    assert a.held
    with pytest.raises(LienConfigError, match="terms_approved"):
        list(a.partitions())
    report = a.health()
    assert not report.ok and report.detail == "held: terms_approved not set"
    assert seen == []  # no request while held
    assert refresh.rule_for(SID, refresh.rules()) is None  # excluded from the listing rule
    assert not any(SID in run.get("debtors", []) for run in STATES.values())
    assert debt_kinds()[SID] == "foreclosure"


@pytest.mark.parametrize(("value", "held"), [(None, True), (False, True), (True, False)])
def test_terms_approved_gates_planning(tmp_path: Path, value: bool | None, held: bool) -> None:
    cls = lien_adapter_for(load_lien_config(_cfg(tmp_path, terms_approved=value)))
    assert cls().held is held
    if held:
        with pytest.raises(LienConfigError, match="owner decision pending"):
            list(cls().partitions())
    else:
        assert list(cls().partitions()) == [{"site": "delaware"}, {"site": "mccurtain"}]


def test_a_config_without_the_key_is_not_held(tmp_path: Path) -> None:
    cls = lien_adapter_for(load_lien_config(_cfg(tmp_path)))
    assert not cls().held
    assert not by_source_id("co.larimer.sheriff_sales")().held


def test_recorded_fixture_loads(empty_db: duckdb.DuckDBPyConnection) -> None:
    files = sorted((ADAPTER_FIXTURES / SID).glob("*.json"))
    check_contract(by_source_id(SID), files, empty_db)
    data = json.loads(files[0].read_text())
    assert all(r["title"].startswith("TESTOWNER") for r in data["rows"])  # captions pseudonymized
    f = Fetched(SID, "file:x", datetime(2026, 12, 10, tzinfo=UTC), 200, files[0].read_bytes(),
                "application/json")  # fmt: skip
    tables = [r.table for r in by_source_id(SID)().normalize(f)]
    assert tables.count("instrument") == 12
