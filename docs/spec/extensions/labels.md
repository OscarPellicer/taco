# Labels Extension

- **Title:** Labels
- **Identifier:** `https://asterisk.coop/taco/spec/extensions/labels/v1.2.0/schema.json`
- **Namespace:** `labels`
- **Scope:** Collection
- **Maturity:** Pilot
- **Owner:** Asterisk Labs

[JSON Schema](labels/v1.2.0/schema.json) · [Example](labels/examples/COLLECTION.json) · [Version 1.1.0](labels/v1.1.0/schema.json) · [Version 1.0.0](labels/v1.0.0/schema.json)

This extension names the codes in a file or metadata column. Version 1.2.0 makes the description of a class optional. Version 1.1.0 added column labels and required a description for each class. Version 1.0.0 used plain names for file codes.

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
    "255": {"name": "unlabeled"}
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

Codes are non-negative integers written as JSON keys and need not be contiguous. Each code maps to a class with a non-empty `name` and, optionally, a non-empty `description`; no other keys are allowed. A class SHOULD have a description when the source defines the class, and a writer SHOULD NOT invent one when it does not. Names MUST NOT repeat within a file or column. There is no special ignore value. A code to be ignored gets a class like any other, such as `unlabeled`.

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
                255: Label("unlabeled"),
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

The writer requires a `Label` for each code; its description may be left out. Existing 1.1.0 and 1.0.0 datasets remain valid under the version they declare.
