from __future__ import annotations

import json
import os
import sys
import warnings
from collections.abc import Sequence
from pathlib import Path
from types import FrameType

from ..contract.collection import LEGACY_TACO_VERSION, TACO_VERSION, Collection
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


def merge_collections(opened: Sequence[native.NativeDataset], shown: str | None = None) -> Collection:
    """Decode the collection merged by the core, warning once for a TACO 3.0.0 source.

    ``shown`` is the source as the caller gave it; the core names a TACOCAT by its .tacocat directory.
    """
    collection = Collection.from_dict(_decode(native.collection(opened), opened[0].source), upgraded=True)
    if collection.version == LEGACY_TACO_VERSION:
        warn_legacy(shown or opened[0].source)
    return collection


_SHORT_ESCAPES = {"\\": "\\\\", "'": "\\'", "\n": "\\n", "\r": "\\r", "\t": "\\t"}


def _escaped(char: str) -> str:
    code = ord(char)
    if char in _SHORT_ESCAPES:
        return _SHORT_ESCAPES[char]
    if code < 0x20 or 0x7F <= code <= 0x9F:
        return f"\\x{code:02x}"
    # A lone surrogate, as os.fsdecode gives for a byte that is not UTF-8.
    if 0xD800 <= code <= 0xDFFF:
        return f"\\u{code:04x}"
    return char


def python_string(text: str) -> str:
    """Quote text as a Python string literal that evaluates back to it.

    The R, Julia and JavaScript readers quote the same way: backslash, quote,
    control characters and lone surrogates are escaped, everything else is kept.
    """
    return "'" + "".join(_escaped(char) for char in text) + "'"


def warn_legacy(source: str) -> None:
    # Point at the caller's code, however deep inside taco the dataset was opened.
    package = str(Path(__file__).resolve().parent.parent) + os.sep
    level = 2
    frame: FrameType | None = sys._getframe(1)
    while frame is not None and str(Path(frame.f_code.co_filename).resolve()).startswith(package):
        level, frame = level + 1, frame.f_back
    warnings.warn(
        f"{source} is a TACO {LEGACY_TACO_VERSION} dataset, which taco reads only until version 1.0.0. "
        f"Convert it to TACO {TACO_VERSION} in Python with "
        f"taco.export({python_string(source)}, output, sql='SELECT * FROM samples').",
        FutureWarning,
        stacklevel=level,
    )


__all__ = ["load_collection", "merge_collections", "warn_legacy"]
