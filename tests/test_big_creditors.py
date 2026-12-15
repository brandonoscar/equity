"""equity.big_creditors: mega-bank creditors from an FDIC-shaped listing (pseudonymous names)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from equity import big_creditors
from equity.intake_screen import Solvent, load, org_key, screen

M = 10_000_000  # thousands: $10B

# 1 and 2 are mega banks; 3 is a small active bank that shares 2's name and had a name one
# of 1's predecessors also had; 4-6 are gone (4 and 5 into 1, 6 into the small bank 3).
BANKS = [
    {"CERT": 1, "NAME": "TESTMEGA BANK, National Association", "ASSET": 2 * M, "ACTIVE": 1,
     "ULTCERT": 1, "NAMEHCR": "TESTMEGA FINANCIAL CORP", "PRIORNAME1": "TESTOLDNAME BANK",
     "PRIORNAME2": "TESTMEGA REGIONAL BANK AND TRUST OF OHIO",
     "PRIORNAME3": "TESTPREFIX BANK AND TRUST OF INDIANA"},
    {"CERT": 2, "NAME": "TESTCITY BANK", "ASSET": M, "ACTIVE": 1, "ULTCERT": 2},
    {"CERT": 3, "NAME": "TESTCITY BANK", "ASSET": 50_000, "ACTIVE": 1, "ULTCERT": 3,
     "PRIORNAME1": "TESTPREFIX BANK AND TRUST OF OHIO"},
    {"CERT": 4, "NAME": "TESTWAYBACK BANK NATIONAL ASSOCIATION", "ASSET": M + 1, "ACTIVE": 0,
     "ULTCERT": 1, "NAMEHCR": "TESTWAYBACK HOLDINGS INC"},
    {"CERT": 5, "NAME": "TESTTOWN BANK", "ASSET": 100, "ACTIVE": 0, "ULTCERT": 1,
     "NAMEHCR": "TESTTOWN BANCSHARES INC"},
    {"CERT": 6, "NAME": "TESTTOWN BANK", "ASSET": 90, "ACTIVE": 0, "ULTCERT": 3},
]  # fmt: skip


def _fetch(params: dict[str, str]) -> dict[str, Any]:
    f = params["filters"]
    if "ASSET" in f:
        rows = [b for b in BANKS if b["ACTIVE"] == 1 and b["ASSET"] >= M]
    else:
        rows = [b for b in BANKS if f == f"ACTIVE:{b['ACTIVE']}"]
    rows = rows[int(params["offset"]) :]
    return {"data": [{"data": b} for b in rows], "meta": {"total": len(rows)}}


def _list(tmp_path: Path) -> big_creditors.BigCreditors:
    listing = big_creditors.build(M, _fetch, today="2026-12-15")
    path = tmp_path / "big.json"
    big_creditors.write(listing, path)
    return big_creditors.load(path, cut_at=29)


def test_build_takes_names_predecessors_and_holding_companies_but_not_shared_names() -> None:
    listing = big_creditors.build(M, _fetch, today="2026-12-15")
    one, two = listing["banks"]
    assert one["cert"] == 1
    assert {"TESTMEGA BANK", "TESTMEGA FINANCIAL", "TESTOLDNAME BANK", "TESTWAYBACK BANK",
            "TESTWAYBACK HOLDINGS"} <= set(one["keys"])  # fmt: skip
    # A small predecessor's holding company is not taken; nor is a predecessor's name that a
    # bank merged into the small bank also had.
    assert "TESTTOWN BANCSHARES" not in one["keys"]
    assert "TESTTOWN BANK" not in one["keys"]
    # 2's own name is also the small bank's: not screened, kept as shared.
    assert (two["keys"], two["shared"]) == ([], ["TESTCITY BANK"])


def test_match_reads_forms_cut_names_spacing_and_et_al(tmp_path: Path) -> None:
    big = _list(tmp_path)
    for name in ["TESTMEGA BANK, N.A., ET AL", "TESTMEGA BANK NATIONAL ASSOCI",
                 "TEST MEGA BANK NA", "TESTOLDNAME BANK", "TESTWAYBACK BANK NATIONAL ASS",
                 "TESTMEGA REGIONAL BANK AND TR"]:  # fmt: skip
        label = big.match(name)
        assert label is not None and "FDIC cert 1," in label, name
    assert "$20B assets" in str(big.match("TESTMEGA BANK"))
    # Cut names that also begin another bank's name, shared names, and other creditors.
    for name in ["TESTPREFIX BANK AND TRUST OF", "TESTCITY BANK", "TESTTOWN BANK",
                 "TESTOWNER DEVCO LLC", ""]:  # fmt: skip
        assert big.match(name) is None, name
    assert "FDIC cert 2," in str(big.shared("TESTCITY BANK, ET AL"))


def test_screen_drops_a_mega_bank_creditor_and_flags_a_shared_name(tmp_path: Path) -> None:
    big = _list(tmp_path)
    sc, solvent = load(), Solvent(keys={})
    row = {"source_id": "zz.test", "debtor_names": "TESTOWNER DEVCO LLC", "amount": 90000.0}
    won = screen(row | {"creditor_names": "TESTMEGA BANK NA; TESTOWNER JANE"}, sc, solvent, big)
    assert won.reasons == ["big_creditor"]
    assert any("creditor match TESTMEGA BANK NA (mega bank" in n for n in won.notes)
    maybe = screen(row | {"creditor_names": "TESTCITY BANK"}, sc, solvent, big)
    assert (maybe.reasons, maybe.flags) == ([], ["maybe_big_creditor"])
    plain = screen(row | {"creditor_names": "TESTOWNER JANE"}, sc, solvent, big)
    assert (plain.reasons, plain.flags) == ([], [])


def test_a_missing_list_screens_nothing(tmp_path: Path) -> None:
    assert big_creditors.load(tmp_path / "none.json").match("TESTMEGA BANK") is None


def test_the_outside_names_are_kept_beside_the_list(tmp_path: Path) -> None:
    """Two files, each under the repository's 1 MB limit for a tracked file; a list written
    before the split (outside inside it) still loads."""
    listing = big_creditors.build(M, _fetch, today="2026-12-15")
    path = tmp_path / "big.json"
    big_creditors.write(listing, path)
    side = big_creditors.outside_path(path)
    assert side.name == "big_outside.json"
    assert "outside" not in json.loads(path.read_text())
    assert json.loads(side.read_text()) == listing["outside"]
    split = big_creditors.load(path)
    old = tmp_path / "old.json"
    old.write_text(json.dumps(listing))
    whole = big_creditors.load(old)
    assert (split.keys, split.outside) == (whole.keys, whole.outside)
    assert split.outside  # the fixture has names outside the list


def test_org_key_reads_ampersand_and_trailing_et_al() -> None:
    assert org_key("TESTA & TESTB BANK") == org_key("TESTA AND TESTB BANK")
    assert org_key("TESTCO INC, ET AL") == org_key("TESTCO INC") == "TESTCO"
