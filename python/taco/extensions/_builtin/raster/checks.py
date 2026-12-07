"""Raster validation."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:  # pragma: no cover - typing only
    from ....container.view import DatasetView

_INDEX = re.compile(r"0|[1-9][0-9]*")


def _instrument_bands(entry: Any) -> list[str] | None:
    """The band names instrument:files lists for a file, in file order."""
    parts = entry if isinstance(entry, list) else [entry]
    bands: list[str] = []
    for part in parts:
        if not isinstance(part, dict) or not isinstance(part.get("bands"), list):
            return None
        bands += part["bands"]
    return bands


def check_dataset(dataset: DatasetView) -> list[tuple[str, str]]:
    """Check that raster files are declared and that bands use instrument names or indices."""
    document = dataset.collection_json
    files = document.get("raster:files")
    if not isinstance(files, dict):
        return []
    issues: list[tuple[str, str]] = []
    unknown = sorted(set(files) - set(dataset.contract.structure))
    if unknown:
        issues.append(("extensions", f"raster files are not in taco:structure {unknown}"))
    instruments = document.get("instrument:files")
    instruments = instruments if isinstance(instruments, dict) else {}
    for path, file in files.items():
        if not isinstance(file, dict) or not isinstance(file.get("bands"), dict):
            continue
        keys = list(file["bands"])
        if path in instruments:
            names = _instrument_bands(instruments[path])
            if names is None:
                continue
            wrong = [key for key in keys if key not in names]
            if wrong:
                issues.append(("extensions", f"raster bands {wrong} of {path!r} are not in its instrument:files bands"))
        else:
            wrong = [key for key in keys if not _INDEX.fullmatch(key)]
            if wrong:
                issues.append(
                    (
                        "extensions",
                        f"raster bands {wrong} of {path!r} must be zero-based indices without instrument:files",
                    )
                )
    return issues
