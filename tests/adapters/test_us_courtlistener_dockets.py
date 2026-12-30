"""CourtListener docket bulk file: full party names for FJC IDB judgments. Offline."""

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
from equity.adapters.federal import courtlistener_dockets as cld
from equity.adapters.federal.courtlistener_dockets import (
    CourtListenerDockets,
    docket_key,
    docket_year,
    has_own_names,
    idb_judgment_keys,
    load_config,
    nature_code,
    parse_docket,
    read_rows,
    snapshot_date,
    split_caption,
    stream_lines,
)
from equity.adapters.http import Response
from equity.adapters.registry import by_source_id
from equity.adapters.rows import canonical_json

AT = datetime(2026, 12, 1, tzinfo=UTC)
FIX = Path(__file__).parents[1] / "fixtures" / "adapters" / "us.courtlistener.dockets"
BUCKET = "https://com-courtlistener-storage.s3-us-west-2.amazonaws.com/"
DOCKETS_OBJECT = "bulk-data/dockets-2026-09-30.csv.bz2"
IDB_OBJECT = "bulk-data/fjc-integrated-database-2026-09-30.csv.bz2"
COLUMNS = ["id", "source", "court_id", "docket_number", "docket_number_core", "case_name",
           "case_name_full", "nature_of_suit", "date_filed", "date_terminated",
           "idb_data_id"]  # fmt: skip


def row(**kw: str) -> dict[str, str]:
    base = {"id": "100", "source": "9", "court_id": "nysd", "docket_number": "1:18-cv-01234-JMF",
            "docket_number_core": "1801234",
            "case_name": "Trustees of the TESTOWNER Fund v. TESTOWNER Brother Properties LLC",
            "case_name_full": "", "nature_of_suit": "791 Labor: E.R.I.S.A.",
            "date_filed": "2018-02-12", "date_terminated": "2019-05-01",
            "idb_data_id": "555"}  # fmt: skip
    base.update(kw)
    return base


def csv_text(rows: list[dict[str, str]]) -> str:
    """CourtListener COPY CSV: fields quoted, quotes escaped with a backslash."""
    buf = io.StringIO()
    w = csv.writer(buf, escapechar="\\", doublequote=False, lineterminator="\n",
                   quoting=csv.QUOTE_ALL)  # fmt: skip
    w.writerow(COLUMNS)
    for r in rows:
        w.writerow([r[c] for c in COLUMNS])
    return buf.getvalue()


def norm(rows: list[dict[str, str]]) -> list[tuple[str, dict[str, Any]]]:
    body = canonical_json({"key": DOCKETS_OBJECT, "year": 2018, "rows": rows})
    f = Fetched(CourtListenerDockets.source_id, BUCKET + DOCKETS_OBJECT, AT, 200, body, "")
    return [(r.table, dict(r.row)) for r in CourtListenerDockets().normalize(f)]


def of(rows: list[tuple[str, dict[str, Any]]], table: str) -> list[dict[str, Any]]:
    return [r for t, r in rows if t == table]


def test_helpers() -> None:
    cfg = load_config()
    assert parse_docket(row()) == ("1", "18", "cv", "1801234")
    assert parse_docket(row(docket_number_core="")) == ("1", "18", "cv", "1801234")
    assert parse_docket(row(docket_number="5:94-CV-102", docket_number_core="")) == (
        "5", "94", "cv", "9400102")  # fmt: skip
    assert parse_docket(row(docket_number="WR-79,527-01")) is None
    assert parse_docket(row(docket_number="")) is None
    assert docket_key(row()) == "us.nysd:1:1801234"
    assert docket_key(row(court_id="")) is None
    assert docket_year("18", date(2026, 9, 30)) == 2018
    assert docket_year("26", date(2026, 9, 30)) == 2026
    assert docket_year("94", date(2026, 9, 30)) == 1994
    assert has_own_names(row(source="9"), cfg) and has_own_names(row(source="1"), cfg)
    assert has_own_names(row(source="25"), cfg)  # RECAP + IDB + Harvard
    assert not has_own_names(row(source="8"), cfg)  # IDB only: the cut IDB names
    assert not has_own_names(row(source="0"), cfg) and not has_own_names(row(source=""), cfg)
    assert split_caption("Acme Co. v. Doe, et al.") == ("Acme Co.", "Doe, et al.")
    assert split_caption("A  vs.  B v. C") == ("A", "B v. C")  # the first divider only
    assert split_caption("United States v Smith") == ("United States", "Smith")
    assert split_caption("In re Doe") is None and split_caption("") is None
    assert split_caption(" v. Smith") is None
    assert split_caption("Vivian v. Avis") == ("Vivian", "Avis")  # no split inside words
    assert nature_code("350 Motor vehicle personal injury") == "350"
    assert nature_code("Other") == "Other" and nature_code("") is None
    assert snapshot_date(DOCKETS_OBJECT) == date(2026, 9, 30)
    with pytest.raises(ValueError, match="snapshot"):
        snapshot_date("bulk-data/randoms/bankruptcy-dockets-2022-09-19.csv.bz2")


def test_normalize_makes_a_case_and_two_parties_per_docket() -> None:
    got = norm([row()])
    case = of(got, "court_case")[0]
    assert case["case_uid"] == "courtlistener:100"
    # The FJC records' court_id + case_number_norm: the join resolve.py makes.
    assert case["court_id"] == "us.nysd" and case["case_number_norm"] == "1:1801234"
    assert case["case_number_raw"] == "1:18-cv-01234-JMF" and case["case_type"] == "civil"
    assert case["nature_of_suit"] == "791" and case["jurisdiction"] == "nysd"
    assert case["filed_on"] == date(2018, 2, 12) and case["closed_on"] == date(2019, 5, 1)
    parties = {p["party_id"]: p for p in of(got, "party")}
    roles = {cp["role"]: parties[cp["party_id"]] for cp in of(got, "case_party")}
    assert roles["defendant"]["raw_name"] == "TESTOWNER Brother Properties LLC"
    assert roles["defendant"]["party_kind"] == "org"
    assert roles["plaintiff"]["raw_name"] == "Trustees of the TESTOWNER Fund"
    assert not of(got, "judgment")  # the judgment is the FJC record's
    assert {r["source_id"] for _, r in got} == {"us.courtlistener.dockets"}
    assert all(r["source_record_id"] for t, r in got if t != "source_record")


def test_normalize_edge_rows() -> None:
    got = norm([
        row(id="1", case_name="In re TESTOWNER Estate"),            # case, no parties
        row(id="2", case_name="", case_name_full="TESTOWNER A v. TESTOWNER B, et al."),
        row(id="3", date_terminated="2017-01-01"),                   # closed before filed
        row(id="4", source="8"),                                     # IDB only: skipped
        row(id="5", docket_number="1:18-cr-01234"),                  # criminal: skipped
        row(id="", docket_number="1:18-cv-00001"),                   # no id: skipped
    ])  # fmt: skip
    cases = {c["record_key"]: c for c in of(got, "court_case")}
    assert set(cases) == {"1", "2", "3"}
    assert cases["3"]["closed_on"] is None
    by_case = Counter(cp["case_uid"] for cp in of(got, "case_party"))
    assert by_case == {"courtlistener:2": 2, "courtlistener:3": 2}
    p2 = [p for p in of(got, "party") if p["record_key"] == "2"]
    assert {p["raw_name"] for p in p2} == {"TESTOWNER A", "TESTOWNER B, et al."}
    same = norm([row(id="2", case_name="TESTOWNER A v. TESTOWNER B")])
    ids = {p["party_id"] for p in p2}
    assert ids == {p["party_id"] for p in of(same, "party")}  # ET AL does not change who


def test_stream_lines_reads_ranges_of_a_multistream_bz2() -> None:
    text = csv_text([row(id="1"), row(id="2", case_name='TESTOWNER "Q" v. TESTOWNER\nTWO')])
    half = len(text) // 2
    data = bz2.compress(text[:half].encode()) + bz2.compress(text[half:].encode())
    s3 = FakeS3({DOCKETS_OBJECT: data})
    lines = list(stream_lines(s3, BUCKET + DOCKETS_OBJECT, len(data), 7))  # type: ignore[arg-type]
    assert "".join(lines) == text
    got = list(read_rows(iter(lines)))
    assert [r["id"] for r in got if r] == ["1", "2"]
    assert got[1] is not None and got[1]["case_name"] == 'TESTOWNER "Q" v. TESTOWNER\nTWO'
    assert len([c for c in s3.calls if "bytes=" in c]) == -(-len(data) // 7)
    s3.short = True
    with pytest.raises(ValueError, match="status"):
        list(stream_lines(s3, BUCKET + DOCKETS_OBJECT, len(data), 7))  # type: ignore[arg-type]


class FakeS3:
    retries = 0
    backoff_s = 0.0

    def __init__(self, objects: dict[str, bytes]) -> None:
        self.objects = objects
        self.calls: list[str] = []
        self.status = 200
        self.short = False

    def now(self) -> datetime:
        return AT

    def get(self, url: str, params: dict[str, str] | None = None) -> Response:
        self.calls.append(url)
        if params and params.get("list-type") == "2":
            keys = sorted(k for k in self.objects if k.startswith(params["prefix"]))
            xml = "".join(f"<Contents><Key>{k}</Key><Size>{len(self.objects[k])}</Size>"
                          "</Contents>" for k in keys)  # fmt: skip
            return Response(url, self.status, xml.encode(), "application/xml", AT)
        key = url.split(".amazonaws.com/", 1)[1]
        return Response(url, 200, self.objects[key], "application/x-bzip2", AT)

    def get_range(self, url: str, first: int, last: int) -> Response:
        self.calls.append(f"{url} bytes={first}-{last}")
        body = self.objects[url.split(".amazonaws.com/", 1)[1]][first : last + 1]
        return Response(url, 206, body[:-1] if self.short else body, "application/x-bzip2", AT)


def adapter(
    objects: dict[str, bytes], tmp_path: Path, keys: frozenset[str]
) -> CourtListenerDockets:
    a = CourtListenerDockets(FakeS3(objects), lambda: ("fjc-test", keys))  # type: ignore[arg-type]
    a.cache_dir = tmp_path  # type: ignore[misc]
    return a


def test_extract_keeps_dockets_of_fjc_money_judgments(tmp_path: Path) -> None:
    rows = [row(id="1"),                                                # joined
            row(id="2", docket_number="1:18-cv-09999", docket_number_core="1809999"),  # no
            row(id="3", source="8"),                                    # joined, IDB only
            row(id="4", docket_number="1:18-cr-01234"),                 # criminal number
            row(id="5", court_id="nyed"),                               # other court
            row(id="6", docket_number="1:94-cv-00102", docket_number_core="9400102",
                date_filed="1994-03-01")]  # fmt: skip
    objs = {
        DOCKETS_OBJECT: bz2.compress(csv_text(rows).encode()),
        "bulk-data/dockets-2024-03-01.csv.bz2": b"",
    }  # an empty object is skipped
    a = adapter(objs, tmp_path, frozenset({"us.nysd:1:1801234", "us.nysd:1:9400102"}))
    parts = list(a.partitions())
    assert {p["key"] for p in parts} == {DOCKETS_OBJECT}
    assert parts[0]["year"] == "1960" and parts[-1]["year"] == "2026"
    got = a.fetch(FetchRequest({"key": DOCKETS_OBJECT, "year": "2018"}))  # size looked up
    body = json.loads(got.content)
    assert [r["id"] for r in body["rows"]] == ["1"] and body["judgment_keys"] == "fjc-test"
    assert got.request == BUCKET + DOCKETS_OBJECT + "#docket_year=2018" and got.retrieved_at == AT
    man = json.loads((tmp_path / "dockets-2026-09-30" / "_manifest.json").read_text())
    assert (man["rows"], man["case_type"], man["joined"], man["idb_only"], man["kept"]) == (
        6, 5, 3, 1, 2)  # fmt: skip
    assert (man["judgment_keys_total"], man["judgment_keys_matched"]) == (2, 2)
    size = str(len(objs[DOCKETS_OBJECT]))
    old = a.fetch(FetchRequest({"key": DOCKETS_OBJECT, "size": size, "year": "1994", "limit": "3"}))
    assert [r["id"] for r in json.loads(old.content)["rows"]] == ["6"]
    assert not [c for c in a.client.calls if c.endswith(".bz2")]  # type: ignore[attr-defined]
    a.fetch(FetchRequest({"key": DOCKETS_OBJECT, "size": size, "year": "2026"}))
    assert not (tmp_path / "dockets-2026-09-30").exists()  # last partition: extract deleted
    h = a.health()
    assert h.ok and h.shape == ("dockets-2026-09-30.csv.bz2",)
    a.client.status = 503  # type: ignore[attr-defined]
    assert not a.health().ok


def test_idb_keys_come_from_the_latest_idb_snapshot(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from tests.adapters.test_us_fjc_idb import csv_text as idb_csv
    from tests.adapters.test_us_fjc_idb import row as idb_row

    idb = idb_csv([idb_row(id="1"), idb_row(id="2", judgment="2", docket_number="8900002"),
                   idb_row(id="3", office="", docket_number="8900003")])  # fmt: skip
    s3 = FakeS3({IDB_OBJECT: bz2.compress(idb.encode())})
    name, keys = idb_judgment_keys(s3)  # type: ignore[arg-type]
    assert name == "us.fjc.idb.civil_judgments:fjc-integrated-database-2026-09-30.csv.bz2"
    assert keys == {"us.paed:2:8907217", "us.paed:-:8900003"}
    monkeypatch.setattr(cld, "direct_judgment_keys", lambda: ("fjc-direct", frozenset({"x"})))
    a = CourtListenerDockets(s3)  # type: ignore[arg-type]
    both = a.judgment_keys()
    assert both[0] == f"{name}+fjc-direct" and both[1] == keys | {"x"}
    monkeypatch.setattr(cld, "direct_judgment_keys", lambda: None)
    a.lake_dir = tmp_path  # type: ignore[misc]
    assert a.judgment_keys() == (name, keys)
    store_cases(tmp_path, cld.DIRECT, [("d1", "us.nysd", "1:2201234")])  # else the lake's copy
    assert a.judgment_keys()[1] == keys | {"us.nysd:1:2201234"}


def store_cases(lake: Path, source_id: str, cases: list[tuple[str, str, str]]) -> None:
    folder = lake / source_id / "court_case"
    folder.mkdir(parents=True, exist_ok=True)
    values = ", ".join(f"('{u}', '{c}', '{n}', NULL::TIMESTAMP)" for u, c, n in cases)
    duckdb.execute(f"COPY (SELECT * FROM (VALUES {values}) "
                   "t(case_uid, court_id, case_number_norm, superseded_at)) "
                   f"TO '{(folder / '00000.parquet').as_posix()}' (FORMAT PARQUET)")  # fmt: skip


def test_new_dockets_are_added_beside_the_stored_ones(tmp_path: Path) -> None:
    rows = [
        row(id="1"),  # already stored
        row(
            id="2",
            docket_number="1:22-cv-01234",
            docket_number_core="2201234",
            date_filed="2022-02-12",
            date_terminated="2023-05-01",
        ),  # a newer judgment
        row(id="3", docket_number="1:22-cv-09999", docket_number_core="2209999"),
    ]  # none
    a = adapter({DOCKETS_OBJECT: bz2.compress(csv_text(rows).encode())}, tmp_path / "w",
                frozenset())  # fmt: skip
    lake = tmp_path / "lake"
    a.lake_dir = lake  # type: ignore[misc]
    with pytest.raises(ValueError, match="pull-parts"):
        a.extract(DOCKETS_OBJECT, 1, new=True)
    store_cases(lake, cld.DIRECT, [("d1", "us.nysd", "1:1801234"), ("d2", "us.nysd", "1:2201234")])
    store_cases(lake, a.source_id, [("courtlistener:1", "us.nysd", "1:1801234")])

    with pytest.raises(ValueError, match="pull-state"):
        cld.plan_new(lake, a)
    old = [dict(p) for p in a.partitions()]
    plan, parts = lake / a.source_id / "_plan.json", lake / a.source_id / "_parts"
    plan.write_text(json.dumps(old))
    parts.mkdir()
    with pytest.raises(ValueError, match="not all built"):
        cld.plan_new(lake, a)
    for i in range(len(old)):
        (parts / f"{i:05d}.json").write_text("{}")
    assert cld.plan_new(lake, a) == len(old)
    planned = json.loads(plan.read_text())
    assert planned[: len(old)] == old  # stored parts keep their numbers

    got: dict[str, str] = {}
    for p in planned[len(old) :]:
        f = a.fetch(FetchRequest(p))
        assert f.request.endswith(f"#docket_year={p['year']}&only=new")
        got |= {r["id"]: p["year"] for r in json.loads(f.content)["rows"]}
    assert got == {"2": "2022"}


def test_direct_keys_drop_the_filing_date(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from equity.adapters.federal import fjc_idb_direct

    monkeypatch.setattr(
        fjc_idb_direct.FJCDirectCivilJudgments,
        "kept_keys",
        lambda self: ("cv88on-x", frozenset({"us.paed:2:8907217:1989-10-05"})),
    )
    manual = tmp_path / "cv88on.zip"
    cfg = fjc_idb_direct.DirectConfig(**{**fjc_idb_direct.load_config().__dict__,
                                         "manual_path": manual})  # fmt: skip
    monkeypatch.setattr(fjc_idb_direct, "load_config", lambda: cfg)
    assert cld.direct_judgment_keys() is None  # no manual file: IDB keys only
    manual.write_bytes(b"")
    assert cld.direct_judgment_keys() == (
        "us.fjc.idb.direct.civil_judgments:cv88on-x",
        frozenset({"us.paed:2:8907217"}),
    )


def test_fixture_normalizes() -> None:
    path = next(FIX.glob("*.json"))
    f = Fetched(CourtListenerDockets.source_id, path.as_uri(), AT, 200, path.read_bytes(), "")
    a = by_source_id(CourtListenerDockets.source_id)()  # type: ignore[abstract]
    rows = [(r.table, dict(r.row)) for r in a.normalize(f)]
    t = Counter(table for table, _ in rows)
    assert t["court_case"] == t["source_record"] == 25
    assert t["case_party"] == 48  # the 'In re' docket has no parties
    assert {r["role"] for r in of(rows, "case_party")} == {"plaintiff", "defendant"}
    assert all(r["court_id"].startswith("us.") for r in of(rows, "court_case"))
    src = a.source_row()
    assert src["access_method"] == "bulk" and src["cost_model"] == "free"
    assert src["terms_checked_on"] == date(2026, 12, 1)
    assert "Public Domain Mark" in src["terms_summary"]
