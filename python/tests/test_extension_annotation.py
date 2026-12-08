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
    # A null box could not be read back from Parquet, so every box is required.
    boxes: Annotated[list[list[float]], pa.list_(pa.field("item", pa.list_(pa.float32(), 4), nullable=False))]
    category: Annotated[list[int], pa.list_(pa.uint8())]
    center: Annotated[list[float], pa.list_(pa.float32(), 2)]
    kind: Annotated[int, pa.uint8()]
    name: str


BOXES = {"format": "xyxy", "coordinates": "pixel", "file": "image.png", "classes": "objects:category"}
CENTER = {"format": "xy", "coordinates": "normalized", "file": "image.png", "classes": "objects:kind"}
ROW = Objects(boxes=[[10, 20, 64, 80], [0, 0, 5, 5]], category=[3, 1], center=[0.5, 0.5], kind=2, name="a")


def collection(columns: dict[str, Any], structure: tuple[str, ...] = ("image.png",)) -> taco.Collection:
    return taco.Collection(
        contract=taco.Contract(structure=list(structure), metadata=[taco.Level("samples", objects=Objects)]),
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
    oriented = {"format": "cxcywha", "coordinates": "pixel", "file": "image.png"}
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
    oriented = {"format": "cxcywha", "coordinates": "pixel", "file": "image.png"}
    with pytest.raises(ValidationError, match=re.escape(message)):
        Annotation(columns={"objects:boxes": {**oriented, "angle": angle}})


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"format": "xyxy4"}, "Input should be"),
        ({"angle": {"unit": "degrees", "direction": "clockwise"}}, "angle is required with cxcywha and only with it"),
        ({"type": "box"}, "Extra inputs"),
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
        # A fixed-size list holds exactly the numbers of its format.
        (
            {"objects:boxes": {**BOXES, "format": "cxcywha", "angle": LE90}},
            "holds 4 numbers per geometry, cxcywha has 5",
        ),
        ({"objects:center": {**CENTER, "format": "xyxy"}}, "holds 2 numbers per geometry, xyxy has 4"),
        ({"objects:center": {**CENTER, "format": "polygon"}}, "holds 2 numbers per geometry, polygon has an even"),
    ],
)
def test_columns_are_checked_against_the_contract(columns: dict[str, Any], message: str) -> None:
    with pytest.raises(CollectionError, match=re.escape(message)):
        collection(columns)


def test_file_is_not_a_sequence() -> None:
    columns = {"objects:boxes": {**BOXES, "file": "frame*[1,3].png"}}
    with pytest.raises(CollectionError, match=re.escape("'frame*[1,3].png' of 'objects:boxes' must be a fixed file")):
        collection(columns, ("image.png", "frame*[1,3].png"))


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


@pytest.mark.parametrize("span", [[90, -90], [90, 90]])
def test_validate_checks_the_angle_range(tmp_path: Path, span: list[int]) -> None:
    path = write(tmp_path, collection({"objects:boxes": BOXES}))
    file = path / "COLLECTION.json"
    document = json.loads(file.read_text())
    document["annotation:columns"]["objects:boxes"]["angle"] = {**LE90, "range": span}
    file.write_text(json.dumps(document))
    messages = [issue.message for issue in taco.validate(path).errors if issue.code == "extensions"]
    assert any("annotation angle range of 'objects:boxes' must go from low to high" in m for m in messages)


@pytest.mark.parametrize(
    "value",
    [
        "bad",
        [],
        {"format": "xyxy"},
        {**BOXES, "format": "xyxy4"},
        {**BOXES, "angle": "le90"},
        {**BOXES, "angle": {**LE90, "range": ["a", "b"]}},
        {**BOXES, "angle": {**LE90, "range": [True, False]}},
    ],
)
def test_validate_handles_malformed_geometries(tmp_path: Path, value: Any) -> None:
    path = write(tmp_path, collection({"objects:boxes": BOXES}))
    file = path / "COLLECTION.json"
    document = json.loads(file.read_text())
    document["annotation:columns"]["objects:boxes"] = value
    file.write_text(json.dumps(document))
    assert any(issue.code == "extensions" for issue in taco.validate(path).errors)


class Shapes(BaseModel):
    outline: Annotated[list[float], pa.list_(pa.float32())]
    triangle: Annotated[list[float], pa.list_(pa.float32(), 6)]
    pentagon: Annotated[list[float], pa.list_(pa.float32(), 7)]
    quads: Annotated[list[list[float]], pa.list_(pa.field("item", pa.list_(pa.float32(), 8), nullable=False))]


def shapes(columns: dict[str, Any]) -> taco.Collection:
    return taco.Collection(
        contract=taco.Contract(structure=["image.png"], metadata=[taco.Level("samples", shapes=Shapes)]),
        id="annotation",
        description="Annotation",
        licenses=["MIT"],
        providers=["me"],
        annotation=Annotation(columns=columns),
    )


def test_polygons_and_corners_have_their_own_formats() -> None:
    polygon = {"format": "polygon", "coordinates": "pixel", "file": "image.png"}
    corners = {"format": "xyxyxyxy", "coordinates": "normalized", "file": "image.png"}
    # A polygon of any length, or a fixed one of three vertices.
    shapes({"shapes:outline": polygon, "shapes:triangle": polygon, "shapes:quads": corners})
    with pytest.raises(CollectionError, match=re.escape("holds 7 numbers per geometry, polygon has an even number")):
        shapes({"shapes:pentagon": polygon})
    with pytest.raises(CollectionError, match=re.escape("holds 8 numbers per geometry, xy has 2")):
        shapes({"shapes:quads": {**corners, "format": "xy"}})
