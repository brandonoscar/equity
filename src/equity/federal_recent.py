"""Recent federal judgments first: every civil money judgment entered since a date, with its
docket's full party names, in the buyer's own order. Exact rules, no AI, nothing scored.

    uv run python -m equity.federal_recent [--since 2021-07-01] [--remote]

The federal statistics file (FJC) states each judgment, its date and a rounded amount, and cuts
the names at about 30 characters. This joins it to the CourtListener docket of the same court
and case number (equity.federal_keys) and takes the docket's names, once a name agrees.

Order: the rows the intake screens keep (config/intake_screens.yaml), less debtors that are a
government, seized property, an insurer or a big company (config/federal_keys.yaml, recent),
by the buyer's buy box (config/buy_box.yaml, equity.buy_box): flags met, then amount, then
oldest first. Screened rows follow, unranked, each with its reason; none is dropped.

Three buy-box flags cannot be read from these files, so they are shown as not checked and count
for no row: a linked property, a bankruptcy under the name, a release. The amount is the
statistics file's, in thousands, not the award: pull the docket before acting on a row
(equity.docket_pull).

    uv run python -m equity.federal_recent --dockets 100 [--wait]   # then, the top 100's dockets

--dockets reads the CourtListener entries of the ranked rows from their judgment on, within the
account's free limits (config/courtlistener.yaml). It stops when the day's budget is spent;
run it again to go on, since every page read is cached. "None held" never means "none filed".

Output (private, it names people): data/derived/federal_recent/judgments.csv, summary.json,
top_dockets.csv and dockets/.
"""

# ruff: noqa: S608 (SQL is built from the repo's own config and column lists)
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from collections import Counter
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import duckdb

from equity import big_creditors, buy_box, docket_pull, intake_screen
from equity.config import _load
from equity.federal_keys import CONFIG, MACROS, Reader, _federal
from equity.matching.orgs import classify
from equity.search_index import GOVERNMENT

OUT = Path("data/derived/federal_recent")
SINCE = date(2021, 7, 1)
NOT_CHECKED = ("property_linked", "no_bankruptcy_name", "no_release_found")
FIELDS = ("priority", "flags_met", "not_checked", "screened_out", "judgment_ref", "docket_ref",
          "state", "court_id", "case_number", "entry_date", "amount_about", "debtor_names",
          "debtor_kind", "creditor_names", "names_from", "nature_of_suit", "notes")  # fmt: skip


def judgments(r: Reader, cfg: dict[str, Any], since: date) -> list[dict[str, Any]]:
    """One row per judgment entered on or after `since`, with the docket whose names agree."""
    _federal(r, cfg)
    cur = r.con.execute(
        """
        WITH d AS (
            SELECT f.source_id, f.case_uid, d.source_id || ':' || d.case_uid AS docket_ref,
                   d.debtor, d.creditor, same_side(f.debtor, d.debtor) AS dok,
                   same_side(f.creditor, d.creditor) AND NOT is_us(f.creditor) AS cok
            FROM fed f JOIN dockets d ON d.court_id = f.court_id AND d.number = f.number
            WHERE f.entered_on >= $since),
        best AS (SELECT * FROM d WHERE dok OR cok QUALIFY row_number() OVER (
            PARTITION BY source_id, case_uid
            ORDER BY dok::INT + cok::INT DESC, docket_ref) = 1)
        SELECT f.source_id, f.source_id || ':' || f.case_uid AS judgment_ref, b.docket_ref,
               f.court_id, f.number AS case_number, f.entered_on AS entry_date,
               f.principal AS amount, coalesce(b.debtor, f.debtor) AS debtor_names,
               coalesce(b.creditor, f.creditor) AS creditor_names, f.nature_of_suit,
               CASE WHEN b.debtor IS NULL THEN 'statistics file (cut)' ELSE 'docket' END
                 AS names_from
        FROM fed f LEFT JOIN best b USING (source_id, case_uid)
        WHERE f.entered_on >= $since ORDER BY judgment_ref""",
        {"since": since},
    )
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, row, strict=True)) for row in cur.fetchall()]


def not_collectible(name: str, cfg: dict[str, Any]) -> list[str]:
    """Why the debtor is not one to chase: the first reason of config `recent` whose pattern
    matches (seized property, a government, an insurer, a big company)."""
    n = re.sub(r"[.,]+(?=\s|$)", "", name.upper())
    for why in ("seized_property", "government_debtor", "insurer", "big_company"):
        patterns = [*cfg[why], GOVERNMENT] if why == "government_debtor" else cfg[why]
        if any(re.search(p, x) for p in patterns for x in (name.upper(), n)):
            return [why]
    return []


def order(
    rows: list[dict[str, Any]],
    screens: intake_screen.Screens,
    solvent: intake_screen.Solvent,
    big: big_creditors.BigCreditors | None,
    box: buy_box.BuyBox,
    recent: dict[str, Any],
) -> list[dict[str, Any]]:
    """Kept rows in buy-box order, then the screened ones with their reasons."""
    kept: list[dict[str, Any]] = []
    out: list[dict[str, Any]] = []
    for row in rows:
        amount = row["amount"]
        name = str(row["debtor_names"] or "")
        row["state"] = str(row["court_id"]).removeprefix("us.")[:2].upper()
        row["debtor_kind"] = classify(name).party_kind if name else None
        for side in ("debtor_names", "creditor_names"):
            row[side] = str(row[side] or "").replace(" ; ", "; ")
        v = intake_screen.screen(row, screens, solvent, big)
        why = [x for x in v.reasons if x != "statistics_only"]  # true of every row here
        why += not_collectible(name, recent)
        row["screened_out"] = "; ".join(why)
        row["notes"] = "; ".join(v.notes)
        row["claim_class"] = "consumer" if "consumer_creditor" in v.flags else None
        row["amount_about"] = amount if amount is not None else "9,999,000 or more, or miscoded"
        # not read here: neither met nor failed (set so buy_box counts them for no row)
        row["bankruptcy"] = row["satisfaction"] = "not checked"
        (out if why else kept).append(row)
    ranked = buy_box.rank(kept, box, screens.statistics_sources)
    for row in ranked:
        row["flags_met"] = "; ".join(buy_box.met(row, box, screens.statistics_sources))
        row["not_checked"] = "; ".join(NOT_CHECKED)
    out.sort(key=lambda x: (x["screened_out"], str(x["entry_date"]), x["judgment_ref"]))
    return ranked + out


def run(lake: Path, out: Path = OUT, store: Any = None, since: date = SINCE) -> dict[str, Any]:
    con = duckdb.connect()
    con.execute(MACROS)
    cache = out / "in"
    r = Reader(con, lake, cache, store)
    cfg = _load(CONFIG)
    rows = judgments(r, cfg, since)
    screens = intake_screen.load()
    solvent = intake_screen.Solvent()
    for src, spec in sorted(screens.solvent_sources.items()):
        r.view("v_solvent", [src], "business")
        active = f"AND status = '{spec['status']}'" if spec.get("status") else ""
        found = con.execute(f"SELECT DISTINCT name FROM v_solvent WHERE name IS NOT NULL {active}")
        names = [str(n) for (n,) in found.fetchall()]
        if not names:
            solvent.missing.append(src)
        for name in names:
            if key := intake_screen.org_key(name):
                solvent.keys.setdefault(key, str(spec.get("label") or src))
    con.close()
    big = big_creditors.load(cut_at=screens.name_cut_length)
    rows = order(rows, screens, solvent, big, buy_box.load(), cfg["recent"])
    out.mkdir(parents=True, exist_ok=True)
    with (out / "judgments.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, FIELDS, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
    kept = [x for x in rows if not x["screened_out"]]
    summary: dict[str, Any] = {
        "since": since.isoformat(),
        "judgments": len(rows),
        "with_docket_names": sum(x["names_from"] == "docket" for x in rows),
        "ranked": len(kept),
        "flags_met": dict(sorted(Counter(
            len([f for f in x["flags_met"].split("; ") if f]) for x in kept).items())),
        "screened_out": dict(sorted(Counter(
            y for x in rows for y in x["screened_out"].split("; ") if y).items())),
        "registries_not_checked": solvent.missing,
    }  # fmt: skip
    (out / "summary.json").write_text(json.dumps(summary, indent=1) + "\n")
    return summary


TOP = ("priority", "judgment_ref", "docket_url", "debtor_names", "creditor_names", "state",
       "entry_date", "amount_about", "read", "entries_read", "all_entries_read", "judgment_entries",
       "award_stated", "payoff", "payoff_partial_or_motion", "assignment", "bankruptcy",
       "execution", "class_settlement", "last_entry_on")  # fmt: skip


def docket_row(row: dict[str, str], facts: dict[str, Any] | None) -> dict[str, Any]:
    """A ranked row beside what its docket's entries say from the judgment on."""
    out: dict[str, Any] = {k: row.get(k, "") for k in TOP}
    did = row["docket_ref"].rsplit(":", 1)[-1]
    out["docket_url"] = f"{docket_pull.SITE}/docket/{did}/x/" if did else ""
    out["read"] = "no docket" if not did else "not yet" if facts is None else "yes"
    if facts is None:
        return out
    if not facts["entries_held"]:
        out["read"] = "no entries held"
    since = (date.fromisoformat(row["entry_date"]) - timedelta(days=30)).isoformat()
    events = [e for e in facts["events"] if e["kind"] == "judgment" or (e["date"] or "") >= since]

    def listed(*kinds: str) -> str:
        hits = (f"#{e['entry'] or '?'} {e['date']}" for e in events if e["kind"] in kinds)
        return "; ".join(hits)

    stated = (f"{a['amount']} ({a['where']})" for a in facts["amounts_stated"])
    return out | {
        "entries_read": facts["entries_held"],
        "all_entries_read": "yes" if facts["complete"] else "no, back to the judgment",
        "judgment_entries": listed("judgment"),
        "award_stated": "; ".join(dict.fromkeys(stated)),
        "payoff": listed("satisfaction"),
        "payoff_partial_or_motion": listed("partial_satisfaction", "satisfaction_motion"),
        "assignment": listed("assignment"),
        "bankruptcy": listed("bankruptcy"),
        "execution": listed("execution"),
        "class_settlement": listed("class_settlement"),
        "last_entry_on": facts["last_entry_on"],
    }


def pull_dockets(out: Path, top: int, client: docket_pull.Client) -> dict[str, Any]:
    """Read the top rows' docket entries, as far as the request budget goes; write the table."""
    cfg = docket_pull.load()
    with (out / "judgments.csv").open(newline="", encoding="utf-8") as fh:
        rows = [r for r in csv.DictReader(fh) if r["priority"]][:top]
    (out / "dockets").mkdir(parents=True, exist_ok=True)
    table = []
    resume: float | None = None
    failed = []
    for row in rows:
        did = row["docket_ref"].rsplit(":", 1)[-1]
        path = out / "dockets" / f"{did}.json"
        facts = None
        if did and resume is None:
            try:
                entries, complete = docket_pull.recent_entries(client, did, row["entry_date"], cfg)
            except docket_pull.BudgetSpent as exc:
                resume = exc.resume_at
            except OSError as exc:  # one docket the site would not give does not end the run
                failed.append(f"{did}: {exc}")
            else:
                facts = docket_pull.read_entries(entries, cfg) | {"complete": complete}
                dates = [str(e["date_filed"]) for e in entries if e.get("date_filed")]
                facts["last_entry_on"] = max(dates, default="")
                path.write_text(json.dumps(facts, indent=1), encoding="utf-8")
        table.append(docket_row(row, facts))
    with (out / "top_dockets.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, TOP)
        w.writeheader()
        w.writerows(table)
    return {
        "top": len(rows),
        "read": dict(Counter(r["read"] for r in table)),
        "award_stated": sum(bool(r["award_stated"]) for r in table),
        "payoff": sum(bool(r["payoff"]) for r in table),
        "requests": client.live,
        "failed": failed,
        "resume_at": None if resume is None
        else datetime.fromtimestamp(resume, UTC).isoformat(timespec="minutes"),
    }  # fmt: skip


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="equity.federal_recent")
    ap.add_argument("--since", type=date.fromisoformat, default=SINCE)
    ap.add_argument("--lake", type=Path, default=Path("data/lake"))
    ap.add_argument("--out", type=Path, default=OUT)
    ap.add_argument("--remote", action="store_true",
                    help="read sources missing from --lake from storage")  # fmt: skip
    ap.add_argument("--dockets", type=int, metavar="N", help="read the top N rows' dockets")
    ap.add_argument(
        "--wait", action="store_true", help="with --dockets: wait out each hour's limit"
    )
    args = ap.parse_args(argv)
    if args.dockets:
        cfg = docket_pull.load()
        budget = docket_pull.Budget(cfg.per_minute, cfg.per_hour, cfg.per_day, wait=args.wait)
        client = docket_pull.Client(budget, api=cfg.api)
        print(json.dumps(pull_dockets(args.out, args.dockets, client)))
        return 0
    store = None
    if args.remote:
        import os

        from equity.lake_sync import DEFAULT_URL, Store

        store = Store(base_url=os.environ.get("SUPABASE_STORAGE_URL", DEFAULT_URL),
                      key=os.environ.get("SUPABASE_SECRET_KEY") or None)  # fmt: skip
    print(json.dumps(run(args.lake, args.out, store, args.since)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
