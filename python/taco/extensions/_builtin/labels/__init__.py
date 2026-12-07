"""Labels extension."""

from .checks import check_dataset
from .models import Label, Labels, Legend

MODELS: dict[str, type] = {}

__all__ = ["MODELS", "Label", "Labels", "Legend", "check_dataset"]
