# Annotation Extension

- **Title:** Annotation
- **Identifier:** `https://asterisk.coop/taco/spec/extensions/annotation/v1.0.0/schema.json`
- **Namespace:** `annotation`
- **Scope:** Collection
- **Maturity:** Proposal
- **Owner:** Asterisk Labs

[JSON Schema](annotation/v1.0.0/schema.json) · [Example](annotation/examples/COLLECTION.json)

This extension says what a metadata column of geometries holds: boxes, oriented boxes, points or polygons, how their numbers are laid out, and the file whose pixels they refer to.

## Collection fields

| Field | Type | Description |
| --- | --- | --- |
| `annotation:columns` | object | For each geometry field, what it holds |

```json
"annotation:columns": {
  "objects:boxes": {
    "type": "box",
    "format": "xyxy",
    "coordinates": "pixel",
    "file": "image.png",
    "classes": "objects:category"
  },
  "objects:oriented": {
    "type": "oriented-box",
    "format": "cxcywha",
    "angle": {"unit": "degrees", "direction": "clockwise", "range": [-90, 90], "convention": "le90"},
    "coordinates": "pixel",
    "file": "image.png",
    "classes": "objects:category"
  }
}
```

| Key | Description |
| --- | --- |
| `type` | `box`, `oriented-box`, `point` or `polygon` |
| `format` | The order of the numbers, from the table below |
| `coordinates` | `pixel`, in pixels of `file`, or `normalized`, divided by its width and height so the image spans 0 to 1 |
| `file` | The structure declaration whose pixel grid the coordinates refer to |
| `angle` | How the angle of `cxcywha` is written; required with `cxcywha` and only with it |
| `classes` | Optional field holding the class code of each geometry |

| `type` | `format` | Numbers |
| --- | --- | --- |
| `box` | `xyxy` | left, top, right, bottom |
| `box` | `xywh` | left, top, width, height |
| `box` | `cxcywh` | centre x, centre y, width, height |
| `oriented-box` | `cxcywha` | centre x, centre y, width, height, angle |
| `oriented-box` | `xyxyxyxy` | the four corners in order around the box |
| `point` | `xy` | x, y |
| `polygon` | `xy` | x, y of each vertex in order, without repeating the first |

Every key of `annotation:columns` MUST be a field in `taco:metadata`, and `file` MUST be a declaration in `taco:structure`. x grows to the right and y downwards from the top-left corner of the top-left pixel of `file`. 
Rotated boxes come in several conventions, so `angle` declares the one the dataset was released with instead of imposing one. The angle is that of the box's width side from the x axis.

| Key | Description |
| --- | --- |
| `unit` | `degrees` or `radians` |
| `direction` | `clockwise` (from x towards y, as seen on screen) or `counterclockwise` |
| `range` | Optional `[low, high)` the angles fall in, such as `[-90, 90)` for `le90`, `[-45, 135)` for `le135` or `[0, 90)` for OpenCV's `minAreaRect` |
| `convention` | Optional name of the convention, such as `le90`, `le135` or `oc` |

A column MUST store a list of numbers, one geometry per row, or a list of such lists, several geometries per row. `classes`, when given, MUST be a field at the same levels that stores an integer for one geometry per row, or a list of integers matched by position for several. Its codes SHOULD be named in `labels:columns`. `taco.validate()` checks the fields and their types, not the stored numbers.

## Level fields

None.

## Writer

```python
from taco.extensions.collection.annotation import Annotation

taco.Collection(
    ...,
    annotation=Annotation(
        columns={
            "objects:boxes": {
                "type": "box",
                "format": "xyxy",
                "coordinates": "pixel",
                "file": "image.png",
                "classes": "objects:category",
            }
        }
    ),
)
```

The writer checks the columns, their types and `file` against the contract.
