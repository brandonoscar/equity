"""Edges of the matcher's hidden debt types (resolve.hidden_type_filter): papers about a hidden
lien. The index hides a release, correction or the like that cites only a child-support or
hospital lien with it (restricted_docs.sync, ABOUT); a people run must not bring its party back.
Names are invented."""

from __future__ import annotations

from pathlib import Path

import duckdb

from equity.matching.resolve import run
from tests.test_resolve import _write

# A recorder index with a config in config/recorders/ that a state run reads with no doc-type
# limit (STATES["FL"]): its SAT / REL satisfactions name the debtor with role debtor.
SOURCE = "fl.hillsborough.or"


def _lake(
    lk: Path,
    docs: dict[str, tuple[str | None, str, str]],
    refs: list[tuple[str, str, str]],
    lots: dict[str, str] | None = None,
) -> None:
    d, o = lk / SOURCE, lk / "zz.parcels"
    names = ("ALPHA", "BRAVO", "CHARLIE")
    _write(d / "address" / "0.parquet", [
        {"address_id": f"a{n}", "line1": f"{n} TEST ST", "city": "TAMPA", "zip5": "33602"}
        for n in range(1, 4)])  # fmt: skip
    _write(d / "party" / "0.parquet", [
        {"party_id": f"d{n}", "raw_name": f"TESTOWNER {w}", "party_kind": "person",
         "org_name_norm": None, "address_id": f"a{n}"}
        for n, w in enumerate(names, 1)])  # fmt: skip
    _write(d / "instrument" / "0.parquet", [
        {"instrument_uid": i, "source_id": SOURCE, "doc_type": t, "doc_type_raw": raw,
         "recorded_on": "2024-01-01", "principal_amount": 1000.0}
        for i, (_, raw, t) in docs.items()])  # fmt: skip
    _write(d / "instrument_party" / "0.parquet", [
        {"instrument_uid": i, "party_id": p, "role": "debtor"}
        for i, (p, _, _) in docs.items() if p])  # fmt: skip
    _write(
        d / "instrument_ref" / "0.parquet",
        [{"from_uid": f, "to_uid": t, "ref_type": r, "source_id": SOURCE} for f, t, r in refs],
    )
    if lots:
        _write(
            d / "instrument_parcel" / "0.parquet",
            [{"instrument_uid": i, "parcel_uid": p} for i, p in lots.items()],
        )
    _write(o / "address" / "0.parquet", [
        {"address_id": f"m{n}", "line1": f"{n} TEST ST", "city": "TAMPA", "zip5": "33602"}
        for n in range(1, 4)])  # fmt: skip
    _write(o / "party" / "0.parquet", [
        {"party_id": f"o{n}", "raw_name": f"TESTOWNER {w}", "party_kind": "person",
         "org_name_norm": None, "address_id": f"m{n}"}
        for n, w in enumerate(names, 1)])  # fmt: skip
    _write(
        o / "owner_snapshot" / "0.parquet",
        [{"parcel_uid": f"p{n}", "party_id": f"o{n}"} for n in range(1, 4)],
    )
    _write(
        o / "parcel" / "0.parquet",
        [{"parcel_uid": f"p{n}", "situs_address_id": f"m{n}"} for n in range(1, 4)],
    )


def _matched(out: Path) -> set[str]:
    return {
        r[0]
        for r in duckdb.connect()
        .execute(f"SELECT DISTINCT instrument_uid FROM '{out.as_posix()}/matches.parquet'")
        .fetchall()
    }


def _people(out: Path, table: str) -> set[str]:
    return {
        r[0]
        for r in duckdb.connect()
        .execute(f"SELECT DISTINCT debtor_party_id FROM '{out.as_posix()}/{table}.parquet'")
        .fetchall()
    }


def test_a_satisfaction_of_only_a_hospital_lien_does_not_bring_its_debtor_back(
    tmp_path: Path,
) -> None:
    """A satisfaction (RELEASE, printed "SATISFACTION") that releases nothing but a hospital lien
    is hidden with it in the index; in a run that reads the source with no doc-type limit its
    debtor must not reach matches or debtor_summary. A judgment beside it still matches."""
    lk, out = tmp_path / "lake", tmp_path / "out"
    _lake(lk, {
        "h1": ("d1", "HOSPITAL LIEN", "STATUTORY_LIEN"),
        "s1": ("d2", "SATISFACTION", "RELEASE"),
        "j1": ("d3", "JUDGMENT", "JUDGMENT_LIEN"),
    }, [("s1", "h1", "releases")])  # fmt: skip
    run(lk, out, [SOURCE], ["zz.parcels"])
    assert _matched(out) == {"j1"}
    assert _people(out, "debtor_summary") == {"d3"}


def test_a_correction_of_only_a_hospital_lien_names_no_owner_through_its_parcel(
    tmp_path: Path,
) -> None:
    """A correction (MODIFICATION) that cites nothing but a hospital lien and names a parcel but
    no debtor becomes the stand-in debtor "owner-of:<parcel>", matched to the parcel's owner: the
    person behind the hidden lien is matched through its paper."""
    lk, out = tmp_path / "lake", tmp_path / "out"
    _lake(lk, {
        "h1": (None, "HOSPITAL LIEN", "STATUTORY_LIEN"),
        "c1": (None, "CORRECTIVE AFFIDAVIT", "MODIFICATION"),
        "j1": ("d3", "JUDGMENT", "JUDGMENT_LIEN"),
    }, [("c1", "h1", "corrects")], lots={"h1": "p1", "c1": "p1"})  # fmt: skip
    run(lk, out, [SOURCE], ["zz.parcels"], parcel_on_lien=True)
    assert _matched(out) == {"j1"}
