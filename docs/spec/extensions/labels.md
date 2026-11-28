# Labels Extension

- **Title:** Labels
- **Identifier:** `https://asterisk.coop/taco/spec/extensions/labels/v1.1.0/schema.json`
- **Namespace:** `labels`
- **Scope:** Collection
- **Maturity:** Pilot
- **Owner:** Asterisk Labs

[JSON Schema](labels/v1.1.0/schema.json) · [Example](labels/examples/COLLECTION.json) · [Version 1.0.0](labels/v1.0.0/schema.json)

This extension names the codes in a file or metadata column. Version 1.1.0 adds column labels and a required description for each class. Version 1.0.0 used plain names for file codes.

## Collection fields

| Field | Type | Description |
| --- | --- | --- |
| `labels:files` | object | For each structure declaration, its values and their classes |
| `labels:columns` | object | For each metadata field, its values and their classes |

```json
"labels:files": {
  "mask.tif": {
    "0": {"name": "clear", "description": "No clouds or shadows"},
    "1": {"name": "thick_cloud", "description": "Opaque clouds that hide the surface"},
    "255": {"name": "unlabeled", "description": "Pixels the annotators did not label"}
  }
},
"labels:columns": {
  "scene:category": {
    "0": {"name": "forest", "description": "More than 60% tree cover"},
    "1": {"name": "urban", "description": "Dense urban fabric, more than 80% sealed"}
  }
}
```

A dataset MUST store `labels:files`, `labels:columns`, or both, and neither may be empty.

Codes are non-negative integers written as JSON keys and need not be contiguous. Each code maps to a class with exactly two non-empty strings: `name` and `description`. Names MUST NOT repeat within a file or column. There is no special ignore value. A code to be ignored gets a class like any other, such as `unlabeled`.

Every key of `labels:files` MUST be a declaration in `taco:structure`. The file contents are not checked.

Every key of `labels:columns` MUST be a field in `taco:metadata`. It may occur at more than one level; its codes have the same meaning at each. Each column MUST store integers or lists of integers, such as `list<uint8>`. Every non-null code MUST have a class. `taco.validate()` checks the stored rows.

## Level fields

None.

## Writer

```python
from taco.extensions.collection.labels import Label, Labels

taco.Collection(
    ...,
    labels=Labels(
        files={
            "mask.tif": {
                0: Label("clear", "No clouds or shadows"),
                1: Label("thick_cloud", "Opaque clouds that hide the surface"),
                255: Label("unlabeled", "Pixels the annotators did not label"),
            }
        },
        columns={
            "scene:category": {
                0: Label("forest", "More than 60% tree cover"),
                1: Label("urban", "Dense urban fabric, more than 80% sealed"),
            }
        },
    ),
)
```

The 1.1.0 writer requires a `Label` for each code. Existing 1.0.0 datasets with plain names remain valid.
