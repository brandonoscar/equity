"""The Texas appraisal district roll adapters (equity.adapters.tx.cad_rolls), for the registry."""

from __future__ import annotations

from equity.adapters.tx.bell_cad import BELL
from equity.adapters.tx.dallas_cad import DallasCadRoll
from equity.adapters.tx.deed_histories import DEED_HISTORIES
from equity.adapters.tx.gregg_cad import GREGG
from equity.adapters.tx.harris_cad import HarrisCadRoll
from equity.adapters.tx.hood_cad import HoodTransfers
from equity.adapters.tx.orange_cad import OrangeDeeds
from equity.adapters.tx.pacs_districts import PACS_ROLLS
from equity.adapters.tx.travis_cad import TravisCadRoll

CAD_ROLLS = (
    DallasCadRoll,
    HarrisCadRoll,
    TravisCadRoll,
    *PACS_ROLLS,
    *BELL,
    *GREGG,
    OrangeDeeds,
    HoodTransfers,
    *DEED_HISTORIES,
)
