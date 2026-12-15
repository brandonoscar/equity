"""USPTO trademark owners, patent and trademark assignments (equity.adapters.federal.uspto)."""

from __future__ import annotations

import json
import zipfile
from datetime import UTC, date, datetime
from pathlib import Path

import pytest

from equity.adapters.base import Fetched, FetchRequest
from equity.adapters.federal.bulk_zip import DownloadClient
from equity.adapters.federal.uspto import (
    ODP_FILES,
    RouteRefused,
    USPTOPatentAssignments,
    USPTOTrademarkAssignments,
    USPTOTrademarkOwners,
    patent_assignments,
    split_last_first,
    trademark_assignments,
    trademark_cases,
)
from equity.adapters.rows import canonical_json

AT = datetime(2026, 11, 25, tzinfo=UTC)

TM = b"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE trademark-applications-daily SYSTEM "trademark-applications-daily-v2.dtd">
<trademark-applications-daily><version><version-no>2.0</version-no></version>
<application-information><file-segments><action-keys><action-key>TS</action-key>
<case-file><serial-number>99000001</serial-number><registration-number>0000000</registration-number>
 <transaction-date>20251124</transaction-date>
 <case-file-header><filing-date>20251120</filing-date><status-code>630</status-code>
  <mark-identification>WIDGETRY</mark-identification></case-file-header>
 <case-file-owners>
  <case-file-owner><entry-number>01</entry-number><party-type>10</party-type>
   <nationality><state>DE</state><country>US</country></nationality>
   <legal-entity-type-code>03</legal-entity-type-code><party-name>ACME WIDGETS INC.</party-name>
   <address-1>1 MAIN ST</address-1><address-2>STE 2</address-2><city>SAN JOSE</city>
   <state>CA</state><country>US</country><postcode>95101</postcode></case-file-owner>
 </case-file-owners></case-file>
<case-file><serial-number>99000002</serial-number>
 <case-file-header><filing-date>20251121</filing-date></case-file-header>
 <case-file-owners>
  <case-file-owner><entry-number>01</entry-number><party-type>10</party-type>
   <legal-entity-type-code>01</legal-entity-type-code><party-name>Ann Lee</party-name>
   <address-1>9 ELM RD</address-1><city>AUSTIN</city><state>TX</state>
   <postcode>78701-1111</postcode><dba-aka-text>DBA Lee Bakery</dba-aka-text></case-file-owner>
  <case-file-owner><entry-number>02</entry-number><party-type>10</party-type>
   <legal-entity-type-code>01</legal-entity-type-code><party-name>Bob Ray</party-name>
   <address-1>9 ELM RD</address-1><city>AUSTIN</city><state>TX</state>
   <postcode>78701</postcode></case-file-owner>
 </case-file-owners></case-file>
<case-file><serial-number>99000003</serial-number><case-file-owners/></case-file>
</action-keys></file-segments></application-information></trademark-applications-daily>"""

PA = b"""<?xml version="1.0" encoding="UTF-8"?>
<us-patent-assignments dtd-version="0.8"><patent-assignments>
<patent-assignment><assignment-record><reel-no>71234</reel-no><frame-no>567</frame-no>
  <last-update-date><date>20251121</date></last-update-date><purge-indicator>N</purge-indicator>
  <recorded-date><date>20251120</date></recorded-date><page-count>3</page-count>
  <conveyance-text>ASSIGNMENT OF ASSIGNORS INTEREST (SEE DOCUMENT FOR DETAILS).</conveyance-text>
 </assignment-record>
 <patent-assignors>
  <patent-assignor><name>DOE, JOHN Q.</name>
   <execution-date><date>20251101</date></execution-date></patent-assignor>
  <patent-assignor><name>ROE, JANE</name>
   <execution-date><date>20251102</date></execution-date></patent-assignor>
 </patent-assignors>
 <patent-assignees><patent-assignee><name>ACME WIDGETS INC.</name><address-1>1 MAIN ST</address-1>
  <city>SAN JOSE</city><state>CA</state><postcode>95101</postcode></patent-assignee>
 </patent-assignees>
 <patent-properties><patent-property>
  <document-id><country>US</country><doc-number>18123456</doc-number><kind>X0</kind>
   <date>20230101</date></document-id>
  <invention-title lang="en">WIDGET</invention-title></patent-property></patent-properties>
</patent-assignment>
<patent-assignment><assignment-record><reel-no>71234</reel-no><frame-no>600</frame-no>
  <recorded-date><date>20251120</date></recorded-date>
  <conveyance-text>SECURITY INTEREST (SEE DOCUMENT FOR DETAILS).</conveyance-text>
 </assignment-record>
 <patent-assignors><patent-assignor><name>ACME WIDGETS INC.</name></patent-assignor>
 </patent-assignors>
 <patent-assignees><patent-assignee><name>FIRST BANK, N.A.</name><city>BOSTON</city>
  <state>MA</state><postcode>02110</postcode></patent-assignee></patent-assignees>
</patent-assignment>
<patent-assignment><assignment-record><reel-no>1</reel-no><frame-no>1</frame-no>
  <purge-indicator>Y</purge-indicator></assignment-record></patent-assignment>
</patent-assignments></us-patent-assignments>"""


def _zip(path: Path, member: str, data: bytes) -> Path:
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(member, data)
    return path


def _rows(cls: type, records: list[dict[str, object]]) -> list[tuple[str, dict[str, object]]]:
    fetched = Fetched(cls.source_id, "x", AT, None,  # type: ignore[attr-defined]
                      canonical_json({"records": records}), "application/json")  # fmt: skip
    return [(r.table, dict(r.row)) for r in cls().normalize(fetched)]


def test_trademark_owners(tmp_path: Path) -> None:
    src = _zip(tmp_path / "apc251124.zip", "apc251124.xml", TM)
    cases = trademark_cases(src)
    assert [c["serial_number"] for c in cases] == ["99000001", "99000002"]  # no owners: skipped
    assert trademark_cases(src, 1)[0]["mark"] == "WIDGETRY"
    out = _rows(USPTOTrademarkOwners, cases)
    biz = {r["sos_id"]: r for t, r in out if t == "business"}
    assert set(biz) == {"USPTO-TM:99000001:10-01", "USPTO-TM:99000002:10-01"}
    acme = biz["USPTO-TM:99000001:10-01"]
    assert acme["name"] == "ACME WIDGETS INC." and acme["valid_from"] == date(2025, 11, 20)
    assert acme["jurisdiction"] == "06"
    assert biz["USPTO-TM:99000002:10-01"]["name"] == "Lee Bakery"  # the dba, prefix dropped
    (role,) = [r for t, r in out if t == "business_role"]
    assert role["title"] == "trademark owner (individual)"
    people = {r["raw_name"]: r for t, r in out if t == "party"}
    assert set(people) == {"Ann Lee", "Bob Ray"}
    assert all(p["party_kind"] == "person" and p["address_id"] for p in people.values())
    lines = {r["line1"] for t, r in out if t == "address"}
    assert "1 MAIN ST STE 2" in lines


def test_patent_assignments(tmp_path: Path) -> None:
    src = _zip(tmp_path / "ad20251124.zip", "ad20251124.xml", PA)
    recs = patent_assignments(src)
    assert len(recs) == 3 and len(patent_assignments(src, 1)) == 1
    assert recs[0]["properties"][0]["documents"][0]["doc_number"] == "18123456"
    out = _rows(USPTOPatentAssignments, recs)
    biz = {r["sos_id"]: r for t, r in out if t == "business"}
    assert set(biz) == {"USPTO-PA:071234-0567:1", "USPTO-PA:071234-0600:1"}  # purged: skipped
    roles = [r for t, r in out if t == "business_role"]
    # Inventors assigning to their company are tied to it; a security interest ties nobody.
    assert {(r["sos_id"], r["title"]) for r in roles} == {
        ("USPTO-PA:071234-0567:1", "patent assignor")
    }
    assert len(roles) == 2
    people = {r["raw_name"]: r for t, r in out if t == "party"}
    doe = people["DOE, JOHN Q."]
    assert (doe["party_kind"], doe["first_name"], doe["middle"], doe["last_name"]) == (
        "person", "JOHN", "Q.", "DOE")  # fmt: skip
    assert "ACME WIDGETS INC." in people  # the security-interest assignor, without a role
    assert split_last_first("FIRST BANK, N.A.") == {}


TA = b"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE trademark-assignments SYSTEM "trademark-assignments-v0-4.dtd">
<trademark-assignments><action-key-code>DA</action-key-code>
<transaction-date><date>20251124</date></transaction-date><assignment-information>
<assignment-entry><assignment><reel-no>9447</reel-no><frame-no>371</frame-no>
  <last-update-date><date>20251124</date></last-update-date><purge-indicator>N</purge-indicator>
  <date-recorded><date>20251120</date></date-recorded><page-count>4</page-count>
  <correspondent><person-or-organization-name>LAW OFFICE LLP</person-or-organization-name>
  </correspondent><conveyance-text>ASSIGNS THE ENTIRE INTEREST</conveyance-text></assignment>
 <assignors><assignor><person-or-organization-name>OLD MARKS LLC</person-or-organization-name>
   <execution-date><date>20251101</date></execution-date>
   <legal-entity-text>LIMITED LIABILITY COMPANY</legal-entity-text></assignor></assignors>
 <assignees><assignee><person-or-organization-name>NEW BRANDS INC.</person-or-organization-name>
   <address-1>1 MAIN ST</address-1><address-2>STE 2</address-2><city>COLUMBUS</city>
   <state>OH</state><country-name>UNITED STATES</country-name><postcode>43215</postcode>
   <legal-entity-text>CORPORATION</legal-entity-text></assignee></assignees>
 <properties><property><serial-no>99000001</serial-no><registration-no>7000001</registration-no>
  <trademark-law-treaty-property><tlt-mark-name>WIDGETRY</tlt-mark-name>
  </trademark-law-treaty-property></property></properties></assignment-entry>
<assignment-entry><assignment><reel-no>9447</reel-no><frame-no>400</frame-no>
  <date-recorded>20251120</date-recorded><conveyance-text>SECURITY INTEREST</conveyance-text>
  </assignment>
 <assignors><assignor><person-or-organization-name>DOE, JOHN</person-or-organization-name>
   <legal-entity-text>INDIVIDUAL</legal-entity-text></assignor></assignors>
 <assignees><assignee><person-or-organization-name>FIRST BANK</person-or-organization-name>
   <city>BOSTON</city><state>MA</state><postcode>02110</postcode>
   <legal-entity-text>NATIONAL BANKING ASSOCIATION</legal-entity-text></assignee></assignees>
 <properties><property><serial-no>99000002</serial-no></property></properties>
</assignment-entry>
<assignment-entry><assignment><reel-no>1</reel-no><frame-no>1</frame-no>
  <purge-indicator>Y</purge-indicator></assignment></assignment-entry>
</assignment-information></trademark-assignments>"""


def test_trademark_assignments(tmp_path: Path) -> None:
    src = _zip(tmp_path / "asb251124.zip", "asb251124.xml", TA)
    recs = trademark_assignments(src)
    assert len(recs) == 3 and len(trademark_assignments(src, 1)) == 1
    first = recs[0]
    assert (first["date_recorded"], first["properties"][0]) == ("20251120", {
        "serial_no": "99000001", "registration_no": "7000001", "mark": "WIDGETRY"})  # fmt: skip
    assert first["assignors"][0]["execution_date"] == "20251101"
    assert recs[1]["date_recorded"] == "20251120"  # a date given as plain text
    out = _rows(USPTOTrademarkAssignments, recs)
    biz = {r["sos_id"]: r for t, r in out if t == "business"}
    assert set(biz) == {"USPTO-TA:009447-0371:1", "USPTO-TA:009447-0400:1"}  # purged: skipped
    assert biz["USPTO-TA:009447-0371:1"]["valid_from"] == date(2025, 11, 20)
    assert biz["USPTO-TA:009447-0371:1"]["jurisdiction"] == "39"
    roles = [r for t, r in out if t == "business_role"]
    # The entire interest ties the assignor to its assignee; a security interest ties nobody.
    assert {(r["sos_id"], r["title"]) for r in roles} == {
        ("USPTO-TA:009447-0371:1", "trademark assignor")}  # fmt: skip
    people = {r["raw_name"]: r for t, r in out if t == "party"}
    doe = people["DOE, JOHN"]
    assert (doe["party_kind"], doe["first_name"], doe["last_name"]) == ("person", "JOHN", "DOE")
    assert "1 MAIN ST STE 2" in {r["line1"] for t, r in out if t == "address"}
    assert [r["record_key"] for t, r in out if t == "source_record"][:1] == ["TA:009447-0371"]


class FakeODP:
    """The portal: /ui/ answers JSON with a signed link; the link serves the zip, or the
    portal's HTML page for a file that does not exist."""

    def __init__(self, files: dict[str, bytes], ui_html: bool = False) -> None:
        self.files, self.ui_html, self.calls = files, ui_html, []  # type: list[str]

    def transport(self, url: str, headers: object, timeout: float) -> tuple[int, bytes, str]:
        self.calls.append(url)
        if url.endswith("/robots.txt") or self.ui_html:
            return 200, b"<!doctype html><html></html>", "text/html"
        name = url.rsplit("/", 1)[-1]
        loc = f"https://data.uspto.gov/files/X/{name}?Expires=1&Signature=s"
        return 200, json.dumps({"Location": loc}).encode(), "application/json"

    def stream(self, url: str, headers: object, timeout: float, dest: Path) -> tuple[int, str]:
        self.calls.append(url)
        name = url.split("?", 1)[0].rsplit("/", 1)[-1]
        if name in self.files:
            dest.write_bytes(self.files[name])
            return 200, "application/zip"
        dest.write_bytes(b"<!doctype html>" + b" " * 12000)
        return 200, "text/html"


def _adapter(fake: FakeODP, today: date) -> USPTOTrademarkAssignments:
    client = DownloadClient(min_interval_s=0.0, transport=fake.transport, stream=fake.stream,
                            sleep=lambda s: None)  # fmt: skip
    return USPTOTrademarkAssignments(client=client, today=lambda: today)


def test_odp_route_downloads_by_date_and_skips_missing_days(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("equity.adapters.federal.uspto.MANUAL_DIR", tmp_path / "manual")
    monkeypatch.setattr("equity.adapters.federal.uspto.WORK_DIR", tmp_path / "work")
    zipped = _zip(tmp_path / "z.zip", "asb251124.xml", TA).read_bytes()
    fake = FakeODP({"asb251124.zip": zipped})
    adapter = _adapter(fake, date(2025, 11, 26))
    parts = list(adapter.partitions())
    assert len(parts) == adapter.backfill_days and parts[-1] == {"file": "asb251125.zip"}
    body = json.loads(adapter.fetch(FetchRequest({"file": "asb251124.zip", "limit": "2"})).content)
    assert (body["files"], len(body["records"])) == (["asb251124.zip"], 2)
    assert any(c.startswith(ODP_FILES + "/TRTDXFAG/asb251124.zip") for c in fake.calls)
    missing = adapter.fetch(FetchRequest({"file": "asb251125.zip"}))
    assert missing.http_status == 404
    assert json.loads(missing.content)["missing"] == ["asb251125.zip"]
    assert not (tmp_path / "work" / adapter.source_id / "asb251125.zip").exists()
    n = len(fake.calls)
    polled = adapter.fetch(FetchRequest({"poll": "2025-11-26T06:00:00+00:00"}))
    poll = json.loads(polled.content)
    assert poll["files"] == ["asb251124.zip"] and len(poll["missing"]) == adapter.poll_days - 1
    assert not any("asb251124" in c for c in fake.calls[n:])  # the cached zip is reused
    health = adapter.health()
    assert health.ok and health.rows == 3
    with pytest.raises(ValueError, match="daily file name"):
        adapter.fetch(FetchRequest({"file": "../etc/passwd"}))


def test_odp_route_refused_fails_cleanly(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("equity.adapters.federal.uspto.MANUAL_DIR", tmp_path / "manual")
    monkeypatch.setattr("equity.adapters.federal.uspto.WORK_DIR", tmp_path / "work")
    adapter = _adapter(FakeODP({}, ui_html=True), date(2025, 11, 26))
    with pytest.raises(RouteRefused, match="not the JSON file link"):
        adapter.fetch(FetchRequest({"file": "asb251124.zip"}))
    health = adapter.health()
    assert not health.ok and "not the JSON file link" in health.detail
    # A file saved by hand is still read, without the network.
    drop = tmp_path / "manual" / adapter.source_id
    drop.mkdir(parents=True)
    _zip(drop / "asb251124.zip", "asb251124.xml", TA)
    assert {"file": "asb251124.zip"} in list(adapter.partitions())
    body = json.loads(adapter.fetch(FetchRequest({"file": "asb251124.zip"})).content)
    assert len(body["records"]) == 3
    path = adapter.fetch(FetchRequest({"path": str(drop / "asb251124.zip"), "limit": "1"}))
    assert len(json.loads(path.content)["records"]) == 1
    row = adapter.source_row()
    assert row["access_method"] == "bulk" and "2026-12-09" in row["terms_summary"]
    assert "not designed or intended" in row["terms_summary"]


def test_pii_fields_are_scrubbed() -> None:
    tm = json.loads(USPTOTrademarkOwners.scrub_fixture(canonical_json({"records": [{
        "owners": [{"owner_name": "Ann Lee", "owner_address_1": "9 ELM RD",
                    "dba_aka": "DBA Lee Bakery", "city": "AUSTIN"}]}]})))  # fmt: skip
    o = tm["records"][0]["owners"][0]
    assert o["owner_name"].startswith("TESTOWNER") and o["dba_aka"].startswith("TESTOWNER")
    assert o["owner_address_1"].endswith(" TEST ST") and o["city"] == "AUSTIN"
    assert {"owner_name", "owner_address_1", "dba_aka"} <= set(USPTOTrademarkOwners.pii_fields)
    pa = json.loads(USPTOPatentAssignments.scrub_fixture(canonical_json({"records": [{
        "assignors": [{"name": "DOE, JOHN"}],
        "assignees": [{"name": "ACME INC", "address_1": "1 MAIN ST"}]}]})))  # fmt: skip
    assert pa["records"][0]["assignors"][0]["name"].startswith("TESTOWNER")
    assert pa["records"][0]["assignees"][0]["name"].startswith("TESTOWNER")
    assert pa["records"][0]["assignees"][0]["name"].endswith(" INC")  # entity suffix kept
    assert pa["records"][0]["assignees"][0]["address_1"].endswith(" TEST ST")
    ta = json.loads(USPTOTrademarkAssignments.scrub_fixture(canonical_json({"records": [{
        "assignors": [{"name": "DOE, JOHN"}],
        "assignees": [{"name": "ACME LLC", "address_1": "1 MAIN ST"}]}]})))  # fmt: skip
    assert ta["records"][0]["assignors"][0]["name"].startswith("TESTOWNER")
    assert ta["records"][0]["assignees"][0]["address_1"].endswith(" TEST ST")
