# Raster Extension

- **Title:** Raster
- **Identifier:** `https://asterisk.coop/taco/spec/extensions/raster/v1.0.0/schema.json`
- **Namespace:** `raster`
- **Scope:** Collection
- **Maturity:** Proposal
- **Owner:** Asterisk Labs

[JSON Schema](raster/v1.0.0/schema.json) · [Example](raster/examples/COLLECTION.json)

This extension says how to read the values of each raster file and band: how stored values become physical ones, what they measure, and which value marks missing data.

## Collection fields

| Field | Type | Description |
| --- | --- | --- |
| `raster:files` | object | For each structure declaration, values shared by its bands and, in `bands`, values of single bands |

```json
"raster:files": {
  "s2.tif": {
    "scale": 0.0001,
    "offset": -0.1,
    "nodata": 0,
    "calibration": "surface-reflectance",
    "processing_level": "L2A",
    "gsd": 10,
    "bands": {"B11": {"gsd": 20}, "B12": {"gsd": 20}}
  },
  "dem.tif": {"variable": "elevation", "unit": "m", "nodata": -32768, "gsd": 30}
}
```

| Key | Type | Description |
| --- | --- | --- |
| `scale` | number | Multiplier from stored to physical values |
| `offset` | number | Added after `scale`: `physical = stored * scale + offset` |
| `unit` | string | Unit of the physical values, such as `m`, `K` or `W m-2 sr-1 um-1`; left out when unitless |
| `nodata` | number or string | Stored value that marks missing data, or `"nan"`, `"inf"` or `"-inf"` |
| `calibration` | string | What the physical values are: `digital-number`, `radiance`, `toa-reflectance`, `surface-reflectance`, `backscatter-sigma0`, `backscatter-gamma0`, `brightness-temperature` or `other` |
| `processing_level` | string | Product level as its producer names it, such as `L1C`, `L2A` or `GRD` |
| `variable` | string | What a band holds when it is not a measurement of an instrument, such as `elevation`, `slope` or `ndvi` |
| `gsd` | number | Nominal ground sample distance of the band, in metres, which may differ from the pixel size of the file |

Every key of `raster:files` MUST be a declaration in `taco:structure`. A file entry holds any of the keys above and, optionally, `bands`; it MUST hold at least one of them. A file value applies to every band, and a value in `bands` replaces it for that band. A band entry MUST hold at least one key. No other keys are allowed.

A file listed in `instrument:files` names its bands as listed there. Any other file names them by zero-based index, such as `"0"`. `taco.validate()` checks both.

`scale` and `offset` are finite numbers, as in the STAC raster extension. A missing `scale` means 1 and a missing `offset` means 0. `nodata` is compared with the stored value, before `scale` and `offset`. The keys mirror STAC where it has one: `raster:scale`, `raster:offset`, `nodata` and `unit` of STAC bands, `processing:level` of the STAC processing extension, and `gsd`.

## Level fields

None.

## Writer

```python
from taco.extensions.collection.raster import Raster

taco.Collection(
    ...,
    raster=Raster(
        files={
            "s2.tif": {
                "scale": 0.0001,
                "offset": -0.1,
                "nodata": 0,
                "calibration": "surface-reflectance",
                "processing_level": "L2A",
                "gsd": 10,
                "bands": {"B11": {"gsd": 20}, "B12": {"gsd": 20}},
            },
            "dem.tif": {"variable": "elevation", "unit": "m", "nodata": -32768, "gsd": 30},
        }
    ),
)
```

`nodata=float("nan")` is stored as `"nan"`.
