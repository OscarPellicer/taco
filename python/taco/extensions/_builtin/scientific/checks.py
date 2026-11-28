"""Scientific validation."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

from .models import DOI, repeated_dois

# The schema's DOI pattern. Python's jsonschema matches it with re.search, where $
# also matches before a final newline, so "10.1234/x\n" passes the schema.
_SCHEMA_DOI = re.compile(r"^10\.[0-9]{4,9}(\.[0-9]+)*/\S+$")

if TYPE_CHECKING:  # pragma: no cover - typing only
    from ....container.view import DatasetView


def check_dataset(dataset: DatasetView) -> list[tuple[str, str]]:
    """Check DOI uniqueness and the DOI syntax that JSON Schema does not enforce."""
    document = dataset.collection_json
    doi = document.get("scientific:doi")
    publications = document.get("scientific:publications")
    # The schema reports values of the wrong shape.
    if doi is not None and not isinstance(doi, str):
        return []
    if publications is None:
        publications = []
    if not isinstance(publications, list) or not all(isinstance(entry, dict) for entry in publications):
        return []
    dois = [entry.get("doi") for entry in publications]
    if not all(value is None or isinstance(value, str) for value in dois):
        return []
    missed = dict.fromkeys(
        value for value in [doi, *dois] if value is not None and _SCHEMA_DOI.search(value) and not DOI.fullmatch(value)
    )
    issues = [("extensions", f"DOI {value!r} must look like 10.1234/suffix") for value in missed]
    repeated = repeated_dois(doi, dois)
    if repeated:
        issues.append(("extensions", f"scientific must not repeat a DOI {repeated}"))
    return issues
