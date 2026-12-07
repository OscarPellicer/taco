# Labels Extension

- **Title:** Labels
- **Identifier:** `https://asterisk.coop/taco/spec/extensions/labels/v1.3.0/schema.json`
- **Namespace:** `labels`
- **Scope:** Collection
- **Maturity:** Pilot
- **Owner:** Asterisk Labs

[JSON Schema](labels/v1.3.0/schema.json) · [Example](labels/examples/COLLECTION.json) · [Version 1.2.0](labels/v1.2.0/schema.json) · [Version 1.1.0](labels/v1.1.0/schema.json) · [Version 1.0.0](labels/v1.0.0/schema.json)

This extension names the codes in a file or metadata column. Version 1.3.0 adds `nodata` to mark a code that carries no ground truth, and `labels:schemes` to name the standard legend the codes come from. Version 1.2.0 made the description of a class optional. Version 1.1.0 added column labels and required a description for each class. Version 1.0.0 used plain names for file codes.

## Collection fields

| Field | Type | Description |
| --- | --- | --- |
| `labels:files` | object | For each structure declaration, its values and their classes |
| `labels:columns` | object | For each metadata field, its values and their classes |
| `labels:schemes` | object | For a labelled file or field, the standard legend its codes come from |

```json
"labels:files": {
  "mask.tif": {
    "0": {"name": "clear", "description": "No clouds or shadows"},
    "1": {"name": "thick_cloud", "description": "Opaque clouds that hide the surface"},
    "255": {"name": "unlabeled", "nodata": true}
  },
  "landcover.tif": {
    "10": {"name": "tree_cover"},
    "20": {"name": "shrubland"},
    "100": {"name": "moss_and_lichen"}
  }
},
"labels:columns": {
  "scene:category": {
    "0": {"name": "forest", "description": "More than 60% tree cover"},
    "1": {"name": "urban", "description": "Dense urban fabric, more than 80% sealed"}
  }
},
"labels:schemes": {
  "landcover.tif": {"name": "ESA WorldCover", "version": "v200", "url": "https://esa-worldcover.org/en/data-access"}
}
```

A dataset MUST store `labels:files`, `labels:columns`, or both, and neither may be empty.

Codes are non-negative integers written as JSON keys and need not be contiguous. Each code maps to a class with a non-empty `name` and, optionally, a non-empty `description` and a boolean `nodata`; no other keys are allowed. A class SHOULD have a description when the source defines the class, and a writer SHOULD NOT invent one when it does not. Names MUST NOT repeat within a file or column.

A code that carries no ground truth, such as unlabelled pixels, areas outside the survey or padding, still gets a class like any other. That class SHOULD set `nodata` to `true`, so a reader can leave the code out of a loss or a metric without guessing from its name, as `ignore_index` does in PyTorch. A missing `nodata` means `false`. Several codes MAY be `nodata`. It marks codes of the labelled file or column, not nodata in the input imagery.

Every key of `labels:files` MUST be a declaration in `taco:structure`. The file contents are not checked.

Every key of `labels:columns` MUST be a field in `taco:metadata`. It may occur at more than one level; its codes have the same meaning at each. Each column MUST store integers or lists of integers, such as `list<uint8>`. Every non-null code MUST have a class. `taco.validate()` checks the stored rows.

Every key of `labels:schemes` MUST be a key of `labels:files` or `labels:columns`. A scheme names a published legend, such as ESA WorldCover, CORINE Land Cover, Dynamic World, the USDA Cropland Data Layer or the IGBP classes, with a non-empty `name` and, optionally, a non-empty `version` and an `http` or `https` `url`. No other keys are allowed. The codes and classes stay as the dataset released them; the scheme only says where they come from, so a reader can match datasets that share a legend. It does not check that the codes cover the legend.

## Level fields

None.

## Writer

```python
from taco.extensions.collection.labels import Label, Labels, Scheme

taco.Collection(
    ...,
    labels=Labels(
        files={
            "mask.tif": {
                0: Label("clear", "No clouds or shadows"),
                1: Label("thick_cloud", "Opaque clouds that hide the surface"),
                255: Label("unlabeled", nodata=True),
            },
            "landcover.tif": {10: Label("tree_cover"), 20: Label("shrubland"), 100: Label("moss_and_lichen")},
        },
        columns={
            "scene:category": {
                0: Label("forest", "More than 60% tree cover"),
                1: Label("urban", "Dense urban fabric, more than 80% sealed"),
            }
        },
        schemes={"landcover.tif": Scheme("ESA WorldCover", "v200", "https://esa-worldcover.org/en/data-access")},
    ),
)
```

The writer requires a `Label` for each code; its description may be left out, and it stores `nodata` only when it is true. Existing 1.2.0, 1.1.0 and 1.0.0 datasets remain valid under the version they declare.
