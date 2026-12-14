"""equity.lead_export over the derived-facts fixture run (pseudonymous test names)."""

from __future__ import annotations

import csv
import datetime as dt
import json
from pathlib import Path

import pytest

from equity import lead_export
from equity.rules import searches

from .test_derived_facts import _run, config, lake  # noqa: F401  (fixtures)
from .test_resolve import _addr, _write


def _rows(path: Path) -> list[dict[str, str]]:
    with path.open() as f:
        return list(csv.DictReader(f))


def test_export_lists_unpaid_claims_with_holder_debtors_reasons_and_assets(
    lake: Path,  # noqa: F811
    tmp_path: Path,
    config: None,  # noqa: F811
) -> None:
    _run(lake, tmp_path / "zz")
    # The holder's registry entry (OLD BANK, FDIC:1) with its principal address.
    _write(lake / "zz.sos" / "business" / "1.parquet", [
        {"sos_id": "FDIC:1", "name": "Old Bank", "principal_address_id": "hb1"}])  # fmt: skip
    _write(lake / "zz.sos" / "address" / "1.parquet", [_addr("hb1", "1 BANK PLZ", "10005")])
    log = tmp_path / "contact_log.jsonl"
    when = dt.datetime(2026, 12, 1, 15, 0, tzinfo=dt.UTC)
    lead_export.add_contact("i1", "phone", "holder's counsel", path=log, now=when)
    out = tmp_path / "leads.csv"
    kw = {"derived": tmp_path, "lake": lake, "registry": ["zz.sos"], "log": log}
    assert lead_export.export("ZZ", out, **kw) == 2  # type: ignore[arg-type]
    i1, i3 = _rows(out)  # largest first: i1 $1,000, then i3 $700; i2 is released
    keys = (
        "claim_uid",
        "amount",
        "holder_names",
        "holder_registry_status",
        "debtor_names",
        "parcels",
        "counties",
        "contacts",
        "last_contact_on",
    )
    assert [i1[k] for k in keys] == ["i1", "1000.0", "OLD BANK", "FDIC:1 inactive",
                                     "JOHN A SMITH", "36047-3; 36061-1; 36061-2",
                                     "36047; 36061", "1", "2026-12-01"]  # fmt: skip
    assert i1["holder_registry_address"].startswith("1 BANK PLZ")
    assert "holder_registry_status" in i1["reasons"].split("; ")
    assert (i3["claim_uid"], i3["parcels_matched"], i3["contacts"]) == ("i3", "0", "0")
    assert "instrument_unmatched" in i3["reasons"].split("; ")
    # Filters: a matched parcel's county, a minimum amount, a saved search's rows.
    assert lead_export.export("ZZ", out, county="36047", **kw) == 1  # type: ignore[arg-type]
    assert lead_export.export("ZZ", out, min_amount=800, **kw) == 1  # type: ignore[arg-type]
    spec = searches.load(Path(__file__).parents[1] / "config/searches/open_claims.yaml")
    searches.run_search(spec, "zz", tmp_path)
    assert lead_export.export("ZZ", out, search="open_claims", **kw) == 2  # type: ignore[arg-type]
    spec = searches.load(Path(__file__).parents[1] / "config/searches/review_by_value.yaml")
    searches.run_search(spec, "zz", tmp_path)
    with pytest.raises(ValueError, match="no claim_uid"):
        lead_export.export("ZZ", out, search="review_by_value", **kw)  # type: ignore[arg-type]
    with pytest.raises(FileNotFoundError, match="no output"):
        lead_export.export("ZZ", out, search="nope", **kw)  # type: ignore[arg-type]
    with pytest.raises(FileNotFoundError, match="no claims"):
        lead_export.export("XX", out, **kw)  # type: ignore[arg-type]


def test_the_contact_log_only_appends(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                      capsys: pytest.CaptureFixture[str]) -> None:  # fmt: skip
    log = tmp_path / "d" / "contact_log.jsonl"
    monkeypatch.setattr(lead_export, "CONTACT_LOG", log)
    monkeypatch.setattr(lead_export.read_log, "__defaults__", (log,))
    monkeypatch.setattr(lead_export.add_contact, "__defaults__", (log, None))
    assert lead_export.main(["log", "add", "--claim", "c1", "--channel", "mail"]) == 0
    assert lead_export.main(["log", "add", "--claim", "c2", "--channel", "phone",
                             "--note", "no answer"]) == 0  # fmt: skip
    capsys.readouterr()
    assert lead_export.main(["log", "list", "--claim", "c2"]) == 0
    got = [json.loads(x) for x in capsys.readouterr().out.splitlines()]
    assert [(r["claim_uid"], r["channel"], r["note"]) for r in got] == [
        ("c2", "phone", "no answer")
    ]
    assert len(log.read_text().splitlines()) == 2
    with pytest.raises(ValueError, match="claim and a channel"):
        lead_export.add_contact("", "phone", "", path=log)
    assert lead_export.main(["export", "--run", "XX", "--derived", str(tmp_path)]) == 1
