# Annotation Extension

- **Title:** Annotation
- **Identifier:** `https://asterisk.coop/taco/spec/extensions/annotation/v1.0.0/schema.json`
- **Namespace:** `annotation`
- **Scope:** Collection
- **Maturity:** Proposal
- **Owner:** Asterisk Labs

[JSON Schema](annotation/v1.0.0/schema.json) · [Example](annotation/examples/COLLECTION.json)

This extension says what a metadata column of geometries holds: boxes, rotated boxes, points or polygons, how their numbers are laid out, and the file whose pixels they refer to.

## Collection fields

| Field | Type | Description |
| --- | --- | --- |
| `annotation:columns` | object | For each geometry field, what it holds |

```json
"annotation:columns": {
  "objects:boxes": {
    "format": "xyxy",
    "coordinates": "pixel",
    "file": "image.png",
    "classes": "objects:category"
  },
  "objects:oriented": {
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
| `format` | What the geometry is and the order of its numbers, from the table below |
| `coordinates` | `pixel`, in pixels of `file`, or `normalized`, divided by its width and height so the image spans 0 to 1 |
| `file` | The fixed file in `taco:structure` whose pixel grid the coordinates refer to |
| `angle` | How the angle of `cxcywha` is written; required with `cxcywha` and only with it |
| `classes` | Optional field holding the class code of each geometry |

| `format` | Geometry | Numbers |
| --- | --- | --- |
| `xyxy` | Box | left, top, right, bottom |
| `xywh` | Box | left, top, width, height |
| `cxcywh` | Box | centre x, centre y, width, height |
| `cxcywha` | Rotated box | centre x, centre y, width, height, angle |
| `xyxyxyxy` | Rotated box | x, y of the four corners, clockwise |
| `xy` | Point | x, y |
| `polygon` | Polygon | x, y of each vertex, clockwise, at least three, without repeating the first |

Every key of `annotation:columns` MUST be a field in `taco:metadata`, and `file` MUST be a fixed file in `taco:structure`, not a variable sequence, whose files need not share one grid.

x grows to the right and y downwards from the top-left corner of the top-left pixel of `file`, so coordinates fall on pixel edges, not centres. A box over the first ten pixels of a row has left 0 and right 10, and width 10. Clockwise is as seen on screen. A dataset released with inclusive or one-based corners, as Pascal VOC is, MUST be converted before it is written; taco does not convert it. A polygon is one ring without holes; a shape with holes or several parts is not described by this version.

Rotated boxes come in several conventions, so `angle` declares the one the dataset was released with instead of imposing one. The angle is that of the box's width side from the x axis.

| Key | Description |
| --- | --- |
| `unit` | `degrees` or `radians` |
| `direction` | `clockwise` (from x towards y, as seen on screen) or `counterclockwise` |
| `range` | Optional `[low, high)` the angles fall in, low below high, such as `[-90, 90)` for `le90`, `[-45, 135)` for `le135` or `[0, 90)` for OpenCV's `minAreaRect` |
| `convention` | Optional name of the convention, such as `le90`, `le135` or `oc` |

A column MUST store a list of numbers, one geometry per row, or a list of such lists, several geometries per row. When that list has a fixed size, it MUST be the number of values of its format, and an even number of at least 6 for a polygon. `classes`, when given, MUST be a field at the same levels that stores an integer for one geometry per row, or a list of integers matched by position for several. Its codes SHOULD be named in `labels:columns`. `taco.validate()` checks the fields and their types, not the stored numbers.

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
