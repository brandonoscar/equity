"""CourtListener docket bulk file: the national history of named bankruptcy debtors. Offline."""

from __future__ import annotations

import bz2
import json
from collections import Counter
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import pytest

from equity.adapters.base import Fetched, FetchRequest
from equity.adapters.federal.courtlistener_bankruptcy import (
    COLUMNS,
    CourtListenerBankruptcyDockets,
    bk_case,
    debtor_caption,
    load_config,
)
from equity.adapters.http import Response
from equity.adapters.registry import by_source_id
from equity.adapters.rows import canonical_json
from tests.adapters.test_us_courtlistener_dockets import BUCKET, DOCKETS_OBJECT, FakeS3
from tests.adapters.test_us_courtlistener_dockets import csv_text as dockets_csv
from tests.adapters.test_us_courtlistener_dockets import row as dockets_row

AT = datetime(2026, 12, 1, tzinfo=UTC)
FIX = Path(__file__).parents[1] / "fixtures" / "adapters" / "us.courtlistener.bankruptcy_dockets"


def row(**kw: str) -> dict[str, str]:
    base = {"id": "100", "court_id": "mdb", "docket_number": "25-21909",
            "case_name": "TESTOWNER Ann Lee", "case_name_full": "",
            "date_filed": "2025-12-19", "date_terminated": ""}  # fmt: skip
    base.update(kw)
    return base


def norm(rows: list[dict[str, str]]) -> list[tuple[str, dict[str, Any]]]:
    body = canonical_json({"key": DOCKETS_OBJECT, "year": 2025, "shard": 0, "rows": rows})
    f = Fetched(CourtListenerBankruptcyDockets.source_id, BUCKET + DOCKETS_OBJECT, AT, 200,
                body, "")  # fmt: skip
    return [(r.table, dict(r.row)) for r in CourtListenerBankruptcyDockets().normalize(f)]


def of(rows: list[tuple[str, dict[str, Any]]], table: str) -> list[dict[str, Any]]:
    return [r for t, r in rows if t == table]


def test_helpers() -> None:
    cfg = load_config()
    assert debtor_caption(row(case_name="In re: TESTOWNER A")) == "TESTOWNER A"
    assert debtor_caption(row(case_name="In the Matter of TESTOWNER B")) == "TESTOWNER B"
    assert debtor_caption(row(case_name=" ", case_name_full="TESTOWNER  C")) == "TESTOWNER C"
    assert debtor_caption(row(case_name="")) == ""
    case = bk_case(row(), cfg)
    assert case is not None and case.case_uid == "mdb:0:25-bk-21909"  # the RSS adapter's uid
    assert 0 <= case.shard(8) < 8 and case.shard(1) == 0
    typed = bk_case(row(court_id="areb", docket_number="4:26-bk-10866"), cfg)
    assert typed is not None and typed.case_uid == "areb:4:26-bk-10866"
    dashed = bk_case(row(court_id="nyeb", docket_number="1-26-40528"), cfg)
    assert dashed is not None and dashed.case_uid == "nyeb:1:26-bk-40528"
    # CourtListener ids that differ from PACER's: arb is D. Arizona, nebraskab D. Nebraska.
    az = bk_case(row(court_id="arb", docket_number="2:25-bk-12320"), cfg)
    assert az is not None and az.court == "azb"
    ne = bk_case(row(court_id="nebraskab", docket_number="26-40707"), cfg)
    assert ne is not None and ne.case_uid == "neb:0:26-bk-40707"
    assert bk_case(row(court_id="neb"), cfg) is None  # Nebraska Supreme Court
    assert bk_case(row(court_id="ttab"), cfg) is None
    assert bk_case(row(docket_number="2:25-ap-07047"), cfg) is None  # adversary proceeding
    assert bk_case(row(case_name="TESTOWNER A v. TESTOWNER B"), cfg) is None  # untyped AP
    assert bk_case(row(docket_number="2:16-mp-02000"), cfg) is None
    assert bk_case(row(docket_number="68-RLM-7"), cfg) is None
    assert bk_case(row(docket_number=""), cfg) is None


def test_normalize_one_case_per_docket_and_a_debtor_per_name() -> None:
    got = norm([row(case_name="TESTOWNER Ann Lee and TESTOWNER Bo Lee")])
    case = of(got, "court_case")[0]
    assert case == {**case, "case_uid": "mdb:0:25-bk-21909", "court_id": "mdb",
                    "case_number_raw": "25-21909", "case_number_norm": "0:25-bk-21909",
                    "case_type": "bk", "nature_of_suit": None, "filed_on": date(2025, 12, 19),
                    "closed_on": None, "status": None, "jurisdiction": "mdb",
                    "record_key": "100"}  # fmt: skip
    names = {p["party_id"]: p["raw_name"] for p in of(got, "party")}
    assert sorted(names.values()) == ["TESTOWNER Ann Lee", "TESTOWNER Bo Lee"]
    assert {(cp["role"], names[cp["party_id"]]) for cp in of(got, "case_party")} == {
        ("debtor", "TESTOWNER Ann Lee"), ("debtor", "TESTOWNER Bo Lee")}  # fmt: skip
    assert {r["source_id"] for _, r in got} == {"us.courtlistener.bankruptcy_dockets"}
    org = norm([row(case_name="TESTOWNER Holdings, LLC")])
    assert of(org, "party")[0]["party_kind"] == "org"


def test_normalize_merges_copies_of_one_case_and_skips_the_rest() -> None:
    got = norm([
        row(id="1", date_filed="2025-12-20", date_terminated="2026-03-01"),
        row(id="2", docket_number="25-21909-ABC", date_filed="2025-12-19",
            date_terminated="2026-04-01", case_name="TESTOWNER Ann Lee aka TESTOWNER Ann Ray"),
        row(id="3", docket_number="25-00010", date_terminated="2026-01-05"),  # still open in 4
        row(id="4", docket_number="25-00010"),
        row(id="5", docket_number="25-00011", date_filed="2026-02-01",
            date_terminated="2026-01-01"),                                # closed before filed
        row(id="6", docket_number="25-00012", date_filed="", case_name=""),  # no names
        row(id="", docket_number="25-00013"),                               # no id: skipped
        row(id="7", docket_number="2:25-ap-07047"),                         # AP: skipped
    ])  # fmt: skip
    cases = {c["case_uid"]: c for c in of(got, "court_case")}
    assert set(cases) == {"mdb:0:25-bk-21909", "mdb:0:25-bk-00010", "mdb:0:25-bk-00011",
                          "mdb:0:25-bk-00012"}  # fmt: skip
    merged = cases["mdb:0:25-bk-21909"]
    assert (merged["filed_on"], merged["closed_on"]) == (date(2025, 12, 19), date(2026, 4, 1))
    assert merged["record_key"] == "1" and merged["case_number_raw"] == "25-21909"
    assert cases["mdb:0:25-bk-00010"]["closed_on"] is None  # one copy is not terminated
    assert cases["mdb:0:25-bk-00011"]["closed_on"] is None
    assert cases["mdb:0:25-bk-00012"]["filed_on"] is None
    events = {(e["case_uid"], e["event"], e["event_date"]) for e in of(got, "bankruptcy_event")}
    assert events == {
        ("mdb:0:25-bk-21909", "petition", date(2025, 12, 19)),
        ("mdb:0:25-bk-21909", "closed", date(2026, 4, 1)),
        ("mdb:0:25-bk-00010", "petition", date(2025, 12, 19)),
        ("mdb:0:25-bk-00011", "petition", date(2026, 2, 1)),
    }
    assert len(of(got, "source_record")) == 6
    by_case = Counter(cp["case_uid"] for cp in of(got, "case_party"))
    # The same name in two copies is one debtor; the alias string is one more (split later).
    assert by_case == {"mdb:0:25-bk-21909": 2, "mdb:0:25-bk-00010": 1, "mdb:0:25-bk-00011": 1}
    again = norm([row(id="9", case_name="TESTOWNER  ann lee")])
    ids = {p["party_id"] for p in of(got, "party")}
    assert of(again, "party")[0]["party_id"] in ids  # the identity ignores case and spacing


def adapter(objects: dict[str, bytes], tmp_path: Path) -> CourtListenerBankruptcyDockets:
    a = CourtListenerBankruptcyDockets(FakeS3(objects))  # type: ignore[arg-type]
    a.cache_dir = tmp_path  # type: ignore[misc]
    return a


def test_extract_keeps_bankruptcy_cases_by_docket_year_and_shard(tmp_path: Path) -> None:
    cfg = load_config()
    rows = [
        dockets_row(id="1", court_id="mdb", docket_number="25-21909",
                    case_name="TESTOWNER A"),                                 # kept
        dockets_row(id="2", court_id="utb", docket_number="99-12345",
                    case_name="TESTOWNER B"),                                 # 1999: too old
        dockets_row(id="3", court_id="mdb", docket_number="2:25-ap-07047"),   # AP
        dockets_row(id="4", court_id="nysd"),                                 # district court
        dockets_row(id="5", court_id="arb", docket_number="2:26-bk-00001",
                    case_name="TESTOWNER C"),                                 # kept (azb)
    ]  # fmt: skip
    objs = {DOCKETS_OBJECT: bz2.compress(dockets_csv(rows).encode()),
            "bulk-data/dockets-2024-03-01.csv.bz2": b""}  # fmt: skip
    a = adapter(objs, tmp_path)
    parts = list(a.partitions())
    assert {p["key"] for p in parts} == {DOCKETS_OBJECT}
    assert len(parts) == (2026 - cfg.first_year + 1) * cfg.shards
    assert parts[0]["year"] == str(cfg.first_year) and parts[-1]["shard"] == str(cfg.shards - 1)
    md = bk_case(rows[0], cfg)
    assert md is not None
    got = a.fetch(
        FetchRequest({"key": DOCKETS_OBJECT, "year": "2025", "shard": str(md.shard(cfg.shards))})
    )  # size looked up
    body = json.loads(got.content)
    assert [r["id"] for r in body["rows"]] == ["1"] and set(body["rows"][0]) == set(COLUMNS)
    assert got.request.endswith(f"#docket_year=2025&shard={md.shard(cfg.shards)}")
    assert got.retrieved_at == AT
    man = json.loads((tmp_path / "dockets-2026-09-30" / "_manifest.json").read_text())
    assert (man["rows"], man["court"], man["not_a_case"], man["before_first_year"],
            man["kept"]) == (5, 4, 1, 1, 2)  # fmt: skip
    size = str(len(objs[DOCKETS_OBJECT]))
    empty = a.fetch(FetchRequest({"key": DOCKETS_OBJECT, "size": size, "year": "2010",
                                  "shard": "0", "limit": "5"}))  # fmt: skip
    assert json.loads(empty.content)["rows"] == []
    a.fetch(FetchRequest({"key": DOCKETS_OBJECT, "size": size, "year": "2026",
                          "shard": "0"}))  # fmt: skip
    assert (tmp_path / "dockets-2026-09-30").exists()  # not the last shard yet
    a.fetch(FetchRequest({"key": DOCKETS_OBJECT, "size": size, "year": "2026",
                          "shard": str(cfg.shards - 1)}))  # fmt: skip
    assert not (tmp_path / "dockets-2026-09-30").exists()  # last partition: extract deleted
    h = a.health()
    assert h.ok and h.shape == ("dockets-2026-09-30.csv.bz2",)
    a.client.status = 503  # type: ignore[attr-defined]
    assert not a.health().ok
    with pytest.raises(ValueError, match="S3 listing"):
        list(a.partitions())


def test_extract_counts_bad_rows_and_an_empty_bucket(tmp_path: Path) -> None:
    text = dockets_csv(
        [dockets_row(id="1", court_id="mdb", docket_number="25-00001", case_name="TESTOWNER A")]
    )
    text += '"short row"\n'
    a = adapter({DOCKETS_OBJECT: bz2.compress(text.encode())}, tmp_path)
    out = a.extract(DOCKETS_OBJECT, len(a.client.objects[DOCKETS_OBJECT]))  # type: ignore[attr-defined]
    man = json.loads((out / "_manifest.json").read_text())
    assert (man["rows"], man["bad_rows"], man["kept"]) == (2, 1, 1)
    assert a.extract(DOCKETS_OBJECT, 0) == out  # done once: the manifest is kept
    with pytest.raises(ValueError, match="no dockets snapshot"):
        adapter({}, tmp_path).latest()


def test_listing_follows_continuation_tokens(tmp_path: Path) -> None:
    class Paged(FakeS3):
        """The first listing page names one object and a token; the second names them all."""

        def get(self, url: str, params: dict[str, str] | None = None) -> Response:
            resp = super().get(url, params)
            if params and params.get("list-type") == "2" and "continuation-token" not in params:
                first = resp.content.decode().split("</Contents>", 1)[0] + "</Contents>"
                body = first + "<NextContinuationToken>t2</NextContinuationToken>"
                return Response(resp.url, 200, body.encode(), resp.content_type, AT)
            return resp

    newer = "bulk-data/dockets-2026-12-31.csv.bz2"
    a = CourtListenerBankruptcyDockets(Paged({DOCKETS_OBJECT: b"x", newer: b"yy"}))  # type: ignore[arg-type]
    assert a.latest() == (newer, 2)


def test_fixture_normalizes() -> None:
    path = next(FIX.glob("*.json"))
    f = Fetched(CourtListenerBankruptcyDockets.source_id, path.as_uri(), AT, 200,
                path.read_bytes(), "")  # fmt: skip
    a = by_source_id(CourtListenerBankruptcyDockets.source_id)()  # type: ignore[abstract]
    rows = [(r.table, dict(r.row)) for r in a.normalize(f)]
    cases = of(rows, "court_case")
    assert len(cases) == 24  # 30 rows: 4 adversary proceedings, 1 odd number, 1 TTAB
    courts = {c["court_id"] for c in cases}
    assert {"areb", "arwb", "mdb", "nmb", "utb", "azb", "neb"} <= courts
    assert not courts & {"arb", "nebraskab", "ttab"}
    assert all(c["case_type"] == "bk" for c in cases)
    assert {r["role"] for r in of(rows, "case_party")} == {"debtor"}
    assert len(of(rows, "case_party")) == 30  # 6 joint petitions
    assert sum(c["closed_on"] is not None for c in cases) == 12
    src = a.source_row()
    assert src["kind"] == "bankruptcy" and src["cost_model"] == "free"
    assert src["terms_checked_on"] == date(2026, 12, 2)
    assert "Public Domain Mark" in src["terms_summary"]
