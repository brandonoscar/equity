"""Westchester County (NY) Clerk: notices of pendency (lis pendens), mostly foreclosures.

The same Legal Records search as ny.westchester.civil_judgments (westchester_judgments.py says
how it is reached: no account), asked for "LPML" records between two file dates. The answer lists
everything read here, one row per notice and defendant, so no record is opened:

    file number (the action's index number), defendant, plaintiff, file date, town, date and
    code of the last amendment (CAX the notice was cancelled, VAC vacated, AMD amended, MIS
    others, such as a defendant added by order), type LP

Partitions: one per week (about 110 to 330 rows; at most 1,000 come back, with the true number,
and a week over that is searched day by day). The notices of a built week are not read again, so
a later cancellation shows when that week is refreshed.

A notice of pendency tells the world that a suit affects the title to land (CPLR 6501). The site
states no property address, only the town. Kept: notices whose plaintiff is recognizably an
organization (a lender, a tax district, an association). Any other may be a person's (a divorce, a
partition between relatives), so it is counted, not kept.

The site codes each defendant's row; on the weeks sampled (190 notices) a cancellation was on all
of a notice's rows or on none. A notice is ended here only when every row says so; one cancelled
for some defendants is a data_issue ('notice_partly_cancelled').

Rows: court_case with case_party (plaintiff, defendant, as listed; a foreclosure also names junior
lienholders and the State as defendants, so a defendant is not always the borrower), instrument
(LIS_PENDENS, parties 'other') and, when cancelled, a second instrument (RELEASE) that releases
it. The town is kept in the source record only. Defendants that name nobody ("DOE JOHN") are left
out and counted.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterator, Mapping
from datetime import UTC, date, timedelta
from typing import Any, ClassVar

import yaml

from equity.adapters.base import Fetched, FetchRequest, HealthReport, NormalizedRow
from equity.adapters.http import PoliteClient
from equity.adapters.ny.westchester_judgments import (
    ANY_NAME,
    COUNTY,
    HEALTH_DAY,
    WestchesterJudgments,
    day_of,
    grid_cells,
)
from equity.adapters.recorder_platform import digits
from equity.adapters.rows import RecordContext, canonical_json
from equity.config import CONFIG_DIR
from equity.matching.orgs import classify, clean
from equity.schema.ids import stable_id

SOURCE_ID = "ny.westchester.notices_of_pendency"
CONFIG = "courts_state/ny.westchester.notices_of_pendency.yaml"
NOTICE = "LP"
# Amendment codes, with the words the site's detail page prints for them.
ENDED = {"CAX": "CANCELLED", "VAC": "VACATED"}
OTHER_CODES = ("", "AMD", "MIS")  # amended; others ("ADDED AS CO-DEFT BY ORDER")
WEEK = timedelta(days=6)


class WestchesterPendency(WestchesterJudgments):
    source_id: ClassVar[str] = SOURCE_ID
    pii_fields: ClassVar[tuple[str, ...]] = ("defendants", "plaintiff")

    def __init__(self, client: PoliteClient | None = None) -> None:
        super().__init__(client)
        self.settings = yaml.safe_load((CONFIG_DIR / CONFIG).read_text(encoding="utf-8"))
        self.organizations = re.compile(self.settings["organization_words"], re.IGNORECASE)
        self.nobody = re.compile(self.settings["placeholder_names"], re.IGNORECASE)

    def organization(self, name: str) -> bool:
        """Whether a plaintiff is recognizably an organization: anyone else may be a person."""
        return classify(name).party_kind == "org" or self.organizations.search(name) is not None

    # -- fetching ---------------------------------------------------------------------------
    def partitions(self) -> Iterator[dict[str, str]]:
        """One partition per week of file dates, newest first. Weeks start on a Monday, so a
        later run lists the same ones."""
        lag = timedelta(days=int(self.settings["index_lag_days"]))
        first = date.fromisoformat(str(self.settings["first_day"]))
        last = self.client.now().astimezone(UTC).date() - lag - WEEK
        day = last - timedelta(days=last.weekday())
        while day + WEEK >= first:
            yield {"day": day.isoformat()}
            day -= timedelta(days=7)

    def week(self, first: date, last: date) -> tuple[list[dict[str, str]], int, int]:
        """(rows filed in the period, how many were read, true number)."""
        data = self.ask_dates(first, last, ANY_NAME, "LPML")
        total = int(data.get("totalCount") or 0)
        rows = []
        for c, _ in grid_cells(data):
            day = day_of(c[4])
            if c[8] == NOTICE and day is not None and first <= day <= last:
                rows.append({"file_no": c[1], "defendant": c[2], "plaintiff": c[3],
                             "filed": day.isoformat(), "town": c[5], "amended": c[6],
                             "code": c[7]})  # fmt: skip
        read = len(grid_cells(data))
        if read < min(total, int(data.get("displayCount") or 0)):
            raise RuntimeError(f"{self.source_id}: {read} rows shown of {total} from {first}")
        if read < total and first < last:
            days = [first + timedelta(days=i) for i in range((last - first).days + 1)]
            parts = [self.week(d, d) for d in days]
            return ([r for p in parts for r in p[0]], sum(p[1] for p in parts),
                    sum(p[2] for p in parts))  # fmt: skip
        return rows, read, total

    def fetch(self, request: FetchRequest) -> Fetched:
        """params: day (the week's first day); limit (fixtures: the first N notices)."""
        first = date.fromisoformat(request.params["day"])
        rows, read, total = self.week(first, first + WEEK)
        notices: dict[tuple[str, str, str], dict[str, Any]] = {}
        left_out = {"plaintiff_not_an_organization": 0, "defendant_names_nobody": 0}
        for r in rows:
            # Rows of one notice can spell the plaintiff differently ("BANK N.A.", "BANK NA").
            key = (r["file_no"], r["filed"], clean(r["plaintiff"]))
            n = notices.setdefault(key, {
                "file_no": r["file_no"], "filed": r["filed"], "plaintiff": r["plaintiff"],
                "town": r["town"], "defendants": [], "amendments": [],
            })  # fmt: skip
            amendment = {"code": r["code"], "date": r["amended"]}
            if amendment not in n["amendments"]:
                n["amendments"].append(amendment)
            if self.nobody.search(r["defendant"]) or not clean(r["defendant"]):
                left_out["defendant_names_nobody"] += 1
            elif r["defendant"] not in n["defendants"]:
                n["defendants"].append(r["defendant"])
        kept = []
        for key in sorted(notices):
            if not self.organization(notices[key]["plaintiff"]):
                left_out["plaintiff_not_an_organization"] += 1
            else:
                kept.append(notices[key])
        limit = int(request.params.get("limit") or 0)
        body = {"day": first.isoformat(), "listed": read, "total": total, "left_out": left_out,
                "notices": kept[:limit] if limit else kept}  # fmt: skip
        return Fetched(self.source_id, self.search_url, self.client.now(), 200,
                       canonical_json(body), "application/json")  # fmt: skip

    @classmethod
    def scrub_fixture(cls, content: bytes) -> bytes:
        from equity.adapters.record import pseudonym

        data = json.loads(content)
        for n in data["notices"]:
            n["plaintiff"] = pseudonym("name", n["plaintiff"])
            n["defendants"] = [pseudonym("name", x) for x in n["defendants"]]
        return canonical_json(data)

    def health(self) -> HealthReport:
        try:
            rows, _, total = self.week(HEALTH_DAY, HEALTH_DAY)
        except (RuntimeError, OSError) as exc:
            return HealthReport(self.source_id, False, self.client.now(), repr(exc))
        return HealthReport(self.source_id, bool(rows), self.client.now(),
                            f"{total} rows filed {HEALTH_DAY}",
                            tuple(sorted(rows[0])) if rows else ())  # fmt: skip

    # -- normalizing ------------------------------------------------------------------------
    def normalize(self, fetched: Fetched) -> Iterator[NormalizedRow]:
        data = json.loads(fetched.content)
        if data["listed"] != data["total"]:
            week = {k: data[k] for k in ("day", "listed", "total")}
            ctx = RecordContext(fetched, COUNTY, f"week-{data['day']}", "westchester_week", week)
            yield ctx.source_record()
            yield ctx.fact("data_issue", issue_code="search_capped", target_table="instrument",
                           detail=week)  # fmt: skip
        cases: set[str] = set()
        for n in data["notices"]:
            yield from self._notice(fetched, n, cases)

    def _notice(
        self, fetched: Fetched, n: Mapping[str, Any], cases: set[str]
    ) -> Iterator[NormalizedRow]:
        filed = date.fromisoformat(n["filed"])
        who = stable_id(clean(n["plaintiff"]))[:8]
        key = f"{'-'.join(n['file_no'].split())}:{n['filed']}:{who}"
        ctx = RecordContext(fetched, COUNTY, key, "westchester_notice", n)
        yield ctx.source_record()
        case = f"{self.source_id}:{n['file_no']}"
        if case not in cases:
            cases.add(case)
            yield ctx.fact(
                "court_case", case_uid=case, court_id="ny.westchester",
                case_number_raw=n["file_no"], case_number_norm=n["file_no"], case_type=NOTICE,
                nature_of_suit="NOTICE OF PENDENCY", filed_on=None, closed_on=None, status=None,
            )  # fmt: skip
        uid = f"{self.source_id}:{key}"
        yield self._instrument(ctx, uid, n["file_no"], "NOTICE OF PENDENCY", "LIS_PENDENS", filed)
        people = (("plaintiff", [n["plaintiff"]]), ("defendant", n["defendants"]))
        seq = 0
        for role, names in people:
            for name in names:
                seq += 1
                nc = classify(name)
                pid = stable_id(self.source_id, key, role, clean(name))
                yield ctx.fact(
                    "party", party_id=pid, raw_name=name, party_kind=nc.party_kind,
                    org_form=nc.org_form, org_name_norm=nc.org_name_norm, address_id=None,
                )  # fmt: skip
                yield ctx.fact("case_party", case_uid=case, party_id=pid, role=role)
                yield ctx.fact("instrument_party", instrument_uid=uid, party_id=pid, role="other",
                               seq=seq)  # fmt: skip
        codes = {a["code"] for a in n["amendments"]}
        issues = [("notice_amendment_unmapped", {"code": c})
                  for c in sorted(codes - set(ENDED) - set(OTHER_CODES))]  # fmt: skip
        if codes & set(ENDED) and codes - set(ENDED):
            issues.append(("notice_partly_cancelled", {"codes": sorted(codes)}))
        for issue, detail in issues:
            yield ctx.fact("data_issue", issue_code=issue, target_table="instrument",
                           detail=detail)  # fmt: skip
        if codes <= set(ENDED):
            # Ended for the last defendant on the latest date.
            last = max(n["amendments"], key=lambda a: day_of(a["date"]) or date.min)
            gone = f"{uid}:{last['code']}"
            yield self._instrument(ctx, gone, n["file_no"],
                                   f"NOTICE OF PENDENCY {ENDED[last['code']]}", "RELEASE",
                                   day_of(last["date"]))  # fmt: skip
            yield ctx.fact("instrument_ref", from_uid=gone, to_uid=uid, ref_type="releases",
                           scope_parcel_uid=None, method="index_xref")  # fmt: skip

    def _instrument(
        self, ctx: RecordContext, uid: str, number: str, raw: str, doc_type: str, day: date | None
    ) -> NormalizedRow:
        return ctx.fact(
            "instrument", instrument_uid=uid, instrument_number=number, book_type=None, book=None,
            page=None, doc_type_raw=raw, doc_type=doc_type, recorded_on=day,
            recorded_seq=digits(number), executed_on=None, consideration=None,
            principal_amount=None, max_secured_amount=None, maturity_date=None,
            amount_source=None, legal_desc_raw=None,
        )  # fmt: skip
