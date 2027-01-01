"""Proof that stored records can be retyped without re-fetching, and which platforms cannot.

For every stored recorder sample (tests/fixtures/adapters/<source_id>/, the raw pages), a fresh
load is compared against a retype computed from the STORED fields only:

* judgment_class must match for every judgment source (hard invariant: 0 divergence); and
* doc_type must match for every `doc_type: {field, map, default}` source except the ones in
  REFUSE_DOC_TYPE, whose type is not a function of the stored doc_type_raw and so genuinely needs
  the page.
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import yaml

from equity.adapters import registry
from equity.adapters.base import Fetched
from equity.judgment_filings import judgment_class, load_classes
from equity.retype import config_version, doc_type_specs, retype_judgment_class

FIX = Path(__file__).resolve().parent / "fixtures" / "adapters"
CONFIG = Path(__file__).resolve().parent.parent / "config"
AT = datetime(2026, 12, 31, tzinfo=UTC)

# Sources that declare a doc_type map yet set doc_type_raw to a descriptive string or a different
# field, so map(doc_type_raw) does not reproduce the load. These cannot be retyped from stored
# data -- they are refused, and need the original page. (If a new source joins this set, the
# faithfulness test below fails loudly until it is listed here.)
REFUSE_DOC_TYPE = frozenset(
    {
        "al.montgomery.code_violations",
        "az.santa_cruz.property_sales",
        "co.mesa.last_sale",
        "co.washington.property_sales",
        "ct.sots.liens",
        "fl.franklin.property_sales",
        "fl.suwannee.property_sales",
        "ky.louisville.metro_foreclosures",
        "nc.gaston.tax_foreclosures",
        "nv.douglas.property_sales",
        "nv.humboldt.property_sales",
        "or.sos.ucc",
        "sd.dor.property_sales",
        "wa.lincoln.property_sales",
    }
)


def _instruments(source_id: str):  # type: ignore[no-untyped-def]
    d = FIX / source_id
    if not d.is_dir():
        return
    try:
        adapter = registry.by_source_id(source_id)()
    except Exception:
        return
    for path in sorted(d.glob("*")):
        fetched = Fetched(source_id, path.as_uri(), AT, 200, path.read_bytes(),
                          "application/octet-stream")  # fmt: skip
        for item in adapter.normalize(fetched):
            if item.table == "instrument":
                yield dict(item.row)


def _judgment_sources() -> list[str]:
    jf = yaml.safe_load((CONFIG / "judgment_filings.yaml").read_text())
    src = jf.get("sources", jf)
    return [s for s in src if s != "sources"]


def test_judgment_class_retypes_exactly_from_stored_fields() -> None:
    """Every judgment row's class, recomputed from stored doc_type_raw + legal_desc_raw, equals a
    fresh load. This is what lets stored judgment labels be fixed without reloading the county."""
    rules = load_classes()
    checked = 0
    for sid in _judgment_sources():
        for row in _instruments(sid):
            fresh = judgment_class(row, rules)
            again = retype_judgment_class(
                sid, row.get("doc_type_raw"), row.get("legal_desc_raw"), rules
            )
            raw = row.get("doc_type_raw")
            assert again == fresh, f"{sid}: {raw!r} fresh={fresh} retype={again}"
            checked += 1
    assert checked > 0, "no judgment fixtures were checked"


def test_doc_type_retypes_for_the_spec_family_except_the_refused() -> None:
    specs = doc_type_specs()
    faithful_sources = 0
    for sid, spec in specs.items():
        rows = list(_instruments(sid))
        if not rows:
            continue
        diverged = [r for r in rows if spec.of(r.get("doc_type_raw")) != str(r.get("doc_type"))]
        if sid in REFUSE_DOC_TYPE:
            assert diverged, f"{sid} is listed as refused but now retypes cleanly; drop it"
        else:
            assert not diverged, (
                f"{sid}: {len(diverged)} row(s) do not retype from doc_type_raw, e.g. "
                f"{diverged[0].get('doc_type_raw')!r} -> fresh {diverged[0].get('doc_type')} vs "
                f"retype {spec.of(diverged[0].get('doc_type_raw'))}; add it to REFUSE_DOC_TYPE"
            )
            faithful_sources += 1
    assert faithful_sources > 50, "expected many Spec-family sources to retype faithfully"


def test_config_version_is_stable_and_follows_the_rules(tmp_path: Path) -> None:
    assert config_version() == config_version()
    (tmp_path / "doc_types.yaml").write_text("a: 1\n", encoding="utf-8")
    one = config_version(tmp_path)
    (tmp_path / "doc_types.yaml").write_text("a: 2\n", encoding="utf-8")
    assert config_version(tmp_path) != one
    assert len(one) == 12
