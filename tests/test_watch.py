"""equity.watch P20: list kinds (forced sale, surplus, payee, UCC), same-name rows with their
grade, open-claim auto watch, and the pre-offer recheck (equity.lead_recheck). Synthetic
index rows only; every name is a TESTOWNER pseudonym."""

from __future__ import annotations

import csv
import json
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import duckdb
import pytest

from equity import lead_recheck, source_dates, watch
from equity.lead_export import add_contact, read_log
from equity.search_index import connect

NOW = datetime(2026, 12, 1, tzinfo=UTC)


def _insert(con: duckdb.DuckDBPyConnection, table: str, **row: Any) -> None:
    cols = ", ".join(row)
    con.execute(f"INSERT INTO {table} ({cols}) VALUES ({', '.join('?' for _ in row)})",
                list(row.values()))  # fmt: skip


def _source(con: duckdb.DuckDBPyConnection, sid: str) -> None:
    state = sid.split(".")[0].upper()
    _insert(con, "sources", source_id=sid, state=state, version="t", indexed_at=NOW)


def _name(con: duckdb.DuckDBPyConnection, sid: str, pid: str, raw: str,
          address_id: str | None = None) -> None:  # fmt: skip
    con.execute("INSERT INTO names (source_id, party_id, raw_name, name_key, address_id, "
                "name_flag) VALUES (?, ?, ?, name_key(?), ?, name_flag(?))",
                [sid, pid, raw, raw, address_id, raw])  # fmt: skip


def _doc(con: duckdb.DuckDBPyConnection, sid: str, uid: str, doc_type: str, on: str,
         amount: float | None = None, party: tuple[str, str] | None = None,
         parcel: str | None = None, raw: str | None = None) -> None:  # fmt: skip
    _insert(con, "instruments", source_id=sid, instrument_uid=uid, doc_type=doc_type,
            doc_type_raw=raw or doc_type, recorded_on=date.fromisoformat(on),
            amount=amount)  # fmt: skip
    if party:
        _insert(con, "instrument_parties", source_id=sid, instrument_uid=uid,
                party_id=party[0], role=party[1])  # fmt: skip
    if parcel:
        _insert(con, "instrument_parcels", source_id=sid, instrument_uid=uid, parcel_uid=parcel)


@pytest.fixture
def con(tmp_path: Path) -> duckdb.DuckDBPyConnection:
    """A debtor TESTOWNER ALPHA SMITH (zz.county.liens:d1) who owns parcel 99001-1 under
    zz.county.parcels:o1, with one judgment lien recorded 2025-01-15."""
    c = connect(tmp_path / "w.duckdb")
    for sid in ("zz.county.liens", "zz.county.parcels", "us.usaspending.recipients",
                "zz.sos.ucc", "zz.county.excess_funds", "zz.county.sheriff_sales"):  # fmt: skip
        _source(c, sid)
    _insert(c, "addresses", address_id="a1", line1="1 ELM TEST ST", city="TESTVILLE",
            state="ZZ", zip5="99001")  # fmt: skip
    _insert(c, "addresses", address_id="a2", line1="2 OAK TEST ST", city="TESTVILLE",
            state="ZZ", zip5="99001")  # fmt: skip
    _name(c, "zz.county.liens", "d1", "TESTOWNER ALPHA SMITH", "a1")
    _name(c, "zz.county.parcels", "o1", "TESTOWNER ALPHA SMITH", "a1")
    _insert(c, "owners", source_id="zz.county.parcels", party_id="o1", parcel_uid="99001-1",
            observed_on=date(2024, 1, 1))  # fmt: skip
    _insert(c, "parcels", source_id="zz.county.parcels", parcel_uid="99001-1",
            jurisdiction="99001")  # fmt: skip
    _doc(c, "zz.county.liens", "j1", "JUDGMENT_LIEN", "2025-01-15", 25000, ("d1", "debtor"),
         "99001-1")  # fmt: skip
    return c


def test_list_kinds_come_from_config() -> None:
    k = watch.load_kinds()
    assert k.of("oh.cincinnati.vendor_payments") == "payee"
    assert k.of("us.usaspending.recipients") == "payee"
    assert k.of("ga.clarke.excess_funds") == "surplus"
    assert k.of("wa.king.excess_proceeds") == "surplus"
    assert k.of("nj.essex.sheriff_sales") == "sale"
    assert k.of("tx.tarrant.constable3_writ_sales") == "sale"
    assert k.of("oh.cuyahoga.forfeited_land_sale") == "sale"
    for market in ("oh.lorain.last_sale", "pa.allegheny.property_sales", "ia.polk.sheriff_writs",
                   "oh.cuyahoga.liens"):  # fmt: skip
        assert k.of(market) is None, market
    assert k.ucc_doc_types == ("FIXTURE_FILING",)
    assert k.label("nj.essex.sheriff_sales") == "forced-sale list nj.essex.sheriff_sales: "


def test_new_kinds_reported_on_a_watched_record_and_parcel(
    con: duckdb.DuckDBPyConnection, tmp_path: Path
) -> None:
    entries = [{"ref": "zz.county.parcels:o1"}, {"parcel": "99001-1"}]
    state = tmp_path / "state.json"
    assert [r["baseline"] for r in watch.check(con, entries, state)] == [True, True]
    # a federal award recipient with the same name and ZIP (a national source: its state is
    # the address's), a UCC filing under the same name with no address,
    # a surplus list row and a sheriff sale row on the parcel, and a tax-sale stage
    _name(con, "us.usaspending.recipients", "p1", "TESTOWNER ALPHA SMITH", "a2")
    _insert(con, "businesses", source_id="us.usaspending.recipients", sos_id="UEI:1",
            name="TESTOWNER ALPHA SMITH")  # fmt: skip
    _insert(con, "business_roles", source_id="us.usaspending.recipients", sos_id="UEI:1",
            party_id="p1", role="other", title="RECIPIENT")  # fmt: skip
    _name(con, "zz.sos.ucc", "u1", "TESTOWNER ALPHA SMITH")
    _doc(con, "zz.sos.ucc", "f1", "FIXTURE_FILING", "2026-10-05", party=("u1", "debtor"))
    _name(con, "zz.sos.ucc", "u2", "TESTOWNER ALPHA SMITH JR")  # suffix differs: other name
    _doc(con, "zz.county.excess_funds", "x1", "OTHER", "2026-10-07", 12000, parcel="99001-1",
         raw="EXCESS FUNDS")  # fmt: skip
    _doc(con, "zz.county.sheriff_sales", "s1", "OTHER", "2026-10-09", 150000, parcel="99001-1",
         raw="SHERIFF SALE")  # fmt: skip
    _insert(con, "tax_sale_events", source_id="zz.county.liens", parcel_uid="99001-1",
            record_key="r9", event="sold", event_date=date(2026, 10, 11), amount=900)  # fmt: skip
    ref, parcel = watch.check(con, entries, state)
    assert ref["new"] == [
        "government payee list us.usaspending.recipients: TESTOWNER ALPHA SMITH "
        "[us.usaspending.recipients:UEI:1] (RECIPIENT); same name as the watched record: "
        "TESTOWNER ALPHA SMITH [us.usaspending.recipients:p1], grade B (name_zip)",
        "forced-sale list zz.county.liens: tax sale sold 2026-10-11 on 99001-1 $900 "
        "[zz.county.liens:r9] (a parcel the watched record owns)",
        "forced-sale list zz.county.sheriff_sales: SHERIFF SALE recorded 2026-10-09 against "
        "99001-1 $150,000 [zz.county.sheriff_sales:s1] (a parcel the watched record owns)",
        "surplus funds list zz.county.excess_funds: EXCESS FUNDS recorded 2026-10-07 against "
        "99001-1 $12,000 [zz.county.excess_funds:x1] (a parcel the watched record owns)",
        "UCC filing FIXTURE_FILING recorded 2026-10-05 (debtor) [zz.sos.ucc:f1]; same name as "
        "the watched record: TESTOWNER ALPHA SMITH [zz.sos.ucc:u1], grade C (name_only)",
    ]
    assert parcel["new"] == [
        "surplus funds list zz.county.excess_funds: OTHER recorded 2026-10-07 against 99001-1 "
        "($12,000)",
        "forced-sale list zz.county.sheriff_sales: OTHER recorded 2026-10-09 against 99001-1 "
        "($150,000)",
        "forced-sale list zz.county.liens: tax sale sold 2026-10-11 on 99001-1 $900 "
        "[zz.county.liens:r9]",
    ]
    # a tax-sale list re-read with a new date is not a new row
    con.execute("UPDATE tax_sale_events SET event_date = DATE '2026-10-12'")
    assert [r["new"] for r in watch.check(con, entries, state)] == [[], []]


def test_each_new_notice_of_one_tax_debt_is_news(
    con: duckdb.DuckDBPyConnection, tmp_path: Path
) -> None:
    """New York City's lien sale notices are one debt: its record holds every notice."""
    entries, state = [{"parcel": "99001-1"}], tmp_path / "state.json"

    def notice(status: str, day: date) -> None:
        _insert(con, "tax_sale_events", source_id="zz.city.lien_sale", parcel_uid="99001-1",
                record_key="2025-1", event="status_reported", event_date=day,
                status_raw=f"offered: {status}")  # fmt: skip

    notice("90 Day Notice", date(2025, 2, 1))
    assert watch.check(con, entries, state)[0]["baseline"]
    for status, day in (("10 Day Notice", date(2025, 5, 1)), ("Final Sale", date(2025, 6, 1))):
        notice(status, day)
        assert watch.check(con, entries, state)[0]["new"] == [
            f"forced-sale list zz.city.lien_sale: tax sale status_reported {day} on 99001-1 "
            f"('offered: {status}') [zz.city.lien_sale:2025-1]"
        ]
    assert watch.check(con, entries, state)[0]["new"] == []


def test_a_snapshot_without_a_kind_takes_it_as_a_baseline(
    con: duckdb.DuckDBPyConnection, tmp_path: Path
) -> None:
    _insert(con, "tax_sale_events", source_id="zz.county.liens", parcel_uid="99001-1",
            record_key="r1", event="listed_delinquent", event_date=date(2026, 9, 1))  # fmt: skip
    state = tmp_path / "state.json"
    old = {
        "parcel:99001-1": {
            "doc:zz.county.liens:j1": "JUDGMENT_LIEN recorded 2025-01-15",
            "owner:zz.county.parcels:o1": "owner of 99001-1",
        }
    }
    state.write_text(json.dumps(old))  # written before the P20 kinds
    first = watch.check(con, [{"parcel": "99001-1"}], state)
    assert first[0]["new"] == [] and not first[0]["baseline"]
    assert json.loads(state.read_text())[watch.STATE_KINDS] == list(watch.KINDS)
    _insert(con, "tax_sale_events", source_id="zz.county.liens", parcel_uid="99001-1",
            record_key="r1", event="sold", event_date=date(2026, 11, 1))  # fmt: skip
    second = watch.check(con, [{"parcel": "99001-1"}], state)
    assert second[0]["new"] == ["forced-sale list zz.county.liens: tax sale sold 2026-11-01 on "
                                "99001-1 [zz.county.liens:r1]"]  # fmt: skip


def test_payee_record_watched_by_name(con: duckdb.DuckDBPyConnection) -> None:
    _source(con, "oh.cincinnati.vendor_payments")
    _name(con, "oh.cincinnati.vendor_payments", "p7", "TESTOWNER BETA JONES")
    items = watch.observe(con, {"name": "TESTOWNER BETA JONES", "state": "OH"})["items"]
    assert items == {"payee:oh.cincinnati.vendor_payments:p7": "government payee list "
                     "oh.cincinnati.vendor_payments: TESTOWNER BETA JONES "
                     "[oh.cincinnati.vendor_payments:p7]"}  # fmt: skip


# -- auto watch ----------------------------------------------------------------------------------


def _parquet(path: Path, sql: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    duckdb.connect().execute(f"COPY ({sql}) TO '{path.as_posix()}' (FORMAT parquet)")


def _run_files(derived: Path) -> None:
    """A match run zz: claims c1 (debtor d1, parcel 99001-1), c2 and c3."""
    _parquet(derived / "zz" / "claims.parquet", """
        SELECT * FROM (VALUES ('c1', 'zz.county.liens', ['d1']),
                              ('c2', 'zz.county.liens', ['d2']),
                              ('c3', 'zz.county.liens', ['d3']))
        t(claim_uid, source_id, debtor_party_ids)""")  # fmt: skip
    _parquet(derived / "zz" / "matches.parquet", """
        SELECT * FROM (VALUES ('c1', '99001-1', 'auto'), ('c2', '99001-2', 'review'))
        t(instrument_uid, parcel_uid, decision)""")  # fmt: skip


def _export(derived: Path, run: str, day: str, uids: list[str]) -> Path:
    path = derived / run / "exports" / f"leads_{day}.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["claim_uid", "amount"])
        w.writerows([u, "1"] for u in uids)
    return path


def test_open_claims_are_watched_without_hand_adding(
    con: duckdb.DuckDBPyConnection, tmp_path: Path
) -> None:
    derived, log = tmp_path / "derived", tmp_path / "derived" / "contact_log.jsonl"
    _run_files(derived)
    _export(derived, "zz", "2026-10-01", ["c3"])
    _export(derived, "zz", "2026-11-01", ["c2", "c3"])  # the latest export is read
    add_contact("c1", "phone", "", log, NOW)
    add_contact("c9", "mail", "", log, NOW)  # in no run
    add_contact("c3", "closed", "paid elsewhere", log, NOW)  # closed: not watched
    assert watch.open_claims(read_log(log)) == (["c1", "c9"], {"c3"})
    entries = watch.auto_entries(con, {"contact_log": True, "exports": ["zz", "yy"]}, derived, log)
    assert [watch.entry_key(e) for e in entries] == [
        "ref:zz.county.liens:d1", "parcel:99001-1", "ref:zz.county.liens:d2", "claim:c9",
        "claim:export:yy"]  # fmt: skip
    assert entries[0]["label"] == "claim c1"
    assert entries[3]["note"] == "claim not found in any run's claims.parquet"
    only_log = watch.auto_entries(con, {"contact_log": True}, derived, log)
    assert {e.get("claim") for e in only_log} == {"c1", "c9"}
    # run(): a watchlist with an auto block and a hand entry for the same record
    wl = tmp_path / "watchlist.yaml"
    wl.write_text("auto:\n  contact_log: true\nwatch:\n  - ref: zz.county.liens:d1\n"
                  "    label: hand\n")  # fmt: skip
    out = tmp_path / "out"
    results = watch.run(tmp_path / "w.duckdb", wl, out, log=lambda _m: None, con=con, env={},
                        derived=derived, contact_log=log)  # fmt: skip
    assert results is not None
    assert [(r["key"], r["label"]) for r in results] == [
        ("ref:zz.county.liens:d1", "hand; claim c1"), ("parcel:99001-1", "claim c1"),
        ("claim:c9", "claim c9")]  # fmt: skip
    wl.write_text("auto: {contact_log: true, typo: 1}\n")
    with pytest.raises(ValueError, match="auto takes"):
        watch.load_auto(wl)


# -- recheck -------------------------------------------------------------------------------------


def test_recheck_lists_what_changed_since_the_export(
    con: duckdb.DuckDBPyConnection, tmp_path: Path
) -> None:
    derived, log = tmp_path / "derived", tmp_path / "derived" / "contact_log.jsonl"
    _run_files(derived)
    _export(derived, "zz", "2026-11-01", ["c1"])
    add_contact("c1", "phone", "", log, datetime(2026, 11, 20, tzinfo=UTC))
    # before the export: a mortgage (not listed); after: a deed out, a new mortgage, a release
    # of the claim, a bankruptcy the matcher name-matched, a new owner and a new value
    _doc(con, "zz.county.liens", "m0", "MORTGAGE", "2025-06-01", 80000, parcel="99001-1")
    _doc(con, "zz.county.liens", "dd", "DEED", "2026-11-05", party=("d1", "grantor"),
         parcel="99001-1")  # fmt: skip
    _doc(con, "zz.county.liens", "m1", "MORTGAGE", "2026-11-06", 50000, parcel="99001-1")
    _doc(con, "zz.county.liens", "r1", "RELEASE", "2026-11-07")
    _insert(con, "instrument_refs", source_id="zz.county.liens", from_uid="r1", to_uid="c1",
            ref_type="releases")  # fmt: skip
    _insert(con, "m_bankruptcy_flags", state="ZZ", person_id="P1", debtor_party_id="d1",
            case_uid="bk1", court_id="zzb", chapter="7", status="open",
            decision="review")  # fmt: skip
    _insert(con, "bankruptcies", source_id="us.zzb.bk", case_uid="bk1", chapter="7",
            petition_on=date(2026, 11, 10))  # fmt: skip
    _name(con, "zz.county.parcels", "o2", "TESTOWNER GAMMA LLC")
    _insert(con, "owners", source_id="zz.county.parcels", party_id="o2", parcel_uid="99001-1",
            observed_on=date(2026, 11, 12))  # fmt: skip
    _insert(con, "parcel_values", source_id="zz.county.parcels", parcel_uid="99001-1",
            tax_year=2026, appraised_total=210000)  # fmt: skip
    _insert(con, "value_history", source_id="zz.county.parcels", parcel_uid="99001-1",
            tax_year=2025, appraised_total=200000, valid_from=date(2025, 1, 1))  # fmt: skip
    out = lead_recheck.recheck(con, "c1", derived, log, today=date(2026, 12, 1))
    assert (out["kind"], out["since"], out["parcels"]) == ("claim", "2026-11-01", ["99001-1"])
    assert out["since_basis"] == [
        f"exported in {derived.as_posix()}/zz/exports/leads_2026-11-01.csv"
    ]
    got = [(c["group"], c["on"], c["ref"]) for c in out["changes"]]
    assert got == [
        ("transfer", "2026-11-05", "zz.county.liens:dd"),
        ("release", "2026-11-07", "zz.county.liens:r1"),
        ("bankruptcy", "2026-11-10", "us.zzb.bk:bk1"),
        ("lien", "2026-11-06", "zz.county.liens:m1"),
        ("value", "tax year 2026", "zz.county.parcels:99001-1"),
        ("owner", "2026-11-12", "zz.county.parcels:o2"),
    ]
    texts = {c["ref"]: c["text"] for c in out["changes"]}
    assert texts["zz.county.liens:r1"] == "RELEASE recorded 2026-11-07 releases zz.county.liens:c1"
    assert "matcher name match (review, court zzb)" in texts["us.zzb.bk:bk1"]
    assert texts["zz.county.parcels:99001-1"].endswith("before: tax year 2025 appraised $200,000")
    assert out["counts"] == {"transfer": 1, "release": 1, "bankruptcy": 1, "lien": 1,
                             "value": 1, "owner": 1}  # fmt: skip
    assert any("no deadline alerts" in n for n in out["notes"])
    text = lead_recheck.render(out)
    assert "## transfer (1)" in text and "[zz.county.liens:dd]" in text
    effects = {c["ref"]: c["effect"] for c in out["changes"]}
    assert effects == {
        "zz.county.liens:dd": "adds", "zz.county.liens:m1": "adds",
        "zz.county.liens:r1": "both", "us.zzb.bk:bk1": "adds",
        "zz.county.parcels:99001-1": "changes", "zz.county.parcels:o2": "adds",
    }  # fmt: skip
    assert "(adds a record and changes one we hold)" in text
    # an explicit date; a lead id; unknown targets
    later = lead_recheck.recheck(con, "c1", derived, log, since=date(2026, 11, 8))
    assert [c["group"] for c in later["changes"]] == ["bankruptcy", "value", "owner"]
    con.execute("CREATE TABLE leads AS SELECT 7 AS lead_id, ['zz.county.liens:d1'] AS debtor_refs, "
                "['zz.county.parcels:o1'] AS owner_refs, ['99001-1'] AS parcel_uids")  # fmt: skip
    with pytest.raises(ValueError, match="pass --since"):
        lead_recheck.recheck(con, "7", derived, log)
    lead = lead_recheck.recheck(con, "7", derived, log, since=date(2026, 11, 1))
    assert lead["kind"] == "lead" and len(lead["changes"]) == len(out["changes"]) - 1  # no claim
    with pytest.raises(LookupError):
        lead_recheck.recheck(con, "nope", derived, log)


def _read_on(days: dict[str, str]) -> source_dates.StateReader:
    """Sources last refreshed on these days; any other source has no state."""
    return lambda sid: ({"_refreshed.json": json.dumps({"at": f"{days[sid]}T05:00:00+00:00"})}
                        if sid in days else {})  # fmt: skip


def test_recheck_never_says_nothing_changed_when_no_source_was_read_since(
    con: duckdb.DuckDBPyConnection, tmp_path: Path
) -> None:
    derived, log = tmp_path / "derived", tmp_path / "derived" / "contact_log.jsonl"
    _run_files(derived)
    con.execute("UPDATE sources SET indexed_at = '2026-12-20 00:00:00+00'")
    since = date(2026, 11, 1)
    liens, parcels = "zz.county.liens", "zz.county.parcels"
    unread = lead_recheck.recheck(con, "c1", derived, log, since,
                                  read=_read_on({liens: "2026-10-01"}))  # fmt: skip
    text = lead_recheck.render(unread)
    assert unread["changes"] == [] and not unread["checked"]
    assert lead_recheck.NOT_KNOWN in text and lead_recheck.NOTHING_NEW not in text
    assert "- zz.county.liens: not checked since 2026-10-01" in text
    assert "- zz.county.parcels: not checked since its first load" in text
    assert "- county 99001: no mortgage or release records held here" in text
    read = lead_recheck.recheck(
        con, "c1", derived, log, since,
        read=_read_on({liens: "2026-12-01", parcels: "2026-10-01"}))  # fmt: skip
    text = lead_recheck.render(read)
    assert lead_recheck.NOTHING_NEW in text and lead_recheck.NOT_KNOWN not in text
    assert "- zz.county.liens: checked through 2026-12-01" in text


def test_watch_report_says_what_was_read_and_what_each_change_does(
    con: duckdb.DuckDBPyConnection, tmp_path: Path
) -> None:
    con.execute("UPDATE sources SET indexed_at = now()")
    wl, out = tmp_path / "watchlist.yaml", tmp_path / "out"
    wl.write_text("watch:\n  - parcel: 99001-1\n  - ref: zz.county.liens:d1\n  - parcel: 99003-9\n")

    def run(read: source_dates.StateReader) -> str:
        watch.run(tmp_path / "w.duckdb", wl, out, log=lambda _m: None, con=con, env={}, read=read)
        return next(out.glob("alerts-*.md")).read_text()

    assert "Sources behind" not in run(_read_on({}))  # a baseline compares nothing
    assert watch.last_checked(tmp_path / "none.json") is None
    text = run(_read_on({}))
    assert "3 not known: none of their sources has been read since the last check" in text
    assert text.count("- not known: none of its sources") == 3
    today = datetime.now(UTC).date().isoformat()
    text = run(_read_on({"zz.county.liens": today}))
    assert "1 not known" in text and f"- zz.county.liens: checked through {today}" in text
    _doc(con, "zz.county.liens", "r9", "RELEASE", "2026-12-02", parcel="99001-1")
    text = run(_read_on({}))
    assert "RELEASE recorded 2026-12-02 against 99001-1 (adds a record and changes one we" in text
    # a snapshot from before the check time was stored: the file's own date
    state = out / "state.json"
    old = json.loads(state.read_text())
    del old[watch.STATE_CHECKED]
    state.write_text(json.dumps(old))
    assert watch.last_checked(state) is not None


@pytest.mark.parametrize(
    ("item", "text", "effect"),
    [
        ("doc:zz.a:1", "DEED recorded 2026-01-01", "adds"),
        ("doc:zz.a:1", "PARTIAL_RELEASE recorded 2026-01-01", "both"),
        ("doc:zz.a:1", "SATISFACTION recorded 2026-01-01", "both"),
        ("case:zz.a:c1", "case 1 filed 2026-01-01", "adds"),
        ("case:zz.a:c1:judgment", "judgment entered", "changes"),  # in a case we held
        ("case:zz.a:c2:judgment", "judgment entered", "adds"),
    ],
)
def test_effect_of_a_new_item(item: str, text: str, effect: str) -> None:
    assert watch.effect_of(item, text, {"case:zz.a:c1"}) == effect
