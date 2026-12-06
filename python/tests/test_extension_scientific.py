from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

import taco
from taco.extensions.collection.scientific import Publication, Scientific

CITATION = "Doe, J. and Roe, R. (2025). A global dataset of example scenes. Example Journal, 12, 345."
BIBTEX = "@article{doe2025example,\n  title={A global dataset of example scenes},\n  year={2025}\n}"
PAPER = Publication(CITATION, doi="10.1234/example.2025.345", bibtex=BIBTEX)


def write(tmp_path: Path, scientific: Scientific) -> Path:
    value = taco.Collection(
        contract=taco.Contract(structure=["image.tif"]),
        id="scientific",
        description="Scientific",
        licenses=["MIT"],
        providers=["me"],
        scientific=scientific,
    )
    path = tmp_path / "dataset"
    with taco.open_writer(value, path) as writer:
        writer.add(taco.Sample(id="a", assets=[taco.Asset(b"x", path="image.tif")]))
        writer.run()
    return path


def document(path: Path) -> Any:
    return json.loads((path / "COLLECTION.json").read_text())


def edit(path: Path, change: Any) -> list[str]:
    """Change COLLECTION.json in place and return the extension errors validate() reports."""
    stored = document(path)
    change(stored)
    (path / "COLLECTION.json").write_text(json.dumps(stored))
    return [issue.message for issue in taco.validate(path).errors if issue.code == "extensions"]


def test_scientific_is_stored_and_validates(tmp_path: Path) -> None:
    path = write(tmp_path, Scientific(doi="10.5281/zenodo.1234567", publications=[PAPER]))
    stored = document(path)
    assert stored["scientific:doi"] == "10.5281/zenodo.1234567"
    assert stored["scientific:publications"] == [
        {"citation": CITATION, "doi": "10.1234/example.2025.345", "bibtex": BIBTEX}
    ]
    assert "https://asterisk.coop/taco/spec/extensions/scientific/v1.0.0/schema.json" in stored["taco:extensions"]
    assert taco.validate(path).ok


def test_a_publication_keeps_only_the_keys_it_has(tmp_path: Path) -> None:
    path = write(tmp_path, Scientific(publications=[Publication(CITATION)]))
    assert document(path)["scientific:publications"] == [{"citation": CITATION}]
    assert "scientific:doi" not in document(path)
    assert taco.validate(path).ok


def test_bibtex_is_only_checked_for_its_shape() -> None:
    bibtex = '@article{key, title={A {nested} title}, note="A } in quotes"}'
    assert Publication("Paper", bibtex=bibtex).bibtex == bibtex
    assert Publication("Paper", bibtex="@article{a} @article{b}").bibtex == "@article{a} @article{b}"


def test_a_dataset_citation_alone_is_enough(tmp_path: Path) -> None:
    path = write(tmp_path, Scientific(citation=CITATION))
    assert document(path)["scientific:citation"] == CITATION
    assert "scientific:doi" not in document(path)
    assert "scientific:publications" not in document(path)
    assert taco.validate(path).ok


def test_the_dataset_doi_and_citation_go_together(tmp_path: Path) -> None:
    value = Scientific(doi="10.5281/zenodo.1234567", citation=CITATION, publications=[PAPER])
    path = write(tmp_path, value)
    assert [key for key in document(path) if key.startswith("scientific:")] == [
        "scientific:doi",
        "scientific:citation",
        "scientific:publications",
    ]
    assert Scientific(**taco.open_dataset(path).collection.metadata["scientific"]) == value


def test_a_dataset_doi_alone_is_enough(tmp_path: Path) -> None:
    path = write(tmp_path, Scientific(doi="10.5281/zenodo.1234567"))
    assert "scientific:publications" not in document(path)
    assert taco.validate(path).ok


def test_scientific_reads_back_into_the_model(tmp_path: Path) -> None:
    value = Scientific(doi="10.5281/zenodo.1234567", publications=[PAPER, Publication("Another paper.")])
    loaded = taco.open_dataset(write(tmp_path, value)).collection.metadata["scientific"]
    assert Scientific(**loaded) == value


def test_export_keeps_scientific(tmp_path: Path) -> None:
    path = write(tmp_path, Scientific(publications=[PAPER]))
    exported = tmp_path / "subset"
    taco.export(path, exported, sql="SELECT * FROM samples")
    assert document(exported)["scientific:publications"] == document(path)["scientific:publications"]
    assert taco.validate(exported).ok


@pytest.mark.parametrize(
    ("value", "message"),
    [
        ({}, "scientific needs a doi, citation or publications"),
        ({"citation": " "}, "String should match pattern"),
        ({"publications": []}, "scientific publications must not be empty"),
        ({"doi": "https://doi.org/10.1234/x"}, "must be written without a resolver, such as '10.1234/x'"),
        ({"doi": "doi:10.1234/x"}, "must be written without a resolver"),
        ({"doi": "10.12/x"}, "must look like 10.1234/suffix"),
        ({"doi": "zenodo.1234"}, "must look like 10.1234/suffix"),
        (
            {"doi": "10.1234/x", "publications": [Publication("c", doi="10.1234/X")]},
            "must not repeat a DOI ['10.1234/X']",
        ),
        ({"publications": [PAPER, PAPER]}, "must not repeat a DOI ['10.1234/example.2025.345']"),
        ({"publications": [{"citation": " "}]}, "String should match pattern"),
        ({"publications": [{"doi": "10.1234/x"}]}, "Field required"),
        ({"publications": [{"citation": "c", "bibtex": "not bibtex"}]}, "BibTeX must be an entry"),
        ({"publications": [{"citation": "c", "bibtex": "@article{a"}]}, "BibTeX must be an entry"),
        ({"publications": [{"citation": "c", "url": "https://example.com"}]}, "Unexpected keyword argument"),
    ],
)
def test_invalid_scientific_fails_when_described(value: dict[str, Any], message: str) -> None:
    with pytest.raises(ValidationError, match=re.escape(message)):
        Scientific(**value)


def test_validate_reports_repeated_dois(tmp_path: Path) -> None:
    path = write(tmp_path, Scientific(doi="10.5281/zenodo.1234567", publications=[PAPER]))
    messages = edit(
        path,
        lambda stored: stored["scientific:publications"].append({"citation": "Copy", "doi": "10.5281/ZENODO.1234567"}),
    )
    assert messages == ["scientific must not repeat a DOI ['10.5281/ZENODO.1234567']"]


@pytest.mark.parametrize(
    "change",
    [
        lambda stored: stored.update({"scientific:doi": "https://doi.org/10.1234/x"}),
        lambda stored: stored.update({"scientific:publications": []}),
        lambda stored: stored.update({"scientific:publications": "a paper"}),
        lambda stored: stored["scientific:publications"][0].pop("citation"),
        lambda stored: stored["scientific:publications"][0].update(doi=12),
        lambda stored: stored.update({"scientific:url": "https://example.com"}),
        lambda stored: stored.update({"scientific:citation": ""}),
        lambda stored: stored["scientific:publications"][0].update(bibtex="not bibtex"),
    ],
)
def test_validate_handles_malformed_scientific(tmp_path: Path, change: Any) -> None:
    path = write(tmp_path, Scientific(doi="10.5281/zenodo.1234567", publications=[PAPER]))
    assert edit(path, change)


def test_validate_reports_a_doi_with_a_trailing_newline(tmp_path: Path) -> None:
    path = write(tmp_path, Scientific(doi="10.5281/zenodo.1234567", publications=[PAPER]))
    messages = edit(path, lambda stored: stored["scientific:publications"][0].update(doi="10.1234/example\n"))
    assert messages == ["DOI '10.1234/example\\n' must look like 10.1234/suffix"]


def test_validate_needs_one_scientific_field(tmp_path: Path) -> None:
    path = write(tmp_path, Scientific(doi="10.5281/zenodo.1234567"))
    assert edit(path, lambda stored: stored.pop("scientific:doi"))


def test_a_repeated_bad_doi_is_reported_once(tmp_path: Path) -> None:
    path = write(tmp_path, Scientific(doi="10.5281/zenodo.1234567", publications=[PAPER]))

    def change(stored: Any) -> None:
        stored["scientific:doi"] = "10.1234/a\n"
        stored["scientific:publications"][0]["doi"] = "10.1234/a\n"

    messages = edit(path, change)
    assert messages.count("DOI '10.1234/a\\n' must look like 10.1234/suffix") == 1
