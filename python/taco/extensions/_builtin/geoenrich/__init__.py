"""GeoEnrich extension."""

from .checks import check_collection, check_dataset
from .extension import GeoEnrich

MODELS: dict[str, type] = {}

__all__ = ["MODELS", "GeoEnrich", "check_collection", "check_dataset"]
