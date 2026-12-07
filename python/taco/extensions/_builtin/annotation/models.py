from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Annotated, Any, ClassVar, Literal

import pyarrow as pa
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_serializer, model_validator

from ....contract.types import parse_type

if TYPE_CHECKING:  # pragma: no cover - typing only
    from ....contract.contract import Contract

Kind = Literal["box", "oriented-box", "point", "polygon"]
Format = Literal["xyxy", "xywh", "cxcywh", "cxcywha", "xyxyxyxy", "xy"]
# The formats each kind of geometry may use.
FORMATS: dict[str, tuple[str, ...]] = {
    "box": ("xyxy", "xywh", "cxcywh"),
    "oriented-box": ("cxcywha", "xyxyxyxy"),
    "point": ("xy",),
    "polygon": ("xy",),
}

_Text = Annotated[str, StringConstraints(pattern=r"\S")]
_Field = Annotated[str, StringConstraints(pattern=r"^[^:]+:[^:]+$")]


class Angle(BaseModel):
    """How the angle of a ``cxcywha`` box is written, as the dataset released it.

    ``range`` is ``[low, high)``, such as ``[-90, 90)`` for the ``le90`` convention.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    unit: Literal["degrees", "radians"]
    direction: Literal["clockwise", "counterclockwise"]
    range: Annotated[tuple[float, float], Field(description="Lowest and highest angle, [low, high)")] | None = None
    convention: _Text | None = None

    @model_validator(mode="after")
    def _ordered(self) -> Angle:
        if self.range is not None and not self.range[0] < self.range[1]:
            raise ValueError("an angle range must go from low to high")
        return self

    @model_serializer(mode="plain")
    def _serialized(self) -> dict[str, Any]:
        values = {
            "unit": self.unit,
            "direction": self.direction,
            "range": None if self.range is None else list(self.range),
            "convention": self.convention,
        }
        return {key: value for key, value in values.items() if value is not None}


class Geometry(BaseModel):
    """What one metadata column of geometries holds and the file whose pixels they refer to."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    type: Kind
    format: Format
    coordinates: Literal["pixel", "normalized"]
    file: _Text
    angle: Angle | None = None
    classes: _Field | None = None

    @model_validator(mode="after")
    def _consistent(self) -> Geometry:
        if self.format not in FORMATS[self.type]:
            raise ValueError(f"a {self.type} is written as one of {list(FORMATS[self.type])}, not {self.format!r}")
        if (self.format == "cxcywha") != (self.angle is not None):
            raise ValueError("angle is required with cxcywha and only with it")
        return self

    @model_serializer(mode="plain")
    def _serialized(self) -> dict[str, Any]:
        values = {
            "type": self.type,
            "format": self.format,
            "coordinates": self.coordinates,
            "file": self.file,
            "angle": None if self.angle is None else self.angle.model_dump(),
            "classes": self.classes,
        }
        return {key: value for key, value in values.items() if value is not None}


def _shape(dtype: pa.DataType) -> tuple[int, pa.DataType]:
    """How many list levels wrap a type, and the type they wrap."""
    depth = 0
    while pa.types.is_list(dtype) or pa.types.is_large_list(dtype) or pa.types.is_fixed_size_list(dtype):
        dtype = dtype.value_type
        depth += 1
    return depth, dtype


def problems(columns: Mapping[str, Any], structure: Any, metadata: Mapping[str, Mapping[str, Any]]) -> list[str]:
    """Check annotated columns against the contract: files, column types and class columns."""
    found = []
    for name, geometry in columns.items():
        file = geometry.get("file")
        classes = geometry.get("classes")
        if isinstance(file, str) and file not in structure:
            found.append(f"annotation file {file!r} of {name!r} is not in taco:structure")
        levels = [level for level, fields in metadata.items() if name in fields]
        if not levels:
            found.append(f"annotation column {name!r} is not a metadata field")
        for level in levels:
            depth, leaf = _shape(parse_type(metadata[level][name].type))
            if depth not in (1, 2) or not (pa.types.is_integer(leaf) or pa.types.is_floating(leaf)):
                found.append(f"annotation column {name!r} must store a list of numbers, or a list of them, at {level}")
                continue
            if not isinstance(classes, str):
                continue
            if classes not in metadata[level]:
                found.append(f"annotation classes {classes!r} of {name!r} are not a field at {level}")
                continue
            # One geometry per row has one code; a list of geometries has a list of codes.
            codes, leaf = _shape(parse_type(metadata[level][classes].type))
            if codes != depth - 1 or not pa.types.is_integer(leaf):
                wanted = "an integer" if depth == 1 else "a list of integers"
                found.append(f"annotation classes {classes!r} of {name!r} must store {wanted} at {level}")
    return found


class Annotation(BaseModel):
    """The geometry columns of a dataset: their kind, layout, coordinates, file and class codes."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    __taco_scopes__: ClassVar[frozenset[str]] = frozenset({"collection"})
    __taco_namespace__: ClassVar[str | None] = "annotation"

    columns: Annotated[dict[_Field, Geometry], Field(min_length=1)]

    def __taco_check_contract__(self, contract: Contract) -> None:
        found = problems(
            {name: geometry.model_dump() for name, geometry in self.columns.items()},
            contract.structure,
            contract.metadata,
        )
        if found:
            raise ValueError("; ".join(found))

    @model_serializer(mode="plain")
    def _serialized(self) -> dict[str, Any]:
        return {"columns": {name: geometry.model_dump() for name, geometry in self.columns.items()}}


__all__ = ["FORMATS", "Angle", "Annotation", "Format", "Geometry", "Kind", "problems"]
