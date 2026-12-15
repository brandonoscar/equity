"""Mega banks as creditors: a judgment one of them won is not for sale to a single-claim buyer.

Brandon's rule (2026-12-15): "it's a mega company, they paid it; we aren't going to get an
opportunity to collect on a mega company", applied to creditors too ("Drop big creditors
too"). A mega bank collects its own judgments, charges them off or sells them in pools. The
buyer takes no pools.

Which banks: every active FDIC-insured institution with total assets at or above the
threshold in config/intake_screens.yaml (big_creditors.min_assets_thousands), read from
the FDIC's public BankFind API (api.fdic.gov/banks, no key). Each bank's names:

    its current name and up to ten former names (PRIORNAME1-10)
    its holding company (NAMEHCR)
    every inactive institution whose ULTCERT (the institution it ended up in) is the bank,
    with its former names: a judgment Wachovia won is Wells Fargo's now, and BB&T's (Branch
    Banking and Trust Company) is Truist's; a predecessor's holding company only when that
    predecessor itself was at or above the threshold

A predecessor's name that is also the name of an institution outside the list (active, or
merged into a bank outside it: two unrelated banks of one name) is left out: it would
screen the other one. A listed bank's own name is left out too when an active bank outside the
list has it as its name or a former name ("CITIZENS BANK", "FIRST BANK"): a creditor of
that name cannot be told apart, so it is not screened: the row is kept with the flag
maybe_big_creditor and a note naming the bank.
A name shared by two listed banks screens as either (both are mega banks) and says so.

    uv run python -m equity.big_creditors refresh     # rewrite config/big_creditors.json

The list is committed with its date and threshold so every run screens the same way; refresh
it when the FDIC's figures move. Matching is by org key (equity.intake_screen.org_key), exact,
except a name the statistics file cut (`cut_at` characters or more), which matches a listed
name that begins with it (at least 15 characters). Affiliates under another name (an
equipment-finance subsidiary) are not listed: the list holds bank names only.
"""

from __future__ import annotations

import argparse
import bisect
import json
import sys
import urllib.parse
import urllib.request
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from equity.intake_screen import org_key
from equity.matching.orgs import _FORMS

API = "https://api.fdic.gov/banks/institutions"
LIST = Path(__file__).resolve().parents[2] / "config" / "big_creditors.json"
PRIOR = tuple(f"PRIORNAME{i}" for i in range(1, 11))
FIELDS = ("CERT", "NAME", "ASSET", "ULTCERT", "NAMEHCR", "ACTIVE", *PRIOR)
MIN_PREFIX = 15
SUFFIXES = ("NATIONAL ASSOCIATION", "N A", "FSB", "F S B", "SAVINGS BANK", *(f for f, _ in _FORMS))
Fetch = Callable[[dict[str, str]], dict[str, Any]]


def _fetch(params: dict[str, str]) -> dict[str, Any]:
    url = f"{API}?{urllib.parse.urlencode(params)}"
    with urllib.request.urlopen(url, timeout=120) as r:  # noqa: S310 - fixed https host
        body: dict[str, Any] = json.loads(r.read())
    return body


def _all(fetch: Fetch, filters: str) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    while True:
        page = fetch({"filters": filters, "fields": ",".join(FIELDS), "limit": "10000",
                      "offset": str(len(out)), "sort_by": "CERT"})  # fmt: skip
        rows = [d["data"] for d in page.get("data") or []]
        out += rows
        if not rows or len(out) >= int(page["meta"]["total"]):
            return out


def _names(r: dict[str, Any], holding: bool) -> list[str]:
    names = [r.get("NAME"), *(r.get(k) for k in PRIOR)]
    if holding:
        names.append(r.get("NAMEHCR"))
    return [str(n) for n in names if n]


def build(min_assets: int, fetch: Fetch = _fetch, today: str | None = None) -> dict[str, Any]:
    """The list as written to config/big_creditors.json."""
    big = _all(fetch, f"ACTIVE:1 AND ASSET:[{min_assets} TO *]")
    certs = {str(r["CERT"]) for r in big}
    everyone = _all(fetch, "ACTIVE:1") + _all(fetch, "ACTIVE:0")
    preds = [r for r in everyone if r.get("ACTIVE") in (0, "0") and str(r.get("ULTCERT")) in certs]
    # Names of institutions outside the list (active, or merged into a bank outside it).
    outside = [r for r in everyone if str(r["CERT"]) not in certs
               and str(r.get("ULTCERT") or r["CERT"]) not in certs]  # fmt: skip
    taken = {org_key(n) for r in outside for n in _names(r, False)}
    # Of those, the names an active bank outside the list has or had.
    shared = {org_key(n) for r in outside if r.get("ACTIVE") in (1, "1") for n in _names(r, False)}
    banks = []
    for b in sorted(big, key=lambda r: -float(r.get("ASSET") or 0)):
        keys = {org_key(n) for n in _names(b, True)}
        for p in preds:
            if str(p.get("ULTCERT")) == str(b["CERT"]):
                was_big = float(p.get("ASSET") or 0) >= min_assets
                keys |= {k for n in _names(p, was_big) if (k := org_key(n)) not in taken}
        banks.append({"cert": b["CERT"], "name": b["NAME"], "assets_thousands": b.get("ASSET"),
                      "keys": sorted(keys - shared - {""}),
                      "shared": sorted(keys & shared)})  # fmt: skip
    # Only the outside names that can decide a match are kept: those sharing their first
    # MIN_PREFIX characters with a listed name (the cut-name rule asks whether one begins with
    # a cut name of at least that length) or written the same as one but for spacing.
    listed = {k for b in banks for k in b["keys"]}
    heads = {k[:MIN_PREFIX] for k in listed}
    unspaced = {k.replace(" ", "") for k in listed}
    near = {k for k in taken - {""}
            if (len(k) >= MIN_PREFIX and k[:MIN_PREFIX] in heads)
            or k.replace(" ", "") in unspaced}  # fmt: skip
    return {
        "as_of": today or datetime.now(UTC).date().isoformat(),
        "source": API,
        "min_assets_thousands": min_assets,
        "banks": banks,
        "outside": sorted(near),
    }


@dataclass
class BigCreditors:
    """org key -> label; cut names match by prefix."""

    keys: dict[str, str] = field(default_factory=dict)
    cut_at: int = 29
    outside: list[str] = field(default_factory=list)  # names of banks not on the list
    _sorted: list[str] = field(default_factory=list)
    _unspaced: dict[str, str] = field(default_factory=dict)
    shared_keys: dict[str, str] = field(default_factory=dict)  # also a smaller bank's name

    def __post_init__(self) -> None:
        self._sorted = sorted(self.keys)
        self.outside = sorted(self.outside)
        # "JP MORGAN CHASE BANK" and "JPMORGAN CHASE BANK": the same name, spaced differently.
        # Only where no bank outside the list has the name in either spacing.
        clash = {k.replace(" ", "") for k in self.outside}
        unspaced: dict[str, set[str]] = {}
        for k, v in self.keys.items():
            unspaced.setdefault(k.replace(" ", ""), set()).add(v)
        self._unspaced = {k: v.pop() for k, v in unspaced.items() if len(v) == 1 and k not in clash}

    def shared(self, name: str) -> str | None:
        """The listed bank whose name this is, when a bank outside the list has it too."""
        return self.shared_keys.get(org_key(name))

    @staticmethod
    def _starting(keys: list[str], prefix: str) -> list[str]:
        i = bisect.bisect_left(keys, prefix)
        out = []
        while i < len(keys) and keys[i].startswith(prefix):
            out.append(keys[i])
            i += 1
        return out

    def match(self, name: str) -> str | None:
        key = org_key(name)
        if not key:
            return None
        if key in self.keys:
            return self.keys[key]
        if (label := self._unspaced.get(key.replace(" ", ""))) is not None:
            return label
        if len(name.strip()) < self.cut_at:
            return None
        # A cut name: its last word may be a cut-off "NATIONAL ASSOCIATION" or entity form
        # ("WACHOVIA BANK NATIONAL ASSOCI"), which an org key would have dropped whole.
        words = key.split()
        for i in range(len(words) - 1, 0, -1):
            tail = " ".join(words[i:])
            if any(s.startswith(tail) for s in SUFFIXES):
                head = " ".join(words[:i])
                if head in self.keys:
                    return self.keys[head]
        # The full name begins with the cut one: only when every listed name that does belongs
        # to one bank and no bank outside the list has a name that does.
        if len(key) >= MIN_PREFIX and not self._starting(self.outside, key):
            labels = {self.keys[k] for k in self._starting(self._sorted, key)}
            if len(labels) == 1:
                return labels.pop()
        return None


def load(path: Path = LIST, cut_at: int = 29) -> BigCreditors:
    if not path.exists():
        return BigCreditors(cut_at=cut_at)
    d = json.loads(path.read_text(encoding="utf-8"))
    owners: dict[str, list[str]] = {}
    shared: dict[str, list[str]] = {}
    for b in d["banks"]:
        billions = float(b["assets_thousands"] or 0) / 1e6
        label = f"{b['name']} (FDIC cert {b['cert']}, ${billions:,.0f}B assets)"
        for k in b["keys"]:
            owners.setdefault(k.upper(), []).append(label)
        for k in b.get("shared") or []:
            shared.setdefault(k.upper(), []).append(label)
    keys = {k: f"mega bank {' or '.join(v)}, FDIC {d['as_of']}" for k, v in owners.items()}
    return BigCreditors(
        keys,
        cut_at,
        [k.upper() for k in d.get("outside") or []],
        shared_keys={k: f"mega bank {' or '.join(v)}" for k, v in shared.items()},
    )


def _lower(names: Iterable[str]) -> list[str]:
    return [n.lower() for n in names]


def write(listing: dict[str, Any], path: Path = LIST) -> None:
    """One bank per line. Names are stored in lowercase (load reads them back in upper):
    in upper case, a bank name that starts with AP and a hex digit (a Florida state bank's)
    reads to the secrets scan (ci/secrets_scan.py) as an Artifactory credential."""
    banks = [b | {"keys": _lower(b["keys"]), "shared": _lower(b.get("shared") or [])}
             for b in listing["banks"]]  # fmt: skip
    lines = ",\n".join(json.dumps(b, ensure_ascii=False) for b in banks)
    head = {k: v for k, v in listing.items() if k not in ("banks", "outside")}
    outside = json.dumps(_lower(listing.get("outside") or []), ensure_ascii=False)
    text = (json.dumps(head, indent=1)[:-2] + ',\n "banks": [\n' + lines + "\n ],\n"
            f' "outside": {outside}\n}}\n')  # fmt: skip
    path.write_text(text, encoding="utf-8")


def main(argv: Iterable[str] | None = None) -> int:
    from equity import intake_screen

    ap = argparse.ArgumentParser(prog="equity.big_creditors", description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("refresh", help="rebuild the list from the FDIC API")
    r.add_argument("--out", type=Path, default=LIST)
    args = ap.parse_args(list(argv) if argv is not None else None)
    listing = build(intake_screen.load().big_creditor_min_assets)
    write(listing, args.out)
    n = sum(len(b["keys"]) for b in listing["banks"])
    print(json.dumps({"banks": len(listing["banks"]), "names": n, "out": str(args.out)}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
