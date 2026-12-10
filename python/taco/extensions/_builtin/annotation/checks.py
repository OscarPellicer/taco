"""Annotation validation."""

from __future__ import annotations

from typing import TYPE_CHECKING

from .models import problems

if TYPE_CHECKING:  # pragma: no cover - typing only
    from ....container.view import DatasetView


def check_dataset(dataset: DatasetView) -> list[tuple[str, str]]:
    """Check annotated columns against the contract."""
    columns = dataset.collection_json.get("annotation:columns")
    if not isinstance(columns, dict):
        return []
    # The schema reports entries of the wrong shape.
    columns = {name: value for name, value in columns.items() if isinstance(value, dict)}
    contract = dataset.contract
    return [("extensions", problem) for problem in problems(columns, contract.structure, contract.metadata)]
