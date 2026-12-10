from __future__ import annotations

import logging
import multiprocessing
import pickle
import tempfile
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import TYPE_CHECKING, cast

from ..container.publish import publish_many
from ..contract.collection import parse_collection_json
from ..contract.contract import SAMPLES_LEVEL
from ..contract.naming import (
    COLLECTION_FILENAME,
    partition_filename,
    partition_label_limit,
    partition_stem,
    sanitize_filename,
    truncate_utf8,
)
from ..contract.sample import _PreparedSample
from ..errors import WriterError
from .base import BuildResult
from .catalog import consolidate
from .staging import StagedSamples, read_staged

if TYPE_CHECKING:
    from .archive import ArchiveWriter, _ArchiveBuild

logger = logging.getLogger("taco")


# Room for a short label and a '-N' tiebreak.
_MIN_LABEL_BYTES = 16


def _unique_label(label: str, taken: set[str], limit: int) -> str:
    # Avoid collisions on case-insensitive file systems.
    unique, number = label, 1
    while unique.lower() in taken:
        number += 1
        suffix = f"-{number}"
        unique = truncate_utf8(label, limit - len(suffix)) + suffix
    taken.add(unique.lower())
    return unique


def _stage_partitions(writer: ArchiveWriter) -> list[tuple[str, StagedSamples[tuple[_PreparedSample, int]]]]:
    part_suffix = f"_part{'0' * max(4, len(str(writer.sample_count)))}" if writer.partition_size is not None else ""
    limit = partition_label_limit(writer.output.stem, part_suffix)
    if limit < _MIN_LABEL_BYTES:
        raise WriterError(f"output name {writer.output.name!r} is too long to name its partitions; shorten it")
    directory = writer._stage / "partitions"
    directory.mkdir()
    partitions: list[tuple[str, StagedSamples[tuple[_PreparedSample, int]]]] = []
    labels: dict[tuple[str, str], str] = {}
    taken: set[str] = set()

    try:
        if writer.partition_by is not None:
            groups: dict[str, list[tuple[str, StagedSamples[tuple[_PreparedSample, int]]]]] = {}
            streams: dict[str, StagedSamples[tuple[_PreparedSample, int]]] = {}
            sizes: dict[str, int] = {}
            next_stage = 0
            for sample, size in _samples_with_partition_metadata(writer):
                value = sample.metadata[writer.partition_by]
                # Distinguish None from the string "None".
                key = (type(value).__name__, str(value))
                label = labels.get(key)
                if label is None:
                    label = labels[key] = _unique_label(sanitize_filename(str(value), limit), taken, limit)

                stream = streams.get(label)
                if stream is None or (
                    writer.partition_size is not None and stream.count and sizes[label] + size > writer.partition_size
                ):
                    if stream is not None:
                        stream.close()
                    parts = groups.setdefault(label, [])
                    part_label = label
                    if writer.partition_size is not None:
                        part_label = f"{label}_part{len(parts) + 1:04d}"
                    stream = StagedSamples[tuple[_PreparedSample, int]](directory / f"{next_stage}.stage")
                    next_stage += 1
                    parts.append((part_label, stream))
                    streams[label] = stream
                    sizes[label] = 0

                stream.append((sample, size))
                sizes[label] += size
            partitions = [partition for group in groups.values() for partition in group]
        else:
            assert writer.partition_size is not None
            current: StagedSamples[tuple[_PreparedSample, int]] | None = None
            current_size = 0
            for _, sample, size in writer._staged_samples():
                if current is None or (current.count and current_size + size > writer.partition_size):
                    current = StagedSamples(directory / f"{len(partitions)}.stage")
                    partitions.append((f"part{len(partitions) + 1:04d}", current))
                    current_size = 0
                current.append((sample, size))
                current_size += size
    except BaseException:
        for _, stream in partitions:
            stream.close()
        if writer.partition_by is not None:
            for stream in streams.values():
                stream.close()
        raise

    for _, stream in partitions:
        stream.close()
    return partitions


def _samples_with_partition_metadata(writer: ArchiveWriter) -> Iterator[tuple[_PreparedSample, int]]:
    assert writer.partition_by is not None
    derived = any(
        writer.partition_by in descriptor["produces"]
        for descriptor in writer.contract.operations.get(SAMPLES_LEVEL, {}).values()
    )
    if not derived:
        for _, sample, size in writer._staged_samples():
            yield sample, size
        return

    batch: list[tuple[_PreparedSample, int]] = []
    for _, sample, size in writer._staged_samples():
        batch.append((sample, size))
        if len(batch) == writer.batch_size:
            yield from _apply_partition_metadata(writer, batch)
            batch = []
    yield from _apply_partition_metadata(writer, batch)


def _apply_partition_metadata(
    writer: ArchiveWriter, batch: list[tuple[_PreparedSample, int]]
) -> Iterator[tuple[_PreparedSample, int]]:
    rows = [dict(sample.metadata) for sample, _ in batch]
    assets = []
    single_fixed_file = len(writer.contract.leaves) == 1 and not writer.contract.leaves[0].variable
    for sample, _ in batch:
        source = sample.assets[0].source if single_fixed_file else None
        assert source is None or isinstance(source, Path)
        assets.append(source)
    writer.contract.apply_extensions(SAMPLES_LEVEL, rows, assets=assets)
    for (sample, size), metadata in zip(batch, rows, strict=True):
        yield sample.replace_metadata(metadata), size


def _write_partition(
    writer: ArchiveWriter,
    release: Path,
    output: Path,
    label: str,
    samples: StagedSamples[tuple[_PreparedSample, int]],
    show_progress: bool,
) -> BuildResult:
    def records() -> Iterator[tuple[int, _PreparedSample]]:
        for index, (sample, _) in enumerate(samples):
            yield index, sample

    logger.info("building partition %s with %d samples -> %s", label, samples.count, output)
    return writer._write_archive(release / output.name, records, samples.count, show_progress=show_progress)


def _write_partitions_in_processes(
    writer: ArchiveWriter,
    release: Path,
    jobs: list[tuple[Path, tuple[str, StagedSamples[tuple[_PreparedSample, int]]]]],
    update: Callable[[int], None],
) -> list[BuildResult]:
    # Processes, not threads: extensions such as Rumi hold the GIL.
    payload = pickle.dumps(writer._archive_build())
    results: list[BuildResult | None] = [None] * len(jobs)
    context = multiprocessing.get_context("spawn")
    order = sorted(range(len(jobs)), key=lambda position: -jobs[position][1][1].count)
    tasks = []
    for position in order:
        output, (label, stream) = jobs[position]
        tasks.append((position, payload, release / output.name, stream.path, stream.count, label))

    pool = context.Pool(processes=min(writer.workers, len(jobs)))
    try:
        for position, result in pool.imap_unordered(_build_partition_job, tasks):
            results[position] = result
            update(result.samples)
        pool.close()
    except BaseException:
        pool.terminate()
        raise
    finally:
        pool.join()
    return cast(list[BuildResult], results)


def _build_partition_job(
    job: tuple[int, bytes, Path, Path, int, str],
) -> tuple[int, BuildResult]:
    position, payload, output, staged, count, label = job
    logger.info("building partition %s with %d samples -> %s", label, count, output)
    return position, _build_partition(payload, output, staged, count)


def _build_partition(payload: bytes, output: Path, staged: Path, count: int) -> BuildResult:
    try:
        build: _ArchiveBuild = pickle.loads(payload)
    except Exception as exc:
        raise WriterError(
            "partition worker could not load the collection; "
            f"define metadata models and extensions in an importable module ({exc})"
        ) from exc

    def records() -> Iterator[tuple[int, _PreparedSample]]:
        for index, (sample, _) in enumerate(read_staged(staged)):
            yield index, sample

    return build.write(output, records, count, show_progress=False)


def _check_catalog_owner(writer: ArchiveWriter, tacocat_dir: Path) -> list[str]:
    # Replacing another dataset's catalog would orphan its partitions beside this one.
    try:
        collection = parse_collection_json((tacocat_dir / COLLECTION_FILENAME).read_bytes())
        owner = collection["id"]
        files = [partition["file"] for partition in collection["taco:sources"]["partitions"]]
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise WriterError(f"refusing to overwrite {tacocat_dir}: cannot tell which dataset owns it ({exc})") from exc
    if owner != writer.collection.id:
        raise WriterError(
            f"refusing to overwrite {tacocat_dir}: it is the catalog of dataset {owner!r}, "
            f"not {writer.collection.id!r}; write to another directory or remove it first"
        )
    prefix = partition_stem(writer.output.stem)
    foreign = sorted(str(name) for name in files if not str(name).startswith(f"{prefix}_" if prefix else ""))
    if foreign:
        raise WriterError(
            f"refusing to overwrite {tacocat_dir}: it is the catalog of dataset {owner!r}, whose partitions "
            f"{foreign} were not written as {writer.output.name}; write to another directory or remove it first"
        )
    return [str(name) for name in files]


def _check_no_stale_parts(writer: ArchiveWriter, tacocat_dir: Path, outputs: list[Path]) -> None:
    # A name cannot prove which output wrote a part, so an overwrite never removes one.
    stale = sorted(
        name for name in _check_catalog_owner(writer, tacocat_dir) if tacocat_dir.parent / name not in outputs
    )
    if stale:
        raise WriterError(
            f"refusing to overwrite {tacocat_dir}: it lists {stale}, which this write would not replace; "
            "remove them and the catalog first, or write to another directory"
        )


def _write_single_partition(writer: ArchiveWriter) -> BuildResult:
    # The parent directory opens its catalog first, so this catalog would keep listing the old parts.
    tacocat_dir = writer.output.parent / ".tacocat"
    if writer.overwrite and tacocat_dir.is_dir() and not tacocat_dir.is_symlink():
        try:
            listed = _check_catalog_owner(writer, tacocat_dir)
        except WriterError:
            listed = []
        if listed:
            raise WriterError(
                f"refusing to write {writer.output.name} as one archive beside {tacocat_dir}, which lists {listed}; "
                "remove them and the catalog first, or write to another directory"
            )
    return writer._write_single_archive()


def write_partitioned(writer: ArchiveWriter) -> BuildResult:
    partitions = _stage_partitions(writer)
    if len(partitions) == 1:
        return _write_single_partition(writer)

    stem = writer.output.stem
    parent = writer.output.parent
    outputs = [parent / partition_filename(stem, label) for label, _ in partitions]
    for output in outputs:
        writer._validate_output(output)
    tacocat_dir = parent / ".tacocat"
    if tacocat_dir.exists() and not writer.overwrite:
        raise FileExistsError(f"{tacocat_dir} already exists (set overwrite=True)")
    if tacocat_dir.exists() and not tacocat_dir.is_dir():
        raise WriterError(f"TACOCAT output exists and is not a directory: {tacocat_dir}")
    if tacocat_dir.exists():
        _check_no_stale_parts(writer, tacocat_dir, outputs)

    parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=f".{stem}.release-", dir=parent) as name:
        release = Path(name)
        jobs = list(zip(outputs, partitions, strict=True))
        if writer.workers == 1:
            results = [
                _write_partition(writer, release, output, label, stream, True) for output, (label, stream) in jobs
            ]
        else:
            with writer._show_progress(writer.sample_count, f"building {writer.output.name}") as progress:
                results = _write_partitions_in_processes(writer, release, jobs, progress.update)

        tacocat = consolidate(
            [item.path for item in results],
            release,
            row_group_size=writer.row_group_size,
            parquet_options=writer.parquet_options,
        )
        replacements = [(result.path, output) for result, output in zip(results, outputs, strict=True)]
        replacements.append((tacocat, tacocat_dir))
        publish_many(replacements, overwrite=writer.overwrite)
    return BuildResult(
        path=tacocat_dir,
        samples=sum(item.samples for item in results),
        data_files=sum(item.data_files for item in results),
        metadata_files=len(writer.contract.levels),
        size=sum(item.size for item in results),
        parts=tuple(outputs),
    )


__all__ = ["write_partitioned"]
