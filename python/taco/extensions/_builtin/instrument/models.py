from __future__ import annotations

import json
from functools import cache
from importlib.resources import files
from typing import TYPE_CHECKING, Annotated, Any, ClassVar, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator, model_serializer, model_validator

if TYPE_CHECKING:  # pragma: no cover - typing only
    from ....contract.contract import Contract

_RECORD_FIELDS = ("name", "acronym", "type", "platform", "operator")
_Name = Annotated[str, StringConstraints(min_length=1, pattern=r"\S")]
_Polarization = Literal["HH", "HV", "VH", "VV", "RH", "RV", "LH", "LV"]


@cache
def _catalogue() -> dict[str, Any]:
    """Load the vendored AEOI catalogue."""
    text = files("taco.extensions._builtin.instrument").joinpath("aeoi", "catalogue.json").read_text(encoding="utf-8")
    loaded: dict[str, Any] = json.loads(text)
    return loaded


def _catalogue_pointer() -> dict[str, str]:
    data = _catalogue()
    return {"name": data["name"], "version": data["version"], "link": data["link"]}


def _radar_bands(radar: dict[str, Any]) -> dict[str, Any]:
    """One band per polarization, named after the frequency when there are several."""
    frequencies = radar.get("frequencies") or {}
    bands = {}
    for key, frequency in frequencies.items():
        fields = {name: value for name, value in frequency.items() if name != "polarizations"}
        for polarization in frequency.get("polarizations") or []:
            name = polarization if len(frequencies) == 1 else f"{key}_{polarization}"
            bands[name] = {"polarization": polarization, **fields}
    return bands


def _aeoi_record(identifier: str) -> dict[str, Any]:
    entry = _catalogue()["instruments"][identifier]
    record = {name: entry[name] for name in _RECORD_FIELDS if name in entry}
    extensions = entry.get("extensions", {})
    spectral = extensions.get("spectral", {}).get("bands") or {}
    radar = _radar_bands(extensions.get("radar") or {})
    record["bands"] = {**spectral, **radar}
    return record


class _BandRecord(BaseModel):
    """A spectral band, or a radar channel at one polarization."""

    model_config = ConfigDict(extra="allow", frozen=True)

    center_wavelength: float | None = Field(default=None, gt=0, description="Center wavelength in nm")
    bandwidth: float | None = Field(default=None, gt=0, description="Bandwidth: nm for a spectral band, MHz for radar")
    center_frequency: float | None = Field(default=None, gt=0, description="Center frequency in GHz")
    polarization: _Polarization | None = None

    @model_validator(mode="after")
    def _kind(self) -> _BandRecord:
        spectral = self.center_wavelength is not None and self.bandwidth is not None
        radar = self.center_frequency is not None and self.polarization is not None
        if not spectral and not radar:
            raise ValueError("a band needs center_wavelength and bandwidth, or center_frequency and polarization")
        return self

    @model_serializer(mode="wrap")
    def _present(self, handler: Any) -> dict[str, Any]:
        optional = ("center_wavelength", "bandwidth", "center_frequency", "polarization")
        return {name: value for name, value in handler(self).items() if name not in optional or value is not None}


class _InstrumentRecord(BaseModel):
    """An instrument missing from AEOI."""

    model_config = ConfigDict(extra="allow", frozen=True)

    name: _Name
    type: _Name
    bands: dict[_Name, _BandRecord] = Field(min_length=1)


class _FileRecord(BaseModel):
    """Bands that any of the listed instruments can provide, in file order."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    instruments: list[_Name] = Field(min_length=1)
    bands: list[_Name] = Field(min_length=1)

    @field_validator("instruments", "bands")
    @classmethod
    def _distinct(cls, values: list[str]) -> list[str]:
        if len(set(values)) != len(values):
            raise ValueError("must not repeat a name")
        return values


def _parts(file: _FileRecord | list[_FileRecord]) -> list[_FileRecord]:
    return file if isinstance(file, list) else [file]


class Instrument(BaseModel):
    """Instruments and bands used by each structure entry.

    An entry is one record, or a list of records read in order for a file that
    stacks bands from instruments with different band sets.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    __taco_scopes__: ClassVar[frozenset[str]] = frozenset({"collection"})
    __taco_namespace__: ClassVar[str | None] = "instrument"

    files: dict[_Name, _FileRecord | Annotated[list[_FileRecord], Field(min_length=2)]] = Field(min_length=1)
    instruments: dict[_Name, _InstrumentRecord] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _known(self) -> Instrument:
        known = _catalogue()["instruments"]
        version = _catalogue()["version"]
        clashes = sorted(set(self.instruments) & set(known))
        if clashes:
            raise ValueError(f"AEOI {version} already includes {clashes}")
        for path, file in self.files.items():
            for part in _parts(file):
                for identifier in part.instruments:
                    if identifier in self.instruments:
                        bands = set(self.instruments[identifier].bands)
                    elif identifier in known:
                        bands = set(_aeoi_record(identifier)["bands"])
                        if not bands:
                            raise ValueError(f"{identifier!r} used by {path!r} has no bands in AEOI {version}")
                    else:
                        raise ValueError(
                            f"{identifier!r} used by {path!r} is not in AEOI {version}. Add it to instruments"
                        )
                    missing = [band for band in part.bands if band not in bands]
                    if missing:
                        raise ValueError(f"{path!r} lists bands {missing} that {identifier!r} does not have")
        return self

    def __taco_check_contract__(self, contract: Contract) -> None:
        unknown = sorted(set(self.files) - set(contract.structure))
        if unknown:
            raise ValueError(f"instrument files are not in taco:structure {unknown}")

    @model_serializer(mode="plain")
    def _resolved(self) -> dict[str, Any]:
        used: dict[str, set[str]] = {}
        for file in self.files.values():
            for part in _parts(file):
                for identifier in part.instruments:
                    used.setdefault(identifier, set()).update(part.bands)
        records = {}
        for identifier in sorted(used):
            if identifier in self.instruments:
                record = self.instruments[identifier].model_dump(mode="json")
            else:
                record = _aeoi_record(identifier)
            record["bands"] = {name: value for name, value in record["bands"].items() if name in used[identifier]}
            records[identifier] = record
        return {
            "files": {
                path: [part.model_dump(mode="json") for part in file]
                if isinstance(file, list)
                else file.model_dump(mode="json")
                for path, file in self.files.items()
            },
            "instruments": records,
            "catalogue": _catalogue_pointer(),
        }


__all__ = ["Instrument"]
