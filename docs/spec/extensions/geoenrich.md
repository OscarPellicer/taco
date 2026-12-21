# GeoEnrich Extension

- **Title:** GeoEnrich
- **Identifier:** `https://asterisk.coop/taco/spec/extensions/geoenrich/v1.1.0/schema.json`
- **Namespace:** `geoenrich`
- **Scope:** Sample
- **Maturity:** Pilot
- **Owner:** Asterisk Labs

[JSON Schema](geoenrich/v1.1.0/schema.json) · [Example](geoenrich/examples/COLLECTION.json)

Version 1.0.0 remains valid: [JSON Schema](geoenrich/v1.0.0/schema.json). It has no `geoenrich:sources` or `geoenrich:index_source`.

This extension adds environmental, socioeconomic, and administrative variables to samples.

## Backends

| Backend | Reads | Requires |
| --- | --- | --- |
| `majortom-index` (default) | The row of the sample's 10 km MajorTOM cell in the public index on Source Cooperative | `majortom:code` at 10 km, from the [MajorTOM extension](majortom.md) |
| `earthengine` | Each product sampled at the centroid | A centroid from the [STAC extension](stac.md), and Earth Engine access |

The writer keeps a local copy of a remote index in the cache and revalidates it on each build. Every code MUST have a row in the index.

## Level fields

Each selected variable is one column. By default every variable is selected.

| Field | Type | Nullable | Description |
| --- | --- | --- | --- |
| `geoenrich:elevation` | `float` | Yes | Elevation in metres (Copernicus GLO-30 DEM) |
| `geoenrich:cisi` | `float` | Yes | Critical Infrastructure Spatial Index, 0 to 1 |
| `geoenrich:precipitation` | `float` | Yes | Mean annual precipitation in mm per year (ERA5, 1979 to 2020) |
| `geoenrich:temperature` | `float` | Yes | Mean annual 2 m air temperature in degrees Celsius (ERA5, 1979 to 2020) |
| `geoenrich:soil_clay` | `float` | Yes | Clay content at 0 cm in percent by weight (OpenLandMap) |
| `geoenrich:soil_sand` | `float` | Yes | Sand content at 0 cm in percent by weight (OpenLandMap) |
| `geoenrich:soil_carbon` | `float` | Yes | Soil organic carbon at 0 cm in g/kg (OpenLandMap) |
| `geoenrich:soil_bulk_density` | `float` | Yes | Fine earth bulk density at 0 cm in kg/m3 (OpenLandMap) |
| `geoenrich:soil_ph` | `float` | Yes | Soil pH in water at 0 cm (OpenLandMap) |
| `geoenrich:gdp` | `float` | Yes | GDP per capita for 2022 in 2017 international dollars, PPP |
| `geoenrich:human_modification` | `float` | Yes | Human modification index for 2020, 0 to 1 (GHM v3) |
| `geoenrich:population` | `float` | Yes | Population density in people per km2, 0 over water and Antarctica (GPW v4.11, 2020) |
| `geoenrich:admin_countries` | `string` | No | Country name, or Ocean/Sea/Lakes |
| `geoenrich:admin_states` | `string` | No | State or province name |
| `geoenrich:admin_districts` | `string` | No | District or county name |

## Collection fields

The writer stores the backend that produced the values and where each value comes from. With the `majortom-index` backend it also stores the index they were joined from.

| Field | Type | Description |
| --- | --- | --- |
| `geoenrich:backend` | string | `majortom-index` or `earthengine` |
| `geoenrich:sources` | object | One source for each stored variable, keyed by its name |
| `geoenrich:index_url` | string | The index the values were joined from, only with `majortom-index` |
| `geoenrich:index_source` | object | The source of the public MajorTOM index, present exactly when `index_url` names it |

A source has `product`, `provider`, `license`, `url` and `citation`, and optionally `doi`. `license` is an SPDX identifier, or `other` when the terms at `url` have none. The keys of `geoenrich:sources` MUST be exactly the stored variables.

Sources credit the products the values come from. They are not the dataset's licence, and the writer never adds them to `licenses`. A dataset that publishes these values should credit each source as its licence asks; OpenLandMap soil layers are CC BY-SA 4.0.

## Writer

```python
taco.Level(
    "samples",
    stac=taco.extensions.sample.stac.STAC,
    majortom=taco.extensions.sample.majortom.MajorTOM(dist_km=10),
    geoenrich=taco.extensions.sample.geoenrich.GeoEnrich(["elevation", "population"]),
)
```

The `earthengine` backend requires `taco-eo[geoenrich]` and is selected with `backend="earthengine"`.
