"""Instrument validation."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:  # pragma: no cover - typing only
    from ....container.view import DatasetView


def _names(value: Any) -> bool:
    return isinstance(value, list) and all(isinstance(name, str) for name in value)


def _bands(file: Any) -> list[tuple[str, list[str]]]:
    """Read valid band entries; JSON Schema reports malformed ones."""
    if isinstance(file, dict) and _names(file.get("instruments")) and _names(file.get("bands")):
        return [(band, file["instruments"]) for band in file["bands"]]
    if isinstance(file, list):
        entries = [entry for entry in file if isinstance(entry, dict)]
        return [
            (entry["band"], entry["instruments"])
            for entry in entries
            if isinstance(entry.get("band"), str) and _names(entry.get("instruments"))
        ]
    return []


def check_dataset(dataset: DatasetView) -> list[tuple[str, str]]:
    """Validate stored instrument metadata."""
    document = dataset.collection_json
    stored_files = document.get("instrument:files")
    records = document.get("instrument:instruments")
    if not isinstance(stored_files, dict) or not isinstance(records, dict):
        return []
    issues: list[tuple[str, str]] = []
    unknown = sorted(set(stored_files) - set(dataset.contract.structure))
    if unknown:
        issues.append(("extensions", f"instrument files are not in taco:structure {unknown}"))
    for path, file in stored_files.items():
        pairs = _bands(file)
        for identifier in dict.fromkeys(name for _, names in pairs for name in names):
            record = records.get(identifier)
            if not isinstance(record, dict):
                issues.append(("extensions", f"{identifier!r} used by {path!r} has no instrument record"))
                continue
            stored_bands = record.get("bands")
            if not isinstance(stored_bands, dict):
                continue
            missing = [band for band, names in pairs if identifier in names and band not in stored_bands]
            if missing:
                issues.append(("extensions", f"{path!r} lists bands {missing} that {identifier!r} does not have"))
    return issues
