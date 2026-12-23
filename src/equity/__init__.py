"""Deterministic land and court records graph. No ML, no LLM calls: parsers, rules, SQL."""

import yaml

__version__ = "0.1.0"

# Every command reads the 1,300+ files in config/. PyYAML ships the libyaml parser but
# yaml.safe_load() uses the pure-Python one, which took 35 s of CPU per process just to import
# the adapter registry (3 s with libyaml, measured 2026-12-22). safe_load() looks SafeLoader
# up in the module at each call, so this covers every caller; CSafeLoader builds the same
# plain values (no arbitrary objects).
if yaml.__with_libyaml__:
    yaml.SafeLoader = yaml.CSafeLoader  # type: ignore[assignment, misc]
