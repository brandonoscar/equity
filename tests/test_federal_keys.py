"""Keys for federal records (equity.federal_keys). Offline, synthetic lake: each key finds the
planted match, refuses the look-alike, and its control finds nothing or says so."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import duckdb
import pytest

from equity import federal_keys as fk
from equity.config import _load
from tests.e2e import world as lake_world

IDB, CL, BK = "us.fjc.idb.direct.civil_judgments", "us.courtlistener.dockets", "us.bk"
F55, TX = "us.dol.form5500", "tx.cpa.franchise_taxpayers"
Rows = list[dict[str, Any]]
World = dict[str, dict[str, Rows]]


@pytest.fixture(autouse=True)
def _case_numbers(monkeypatch: pytest.MonkeyPatch) -> None:
    """Columns these keys read that the scenario lake does not have."""
    for table, col in (("court_case", "case_number_norm"), ("instrument", "legal_desc_raw")):
        cols = lake_world.COLUMNS[table] | {col: "VARCHAR"}
        monkeypatch.setitem(lake_world.COLUMNS, table, cols)


def match(tmp: Path, key: str, world: World, cfg: dict[str, Any]) -> tuple[Rows, fk.Summary]:
    lake_world.write_sources(tmp / "lake", world)
    done = fk.run([key], tmp / "lake", tmp / "out", cfg=_load(fk.CONFIG) | cfg)
    cur = duckdb.connect().execute(
        "SELECT * FROM read_parquet(?)", [(tmp / "out" / f"{key}.parquet").as_posix()]
    )
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, r, strict=True)) for r in cur.fetchall()], done[key]


def cases(*rows: tuple[str, str, str, str, str], money: float | None = 50000) -> dict[str, Rows]:
    """(case, court, number, creditor, debtor) as one source's court tables."""
    out: dict[str, Rows] = {"court_case": [], "party": [], "case_party": []}
    for uid, court, number, creditor, debtor in rows:
        out["court_case"].append(
            {
                "case_uid": uid,
                "court_id": court,
                "case_number_norm": number,
                "filed_on": "2018-01-01",
            }
        )
        for role, name in (("plaintiff", creditor), ("defendant", debtor)):
            pid = f"{uid}-{role}"
            out["party"].append({"party_id": pid, "raw_name": name})
            out["case_party"].append({"case_uid": uid, "party_id": pid, "role": role})
    if money is not None:
        out["judgment"] = [
            {
                "judgment_uid": f"j-{r[0]}",
                "case_uid": r[0],
                "entered_on": "2019-01-01",
                "principal": money,
            }
            for r in rows
        ]
    return out


def test_docket_needs_the_court_the_number_and_a_name(tmp_path: Path) -> None:
    world: World = {
        IDB: cases(
            ("a", "us.ohsd", "1:1800001", "TESTOWNER BANK NA", "TESTOWNER WORKS LL"),
            ("b", "us.ohsd", "1:1800002", "USA", "TESTOWNER ALPHA"),
            ("c", "us.ohnd", "1:1800003", "TESTOWNER BANK NA", "TESTOWNER GAMMA"),
        ),
        CL: cases(
            ("A", "us.ohsd", "1:1800001", "Testowner Bank, N.A.", "Testowner Works LLC"),
            # only "United States" agrees: that is no evidence
            ("B", "us.ohsd", "1:1800002", "United States", "Omega"),
            ("C", "us.txsd", "1:1800003", "Testowner Bank, N.A.", "Testowner Gamma"),
            money=None,
        ),
    }
    rows, summary = match(tmp_path, "docket", world, {})
    assert [(r["record_a"], r["grade"]) for r in rows] == [
        (f"{IDB}:a", "proven"), (f"{IDB}:b", "possible")]  # fmt: skip
    assert rows[0]["matched"] == ["court", "case_number", "debtor_name", "creditor_name"]
    assert summary["judgments"] == 3 and summary["control_wrong_court"]["pairs"] == 1


def couples(home: int) -> World:
    # couples who share one surname, so the control mixes them with each other
    first = ["ANNA", "BORIS", "CARLA", "DAVID", "ELLEN", "FRANK", "GRETA", "HENRY", "IRIS", "JONAS"]
    people = [(f"TESTOWNER {first[i]} J", f"TESTOWNER {first[-1 - i]} K") for i in range(home)]
    bk: dict[str, Rows] = {"court_case": [], "party": [], "case_party": []}
    own: dict[str, Rows] = {"party": [], "owner_snapshot": []}

    def file(uid: str, court: str, names: tuple[str, ...]) -> None:
        bk["court_case"].append({"case_uid": uid, "court_id": court, "case_type": "bk"})
        for i, n in enumerate(names):
            bk["party"].append({"party_id": f"{uid}-{i}", "raw_name": n})
            bk["case_party"].append({"case_uid": uid, "party_id": f"{uid}-{i}", "role": "debtor"})

    def title(parcel: str, *names: str) -> None:
        for i, n in enumerate(names):
            own["party"].append({"party_id": f"{parcel}-{i}", "raw_name": n})
            own["owner_snapshot"].append({"parcel_uid": parcel, "party_id": f"{parcel}-{i}"})

    for i, (a, b) in enumerate(people):
        file(f"c{i}", "ohsb", (a, b))
        title(f"39001-{i}", b, a)
    file("initial", "ohsb", ("TESTOWNERX ANNA Q", "TESTOWNERX BORIS"))
    title("39001-90", "TESTOWNERX ANNA Z", "TESTOWNERX BORIS")  # another ANNA
    file("suffix", "ohsb", ("TESTOWNERY ANNA", "TESTOWNERY BORIS SR"))
    title("39001-91", "TESTOWNERY ANNA", "TESTOWNERY BORIS JR")
    file("one", "ohsb", ("TESTOWNERZ ANNA", "TESTOWNERZ BORIS"))
    title("39001-92", "TESTOWNERZ ANNA", "TESTOWNERZ CARLA")  # one name is not two
    file("three", "ohsb", ("TESTOWNERW ANNA", "TESTOWNERW BORIS", "TESTOWNERW CARLA"))
    title("39001-93", "TESTOWNERW ANNA", "TESTOWNERW BORIS")
    file("far", "txsb", ("TESTOWNERV ANNA", "TESTOWNERV BORIS"))
    file("near", "insb", ("TESTOWNERU ANNA", "TESTOWNERU BORIS"))
    return {BK: bk, "oh.parcels": own}


@pytest.mark.parametrize(("least", "grade"), [(3, "likely"), (50, "possible")])
def test_two_names_together(tmp_path: Path, least: int, grade: str) -> None:
    at = {"courts": ["ohsb"], "near": ["insb"]}
    cfg = {"two_names": {"bankruptcies": BK, "min_matched": least, "parcels": {"oh.parcels": at}}}
    rows, summary = match(tmp_path, "two_names", couples(5), cfg)
    assert {(r["record_a"], r["record_b"]) for r in rows} == {
        (f"{BK}:c{i}", f"39001-{i}") for i in range(5)}  # fmt: skip
    assert {r["grade"] for r in rows} == {grade}  # too few matches prove no rate
    assert rows[0]["matched"] == ["both_full_names", "both_middle_initials"]
    rate = summary["bankruptcies"]["by_place"]["oh.parcels"]["all"]
    assert (rate["matched"], rate["shuffled_matched"], rate["wrong_pct"]) == (5, 0, 0.0)
    assert rate["controls"]["other_states"] == {"records": 2, "matched": 0, "wrong_pct": 0.0}


def test_a_control_over_the_limit_stays_possible() -> None:
    rate = {"matched": 900, "wrong_pct": 0.5, "controls": {"near_courts": {"wrong_pct": 1.0}}}
    assert fk._measured(rate, 2.0, 50) == "likely"
    rate["controls"] = {"near_courts": {"wrong_pct": 2.7}}
    assert fk._measured(rate, 2.0, 50) == "possible"
    assert fk._measured({"matched": 900, "wrong_pct": None}, 2.0, 50) == "possible"


def test_two_debtors_on_a_judgment(tmp_path: Path) -> None:
    court: dict[str, Rows] = {
        "party": [{"party_id": "a", "raw_name": "TESTOWNER ANNA"},
                  {"party_id": "b", "raw_name": "TESTOWNER BORIS"}],
        "judgment_obligor": [{"judgment_uid": "j1", "party_id": p} for p in "ab"],
    }  # fmt: skip
    own = couples(0)["oh.parcels"]
    for parcel in ("39001-1", "39999-1"):  # the second is in another county
        for i, n in enumerate(("TESTOWNER BORIS", "TESTOWNER ANNA")):
            own["party"].append({"party_id": f"{parcel}-{i}", "raw_name": n})
            own["owner_snapshot"].append({"parcel_uid": parcel, "party_id": f"{parcel}-{i}"})
    cfg = {"two_names": {"min_matched": 50, "judgments": {
        "oh.court": {"parcels": "oh.parcels", "county": "39001"}}}}  # fmt: skip
    rows, _ = match(tmp_path, "two_names", {"oh.court": court, "oh.parcels": own}, cfg)
    assert [(r["record_a"], r["record_b"], r["grade"]) for r in rows] == [
        ("oh.court:j1", "39001-1", "possible")]  # fmt: skip


def test_ein_reads_only_company_numbers(tmp_path: Path) -> None:
    world: World = {
        TX: {"business": [
            {"sos_id": "TX-FT:10000000011", "name": "TESTOWNER ALPHA LLC"},
            {"sos_id": "TX-FT:10000000029|3", "name": "TESTOWNER BETA LLC"},
            {"sos_id": "TX-FT:10000000037", "name": "GAMMA INC"},
            {"sos_id": "TX-FT:20000000045", "name": "TESTOWNER DELTA"},  # a person's number
            {"sos_id": "TX-FT:70000000045", "name": "TESTOWNER DELTA"},
        ]},
        F55: {"business": [
            {"sos_id": "EIN:000000001", "name": "Testowner Alpha, L.L.C."},
            {"sos_id": "EIN:000000002", "name": "TESTOWNER BETA HOLDINGS"},
            {"sos_id": "EIN:000000003", "name": "OMEGA CORP"},
            {"sos_id": "EIN:000000004", "name": "TESTOWNER DELTA"},
        ]},
    }  # fmt: skip
    rows, _ = match(tmp_path, "ein", world, {})
    assert [(r["ein"], r["grade"]) for r in rows] == [
        ("000000001", "proven"), ("000000002", "likely"), ("000000003", "possible")]  # fmt: skip
    assert not [r for r in rows if ":2" in r["record_a"] or ":7" in r["record_a"]]


def test_a_federal_judgment_recorded_at_the_county(tmp_path: Path) -> None:
    fed = cases(("f1", "us.nysd", "1:1800001", "TESTOWNER PLUMBERS FUND", "TESTOWNER ALPHA CORP"),
                ("f2", "us.nysd", "1:1800002", "ACME LUMBER", "TESTOWNER OMEGA CORP"))  # fmt: skip
    cty = cases(*((u, "ny.cty", u, c, d) for u, c, d in (
        ("k1", "PLUMBERS FUND", "TESTOWNER ALPHA CORP"),
        ("k2", "PLUMBERS FUND", "TESTOWNER ALPHA CORP"),
        ("k3", "PLUMBERS FUND", "TESTOWNER ALPHA CORP"),
        ("k4", "NATIONAL BANK", "TESTOWNER ALPHA CORP"),
        ("k5", "PLUMBERS FUND", "TESTOWNER ALPHA J CORP"))))  # fmt: skip
    for uid, on, amount in (("k1", "2019-02-01", 50400.0), ("k2", "2019-02-01", 90000.0),
                            ("k3", "2018-02-01", 50000.0), ("k4", "2019-02-01", 50000.0),
                            ("k5", "2023-02-01", 50000.0)):  # fmt: skip
        j = next(j for j in cty["judgment"] if j["case_uid"] == uid)
        j["entered_on"], j["principal"] = on, amount
    base = _load(fk.CONFIG)["recorded"] | {"counties": {"ny.cty": ["us.nysd"]}}
    rows, summary = match(tmp_path, "recorded", {IDB: fed, "ny.cty": cty}, {"recorded": base})
    # k3 is before the federal judgment, k4 shares only common words, k5 is years later
    assert [(r["record_b"], r["grade"]) for r in rows] == [
        ("ny.cty:j-k1", "likely"), ("ny.cty:j-k2", "possible")]  # fmt: skip
    assert summary["ny.cty"]["control_shuffled_creditor"] == {"with_amount": 0, "without_amount": 0}


def test_a_printed_number_is_a_lead_until_a_name_agrees(tmp_path: Path) -> None:
    fed = cases(("f1", "us.gamd", "1:0301312", "TESTOWNER BANK", "TESTOWNER ALPHA"))
    docs = {"d1": ("03MC1312 $3,431", "TESTOWNER ALPHA"), "d2": ("1:03-CV-01312", "OMEGA SMITH"),
            "d3": ("BOOK 1303 LOT 12", "TESTOWNER ALPHA")}  # fmt: skip
    rec: dict[str, Rows] = {
        "instrument": [{"instrument_uid": u, "doc_type": "JUDGMENT_LIEN",
                        "recorded_on": "2020-01-01", "legal_desc_raw": t}
                       for u, (t, _) in docs.items()],
        "party": [{"party_id": u, "raw_name": n} for u, (_, n) in docs.items()],
        "instrument_party": [{"instrument_uid": u, "party_id": u, "role": "debtor"} for u in docs],
    }  # fmt: skip
    cfg = {"printed": {"recorders": {"ga.rec": ["us.gamd"]}}}
    rows, _ = match(tmp_path, "printed", {IDB: fed, "ga.rec": rec}, cfg)
    assert [(r["record_a"], r["grade"]) for r in rows] == [
        ("ga.rec:d1", "likely"), ("ga.rec:d2", "possible")]  # fmt: skip


def test_config_lists_known_sources() -> None:
    from equity.adapters.registry import REGISTRY

    cfg, known = _load(fk.CONFIG), {c.source_id for c in REGISTRY}
    two = cfg["two_names"]
    used = {*cfg["docket"]["judgments"], *cfg["docket"]["dockets"], two["bankruptcies"],
            *two["parcels"], *two["judgments"],
            *(v["parcels"] for v in two["judgments"].values()),
            *cfg["ein"]["taxpayers"], *cfg["ein"]["einholders"], *cfg["recorded"]["counties"],
            *cfg["printed"]["recorders"]}  # fmt: skip
    # built and stored by adapters that wait on open pull requests
    stored = {"co.el_paso.parcels", "ny.westchester.civil_judgments", "oh.warren.judgment_liens"}
    assert used - stored <= known
    assert not [s for s in used if "fannie" in s or "freddie" in s or "ginnie" in s]
