# The 1:1 check

The check answers one question: can every file of the release be rebuilt from the
container? It starts from the release and looks for each of its files in the
container. A check that starts from the container only proves that what was stored
can be read.

`check()` in `scripts/convert_example.py` is a complete example.

## What the check does

1. **Validate.** `taco.validate(path).ok` must be true.
2. **List the release.** Take every file under the release directory, and every
   member of every archive that was downloaded.
3. **Compare each file** by the rule of its storage:

   | Stored as | Comparison |
   | --- | --- |
   | Original bytes | `taco.read_bytes(location)` equals the file's bytes |
   | Rumi | Data type, shape and band order are the same, and the values are equal byte for byte (`a.tobytes() == b.tobytes()`), so a NaN payload or the sign of a zero counts |
   | Rumi with a grid | The projection equals the file's, ignoring axis order as Rumi does; `release:crs_wkt` holds the file's text unless Rumi stored the code the file names; the six transform coefficients are equal (of the pixel centres for a PixelIsPoint file); the footprint in `stac`, computed again from the file, is equal |
   | Rumi with dates | Each time equals the release's date or instant for that step, exactly: a release that gives a date holds a date, with no time of day added |
   | Any raster | For a file in `values`, its nodata equals the declared one, both ways: a file without nodata declares none; a scale or offset that the file states equals the declared one. For a file in `labels`, its nodata, if any, is a code marked `nodata=True`. The file's own nodata equals `release:nodata`, and its tags in every GDAL metadata domain and each band's tags, description, unit, scale and offset equal `release:tags`. A file with an internal mask fails: it should have kept its bytes |
   | Metadata columns | The index or annotation file, rebuilt from the columns, equals the original, and the typed columns users read agree with it |
   | Table with images | Every row and every value equals the original table's |

4. **Account for the rest.** Every file that was not compared must be in a list of
   skipped files, each with its reason. The check fails if a file is in neither.
5. **Compare the counts.** The number of samples, and the number per split, equal
   the release's.
6. **Write a report** beside the container, with the number of files compared, the
   skipped files and their reasons, and anything that was compared more loosely than
   byte for byte or value for value.
7. **Report every difference and exit with an error.** Collect the differences
   instead of stopping at the first, and do not use `assert`: `python -O` removes
   it, and the check then passes anything. A job that prints a failure and exits
   with success lets the next step run on a wrong container.

## Rules for writing it

- **Read the release with its own tools.** The check opens the original files again
  (with rasterio, h5py, pyarrow, the standard library) and does not reuse arrays that
  the conversion kept in memory. Two independent readings must agree.
- **Compare exactly.** Lossless storage needs no tolerance. If a comparison needs
  one, the storage rule was wrong for that file.
- **Check every sample.** A limit on the number of samples is for the first trial
  only.
- **Tie each file to its sample.** The path of each original file follows from the
  sample's id by the release's layout (`LAYOUT` in the example). Compare it, or two
  swapped files pass.
- **Prove that the check finds what it must, and only that.** Change one thing at a
  time in a copy of the release (a pixel, a tag, a nodata, the transform, the
  projection, a byte of a picture, a field of an index), add a file and remove one,
  and confirm that each change is reported. Then convert a correct release that is
  easy to get wrong, such as a projection near an EPSG code, and confirm that the
  check passes it. `scripts/self_test.py` does this; run it under `python -O` too.
- **Leave derived columns out.** The columns that the writer derives
  (`stac:centroid`, `majortom:*`, `geoenrich:*`) are not facts of the release.
- **Rebuild index files byte for byte when possible.** Line endings, the order of
  keys and the printed form of numbers matter. If a format cannot be reproduced
  (a JSON file written with an unknown key order), compare the parsed content and say
  so in the report.

## Reasons that allow skipping a file

- Documentation, licences and citation files whose content is in the collection.
- Checksum files, after using them to verify the download.
- Code and notebooks.
- Download caches and extraction markers.

Data are never skipped. If a file of data cannot be stored yet (a projection with a
height axis, for example), the conversion stops.
