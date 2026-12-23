"""Orange (TX) Appraisal District transfer history: every ownership transfer dated in the window.

The '2026 Certified Roll' zip on the district's Data Downloads page holds the same 'Property Data
Export - Sales' table as Fort Bend's (equity.adapters.tx.deed_histories), one row per transfer
with the previous owner; the new owner is not printed. Do not count twice: tx.orange.parcels
(branch county-parcels-r2) reads the same zip and carries each parcel's latest deed, which
appears here too, with the ones before it. Read from the 2026 file (107,485 rows,
38,238 of them in the window):

  QuickRefID        R + the district's property id: the digits are PROP_ID in
                    tx.statewide.parcels. M (mobile home) accounts are not parcels: left out.
  DeedDate          stands with the clerk's number sequence (median 0 days off its neighbours,
                    where the two dates differ), so it is recorded_on. SaleDate is the
                    same day on 95% of rows, so it only says something where it is earlier:
                    executed_on there and where no DeedDate is given, else empty.
  InstrumentNumber  the county clerk's six-digit number; anything else (words, '999-99-999999')
                    is not read as one.
  InstrumentType    no published key. GWD, SWD, WD, QCD and GIFT spell a deed. Every other code
                    is OTHER, kept in doc_type_raw: WV too, the most common, whose notes do not
                    settle what it means.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Iterator, Mapping
from typing import ClassVar

from equity.adapters.tx.cad_rolls import join, mdy
from equity.adapters.tx.deed_histories import FortBendDeeds
from equity.adapters.tx.pacs_districts import newest_export

FIRST_DAY = "2016-12-11"
TITLE = re.compile(r"^(20\d\d) Certified Roll$", re.I)


class OrangeDeeds(FortBendDeeds):
    source_id: ClassVar[str] = "tx.orange.deeds"
    county: ClassVar[str] = "48361"
    label: ClassVar[str] = "Orange CAD"
    slices: ClassVar[int] = 5
    member: ClassVar[str] = "Property Data Export - Sales.zip"
    page: ClassVar[str] = "https://orangecad.net/data-downloads/"
    deed_codes: ClassVar[frozenset[str]] = frozenset({"GWD", "SWD", "WD", "QCD", "GIFT"})
    terms: ClassVar[str] = (
        "Orange County Appraisal District Data Downloads page: free zips, no login, CAPTCHA or "
        "fee. The site's Disclaimer page (read in full) covers accuracy and liability only; no "
        "limit on use or automated access. robots.txt (2xx) disallows only /wp-admin/."
    )
    checked: ClassVar[str] = "2026-12-23"

    def newest(self, page: str) -> str | None:
        return newest_export(page, self.page, TITLE)

    @staticmethod
    def rows(reader: Iterable[Mapping[str, str]]) -> Iterator[list[str]]:
        for r in reader:
            account = re.fullmatch(r"R0*([1-9]\d*)", r["QuickRefID"].strip())
            recorded = mdy((r["DeedDate"] or "").split(" ")[0])
            sold = mdy((r["SaleDate"] or "").split(" ")[0])
            if account is None or not (day := recorded or sold) or day < FIRST_DAY:
                continue
            signed = sold if sold and (not recorded or sold < recorded) else ""
            number = r["InstrumentNumber"].strip()
            yield [account[1], r["InstrumentType"].strip(), signed, recorded or "",
                   number if re.fullmatch(r"\d{6}", number) else "", "", "",
                   join(*r["PrevOwnerName"].split()), ""]  # fmt: skip
