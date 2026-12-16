"""CourtListener docket bulk file: registrations of federal judgments in another district
(28 U.S.C. 1963) as judgment_lien_filing rows, linked to FJC judgments by caption. Offline."""

from __future__ import annotations

import bz2
import csv
import io
import json
from collections import Counter
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import duckdb
import pytest

from equity.adapters.base import Fetched, FetchRequest
from equity.adapters.federal import courtlistener_registrations as clr
from equity.adapters.federal.courtlistener_registrations import (
    CourtListenerJudgmentRegistrations,
    as_cited,
    candidates,
    caption_texts,
    cited_case,
    is_registration,
    lake_judgments,
    load_config,
    name_forms,
)
from equity.adapters.registry import by_source_id
from equity.adapters.rows import canonical_json
from tests.adapters.test_us_courtlistener_dockets import BUCKET, DOCKETS_OBJECT, FakeS3

AT = datetime(2026, 12, 1, tzinfo=UTC)
FIX = (
    Path(__file__).parents[1] / "fixtures" / "adapters" / "us.courtlistener.judgment_registrations"
)
COLUMNS = ["id", "source", "court_id", "docket_number", "docket_number_core", "cause",
           "nature_of_suit", "case_name", "case_name_full", "date_filed",
           "date_terminated"]  # fmt: skip
UID_A = "us.flmd:3:1900123:2019-02-01#7001:judgment"


def row(**kw: Any) -> dict[str, Any]:
    base = {"id": "100", "source": "1", "court_id": "dcd", "docket_number": "1:25-mc-00075",
            "docket_number_core": "2500075", "cause": "Registration of Foreign Judgment",
            "nature_of_suit": "890 Other Statutory Actions",
            "case_name": "TESTOWNER Capital, Inc. v. TESTOWNER", "case_name_full": "",
            "date_filed": "2025-05-14", "date_terminated": "2025-05-30"}  # fmt: skip
    base.update(kw)
    return base


def csv_text(rows: list[dict[str, Any]]) -> str:
    buf = io.StringIO()
    w = csv.writer(buf, escapechar="\\", doublequote=False, lineterminator="\n",
                   quoting=csv.QUOTE_ALL)  # fmt: skip
    w.writerow(COLUMNS)
    for r in rows:
        w.writerow([r[c] for c in COLUMNS])
    return buf.getvalue()


def norm(rows: list[dict[str, Any]]) -> list[tuple[str, dict[str, Any]]]:
    body = canonical_json({"key": DOCKETS_OBJECT, "rule": "x", "rows": rows})
    f = Fetched(CourtListenerJudgmentRegistrations.source_id, BUCKET + DOCKETS_OBJECT, AT, 200,
                body, "")  # fmt: skip
    return [(r.table, dict(r.row)) for r in CourtListenerJudgmentRegistrations().normalize(f)]


def of(rows: list[tuple[str, dict[str, Any]]], table: str) -> list[dict[str, Any]]:
    return [r for t, r in rows if t == table]


def test_name_forms_and_config() -> None:
    assert name_forms("S.D. Florida", "S.D. Fla.") == (
        "S.D. Florida", "S.D. Fla.", "Southern District of Florida")  # fmt: skip
    assert name_forms("D. Alaska", "D. Alaska") == ("D. Alaska", "District of Alaska")
    assert name_forms("District of Columbia", "D.D.C.") == ("District of Columbia", "D.D.C.")
    cfg = load_config()
    assert len(cfg.districts) == 94 and cfg.court_counties == {"dcd": "11001"}
    assert "district of the virgin islands" in cfg.by_form
    assert "virgin islands" not in cfg.by_form  # a party's name too: court form only
    base = {"source_id": "x", "bucket": "b", "prefix": "p", "chunk_bytes": 1,
            "cause_pattern": "x", "terms": {},
            "districts": {"dcd": ["District of Columbia", "D.D.C."]}}  # fmt: skip
    with pytest.raises(ValueError, match="FIPS"):
        clr.parse({**base, "court_counties": {"dcd": "11"}})
    with pytest.raises(ValueError, match="districts"):
        clr.parse({**base, "districts": {}})
    typed = clr.parse({**base, "registration_case_types": {"COD": ["RJ"]}})
    assert typed.case_types == {"cod": frozenset({"rj"})}
    assert is_registration(row(court_id="cod", docket_number="1:24-rj-00004", cause=""), typed)
    assert not is_registration(row(court_id="cod", docket_number="1:24-mc-00004", cause=""), typed)


def test_is_registration_reads_the_cause() -> None:
    cfg = load_config()
    for cause in ("Registration of Foreign Judgment", "Registration of Foreign Judgments",
                  "28:1963 Registration of judgment from another district",
                  "28:1963 - Registration of Judgment From Another District",
                  "M 18-302 Registration of Foreign Judgment", "28:1404 Registration of Judgment",
                  "28:01963"):  # fmt: skip
        assert is_registration(row(cause=cause), cfg), cause
    for cause in ("29:206(d) Equal Pay Act of 1963", "Civil Miscellaneous Case", "",
                  "M 99 Certificates of Good Standing", "28:1782 Letter rogatory"):  # fmt: skip
        assert not is_registration(row(cause=cause), cfg), cause
    # The caption is not read: a judgment-recovery name with no cause is not a registration.
    assert not is_registration(row(cause="", case_name="TESTOWNER Judgment Recovery v. X"), cfg)
    assert not is_registration(row(court_id="cod", docket_number="1:24-rj-00004", cause=""), cfg)


def test_cited_case() -> None:
    cfg = load_config()
    one = row(case_name="Certification of Judgment 08-CV-80254 Southern District of Florida")
    assert cited_case(one, cfg) == ("flsd", None, "0880254")
    full = row(case_name="TESTOWNER Bank v. TESTOWNER Bo",
               case_name_full="TESTOWNER Bank v. TESTOWNER Bo, M.D. Fla. 3:19-cv-00123",
               )  # fmt: skip
    assert cited_case(full, cfg) == ("flmd", "3", "1900123")
    assert cited_case(row(case_name="A v. B, No. 1:17-cv-1 (S.D.N.Y.)"), cfg) == (
        "nysd", "1", "1700001")  # fmt: skip
    assert cited_case(row(case_name="A v. B, 17 Civ. 123, S.D. New York"), cfg) == (
        "nysd", None, "1700123")  # fmt: skip
    assert cited_case(row(case_name="A v. B, D. Alaska 3:20-cv-00010"), cfg) == (
        "akd", "3", "2000010")  # fmt: skip
    # Not one district and one number: no citation.
    assert cited_case(row(case_name="TESTOWNER A v. TESTOWNER B"), cfg) is None
    assert cited_case(row(case_name="A v. B, 1:17-cv-1 and 1:17-cv-2, S.D.N.Y."), cfg) is None
    assert cited_case(row(case_name="A v. B, 1:17-cv-1, S.D.N.Y. and E.D.N.Y"), cfg) is None
    assert cited_case(row(case_name="A v. B 1:17-cv-1, District of Columbia"), cfg) is None
    # A party named after a place is not the court; nor is a criminal or misc number a case.
    assert cited_case(row(case_name="X v. Virgin Islands Water Authority 1:17-cv-1"), cfg) is None
    assert cited_case(row(case_name="X v. Y 1:17-mc-1, S.D.N.Y."), cfg) is None
    assert caption_texts(row(case_name=" A  v. B ", case_name_full="A v. B")) == ["A v. B"]


def test_candidates_and_as_cited() -> None:
    index = {("flmd", "1900123"): [("3", UID_A), ("8", "us.flmd:8:1900123:x#9:judgment")]}
    assert candidates(("flmd", "3", "1900123"), index) == [UID_A]
    assert len(candidates(("flmd", None, "1900123"), index)) == 2  # any office: ambiguous
    assert candidates(("flmd", "2", "1900123"), index) == []
    assert candidates(("flsd", None, "1900123"), index) == []
    assert as_cited(["flmd", None, "1900123"]) == ("flmd", None, "1900123")
    assert as_cited(None) is None and as_cited([]) is None


def test_normalize_filing_link_and_case() -> None:
    got = norm([
        row(id="1"),                                                        # dcd: filing
        row(id="2", court_id="flmd", docket_number="8:21-mc-00046",
            docket_number_core="2100046"),                                  # no county
        row(id="3", cited=["flmd", "3", "1900123"], judgment_uids=[UID_A]),  # dcd, linked
        row(id="4", court_id="gand", docket_number="1:22-mi-00099", case_name="Cert of J",
            cited=["flmd", "3", "1900123"], judgment_uids=[UID_A]),          # linked, no county
        row(id="5", cited=["flmd", None, "1900123"], judgment_uids=[UID_A, "u2"]),  # ambiguous
        row(id="6", date_filed=""),                                          # no filing date
        row(id="7", cause="Civil Miscellaneous Case"),                       # not a registration
        row(id="8", docket_number="68-RLM-7"),                               # no CM/ECF number
        row(id="", docket_number="1:25-mc-00001"),                           # no id
    ])  # fmt: skip
    cases = {c["record_key"]: c for c in of(got, "court_case")}
    assert set(cases) == {"1", "2", "3", "4", "5", "6"}
    c1 = cases["1"]
    assert c1 == {**c1, "case_uid": "courtlistener:1", "court_id": "us.dcd",
                  "case_number_raw": "1:25-mc-00075", "case_number_norm": "1:2500075",
                  "case_type": "judgment_registration", "nature_of_suit": "890",
                  "filed_on": date(2025, 5, 14), "closed_on": date(2025, 5, 30),
                  "jurisdiction": "11001"}  # fmt: skip
    assert cases["2"]["jurisdiction"] == "flmd"
    filings = {f["record_key"]: f for f in of(got, "judgment_lien_filing")}
    assert set(filings) == {"1", "3", "5"}
    assert filings["1"] == {**filings["1"], "judgment_uid": "courtlistener:1:registered",
                            "county_fips": "11001", "venue": "court",
                            "filing_kind": "foreign_registration", "filed_on": date(2025, 5, 14),
                            "instrument_uid": None, "index_reference": "1:25-mc-00075"}  # fmt: skip
    assert filings["3"]["judgment_uid"] == UID_A
    assert filings["5"]["judgment_uid"] == "courtlistener:5:registered"  # ambiguous: unlinked
    events = {(e["record_key"], e["judgment_uid"], e["related_case_uid"], e["event_date"])
              for e in of(got, "clock_event")}  # fmt: skip
    assert events == {("3", UID_A, "courtlistener:3", date(2025, 5, 14)),
                      ("4", UID_A, "courtlistener:4", date(2025, 5, 14))}  # fmt: skip
    assert {e["event"] for e in of(got, "clock_event")} == {"registered_other_district"}
    roles = Counter((cp["case_uid"], cp["role"]) for cp in of(got, "case_party"))
    assert roles[("courtlistener:1", "defendant")] == 1
    assert not any(uid == "courtlistener:4" for uid, _ in roles)  # 'Cert of J': no parties
    names = {p["raw_name"] for p in of(got, "party") if p["record_key"] == "1"}
    assert names == {"TESTOWNER Capital, Inc.", "TESTOWNER"}
    assert not of(got, "judgment")  # the registered judgment is the original court's
    assert {r["source_id"] for _, r in got} == {"us.courtlistener.judgment_registrations"}


def adapter(objects: dict[str, bytes], tmp_path: Path) -> CourtListenerJudgmentRegistrations:
    seen: list[list[tuple[str, str]]] = []

    def judgments(keys: Any) -> dict[tuple[str, str], list[tuple[str, str]]]:
        seen.append(sorted(keys))
        return {("flmd", "1900123"): [("3", UID_A)],
                ("nysd", "1700001"): [("1", "u1"), ("1", "u2")]}  # fmt: skip

    a = CourtListenerJudgmentRegistrations(FakeS3(objects), judgments)  # type: ignore[arg-type]
    a.cache_dir = tmp_path  # type: ignore[misc]
    a.seen = seen  # type: ignore[attr-defined]
    return a


def test_extract_keeps_registrations_and_links_them(tmp_path: Path) -> None:
    rows = [row(id="1"),
            row(id="2", cause="Civil Miscellaneous Case"),
            row(id="3", case_name_full="A v. B, judgment of M.D. Fla. 3:19-cv-00123"),
            row(id="4", court_id="njd", case_name="A v. B, 1:17-cv-00001 (S.D.N.Y.)"),
            row(id="5", case_name="A v. B, 5:18-cv-00001 (N.D. Ga.)")]  # fmt: skip
    objs = {DOCKETS_OBJECT: bz2.compress(csv_text(rows).encode()),
            "bulk-data/dockets-2024-03-01.csv.bz2": b""}  # fmt: skip
    a = adapter(objs, tmp_path)
    assert list(a.partitions()) == [{"key": DOCKETS_OBJECT, "size": str(len(objs[DOCKETS_OBJECT]))}]
    got = a.fetch(FetchRequest({"key": DOCKETS_OBJECT, "limit": "10"}))  # size looked up
    body = json.loads(got.content)
    assert [r["id"] for r in body["rows"]] == ["1", "3", "4", "5"]
    links = {r["id"]: r["judgment_uids"] for r in body["rows"]}
    assert links == {"1": [], "3": [UID_A], "4": ["u1", "u2"], "5": []}
    assert body["rows"][1]["cited"] == ["flmd", "3", "1900123"]
    assert body["rule"] == "registrations.caption_cites_case v1"
    assert got.request == BUCKET + DOCKETS_OBJECT + "#registrations" and got.retrieved_at == AT
    seen = a.seen  # type: ignore[attr-defined]
    assert seen == [[("flmd", "1900123"), ("gand", "1800001"), ("nysd", "1700001")]]
    man = json.loads((tmp_path / "dockets-2026-09-30" / "_manifest.json").read_text())
    keys = ("rows", "bad_rows", "registrations", "cited", "linked", "ambiguous")
    assert [man[k] for k in keys] == [5, 0, 4, 3, 1, 1]
    a.fetch(FetchRequest({"key": DOCKETS_OBJECT, "size": "1"}))  # the extract is reused
    assert not (tmp_path / "dockets-2026-09-30").exists()  # whole partition: extract deleted
    h = a.health()
    assert h.ok and h.shape == ("dockets-2026-09-30.csv.bz2",)
    a.client.status = 503  # type: ignore[attr-defined]
    assert not a.health().ok
    with pytest.raises(ValueError, match="HTTP 503"):
        a.snapshots()


def test_lake_judgments_reads_current_fjc_rows(tmp_path: Path) -> None:
    assert lake_judgments(tmp_path, [("flmd", "1900123")]) == {}  # no lake
    con = duckdb.connect()
    for source in ("us.fjc.idb.civil_judgments", "us.fjc.idb.direct.civil_judgments"):
        for table in ("court_case", "judgment"):
            (tmp_path / source / table).mkdir(parents=True)
    cases = [("us.fjc.idb.civil_judgments", "c1", "us.flmd", "3:1900123", None),
             ("us.fjc.idb.civil_judgments", "c2", "us.flmd", "3:1900124", None),
             ("us.fjc.idb.direct.civil_judgments", "c3", "us.flmd", "8:1900123", None),
             ("us.fjc.idb.direct.civil_judgments", "c4", "us.flmd", "2:1900123",
              "2026-01-02 00:00:00+00")]  # fmt: skip
    judgments = [(s, c, f"{c}:judgment", sup) for s, c, _, _, sup in cases]
    for source in ("us.fjc.idb.civil_judgments", "us.fjc.idb.direct.civil_judgments"):
        sel = [c for c in cases if c[0] == source]
        con.execute("CREATE OR REPLACE TABLE c (source_id VARCHAR, case_uid VARCHAR, "
                    "court_id VARCHAR, case_number_norm VARCHAR, "
                    "superseded_at TIMESTAMPTZ)")  # fmt: skip
        con.executemany("INSERT INTO c VALUES (?, ?, ?, ?, ?)", sel)
        con.execute(
            f"COPY c TO '{tmp_path / source / 'court_case' / 'p.parquet'}' (FORMAT parquet)"
        )
        con.execute("CREATE OR REPLACE TABLE j (source_id VARCHAR, case_uid VARCHAR, "
                    "judgment_uid VARCHAR, superseded_at TIMESTAMPTZ)")  # fmt: skip
        con.executemany(
            "INSERT INTO j VALUES (?, ?, ?, ?)", [j for j in judgments if j[0] == source]
        )
        con.execute(f"COPY j TO '{tmp_path / source / 'judgment' / 'p.parquet'}' (FORMAT parquet)")
    got = lake_judgments(tmp_path, [("flmd", "1900123"), ("flmd", "1900123"), ("flsd", "1")])
    assert got == {("flmd", "1900123"): [("3", "c1:judgment"), ("8", "c3:judgment")]}
    assert lake_judgments(tmp_path, []) == {}


def test_fixture_normalizes() -> None:
    path = next(FIX.glob("*.json"))
    f = Fetched(CourtListenerJudgmentRegistrations.source_id, path.as_uri(), AT, 200,
                path.read_bytes(), "")  # fmt: skip
    a = by_source_id(CourtListenerJudgmentRegistrations.source_id)()  # type: ignore[abstract]
    rows = [(r.table, dict(r.row)) for r in a.normalize(f)]
    t = Counter(table for table, _ in rows)
    assert t["court_case"] == t["source_record"] == 7
    assert t["case_party"] == 12  # the 'Certification of Judgment' caption has no parties
    assert t["judgment_lien_filing"] == 2 and t["clock_event"] == 2
    src = a.source_row()
    assert src["access_method"] == "bulk" and src["cost_model"] == "free"
    assert src["terms_checked_on"] == date(2026, 12, 15)
