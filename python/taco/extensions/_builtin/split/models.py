from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import TYPE_CHECKING, Annotated, Any, ClassVar, Literal, get_args

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_serializer, model_validator

from ....container.parquet import Encoding
from ....contract.extension import CollectionSummary

if TYPE_CHECKING:  # pragma: no cover - typing only
    from ....contract.contract import Contract

Partition = Literal["train", "validation", "test", "excluded"]
PARTITIONS: tuple[str, ...] = get_args(Partition)
Method = Literal["random", "stratified", "manual", "other", "none", "unknown"]
STRATEGIES: tuple[str, ...] = get_args(Method)
_Text = Annotated[str, StringConstraints(pattern=r"\S")]


class Counts(CollectionSummary):
    """Count the samples in each partition, including the empty ones."""

    field = "split:counts"
    requires: ClassVar[tuple[str, ...]] = ("split",)

    def __init__(self) -> None:
        self._counts = dict.fromkeys(PARTITIONS, 0)

    def update(self, columns: Mapping[str, Sequence[Any]]) -> None:
        for value in columns["split"]:
            if value is not None:
                self._counts[value] += 1

    def finish(self) -> dict[str, int]:
        return dict(self._counts)

    def close(self) -> None:
        pass

    @classmethod
    def merge(cls, values: Sequence[Any]) -> dict[str, int]:
        totals = dict.fromkeys(PARTITIONS, 0)
        for counts in values:
            for name, count in (counts or {}).items():
                totals[name] += count
        return totals


class Split(BaseModel):
    """The partition of one sample."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    __taco_scopes__: ClassVar[frozenset[str]] = frozenset({"sample"})
    # Every sample, and nothing below it, has one of the four partitions.
    __taco_levels__: ClassVar[frozenset[str]] = frozenset({"samples"})
    __taco_nullable__: ClassVar[bool] = False
    # Only split:original, which Original adds, may be null.
    __taco_nullable_fields__: ClassVar[frozenset[str]] = frozenset({"split:original"})
    __taco_namespace__: ClassVar[str | None] = "split"
    __taco_summaries__: ClassVar[tuple[type[CollectionSummary], ...]] = (Counts,)

    split: Annotated[Partition, Encoding("dictionary")] = Field(
        description="Partition of the sample; excluded keeps it out of every partition"
    )


class Original(Split):
    """A partition and the split label the publisher gave the sample, when it differs."""

    original: Annotated[_Text | None, Encoding("dictionary")] = Field(
        default=None,
        description="The publisher's split label, verbatim; null when it equals split:split",
    )


class Strategy(BaseModel):
    """How the samples were split into partitions, stored as ``split:strategy``,
    and how a published split became them, stored as ``split:description``."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    __taco_scopes__: ClassVar[frozenset[str]] = frozenset({"collection"})
    __taco_namespace__: ClassVar[str | None] = "split"

    strategy: Method | None = None
    description: _Text | None = None

    @model_validator(mode="after")
    def _something(self) -> Strategy:
        if self.strategy is None and self.description is None:
            raise ValueError("split strategy needs a strategy or a description")
        return self

    @model_serializer(mode="plain")
    def _serialized(self) -> dict[str, str]:
        values = {"strategy": self.strategy, "description": self.description}
        return {key: value for key, value in values.items() if value is not None}

    def __taco_check_contract__(self, contract: Contract) -> None:
        if "split:split" not in contract.metadata.get("samples", {}):
            raise ValueError("split strategy needs split=Split in the samples level")


__all__ = ["PARTITIONS", "STRATEGIES", "Counts", "Method", "Original", "Partition", "Split", "Strategy"]
