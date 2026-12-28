"""Gregg (TX) Appraisal District certified data: the roll, and its transfers.

The district's Downloads page links one zip a year ('2026 Certified Real Appraisal Data') in the
same tab-separated layout as Bell's (equity.adapters.tx.bell_cad):

  tx.gregg.cad_roll   ExternalNal and ExternalExemptions: the shared roll form, with the deed
                      of record (the clerk's document number and RECD DATE).
  tx.gregg.sales      ExternalSale: transfers dated in the data window, with both parties.

Do not count twice: tx.gregg.parcels (branch county-parcels-r2, not registered) reads the same zip
for the parcels and each parcel's latest deed. The owner chose tx.gregg.cad_roll on 2026-12-28:
its stored copy has 2,046 more parcels, assessed values and homestead flags, 13,361 more deeds and
full owner names, where tx.gregg.parcels has 4,655 cut short. tx.gregg.sales holds the transfers
before the latest one too; each parcel's latest appears in both.

Read from the 2026 file (224,112 transfer rows, 15,907 of them in the window; 63,754 parcels):
  sale_date   ISO, the date on the deed; there is no recording date. Where the roll names the
              same document, the transfer is recorded_on RECD DATE (0-30 days after sale_date
              for 99%), else on sale_date.
  instr_num   the clerk's document number (9 digits, year first). or_book repeats it, with no
              page, so it is not read as a volume.
  instr_cd    the district's document code. WD, WDVL (with vendor's lien), WDLE (life estate),
              CWD, SWD, QCD, GIFT and DEED are deeds; for these the grantee of a parcel's
              latest transfer is mostly the owner on the roll. Every other code (heirship and
              probate papers, foreclosures, listings, blank) is OTHER, with the code kept in
              doc_type_raw. So is a row whose two names are the same.
  price       most rows carry one, rounded: the district's own research, not the deed's. Not
              loaded (as in equity.adapters.tx.deed_histories).
"""

from __future__ import annotations

import re
from collections.abc import Iterator, Mapping
from datetime import date
from typing import Any, ClassVar

from equity.adapters.tx.bell_cad import (
    NAL,
    SALE,
    BellCadRoll,
    full_number,
    tab_rows,
)
from equity.adapters.tx.cad_rolls import RemoteZip, join, mdy
from equity.adapters.tx.deed_histories import DeedHistory
from equity.adapters.tx.pacs_districts import newest_export
from equity.matching.orgs import clean

PAGE = "https://gcad.org/downloads/"
TITLE = re.compile(r"^(20\d\d) Certified Real Appraisal Data$", re.I)
FIRST_DAY = "2016-12-11"
TERMS = (
    "Gregg Appraisal District Downloads page: free zips, no login, CAPTCHA or fee. Its "
    "disclaimer is about fitness for legal, engineering or surveying use and technical "
    "support; no limit on use or automated access stated there and no terms-of-use page "
    "linked from it. robots.txt (2xx) holds no rule for any agent."
)


class GreggCadRoll(BellCadRoll):
    source_id: ClassVar[str] = "tx.gregg.cad_roll"
    county: ClassVar[str] = "48183"
    label: ClassVar[str] = "Gregg CAD"
    slices: ClassVar[int] = 8
    page: ClassVar[str] = PAGE
    title: ClassVar[re.Pattern[str]] = TITLE
    terms: ClassVar[str] = TERMS


class GreggSales(DeedHistory):
    source_id: ClassVar[str] = "tx.gregg.sales"
    county: ClassVar[str] = "48183"
    label: ClassVar[str] = "Gregg CAD"
    slices: ClassVar[int] = 2
    member: ClassVar[str] = SALE
    page: ClassVar[str] = PAGE
    terms: ClassVar[str] = TERMS
    checked: ClassVar[str] = "2026-12-23"
    deed_codes: ClassVar[frozenset[str]] = frozenset(
        {"WD", "WDVL", "WDLE", "CWD", "SWD", "QCD", "GIFT", "DEED"})  # fmt: skip

    def newest(self, page: str) -> str | None:
        return newest_export(page, self.page, TITLE)

    def transfers(self, z: RemoteZip) -> Iterator[list[str]]:
        roll = {
            r["PARCEL ID"]: (r["INSTRUMENT NUM"], r["RECD DATE"]) for r in tab_rows(z.lines(NAL))
        }
        seen: set[tuple[str, ...]] = set()
        for r in tab_rows(z.lines(SALE)):
            row = self.row(r, roll)
            if row and tuple(row) not in seen:
                seen.add(tuple(row))
                yield row

    def row(self, r: Mapping[str, str], roll: Mapping[str, tuple[str, str]]) -> list[str] | None:
        day = r["sale_date"][:10]
        try:
            date.fromisoformat(day)
        except ValueError:
            return None
        if day < FIRST_DAY or not r["parcel_id"].isdigit():
            return None
        number = full_number(r["instr_num"], "") or ""
        on_roll, recd = roll.get(r["parcel_id"], ("", ""))
        recorded = (mdy(recd) or "") if number and number == on_roll else ""
        grantor, grantee = join(*r["grantor"].split()), join(*r["grantee"].split())
        return [r["parcel_id"], r["instr_cd"].strip(), day, recorded, number, "", "",
                grantor, grantee]  # fmt: skip

    def is_deed(self, t: Mapping[str, Any]) -> bool:
        return super().is_deed(t) and clean(t["grantor"]) != clean(t["grantee"])


GREGG = (GreggCadRoll, GreggSales)
