from __future__ import annotations

import json
from collections.abc import Sequence

from ..contract.collection import Collection
from ..errors import ContainerError
from . import native


def _decode(text: str, source: str) -> dict[str, object]:
    data = json.loads(text)
    if not isinstance(data, dict):
        raise ContainerError(f"COLLECTION.json is not a JSON object: {source}")
    return data


def load_collection(dataset: native.NativeDataset) -> dict[str, object]:
    """Decode one dataset's COLLECTION.json."""
    return _decode(dataset.collection, dataset.source)


def merge_collections(opened: Sequence[native.NativeDataset]) -> Collection:
    """Decode the collection merged by the core."""
    return Collection.from_dict(_decode(native.collection(opened), opened[0].source))


__all__ = ["load_collection", "merge_collections"]
