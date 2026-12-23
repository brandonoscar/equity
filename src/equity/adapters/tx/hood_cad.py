"""Hood (TX) Central Appraisal District transfer history: every transfer dated in the window.

The certified roll zip on the district's Data Downloads page holds export_websale.txt, a comma-
delimited table with a header, one row per transfer an account has had. Read from the 2026 file
(222,199 rows; 62,767 dated in the window, 61,747 of them real property):

  websale_id          R + the district's property id, which is PROP_ID in tx.statewide.parcels.
                      Personal property (P), mobile homes (M) and minerals (N) are left out.
  websale_deeddate    follows the clerk's number sequence (median 0 days off its neighbours), so
                      it is recorded_on.
  websale_dt          the same day on 97% of rows, so it only says something where it is earlier:
                      executed_on there, else empty.
  websale_instrument  the county clerk's number, 'YYYY-NNNNNNN'. Other forms ('P-123', words)
                      are not read as one.
  websale_grantor     the previous owner. '** NO PREVIOUS OWNER **' and the like name nobody.

Do not count twice: tx.hood.parcels (branch county-parcels-r2) reads the same zip and carries
each parcel's latest transfer, which appears here too, with the ones before it.

The table prints no deed type, so every row is OTHER. No price is printed.
"""

from __future__ import annotations

import csv
import re
from collections.abc import Iterable, Iterator, Mapping
from typing import ClassVar

from equity.adapters.tx.cad_rolls import RemoteZip, join, mdy
from equity.adapters.tx.deed_histories import DeedHistory
from equity.adapters.tx.pacs_districts import newest_export

FIRST_DAY = "2016-12-11"
TITLE = re.compile(r"/(20\d\d)-CERTIFIED-WEB-FILE[^/]*\.zip$", re.I)
NOBODY = re.compile(r"[* ]*(?:NO PREVIOUS|NO NAME|NO OWNER|UNKNOWN)\b", re.I)


class HoodTransfers(DeedHistory):
    source_id: ClassVar[str] = "tx.hood.transfers"
    county: ClassVar[str] = "48221"
    label: ClassVar[str] = "Hood CAD"
    slices: ClassVar[int] = 8
    member: ClassVar[str] = "export_websale.txt"
    page: ClassVar[str] = "https://hoodcad.net/data-downloads/"
    deed_codes: ClassVar[frozenset[str]] = frozenset()
    terms: ClassVar[str] = (
        "Hood Central Appraisal District Data Downloads page: free zips, no login, CAPTCHA or "
        "fee; no limit on use or automated access stated there, and no terms-of-use page linked "
        "from it. robots.txt (2xx) disallows only /wp-admin/."
    )
    checked: ClassVar[str] = "2026-12-23"

    def newest(self, page: str) -> str | None:
        return newest_export(page, self.page, TITLE)

    def transfers(self, z: RemoteZip) -> Iterator[list[str]]:
        text = (line.decode("cp1252", "replace") for line in z.lines(self.member))
        yield from self.rows(csv.DictReader(text))

    @staticmethod
    def rows(reader: Iterable[Mapping[str, str]]) -> Iterator[list[str]]:
        for r in reader:
            account = re.fullmatch(r"R0*([1-9]\d*)", r["websale_id"].strip())
            recorded = mdy(r["websale_deeddate"].split(" ")[0])
            if account is None or not recorded or recorded < FIRST_DAY:
                continue
            signed = mdy(r["websale_dt"].split(" ")[0]) or ""
            number = r["websale_instrument"].strip()
            grantor = join(*r["websale_grantor"].split())
            yield [account[1], "", signed if signed < recorded else "", recorded,
                   number if re.fullmatch(r"20\d\d-\d{7}", number) else "", "", "",
                   "" if NOBODY.match(grantor) else grantor, ""]  # fmt: skip
