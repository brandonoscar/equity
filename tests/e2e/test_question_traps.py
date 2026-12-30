"""Records that made an answer of the question tests (test_questions.py) wrong again in a new way:
the town of town.py with a few more of them, each named for what it must not be read as."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import date
from pathlib import Path
from typing import Any

import duckdb
import pytest

from equity import connections as cx
from equity import forensic as fx
from equity import mcp_server, search
from equity.collect import judgment_sheet
from equity.court_judgments import store_court_judgments
from tests.e2e.test_scenarios import _index
from tests.e2e.town import CIV, OWN, REC, SOS, T, Town, town
from tests.e2e.world import write_sources


def _more() -> dict[str, dict[str, list[dict[str, Any]]]]:
    t = Town()
    t.s = town()
    # an owner and a value on the roll, and no parcel record
    t.party(OWN, "ivy", T + "IVY LANE", "30 ELM")
    t.add(OWN, "owner_snapshot", party_id="ivy", parcel_uid="39001-30")
    t.add(OWN, "parcel_assessment", parcel_uid="39001-30", tax_year=2025, appraised_total=100_000)
    # a father deeds his house to his son, and only then owes a judgment
    t.party(OWN, "zed", T + "ZED POOL JR", "50 ELM")
    t.parcel(OWN, "39001-50", ["zed"], "50 ELM", 100_000)
    t.party(REC, "zed-sr", T + "ZED POOL SR", "51 OAK", "43002")
    t.party(REC, "zed-jr", T + "ZED POOL JR", "50 ELM")
    t.doc("d50", "DEED", "2020-01-01", "39001-50", grantor="zed-sr", grantee="zed-jr")
    t.doc("j50", "JUDGMENT_LIEN", "2021-01-01", amount=9_000, debtor="zed-sr", creditor="credit")
    # twenty debtors named SR come before the one JR, who is the owner
    t.party(OWN, "abe", T + "ABE MOON JR", "60 ELM")
    t.parcel(OWN, "39001-60", ["abe"], "60 ELM", 100_000)
    for i in range(20):
        t.party(REC, f"abe-{i:02d}", T + "ABE MOON SR", f"{i} FAR", "43002")
        t.doc(f"j60-{i:02d}", "JUDGMENT_LIEN", "2021-01-01", amount=1_000, debtor=f"abe-{i:02d}",
              creditor="credit")  # fmt: skip
    t.party(REC, "abe-jr", T + "ABE MOON JR", "9 FAR", "43003")
    t.doc("j60", "JUDGMENT_LIEN", "2021-01-01", amount=90_000, debtor="abe-jr", creditor="credit")
    # a judgment sold to a named buyer, and then to one the record does not name
    t.party(OWN, "roy", T + "ROY HALE", "70 ELM")
    t.parcel(OWN, "39001-70", ["roy"], "70 ELM", 100_000)
    t.party(REC, "roy-r", T + "ROY HALE", "70 ELM")
    t.party(REC, "early", T + "EARLY BUYER LLC", kind="org")
    t.doc("j70", "JUDGMENT_LIEN", "2020-01-01", "39001-70", 7_000, debtor="roy-r",
          creditor="credit")  # fmt: skip
    t.doc("a70", "ASSIGNMENT", "2021-01-01", refs=("j70", "assigns"), assignor="credit",
          assignee="early")  # fmt: skip
    t.doc("a71", "ASSIGNMENT", "2022-01-01", refs=("j70", "assigns"), assignor="early")
    # a court that prints # in its case ids, and a county that prints : in its parcel ids
    t.party(CIV, "ivy-c", T + "IVY LANE", "30 ELM")
    t.suit(CIV, "2020-1#77", "2020-01-01", "credit-c", "ivy-c")
    t.parcel(OWN, "39001-A:31", ["ivy"], "31 ELM", 50_000)
    return t.s


@pytest.fixture(scope="module")
def db(tmp_path_factory: pytest.TempPathFactory) -> Path:
    tmp = tmp_path_factory.mktemp("traps")
    write_sources(tmp / "lake", _more())
    con = _index(tmp / "lake", tmp / "i.duckdb")
    store_court_judgments(con)
    con.close()
    return tmp / "i.duckdb"


@pytest.fixture
def con(db: Path) -> Iterator[duckdb.DuckDBPyConnection]:
    c = search.connect(db, read_only=True)
    yield c
    c.close()


def _leads(db: Path, name: str) -> list[dict[str, Any]]:
    rows = mcp_server.call("leads", {"state": "OH", "grades": ["A", "B", "C", "reject"],
                                     "limit": 200}, db)  # fmt: skip
    return [r for r in rows if name in r["debtor_name"]]


def test_a_parcel_with_owners_and_no_parcel_record_has_a_stack(
    db: Path, con: duckdb.DuckDBPyConnection
) -> None:
    assert mcp_server.call("lien_stack", {"parcel": "39001-30"}, db)["value"] == 100_000
    # a report that walks many parcels is not stopped by one the index lacks
    assert fx.priority_stack(con, "39001-99")["encumbrances"] == []
    held = fx.rights_map(con, f"{OWN}:ivy", date(2027, 1, 1))["parcels"]
    assert "39001-30" in {p["parcel_uid"] for p in held}


def test_a_fathers_debt_is_not_his_sons_whatever_deed_links_them(
    db: Path, con: duckdb.DuckDBPyConnection
) -> None:
    assert search.grade_pair(con, f"{REC}:zed-sr", f"{OWN}:zed")["grade"] == "reject"
    [lead] = _leads(db, "ZED POOL")
    assert (lead["grade"], lead["grade_rule"]) == ("reject", "suffix_conflict")


def test_a_lead_past_the_cut_of_the_ref_list_is_not_rejected(db: Path) -> None:
    [lead] = _leads(db, "ABE MOON")
    assert len(lead["debtor_refs"]) == 20 and lead["grade"] == "C"


def test_the_holder_is_the_one_of_the_day_asked(con: duckdb.DuckDBPyConnection) -> None:
    def holder(day: date | None) -> dict[str, Any]:
        sheet = judgment_sheet(con, f"{REC}:j23", day)
        assert sheet is not None
        found: dict[str, Any] = next(
            c for c in sheet["collect"]["checks"] if c["check"] == "holder"
        )
        return found

    assert holder(date(2023, 1, 1))["status"] == "unknown"
    assert "PAPER BUYER" in holder(date(2025, 1, 1))["fact"]
    assert "PAPER BUYER" in holder(None)["fact"]


def test_a_sale_that_names_no_buyer_leaves_no_holder(db: Path) -> None:
    rows = mcp_server.call("creditor_portfolios", {"state": "OH", "min_leads": 1}, db)
    assert "TESTOWNER EARLY BUYER LLC" not in {r["creditor"] for r in rows}
    [lead] = _leads(db, "ROY HALE")
    assert all(lead["lead_id"] not in r["lead_ids"] for r in rows)


def test_why_a_judgment_has_no_sheet_is_true(db: Path) -> None:
    def why(uid: str) -> str:
        return str(mcp_server.call("judgment", {"ref": f"{REC}:{uid}"}, db)["not_listed"])

    assert "grade C, name_only" in why("j17") and "too weak" in why("j17")  # PAM ROSS owns 17 ELM
    assert "grade reject, suffix_conflict" in why("j03")
    assert "no parcel is owned under its debtor's name" in why("j05")
    assert "is a MORTGAGE, not a judgment" in why("m01")
    case = mcp_server.call("judgment", {"ref": f"{CIV}:2020-1#77"}, db)["not_listed"]
    assert "is a court case" in case
    assert mcp_server.call("judgment", {"ref": f"{REC}:nothing"}, db) is None


def test_a_restricted_record_is_not_confirmed(
    db: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from equity import search_index

    monkeypatch.setattr(search_index, "restricted_sources", lambda *_a: frozenset({REC, SOS}))
    assert mcp_server.call("judgment", {"ref": f"{REC}:j15"}, db) is None
    at = mcp_server.call("address", {"address": "50 OAK TEST ST"}, db)
    assert not [p for p in at["parties"] if p["ref"].startswith(SOS)]


def test_a_printed_ref_is_found_as_printed(con: duckdb.DuckDBPyConnection) -> None:
    for ref in (f"case:{CIV}:2020-1#77", "parcel:39001-A:31", f"party:{REC}:roy-r#2"):
        assert cx.resolve(con, ref) == ref
    for ref in (f"case:{CIV}:2020-1#78", "parcel:39001-A:32", f"business:{SOS}:none"):
        with pytest.raises(LookupError):
            cx.resolve(con, ref)


@pytest.mark.parametrize(
    "line",
    [
        "17 ELM TEST ST, TESTVILLE, OH 43001",
        "17 Elm Test St, Testville, Ohio 43001-1234",
        "17 ELM TEST ST, TESTVILE, OH 43001, USA",
        "17 ELM TEST ST, OH, 43001",
    ],
)
def test_an_address_as_on_an_envelope(db: Path, line: str) -> None:
    got = mcp_server.call("address", {"address": line}, db)
    assert [p["parcel_uid"] for p in got["parcels"]] == ["39001-17"]


def test_a_whole_number_sent_as_a_decimal(db: Path) -> None:
    assert len(mcp_server.call("leads", {"state": "OH", "limit": 5.0}, db)) == 5
    for bad in (0, -1, 2.5, "many"):
        with pytest.raises(ValueError, match="whole number"):
            mcp_server.call("leads", {"state": "OH", "limit": bad}, db)
