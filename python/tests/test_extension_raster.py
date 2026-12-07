from __future__ import annotations

import json
import math
import re
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

import taco
from taco.errors import CollectionError
from taco.extensions.collection.instrument import Instrument
from taco.extensions.collection.raster import Raster

S2 = {
    "scale": 0.0001,
    "offset": -0.1,
    "nodata": 0,
    "calibration": "surface-reflectance",
    "processing_level": "L2A",
    "gsd": 10,
    "bands": {"1": {"gsd": 20}},
}
DEM = {"variable": "elevation", "unit": "m", "nodata": -32768, "gsd": 30}


def collection(structure: list[str] | None = None, **groups: Any) -> taco.Collection:
    return taco.Collection(
        contract=taco.Contract(structure=structure or ["s2.tif", "dem.tif", "mask.tif"]),
        id="raster",
        description="Raster",
        licenses=["MIT"],
        providers=["me"],
        **groups,
    )


def write(tmp_path: Path, value: taco.Collection) -> Path:
    path = tmp_path / "dataset"
    with taco.open_writer(value, path) as writer:
        writer.add(taco.Sample(id="a", assets=[taco.Asset(b"x", path=name) for name in value.contract.structure]))
        writer.run()
    return path


def stored(path: Path) -> Any:
    return json.loads((path / "COLLECTION.json").read_text())["raster:files"]


def test_files_and_bands_are_stored_as_given(tmp_path: Path) -> None:
    path = write(tmp_path, collection(raster=Raster(files={"s2.tif": S2, "dem.tif": DEM})))
    assert stored(path) == {"s2.tif": S2, "dem.tif": DEM}
    assert isinstance(stored(path)["dem.tif"]["nodata"], int)
    assert taco.validate(path).ok
    loaded = taco.open_dataset(path).collection
    assert loaded.extensions == ("https://asterisk.coop/taco/spec/extensions/raster/v1.0.0/schema.json",)
    assert Raster(**loaded.metadata["raster"]) == Raster(files={"s2.tif": S2, "dem.tif": DEM})


def test_bands_use_instrument_names(tmp_path: Path) -> None:
    instrument = Instrument(files={"s2.tif": {"instruments": ["MSI_S2A"], "bands": ["B4", "B11"]}})
    raster = Raster(files={"s2.tif": {**S2, "bands": {"B11": {"gsd": 20}}}})
    path = write(tmp_path, collection(instrument=instrument, raster=raster))
    assert taco.validate(path).ok


@pytest.mark.parametrize(
    ("value", "stored_value"), [(math.nan, "nan"), (math.inf, "inf"), (-math.inf, "-inf"), ("nan", "nan")]
)
def test_special_nodata_is_a_string(value: float | str, stored_value: str) -> None:
    assert Raster(files={"a.tif": {"nodata": value}}).model_dump() == {"files": {"a.tif": {"nodata": stored_value}}}


@pytest.mark.parametrize(
    ("files", "message"),
    [
        ({}, "at least 1 item"),
        ({"s2.tif": {}}, "needs at least one value or band"),
        ({"s2.tif": {"bands": {}}}, "at least 1 item"),
        ({"s2.tif": {"bands": {"0": {}}}}, "needs at least one value"),
        ({"s2.tif": {"calibration": "reflectance"}}, "Input should be"),
        ({"s2.tif": {"gsd": 0}}, "greater than 0"),
        ({"s2.tif": {"scale": math.inf}}, "finite number"),
        ({"s2.tif": {"nodata": "none"}}, "nodata"),
        ({"s2.tif": {"unit": " "}}, "String should match pattern"),
        ({"s2.tif": {"bands": {"0": {"bands": {}}}}}, "Extra inputs"),
        ({"s2.tif": {"wavelength": 665}}, "Extra inputs"),
    ],
)
def test_invalid_files_fail_when_described(files: dict[str, Any], message: str) -> None:
    with pytest.raises(ValidationError, match=re.escape(message)):
        Raster(files=files)


def test_files_must_be_in_the_structure() -> None:
    with pytest.raises(CollectionError, match=r"not in taco:structure \['s3.tif'\]"):
        collection(raster=Raster(files={"s3.tif": DEM}))


def test_validate_checks_files_and_band_keys(tmp_path: Path) -> None:
    instrument = Instrument(files={"s2.tif": {"instruments": ["MSI_S2A"], "bands": ["B4"]}})
    path = write(tmp_path, collection(instrument=instrument, raster=Raster(files={"s2.tif": DEM, "dem.tif": DEM})))
    file = path / "COLLECTION.json"
    document = json.loads(file.read_text())
    document["raster:files"]["gone.tif"] = DEM
    document["raster:files"]["s2.tif"]["bands"] = {"B8": {"gsd": 10}}
    document["raster:files"]["dem.tif"]["bands"] = {"elevation": {"gsd": 10}}
    file.write_text(json.dumps(document))
    messages = [issue.message for issue in taco.validate(path).errors if issue.code == "extensions"]
    assert any("raster files are not in taco:structure ['gone.tif']" in message for message in messages)
    assert any(
        "raster bands ['B8'] of 's2.tif' are not in its instrument:files bands" in message for message in messages
    )
    assert any("raster bands ['elevation'] of 'dem.tif' must be zero-based indices" in message for message in messages)


@pytest.mark.parametrize("value", ["bad", [], 3, {"bands": "x"}, {"nodata": "none"}])
def test_validate_handles_malformed_files(tmp_path: Path, value: Any) -> None:
    path = write(tmp_path, collection(raster=Raster(files={"dem.tif": DEM})))
    file = path / "COLLECTION.json"
    document = json.loads(file.read_text())
    document["raster:files"]["dem.tif"] = value
    file.write_text(json.dumps(document))
    assert any(issue.code == "extensions" for issue in taco.validate(path).errors)


def test_the_group_survives_an_export(tmp_path: Path) -> None:
    path = write(tmp_path, collection(raster=Raster(files={"s2.tif": S2})))
    exported = tmp_path / "subset"
    taco.export(path, exported, sql="SELECT * FROM samples")
    assert stored(exported) == stored(path)
    assert taco.validate(exported).ok
