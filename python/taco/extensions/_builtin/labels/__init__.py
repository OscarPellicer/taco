"""Labels extension."""

from .checks import check_dataset
from .models import Label, Labels, Scheme

MODELS: dict[str, type] = {}

__all__ = ["MODELS", "Label", "Labels", "Scheme", "check_dataset"]
