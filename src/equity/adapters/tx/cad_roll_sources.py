"""The Texas appraisal district roll adapters (equity.adapters.tx.cad_rolls), for the registry."""

from __future__ import annotations

from equity.adapters.tx.dallas_cad import DallasCadRoll
from equity.adapters.tx.harris_cad import HarrisCadRoll
from equity.adapters.tx.pacs_cad import GalvestonCadRoll, GuadalupeCadRoll, NuecesCadRoll
from equity.adapters.tx.travis_cad import TravisCadRoll

CAD_ROLLS = (
    DallasCadRoll,
    GalvestonCadRoll,
    GuadalupeCadRoll,
    HarrisCadRoll,
    NuecesCadRoll,
    TravisCadRoll,
)
