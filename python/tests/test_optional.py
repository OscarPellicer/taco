"""A variable sequence may hold no file, and a folder of empty sequences is not stored (SPEC 5.2, 7.1)."""

from __future__ import annotations

import shutil
from pathlib import Path

import pyarrow.compute as pc
import pyarrow.parquet as pq
import pytest

import taco
from taco.errors import ContractError, SampleError

STRUCTURE = ["image.bin", "alpha/a*[0,2].bin"]


def collection(structure: list[str]) -> taco.Collection:
    return taco.Collection(
        contract=taco.Contract(structure=structure),
        id="optional",
        description="optional",
        licenses=["CC-BY-4.0"],
        providers=[{"name": "Asterisk Labs"}],
    )


def write(path: Path, counts: tuple[int, ...] = (0, 1, 2)) -> Path:
    with taco.open_writer(collection(STRUCTURE), path) as writer:
        for index, count in enumerate(counts):
            alpha = [taco.Asset(b"a", path=f"alpha/a{number}.bin") for number in range(count)]
            writer.add(taco.Sample(id=f"s{index}", assets=[taco.Asset(b"i", path="image.bin"), *alpha]))
        writer.run()
    return path


def column(dataset: taco.Dataset, level: str, name: str = "internal:relative_path") -> list[object]:
    return dataset.sql(f'SELECT "{name}" FROM "{level}"').column(0).to_pylist()


@pytest.mark.parametrize("name", ["optional.zip", "optional"])
def test_an_empty_sequence_reads_as_an_empty_list(tmp_path: Path, name: str) -> None:
    path = write(tmp_path / name)
    report = taco.validate(path)
    assert report.ok, report
    dataset = taco.open_dataset(path)
    assert dataset.contract.levels == ("samples", "sample", "sample/alpha")
    # The folder keeps its row, so its metadata has a place in every sample.
    assert column(dataset, "sample") == ["0/image.bin", "0/alpha", "1/image.bin", "1/alpha", "2/image.bin", "2/alpha"]
    assert column(dataset, "sample/alpha") == ["1/alpha/a0.bin", "2/alpha/a0.bin", "2/alpha/a1.bin"]
    locations = dataset.read().column("alpha/a::location").to_pylist()
    assert [len(value) for value in locations] == [0, 1, 2]
    assert pc.list_value_length(dataset.read(files="alpha/a*[0,2].bin").column("alpha/a::location")).to_pylist() == [
        0,
        1,
        2,
    ]
    if name == "optional":
        assert sorted(item.name for item in (path / "DATA" / "0").iterdir()) == ["image.bin"]


def test_every_sample_may_leave_a_sequence_empty(tmp_path: Path) -> None:
    path = write(tmp_path / "none.zip", (0, 0))
    assert taco.validate(path).ok
    dataset = taco.open_dataset(path)
    assert dataset.read().column("alpha/a::location").to_pylist() == [[], []]
    assert column(dataset, "sample/alpha") == []


@pytest.mark.parametrize("structure", [["a*[0,1].bin"], ["a*[0,1].bin", "b/c*[0,3].bin"]])
def test_a_sample_must_hold_a_file(tmp_path: Path, structure: list[str]) -> None:
    contract = taco.Contract(structure=structure)
    with pytest.raises(SampleError, match="a sample must contain at least one file"):
        contract.validate_sample(taco.Sample(id="empty"))
    assert contract.validate_sample(taco.Sample(id="one", assets=[taco.Asset(b"x", path="a0.bin")]))


def test_a_sequence_must_allow_a_file() -> None:
    with pytest.raises(ContractError, match="must allow at least one file"):
        taco.Contract(structure=["a*[0,0].bin"])
    assert taco.Contract(structure=["a*[0,1].bin"]).levels == ("samples", "sample")


def test_validate_flags_an_empty_directory(tmp_path: Path) -> None:
    path = write(tmp_path / "folder")
    (path / "DATA" / "0" / "alpha").mkdir()
    report = taco.validate(path)
    assert not report.ok
    assert any(
        issue.code == "data" and "1 directories under DATA/ hold no file (first: 0/alpha)" in issue.message
        for issue in report.errors
    ), report


def test_validate_flags_a_sample_without_files(tmp_path: Path) -> None:
    path = write(tmp_path / "folder")
    copy = tmp_path / "copy"
    shutil.copytree(path, copy)
    # Sample 0 keeps its row but loses its file and the rows below it.
    shutil.rmtree(copy / "DATA" / "0")
    sample = copy / "METADATA" / "sample.parquet"
    table = pq.read_table(sample)
    pq.write_table(table.filter(pc.invert(pc.starts_with(table.column("internal:relative_path"), "0/"))), sample)
    report = taco.validate(copy)
    assert any("samples: 1 sample(s) hold no file" in issue.message for issue in report.errors), report
