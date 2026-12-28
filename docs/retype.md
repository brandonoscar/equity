# Retyping stored records without re-fetching

A rule change (a new judgment class, a corrected OTHER code) should fix the records already
stored, not just new loads. But the hosted loader keeps each record's **printed type**
(`instrument.doc_type_raw`) and **index text** (`legal_desc_raw`) and discards the original page,
so the fix cannot be made by reloading the county. `equity.retype` recomputes labels from those
stored fields alone — and is honest about where that is not possible.

## What retypes faithfully (proven on every stored sample)

`tests/test_retype.py` replays every recorder fixture (the raw pages) and compares a fresh load
against a retype computed from the stored fields.

- **judgment_class — every judgment source, 2,447 / 2,447 rows, 0 divergence.** The rule in
  `equity.judgment_filings` reads only `doc_type_raw` and `legal_desc_raw`, both stored, so a
  stored judgment's class can always be recomputed. This is what lets judgment labels (task 7's
  classes) be fixed on stored rows without reloading.
- **doc_type — the `doc_type: {field, map, default}` recorder family.** Where the stored
  `doc_type_raw` is the mapped field, `map(doc_type_raw)` reproduces the load exactly (84 sources
  in the current fixtures). This is the mechanism that would apply task 8's OTHER corrections to
  stored rows.

## What cannot be retyped from stored data (refused — needs the page)

A source whose `doc_type` is built in adapter code, through a shared lexicon, or from a field
other than the stored `doc_type_raw` cannot be reproduced from stored data. The test lists them
in `REFUSE_DOC_TYPE`; today that is 14 sources, all ones that store a descriptive `doc_type_raw`
(e.g. `property sale, document type not stated`) while mapping some other field:

```
al.montgomery.code_violations  az.santa_cruz.property_sales  co.mesa.last_sale
co.washington.property_sales   ct.sots.liens                 fl.franklin.property_sales
fl.suwannee.property_sales     ky.louisville.metro_foreclosures
nc.gaston.tax_foreclosures     nv.douglas.property_sales     nv.humboldt.property_sales
or.sos.ucc                     sd.dor.property_sales         wa.lincoln.property_sales
```

The compiled-index family (type via a shared lexicon, not a per-field map) is likewise outside
the doc_type retype for now and is left to a fresh load. If a new source ever stops matching, the
faithfulness test fails until it is listed — the refuse-list cannot silently rot.

## Telling a retyped part from a loaded one

`retype.config_version()` is a short, stable hash of the rule configs a retype depends on
(`doc_types.yaml`, `judgment_classes.yaml`, `judgment_filings.yaml`, `type_corrections.yaml`). A
part should carry the version that produced it, so retyping runs only when the rules changed.

### Lines for the owner (lake.py — owned by another session)

When `lake.py` writes a part, stamp it with the rule-config version:

```python
from equity.retype import config_version

# in the part's manifest / metadata, alongside the adapter_version already recorded:
manifest["rule_config_version"] = config_version()
```

A retype pass then reprocesses only parts whose stored `rule_config_version` differs from the
current one.

## Not done / needs your sign-off

This module only **reads and recomputes**; it writes nothing. Running a retype over stored
counties into a separate local folder, and uploading any retyped copy, needs the owner's yes —
and the refused platforms above still need a fresh load, not a retype.
