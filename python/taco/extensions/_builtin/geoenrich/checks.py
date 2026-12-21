"""GeoEnrich validation."""

from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:  # pragma: no cover - typing only
    from ....container.view import DatasetView


def check_collection(document: Mapping[str, Any]) -> list[str]:
    """Check that geoenrich:sources credits exactly the variables the levels store."""
    sources = document.get("geoenrich:sources")
    metadata = document.get("taco:metadata")
    if not isinstance(sources, dict) or not isinstance(metadata, dict):
        return []
    stored = {
        name.partition(":")[2]
        for fields in metadata.values()
        if isinstance(fields, dict)
        for name in fields
        if name.startswith("geoenrich:")
    }
    found: list[str] = []
    missing = sorted(stored - set(sources))
    if missing:
        found.append(f"geoenrich:sources does not credit {missing}")
    extra = sorted(set(sources) - stored)
    if extra:
        found.append(f"geoenrich:sources credits variables that no level stores {extra}")
    return found


def check_dataset(dataset: DatasetView) -> list[tuple[str, str]]:
    """Report the collection check on a dataset read from disk."""
    return [("extensions", message) for message in check_collection(dataset.collection_json)]
