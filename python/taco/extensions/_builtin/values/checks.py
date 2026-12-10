"""Values validation."""

from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:  # pragma: no cover - typing only
    from ....container.view import DatasetView


def _names(value: Any) -> list[str] | None:
    return value if isinstance(value, list) and all(isinstance(name, str) for name in value) else None


def _instrument_bands(file: Any) -> list[str] | None:
    """The band names instrument:files lists for a file, in order; None when malformed."""
    if isinstance(file, dict):
        return _names(file.get("bands"))
    if isinstance(file, list) and all(isinstance(entry, dict) for entry in file):
        return _names([entry.get("band") for entry in file])
    return None


def check_collection(document: Mapping[str, Any]) -> list[str]:
    """Check band order against Instrument and nodata ownership against Labels."""
    files = document.get("values:files")
    if not isinstance(files, dict):
        return []
    instruments = document.get("instrument:files")
    instruments = instruments if isinstance(instruments, dict) else {}
    labels = document.get("labels:files")
    labels = labels if isinstance(labels, dict) else {}
    found: list[str] = []
    for path, bands in files.items():
        if not isinstance(bands, list) or not bands or not all(isinstance(band, dict) for band in bands):
            continue
        names = _names([band.get("band") for band in bands])
        expected = _instrument_bands(instruments.get(path))
        if names is not None and expected is not None and names != expected:
            found.append(f"values bands of {path!r} are {names} but instrument:files lists {expected}")
        if path in labels and any("nodata" in band for band in bands):
            found.append(
                f"values sets nodata for {path!r}, whose codes labels:files names; mark them nodata in labels instead"
            )
    return found


def check_dataset(dataset: DatasetView) -> list[tuple[str, str]]:
    """Check that values files are declared and agree with instrument and labels."""
    document = dataset.collection_json
    files = document.get("values:files")
    if not isinstance(files, dict):
        return []
    issues: list[tuple[str, str]] = []
    unknown = sorted(set(files) - set(dataset.contract.structure))
    if unknown:
        issues.append(("extensions", f"values files are not in taco:structure {unknown}"))
    issues += [("extensions", message) for message in check_collection(document)]
    return issues
