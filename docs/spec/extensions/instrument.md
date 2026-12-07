# Instrument Extension

- **Title:** Instrument
- **Identifier:** `https://asterisk.coop/taco/spec/extensions/instrument/v1.1.0/schema.json`
- **Namespace:** `instrument`
- **Scope:** Collection
- **Maturity:** Pilot
- **Owner:** Asterisk Labs

[JSON Schema](instrument/v1.1.0/schema.json) · [Example](instrument/examples/COLLECTION.json)

Instrument 1.1.0 is available from source on `main`. The `taco-eo` 0.17.0 release
writes [Instrument 1.0.0](instrument/v1.0.0/schema.json), which supports only
spectral bands.

This extension records which instruments can produce each declared file and lists
its bands in file order. TACO bundles the
[Awesome Earth Observation Instruments](https://github.com/awesome-spectral-indices/awesome-earth-observation-instruments)
(AEOI) catalogue under its MIT license. The writer uses it to fill in metadata
for known instruments.

## Collection fields

| Field | Type | Description |
| --- | --- | --- |
| `instrument:files` | object | Compatible instrument IDs and bands in file order, for each declared file |
| `instrument:instruments` | object | Metadata for the instruments and bands used by those files |
| `instrument:catalogue` | object | Name, version, source commit and URL of the bundled AEOI catalogue |

```json
{
  "instrument:files": {
    "s2.tif": {
      "instruments": ["MSI_S2A"],
      "bands": ["B4"]
    }
  },
  "instrument:instruments": {
    "MSI_S2A": {
      "name": "MultiSpectral Instrument",
      "acronym": "MSI",
      "type": "multispectral",
      "platform": ["Sentinel-2A"],
      "operator": ["ESA", "Copernicus"],
      "bands": {
        "B4": {
          "center_wavelength": 664.6,
          "bandwidth": 30,
          "band_description": "Red",
          "common_name": "red",
          "gsd": 10,
          "snr": 142
        }
      }
    }
  },
  "instrument:catalogue": {
    "name": "Awesome Earth Observation Instruments",
    "version": "0.4.0",
    "commit": "320cc510d69657e3920862281fa7d7473ae14ac4",
    "link": "https://github.com/awesome-spectral-indices/awesome-earth-observation-instruments/raw/320cc510d69657e3920862281fa7d7473ae14ac4/catalogue/catalogue.json"
  }
}
```

For Sentinel-1, bands such as `VV` and `VH` represent polarizations. A `VV` band
has this record:

```json
"VV": {
  "polarization": "VV",
  "center_frequency": 5.405,
  "bandwidth": 100,
  "band_designation": "C"
}
```

Radar `center_frequency` is in GHz and `bandwidth` in MHz, as in AEOI. For an
instrument with several frequencies, the band name combines the frequency key
and polarization, as in `L_HH`.

A file can list interchangeable instruments: the same band stack might come from
Sentinel-2A or Sentinel-2B. Each listed instrument MUST define every band in the
file. The list cannot describe a stack assembled from bands supplied by different
instruments.

Every key of `instrument:files` MUST be a declaration in `taco:structure`. The writer
resolves known identifiers from AEOI, copies only the bands in use, and records the
catalogue version and commit. A custom record needs a non-empty `name`, `type` and
`bands`. Spectral bands require a positive `center_wavelength` and `bandwidth`,
both in nm. Radar bands require a positive `center_frequency` in GHz and a
`polarization`: `HH`, `HV`, `VH`, `VV`, `RH`, `RV`, `LH` or `LV`.

AEOI has no band definitions for some instruments, including `HYC_PRISMA`. To use
one, supply its record in `instruments` under the existing AEOI ID.

A dataset declaring Instrument 1.0.0 still validates and exports as 1.0.0.

## Level fields

None.

## Writer

```python
from taco.extensions.collection.instrument import Instrument

taco.Collection(
    ...,
    instrument=Instrument(
        files={
            "s2.tif": {"instruments": ["MSI_S2A", "MSI_S2B"], "bands": ["B2", "B3", "B4", "B8"]},
            "s1.tif": {"instruments": ["CSAR_S1A", "CSAR_S1C"], "bands": ["VV", "VH"]},
            "cam.tif": {"instruments": ["MY_CAMERA"], "bands": ["B1"]},
        },
        instruments={
            "MY_CAMERA": {
                "name": "My camera",
                "type": "multispectral",
                "bands": {"B1": {"center_wavelength": 560, "bandwidth": 40}},
            }
        },
    ),
)
```

Use `instruments` for IDs absent from AEOI or listed there without bands. Pass an
`Instrument` object: a plain mapping skips catalogue resolution. Writing and
validation work offline.
