"""License datasets (config/licenses/*.yaml): config checks, names, addresses, records, related
holders, planning and fetch ranges. Offline."""

from __future__ import annotations

import json
from collections import Counter
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import pytest
import yaml

from equity.adapters.base import REGISTRY, Fetched, FetchRequest, register
from equity.adapters.business_registry import all_registry_adapters
from equity.adapters.http import Response
from equity.adapters.licenses import (
    LICENSE_DIR,
    AddressSpec,
    HolderSpec,
    LicenseAdapter,
    LicenseConfigError,
    adapter_class,
    address_of,
    all_license_adapters,
    holder_of,
    holders_of,
    load_license,
    parse_date,
)
from equity.adapters.rows import canonical_json

# Until equity.adapters.registry lists the license adapters, register them here so the
# contract, privacy and fixture-directory tests in this session see them.
for _cls in all_license_adapters():
    if _cls not in REGISTRY:
        register(_cls)

FIX = Path(__file__).parents[1] / "fixtures" / "adapters"
AT = datetime(2026, 11, 25, tzinfo=UTC)

BASE = {
    "source_id": "zz.test.licenses", "state": "ZZ", "jurisdiction": "99", "portal": "https://x.test",
    "dataset": "aaaa-1111", "key": "num", "id_prefix": "ZZ:", "terms_url": "https://x.test",
    "terms_summary": "test", "checked_on": "2026-11-25",
    "license": {"name": "dba", "type": "kind", "status": "status", "issued_on": "issued",
                "address": {"street": "street", "city": "city", "state": "st", "zip": "zip"}},
    "holders": [{"role": "other", "title": "LICENSEE", "name": "holder", "last_first": True,
                 "address": {"street": "street", "city": "city", "state": "st", "zip": "zip"}}],
    "pii_fields": ["holder", "dba", "street"],
}  # fmt: skip


def _adapter(tmp_path: Path, **over: Any) -> type[LicenseAdapter]:
    data = {**BASE, **over}
    path = tmp_path / f"{data['source_id']}.yaml"
    path.write_text(yaml.safe_dump(data))
    return adapter_class(load_license(path))


def _norm(cls: type[LicenseAdapter], body: dict[str, Any]) -> list[tuple[str, dict[str, Any]]]:
    f = Fetched(cls.source_id, "https://x.test", AT, 200, canonical_json(body), "")
    return [(r.table, dict(r.row)) for r in cls().normalize(f)]


def test_every_config_loads_with_unique_prefixes() -> None:
    adapters = all_license_adapters()
    paths = sorted(LICENSE_DIR.glob("*.yaml"))
    assert len(adapters) == len(paths) >= 30
    # A roles_for source shares the prefix of the source whose businesses its roles join.
    prefixes = Counter(c.config.id_prefix for c in adapters if c.config.roles_for is None)
    assert max(prefixes.values()) == 1
    by_id = {c.source_id: c for c in adapters}
    registries = {c.source_id for c in all_registry_adapters()}
    for cls in adapters:
        if cls.config.roles_for in registries:
            assert cls.config.id_prefix == ""  # a state registry's ids are stored bare
        elif cls.config.roles_for is not None:
            owner = by_id[cls.config.roles_for].config
            assert owner.roles_for is None and owner.id_prefix == cls.config.id_prefix
    for cls in adapters:
        assert cls.config.pii_fields, cls.source_id
        assert cls.config.state in cls.source_id.upper().split(".")[0]
        assert sorted((FIX / cls.source_id).glob("*.json")), f"{cls.source_id}: no fixture"


@pytest.mark.parametrize(
    ("change", "problem"),
    [({"id_prefix": ""}, "id_prefix"),
     ({"holders": [{"role": "owner", "name": "x"}]}, "unknown business role"),
     ({"holders": [{"parts": {"first": "f"}}]}, "parts needs 'last'"),
     ({"holders": [{"title": "X"}]}, "needs name or parts"),
     ({"holders": [{"name": "x", "split": ",", "last_first": True}]}, "split"),
     ({"holders": []}, "needs holders or related"),
     ({"license": {"name": "x", "expiry": "y"}}, "unknown license keys"),
     ({"licence": {}}, "unknown keys"),
     ({"related": [{"dataset": "b", "key": "num", "holder": {"name": "n"},
                    "role_map": {"BOSS": "boss"}}]}, "unknown business role"),
     ({"fetch": "ftp"}, "unknown fetch"),
     ({"fetch": "csv"}, "needs urls"),
     ({"fetch": "csv", "urls": ["https://x.test/a.csv"],
       "related": [{"dataset": "b", "key": "num", "holder": {"name": "n"}}]}, "no related"),
     ({"dataset": ""}, "needs portal and dataset"),
     ({"zip_member": "a.csv"}, "zip_member needs fetch csv"),
     ({"fetch": "csv", "urls": ["https://x.test/a.csv"], "overflow": {"sep": " "}}, "overflow"),
     ({"derived": {"x": {"join": []}}}, "needs join"),
     ({"derived": {"x": {"join": ["a"], "if": {"b": "c"}}}}, "derived 'x'"),
     ({"cost_model": "cheap"}, "cost_model"),
     ({"roles_for": "zz.other"}, "roles only"),
     ({"holders": [{"name": "x", "widths": [["first", 15]]}]}, "widths is"),
     ({"holders": [{"name": "x", "widths": [["last", None], ["first", 15]]}]}, "widths is"),
     ({"holders": [{"name": "x", "widths": {"last": 35}}]}, "widths is"),
     ({"holders": [{"name": "x", "widths": [["last", 35]], "last_first": True}]},
      "widths works")],
)  # fmt: skip
def test_bad_configs_are_refused(tmp_path: Path, change: dict[str, Any], problem: str) -> None:
    with pytest.raises(LicenseConfigError, match=problem):
        _adapter(tmp_path, **change)


def test_file_name_must_match_source_id(tmp_path: Path) -> None:
    (tmp_path / "other.yaml").write_text(yaml.safe_dump(BASE))
    with pytest.raises(LicenseConfigError, match="source_id"):
        load_license(tmp_path / "other.yaml")


def test_dates() -> None:
    assert parse_date("2021-06-21T07:00:00.000") == date(2021, 6, 21)
    assert parse_date("9/2/1996") == date(1996, 9, 2)
    assert parse_date("19271210") == date(1927, 12, 10)
    assert parse_date("20140814.0") == date(2014, 8, 14)
    assert parse_date("13/40/2020") is None
    assert parse_date("17-MAR-00") == date(2000, 3, 17)  # Florida DBPR
    assert parse_date("13-apr-87") == date(1987, 4, 13)
    assert parse_date("01-JAN-2019") == date(2019, 1, 1)
    assert parse_date("31-FOO-20") is None and parse_date("31-FEB-20") is None
    assert parse_date("") is None and parse_date(None) is None and parse_date("soon") is None


def test_addresses() -> None:
    csz = AddressSpec(street=("a1", "a2"), city_state_zip="csz")
    a = address_of({"a1": "1 MAIN ST", "a2": "STE 2", "csz": "SAN ANGELO TX 76903-1004"}, csz)
    assert a is not None and (a["line1"], a["city"], a["state"], a["zip5"]) == (
        "1 MAIN ST STE 2", "SAN ANGELO", "TX", "76903")  # fmt: skip
    line = AddressSpec(line="p", city="c")
    a = address_of({"p": "9-17 NW 6TH AVE PORTLAND OR  97209", "c": "PORTLAND"}, line)
    assert a is not None and (a["line1"], a["city"], a["state"], a["zip5"]) == (
        "9 17 NW 6TH AVE", "PORTLAND", "OR", "97209")  # fmt: skip
    a = address_of({"p": "1 A ST, SALEM, OR 97301"}, AddressSpec(line="p"))
    assert a is not None and (a["city"], a["state"]) == ("SALEM", "OR")
    spec = AddressSpec(street=("s",), city="c", state="st", zip="z")
    a = address_of({"s": "1 B ST", "c": "X", "st": "New York", "z": "80020.0"}, spec)
    assert a is not None and (a["state"], a["zip5"]) == ("NY", "80020")
    a = address_of({"s": "1 B ST", "st": "ST. JAMES", "z": "0000"}, spec)
    assert a is not None and a["state"] is None and a["zip5"] is None
    assert address_of({}, spec) is None and address_of({"s": "x"}, None) is None
    with pytest.raises(LicenseConfigError, match="unknown address keys"):
        AddressSpec.parse({"street": "s", "town": "t"})


def test_holder_names() -> None:
    lf = HolderSpec(name=("n",), last_first=True)
    who, parts = holder_of({"n": "Testowner, Bob Carl"}, lf)  # type: ignore[misc]
    assert who == "Testowner, Bob Carl"
    assert (parts["first_name"], parts["middle"], parts["last_name"]) == (
        "Bob",
        "Carl",
        "Testowner",
    )
    _, parts = holder_of({"n": "ACME, LLC"}, lf)  # type: ignore[misc]
    assert parts["last_name"] is None  # an organization is not split
    ps = HolderSpec(parts={"first": "f", "middle": "m", "last": "l", "suffix": "s"})
    who, parts = holder_of({"f": "ANN", "l": "LEE", "s": "JR", "m": ""}, ps)  # type: ignore[misc]
    assert who == "ANN LEE JR" and parts["suffix"] == "JR" and parts["middle"] is None
    assert holder_of({"f": "ANN"}, ps) == ("ANN", dict.fromkeys(
        ("first_name", "middle", "last_name", "suffix")))  # fmt: skip
    for nobody in ("0", "`", " - ", "N/A", "", None):
        assert holder_of({"n": nobody}, lf) is None
    fallback = HolderSpec(name=("org",), parts={"last": "l"})
    assert holder_of({"org": "0", "l": "LEE"}, fallback) == ("LEE", {
        "first_name": None, "middle": None, "last_name": "LEE", "suffix": None})  # fmt: skip
    split = HolderSpec(name=("o",), split=",")
    assert [h[0] for h in holders_of({"o": "Bob  Testowner, Dan Testroe, , 0"}, split)] == [
        "Bob Testowner", "Dan Testroe"]  # fmt: skip


def test_license_record_business_and_holder(tmp_path: Path) -> None:
    cls = _adapter(tmp_path)
    rows = _norm(cls, {"rows": [
        {"num": "7", "dba": "ACE PLUMBING", "holder": "LEE, ANN Q", "kind": "Plumber",
         "status": "Active", "issued": "2001-02-03", "street": "1 A ST", "city": "AUSTIN",
         "st": "TX", "zip": "78701"},
        {"num": "8", "holder": "BAKER CO INC", "kind": "Plumber", "issued": "2099-01-01"},
        {"num": "9", "dba": "0", "holder": "-"},
        {"dba": "NO KEY", "holder": "X"},
    ]})  # fmt: skip
    t = Counter(table for table, _ in rows)
    assert t["source_record"] == 3 and t["business"] == 2 and t["data_issue"] == 1
    biz = {r["sos_id"]: r for tb, r in rows if tb == "business"}
    ace = biz["ZZ:7"]
    assert (ace["name"], ace["status"], ace["formed_on"]) == ("ACE PLUMBING", "Active",
                                                             date(2001, 2, 3))  # fmt: skip
    assert ace["principal_address_id"] is not None
    baker = biz["ZZ:8"]  # no trade name: the holder names the license; future date dropped
    assert baker["name"] == "BAKER CO INC" and baker["org_form"] == "INC"
    assert baker["formed_on"] is None and baker["valid_from"] == AT.date()
    roles = {r["sos_id"]: r for tb, r in rows if tb == "business_role"}
    assert roles["ZZ:7"]["title"] == "LICENSEE: Plumber" and roles["ZZ:7"]["role"] == "other"
    assert roles["ZZ:7"]["valid_from"] == date(2001, 2, 3)
    ann = next(r for tb, r in rows if tb == "party" and r["raw_name"] == "LEE, ANN Q")
    assert (ann["first_name"], ann["middle"], ann["last_name"]) == ("ANN", "Q", "LEE")
    assert ann["address_id"] == ace["principal_address_id"]
    issue = next(r for tb, r in rows if tb == "data_issue")
    assert issue["issue_code"] == "missing_license_name"


def test_rows_sharing_a_record_key_make_one_license(tmp_path: Path) -> None:
    cls = _adapter(
        tmp_path, record_key=["num", "kind"],
        license={**BASE["license"], "latest_by": "issued"},  # type: ignore[dict-item]
        holders=[{"role": "other", "title": "ASSOCIATE", "title_field": "assoc",
                  "with_type": False, "name": "holder"}],
    )  # fmt: skip
    body = {"rows": [
        {"num": "1", "kind": "A", "dba": "OLD NAME", "holder": "ANN LEE", "assoc": "MGR",
         "issued": "2001-01-01"},
        {"num": "1", "kind": "A", "dba": "NEW NAME", "holder": "BO RAY", "assoc": "OWN",
         "issued": "2010-01-01"},
        {"num": "1", "kind": "B", "dba": "OTHER TYPE", "holder": "ANN LEE"},
    ]}  # fmt: skip
    rows = _norm(cls, body)
    biz = {r["sos_id"]: r["name"] for tb, r in rows if tb == "business"}
    assert biz == {"ZZ:1|A": "NEW NAME", "ZZ:1|B": "OTHER TYPE"}  # latest row wins
    titles = sorted((r["sos_id"], r["title"]) for tb, r in rows if tb == "business_role")
    assert titles == [("ZZ:1|A", "MGR"), ("ZZ:1|A", "OWN"), ("ZZ:1|B", "ASSOCIATE")]
    flipped = _norm(cls, {"rows": body["rows"][::-1]})
    assert sorted(map(repr, rows)) == sorted(map(repr, flipped))


def test_related_holders_roles_and_dates(tmp_path: Path) -> None:
    cls = _adapter(tmp_path, holders=[], related=[{
        "dataset": "bbbb-2222", "key": "num",
        "holder": {"role": "other", "title": "OWNER", "with_type": False, "name": "who",
                   "last_first": True},
        "role_field": "t", "role_map": {"President": "officer"},
        "valid_from": "start", "valid_to": "end"}])  # fmt: skip
    rows = _norm(cls, {"rows": [{"num": "5", "dba": "X LLC"}], "bbbb-2222": [
        {"num": "5", "who": "LEE, ANN", "t": "PRESIDENT", "start": "2005-01-01",
         "end": "2004-01-01"},
        {"num": "5", "who": "RAY, BO", "t": "Partner", "start": "2001-01-01",
         "end": "2003-06-30"},
        {"num": "5", "who": "RAY, BO", "t": "Partner", "start": "2010-01-01"},
        {"num": "6", "who": "NOBODY, HERE"},
    ]})  # fmt: skip
    roles = sorted((r["role"], r["title"], str(r["valid_from"]), str(r["valid_to"]))
                   for tb, r in rows if tb == "business_role")  # fmt: skip
    assert roles == [
        ("officer", "PRESIDENT", "2005-01-01", "None"),  # end before start: dropped
        ("other", "Partner", "2001-01-01", "2003-06-30"),
        ("other", "Partner", "2010-01-01", "None"),  # a second term of the same person
    ]
    parties = [r["raw_name"] for tb, r in rows if tb == "party"]
    assert sorted(parties) == ["LEE, ANN", "RAY, BO"]  # one party row per name and role


class FakeSocrata:
    retries = 0
    backoff_s = 0.0

    def __init__(self, data: dict[str, list[dict[str, Any]]]) -> None:
        self.data = data
        self.queries: list[tuple[str, dict[str, str]]] = []

    def sleep(self, s: float) -> None:
        pass

    def get(self, url: str, params: dict[str, str] | None = None) -> Response:
        ds = url.rsplit("/", 1)[-1].removesuffix(".json")
        p = dict(params or {})
        self.queries.append((ds, p))
        rows = self.data.get(ds, [])
        if p.get("$select", "").startswith("distinct"):
            w = p["$where"]
            last = w.split("> '")[1].rstrip("'") if "> '" in w else None
            keys = sorted({r["k"] for r in rows})
            rows = [{"k": k} for k in keys if last is None or k > last][: int(p["$limit"])]
        else:
            off, lim = int(p.get("$offset", "0")), int(p.get("$limit", "50000"))
            rows = rows[off : off + lim]
        return Response(url, 200, json.dumps(rows).encode(), "application/json", AT)


def test_partitions_and_numeric_keys_compare_as_text(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import equity.adapters.licenses as lic

    monkeypatch.setattr(lic, "PLAN_KEYS", 2)
    related = [{"dataset": "bbbb-2222", "key": "acct", "holder": {"name": "who"}}]
    cls = _adapter(tmp_path, key="acct", key_is_number=True, related=related)
    fake = FakeSocrata({"aaaa-1111": [{"k": k} for k in ("10", "11", "12", "20", "21")]})
    parts = list(cls(fake).partitions())  # type: ignore[arg-type]
    assert parts == [{"lo": "10", "hi": "12"}, {"lo": "12", "hi": "21"}, {"lo": "21", "hi": ""}]
    assert fake.queries[0][1]["$where"] == "acct IS NOT NULL"
    assert fake.queries[1][1]["$where"] == "acct::text > '11'"
    fake = FakeSocrata({"aaaa-1111": [{"acct": "10", "dba": "X"}]})
    body = json.loads(cls(fake).fetch(FetchRequest({"lo": "1", "hi": "2"})).content)  # type: ignore[arg-type]
    assert [(ds, q["$where"]) for ds, q in fake.queries] == [
        ("aaaa-1111", "acct::text >= '1' AND acct::text < '2'"),
        ("bbbb-2222", "acct::text >= '1' AND acct::text < '2'")]  # fmt: skip
    assert set(body) == {"portal", "where", "rows", "bbbb-2222"}
    fake = FakeSocrata({"aaaa-1111": [{"acct": "10", "dba": "X"}]})
    cls(fake).fetch(FetchRequest({"lo": "1", "limit": "1"}))  # type: ignore[arg-type]
    assert fake.queries[0][1]["$limit"] == "1"
    assert fake.queries[1][1]["$where"] == "acct::text in ('10')"


def test_health_and_source_row(tmp_path: Path) -> None:
    cls = _adapter(tmp_path)
    assert cls(FakeSocrata({"aaaa-1111": [{"num": "1"}]})).health().ok  # type: ignore[arg-type]
    assert not cls(FakeSocrata({})).health().ok  # type: ignore[arg-type]
    row = cls().source_row()
    assert row["kind"] == "sos" and row["base_url"] == "https://x.test/resource/aaaa-1111.json"


def test_terms_restrictions_and_cost_reach_the_source_row(tmp_path: Path) -> None:
    cls = _adapter(tmp_path, use_restrictions=["no_redistribution", "internal_use_only"],
                   cost_model="fee", robots_checked_on=date(2026, 11, 20))  # fmt: skip
    row = cls().source_row()
    assert row["terms_summary"] == "RESTRICTED[internal_use_only,no_redistribution] test"
    assert row["cost_model"] == "fee" and row["robots_checked_on"] == date(2026, 11, 20)
    assert row["terms_checked_on"] == BASE["checked_on"] and row["access_method"] == "api"
    plain = _adapter(tmp_path, source_id="zz.test.plain")().source_row()
    assert plain["terms_summary"] == "test" and plain["cost_model"] == "free"
    assert plain["robots_checked_on"] == BASE["checked_on"]


class FakeFiles:
    """Files by URL, served whole by get() and by byte range by get_range() (206; 416 past
    the end; the whole file with 200 when `ranges` is off)."""

    retries = 0
    backoff_s = 0.0

    def __init__(self, files: dict[str, bytes], ranges: bool = True) -> None:
        self.files = files
        self.ranges = ranges
        self.calls: list[tuple[str, int, int] | str] = []

    def sleep(self, s: float) -> None:
        pass

    def get(self, url: str, params: dict[str, str] | None = None) -> Response:
        self.calls.append(url)
        if url not in self.files:
            return Response(url, 404, b"", "text/html", AT)
        return Response(url, 200, self.files[url], "text/csv", AT)

    def get_range(self, url: str, first: int, last: int) -> Response:
        self.calls.append((url, first, last))
        data = self.files.get(url)
        if data is None:
            return Response(url, 404, b"", "text/html", AT)
        if not self.ranges:
            return Response(url, 200, data, "text/csv", AT)
        if first >= len(data):
            return Response(url, 416, b"", "text/plain", AT)
        return Response(url, 206, data[first : last + 1], "text/csv", AT)


CSV_URL = "https://x.test/lic.csv"
HEADERLESS = (
    b'"06","CBC","LEE, ANN Q","ACE BUILDERS LLC","1 A ST","AUSTIN","TX","78701",'
    b'"0001","C","01/02/2003"\n'
    b'"06","CGC","RAY, BO","","2 B ST","DALLAS","TX","75201","0002","C",""\n'
    b'"06","CBC","DOE, JO","","3 C ST","WACO","TX","76701","0003","C","17-MAR-99"\n'
)
COLUMNS = ["board", "occ", "holder", "dba", "street", "city", "st", "zip", "num", "status",
           "issued"]  # fmt: skip


def _csv_adapter(tmp_path: Path, **over: Any) -> type[LicenseAdapter]:
    base = {"fetch": "csv", "urls": [CSV_URL], "columns": COLUMNS, "record_key": ["occ", "num"],
            "license": {**BASE["license"], "name": ["dba", "holder"], "type": "occ"},  # type: ignore[dict-item]
            "encoding": "latin-1"}  # fmt: skip
    return _adapter(tmp_path, **{**base, **over})


def test_csv_source_reads_a_headerless_file(tmp_path: Path) -> None:
    cls = _csv_adapter(tmp_path)
    assert cls.access_method == "bulk"
    fake = FakeFiles({CSV_URL: HEADERLESS})
    a = cls(fake)  # type: ignore[arg-type]
    assert list(a.partitions()) == [{"url": CSV_URL}]
    f = a.fetch(FetchRequest({"url": CSV_URL}))
    assert fake.calls == [CSV_URL] and f.request == CSV_URL
    body = json.loads(f.content)
    assert body["url"] == CSV_URL and [r["num"] for r in body["rows"]] == ["0001", "0002", "0003"]
    rows = _norm(cls, body)
    biz = {r["sos_id"]: r for tb, r in rows if tb == "business"}
    assert set(biz) == {"ZZ:CBC|0001", "ZZ:CGC|0002", "ZZ:CBC|0003"}
    assert biz["ZZ:CBC|0001"]["name"] == "ACE BUILDERS LLC"
    assert biz["ZZ:CBC|0001"]["formed_on"] == date(2003, 1, 2)
    assert biz["ZZ:CBC|0003"]["formed_on"] == date(1999, 3, 17)
    ann = next(r for tb, r in rows if tb == "party" and r["raw_name"] == "LEE, ANN Q")
    assert (ann["first_name"], ann["last_name"]) == ("ANN", "LEE")
    row = cls().source_row()
    assert row["base_url"] == CSV_URL and row["access_method"] == "bulk"


def test_csv_fixture_reads_the_first_bytes_and_drops_a_cut_line(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import equity.adapters.licenses as lic

    cls = _csv_adapter(tmp_path)
    monkeypatch.setattr(lic, "FIXTURE_BYTES", len(HEADERLESS) - 5)
    fake = FakeFiles({CSV_URL: HEADERLESS})
    body = json.loads(cls(fake).fetch(FetchRequest({"limit": "5"})).content)  # type: ignore[arg-type]
    assert [r["num"] for r in body["rows"]] == ["0001", "0002"]  # the third line was cut off
    assert fake.calls == [(CSV_URL, 0, len(HEADERLESS) - 6)]
    body = json.loads(cls(fake).fetch(FetchRequest({"limit": "1"})).content)  # type: ignore[arg-type]
    assert len(body["rows"]) == 1
    whole = FakeFiles({CSV_URL: HEADERLESS}, ranges=False)  # ranges ignored: the whole file
    body = json.loads(cls(whole).fetch(FetchRequest({"limit": "5"})).content)  # type: ignore[arg-type]
    assert len(body["rows"]) == 3


def test_csv_header_row_names_the_columns(tmp_path: Path) -> None:
    data = b"\xef\xbb\xbfnum,holder ,dba,occ\n7,ANN LEE,,X\n,NO KEY,,X\n\n8,BO RAY,BR CO,Y\n"
    cls = _csv_adapter(tmp_path, columns=None, encoding="utf-8-sig")
    body = json.loads(cls(FakeFiles({CSV_URL: data})).fetch(FetchRequest({})).content)  # type: ignore[arg-type]
    assert body["rows"][0] == {"num": "7", "holder": "ANN LEE", "dba": "", "occ": "X"}
    assert len(body["rows"]) == 3  # the blank line is skipped
    names = {r["name"] for tb, r in _norm(cls, body) if tb == "business"}
    assert names == {"ANN LEE", "BR CO"}  # the row without a key makes no license


def test_complete_rows_refuses_a_file_cut_off_mid_row(tmp_path: Path) -> None:
    """CSLB's download ends after 150 s with HTTP 200 and no error: a last row with fewer
    cells than the header is a cut-off file, not data (`complete_rows: true`)."""
    whole = b"num,holder,dba,occ\n7,ANN LEE,,X\n8,BO RAY,BR CO,Y\n"
    cut = whole[:-9]  # '8,BO RAY,': two of four cells
    cls = _csv_adapter(tmp_path, columns=None, complete_rows=True)
    body = json.loads(cls(FakeFiles({CSV_URL: whole})).fetch(FetchRequest({})).content)  # type: ignore[arg-type]
    assert [r["num"] for r in body["rows"]] == ["7", "8"]
    with pytest.raises(RuntimeError, match="cut off"):
        cls(FakeFiles({CSV_URL: cut})).fetch(FetchRequest({}))  # type: ignore[arg-type]
    body = json.loads(cls(FakeFiles({CSV_URL: cut})).fetch(FetchRequest({"limit": "1"})).content)  # type: ignore[arg-type]
    assert [r["num"] for r in body["rows"]] == ["7"]  # a fixture reads only the start
    loose = _csv_adapter(tmp_path, columns=None)  # without the flag a short row still loads
    assert (
        len(json.loads(loose(FakeFiles({CSV_URL: cut})).fetch(FetchRequest({})).content)["rows"])
        == 2
    )  # type: ignore[arg-type]


def test_cslb_license_master_maps_the_licensee_and_current_name() -> None:
    cls = next(c for c in all_license_adapters() if c.source_id == "ca.cslb.license_master")
    assert cls.config.complete_rows and cls.config.id_prefix == "CA-CSLB:"
    row = {"LicenseNo": "1", "BusinessName": "BAYSIDE ELECTRIC", "BUS-NAME-2": "M T INC",
           "NAME-TP-2": "Current Name", "FullBusinessName": "M T INC DBA BAYSIDE ELECTRIC",
           "BusinessType": "Corporation", "PrimaryStatus": "CLEAR", "IssueDate": "01/10/2015",
           "MailingAddress": "1 A ST", "City": "BREA", "State": "CA",
           "ZIPCode": "92821"}  # fmt: skip
    sole = {**row, "LicenseNo": "2", "BusinessName": "LEE ANN Q", "BUS-NAME-2": "",
            "NAME-TP-2": "", "FullBusinessName": "ANN Q LEE",
            "BusinessType": "Sole Owner"}  # fmt: skip
    rows = _norm(cls, {"rows": [row, sole]})
    biz = {r["sos_id"]: r for tb, r in rows if tb == "business"}
    assert biz["CA-CSLB:1"]["name"] == "BAYSIDE ELECTRIC"
    assert (biz["CA-CSLB:1"]["status"], biz["CA-CSLB:1"]["formed_on"]) == (
        "CLEAR",
        date(2015, 1, 10),
    )
    assert biz["CA-CSLB:2"]["name"] == "LEE ANN Q"
    parties = {r["party_id"]: r["raw_name"] for tb, r in rows if tb == "party"}
    roles = sorted((r["sos_id"], r["title"], parties[r["party_id"]])
                   for tb, r in rows if tb == "business_role")  # fmt: skip
    assert roles == [("CA-CSLB:1", "CURRENT NAME", "M T INC"),
                     ("CA-CSLB:1", "LICENSEE: Corporation", "M T INC DBA BAYSIDE ELECTRIC"),
                     ("CA-CSLB:2", "LICENSEE: Sole Owner", "ANN Q LEE")]  # fmt: skip


def _name(last: str, first: str, middle: str = "") -> str:
    return (last.ljust(35) + first.ljust(15) + middle).rstrip()


def test_cslb_personnel_writes_dated_roles_on_the_license_master_business() -> None:
    """One row per person: parallel '|' pieces are one association each, dated; an AKA name
    holds the same roles titled 'AKA: ...'; a fixed-width name is cut into parts; no business
    row (the License Master writes it under the same CA-CSLB: id)."""
    cls = next(c for c in all_license_adapters() if c.source_id == "ca.cslb.personnel")
    assert cls.config.complete_rows and cls.config.roles_for == "ca.cslb.license_master"
    officer = {"LIC-NO": "1", "Name-TP": "Principal", "Name": _name("LEE", "ANN PATRICIAJO", "Q"),
               "EMP-Titl-CDE": "Officer| Responsible Managing Officer| Responsible Managing "
                               "Officer", "CL-CDE": "| C57| HIC", "CL-CDE-STAT": "| N| N",
               "ASSN-DT": "03/05/2003| 04/30/2003| 04/30/2003",
               "DIS-ASSN-DT": "04/30/2003| 11/28/2011| 01/01/2004",
               "SURETY-TP": "Qualifiers Bond", "BOND-NO": "77", "BOND-AMT": "12500"}  # fmt: skip
    aka = {"LIC-NO": "1", "Name-TP": "Principal| AKA",
           "Name": _name("RAY", "BO") + "| " + _name("KAY", "BO"),
           "EMP-Titl-CDE": "Responsible Managing Employee", "CL-CDE": "B",
           "ASSN-DT": "11/28/2011", "DIS-ASSN-DT": ""}  # fmt: skip
    entity = {"LIC-NO": "2", "Name-TP": "Business", "Name": "BAYSIDE HOLDINGS LLC",
              "EMP-Titl-CDE": "LLC Member", "ASSN-DT": "06/14/2024"}  # fmt: skip
    rows = _norm(cls, {"rows": [officer, aka, entity]})
    assert not [r for tb, r in rows if tb in ("business", "address")]
    parties = {r["party_id"]: r for tb, r in rows if tb == "party"}
    ann = next(p for p in parties.values() if p["last_name"] == "LEE")
    assert (ann["raw_name"], ann["first_name"], ann["middle"]) == (
        "LEE ANN PATRICIAJO Q", "ANN PATRICIAJO", "Q")  # fmt: skip
    roles = sorted((r["sos_id"], parties[r["party_id"]]["raw_name"], r["title"],
                    r["valid_from"], r["valid_to"])
                   for tb, r in rows if tb == "business_role")  # fmt: skip
    assert roles == [
        ("CA-CSLB:1", "KAY BO", "AKA: Responsible Managing Employee: B", date(2011, 11, 28), None),
        ("CA-CSLB:1", "LEE ANN PATRICIAJO Q", "Officer", date(2003, 3, 5), date(2003, 4, 30)),
        # C57 and HIC from one day are one role row; the raw record keeps both.
        ("CA-CSLB:1", "LEE ANN PATRICIAJO Q", "Responsible Managing Officer: C57",
         date(2003, 4, 30), date(2011, 11, 28)),
        ("CA-CSLB:1", "RAY BO", "Responsible Managing Employee: B", date(2011, 11, 28), None),
        ("CA-CSLB:2", "BAYSIDE HOLDINGS LLC", "LLC Member", date(2024, 6, 14), None),
    ]  # fmt: skip
    keys = sorted(r["record_key"] for tb, r in rows if tb == "source_record")
    assert keys == ["1", "2"]  # one record per license, every column of its rows kept raw


def test_holder_pieces_cross_groups_and_filter() -> None:
    spec = HolderSpec.parse({"name": "n", "each": [["t", "n"], ["a", "b"]],
                             "unless": {"t": "AKA"}})  # fmt: skip
    got = spec.pieces({"t": "P| AKA", "n": "X| Y", "a": "1| 2| 3", "b": "q", "z": "keep"})
    assert [(p["n"], p["a"], p["b"], p["z"]) for p in got] == [
        ("X", "1", "q", "keep"), ("X", "2", "", "keep"), ("X", "3", "", "keep")]  # fmt: skip
    assert HolderSpec.parse({"name": "n"}).pieces({"n": "A| B"}) == [{"n": "A| B"}]
    fixed = HolderSpec.parse({"name": "n", "widths": [["last", 5], ["first", 4]]})
    parts = {"first_name": "BO", "middle": None, "last_name": "LEE", "suffix": None}
    assert holder_of({"n": "LEE  BO  EXTRA"}, fixed) == ("LEE BO", parts)
    assert holder_of({"n": "ACME INC"}, fixed) == ("ACME INC", dict.fromkeys(parts))


def test_csv_byte_windows_cover_the_file_once(tmp_path: Path) -> None:
    data = b"num,holder,occ\n" + b"".join(b"%d,P%d,X\n" % (i, i) for i in range(1, 41))
    cls = _csv_adapter(tmp_path, columns=None, encoding="utf-8", chunk_bytes=50)
    fake = FakeFiles({CSV_URL: data})
    a = cls(fake)  # type: ignore[arg-type]
    parts = list(a.partitions())
    assert [p["lo"] for p in parts] == [str(n) for n in range(0, len(data), 50)]
    got: list[str] = []
    for p in parts:
        f = a.fetch(FetchRequest(p))
        assert f.request == f"{CSV_URL}#bytes={p['lo']}-{int(p['hi']) - 1}"
        got += [r["num"] for r in json.loads(f.content)["rows"]]
    assert got == [str(i) for i in range(1, 41)]
    past = json.loads(a.fetch(FetchRequest({"url": CSV_URL, "lo": "5000", "hi": "5050"})).content)
    assert past["rows"] == []  # 416: the window starts past the end
    flat = cls(FakeFiles({CSV_URL: data}, ranges=False))  # type: ignore[arg-type]
    assert list(flat.partitions()) == [{"url": CSV_URL}]
    whole = flat.fetch(FetchRequest({"url": CSV_URL, "lo": "0", "hi": "60"}))
    assert [r["num"] for r in json.loads(whole.content)["rows"]][:3] == ["1", "2", "3"]
    with pytest.raises(RuntimeError, match="HTTP 404"):
        a.fetch(FetchRequest({"url": "https://x.test/missing.csv", "lo": "0", "hi": "50"}))
    with pytest.raises(LicenseConfigError, match="RangeClient"):
        list(cls(FakeSocrata({})).partitions())  # type: ignore[arg-type]


ZIP_URL = "https://x.test/list.zip"


def _zipped(name: str, data: bytes) -> bytes:
    import io
    import zipfile

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("other.txt", b"not this one\n")
        zf.writestr(name, data)
    return buf.getvalue()


def test_zip_member_windows_cover_the_member_once(tmp_path: Path) -> None:
    data = b"num,holder,occ\n" + b"".join(b"%d,P%d,X\n" % (i, i) for i in range(1, 41))
    cls = _csv_adapter(tmp_path, urls=[ZIP_URL], columns=None, encoding="utf-8",
                       chunk_bytes=50, zip_member="LIST.CSV")  # fmt: skip
    fake = FakeFiles({ZIP_URL: _zipped("dir/list.csv", data)})
    a = cls(fake)  # type: ignore[arg-type]
    parts = list(a.partitions())
    assert [p["lo"] for p in parts] == [str(n) for n in range(0, len(data), 50)]
    got: list[str] = []
    for p in parts:
        got += [r["num"] for r in json.loads(a.fetch(FetchRequest(p)).content)["rows"]]
    assert got == [str(i) for i in range(1, 41)]
    assert fake.calls == [ZIP_URL]  # downloaded once, never by range
    body = json.loads(cls(fake).fetch(FetchRequest({"limit": "3"})).content)  # type: ignore[arg-type]
    assert [r["num"] for r in body["rows"]] == ["1", "2", "3"]
    whole = _csv_adapter(tmp_path, source_id="zz.test.whole", urls=[ZIP_URL], columns=None,
                         encoding="utf-8", zip_member="list.csv")  # fmt: skip
    assert list(whole(fake).partitions()) == [{"url": ZIP_URL}]  # type: ignore[arg-type]
    missing = _csv_adapter(tmp_path, source_id="zz.test.missing", urls=[ZIP_URL],
                           zip_member="nope.csv")  # fmt: skip
    with pytest.raises(RuntimeError, match="no member"):
        missing(fake).fetch(FetchRequest({}))  # type: ignore[arg-type]
    with pytest.raises(RuntimeError, match="HTTP 404"):
        missing(FakeFiles({})).fetch(FetchRequest({}))  # type: ignore[arg-type]


def test_overflow_cells_rejoin_the_name_and_derived_columns(tmp_path: Path) -> None:
    data = (b"num\tholder\tdba\tocc\tkind\n"
            b"1\t\tACME REALTY\tLLC\tX\tCorporation\n"
            b"2\tLEE, ANN\t\tX\tSalesperson\n")  # fmt: skip
    cls = _csv_adapter(
        tmp_path, columns=None, encoding="utf-8", delimiter="\t",
        overflow={"into": "dba", "sep": " "},
        derived={"corp": {"join": ["dba", "occ"], "sep": "/", "when": {"kind": ["corporation"]}},
                 "person": {"join": ["holder"], "unless": {"kind": "Corporation"}}},
        license={**BASE["license"], "name": ["corp", "person"], "type": "kind"},  # type: ignore[dict-item]
    )  # fmt: skip
    body = json.loads(cls(FakeFiles({CSV_URL: data})).fetch(FetchRequest({})).content)  # type: ignore[arg-type]
    assert body["rows"][0] == {"num": "1", "holder": "", "dba": "ACME REALTY LLC", "occ": "X",
                               "kind": "Corporation"}  # fmt: skip
    names = {r["sos_id"]: r["name"] for tb, r in _norm(cls, body) if tb == "business"}
    assert names == {"ZZ:X|1": "ACME REALTY LLC/X", "ZZ:X|2": "LEE, ANN"}


def test_csv_health(tmp_path: Path) -> None:
    cls = _csv_adapter(tmp_path)
    assert cls(FakeFiles({CSV_URL: HEADERLESS})).health().ok  # type: ignore[arg-type]
    gone = cls(FakeFiles({})).health()  # type: ignore[arg-type]
    assert not gone.ok and "404" in gone.detail
    empty = cls(FakeFiles({CSV_URL: b"\n \n"})).health()  # type: ignore[arg-type]
    assert not empty.ok and empty.detail == "no rows"


def test_fixtures_normalize_to_licenses_with_holders() -> None:
    for cls in all_license_adapters():
        for path in sorted((FIX / cls.source_id).glob("*.json")):
            f = Fetched(cls.source_id, path.as_uri(), AT, 200, path.read_bytes(), "")
            tables = Counter(r.table for r in cls().normalize(f))
            if cls.config.roles_for is not None:  # roles on another source's businesses
                assert tables["business"] == 0 and tables["business_role"] > 0, cls.source_id
                assert tables["party"] > 0, cls.source_id
                continue
            assert tables["business"] > 0, cls.source_id
            assert tables["business_role"] >= tables["business"] * 0.5, cls.source_id
            assert tables["party"] > 0, cls.source_id


def test_chicago_owners_map_to_roles() -> None:
    cls = next(c for c in all_license_adapters() if c.source_id == "il.chicago.business_licenses")
    path = next((FIX / cls.source_id).glob("*.json"))
    f = Fetched(cls.source_id, path.as_uri(), AT, 200, path.read_bytes(), "")
    roles = Counter(r.row["role"] for r in cls().normalize(f) if r.table == "business_role")
    assert roles["officer"] > 0 and roles["other"] > 0


# -- ArcGIS layers, "C/O" cells and printed titles -------------------------------------------------

LAYER = "https://x.test/arcgis/rest/services/Lic/FeatureServer/0"
ARC = {
    "fetch": "arcgis", "urls": [LAYER], "columns": ["num", "dba", "owner", "issued"],
    "portal": None, "dataset": None, "chunk_rows": 2, "license": {"name": "dba",
                                                                  "issued_on": "issued"},
    "holders": [
        {"role": "other", "title": "OWNER", "name": "owner", "with_type": False,
         "cut": {"at": "C/O", "keep": "before"}},
        {"role": "other", "title": "CARE OF", "name": "owner", "last_first": True,
         "with_type": False, "cut": {"at": "C/O", "keep": "after"},
         "titles": {"sep": " ", "words": {"PRES": "officer", "MGR": "manager"}}},
    ],
    "pii_fields": ["owner", "dba"],
}  # fmt: skip
ROWS = [
    ("L1", "TEST ONE", "TESTCO ALPHA INC C/O TESTOWNER, ANN Q PRES", 1_735_689_600_000),
    ("L2", "TEST TWO", "TESTOWNER BETA", -86_400_000),
    ("L2", "TEST TWO", "TESTCO GAMMA LLC C/O TESTOWNER DELTA MGR", -86_400_000),
    ("L2", "TEST TWO", "TESTCO GAMMA LLC C/O TESTOWNER EPSILON BOSS", None),
    ("L3", "TEST THREE", "C/O TESTOWNER ZETA", None),
]


class Layer:
    """An ArcGIS layer of ROWS that answers counts, ordered pages and key ranges."""

    retries = 0
    backoff_s = 0.0

    def __init__(self) -> None:
        self.asked: list[dict[str, str]] = []
        self.keyless = 0  # rows with no key, counted only by "1=1"
        self.fields = ["OID", "num", "dba", "owner", "issued", "phone"]

    def sleep(self, _s: float) -> None:
        return None

    def get(self, url: str, params: Any = None) -> Response:
        p = dict(params or {})
        self.asked.append(p)
        if not url.endswith("/query"):
            types = {"OID": "esriFieldTypeOID", "issued": "esriFieldTypeDate"}
            meta = {"objectIdField": "OID", "maxRecordCount": 2,
                    "fields": [{"name": f, "type": types.get(f, "esriFieldTypeString")}
                               for f in self.fields]}  # fmt: skip
            return Response(url, 200, json.dumps(meta).encode(), "application/json", AT)
        rows = [dict(zip(("num", "dba", "owner", "issued"), r, strict=True)) for r in ROWS]
        for part in p["where"].split(" AND "):
            if " >= " in part:
                rows = [r for r in rows if r["num"] >= part.split("'")[1]]
            elif " < " in part:
                rows = [r for r in rows if r["num"] < part.split("'")[1]]
        if p.get("returnCountOnly"):
            return Response(
                url,
                200,
                json.dumps(
                    {"count": len(rows) + (self.keyless if p["where"] == "1=1" else 0)}
                ).encode(),
                "application/json",
                AT,
            )
        at, n = int(p["resultOffset"]), int(p["resultRecordCount"])
        want = p["outFields"].split(",")
        body = {"features": [{"attributes": {k: r[k] for k in want}} for r in rows[at : at + n]],
                "exceededTransferLimit": at + n < len(rows)}  # fmt: skip
        return Response(url, 200, json.dumps(body).encode(), "application/json", AT)


def test_an_arcgis_row_gives_a_company_a_person_and_a_role(tmp_path: Path) -> None:
    layer = Layer()
    a = _adapter(tmp_path, **ARC)(layer)  # type: ignore[arg-type]
    parts = list(a.partitions())
    # L2's three rows stay together although a range is about two rows
    assert [(p["lo"], p["hi"]) for p in parts] == [("L1", "L2"), ("L2", "L3"), ("L3", "")]
    out = [r for p in parts for r in a.normalize(a.fetch(FetchRequest(p)))]
    firms = {r.row["sos_id"]: r.row for r in out if r.table == "business"}
    assert set(firms) == {"ZZ:L1", "ZZ:L2", "ZZ:L3"}
    assert firms["ZZ:L1"]["formed_on"] == date(2025, 1, 1)
    who = {r.row["party_id"]: r.row for r in out if r.table == "party"}
    roles = sorted((r.row["sos_id"], who[r.row["party_id"]]["raw_name"], r.row["role"],
                    r.row["title"]) for r in out if r.table == "business_role")  # fmt: skip
    assert roles == [
        ("ZZ:L1", "TESTCO ALPHA INC", "other", "OWNER"),
        ("ZZ:L1", "TESTOWNER, ANN Q", "officer", "PRES"),
        ("ZZ:L2", "TESTCO GAMMA LLC", "other", "OWNER"),
        ("ZZ:L2", "TESTOWNER BETA", "other", "OWNER"),
        ("ZZ:L2", "TESTOWNER DELTA", "manager", "MGR"),
        ("ZZ:L2", "TESTOWNER EPSILON BOSS", "other", "CARE OF"),  # BOSS is not a listed title
        ("ZZ:L3", "TESTOWNER ZETA", "other", "CARE OF"),
    ]
    ann = next(p for p in who.values() if p["raw_name"] == "TESTOWNER, ANN Q")
    assert (ann["first_name"], ann["middle"], ann["last_name"]) == ("ANN", "Q", "TESTOWNER")
    assert not any("phone" in p.get("outFields", "") for p in layer.asked)
    assert a.health().ok and a.source_row()["access_method"] == "arcgis"


def test_a_layer_that_lost_a_field_or_a_key_is_refused(tmp_path: Path) -> None:
    layer = Layer()
    layer.keyless = 1
    with pytest.raises(RuntimeError, match="1 rows have no num"):
        list(_adapter(tmp_path, **ARC)(layer).partitions())  # type: ignore[arg-type]
    layer = Layer()
    layer.fields.remove("owner")
    a = _adapter(tmp_path, **ARC)(layer)  # type: ignore[arg-type]
    with pytest.raises(RuntimeError, match=r"no field \['owner'\]"):
        list(a.partitions())
    assert not a.health().ok


@pytest.mark.parametrize(
    ("change", "problem"),
    [
        ({"columns": ["num", "Phone_No"]}, "never ask for phone"),
        ({"columns": ["num", "EMail"]}, "never ask for phone"),
        ({"columns": ["dba"]}, "the key among them"),
        ({"holders": [{"name": "owner", "cut": {"at": "C/O"}}]}, "cut is"),
        ({"holders": [{"name": "owner", "titles": {"sep": "-", "words": {"X": "boss"}}}]},
         "titles is"),
        ({"holders": [{"parts": {"last": "dba"}, "cut": {"at": "C/O", "keep": "after"}}]},
         "work on name columns"),
    ],
)  # fmt: skip
def test_bad_arcgis_configs_are_refused(
    tmp_path: Path, change: dict[str, Any], problem: str
) -> None:
    with pytest.raises(LicenseConfigError, match=problem):
        _adapter(tmp_path, **{**ARC, **change})


def test_several_titles_are_split_only_when_every_one_is_listed() -> None:
    spec = HolderSpec.parse({"name": "n", "last_first": True, "titles": {
        "sep": " - ", "words": {"MANAGER": "manager", "MANAGING MEMBER": "manager"}}})  # fmt: skip
    got, row = spec.titled({"n": "TESTOWNER, ANN - Manager, Managing Member, Manager"})
    assert (row["n"], got.role, got.title) == (
        "TESTOWNER, ANN", "manager", "MANAGER, MANAGING MEMBER")  # fmt: skip
    comma = HolderSpec.parse({"name": "n", "titles": {
        "sep": ",", "words": {"PRESIDENT": "officer", "OWNER": "member"}}})  # fmt: skip
    got, row = comma.titled({"n": "ANN TESTOWNER, President, Owner"})
    assert (row["n"], got.role, got.title) == ("ANN TESTOWNER", "officer", "PRESIDENT, OWNER")
    assert comma.titled({"n": "TESTOWNER, JR"})[1]["n"] == "TESTOWNER, JR"
    for cell in ("TESTCO - WEST", "TESTOWNER, ANN - Manager, Wizard", "TESTOWNER"):
        got, row = spec.titled({"n": cell})
        assert row["n"] == cell and got.title is None
    assert spec.titled({"n": None})[0] is spec


def test_a_company_in_the_last_name_column_has_no_name_parts() -> None:
    spec = HolderSpec.parse({"parts": {"first": "f", "last": "l"}})
    got = holder_of({"l": "TESTCO ALPHA LLC"}, spec)
    assert got is not None and got[0] == "TESTCO ALPHA LLC" and got[1]["last_name"] is None
    person = holder_of({"f": "ANN", "l": "TESTOWNER"}, spec)
    assert person is not None and person[1]["last_name"] == "TESTOWNER"


def test_a_fixture_keeps_the_mark_and_the_title_but_no_name(tmp_path: Path) -> None:
    cls = _adapter(tmp_path, **ARC)
    rows = [{"num": n, "dba": d, "owner": o, "issued": None} for n, d, o, _ in ROWS]
    out = json.loads(cls.scrub_fixture(canonical_json({"rows": rows})))["rows"]
    assert " C/O TESTOWNER " in out[0]["owner"] and out[0]["owner"].endswith(" PRES")
    text = json.dumps(out)
    assert not any(x in text for x in ("ALPHA", "ANN", "BETA", "DELTA", "ZETA", "TEST ONE"))


def test_oregon_officers_join_the_registry_business() -> None:
    cls = next(c for c in all_license_adapters() if c.source_id == "or.sos.nonprofit_officers")
    path = next((FIX / cls.source_id).glob("*.json"))
    out = list(cls().normalize(Fetched(cls.source_id, "x", AT, 200, path.read_bytes(),
                                       "application/json")))  # fmt: skip
    roles = [r.row for r in out if r.table == "business_role"]
    assert roles and {r["role"] for r in roles} == {"officer"}
    assert {r["title"] for r in roles} == {"PRESIDENT", "SECRETARY"}
    printed = {r["registry_number"] for r in json.loads(path.read_bytes())["rows"]}
    assert {r["sos_id"] for r in roles} <= printed  # the registry's own id, no prefix
    assert not any(r.table == "business" for r in out)


def test_a_line_printed_before_the_header_is_skipped(tmp_path: Path) -> None:
    text = b'"Updated Sunday"\nnum,dba,holder\n1,TEST ONE,"TESTOWNER, ANN"\n\n'
    over: dict[str, Any] = {"fetch": "csv", "urls": ["https://x.test/f.csv"], "portal": None,
                            "dataset": None, "skip_lines": 1}  # fmt: skip

    class File:
        def get(self, url: str, params: Any = None) -> Response:
            return Response(url, 200, text, "text/csv", AT)

    a = _adapter(tmp_path, **over)(File())  # type: ignore[arg-type]
    (part,) = a.partitions()
    rows = json.loads(a.fetch(FetchRequest(part)).content)["rows"]
    assert rows == [{"num": "1", "dba": "TEST ONE", "holder": "TESTOWNER, ANN"}]
    with pytest.raises(LicenseConfigError, match="skip_lines"):
        _adapter(tmp_path, **{**over, "chunk_bytes": 100})


def test_a_person_with_two_offices_keeps_both_titles_when_asked(tmp_path: Path) -> None:
    rows = [{"num": "1", "dba": "TEST ONE", "holder": "TESTOWNER, ANN", "office": o}
            for o in ("PRESIDENT", "SECRETARY", "PRESIDENT")]  # fmt: skip
    over: dict[str, Any] = {
        "license": {"name": "dba"},
        "holders": [
            {"role": "officer", "title_field": "office", "name": "holder", "with_type": False}
        ],
    }
    f = Fetched("zz.test.licenses", "x", AT, 200, canonical_json({"rows": rows}), "")

    def titles(**more: Any) -> list[str]:
        got = _adapter(tmp_path, **over, **more)().normalize(f)
        return [r.row["title"] for r in got if r.table == "business_role"]

    assert titles() == ["PRESIDENT"]  # lists stored before stay as they were
    assert titles(join_titles=True) == ["PRESIDENT; SECRETARY"]
