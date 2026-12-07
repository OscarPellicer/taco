from __future__ import annotations

import math
from typing import TYPE_CHECKING, Annotated, Any, ClassVar, Literal, get_args

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator, model_serializer, model_validator

if TYPE_CHECKING:  # pragma: no cover - typing only
    from ....contract.contract import Contract

Calibration = Literal[
    "digital-number",
    "radiance",
    "toa-reflectance",
    "surface-reflectance",
    "backscatter-sigma0",
    "backscatter-gamma0",
    "brightness-temperature",
    "other",
]
CALIBRATIONS: tuple[str, ...] = get_args(Calibration)
# The values a band may hold, in the order they are written.
FIELDS = ("scale", "offset", "unit", "nodata", "calibration", "processing_level", "variable", "gsd")

_Text = Annotated[str, StringConstraints(pattern=r"\S")]
_Finite = Annotated[float, Field(allow_inf_nan=False)]


class Band(BaseModel):
    """How to read the values of one band.

    ``physical = stored * scale + offset``. ``nodata`` is a stored value, or
    ``"nan"``, ``"inf"`` or ``"-inf"``. ``gsd`` is in metres.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    scale: _Finite | None = None
    offset: _Finite | None = None
    unit: _Text | None = None
    nodata: Literal["nan", "inf", "-inf"] | int | _Finite | None = None
    calibration: Calibration | None = None
    processing_level: _Text | None = None
    variable: _Text | None = None
    gsd: Annotated[int | _Finite, Field(gt=0)] | None = None

    @field_validator("nodata", mode="before")
    @classmethod
    def _special(cls, value: Any) -> Any:
        # JSON has no NaN or infinity, so they are stored as strings, as in STAC.
        if isinstance(value, float) and not math.isfinite(value):
            return "nan" if math.isnan(value) else ("inf" if value > 0 else "-inf")
        return value

    @model_validator(mode="after")
    def _something(self) -> Band:
        if not self._values():
            raise ValueError("a raster band needs at least one value")
        return self

    def _values(self) -> dict[str, Any]:
        return {name: getattr(self, name) for name in FIELDS if getattr(self, name) is not None}

    @model_serializer(mode="plain")
    def _serialized(self) -> dict[str, Any]:
        return self._values()


class RasterFile(Band):
    """The values shared by every band of a file, and those of single bands.

    ``bands`` is keyed by the band names that ``instrument:files`` lists for the
    file or, without them, by zero-based band index. A band value replaces the
    file value.
    """

    bands: Annotated[dict[_Text, Band], Field(min_length=1)] | None = None

    @model_validator(mode="after")
    def _something(self) -> RasterFile:
        if not self._values() and self.bands is None:
            raise ValueError("a raster file needs at least one value or band")
        return self

    @model_serializer(mode="plain")
    def _serialized(self) -> dict[str, Any]:
        stored = self._values()
        if self.bands is not None:
            stored["bands"] = {name: band._values() for name, band in self.bands.items()}
        return stored


class Raster(BaseModel):
    """Scale, offset, unit, nodata, calibration, processing level, variable and GSD of each file."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    __taco_scopes__: ClassVar[frozenset[str]] = frozenset({"collection"})
    __taco_namespace__: ClassVar[str | None] = "raster"

    files: Annotated[dict[_Text, RasterFile], Field(min_length=1)]

    def __taco_check_contract__(self, contract: Contract) -> None:
        unknown = sorted(set(self.files) - set(contract.structure))
        if unknown:
            raise ValueError(f"raster files are not in taco:structure {unknown}")

    @model_serializer(mode="plain")
    def _serialized(self) -> dict[str, Any]:
        return {"files": {path: file.model_dump(mode="json") for path, file in self.files.items()}}


__all__ = ["CALIBRATIONS", "FIELDS", "Band", "Calibration", "Raster", "RasterFile"]
