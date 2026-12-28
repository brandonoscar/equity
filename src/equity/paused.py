"""Sources the owner paused because a site's terms, licence or robots.txt bar the use
(config/paused_sources.yaml). Nothing reads their sites again; what is stored stays."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from equity.config import _load


class SourcePaused(RuntimeError):
    """The source is paused: its site must not be read."""


@lru_cache(maxsize=4)
def paused(config_dir: Path | None = None) -> dict[str, str]:
    """source id -> what bars it. A source listed twice, or without a reason, is an error."""
    out: dict[str, str] = {}
    for entry in _load("paused_sources.yaml", config_dir)["pauses"]:
        for sid in entry["sources"]:
            if sid in out or not entry["says"]:
                raise ValueError(f"paused_sources.yaml: {sid}: listed twice or without a reason")
            out[str(sid)] = str(entry["says"])
    return out


def refuse_paused(source_id: str) -> None:
    """Raise SourcePaused before anything of a paused source is planned, fetched or cleared."""
    why = paused().get(source_id)
    if why is not None:
        raise SourcePaused(f"{source_id} is paused (config/paused_sources.yaml): {why}")
