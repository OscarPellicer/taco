# Scientific Extension

- **Title:** Scientific
- **Identifier:** `https://asterisk.coop/taco/spec/extensions/scientific/v1.0.0/schema.json`
- **Namespace:** `scientific`
- **Scope:** Collection
- **Maturity:** Proposal
- **Owner:** Asterisk Labs

[JSON Schema](scientific/v1.0.0/schema.json) · [Example](scientific/examples/COLLECTION.json)

This extension stores how to cite a dataset: its DOI, its citation, and the publications that describe it.

## Collection fields

| Field | Type | Description |
| --- | --- | --- |
| `scientific:doi` | string | DOI of the dataset, such as a Zenodo record |
| `scientific:citation` | string | How to cite the dataset in text |
| `scientific:publications` | list | Publications to cite with the dataset |

```json
"scientific:doi": "10.5281/zenodo.1234567",
"scientific:citation": "Doe, J. and Roe, R. (2025). Example scenes (Version 1.0) [Data set]. Zenodo.",
"scientific:publications": [
  {
    "citation": "Doe, J. and Roe, R. (2025). A global dataset of example scenes. Example Journal, 12, 345.",
    "doi": "10.1234/example.2025.345",
    "bibtex": "@article{doe2025example, title={A global dataset of example scenes}, year={2025}}"
  }
]
```

A dataset MUST store at least one of `scientific:doi`, `scientific:citation`, and `scientific:publications`. `scientific:citation` is non-empty, and `scientific:publications` may not be empty.

A publication has a non-empty `citation` and MAY have a `doi` and a `bibtex` entry. No other key is allowed.

A DOI MUST be a name such as `10.1234/example.2025.345`, without `https://doi.org/` or `doi:`. It MUST NOT repeat, ignoring case, across the dataset and its publications. `bibtex` is a BibTeX entry, such as `@article{key, ...}`; only its shape is checked.

## Level fields

None.

## Writer

```python
from taco.extensions.collection.scientific import Publication, Scientific

taco.Collection(
    ...,
    scientific=Scientific(
        doi="10.5281/zenodo.1234567",
        citation="Doe, J. and Roe, R. (2025). Example scenes (Version 1.0) [Data set]. Zenodo.",
        publications=[
            Publication(
                "Doe, J. and Roe, R. (2025). A global dataset of example scenes. Example Journal, 12, 345.",
                doi="10.1234/example.2025.345",
                bibtex="@article{doe2025example, title={A global dataset of example scenes}, year={2025}}",
            )
        ],
    ),
)
```
