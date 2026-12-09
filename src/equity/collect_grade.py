"""Collect grade A-F for judgment rows: a checklist of what must be true before a judgment can
be acted on, applied at query time to the stored facts (judgments_ranked, court_judgments).

Nothing here is stored: the grade is a search setting (config/collect_grade.yaml, owner-set,
DRAFT until approved), the facts are the rows'. Each check answers pass, fail or unknown and
names the fact it read; unknown means the fact is not collected yet, never that it is fine.

  identity        the matcher's grade: A pass; B or C unknown (and they cap the grade)
  money_judgment  a court judgment for money against the debtor: its debt kind is one of
                  money_judgment_kinds (not a tax lien, tax suit, administrative fine or code
                  lien) or, from a recorder index, its document is a recorded judgment
                  (recorded_judgment_doc_types); its source is not in non_money_sources; and
                  its case is not a foreclosure, eminent domain, quiet title, eviction or
                  other non-money case (by text, or by the source's nature-of-suit code)
  amount          the amount owed is in the source
  standing        not satisfied, vacated, dismissed or closed for bankruptcy (fail); a case
                  status showing a disposition (pass); recorded judgment liens pass
  enforce_window  the last day to enforce (config/sol.yaml) is not past
  lien_recorded   a recorded judgment lien names the debtor (judgments_ranked rows) and its
                  lien period has not ended; a court case alone is unknown
  holder          who holds the judgment now (assignments are not collected: unknown)
  senior_debt     equity behind the lien where the county's mortgages are loaded
  title           the debtor is the parcel's only owner of record (co-owners: unknown, since
                  tenancy by the entireties may protect the parcel)
  homestead       no homestead exemption on the parcel; in an unlimited-homestead state a
                  homestead parcel fails
  transfers       no deed out after the judgment where the county's deeds are loaded
  bankruptcy      no bankruptcy linked by the matcher (fail) or under the same name (unknown)
  deceased        no death record matched
  licensing       the action gate (config/action_gate.yaml) allows the action

Grade: F when any counted check fails; otherwise the worse of the identity cap and the grade
the number of unknown checks allows (max_unknown).
"""

from __future__ import annotations

import re
from functools import cache
from pathlib import Path
from typing import Any

import duckdb
import yaml

CONFIG = Path(__file__).resolve().parents[2] / "config" / "collect_grade.yaml"
ORDER = "ABCDF"


@cache
def _load(path: Path) -> dict[str, Any]:
    return dict(yaml.safe_load(path.read_text()) or {})


def rubric(path: Path | None = None) -> dict[str, Any]:
    return _load(path or CONFIG)


def _co_owners(con: duckdb.DuckDBPyConnection, rows: list[dict[str, Any]]) -> dict[str, int]:
    """Owners of record per parcel: parcel_uid -> number of owner parties."""
    uids = sorted({str(r["parcel_uid"]) for r in rows if r.get("parcel_uid")})
    if not uids:
        return {}
    marks = ", ".join("?" for _ in uids)
    got = con.execute(
        f"SELECT parcel_uid, count(DISTINCT source_id || ':' || party_id) FROM owners "  # noqa: S608
        f"WHERE parcel_uid IN ({marks}) GROUP BY parcel_uid",
        uids,
    ).fetchall()
    return {str(u): int(n) for u, n in got}


def _check(name: str, status: str, fact: str) -> dict[str, str]:
    return {"check": name, "status": status, "fact": fact}


def checks(r: dict[str, Any], owners: int | None, cfg: dict[str, Any]) -> list[dict[str, str]]:
    """The checklist for one row (with its statute dates already added: search.add_clock)."""
    court = r.get("doc_type") == "COURT_JUDGMENT"  # a court_judgments row: a case, no recording
    status = str(r.get("case_status") or "")
    out = []
    g = r.get("grade")
    out.append(_check("identity", "pass" if g == "A" else "unknown" if g in ("B", "C")
                      else "fail", f"grade {g} {r.get('grade_rule')}"))  # fmt: skip
    dk, src = r.get("debt_kind"), r.get("source_id")
    doc = r.get("doc_type")
    if dk in cfg.get("recorded_kinds", []) and dk not in cfg["money_judgment_kinds"]:
        ok = doc in cfg.get("recorded_judgment_doc_types", [])
        why = f"{dk}: recorded {doc}" + ("" if ok else ", not a judgment")
        out.append(_check("money_judgment", "pass" if ok else "fail", why))
    elif dk is None:
        out.append(_check("money_judgment", "unknown",
                          f"{src}: no debt kind in config/debt_kinds.yaml"))  # fmt: skip
    elif dk not in cfg["money_judgment_kinds"]:
        out.append(_check("money_judgment", "fail", f"debt kind {dk}, not a court money judgment"))
    elif src in cfg["non_money_sources"]:
        out.append(_check("money_judgment", "fail", f"{src}: {cfg['non_money_sources'][src]}"))
    elif court:
        kind = " / ".join(str(r.get(k)) for k in ("nature_of_suit", "case_type") if r.get(k))
        bad = bool(kind) and any(re.search(cfg["non_money_suit"], str(r.get(k) or ""), re.I)
                                 for k in ("nature_of_suit", "case_type"))  # fmt: skip
        codes = cfg.get("non_money_suit_codes", {}).get(src, [])
        bad = bad or str(r.get("nature_of_suit") or "").strip() in codes
        out.append(_check("money_judgment", "fail" if bad else "pass" if kind else "unknown",
                          f"case {kind or 'type not given'}"))  # fmt: skip
    else:
        out.append(_check("money_judgment", "pass", f"{dk}: recorded {r.get('doc_type')}"))
    amt = r.get("amount")
    basis = r.get("amount_basis") or "source"
    out.append(_check("amount", "unknown", "amount not in the source") if amt is None else
               _check("amount", "pass", f"{amt:,.2f} ({basis})"))  # fmt: skip
    if r.get("satisfied_on"):
        out.append(_check("standing", "fail", f"satisfaction on {r['satisfied_on']}"))
    elif r.get("vacated_on"):
        out.append(_check("standing", "fail", f"vacated on {r['vacated_on']}"))
    elif status and re.search(f"{cfg['dismissed_status']}|{cfg['bankruptcy_status']}",
                              status, re.I):  # fmt: skip
        out.append(_check("standing", "fail", f"case status {status}"))
    elif not court:
        out.append(_check("standing", "pass", f"recorded {r.get('doc_type')}, no release found"))
    elif status and re.search(cfg["disposed_status"], status, re.I):
        out.append(_check("standing", "pass", f"case status {status}"))
    else:
        out.append(_check("standing", "unknown", f"case status {status or 'not given'}"))
    left = r.get("enforce_days_left")
    out.append(_check("enforce_window", "unknown", "no confirmed rule for the state")
               if left is None else _check("enforce_window", "fail" if left < 0 else "pass",
                                           f"enforce until {r.get('enforce_until')}"))  # fmt: skip
    if court:
        why = "no recorded judgment lien linked (official records not collected)"
        out.append(_check("lien_recorded", "unknown", why))
    elif (r.get("lien_days_left") or 0) < 0:
        out.append(_check("lien_recorded", "fail", f"lien period ended {r.get('lien_until')}"))
    else:
        out.append(_check("lien_recorded", "pass", f"{r.get('doc_type')} {r.get('recorded_on')}"))
    out.append(_check("holder", "unknown", "assignments of judgment not collected"))
    eq = r.get("equity_behind_lien")
    out.append(_check("senior_debt", "unknown", "the county's mortgages are not loaded")
               if eq is None else _check("senior_debt", "pass" if eq > 0 else "fail",
                                         f"equity behind the lien {eq:,.0f}"))  # fmt: skip
    if not r.get("parcel_uid"):
        out += [
            _check("title", "unknown", "no parcel"),
            _check("homestead", "unknown", "no parcel"),
        ]
    else:
        out.append(_check("title", "pass", "the debtor is the only owner of record")
                   if owners == 1 else _check("title", "unknown",
                   f"{owners} owners of record (tenancy by the entireties possible)"))  # fmt: skip
        hs = r.get("homestead")
        if hs is True:
            out.append(_check("homestead",
                              "fail" if r.get("state") in cfg["unlimited_homestead_states"]
                              else "unknown", "homestead exemption on the parcel"))  # fmt: skip
        elif hs is False:
            out.append(_check("homestead", "pass", "no homestead exemption on the roll"))
        else:
            out.append(_check("homestead", "unknown", "homestead not on the roll"))
    deeds = r.get("deeds_after_debt")
    if deeds:
        out.append(_check("transfers", "fail", f"{deeds} deeds after the debt"))
    elif deeds == 0 and r.get("mortgages_recorded"):  # the county's deeds are loaded
        out.append(_check("transfers", "pass", "no deed after the debt"))
    else:
        out.append(_check("transfers", "unknown", "the county's deeds are not loaded"))
    bk = r.get("same_name_bankruptcies")
    if r.get("matcher_bankruptcy"):
        out.append(_check("bankruptcy", "fail", "bankruptcy linked by the matcher"))
    elif bk:
        out.append(_check("bankruptcy", "unknown", f"{bk} bankruptcy records with this name"))
    elif bk == 0:
        out.append(_check("bankruptcy", "pass", "no bankruptcy record with this name"))
    else:
        out.append(_check("bankruptcy", "unknown", "bankruptcy not checked"))
    dec = r.get("deceased_flag")
    out.append(_check("deceased", "unknown" if dec or dec is None else "pass",
                      "death record matched" if dec else
                      "no death record matched" if dec is False else "not checked"))  # fmt: skip
    gate = r.get("gate_eligible")
    out.append(_check("licensing", "unknown", "licensing not set (config/action_gate.yaml)")
               if gate is None else _check("licensing", "pass" if gate else "fail",
                                           str(r.get("gate_blocks") or "gate allows")))  # fmt: skip
    return out


def grade(cl: list[dict[str, str]], identity: str | None, cfg: dict[str, Any]) -> str:
    counted = [c for c in cl if c["check"] in cfg["checks"]]
    if any(c["status"] == "fail" for c in counted):
        return "F"
    unknown = sum(c["status"] == "unknown" for c in counted)
    by_unknown = next((g for g in "ABC" if unknown <= cfg["max_unknown"][g]), "D")
    cap = str(cfg["identity_cap"].get(identity or "", "D"))
    return max(by_unknown, cap, key=ORDER.index)


def add_collect_grade(con: duckdb.DuckDBPyConnection, rows: list[dict[str, Any]],
                      path: Path | None = None) -> list[dict[str, Any]]:  # fmt: skip
    """Adds collect_grade, collect_checks and collect_missing (the unknown checks) to each
    row, and collect_rubric (draft or approved)."""
    cfg = rubric(path)
    owners = _co_owners(con, rows)
    for r in rows:
        cl = checks(r, owners.get(str(r.get("parcel_uid"))), cfg)
        r["collect_checks"] = cl
        r["collect_grade"] = grade(cl, r.get("grade"), cfg)
        r["collect_missing"] = [c["check"] for c in cl if c["status"] == "unknown"]
        r["collect_rubric"] = cfg.get("status", "draft")
    return rows
