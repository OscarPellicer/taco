from __future__ import annotations

import re
from typing import Annotated, Any, ClassVar

from pydantic import BaseModel, ConfigDict, StringConstraints, field_validator, model_serializer, model_validator
from pydantic.dataclasses import dataclass

# A DOI name: the 10. directory prefix, a registrant code, a slash and a suffix.
DOI = re.compile(r"10\.[0-9]{4,9}(?:\.[0-9]+)*/\S+")
# One BibTeX entry, such as @article{key, ...}.
BIBTEX = re.compile(r"\s*@[A-Za-z]+\s*\{.*\}\s*", re.S)
_RESOLVER = re.compile(r"(?:https?://)?(?:dx\.)?doi\.org/|doi:", re.I)
_Text = Annotated[str, StringConstraints(pattern=r"\S")]


def check_doi(value: str) -> str:
    """Return a DOI name, rejecting a resolver URL or anything that is not a DOI."""
    if _RESOLVER.match(value):
        raise ValueError(f"DOI {value!r} must be written without a resolver, such as {_RESOLVER.sub('', value)!r}")
    if not DOI.fullmatch(value):
        raise ValueError(f"DOI {value!r} must look like 10.1234/suffix")
    return value


def check_bibtex(value: str) -> str:
    """Return a BibTeX entry, rejecting text that is not shaped like @type{...}."""
    if not BIBTEX.fullmatch(value):
        raise ValueError("BibTeX must be an entry such as @article{key, ...}")
    return value


@dataclass(frozen=True, config=ConfigDict(extra="forbid"))
class Publication:
    """A citation with an optional DOI and BibTeX entry."""

    citation: _Text
    doi: str | None = None
    bibtex: str | None = None

    @field_validator("doi")
    @classmethod
    def _doi(cls, value: str | None) -> str | None:
        return None if value is None else check_doi(value)

    @field_validator("bibtex")
    @classmethod
    def _bibtex(cls, value: str | None) -> str | None:
        return None if value is None else check_bibtex(value)


def repeated_dois(doi: str | None, dois: list[str | None]) -> list[str]:
    """Find repeated DOIs, including the dataset DOI."""
    seen: set[str] = set()
    repeated: list[str] = []
    for value in [doi, *dois]:
        if value is None:
            continue
        # DOI names are case-insensitive.
        key = value.lower()
        if key in seen and value not in repeated:
            repeated.append(value)
        seen.add(key)
    return repeated


class Scientific(BaseModel):
    """How to cite a dataset: its DOI, its citation, the publications that describe it, or any of them."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    __taco_scopes__: ClassVar[frozenset[str]] = frozenset({"collection"})
    __taco_namespace__: ClassVar[str | None] = "scientific"

    doi: str | None = None
    citation: _Text | None = None
    publications: list[Publication] | None = None

    @field_validator("doi")
    @classmethod
    def _doi(cls, value: str | None) -> str | None:
        return None if value is None else check_doi(value)

    @field_validator("publications")
    @classmethod
    def _publications(cls, value: list[Publication] | None) -> list[Publication] | None:
        if value is not None and not value:
            raise ValueError("scientific publications must not be empty")
        return value

    @model_validator(mode="after")
    def _something(self) -> Scientific:
        if self.doi is None and self.citation is None and self.publications is None:
            raise ValueError("scientific needs a doi, citation or publications")
        repeated = repeated_dois(self.doi, [publication.doi for publication in self.publications or ()])
        if repeated:
            raise ValueError(f"scientific must not repeat a DOI {repeated}")
        return self

    @model_serializer(mode="plain")
    def _serialized(self) -> dict[str, Any]:
        stored: dict[str, Any] = {}
        if self.doi is not None:
            stored["doi"] = self.doi
        if self.citation is not None:
            stored["citation"] = self.citation
        if self.publications is not None:
            stored["publications"] = [
                {
                    key: value
                    for key, value in (
                        ("citation", publication.citation),
                        ("doi", publication.doi),
                        ("bibtex", publication.bibtex),
                    )
                    if value is not None
                }
                for publication in self.publications
            ]
        return stored


__all__ = ["BIBTEX", "DOI", "Publication", "Scientific", "check_bibtex", "check_doi", "repeated_dois"]
