"""Scientific extension."""

from .checks import check_dataset
from .models import Publication, Scientific

MODELS: dict[str, type] = {}

__all__ = ["MODELS", "Publication", "Scientific", "check_dataset"]
