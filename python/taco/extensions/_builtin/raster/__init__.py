"""Raster extension."""

from .checks import check_dataset
from .models import Band, Raster, RasterFile

MODELS: dict[str, type] = {}

__all__ = ["MODELS", "Band", "Raster", "RasterFile", "check_dataset"]
