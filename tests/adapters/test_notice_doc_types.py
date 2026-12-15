"""V0051 document types: notices of default and sale, assignments of rents and easements that
the recorder indexes carry are typed, not left as OTHER."""

from __future__ import annotations

import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml

from equity.adapters.base import Fetched
from equity.adapters.liens import LIENS_DIR, lien_adapter_for, load_lien_config

ROOT = Path(__file__).resolve().parents[2]
FIX = ROOT / "tests" / "fixtures" / "adapters"
AT = datetime(2026, 12, 14, tzinfo=UTC)


def _instruments(source_id: str) -> list[dict[str, Any]]:
    cls = lien_adapter_for(load_lien_config(LIENS_DIR / f"{source_id}.yaml"))
    out: list[dict[str, Any]] = []
    for path in sorted((FIX / source_id).glob("*.json")):
        fetched = Fetched(source_id, path.as_uri(), AT, 200, path.read_bytes(), "application/json")
        out += [dict(r.row) for r in cls().normalize(fetched) if r.table == "instrument"]
    return out


def test_las_vegas_breach_notices_are_defaults_and_trustee_sale_notices_are_sales() -> None:
    by_raw = {
        (r["doc_type_raw"], r["doc_type"])
        for r in _instruments("nv.las_vegas.foreclosure_notices_2020")
    }
    assert by_raw == {("BREACH", "NOTICE_OF_DEFAULT"),
                      ("BREACH & ELECTION TO SELL", "NOTICE_OF_DEFAULT"),
                      ("NOTICE OF TRUSTEE SALE", "NOTICE_OF_SALE")}  # fmt: skip


def test_bexar_foreclosure_sale_notices_are_notices_of_sale() -> None:
    inst = _instruments("tx.bexar.mortgage_foreclosures")
    assert inst and {r["doc_type"] for r in inst} == {"NOTICE_OF_SALE"}


# A one-line recorder code entry whose label names a notice of default or of a trustee's sale.
NOTICE_LABEL = re.compile(
    r"NOTICE OF DEFAULT|NOTICE DEFAULT|NOTICE OF (SUBSTITUTE )?TRUSTEE'?S? SALE|NT TRUSTEE SALE|"
    r"NOTICE TRUSTEES SALE|NOTICE OF SALE BY SUBSTITUTE TRUSTEE"
)
# ... and not another document about one: a request or demand for notice of default (a
# junior holder asking to be told), or the notice's cancellation, release, withdrawal or
# termination. Typed as a notice, those would show a default that is not there.
NOT_A_NOTICE = re.compile(
    r"REQ|DEMAND|CANC\w*( OF)? NOTICE|RELEASE|\bRELS?\b|WITHDRAW|TERMINAT|RESCI"
)


def test_no_recorder_code_labelled_a_default_or_sale_notice_loads_as_other() -> None:
    left = [f"{p.relative_to(ROOT)}: {line.strip()}"
            for p in sorted((ROOT / "config" / "recorders").rglob("*.yaml"))
            for line in p.read_text().splitlines()
            if NOTICE_LABEL.search(line) and not NOT_A_NOTICE.search(line)
            and "doc_type: OTHER" in line]  # fmt: skip
    assert left == []


def test_a_request_for_notice_or_a_cancelled_notice_is_not_a_notice() -> None:
    codes = {}
    for sid in ("ne.hamilton", "ne.cass"):
        cfg = yaml.safe_load((ROOT / "config" / "recorders" / f"{sid}.recorder_index.yaml")
                             .read_text())  # fmt: skip
        codes[sid] = {k: v["doc_type"] for k, v in cfg["codes"].items()}
    assert codes["ne.hamilton"]["RNDNS"] == "OTHER"  # REQUEST NOTICE OF DEFAULT/SALE
    assert codes["ne.hamilton"]["NODC"] == "OTHER"  # CANCEL NOTICE OF DEFAULT
    assert codes["ne.cass"]["DMDNTC"] == "OTHER"  # DEMAND NOTICE OF DEFAULT/SALE
    assert codes["ne.cass"]["NOTDA"] == "NOTICE_OF_DEFAULT"  # NOTICE OF DEFAULT/AMENDED
    assert codes["ne.cass"]["AMNTS"] == "NOTICE_OF_SALE"  # AMENDED NOTICE TRUSTEES SALE
