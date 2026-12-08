from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Annotated, Any

import pyarrow as pa
import pytest
from pydantic import BaseModel, ValidationError

import taco
from taco.errors import CollectionError
from taco.extensions.collection.annotation import Annotation


class Objects(BaseModel):
    boxes: Annotated[list[list[float]], pa.list_(pa.list_(pa.float32(), 4))]
    category: Annotated[list[int], pa.list_(pa.uint8())]
    center: Annotated[list[float], pa.list_(pa.float32(), 2)]
    kind: Annotated[int, pa.uint8()]
    name: str


BOXES = {"type": "box", "format": "xyxy", "coordinates": "pixel", "file": "image.png", "classes": "objects:category"}
CENTER = {"type": "point", "format": "xy", "coordinates": "normalized", "file": "image.png", "classes": "objects:kind"}
ROW = Objects(boxes=[[10, 20, 64, 80], [0, 0, 5, 5]], category=[3, 1], center=[0.5, 0.5], kind=2, name="a")


def collection(columns: dict[str, Any]) -> taco.Collection:
    return taco.Collection(
        contract=taco.Contract(structure=["image.png"], metadata=[taco.Level("samples", objects=Objects)]),
        id="annotation",
        description="Annotation",
        licenses=["MIT"],
        providers=["me"],
        annotation=Annotation(columns=columns),
    )


def write(tmp_path: Path, value: taco.Collection) -> Path:
    path = tmp_path / "dataset"
    with taco.open_writer(value, path) as writer:
        writer.add(
            taco.Sample(id="a", assets=[taco.Asset(b"x", path="image.png")], metadata=taco.Metadata(objects=ROW))
        )
        writer.run()
    return path


def test_columns_are_stored_and_read_back(tmp_path: Path) -> None:
    columns = {"objects:boxes": BOXES, "objects:center": CENTER}
    path = write(tmp_path, collection(columns))
    assert json.loads((path / "COLLECTION.json").read_text())["annotation:columns"] == columns
    assert taco.validate(path).ok
    loaded = taco.open_dataset(path).collection
    assert loaded.extensions == ("https://asterisk.coop/taco/spec/extensions/annotation/v1.0.0/schema.json",)
    assert Annotation(**loaded.metadata["annotation"]) == Annotation(columns=columns)


LE90 = {"unit": "degrees", "direction": "clockwise", "range": [-90, 90], "convention": "le90"}


def test_an_oriented_box_declares_its_angle() -> None:
    oriented = {"type": "oriented-box", "format": "cxcywha", "coordinates": "pixel", "file": "image.png"}
    with pytest.raises(ValidationError, match="angle is required with cxcywha"):
        Annotation(columns={"objects:boxes": oriented})
    stored = Annotation(columns={"objects:boxes": {**oriented, "angle": LE90}}).model_dump()
    assert stored["columns"]["objects:boxes"]["angle"] == LE90
    radians = {"unit": "radians", "direction": "counterclockwise"}
    stored = Annotation(columns={"objects:boxes": {**oriented, "angle": radians}}).model_dump()
    assert stored["columns"]["objects:boxes"]["angle"] == radians


@pytest.mark.parametrize(
    ("angle", "message"),
    [
        ({"unit": "degrees"}, "Field required"),
        ({"unit": "turns", "direction": "clockwise"}, "Input should be"),
        ({**LE90, "range": [90, -90]}, "an angle range must go from low to high"),
        ({**LE90, "origin": "x"}, "Extra inputs"),
    ],
)
def test_invalid_angles_fail_when_described(angle: dict[str, Any], message: str) -> None:
    oriented = {"type": "oriented-box", "format": "cxcywha", "coordinates": "pixel", "file": "image.png"}
    with pytest.raises(ValidationError, match=re.escape(message)):
        Annotation(columns={"objects:boxes": {**oriented, "angle": angle}})


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"format": "xy"}, "a box is written as one of ['xyxy', 'xywh', 'cxcywh'], not 'xy'"),
        ({"angle": {"unit": "degrees", "direction": "clockwise"}}, "angle is required with cxcywha and only with it"),
        ({"type": "mask"}, "Input should be"),
        ({"coordinates": "normalised"}, "Input should be"),
        ({"classes": "category"}, "String should match pattern"),
        ({"file": " "}, "String should match pattern"),
        ({"crs": "EPSG:4326"}, "Extra inputs"),
    ],
)
def test_invalid_geometries_fail_when_described(change: dict[str, Any], message: str) -> None:
    with pytest.raises(ValidationError, match=re.escape(message)):
        Annotation(columns={"objects:boxes": {**BOXES, **change}})


@pytest.mark.parametrize(
    ("columns", "message"),
    [
        ({"objects:gone": BOXES}, "annotation column 'objects:gone' is not a metadata field"),
        ({"objects:boxes": {**BOXES, "file": "mask.png"}}, "annotation file 'mask.png' of 'objects:boxes'"),
        ({"objects:name": BOXES}, "annotation column 'objects:name' must store a list of numbers"),
        ({"objects:boxes": {**BOXES, "classes": "objects:other"}}, "annotation classes 'objects:other'"),
        ({"objects:boxes": {**BOXES, "classes": "objects:kind"}}, "must store a list of integers"),
        ({"objects:center": {**CENTER, "classes": "objects:category"}}, "must store an integer"),
    ],
)
def test_columns_are_checked_against_the_contract(columns: dict[str, Any], message: str) -> None:
    with pytest.raises(CollectionError, match=re.escape(message)):
        collection(columns)


def test_validate_checks_the_stored_columns(tmp_path: Path) -> None:
    path = write(tmp_path, collection({"objects:boxes": BOXES}))
    file = path / "COLLECTION.json"
    document = json.loads(file.read_text())
    document["annotation:columns"]["objects:boxes"]["file"] = "mask.png"
    document["annotation:columns"]["objects:name"] = BOXES
    file.write_text(json.dumps(document))
    messages = [issue.message for issue in taco.validate(path).errors if issue.code == "extensions"]
    assert any("annotation file 'mask.png' of 'objects:boxes' is not in taco:structure" in m for m in messages)
    assert any("annotation column 'objects:name' must store a list of numbers" in m for m in messages)


@pytest.mark.parametrize("value", ["bad", [], {"type": "box"}, {**BOXES, "format": "xy"}])
def test_validate_handles_malformed_geometries(tmp_path: Path, value: Any) -> None:
    path = write(tmp_path, collection({"objects:boxes": BOXES}))
    file = path / "COLLECTION.json"
    document = json.loads(file.read_text())
    document["annotation:columns"]["objects:boxes"] = value
    file.write_text(json.dumps(document))
    assert any(issue.code == "extensions" for issue in taco.validate(path).errors)
