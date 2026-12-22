"""Test the check in convert_example.py on releases it must reject and on ones it must accept.

Each case changes one thing in a copy of the release, and the check, run against the
container converted from the original, must report that file. Then two correct releases
are converted and the check must pass them: in one the last scene is EPSG:32630 written
as a PROJ string, in the other it looks like EPSG:25830 but has no datum. Exits 1 if the
check misses a change or fails a correct release. Run it under python -O too.

Run:  python self_test.py <new or empty directory>
Needs what convert_example.py needs. Runs offline, without GeoEnrich.
"""

from __future__ import annotations

import shutil
import sys
from collections.abc import Callable
from pathlib import Path

import convert_example as example
import rasterio
from rasterio.transform import Affine


def raster(name: str, change: Callable[[rasterio.io.DatasetWriter], object]) -> Callable[[Path], None]:
    def edit(release: Path) -> None:
        with rasterio.open(release / name, "r+") as dst:
            change(dst)

    return edit


def bump(dst: rasterio.io.DatasetWriter) -> None:
    data = dst.read()
    data[0, 100, 100] += 1
    dst.write(data)


def set_nodata(value: float | None) -> Callable[[rasterio.io.DatasetWriter], None]:
    def change(dst: rasterio.io.DatasetWriter) -> None:
        dst.nodata = value

    return change


def text(name: str, old: str, new: str) -> Callable[[Path], None]:
    def edit(release: Path) -> None:
        path = release / name
        path.write_bytes(path.read_bytes().replace(old.encode(), new.encode(), 1))

    return edit


def reprint_number(release: Path) -> None:
    """Add a zero to the first cloud cover in index.csv: the same number, printed differently."""
    lines = (release / "index.csv").read_bytes().split(b"\r\n")
    lines[1] += b"0"
    (release / "index.csv").write_bytes(b"\r\n".join(lines))


def flip_byte(name: str) -> Callable[[Path], None]:
    def edit(release: Path) -> None:
        data = bytearray((release / name).read_bytes())
        data[len(data) // 2] ^= 1
        (release / name).write_bytes(bytes(data))

    return edit


CASES: dict[str, tuple[Callable[[Path], None], str]] = {
    "a pixel of an image": (raster("images/scene_000.tif", bump), "images/scene_000.tif"),
    "a pixel of a mask": (raster("masks/scene_001.tif", bump), "masks/scene_001.tif"),
    "a tag": (
        raster("images/scene_002.tif", lambda d: d.update_tags(PROCESSING_BASELINE="05.10")),
        "images/scene_002.tif",
    ),
    "a band scale": (
        raster("images/scene_004.tif", lambda d: setattr(d, "scales", (0.01,) * 4)),
        "images/scene_004.tif",
    ),
    "an internal mask": (raster("images/scene_003.tif", lambda d: d.write_mask(True)), "images/scene_003.tif"),
    "a band description": (
        raster("images/scene_004.tif", lambda d: d.set_band_description(1, "blue")),
        "images/scene_004.tif",
    ),
    "the nodata of an image": (raster("images/scene_000.tif", set_nodata(1)), "images/scene_000.tif"),
    "an image without nodata": (raster("images/scene_001.tif", set_nodata(None)), "images/scene_001.tif"),
    "a mask without nodata": (raster("masks/scene_002.tif", set_nodata(None)), "masks/scene_002.tif"),
    "a mask nodata that labels does not mark": (raster("masks/scene_000.tif", set_nodata(254)), "masks/scene_000.tif"),
    "the transform": (
        raster("images/scene_003.tif", lambda d: setattr(d, "transform", Affine(10, 0, 1, 0, -10, 0))),
        "images/scene_003.tif",
    ),
    "the EPSG code": (
        raster("images/scene_000.tif", lambda d: setattr(d, "crs", "EPSG:32631")),
        "images/scene_000.tif",
    ),
    "the projection without a code": (
        raster("images/scene_005.tif", lambda d: setattr(d, "crs", example.NO_CODE.replace("lat_1=37", "lat_1=38"))),
        "images/scene_005.tif",
    ),
    "a byte of a picture": (flip_byte("photos/scene_004.jpg"), "photos/scene_004.jpg"),
    "a date in index.csv": (text("index.csv", "2024-02-15", "2024-02-16"), "index.csv"),
    "a split name in index.csv": (text("index.csv", ",val,", ",valid,"), "index.csv"),
    "a number as index.csv prints it": (reprint_number, "index.csv"),
    "a file the check does not know": (
        lambda r: shutil.copy(r / "README.txt", r / "images/notes.txt"),
        "images/notes.txt",
    ),
    "a missing index.csv": (lambda r: (r / "index.csv").unlink(), "index.csv"),
    "a missing image": (lambda r: (r / "images/scene_002.tif").unlink(), "images/scene_002.tif"),
}

# Two releases the check must accept. In the first, the last scene's projection is a PROJ
# string with no EPSG code in it, yet exactly EPSG:32630: Rumi stores 32630, and
# release:crs_wkt keeps the original text because the file never named that code. In the
# second, it looks like EPSG:25830 but has no datum: pyproj's to_authority() still answers
# 25830, while Rumi stores the full definition as PROJJSON.
CORRECT = {
    "no code named, equal to EPSG:32630": "+proj=utm +zone=30 +datum=WGS84 +units=m +no_defs",
    "near EPSG:25830": "+proj=tmerc +lat_0=0 +lon_0=-3 +k=0.9996 +x_0=500000 +y_0=0 +ellps=GRS80 +units=m +no_defs",
}


def build(work: Path, last_crs: str = example.NO_CODE) -> tuple[Path, Path]:
    example.make_release(work / "release", last_crs)
    container = example.convert(work / "release", work / "c" / "c.zip", work / "scratch", geoenrich=False)
    return work / "release", container


def main(work: Path) -> int:
    failures = []
    release, container = build(work / "base")
    if not (report := example.check(release, container))["ok"]:
        print("the check fails the correct example:", report["problems"])
        return 1
    for name, (change, where) in CASES.items():
        copy = work / "cases" / name.replace(" ", "_")
        shutil.copytree(release, copy)
        change(copy)
        problems = example.check(copy, container)["problems"]
        found = any(where in problem for problem in problems)
        print(f"{'ok' if found else 'MISSED':6} {name}")
        if not found:
            failures.append(name)
    for name, last_crs in CORRECT.items():
        problems = example.check(*build(work / "correct" / name.replace(" ", "_"), last_crs))["problems"]
        print(f"{'ok' if not problems else 'FAILED':6} passes: {name}")
        if problems:
            failures.append(f"{name}: {problems}")
    print("\n".join(["", "the check missed or failed:", *failures]) if failures else "\nall cases ok")
    return 1 if failures else 0


if __name__ == "__main__":
    if len(sys.argv) != 2 or (Path(sys.argv[1]).exists() and any(Path(sys.argv[1]).iterdir())):
        sys.exit("usage: python self_test.py <new or empty directory>")
    sys.exit(main(Path(sys.argv[1])))
