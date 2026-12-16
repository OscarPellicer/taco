"""Annotation validation."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import pyarrow as pa
import pyarrow.compute as pc

from ....contract.extension_registry import BUILTINS
from ....contract.naming import RELATIVE_PATH
from ....contract.structure import parse_leaf
from .models import problems, sequence_level

if TYPE_CHECKING:  # pragma: no cover - typing only
    from ....container.view import DatasetView

# Annotation 1.0.0 does not support sequence references.
_FIXED_ONLY = BUILTINS["annotation"].identifier_for("1.0.0")


def _stray_geometries(dataset: DatasetView, name: str, file: str) -> list[tuple[str, str]]:
    """Report geometries on rows outside the declared sequence."""
    level = sequence_level(file)
    table = dataset.tables.get(level)
    # Contract and schema checks report missing columns.
    if table is None or name not in table.column_names or RELATIVE_PATH not in table.column_names:
        return []
    column = table.column(name)
    if not (
        pa.types.is_list(column.type) or pa.types.is_large_list(column.type) or pa.types.is_fixed_size_list(column.type)
    ):
        return []
    leaf = parse_leaf(file)
    paths = table.column(RELATIVE_PATH).to_pylist()
    lengths = pc.list_value_length(column).to_pylist()
    stray = [
        path
        for path, length in zip(paths, lengths, strict=True)
        if length and isinstance(path, str) and leaf.match_index(path.rsplit("/", 1)[-1]) is None
    ]
    if not stray:
        return []
    return [("extensions", f"{level}: {name} has geometries on {stray[0]!r}, outside {file!r}")]


def check_dataset(dataset: DatasetView) -> list[tuple[str, str]]:
    """Check annotation contracts and sequence rows."""
    document = dataset.collection_json
    columns = document.get("annotation:columns")
    if not isinstance(columns, dict):
        return []
    # The schema reports entries of the wrong shape.
    columns = {name: value for name, value in columns.items() if isinstance(value, dict)}
    contract = dataset.contract
    issues = [("extensions", problem) for problem in problems(columns, contract.structure, contract.metadata)]
    declared: Any = document.get("taco:extensions")
    old = isinstance(declared, list) and _FIXED_ONLY in declared
    for name, geometry in columns.items():
        file = geometry.get("file")
        if not isinstance(file, str) or "*" not in file or file not in contract.structure:
            continue
        if old:
            issues.append(
                ("extensions", f"annotation column {name!r} names the sequence {file!r}, which needs Annotation 1.1.0")
            )
        else:
            issues += _stray_geometries(dataset, name, file)
    return issues
