from __future__ import annotations

from collections.abc import Sequence
from os import PathLike
from pathlib import Path
from typing import TypeAlias

Location: TypeAlias = str | Path
PathInput: TypeAlias = str | PathLike[str]
Source: TypeAlias = PathInput | Sequence[PathInput]


def source_list(source: Source) -> list[PathInput]:
    """Convert one source or a sequence to a list."""
    if isinstance(source, (str, PathLike)):
        return [source]
    if isinstance(source, Sequence):
        return list(source)
    raise TypeError("source must be a path or a sequence of paths")


def location(source: str) -> Location:
    """Return a Path for local sources and a string for URIs."""
    return source if "://" in source else Path(source)


__all__ = ["Location", "PathInput", "Source", "location", "source_list"]
