"""TACO 3.0.0 datasets are read, with a warning, until taco 1.0.0 (SPEC 1.2)."""

from __future__ import annotations

import ast
import json
import os
import re
import shutil
import warnings
from pathlib import Path

import pyarrow.parquet as pq
import pytest

import taco
from taco.errors import CollectionError, ContainerError, WriterError
from taco.reader.collection import warn_legacy

V3 = Path(__file__).resolve().parents[2] / "core" / "tests" / "data" / "v3"
V4 = V3.parent
SPLIT = "https://asterisk.coop/taco/spec/extensions/split"


def downgrade(folder: Path) -> None:
    """Rewrite a flat 4.0.0 FOLDER dataset as TACO 3.0.0 wrote it."""
    document = json.loads((folder / "COLLECTION.json").read_text())
    document["taco:version"] = "3.0.0"
    metadata = document["taco:metadata"]
    document["taco:metadata"] = {"sample": metadata["samples"], "children": metadata["sample"]}
    (folder / "COLLECTION.json").write_text(json.dumps(document))
    tables = {"samples": "sample", "sample": "children"}
    for level, old in tables.items():
        path = folder / "METADATA" / f"{level}.parquet"
        table = pq.read_table(path)
        table = table.replace_schema_metadata({**(table.schema.metadata or {}), b"taco:level": old.encode()})
        path.unlink()
        pq.write_table(table, folder / "METADATA" / f"{old}.parquet.new")
    for old in tables.values():
        (folder / "METADATA" / f"{old}.parquet.new").rename(folder / "METADATA" / f"{old}.parquet")


def opened(source: Path | list[Path]) -> tuple[taco.Dataset, list[warnings.WarningMessage]]:
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        dataset = taco.open_dataset(source)
    return dataset, caught


@pytest.mark.parametrize(
    ("name", "levels"),
    [
        ("taco_flat.zip", ("samples", "sample")),
        ("taco_variable.zip", ("samples", "sample")),
        ("taco_nested.zip", ("samples", "sample", "sample/before", "sample/after")),
        ("taco_folder", ("samples", "sample")),
        ("taco_cat", ("samples", "sample")),
    ],
)
def test_a_3_0_0_dataset_opens_with_the_4_0_0_levels(name: str, levels: tuple[str, ...]) -> None:
    dataset, caught = opened(V3 / name)
    assert dataset.contract.levels == levels
    assert dataset.collection.version == "3.0.0"
    assert [type(item.message) for item in caught] == [FutureWarning]
    message = str(caught[0].message)
    assert "is a TACO 3.0.0 dataset, which taco reads only until version 1.0.0" in message
    assert f"taco.export({str(V3 / name)!r}, output, sql='SELECT * FROM samples')" in message
    # The warning points at the caller, not at taco.
    assert caught[0].filename == __file__
    assert dataset.sql("SELECT count(*) AS n FROM samples").column("n").to_pylist()[0] > 0
    assert dataset.sql("SELECT count(*) AS n FROM sample").column("n").to_pylist()[0] > 0


def export_call(message: str) -> str:
    """Return the taco.export(...) call a 3.0.0 warning suggests."""
    return message.split(" in Python with ", 1)[1].removesuffix(".")


def exported_source(message: str) -> str:
    """Parse the suggested call as Python and return the source it exports."""
    call = ast.parse(export_call(message), mode="eval").body
    assert isinstance(call, ast.Call)
    assert ast.unparse(call.func) == "taco.export"
    assert [ast.unparse(argument) for argument in call.args[1:]] == ["output"]
    assert [(keyword.arg, ast.literal_eval(keyword.value)) for keyword in call.keywords] == [
        ("sql", "SELECT * FROM samples")
    ]
    source = ast.literal_eval(call.args[0])
    assert isinstance(source, str)
    return source


# The R, Julia and JavaScript readers test the same sources and literals.
@pytest.mark.parametrize(
    ("source", "literal"),
    [
        ("C:\\data\\it's.zip", r"'C:\\data\\it\'s.zip'"),
        ("/data/a\nb.zip", r"'/data/a\nb.zip'"),
        ("/data/a\rb.zip", r"'/data/a\rb.zip'"),
        ("/data/a\tb.zip", r"'/data/a\tb.zip'"),
        ("/data/a\x00\x01\x1fb.zip", r"'/data/a\x00\x01\x1fb.zip'"),
        ("/data/a\x7f\x85\x9fb.zip", r"'/data/a\x7f\x85\x9fb.zip'"),
        ("/data/a\udcffb.zip", r"'/data/a\udcffb.zip'"),
        ("/data/a\udce6\udc9db.zip", r"'/data/a\udce6\udc9db.zip'"),
        ("/data/a\udced\udca0\udc80b.zip", r"'/data/a\udced\udca0\udc80b.zip'"),
        ("/data/my data/lima é 東京.zip", "'/data/my data/lima é 東京.zip'"),
        ('/data/"quoted".zip', "'/data/\"quoted\".zip'"),
    ],
)
def test_the_warning_quotes_the_source_as_a_python_string(source: str, literal: str) -> None:
    with pytest.warns(FutureWarning) as caught:
        warn_legacy(source)
    message = str(caught[0].message)
    assert export_call(message) == f"taco.export({literal}, output, sql='SELECT * FROM samples')"
    assert exported_source(message) == source


@pytest.mark.skipif(os.name == "nt", reason="Windows file names cannot hold a line break")
def test_the_warning_names_a_source_with_a_line_break(tmp_path: Path) -> None:
    folder = tmp_path / "lima\nnorth\rsouth"
    folder.mkdir()
    shutil.copy(V3 / "taco_flat.zip", folder / "taco_flat.zip")
    _, caught = opened(folder / "taco_flat.zip")
    assert [type(item.message) for item in caught] == [FutureWarning]
    assert exported_source(str(caught[0].message)) == str(folder / "taco_flat.zip")
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        taco.export(folder / "taco_flat.zip", tmp_path / "new.zip", sql="SELECT * FROM samples")


@pytest.mark.parametrize("name", ["taco_flat.zip", "taco_nested.zip", "taco_variable.zip"])
def test_a_3_0_0_dataset_reads_as_its_4_0_0_copy(name: str) -> None:
    old, _ = opened(V3 / name)
    new, caught = opened(V4 / name)
    assert caught == []
    assert old.contract.levels == new.contract.levels
    for level in new.contract.levels:
        # Only the ZIP offsets differ, as 3.0.0 names the METADATA files otherwise.
        query = (
            f'SELECT * EXCLUDE ("internal:offset") FROM "{level}"' if level != "samples" else "SELECT * FROM samples"
        )
        assert old.sql(query).to_pylist() == new.sql(query).to_pylist()
    assert old.read().column_names == new.read().column_names
    assert old.read().num_rows == new.read().num_rows


def test_a_source_list_holds_one_version(tmp_path: Path) -> None:
    with pytest.raises(ContainerError, match=r"source list mixes TACO 4\.0\.0 and 3\.0\.0; export the 3\.0\.0 sources"):
        taco.open_dataset([V4 / "taco_flat.zip", V3 / "taco_flat.zip"])
    with pytest.raises(ContainerError, match=r"source list mixes TACO 3\.0\.0 and 4\.0\.0"):
        opened([V3 / "taco_flat.zip", V4 / "taco_flat.zip"])
    parts = [tmp_path / "a.zip", tmp_path / "b.zip"]
    for part in parts:
        shutil.copy(V3 / "taco_flat.zip", part)
    both, caught = opened(parts)
    assert both.collection.version == "3.0.0"
    assert len(caught) == 1
    assert str(caught[0].message).startswith(f"{parts[0]} is a TACO 3.0.0 dataset")


def test_export_converts_a_3_0_0_dataset(tmp_path: Path) -> None:
    output = tmp_path / "new.zip"
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        taco.export(V3 / "taco_nested.zip", output, sql="SELECT * FROM samples")
    report = taco.validate(output)
    # The fixture uses raster: as its own namespace, which the raster extension now owns.
    assert all("raster" in issue.message for issue in report.errors), report
    converted, caught = opened(output)
    assert caught == []
    assert converted.collection.version == "4.0.0"
    original, _ = opened(V3 / "taco_nested.zip")
    assert converted.contract.levels == original.contract.levels
    assert converted.read().num_rows == original.read().num_rows


def test_only_the_reader_takes_a_3_0_0_dataset(tmp_path: Path) -> None:
    message = r"TACO 3\.0\.0 datasets can be read until taco 1\.0\.0 but not written"
    report = taco.validate(V3 / "taco_flat.zip")
    assert not report.ok
    assert any(re.search(message, issue.message) for issue in report.errors)

    collection = opened(V3 / "taco_folder")[0].collection
    with pytest.raises(ValueError, match=r"needs a TACO 4\.0\.0 collection; collection.replace\(\) converts"):
        taco.open_writer(collection, tmp_path / "out.zip")
    upgraded = collection.replace()
    assert upgraded.version == "4.0.0"
    with taco.open_writer(upgraded, tmp_path / "out.zip"):
        pass

    folder = tmp_path / "folder"
    simple = taco.Collection(
        contract=taco.Contract(structure=["a.bin"]),
        id="simple",
        description="simple",
        licenses=["CC-BY-4.0"],
        providers=[{"name": "Asterisk Labs"}],
    )
    with taco.open_writer(simple, folder) as writer:
        writer.add(taco.Sample(id="s0", assets=[taco.Asset(b"x", path="a.bin")]))
        writer.run()
    downgrade(folder)
    assert opened(folder)[0].collection.version == "3.0.0"
    with taco.open_writer(simple, folder, append=True) as writer:
        writer.add(taco.Sample(id="s1", assets=[taco.Asset(b"y", path="a.bin")]))
        with pytest.raises((ContainerError, WriterError), match=message):
            writer.run()
    assert sorted(path.name for path in (folder / "DATA").iterdir()) == ["0"]
    assert json.loads((folder / "COLLECTION.json").read_text())["taco:version"] == "3.0.0"

    shutil.copy(V3 / "taco_flat.zip", tmp_path / "part.zip")
    with pytest.raises(ContainerError, match=message):
        taco.consolidate([tmp_path / "part.zip"], output=tmp_path)


def test_from_dict_takes_3_0_0_only_from_the_reader() -> None:
    document = json.loads((V3 / "taco_folder" / "COLLECTION.json").read_text())
    with pytest.raises(CollectionError, match=r"TACO 3\.0\.0 datasets can be read until taco 1\.0\.0"):
        taco.Collection.from_dict(document)
    document["taco:version"] = "5.0.0"
    with pytest.raises(CollectionError, match=r"4\.0\.0"):
        taco.Collection.from_dict(document)


def split_document(version: str, identifier: str) -> dict[str, object]:
    levels = (
        {"samples": "sample", "sample": "children"}
        if version == "3.0.0"
        else {"samples": "samples", "sample": "sample"}
    )
    split = {"type": "string", "nullable": False, "description": "Dataset split"}
    return {
        "taco:version": version,
        "id": "split",
        "description": "split",
        "licenses": ["CC-BY-4.0"],
        "providers": [{"name": "Asterisk Labs"}],
        "taco:structure": ["a.bin"],
        "taco:metadata": {levels["samples"]: {"split:split": split}, levels["sample"]: {}},
        "taco:extensions": [f"{SPLIT}/{identifier}/schema.json"],
        "split:counts": {"train": 1, "validation": 0, "test": 0, "excluded": 0},
    }


def test_split_1_0_0_belongs_to_3_0_0() -> None:
    with pytest.raises(CollectionError, match=r"only TACO 3\.0\.0 datasets use"):
        taco.Collection.from_dict(split_document("4.0.0", "v1.0.0"))
    assert taco.Collection.from_dict(split_document("4.0.0", "v2.0.0")).extensions == (f"{SPLIT}/v2.0.0/schema.json",)

    old = split_document("3.0.0", "v1.0.0")
    # The reader renames the levels before it builds the collection.
    metadata = old["taco:metadata"]
    assert isinstance(metadata, dict)
    old["taco:metadata"] = {"samples": metadata["sample"], "sample": metadata["children"]}
    legacy = taco.Collection.from_dict(old, upgraded=True)
    assert legacy.version == "3.0.0"
    assert legacy.extensions == (f"{SPLIT}/v1.0.0/schema.json",)
    # Its document keeps 3.0.0 with the 4.0.0 levels, which only the reader takes.
    assert legacy.to_dict()["taco:version"] == "3.0.0"
    assert set(legacy.to_dict()["taco:metadata"]) == {"samples", "sample"}
    with pytest.raises(CollectionError, match=r"TACO 3\.0\.0 datasets can be read until taco 1\.0\.0"):
        taco.Collection.from_dict(legacy.to_dict())
    with pytest.raises(CollectionError, match=r"TACO 3\.0\.0 datasets can be read until taco 1\.0\.0"):
        taco.Collection.from_json(legacy.to_json())
    current = legacy.replace()
    assert taco.Collection.from_dict(current.to_dict()) == current
    assert current.version == "4.0.0"
    assert current.extensions == (f"{SPLIT}/v2.0.0/schema.json",)
    assert current.to_dict()["taco:version"] == "4.0.0"
