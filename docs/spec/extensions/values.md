# Values Extension

- **Title:** Values
- **Identifier:** `https://asterisk.coop/taco/spec/extensions/values/v1.0.0/schema.json`
- **Namespace:** `values`
- **Scope:** Collection
- **Maturity:** Proposal
- **Owner:** Asterisk Labs

[JSON Schema](values/v1.0.0/schema.json) · [Example](values/examples/COLLECTION.json)

Values records each band's scale, offset, unit and nodata. Apply
`physical = stored * scale + offset` after checking for nodata.

## Collection fields

| Field | Type | Description |
| --- | --- | --- |
| `values:files` | object | For each structure declaration, its bands in file order |

```json
"values:files": {
  "landsat.tif": [
    {"band": "SR_B1", "scale": 0.0000275, "offset": -0.2, "nodata": 0},
    {"band": "SR_B2", "scale": 0.0000275, "offset": -0.2, "nodata": 0},
    {"band": "ST_B10", "scale": 0.00341802, "offset": 149.0, "unit": "K", "nodata": 0}
  ],
  "dem.tif": [{"band": "elevation", "unit": "m", "nodata": -32768}]
}
```

| Key | Type | Description |
| --- | --- | --- |
| `band` | string | Name of the band |
| `scale` | number | Multiplier from stored to physical values; 1 when left out |
| `offset` | number | Added after scaling; 0 when left out |
| `unit` | string | Unit of the physical values, such as `m`, `K` or `dB`; omit for unitless bands |
| `nodata` | number or string | Stored value that marks missing data, or `"nan"`, `"inf"` or `"-inf"` |

Each key in `values:files` MUST be in `taco:structure`. The list MUST have one
entry per band of the file, in file order. Each entry MUST have a `band` and
MUST NOT have keys beyond those listed above.
Check for `nodata` before applying `scale` and `offset`. A numeric `nodata`
matches by equality. `"nan"` matches NaN; `"inf"` and `"-inf"` match positive
and negative infinity, respectively.

If `values:files` and `instrument:files` both list a file, their band names and
order MUST match.

If `labels:files` lists a file, `values:files` MUST NOT set `nodata` for it.
Mark codes without ground truth in [Labels](labels.md).

The writer and `taco.validate()` check agreement with Instrument and Labels.

## Level fields

None.

## Writer

```python
from taco.extensions.collection.values import Band, Values

taco.Collection(
    ...,
    values=Values(
        files={
            "landsat.tif": [
                Band("SR_B1", scale=0.0000275, offset=-0.2, nodata=0),
                Band("ST_B10", scale=0.00341802, offset=149.0, unit="K", nodata=0),
            ],
            "dem.tif": [Band("elevation", unit="m", nodata=-32768)],
        }
    ),
)
```

A band may also be a dictionary with the same keys. `nodata=float("nan")` is stored as `"nan"`.
