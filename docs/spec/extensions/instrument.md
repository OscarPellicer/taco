# Instrument Extension

- **Title:** Instrument
- **Identifier:** `https://asterisk.coop/taco/spec/extensions/instrument/v1.2.0/schema.json`
- **Namespace:** `instrument`
- **Scope:** Collection
- **Maturity:** Pilot
- **Owner:** Asterisk Labs

[JSON Schema](instrument/v1.2.0/schema.json) · [Example](instrument/examples/COLLECTION.json) · [Version 1.1.0](instrument/v1.1.0/schema.json) · [Version 1.0.0](instrument/v1.0.0/schema.json)

This extension records the instruments that may produce each file and lists its bands
in file order. For known instruments, the writer embeds metadata from
[Awesome Earth Observation Instruments](https://github.com/awesome-spectral-indices/awesome-earth-observation-instruments)
(AEOI). TACO ships a copy of AEOI under the AEOI MIT license.

## Collection fields

| Field | Type | Description |
| --- | --- | --- |
| `instrument:files` | object | Instruments and ordered bands for each structure declaration, or a list of such parts |
| `instrument:instruments` | object | Metadata for every referenced instrument, limited to the bands in use |
| `instrument:catalogue` | object | Name, version, and link of the bundled AEOI catalogue |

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
    "link": "https://github.com/awesome-spectral-indices/awesome-earth-observation-instruments/raw/refs/heads/main/catalogue/catalogue.json"
  }
}
```

A radar band is one polarization. Sentinel-1 files list bands such as `VV` and `VH`,
and their records hold the AEOI frequency fields:

```json
"VV": {
  "polarization": "VV",
  "center_frequency": 5.405,
  "bandwidth": 100,
  "band_designation": "C"
}
```

For a radar band, `center_frequency` is in GHz and `bandwidth` in MHz, as in AEOI. When an
instrument has several frequencies, its band names carry the frequency, as in `L_HH`.

An entry may name several compatible instruments. For example, the same band
stack may come from Sentinel-2A or Sentinel-2B. Every listed instrument MUST provide
every listed band.

A file assembled from instruments with different band sets is a list of at least two
such entries, its parts, read in order: the file's bands are the bands of the first
part, then those of the second, and so on. Each part keeps the meaning of a single
entry, so every instrument of a part MUST provide every band of that part. Band names
need only be unique within a part. Sentinel-2 bands stacked with Sentinel-1
polarizations are one file from two instruments:

```json
"instrument:files": {
  "stack.tif": [
    {"instruments": ["MSI_S2A", "MSI_S2B"], "bands": ["B2", "B3", "B4", "B8"]},
    {"instruments": ["CSAR_S1A", "CSAR_S1C"], "bands": ["VV", "VH"]}
  ]
}
```

Every key of `instrument:files` MUST be a declaration in `taco:structure`. The writer
resolves known identifiers from AEOI, copies only the bands in use, and records the
catalogue version. A custom instrument needs a non-empty `name`, `type`, and `bands`.
A spectral band needs a positive `center_wavelength` and `bandwidth`, both in nm. A radar
band needs a positive `center_frequency` in GHz and a `polarization`: `HH`, `HV`, `VH`,
`VV`, `RH`, `RV`, `LH` or `LV`. An AEOI instrument without spectral or radar bands cannot
be used.

Instrument 1.1.0 had no parts, and 1.0.0 had spectral bands only. A dataset that
declares either still validates under its own schema.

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
            "stack.tif": [
                {"instruments": ["MSI_S2A", "MSI_S2B"], "bands": ["B2", "B3", "B4", "B8"]},
                {"instruments": ["CSAR_S1A", "CSAR_S1C"], "bands": ["VV", "VH"]},
            ],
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

Use `instruments` only for identifiers missing from AEOI. Pass an `Instrument` object,
not a plain mapping, so the writer can resolve the catalogue records. Writing and
validation work offline.
