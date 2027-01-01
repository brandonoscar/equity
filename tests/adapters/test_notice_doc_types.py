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
    r"REQ|DEMAND|CANC\w*( OF)? NOTICE|RELEASE|\bRELS?\b|WITHDRAW|TERMINAT|RESCI|RECIS|DISMIS"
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


def _labelled_types() -> list[tuple[str, str, str]]:
    """(source_id, printed label, doc_type) of every code in every recorder config."""
    out = []
    for path in sorted((ROOT / "config" / "recorders").rglob("*.yaml")):
        cfg = yaml.load(path.read_text(encoding="utf-8"), Loader=LOADER)  # noqa: S506
        for section in ("codes", "doc_types"):
            entries = cfg.get(section) if isinstance(cfg, dict) else None
            for code, spec in entries.items() if isinstance(entries, dict) else ():
                if isinstance(spec, dict) and "doc_type" in spec:
                    label = " ".join(str(spec.get("desc") or spec.get("name") or code).split())
                    out.append((str(cfg.get("source_id")), label.upper(), spec["doc_type"]))
    return out


LOADER: Any = getattr(yaml, "CSafeLoader", yaml.SafeLoader)
# The spellings NOTICE_LABEL misses: NTC / NOTC / NOT for notice, DEF for default, TRUSTEES
# NOTICE OF SALE, and a mortgage's or trust deed's notice of sale.
SHORT_NOTICE = re.compile(
    r"\b(NTC|NOTC|NOT) (OF )?(DEFAULT|DEF)\b|NOTICE (AMEND |OF )?DEF(AULT)?\b|NOTICE/DEFAULT"
    r"|\b(NOTICE|NTC|NOTC) OF TRUSTEE'?S? SALE|TRUSTEE'?S? NOTICE (OF )?SALE"
    r"|(MORTGAGE|TRUST DEED) - (AMENDED )?NOTICE OF SALE|NOTICE OF SALE U/DEED TRUST"
)
# PRT C: Millard UT's short "partial cancellation" (Juab UT spells out PARTIAL CANCELLATION
# OF DEFAULT).
ENDS_A_NOTICE = re.compile(
    r"\bRECIS|RESCI|DISMIS|WITHDR|\bCANCEL(LED)? NOTICE|\bRELEASE\b|\bPRT C\b"
)
ABOUT_A_NOTICE = re.compile(r"AFF|INSTRUCTION|PROOF|\bPRF\b|\bCAN\b|CANC|DISC|POSTPON|CONTINU")


def test_a_shortened_notice_label_is_typed_like_the_full_one() -> None:
    left = [(sid, label) for sid, label, doc_type in _labelled_types()
            if doc_type == "OTHER" and SHORT_NOTICE.search(label)
            and not NOT_A_NOTICE.search(label) and not ENDS_A_NOTICE.search(label)
            and not ABOUT_A_NOTICE.search(label)]  # fmt: skip
    assert left == []


def test_a_document_that_ends_a_default_or_sale_is_not_typed_as_one() -> None:
    wrong = [(sid, label) for sid, label, doc_type in _labelled_types()
             if doc_type in ("NOTICE_OF_DEFAULT", "NOTICE_OF_SALE")
             and ENDS_A_NOTICE.search(label)]  # fmt: skip
    assert wrong == []
