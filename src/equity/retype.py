"""Recompute a stored record's type labels from the fields already stored, without re-fetching.

The hosted loader keeps each record's printed type (``instrument.doc_type_raw``) and index text
(``legal_desc_raw``) but not the original page, so a rule change cannot be replayed by reloading.
This module recomputes, from those stored fields alone:

* **judgment_class** -- provably identical to a fresh load for every judgment source, because the
  rule in :mod:`equity.judgment_filings` reads only ``doc_type_raw`` and ``legal_desc_raw``; and
* **doc_type** -- for the ``doc_type: {field, map, default}`` recorder family, by looking the
  stored printed type up in the config's own map. This reproduces the load only where the stored
  ``doc_type_raw`` is the mapped field. A source whose type is built in adapter code, through a
  shared lexicon, or from some other field cannot be retyped from stored data and must be
  **refused** (it needs the page).

What is and is not faithfully retypable is not asserted from belief here: ``tests/test_retype.py``
replays every stored recorder sample and checks retype against a fresh load, and lists the refused
platforms. :func:`config_version` stamps which rule configs a result used, so a retyped part can
be told apart from a freshly loaded one.

Applying a retype -- rewriting stored rows -- needs the owner's sign-off; nothing here writes.
No AI, no network.
"""

from __future__ import annotations

import hashlib
from collections.abc import Mapping
from pathlib import Path

import yaml

from equity.judgment_filings import ClassRule, judgment_class

CONFIG_DIR = Path(__file__).resolve().parent.parent.parent / "config"
OTHER = "OTHER"

# The rule configs a retype depends on; config_version stamps their combined content.
RULE_CONFIGS = ("doc_types.yaml", "judgment_classes.yaml", "judgment_filings.yaml",
                "type_corrections.yaml")  # fmt: skip


class DocTypeSpec:
    """A recorder config's ``doc_type: {field, map, default}`` block, read for replay."""

    __slots__ = ("default", "field", "mapping")

    def __init__(self, field: str, mapping: Mapping[str, str], default: str) -> None:
        self.field = field
        self.mapping = {str(k).strip().upper(): str(v) for k, v in mapping.items()}
        self.default = default

    def of(self, doc_type_raw: str | None) -> str:
        """The doc_type for a stored printed type, exactly as the adapter's ``_doc_type`` maps it
        when ``doc_type_raw`` is the mapped field."""
        return self.mapping.get(str(doc_type_raw or "").strip().upper(), self.default)


def doc_type_specs(config_dir: Path | None = None) -> dict[str, DocTypeSpec]:
    """{source_id: DocTypeSpec} for every config with a ``doc_type: {field, map, default}`` block.
    Constant-``doc_type`` configs are left out: a constant needs no stored field to replay."""
    base = config_dir or CONFIG_DIR
    out: dict[str, DocTypeSpec] = {}
    for path in sorted(base.rglob("*.yaml")):
        try:
            data = yaml.safe_load(path.read_text(encoding="utf-8"))
        except yaml.YAMLError:
            continue
        if not isinstance(data, dict):
            continue
        spec = data.get("doc_type")
        if not (isinstance(spec, dict) and isinstance(spec.get("map"), dict) and spec.get("field")):
            continue
        sid = str(data.get("source_id") or path.stem)
        out[sid] = DocTypeSpec(str(spec["field"]), spec["map"], str(spec.get("default") or OTHER))
    return out


def retype_judgment_class(
    source_id: str,
    doc_type_raw: str | None,
    legal_desc_raw: str | None,
    rule_sets: Mapping[str, tuple[ClassRule, ...]],
) -> str | None:
    """The judgment_class recomputed from stored fields only. Identical to a fresh load for every
    judgment source (the rule reads only these two fields); see the proof in the tests."""
    row = {"source_id": source_id, "doc_type_raw": doc_type_raw, "legal_desc_raw": legal_desc_raw}
    return judgment_class(row, rule_sets)


def config_version(config_dir: Path | None = None) -> str:
    """A short, stable stamp of the rule configs a retype depends on. lake.py records this on each
    part it writes, so a retyped part can be told from a freshly loaded one and retyped again only
    when the stamp changed. Missing configs are folded in as empty, so the stamp is defined even
    before a config exists."""
    base = config_dir or CONFIG_DIR
    h = hashlib.sha256()
    for name in RULE_CONFIGS:
        path = base / name
        h.update(name.encode("utf-8"))
        h.update(b"\0")
        h.update(path.read_bytes() if path.is_file() else b"")
        h.update(b"\0")
    return h.hexdigest()[:12]
