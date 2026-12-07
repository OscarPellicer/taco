# Awesome Earth Observation Instruments

`catalogue.json` is an unmodified copy of the
[Awesome Earth Observation Instruments](https://github.com/awesome-spectral-indices/awesome-earth-observation-instruments)
catalogue (AEOI), by David Montero Loaiza and the Awesome Spectral Indices
contributors, distributed under the MIT license in `LICENSE`.

- Version: 0.4.0
- Source: https://github.com/awesome-spectral-indices/awesome-earth-observation-instruments/raw/refs/heads/main/catalogue/catalogue.json
- Commit: 320cc510d696 (2026-11-30)
- Paper: "Towards an open registry of Earth observation instruments" (https://github.com/davemlz/srf-aeoi)

The instrument extension uses this catalogue to resolve instruments and bands.
AEOI can change the catalogue without changing its version, so `source.json`
records the exact commit. Collections written with Instrument 1.1.0 include
that commit and a URL pinned to it in `instrument:catalogue`. Run
`python tools/update_aeoi.py` to update both JSON files and this README.
