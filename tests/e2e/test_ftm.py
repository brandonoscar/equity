"""FollowTheMoney export (equity.ftm) on a synthetic world: the entities, their links, the
privacy rules (suppressed names refused, restricted kinds left out) and the action log."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from equity import ftm
from tests.e2e.test_restricted import CS, DEBTOR, NAME, OWNER, _kinds
from tests.e2e.test_restricted import world as world


def _by_schema(b: ftm.Builder) -> dict[str, list[dict[str, Any]]]:
    out: dict[str, list[dict[str, Any]]] = {}
    for e in b.entities.values():
        out.setdefault(e["schema"], []).append(e)
    return out


def test_party_and_lead_export(world: Any, tmp_path: Path) -> None:
    con = world(False)
    b = ftm.Builder()
    me = ftm.party_entities(b, con, DEBTOR, creditors=True)
    s = _by_schema(b)
    assert me is not None and b.entities[me]["properties"]["name"] == [NAME]
    debt = s["Debt"][0]["properties"]
    assert debt["debtor"] == [me] and debt["amount"] == ["25000.0"]
    assert debt["date"] == ["2025-01-15"] and debt["publisher"] == [CS]
    creditor = b.entities[debt["creditor"][0]]["properties"]["name"]
    assert creditor == ["TESTOWNER BETA SMITH"]
    # the owner side and the parcel, through the lead
    lead_id = int(con.execute("SELECT lead_id FROM leads").fetchone()[0])
    ids = ftm.lead_entities(b, con, lead_id)
    s = _by_schema(b)
    assert len(ids) == 2 and len(s["RealEstate"]) == 1
    estate = s["RealEstate"][0]
    assert estate["properties"]["registrationNumber"] == ["39001-0001"]
    own = s["Ownership"][0]["properties"]
    assert own["asset"] == [estate["id"]] and own["owner"] == [ftm.eid("party", OWNER)]
    # deterministic: a second export gives the same ids
    b2 = ftm.Builder()
    ftm.party_entities(b2, con, DEBTOR, creditors=True)
    ftm.lead_entities(b2, con, lead_id)
    assert set(b2.entities) == set(b.entities)


def test_write_logs_and_refuses_suppressed(world: Any, tmp_path: Path,
                                           monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    con = world(False)
    b = ftm.Builder()
    ftm.party_entities(b, con, DEBTOR)
    debt = next(e for e in b.entities.values() if e["schema"] == "Debt")
    assert "creditor" not in debt["properties"]  # off by default
    out = tmp_path / "x.ftm.json"
    got = ftm.write(b.entities, out, DEBTOR)
    lines = [json.loads(x) for x in out.read_text().splitlines()]
    assert got["written"] == len(lines) == len(b.entities)
    assert all(set(e) == {"id", "schema", "properties"} for e in lines)
    listed = tmp_path / "sup"
    listed.mkdir()
    (listed / "do_not_contact.csv").write_text("name\nTESTOWNER ALPHA SMITH\n")
    got = ftm.write(b.entities, tmp_path / "y.ftm.json", DEBTOR, suppression_dir=listed)
    assert got["written"] == 0 and got["suppressed"] >= 1
    assert not (tmp_path / "y.ftm.json").exists()


def test_restricted_record_is_not_exported(world: Any, tmp_path: Path,
                                           monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    con = world(True)
    monkeypatch.setenv("EQUITY_DEBT_KINDS", str(_kinds(tmp_path, True)))
    b = ftm.Builder()
    assert ftm.party_entities(b, con, DEBTOR) is None
    ftm.party_entities(b, con, OWNER)
    assert not [e for e in b.entities.values() if e["schema"] == "Debt"]
