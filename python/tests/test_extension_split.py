from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

import taco
from taco.errors import CollectionError, ContractError
from taco.extensions._builtin.split.models import STRATEGIES
from taco.extensions.sample.split import Original, Split, Strategy

BASE = "https://asterisk.coop/taco/spec/extensions/split"


def contract() -> taco.Contract:
    return taco.Contract(structure=["a.tif"], metadata=[taco.Level("samples", split=Split)])


def collection(**groups: Any) -> taco.Collection:
    return taco.Collection(
        contract=contract(), id="split", description="Split", licenses=["MIT"], providers=["me"], **groups
    )


def write(path: Path, value: taco.Collection, **options: Any) -> Any:
    with taco.open_writer(value, path, **options) as writer:
        for index, partition in enumerate(["train", "train", "validation", "test"]):
            writer.add(taco.Sample(id=f"s{index}", assets=b"x", metadata=taco.Metadata(split=Split(split=partition))))
        return writer.run()


def stored(path: Path) -> dict[str, Any]:
    document = json.loads((path / "COLLECTION.json").read_text())
    return {key: value for key, value in document.items() if key.startswith("split:")}


@pytest.mark.parametrize("strategy", STRATEGIES)
def test_strategy_is_stored_and_validates(tmp_path: Path, strategy: str) -> None:
    path = tmp_path / "dataset"
    write(path, collection(split=Strategy(strategy=strategy)))
    assert stored(path)["split:strategy"] == strategy
    assert taco.validate(path).ok
    loaded = taco.open_dataset(path).collection
    assert loaded.extensions == (f"{BASE}/v2.1.0/schema.json",)
    assert loaded.metadata["split"]["strategy"] == strategy


def test_strategies_are_the_six_of_the_schema() -> None:
    assert STRATEGIES == ("random", "stratified", "manual", "other", "none", "unknown")


def test_strategy_is_optional(tmp_path: Path) -> None:
    path = tmp_path / "dataset"
    write(path, collection())
    assert "split:strategy" not in stored(path)
    assert json.loads((path / "COLLECTION.json").read_text())["taco:extensions"] == [f"{BASE}/v2.1.0/schema.json"]
    assert taco.validate(path).ok


@pytest.mark.parametrize(
    ("value", "message"),
    [
        ({"strategy": "geographic"}, "Input should be 'random'"),
        ({"strategy": None}, "split strategy needs a strategy or a description"),
        ({}, "split strategy needs a strategy or a description"),
        ({"description": " "}, "String should match pattern"),
        ({"strategy": "random", "seed": 0}, "Extra inputs"),
    ],
)
def test_invalid_strategy_fails_when_described(value: dict[str, Any], message: str) -> None:
    with pytest.raises(ValidationError, match=message):
        Strategy(**value)


def test_strategy_needs_split_in_the_contract() -> None:
    with pytest.raises(CollectionError, match=r"split strategy needs split=Split in the samples level"):
        taco.Collection(
            contract=taco.Contract(structure=["a.tif"]),
            id="split",
            description="Split",
            licenses=["MIT"],
            providers=["me"],
            split=Strategy(strategy="random"),
        )


def test_strategy_is_not_sample_metadata() -> None:
    with pytest.raises(Exception, match="Strategy"):
        taco.Contract(structure=["a.tif"], metadata=[taco.Level("samples", split=Strategy)])


def test_validate_rejects_a_stored_strategy_outside_the_list(tmp_path: Path) -> None:
    path = tmp_path / "dataset"
    write(path, collection(split=Strategy(strategy="random")))
    file = path / "COLLECTION.json"
    document = json.loads(file.read_text())
    document["split:strategy"] = "geographic"
    file.write_text(json.dumps(document))
    assert any(f"{BASE}/v2.1.0" in issue.message for issue in taco.validate(path).errors)


def test_partitions_and_their_tacocat_keep_the_strategy(tmp_path: Path) -> None:
    result = write(tmp_path / "ds.zip", collection(split=Strategy(strategy="stratified")), partition_by="split:split")
    assert len(result.parts) == 3
    for part in result.parts:
        assert taco.open_dataset(part).collection.metadata["split"]["strategy"] == "stratified"
    assert taco.open_dataset(result.path).collection.metadata["split"]["strategy"] == "stratified"
    assert taco.validate(result.path).ok


def test_export_keeps_the_strategy(tmp_path: Path) -> None:
    path = tmp_path / "dataset"
    write(path, collection(split=Strategy(strategy="manual")))
    exported = tmp_path / "subset"
    taco.export(path, exported, sql="SELECT * FROM samples WHERE \"split:split\" = 'train'")
    assert stored(exported) == {
        "split:strategy": "manual",
        "split:counts": {"train": 2, "validation": 0, "test": 0, "excluded": 0},
    }
    assert taco.validate(exported).ok


DESCRIPTION = "The release has train, tier3, hold and test. tier3 joined train and hold became validation."


def published(path: Path, rows: list[tuple[str, str | None]], **groups: Any) -> Path:
    value = taco.Collection(
        contract=taco.Contract(structure=["a.tif"], metadata=[taco.Level("samples", split=Original)]),
        id="split",
        description="Split",
        licenses=["MIT"],
        providers=["me"],
        **groups,
    )
    with taco.open_writer(value, path) as writer:
        for index, (partition, original) in enumerate(rows):
            metadata = taco.Metadata(split=Original(split=partition, original=original))
            writer.add(taco.Sample(id=f"s{index}", assets=b"x", metadata=metadata))
        writer.run()
    return path


def test_the_published_label_is_kept_beside_the_partition(tmp_path: Path) -> None:
    rows = [("train", "tier3"), ("validation", "hold"), ("train", None), ("test", None)]
    path = published(tmp_path / "dataset", rows, split=Strategy(strategy="manual", description=DESCRIPTION))
    assert taco.validate(path).ok
    dataset = taco.open_dataset(path)
    assert dataset.read().select(["split:split", "split:original"]).to_pylist() == [
        {"split:split": partition, "split:original": original} for partition, original in rows
    ]
    assert stored(path)["split:description"] == DESCRIPTION
    assert stored(path)["split:counts"] == {"train": 2, "validation": 1, "test": 1, "excluded": 0}
    assert dataset.collection.extensions == (f"{BASE}/v2.1.0/schema.json",)


def test_a_description_alone_is_enough(tmp_path: Path) -> None:
    path = tmp_path / "dataset"
    write(path, collection(split=Strategy(description=DESCRIPTION)))
    assert stored(path)["split:description"] == DESCRIPTION
    assert "split:strategy" not in stored(path)
    assert taco.validate(path).ok


def test_validate_rejects_an_original_equal_to_the_partition(tmp_path: Path) -> None:
    path = published(tmp_path / "dataset", [("train", "train"), ("test", None)])
    messages = [issue.message for issue in taco.validate(path).errors if issue.code == "extensions"]
    assert any("split:original repeats split:split in 1 rows (first row 0: 'train')" in m for m in messages)


def test_split_2_0_0_knows_neither_field(tmp_path: Path) -> None:
    path = published(tmp_path / "dataset", [("train", "tier3")], split=Strategy(description=DESCRIPTION))
    file = path / "COLLECTION.json"
    document = json.loads(file.read_text())
    document["taco:extensions"] = [f"{BASE}/v2.0.0/schema.json"]
    file.write_text(json.dumps(document))
    assert not taco.validate(path).ok


def test_original_keeps_the_partition_required() -> None:
    with pytest.raises(ContractError, match="Original cannot be optional"):
        taco.Contract(structure=["a.tif"], metadata=[taco.Level("samples", split=Original | None)])
