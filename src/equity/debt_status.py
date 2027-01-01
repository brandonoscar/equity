"""One status per debt, with its exact reason, from the words each source prints.

config/debt_status.yaml lists, per source, the fields that print a status and what each
printed word means (open, paid, vacated, released, dismissed, written_off). Exact rules, no AI:

  status_of(source_id, rows, amount)   the debt's status and the reasons for it: every field
                                       and printed word that gave the status. A word the
                                       config does not list raises UnknownStatusWord, so the
                                       load stops with the word named instead of guessing.
  MARKS / mark(status)                 the mark the record carries after its printed type
                                       (" (satisfied)" for paid, as the lien lists already do)
  payment_reading(status, records,     what an open debt may say: 'court disposition not
                  partly_paid,         read' when the court printed a disposition on it that
                  unread_disposition)  the source's config does not map (Settled, Released,
                                       Vacated...: something happened to it, not read);
                                       'case closed, payoff not stated' when the court
                                       closed its case and printed no disposition;
                                       "co-debtor's line satisfied, this one not
                                       stated" when the court satisfied the same
                                       judgment for a co-debtor only (it wins over
                                       the closed case); "same debtor's other line
                                       satisfied, this one not stated" when the
                                       satisfied line names the same debtor;
                                       "a line of this judgment satisfied, whose not
                                       stored" when either line has no debtor stored;
                                       'partly paid, balance not
                                       checked' when a partial payment is recorded; 'unpaid'
                                       only when its source records payments for its entry
                                       date (records is True); else
                                       'payoffs not checked' (equity.matching.payoffs's
                                       words). records comes from a measure of the source's
                                       own stored endings (equity.quality.endings
                                       .records_payments): a source that never records a
                                       payment, or one not measured, cannot make an open
                                       debt read 'unpaid'
  install(con)                         the SQL macros debt_status(doc_type_raw) and
                                       debt_closed(doc_type_raw), which read the mark back and
                                       replace the scattered "LIKE '%(satisfied)'" checks;
                                       status_closed(status); and printed_status(source_id,
                                       table, field, word): what a printed word means (NULL
                                       when the config does not list it)

A field is a lien row's (table: instrument, the default, read by equity.adapters.liens as the
record is made) or a court case's printed status (table: court_case, court_case.status, read
by equity.court_judgments).

paid, vacated and released close a debt. Whether dismissed and written-off debts close it is
the owner's setting (dismissed_is_closed, written_off_is_closed); both are false, which keeps
today's behaviour: only a paid mark or a recorded release closes a debt.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from decimal import Decimal
from functools import cache
from pathlib import Path
from typing import Any

import duckdb
import yaml

CONFIG = Path(__file__).resolve().parents[2] / "config" / "debt_status.yaml"

STATUSES = ("paid", "vacated", "released", "dismissed", "written_off", "open")  # precedence
MARKS = {
    "paid": " (satisfied)",
    "vacated": " (vacated)",
    "released": " (released)",
    "dismissed": " (dismissed)",
    "written_off": " (written off)",
    "open": "",
}
ALWAYS_CLOSED = ("paid", "vacated", "released")
UNPAID = "unpaid"
NOT_CHECKED = "payoffs not checked"  # equity.matching.payoffs.NOT_CHECKED, the same words
PARTLY_PAID = "partly paid, balance not checked"
DISPOSITION_NOT_READ = "court disposition not read"
CASE_CLOSED = "case closed, payoff not stated"
CO_DEBTOR_SATISFIED = "co-debtor's line satisfied, this one not stated"
SAME_DEBTOR_SATISFIED = "same debtor's other line satisfied, this one not stated"
TWIN_DEBTOR_UNKNOWN = "a line of this judgment satisfied, whose not stored"


class DebtStatusError(ValueError):
    """config/debt_status.yaml is malformed."""


class UnknownStatusWord(ValueError):
    """A source printed a status word the config does not list."""


@dataclass(frozen=True)
class Status:
    status: str
    reasons: tuple[tuple[str, str], ...]  # (field, printed word) that gave the status

    @property
    def reason(self) -> str:
        return "; ".join(f"{f}={w}" for f, w in self.reasons)


def _key(word: object) -> str:
    return " ".join(str(word).split()).upper()


def load(path: Path | None = None) -> dict[str, Any]:
    p = path or CONFIG
    return _load(p, p.stat().st_mtime_ns)  # a changed file is read again


@cache
def _load(path: Path, _mtime_ns: int) -> dict[str, Any]:
    data = yaml.safe_load(path.read_text())
    if not isinstance(data, dict) or data.get("version") != 1:
        raise DebtStatusError(f"{path.name}: needs version: 1")
    for flag in ("dismissed_is_closed", "written_off_is_closed"):
        if not isinstance(data.get(flag), bool):
            raise DebtStatusError(f"{path.name}: {flag} must be true or false")
    sources = data.get("sources")
    if not isinstance(sources, dict) or not sources:
        raise DebtStatusError(f"{path.name}: needs sources")
    for source_id, spec in sources.items():
        fields = spec.get("fields") if isinstance(spec, dict) else None
        if not isinstance(fields, list) or not fields:
            raise DebtStatusError(f"{path.name}: {source_id} needs fields")
        for f in fields:
            where = f"{path.name}: {source_id} {f.get('field') if isinstance(f, dict) else f}"
            if not isinstance(f, dict) or not f.get("field") or not f.get("words"):
                raise DebtStatusError(f"{where}: needs a field and its words")
            extra = set(f) - {"field", "table", "words", "blank", "needs_no_balance"}
            if extra:
                raise DebtStatusError(f"{where}: unknown keys {sorted(extra)}")
            if f.get("table", "instrument") not in ("instrument", "court_case"):
                raise DebtStatusError(f"{where}: table is instrument or court_case")
            said = [*f["words"].values(), *([f["blank"]] if "blank" in f else []),
                    *(f.get("needs_no_balance") or [])]  # fmt: skip
            bad = sorted({str(s) for s in said} - set(STATUSES))
            if bad:
                raise DebtStatusError(f"{where}: unknown statuses {bad}")
            keys = [_key(w) for w in f["words"]]
            if len(keys) != len(set(keys)):
                raise DebtStatusError(f"{where}: a word is listed twice")
    return data


def sources(path: Path | None = None) -> frozenset[str]:
    return frozenset(load(path)["sources"])


def closed_statuses(path: Path | None = None) -> tuple[str, ...]:
    cfg = load(path)
    extra = (("dismissed",) if cfg["dismissed_is_closed"] else ()) + (
        ("written_off",) if cfg["written_off_is_closed"] else ()
    )
    return ALWAYS_CLOSED + extra


def status_of(
    source_id: str,
    rows: Iterable[Mapping[str, Any]],
    amount: Decimal | None,
    path: Path | None = None,
) -> Status:
    """The debt's status from every row the source printed for it: the first status in
    STATUSES order that any field gives, with every (field, word) that gave it."""
    spec = load(path)["sources"].get(source_id)
    if spec is None:
        raise KeyError(f"{source_id} is not in {(path or CONFIG).name}")
    found: dict[str, list[tuple[str, str]]] = {}
    for row in rows:
        for f in spec["fields"]:
            name = f["field"]
            raw = row.get(name)
            word = "" if raw is None else " ".join(str(raw).split())
            if not word:
                if "blank" not in f:
                    raise UnknownStatusWord(f"{source_id}: {name} is blank, which the config "
                                            "does not allow")  # fmt: skip
                said = str(f["blank"])
            else:
                words = {_key(w): str(s) for w, s in f["words"].items()}
                if _key(word) not in words:
                    raise UnknownStatusWord(f"{source_id}: {name} printed {word!r}, which "
                                            "config/debt_status.yaml does not list")  # fmt: skip
                said = words[_key(word)]
            if amount and said in (f.get("needs_no_balance") or ()):
                said = "open"  # 'paid' beside a balance still due
            if word or said != "open":
                found.setdefault(said, []).append((name, word))
    for status in STATUSES:
        if status in found:
            return Status(status, tuple(dict.fromkeys(found[status])))
    return Status("open", ())


def payment_reading(status: str, records_payments: bool | None, partly_paid: bool = False,
                    unread_disposition: bool = False, case_closed: bool = False,
                    co_debtor_satisfied: bool = False,
                    same_debtor_satisfied: bool = False,
                    twin_debtor_unknown: bool = False) -> str:  # fmt: skip
    """The debt's status as it may be shown. A closed or other printed status stands. An open
    debt whose court printed a disposition the config does not map (unread_disposition:
    'Settled', 'Discontinued', 'Released', an undated 'Satisfied') reads DISPOSITION_NOT_READ:
    its own record says something happened to it, so it is not shown as owed. One line of a
    judgment entered against several debtors whose court marked another debtor's line of it
    satisfied and printed nothing on this one (co_debtor_satisfied) reads CO_DEBTOR_SATISFIED:
    whether this debtor still owes is not stated. One whose satisfied twin line names the same
    debtor (same_debtor_satisfied: listed twice, or a second judgment the record does not tell
    apart) reads SAME_DEBTOR_SATISFIED, never paid; one where either line has no debtor stored
    (twin_debtor_unknown) reads TWIN_DEBTOR_UNKNOWN. One whose court
    marks its case closed with no disposition on it (case_closed) reads CASE_CLOSED: how it
    ended is not stated. An open
    debt with a recorded partial payment reads PARTLY_PAID, never plain UNPAID: what is left
    is not computed. Otherwise an open debt reads UNPAID only when its source records payments
    for it (True, measured from the source's stored endings, for its entry date); when the
    source does not (False) or that is not known (None), it reads NOT_CHECKED: an open debt
    there is not evidence that it is owed."""
    if status not in STATUSES:
        raise ValueError(f"unknown status {status!r}")
    if status != "open":
        return status
    if unread_disposition:
        return DISPOSITION_NOT_READ
    if same_debtor_satisfied:
        return SAME_DEBTOR_SATISFIED
    if co_debtor_satisfied:
        return CO_DEBTOR_SATISFIED
    if twin_debtor_unknown:
        return TWIN_DEBTOR_UNKNOWN
    if case_closed:
        return CASE_CLOSED
    if partly_paid:
        return PARTLY_PAID
    return UNPAID if records_payments is True else NOT_CHECKED


def mark(status: str) -> str:
    return MARKS[status]


def install(con: duckdb.DuckDBPyConnection, path: Path | None = None) -> None:
    """debt_status(doc_type_raw) gives the status the record's mark says ('open' when none);
    debt_closed(doc_type_raw) is true for the statuses that close a debt under the owner's
    setting. Temporary macros: nothing is written to the database file."""
    cfg = load(path)
    con.execute("CREATE OR REPLACE TEMP TABLE debt_status_word (source_id VARCHAR, "
                "tbl VARCHAR, field VARCHAR, word_key VARCHAR, status VARCHAR)")  # fmt: skip
    rows = [
        [src, str(f.get("table") or "instrument"), f["field"], _key(w), str(st)]
        for src, spec in cfg["sources"].items()
        for f in spec["fields"]
        for w, st in [*f["words"].items(), *([("", f["blank"])] if "blank" in f else [])]
    ]
    con.executemany("INSERT INTO debt_status_word VALUES (?, ?, ?, ?, ?)", rows)
    con.execute(
        "CREATE OR REPLACE TEMP MACRO printed_status(s, t, f, w) AS (SELECT x.status "
        "FROM debt_status_word x WHERE x.source_id = s AND x.tbl = t AND x.field = f "
        "AND x.word_key = upper(trim(regexp_replace(coalesce(w, ''), '\\s+', ' ', 'g'))))"
    )
    cases = " ".join(
        f"WHEN coalesce(r, '') LIKE '%{m.strip()}' THEN '{s}'" for s, m in MARKS.items() if m
    )
    closed = ", ".join(f"'{s}'" for s in closed_statuses(path))
    con.execute(f"CREATE OR REPLACE TEMP MACRO debt_status(r) AS CASE {cases} ELSE 'open' END")
    con.execute(f"CREATE OR REPLACE TEMP MACRO status_closed(s) AS s IN ({closed})")
    con.execute("CREATE OR REPLACE TEMP MACRO debt_closed(r) AS status_closed(debt_status(r))")
