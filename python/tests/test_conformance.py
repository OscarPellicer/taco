from __future__ import annotations

import json
from pathlib import Path, PurePosixPath
from typing import Any

import pytest

import taco
from taco.errors import ContractError

# Shared with the C++ core and the JavaScript reader, which run the same cases.
STRUCTURE = Path(__file__).resolve().parents[2] / "tests" / "conformance" / "structure.json"
CASES = json.loads(STRUCTURE.read_text(encoding="utf-8"))["cases"]


def _levels(structure: list[str]) -> dict[str, dict[str, Any]]:
    # from_dict needs every level, and the core has already given 3.0.0 levels their 4.0.0 names.
    folders = {
        "/".join(PurePosixPath(path).parts[:depth]) for path in structure for depth in range(1, path.count("/") + 1)
    }
    return {"samples": {}, "sample": {}, **{f"sample/{folder}": {} for folder in folders}}


def _check(case: dict[str, Any]) -> None:
    structure = case["structure"]
    if case.get("version", "4.0.0") == "3.0.0":
        # Export reads a 3.0.0 contract through Collection.from_dict(upgraded=True), which calls this.
        taco.Contract.from_dict({"taco:structure": structure, "taco:metadata": _levels(structure)}, legacy=True)
    else:
        taco.Contract(structure=structure)


@pytest.mark.parametrize(
    "case",
    CASES,
    ids=[case["rule"] for case in CASES],
)
def test_structure_conformance(case: dict[str, Any]) -> None:
    if case["valid"]:
        _check(case)
    else:
        with pytest.raises(ContractError):
            _check(case)
