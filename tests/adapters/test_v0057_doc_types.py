"""V0057 document types: transfer on death deeds, lien release bonds, homestead declarations,
affidavits of affixation and restrictive covenants that the recorder indexes carry are typed,
not left as OTHER or AFFIDAVIT."""

from __future__ import annotations

import re
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
import yaml

from equity.adapters.base import Fetched
from equity.adapters.registry import by_source_id
from equity.schema.enums import DOC_TYPES

ROOT = Path(__file__).resolve().parents[2]
RECORDERS = ROOT / "config" / "recorders"
FIX = ROOT / "tests" / "fixtures" / "adapters"
AT = datetime(2026, 12, 15, tzinfo=UTC)

NEW_TYPES = (
    "TRANSFER_ON_DEATH_DEED", "LIEN_RELEASE_BOND", "HOMESTEAD_DECLARATION",
    "AFFIDAVIT_OF_AFFIXATION", "RESTRICTIVE_COVENANT", "NOTICE_TO_PRESERVE_INTEREST",
)  # fmt: skip

# doc_type -> (a label that names the document, a label that names something else about it:
# its revocation, release, amendment or modification, correction, termination or waiver, a
# deed that only carries it, a lien, loan or affidavit that only mentions it, a non-homestead
# affidavit or a covenant not to compete). Labels matching the first and not the second must
# map to the doc_type.
LABELS: dict[str, tuple[str, str]] = {
    "TRANSFER_ON_DEATH_DEED": (r"TRANSFER ON DEATH", r"REVOCATION|\bREV\.? OF\b|REVOKE"),
    "LIEN_RELEASE_BOND": (r"BOND TO INDEMNIFY|BOND TO REL ML|LIEN SURETY BOND", r"$^"),
    "HOMESTEAD_DECLARATION": (
        r"(DESIGN\w*|DECLARATION|NOTICE|AFFIDAVIT) (OF )?HOMESTEAD|HOMESTEAD (DESIGN|AFFIDAVIT)|"
        r"DESIG OF HOMESTEAD|HOMESTEAD/NON-HOMESTEAD",
        r"LIEN|DEED OF TRUST|D/T|TRUST DEED|RELEASE|CANCELLATION|^NON[- ]?HOMESTEAD|^REVOKE",
    ),
    "AFFIDAVIT_OF_AFFIXATION": (r"AFFIXATION|AFFIX\. AFFID|AFF CONVERSION REAL EST", r"$^"),
    "RESTRICTIVE_COVENANT": (
        r"RESTRICT|COVENANT",
        r"CORR|RELEASE|\bREL\b|AMEND|\bAMD\b|AMDMNT|MODIF|PET TO ALTER|^DEED WITH|\bTERM|WAIV"
        r"|^COVENANT DEED$"  # Michigan's limited warranty deed: a deed
        r"|WAVIER|REPEAL|CANCEL|REVO|VARIANCE|NOT TO (?:COMPETE|SUE)",
    ),
}


def _entries() -> Iterator[tuple[str, str, str, str]]:
    """(config, code, label, doc_type) for every mapped code, and (config, label, label,
    OTHER) for every label an acclaim config reads as OTHER without a data_issue."""

    def walk(o: Any, key: str, where: str) -> Iterator[tuple[str, str, str, str]]:
        if isinstance(o, dict):
            if isinstance(o.get("doc_type"), str):
                label = o.get("name") or o.get("desc") or o.get("description") or key
                yield where, key, str(label), o["doc_type"]
            for k, v in o.items():
                yield from walk(v, str(k), where)
        elif isinstance(o, list):
            for v in o:
                yield from walk(v, key, where)

    for p in sorted(RECORDERS.rglob("*.yaml")):
        where = str(p.relative_to(ROOT))
        cfg = yaml.safe_load(p.read_text())
        yield from walk(cfg, "", where)
        for label in cfg.get("other_types") or []:
            yield where, str(label), str(label), "OTHER"


def test_new_types_are_doc_types() -> None:
    assert set(NEW_TYPES) <= set(DOC_TYPES)


@pytest.mark.parametrize("doc_type", sorted(LABELS))
def test_no_recorder_code_labelled_a_new_type_loads_as_another(doc_type: str) -> None:
    names, not_it = (re.compile(p) for p in LABELS[doc_type])
    seen = [(where, code, label, t) for where, code, label, t in _entries()
            if names.search(label.upper()) and not not_it.search(label.upper())]  # fmt: skip
    assert seen, doc_type
    assert [s for s in seen if s[3] != doc_type] == []


def test_codes_that_only_might_be_one_stay_as_they_were() -> None:
    by_code = {(w.split("/")[-1], c): t for w, c, _label, t in _entries()}
    assert by_code[("ny.nyc.acris.yaml", "RTOD")] == "OTHER"  # revocation of a TOD deed
    assert by_code[("ut.utah.recorder_index.yaml", "TOD")] == "OTHER"  # meaning not read
    assert by_code[("tx.somervell.recorder_index.yaml", "HMST")] == "OTHER"  # bare HOMESTEAD
    assert by_code[("tx.dallam.recorder_index.yaml", "AFFNHOME")] == "AFFIDAVIT"  # non-homestead
    assert by_code[("tx.calhoun.recorder_index.yaml", "IB")] == "OTHER"  # indemnity bond
    assert by_code[("tx.mclennan.recorder_index.yaml", "RELRESTRICT")] == "OTHER"
    assert by_code[("ne.johnson.recorder_index.yaml", "REVTOD")] == "OTHER"  # REV OF a TOD deed
    assert by_code[("tx.wood.recorder_index.yaml", "NHAF")] == "OTHER"  # non-homestead
    assert by_code[("ne.washington.recorder_index.yaml", "TCOV")] == "OTHER"  # termination
    assert by_code[("tx.lamar.recorder_index.yaml", "WR")] == "OTHER"  # waiver
    assert by_code[("ne.johnson.recorder_index.yaml", "COVNTC")] == "OTHER"  # not to compete
    # federal tax lien withdrawals and discharges stay releases (lien_status matches RELEASE)
    assert by_code[("tx.williamson.recorder_index.yaml", "WDLFT")] == "RELEASE"
    assert by_code[("tx.williamson.recorder_index.yaml", "CDP")] == "PARTIAL_RELEASE"


def _instruments(source_id: str) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for path in sorted((FIX / source_id).glob("*.json")):
        fetched = Fetched(source_id, path.as_uri(), AT, 200, path.read_bytes(), "application/json")
        out += [dict(r.row) for r in by_source_id(source_id)().normalize(fetched)
                if r.table == "instrument"]  # fmt: skip
    return out


@pytest.mark.parametrize(
    ("source_id", "raw", "doc_type"),
    [
        ("ms.desoto.recorder_index", "TOD", "TRANSFER_ON_DEATH_DEED"),
        ("sc.horry.recorder_index", "RESTRICTIONS", "RESTRICTIVE_COVENANT"),
        ("tx.taylor.recorder_index", "DESIGN HOMESTEAD", "HOMESTEAD_DECLARATION"),
        ("tx.williamson.recorder_index", "RESTRICTIONS", "RESTRICTIVE_COVENANT"),
        ("ky.fayette.recorder_daily_notebook", "RESTRICT/COVENANTS", "RESTRICTIVE_COVENANT"),
    ],
)
def test_recorded_fixtures_load_the_new_types(source_id: str, raw: str, doc_type: str) -> None:
    inst = [r for r in _instruments(source_id) if r["doc_type_raw"] == raw]
    assert inst and {r["doc_type"] for r in inst} == {doc_type}
