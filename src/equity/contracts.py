"""Source data contracts: the publisher's columns a source config reads, checked on every fetch.

    uv run python -m equity.contracts check --all                  # offline: configs vs contracts
    uv run python -m equity.contracts check wv.statewide.parcels   # + its fixtures (and --raw)
    uv run python -m equity.contracts show wv.statewide.parcels    # the contract, as YAML

A publisher that renames or drops a column a config maps used to fail silently: the adapter
read None for it, the rows still loaded, and the values were gone (equity.health_history only
raised `fields_changed` the next day). A contract makes that a build failure. It has two
halves:

  derived    from the source config itself (Adapter.source_columns): every column its field
             mappings reference, and the row keys among them (parcel id and county; uid and
             date). Nothing to write by hand: a new config is covered when it is added.
             Parcel layers (config/states, counties, socrata_parcels, bulk CSV) and lien,
             deed and sale lists (config/liens, config/deeds) derive one; other adapters have
             none yet (their source_columns() is None).
  override   optional, hand-written: config/contracts/<source_id>.yaml

               source_id: wv.statewide.parcels
               mapped: [parcel_id, owner1, total_value, tax_year]  # canonical fields that must
                                                                   # stay mapped (parcels)
               required: [TAXYEAR]          # checked even where the API omits nulls (Socrata)
               columns:                     # per-column rules on the fetched values
                 TAXYEAR: {type: integer, not_null: true, min: 1990, max: 2100}
                 TOTVALUE: {type: number, min: 0, max_null_share: 0.2}

             types: string, number, integer, boolean, epoch_ms (an ArcGIS date), date (ISO
             text). Every column an override names must be one the config maps, and every
             canonical field in `mapped` must still be mapped: a config edited without its
             contract fails `check --all` and the test suite (tests/test_contracts.py).

At build time (equity.ingest.load_fetched, so lake build, replay and ingest alike) each fetch's
raw records are checked before normalization: a mapped column absent from every row fails the
fetch, and so the source's build, with the column, the config and any close match among the
columns the publisher did send. Only row keys are checked where the API leaves nulls out
(Socrata JSON): there an all-null column looks the same as a dropped one. A fetch with no rows
says nothing about columns and passes. Error messages name columns, counts and row numbers,
never values (they can be owner names).
"""

from __future__ import annotations

import argparse
import difflib
import json
import re
import sys
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from functools import cache
from pathlib import Path
from typing import Any

import yaml

from equity.adapters.base import Adapter, Fetched, SourceColumns
from equity.config import CONFIG_DIR

CONTRACTS_DIR = CONFIG_DIR / "contracts"
FIXTURES = CONFIG_DIR.parent / "tests" / "fixtures" / "adapters"
TYPES = ("string", "number", "integer", "boolean", "epoch_ms", "date")
OVERRIDE_KEYS = frozenset({"source_id", "mapped", "required", "columns"})
RULE_KEYS = frozenset({"type", "not_null", "max_null_share", "min", "max"})
_ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}")
_INTEGER = re.compile(r"^[+-]?\d+$")
_BOOLEAN = {"true", "false", "t", "f", "y", "n", "yes", "no", "1", "0"}


class ContractError(RuntimeError):
    """A fetch broke its source's data contract, or a contract file is malformed. The build
    stops before anything from the fetch is loaded or exported."""


@dataclass(frozen=True)
class ColumnRule:
    name: str
    type: str | None = None
    not_null: bool = False
    max_null_share: float | None = None
    min: float | None = None
    max: float | None = None


@dataclass(frozen=True)
class Contract:
    source_id: str
    config_path: str
    columns: tuple[str, ...]  # every column the config maps
    required: tuple[str, ...]  # checked on every fetch, even a sparse one
    dense: bool
    rules: tuple[ColumnRule, ...] = ()
    # Groups of which one column is enough (SourceColumns.alternatives); the second holds
    # the groups with a row key, checked even on a sparse fetch.
    alternatives: tuple[tuple[str, ...], ...] = ()
    required_alternatives: tuple[tuple[str, ...], ...] = ()
    mapped: tuple[str, ...] = ()  # canonical fields the override pins (static check only)
    override_path: str | None = None
    unreadable: tuple[str, ...] = field(default_factory=tuple)

    @property
    def expected(self) -> tuple[str, ...]:
        """The single columns a non-empty fetch must carry: every mapped column outside a
        group where every row has every column, else the required ones, plus any column the
        override requires or says is never empty."""
        named = set(self.required) | {r.name for r in self.rules if r.not_null}
        if self.dense:
            grouped = {c for g in self.alternatives for c in g}
            named |= set(self.columns) - grouped
        return tuple(sorted(named))

    @property
    def expected_groups(self) -> tuple[tuple[str, ...], ...]:
        """Groups of which a non-empty fetch must carry at least one column."""
        groups = set(self.required_alternatives)
        if self.dense:
            groups |= set(self.alternatives)
        return tuple(sorted(groups))


# -- loading -------------------------------------------------------------------------------


def _rule(path: Path, name: str, spec: Any) -> ColumnRule:
    if not isinstance(spec, Mapping):
        raise ContractError(f"{path.name}: columns.{name} must be a mapping of rules")
    unknown = set(spec) - RULE_KEYS
    if unknown:
        raise ContractError(f"{path.name}: columns.{name}: unknown rules {sorted(unknown)}")
    kind = spec.get("type")
    if kind is not None and kind not in TYPES:
        raise ContractError(f"{path.name}: columns.{name}: type must be one of {TYPES}")
    share = spec.get("max_null_share")
    if share is not None and not (isinstance(share, int | float) and 0 <= share <= 1):
        raise ContractError(f"{path.name}: columns.{name}: max_null_share must be 0..1")
    bounds = {k: spec.get(k) for k in ("min", "max")}
    for k, v in bounds.items():
        if v is not None and (isinstance(v, bool) or not isinstance(v, int | float)):
            raise ContractError(f"{path.name}: columns.{name}: {k} must be a number")
    if any(v is not None for v in bounds.values()) and kind not in ("number", "integer"):
        raise ContractError(f"{path.name}: columns.{name}: min/max need type number or integer")
    return ColumnRule(name=name, type=kind, not_null=spec.get("not_null") is True,
                      max_null_share=None if share is None else float(share),
                      min=None if bounds["min"] is None else float(bounds["min"]),
                      max=None if bounds["max"] is None else float(bounds["max"]))  # fmt: skip


@dataclass(frozen=True)
class Override:
    path: Path
    source_id: str
    mapped: tuple[str, ...]
    required: tuple[str, ...]
    rules: tuple[ColumnRule, ...]

    @property
    def named_columns(self) -> tuple[str, ...]:
        return tuple(sorted({*self.required, *(r.name for r in self.rules)}))


def _str_list(path: Path, data: Mapping[str, Any], key: str) -> tuple[str, ...]:
    value = data.get(key) or []
    if not isinstance(value, list) or not all(isinstance(v, str) and v for v in value):
        raise ContractError(f"{path.name}: {key} must be a list of names")
    return tuple(value)


def load_override(path: Path) -> Override:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ContractError(f"{path.name}: expected a mapping")
    unknown = set(data) - OVERRIDE_KEYS
    if unknown:
        raise ContractError(f"{path.name}: unknown keys {sorted(unknown)}")
    sid = data.get("source_id")
    if not isinstance(sid, str) or path.name != f"{sid}.yaml":
        raise ContractError(f"{path.name}: source_id must match the file name")
    columns = data.get("columns") or {}
    if not isinstance(columns, dict):
        raise ContractError(f"{path.name}: columns must map column names to rules")
    rules = tuple(_rule(path, str(k), v) for k, v in sorted(columns.items()))
    return Override(path, sid, _str_list(path, data, "mapped"), _str_list(path, data, "required"),
                    rules)  # fmt: skip


@cache
def overrides(contracts_dir: Path = CONTRACTS_DIR) -> dict[str, Override]:
    """Every override file, by source_id. A malformed file raises ContractError."""
    out: dict[str, Override] = {}
    if contracts_dir.is_dir():
        for path in sorted(contracts_dir.glob("*.yaml")):
            o = load_override(path)
            out[o.source_id] = o
    return out


def _rel(path: Path) -> str:
    try:
        return path.resolve().relative_to(CONFIG_DIR.parent).as_posix()
    except ValueError:
        return path.as_posix()


def build_contract(source_id: str, derived: SourceColumns, override: Override | None) -> Contract:
    return Contract(
        source_id=source_id,
        config_path=derived.config_path,
        columns=derived.columns,
        required=tuple(sorted({*derived.required, *(override.required if override else ())})),
        dense=derived.dense,
        alternatives=derived.alternatives,
        required_alternatives=derived.required_alternatives,
        rules=override.rules if override else (),
        mapped=override.mapped if override else (),
        override_path=_rel(override.path) if override else None,
        unreadable=derived.unreadable,
    )


def contract_for(
    adapter: Adapter | type[Adapter], contracts_dir: Path = CONTRACTS_DIR
) -> Contract | None:
    """The adapter's contract (derived plus its override), or None when it derives none."""
    derived = adapter.source_columns()
    if derived is None:
        return None
    return build_contract(
        adapter.source_id, derived, overrides(contracts_dir).get(adapter.source_id)
    )


# -- checking fetched rows -----------------------------------------------------------------


def _blank(value: Any) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def _number(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int | float):
        return float(value)
    try:
        return float(str(value).strip().replace(",", ""))
    except ValueError:
        return None


def _type_ok(kind: str, value: Any) -> bool:
    if kind == "string":
        return isinstance(value, str)
    if kind == "number":
        return _number(value) is not None
    if kind in ("integer", "epoch_ms"):
        if isinstance(value, bool):
            return False
        if isinstance(value, int):
            return True
        if isinstance(value, float):
            return value.is_integer()
        return bool(_INTEGER.match(str(value).strip()))
    if kind == "boolean":
        return isinstance(value, bool) or str(value).strip().lower() in _BOOLEAN
    return isinstance(value, str) and bool(_ISO_DATE.match(value.strip()))  # date


def _rule_problems(rule: ColumnRule, rows: Sequence[Mapping[str, Any]]) -> list[str]:
    values = [r.get(rule.name) for r in rows]
    n = len(values)
    nulls = [i for i, v in enumerate(values) if _blank(v)]
    out: list[str] = []
    if rule.not_null and nulls:
        out.append(f"column {rule.name!r} is empty on {len(nulls)} of {n} rows (first: row "
                   f"{nulls[0]}); its contract says never empty")  # fmt: skip
    if rule.max_null_share is not None and n and len(nulls) / n > rule.max_null_share:
        out.append(f"column {rule.name!r} is empty on {len(nulls)} of {n} rows, more than its "
                   f"contract's {rule.max_null_share:.0%}")  # fmt: skip
    filled = [(i, v) for i, v in enumerate(values) if not _blank(v)]
    if rule.type:
        bad = [(i, v) for i, v in filled if not _type_ok(rule.type, v)]
        if bad:
            i, v = bad[0]
            out.append(f"column {rule.name!r} is not {rule.type} on {len(bad)} of {n} rows "
                       f"(first: row {i}, a {type(v).__name__}); did the publisher change "
                       "its type?")  # fmt: skip
    if rule.min is not None or rule.max is not None:
        lo = float("-inf") if rule.min is None else rule.min
        hi = float("inf") if rule.max is None else rule.max
        nums = [(i, x) for i, v in filled if (x := _number(v)) is not None]
        off = [i for i, x in nums if not lo <= x <= hi]
        if off:
            out.append(f"column {rule.name!r} is outside [{rule.min}, {rule.max}] on "
                       f"{len(off)} of {n} rows (first: row {off[0]})")  # fmt: skip
    return out


def problems(contract: Contract, rows: Sequence[Mapping[str, Any]]) -> list[str]:
    """What a fetch's raw rows break in the contract (empty when they keep it). No rows: no
    problems (an empty window says nothing about the columns)."""
    if not rows:
        return []
    sent: set[str] = set()
    for r in rows:
        sent |= set(r)
    out: list[str] = []
    missing = [col for col in contract.expected if col not in sent]
    for col in missing:
        near = difflib.get_close_matches(col, sorted(sent), n=1, cutoff=0.6)
        hint = f"; did the publisher rename it to {near[0]!r}?" if near else ""
        out.append(f"column {col!r} is missing from all {len(rows)} fetched rows "
                   f"(renamed or dropped by the publisher?){hint}")  # fmt: skip
    for group in contract.expected_groups:
        if not set(group) & sent:
            out.append(f"none of the columns {list(group)} is in any of the {len(rows)} "
                       "fetched rows (renamed or dropped by the publisher?)")  # fmt: skip
    for rule in contract.rules:
        if rule.name not in missing:
            out.extend(_rule_problems(rule, rows))
    return out


def failure_message(contract: Contract, found: Iterable[str], where: str = "") -> str:
    lines = [f"{contract.source_id}: data contract broken{where}:"]
    lines += [f"  - {p}" for p in found]
    source = f"  config: {contract.config_path}"
    if contract.override_path:
        source += f"; contract: {contract.override_path}"
    lines.append(source)
    lines.append("  Fix the config's mapping (or the contract) to the publisher's new columns, "
                 "then rebuild; nothing from this fetch was loaded.")  # fmt: skip
    return "\n".join(lines)


def enforce(adapter: Adapter, fetched: Fetched, contracts_dir: Path = CONTRACTS_DIR) -> None:
    """Raise ContractError when the fetch breaks the adapter's contract (no-op when it has
    none, or the body holds no records the adapter can read)."""
    contract = contract_for(adapter, contracts_dir)
    if contract is None:
        return
    rows = adapter.raw_rows(fetched)
    if rows is None:
        return
    found = problems(contract, rows)
    if found:
        raise ContractError(failure_message(contract, found, f" in {fetched.request}"))


# -- static checks (offline: CI) -----------------------------------------------------------


def registry() -> list[type[Adapter]]:
    from equity.adapters.registry import REGISTRY

    return list(REGISTRY)


def static_problems(
    adapters: Sequence[type[Adapter]] | None = None, contracts_dir: Path = CONTRACTS_DIR
) -> list[str]:
    """Config-vs-contract drift, with no network: a mapping the contract cannot read, a
    config whose contract has no columns, and override files that name an unknown source,
    a column the config no longer maps, or a canonical field it no longer maps."""
    classes = registry() if adapters is None else list(adapters)
    out: list[str] = []
    derived: dict[str, SourceColumns | None] = {}
    for cls in classes:
        cols = cls.source_columns()
        derived[cls.source_id] = cols
        if cols is None:
            continue
        out += [f"{cls.source_id} ({cols.config_path}): {u} is not a column, a list of "
                "columns or a known form, so the contract cannot check what it reads"
                for u in cols.unreadable]  # fmt: skip
        if not cols.columns:
            out.append(f"{cls.source_id} ({cols.config_path}): the config maps no columns")
        keys = {
            *cols.required,
            *(c for g in cols.required_alternatives for c in g),
            *(c for g in cols.alternatives for c in g),
        }
        missing_keys = keys - set(cols.columns)
        if missing_keys:
            out.append(f"{cls.source_id}: required or grouped columns {sorted(missing_keys)} "
                       "are not among its columns")  # fmt: skip
    try:
        found = overrides.__wrapped__(contracts_dir)
    except ContractError as e:
        return [*out, str(e)]
    for sid, o in sorted(found.items()):
        name = _rel(o.path)
        if sid not in derived:
            out.append(f"{name}: no registered source has source_id {sid!r}")
            continue
        cols = derived[sid]
        if cols is None:
            out.append(f"{name}: {sid}'s adapter derives no contract, so an override is never "
                       "checked")  # fmt: skip
            continue
        for col in o.named_columns:
            if col not in cols.columns:
                out.append(f"{name}: column {col!r} is not mapped by {cols.config_path} "
                           "(renamed or dropped in the config? update one to match the "
                           "other)")  # fmt: skip
        for canonical in o.mapped:
            if canonical not in cols.mapped:
                out.append(f"{name}: fields.{canonical} is no longer mapped in "
                           f"{cols.config_path}, and the contract says it must be")  # fmt: skip
    return out


def fixture_problems(cls: type[Adapter], fixtures: Path = FIXTURES) -> list[str]:
    """The source's recorded fixtures checked against its contract, offline."""
    contract = contract_for(cls)
    folder = fixtures / cls.source_id
    if contract is None or not folder.is_dir():
        return []
    adapter = cls()
    out: list[str] = []
    for path in sorted(p for p in folder.iterdir() if p.is_file()):
        fetched = Fetched(cls.source_id, path.as_uri(), datetime(2025, 12, 31, tzinfo=UTC),
                          200, path.read_bytes(), "application/octet-stream")  # fmt: skip
        try:
            rows = adapter.raw_rows(fetched)
        except (ValueError, KeyError, TypeError):
            continue  # not a JSON records body (an HTML page, a zip): nothing to check
        out += [f"{path.name}: {p}" for p in problems(contract, rows or [])]
    return out


def raw_problems(cls: type[Adapter], raw_dir: Path) -> list[str]:
    """Stored raw responses (data/raw/<source_id>/*.gz) checked against the contract."""
    import gzip

    contract = contract_for(cls)
    if contract is None:
        return []
    adapter = cls()
    out: list[str] = []
    for path in sorted((raw_dir / cls.source_id).glob("*.gz")):
        meta_path = path.with_suffix(".json")
        meta = json.loads(meta_path.read_text()) if meta_path.exists() else {}
        with gzip.open(path, "rb") as fh:
            content = fh.read()
        fetched = Fetched(cls.source_id, str(meta.get("request") or path), datetime.now(UTC),
                          200, content, str(meta.get("content_type") or ""))  # fmt: skip
        try:
            rows = adapter.raw_rows(fetched)
        except (ValueError, KeyError, TypeError):
            continue
        out += [f"{path.name}: {p}" for p in problems(contract, rows or [])]
    return out


def as_yaml(contract: Contract) -> str:
    doc: dict[str, Any] = {
        "source_id": contract.source_id,
        "config": contract.config_path,
        "override": contract.override_path,
        "dense": contract.dense,
        "columns": list(contract.columns),
        "required": list(contract.required),
        "checked_on_every_fetch": list(contract.expected),
    }
    if contract.expected_groups:
        doc["one_of_each_checked"] = [list(g) for g in contract.expected_groups]
    if contract.mapped:
        doc["mapped"] = list(contract.mapped)
    if contract.rules:
        doc["rules"] = {r.name: {k: v for k, v in vars(r).items() if k != "name" and v}
                        for r in contract.rules}  # fmt: skip
    return yaml.safe_dump(doc, sort_keys=False)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="equity.contracts")
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check", help="static check (--all) or one source's fixtures and raw")
    c.add_argument("source_id", nargs="?")
    c.add_argument("--all", action="store_true", help="every config vs its contract, offline")
    c.add_argument("--raw", type=Path, help="also check stored raw responses under this dir")
    s = sub.add_parser("show", help="print a source's contract")
    s.add_argument("source_id")
    args = ap.parse_args(argv)
    from equity.adapters.registry import by_source_id

    if args.cmd == "show":
        contract = contract_for(by_source_id(args.source_id))
        if contract is None:
            print(f"{args.source_id}: its adapter derives no contract", file=sys.stderr)
            return 1
        sys.stdout.write(as_yaml(contract))
        return 0
    if args.all == bool(args.source_id):
        ap.error("check needs a source_id or --all")
    if args.all:
        found = static_problems()
        n = sum(1 for cls in registry() if cls.source_columns() is not None)
        print(f"{n} sources with a contract; {len(overrides())} overrides")
    else:
        cls = by_source_id(args.source_id)
        if cls.source_columns() is None:
            print(f"{args.source_id}: its adapter derives no contract", file=sys.stderr)
            return 1
        found = [p for p in static_problems() if p.startswith(args.source_id) or
                 f"/{args.source_id}.yaml" in p]  # fmt: skip
        found += fixture_problems(cls)
        if args.raw:
            found += raw_problems(cls, args.raw)
    for p in found:
        print(p)
    print("ok" if not found else f"{len(found)} problem(s)")
    return 1 if found else 0


if __name__ == "__main__":
    raise SystemExit(main())
