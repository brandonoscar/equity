"""Files that name people: who can read them, what was exported and why, how long they stay.

    uv run python -m equity.security check          # list files others can read (exit 1)
    uv run python -m equity.security fix            # owner-only: dirs 0700, files 0600
    uv run python -m equity.security prune          # delete exports past retention

PRIVATE_DIRS hold people's names and addresses (the lake, derived outputs, the action log,
config/private). On POSIX, `check` lists every one of them, and every file in them, that
grants any access to the group or others; `fix` removes that access. Windows file ACLs are
not checked (the command says so). Encryption at rest is the disk's job: keep data/ on an
encrypted volume (docs/ops/pii_security.md).

Every CSV export goes through equity.suppression.export_csv, which calls log_action: one
JSON line per export in data/audit/actions.jsonl (UTC time, local user, kind, file, rows
written, rows suppressed, whether suppression lists were applied, purpose). Counts only,
never names.

Retention comes from config/retention.yaml (owner decisions, null until filled): `prune`
deletes exports (EXPORT_GLOBS under data/derived) older than exports_days and drops action
log lines older than action_log_days; under a null rule it deletes nothing and says why.
"""

from __future__ import annotations

import argparse
import getpass
import json
import os
import stat
import sys
from collections.abc import Iterable, Mapping
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import yaml

from equity.config import CONFIG_DIR

DATA = Path("data")
PRIVATE_DIRS = (DATA / "lake", DATA / "derived", DATA / "audit", CONFIG_DIR / "private")
ACTION_LOG = DATA / "audit" / "actions.jsonl"
EXPORT_GLOBS = ("*.csv",)
OPEN_BITS = stat.S_IRWXG | stat.S_IRWXO


def _walk(roots: Iterable[Path]) -> Iterable[Path]:
    for root in roots:
        if not root.exists():
            continue
        yield root
        yield from sorted(root.rglob("*"))


def check(roots: Iterable[Path] = PRIVATE_DIRS) -> list[str]:
    """Paths under roots that the group or others can access (POSIX only)."""
    if os.name != "posix":
        return []
    return [str(p) for p in _walk(roots)
            if not p.is_symlink() and p.stat().st_mode & OPEN_BITS]  # fmt: skip


def fix(roots: Iterable[Path] = PRIVATE_DIRS) -> int:
    """Owner-only access: directories 0700, files 0600. Returns paths changed."""
    if os.name != "posix":
        return 0
    n = 0
    for p in _walk(roots):
        if p.is_symlink():
            continue
        mode = p.stat().st_mode
        if mode & OPEN_BITS:
            p.chmod(0o700 if p.is_dir() else (stat.S_IMODE(mode) & 0o700) or 0o600)
            n += 1
    return n


def log_action(kind: str, path: Path, rows: int, suppressed: int, checked: bool,
               purpose: str, log: Path | None = None,
               now: datetime | None = None) -> dict[str, Any]:  # fmt: skip
    """Append one export record to the action log (counts only) and return it."""
    log = log if log is not None else ACTION_LOG
    rec = {"at": (now or datetime.now(UTC)).isoformat(timespec="seconds"),
           "user": getpass.getuser(), "kind": kind, "file": path.as_posix(), "rows": rows,
           "suppressed": suppressed, "suppression_checked": checked,
           "purpose": purpose}  # fmt: skip
    log.parent.mkdir(parents=True, exist_ok=True)
    if os.name == "posix":
        log.parent.chmod(0o700)
    with log.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(rec, sort_keys=True) + "\n")
    if os.name == "posix":
        log.chmod(0o600)
    return rec


def retention(config_dir: Path = CONFIG_DIR) -> dict[str, int | None]:
    data = yaml.safe_load((config_dir / "retention.yaml").read_text())
    out: dict[str, int | None] = {}
    for key in ("exports_days", "action_log_days"):
        v = data.get(key)
        if v is not None and (not isinstance(v, int) or v < 1):
            raise ValueError(f"retention.yaml: {key} must be a positive whole number or null")
        out[key] = v
    return out


def prune(now: datetime, rules: Mapping[str, int | None], derived: Path = DATA / "derived",
          log: Path | None = None) -> dict[str, Any]:  # fmt: skip
    """Delete what is past retention; a null rule deletes nothing."""
    log = log if log is not None else ACTION_LOG
    result: dict[str, Any] = {}
    days = rules.get("exports_days")
    if days is None:
        result["exports"] = "kept: exports_days is null"
    else:
        cutoff = (now - timedelta(days=days)).timestamp()
        gone = [p for g in EXPORT_GLOBS for p in sorted(derived.rglob(g))
                if p.stat().st_mtime < cutoff]  # fmt: skip
        for p in gone:
            p.unlink()
        result["exports"] = len(gone)
    days = rules.get("action_log_days")
    if days is None:
        result["action_log"] = "kept: action_log_days is null"
    elif log.exists():
        cutoff_s = (now - timedelta(days=days)).isoformat(timespec="seconds")
        lines = log.read_text(encoding="utf-8").splitlines()
        keep = [ln for ln in lines if json.loads(ln)["at"] >= cutoff_s]
        log.write_text("".join(ln + "\n" for ln in keep), encoding="utf-8")
        result["action_log"] = len(lines) - len(keep)
    else:
        result["action_log"] = 0
    return result


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="equity.security")
    ap.add_argument("command", choices=("check", "fix", "prune"))
    args = ap.parse_args(argv)
    if os.name != "posix" and args.command != "prune":
        print("file permissions are only checked on POSIX; use the volume's own access rules")
        return 0
    if args.command == "check":
        open_paths = check()
        for p in open_paths:
            print(p)
        print(f"{len(open_paths)} paths readable by group or others")
        return 1 if open_paths else 0
    if args.command == "fix":
        print(f"{fix()} paths set to owner-only")
        return 0
    json.dump(prune(datetime.now(UTC), retention()), sys.stdout, indent=2)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
